"""Rebuild the v43 package table and check its within-run comparisons."""
import csv
from fractions import Fraction as F
import gzip
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import package43 as p


class Package43(unittest.TestCase):
    def test_archive_and_paired_costs(self):
        root = p.ext.PUBLIC
        blob = (root/p.JOURNAL).read_bytes()
        for name, data in p.report(blob).items():
            self.assertEqual((root/name).read_bytes(), data)
        with (root/'package.csv').open(newline='') as source:
            rows = list(csv.DictReader(source))
        self.assertEqual(len(rows), 56)
        for group, expected in zip(p.PANELS, ((16, 0, 15), (20, 4, 19), (20, 0, 5)), strict=True):
            subset = [r for r in rows if r['panel'] == group]
            cheaper = sum(F(r['after_cost']) < F(r['before_cost']) for r in subset if r['before_cost'])
            stronger = sum(F(r['after_bound']) > F(r['before_bound']) for r in subset if r['before_bound'])
            self.assertEqual((len(subset), cheaper, stronger), expected)
        public = [r for r in rows if r['panel'] == 'public']
        self.assertTrue(all(r['frozen_endpoints_equal'] == '1' for r in public))
        self.assertEqual([(r['name'], r['changed_prices']) for r in public if r['frozen_bundle_equal'] != '1'],
                         [('cap43', '3')])
        with self.assertRaisesRegex(ValueError, 'Changed package archive'):
            p.report(gzip.compress(gzip.decompress(blob).split(b'\n', 1)[1]))

    def test_price_changes_cannot_hide_different_rows_or_branches(self):
        a = dict(price=[['1', '3/2']])
        self.assertEqual(p.prices_changed(a, dict(price=[['1', '4/3']])), 1)
        with self.assertRaisesRegex(ValueError, 'price support'):
            p.prices_changed(a, dict(price=[['2', '3/2']]))
        with self.assertRaisesRegex(ValueError, 'witness structures'):
            p.prices_changed(dict(split=['3', '1', a, a]), dict(split=['3', '0', a, a]))


if __name__ == '__main__':
    unittest.main()
