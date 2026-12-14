"""Check all nonconvex validation rows and specialist proofs without SciPy."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/rsi'))
import validation_poly as panel


class PolynomialValidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        panel.frozen()
        cls.cases = panel.panel()
        cls.records = panel.run.decode_json((panel.PUBLISHED / 'poly-evidence.json').read_bytes())

    def test_balanced_unseen_models(self):
        cells = Counter((c['family'], c['dimension']) for c in self.cases)
        self.assertEqual(cells, {(f, n): 6 for f in panel.FAMILIES for n in range(2, 9)})
        self.assertEqual(len({c['seed'] for c in self.cases}), 168)
        for case in self.cases:
            body = case['model']['model']
            self.assertEqual(body['name'], 'anonymous')
            self.assertNotIn('reference', body)
            self.assertEqual(len(body['variables']), case['dimension'])
            if case['family'] == 'ellipsoid':
                self.assertEqual(body['sense'], 'max')
                self.assertEqual(int(body['constraints'][0]['rhs']), 2*int(case['reference']))

    def test_all_witnesses_and_csv(self):
        panel.check(panel.PUBLISHED, self.cases)

    def test_no_missing_or_swapped_pair(self):
        with self.assertRaises(ValueError):
            panel.table(self.cases, self.records[:-1])
        with self.assertRaises(ValueError):
            panel.derive(self.cases[0], self.records[1])

    def test_forged_witness_rejected(self):
        idx = next(i for i, row in enumerate(self.records) if row['proof'])
        bad = deepcopy(self.records[idx])
        bad['proof']['point'][0] = '3'
        with self.assertRaises(ValueError):
            panel.derive(self.cases[idx], bad)

    def test_reject_impossible_reference_or_bound_in_both_senses(self):
        for sense in ('min', 'max'):
            i = next(i for i, case in enumerate(self.cases) if case['sense'] == sense)
            case, bad = self.cases[i], deepcopy(self.records[i])
            impossible = str(int(case['reference']) + (1 if sense == 'max' else -1))
            bad['v4'] = panel.tracks.outcome(impossible, impossible)
            with self.assertRaises(ValueError):
                panel.derive(case, bad)


if __name__ == '__main__':
    unittest.main()
