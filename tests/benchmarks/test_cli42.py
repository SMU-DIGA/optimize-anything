"""Distinguish between-launch regressions from same-launch certificate changes."""
from copy import deepcopy
from fractions import Fraction as F
import gzip
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import cli42 as cli


class HistoricalCLI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blob = (cli.PUBLIC/cli.JOURNAL).read_bytes()
        cls.lines = gzip.decompress(cls.blob).splitlines()

    def test_rebuild_eligible_cases_and_both_comparisons(self):
        files = cli.report(self.blob)
        for name, data in files.items():
            self.assertEqual((cli.PUBLIC/name).read_bytes(), data)
        report = cli.decode(files['cli.json'])
        self.assertTrue(report['diagnostic_only'])
        self.assertEqual((report['models'], report['trials'], report['entered']), (20, 40, 16))
        models = {r['name'] for r in cli.table(cli.PUBLIC/'public.csv') if r['screen'] == 'eligible'}
        rows = cli.table(cli.PUBLIC/'cli.csv')
        self.assertEqual(models, {r['name'] for r in rows})
        self.assertEqual(report['within_upper'], dict(tie=18, absent=2))
        self.assertEqual(report['within_lower'], dict(win=4, tie=14, absent=2))
        self.assertEqual(report['across_upper'], dict(loss=2, tie=16, absent=2))
        self.assertEqual(report['regressions'], ['aflow30a', 'neos-1442119'])
        self.assertEqual([report[k]['tight'] for k in ('v41', 'stage40', 'v42')], [2, 1, 1])
        for row in rows:
            self.assertEqual(row['stage40_upper'], row['v42_upper'])
            self.assertEqual(row['stage40_lower'], row['v41_lower'])
            if row['name'] in report['regressions']:
                self.assertGreater(F(row['stage40_upper']), F(row['v41_upper']))
            if row['name'] in report['stronger']:
                self.assertGreater(F(row['v42_lower']), F(row['stage40_lower']))

    def test_reject_changed_artifacts(self):
        for lines in (self.lines[:-1], self.lines[::-1]):
            with self.assertRaises(ValueError):
                cli.report(gzip.compress(b'\n'.join(lines)+b'\n'))
        m, _ = cli.selection(False)[0]
        pair = list(map(cli.decode, self.lines[:2]))
        self.assertEqual(pair[1]['engine'], 'v42')
        for path, value in [(('elapsed_s',), 10.01), (('binary_sha256',), '0'*64),
                            (('stage42_s',), None), (('stage40', 'seconds'), 10),
                            (('stage40', 'proof', 'sha256'), 'a'*64)]:
            bad = deepcopy(pair)
            obj = bad[1]
            for key in path[:-1]:
                obj = obj[key]
            obj[path[-1]] = value
            with self.assertRaises(ValueError):
                cli.paired(0, m, None, bad)


if __name__ == '__main__':
    unittest.main()
