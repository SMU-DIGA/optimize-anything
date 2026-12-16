"""Reconstruct the development panel and check comparisons at fixed targets."""
from copy import deepcopy
import csv
import gzip
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import ablation55 as a


class Development55(unittest.TestCase):
    def test_selection_uses_all_v54_open_models_and_both_repeats(self):
        rows = list(csv.DictReader((a.old.PUBLIC/a.old.RESULTS).read_text().splitlines()))
        expected = [r['name'] for r in rows if int(r['v54_optimal']) == 0]
        models, samples, _, trials = a.baseline()
        self.assertEqual([m['name'] for m in models], expected)
        self.assertEqual(len(expected), 6)
        self.assertEqual(len(trials), 12)
        for name in expected:
            for engine in ('v54', 'highs'):
                self.assertEqual(len(samples[name, engine]), 2)

    def test_archive_and_reports(self):
        blob = (a.PUBLIC/a.JOURNAL).read_bytes()
        self.assertEqual(a.digest(blob), a.ARCHIVE)
        outputs = a.report(blob)
        for name, data in outputs.items():
            self.assertEqual((a.PUBLIC/name).read_bytes(), data)
        summary = a.decode(outputs[a.SUMMARY])
        self.assertEqual((summary['models'], summary['trials'], summary['repeats']), (6, 36, 2))
        old = {r['name']: r for r in csv.DictReader((a.old.PUBLIC/a.old.RESULTS).read_text().splitlines())}
        new = list(csv.DictReader(outputs[a.RESULTS].decode().splitlines()))
        self.assertEqual([r['name'] for r in new], summary['names'])
        for row in new:
            original = old[row['name']]
            for engine in ('v54', 'highs'):
                for field in ('lower', 'upper', 'status', 'optimal', 'median_ms', 'gap_pct'):
                    key = engine+'_'+field
                    self.assertEqual(row[key], original[key])
        self.assertEqual(summary['v55']['optimal'], sum(int(r['v55_optimal']) for r in new))
        rows = list(csv.DictReader(outputs[a.COUNTS].decode().splitlines()))
        self.assertEqual(len(rows), summary['recipes']*3)
        for row in rows:
            self.assertEqual(int(row['cartesian_pairs']), int(row['visits']) << int(row['width']))
            self.assertGreater(float(row['replay_ms']), 0)
        for mode in a.MODES:
            for field, value in summary['totals'][mode].items():
                self.assertEqual(value, sum(int(r[field]) for r in rows if r['mode'] == mode))
        lines = gzip.decompress(blob).splitlines()[:-1]
        with self.assertRaises(ValueError):
            a.audit(lines[:-1])
        with self.assertRaises(ValueError):
            a.audit([lines[0], lines[2], lines[1], *lines[3:]])

    def test_counterexamples(self):
        recipes = {('x', 'y'): dict(width='4', target='5', prices=[['20']])}
        records = [dict(name='x', recipe='y', mode=m, elapsed_ns=12,
                        counts=dict(visits=8, nodes=12, singles=2, filtered=int(m != 'no_prices')))
                   for m in a.MODES]
        self.assertEqual(a.ablation_rows(recipes, records)[0]['cartesian_pairs'], 128)
        with self.assertRaises(ValueError):
            a.ablation_rows(recipes, records[:-1])
        for index, field, value in ((0, 'visits', 7), (0, 'filtered', 9), (1, 'filtered', 1),
                                    (2, 'nodes', 3), (1, 'singles', False)):
            invalid = deepcopy(records)
            invalid[index]['counts'][field] = value
            with self.assertRaises(ValueError):
                a.ablation_rows(recipes, invalid)
        mismatch = deepcopy(records)
        mismatch[2]['counts']['singles'] += 1
        with self.assertRaises(ValueError):
            a.ablation_rows(recipes, records, mismatch)


if __name__ == '__main__':
    unittest.main()
