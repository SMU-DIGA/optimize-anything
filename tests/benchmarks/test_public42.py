"""Audit the complete 97-model v42 component journal without cached models."""
from fractions import Fraction
import gzip
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import public42 as audit


class Public42(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blob = (audit.PUBLIC/audit.JOURNAL).read_bytes()
        cls.lines = gzip.decompress(cls.blob).splitlines(keepends=True)
        cls.population = audit.models()

    def test_all_cases_without_cache(self):
        with patch.object(audit.regression41, 'original', side_effect=AssertionError):
            result = audit.report(self.blob)
        for name, raw in result.items():
            self.assertEqual((audit.PUBLIC/name).read_bytes(), raw)
        stats = audit.decode(result['public.json'])
        self.assertTrue(stats['diagnostic_only'])
        self.assertEqual(stats['panels']['prior42']['eligible'], 0)
        all_rows = stats['all']
        self.assertEqual((all_rows['models'], all_rows['eligible'], all_rows['proposals']), (97, 20, 6))
        self.assertEqual(all_rows['outcomes'], dict(first=1, stronger=4, weaker=1,
                                                   skipped=77, late=1, none=13))
        self.assertEqual(all_rows['gap'], dict(shared=62, before_pct=37.5, after_pct=35.513648))
        self.assertEqual(all_rows['eligible_gap']['shared'], 17)
        self.assertEqual(all_rows['added'], ['qiu'])
        rows = {r['name']: r for r in audit.table(audit.PUBLIC/'public.csv')}
        self.assertEqual(rows['neos-1223462']['screen'], 'reference_conflict')
        self.assertEqual(rows['neos-1223462']['outcome'], 'skipped')
        for r in rows.values():
            if r['v41_lower']:
                self.assertGreaterEqual(Fraction(r['retained_lower']), Fraction(r['v41_lower']))
            if r['outcome'] not in ('first', 'stronger'):
                self.assertEqual(r['retained_lower'], r['v41_lower'])

    def test_timing_and_reference_guard(self):
        i = next(i for i, m in enumerate(self.population) if m['name'] == 'aflow30a')
        model = self.population[i]
        trial = audit.decode(self.lines[i])
        late = audit.evaluate(model, dict(trial, seconds=audit.BUDGET+0.001))
        self.assertEqual(late['outcome'], 'late')
        self.assertEqual(late['retained_lower'], model['v41_lower'])
        for edit in (dict(bound='1159'), dict(proof_sha256=''), dict(screen='no_link')):
            with self.assertRaises(ValueError):
                audit.evaluate(model, dict(trial, **edit))

    def test_missing_or_changed_schedule(self):
        for changed in (self.lines[1:], self.lines[::-1], self.lines[:1]*97):
            with self.assertRaises(ValueError):
                audit.report(gzip.compress(b''.join(changed)))


if __name__ == '__main__':
    unittest.main()
