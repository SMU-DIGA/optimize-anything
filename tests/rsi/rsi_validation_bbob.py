"""Audit the COCO validation table offline and check the frozen proposal loop."""
from contextlib import contextmanager
from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
import validation_bbob as panel


class ValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = (panel.OUT / 'bbob.csv').read_bytes()
        cls.rows = panel.parse(cls.data)

    def test_full_denominators_and_summaries(self):
        self.assertEqual(sha256(Path(panel.bb.__file__).read_bytes()).hexdigest(), panel.SOURCE_SHA)
        raw = panel.summary(self.data)
        self.assertEqual(raw, (panel.OUT / 'bbob-summary.json').read_bytes())
        summary = json.loads(raw)
        self.assertEqual(summary['overall']['problems'], 600)
        self.assertEqual(summary['overall']['trials'], 1800)
        self.assertEqual(summary['fresh_point_checks'], 5400)
        self.assertEqual(summary['search_calls_per_method'], 1440000)
        self.assertEqual(summary['instances'], [2, 3, 4, 5, 6])
        for d, section in zip((2, 3, 5, 10, 20), summary['dimensions'], strict=True):
            self.assertEqual((section['dimension'], section['budget']), (d, 100*d))
            self.assertEqual(section['trials'], 360)
            for pair in panel.PAIRS:
                stats = section[pair]
                self.assertEqual(stats['wins'] + stats['ties'] + stats['losses'], 360)
                low, high = stats['win_rate_ci95']
                self.assertTrue(0 <= low <= high <= 1)

    def test_no_missing_duplicate_or_malformed_rows(self):
        for rows in (self.rows[:-1], self.rows + self.rows[:1], self.rows[1:2] + self.rows[1:]):
            with self.assertRaises(ValueError):
                panel.parse(panel.table(rows))
        first = self.rows[0]
        for change in [dict(random='nan'), dict(cma='inf'), dict(de_point='[1,6]'),
                       dict(cma_point='[true,0]'), dict(random_point='[1]'),
                       dict(cma_vs_de='improved'), dict(seed='19'), dict(budget='199')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                panel.validate(dict(first, **change), next(panel.grid()))

    def test_proposal_loop_matches_original_adapter(self):
        class Sphere:
            evaluations = 0

            def __call__(self, point):
                self.evaluations += increment
                return sum(x*x for x in point)

        @contextmanager
        def problem(model):
            yield Sphere()

        model = panel.bb.bbob_cases()[0]['model']
        increment = 1
        with patch.object(panel.bb, '_objective', problem):
            for method in panel.METHODS:
                expected = panel.bb.solve(model, method)
                value, point = panel.search(model, method)
                self.assertEqual((value, json.loads(point)), (expected['objective'], expected['point']))
            increment = 2
            with self.assertRaisesRegex(ValueError, 'call count'):
                panel.search(model, 'de')

    @unittest.skipUnless(find_spec('cocoex'), 'Optional coco-experiment package')
    def test_fresh_native_recheck_rejects_false_value(self):
        first = self.rows[0]
        key = next(panel.grid())
        panel.validate(first, key, native=True)
        with self.assertRaisesRegex(ValueError, 'fresh evaluation'):
            panel.validate(dict(first, random='0'), key, native=True)


if __name__ == '__main__':
    unittest.main()
