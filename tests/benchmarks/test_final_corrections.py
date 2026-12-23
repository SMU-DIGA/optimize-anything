import csv
from decimal import Decimal
from fractions import Fraction as F
import unittest

from tools.benchmarks import final_catalog as c
from tools.benchmarks.final_corrections import corrected, corrections


class CorrectionsTest(unittest.TestCase):
    def test_every_correction_applies_once(self):
        rows = c.catalog()
        new = corrected(rows)
        changed = {(a['suite'], a['name']) for a, b in zip(rows, new, strict=True) if a['reference'] != b['reference']}
        self.assertEqual(changed, corrections().keys())
        self.assertTrue(all({k: b[k] for k in a if k != 'reference'} == {k: a[k] for k in a if k != 'reference'}
                            for a, b in zip(rows, new, strict=True)))

    def test_netlib_matches_the_archived_certificates(self):
        """Every Netlib reference agrees with the archive after the corrections, and only then."""
        with (c.PUBLIC/'netlib-v60-30s.csv').open(newline='') as stream:
            proofs = {r['name']: r for r in csv.DictReader(stream)}
        off = set()
        for r in corrected(c.catalog('lp')):
            p = proofs[r['name']]
            self.assertEqual(p['sha256'], r['sha256'])
            if not (p['oa_objective'] and p['oa_bound'] and r['reference']):
                continue
            low, high, near = F(p['oa_bound']), F(p['oa_objective']), F(1, 10**6)
            def away(v):
                return max(low - v, v - high)/max(1, abs(high))
            self.assertLess(away(F(r['reference'])), F(1, 10**9) if 'listed' in r else near, r['name'])
            if 'listed' in r:
                off.add(r['name'])
                self.assertGreater(away(F(r['listed'])), near, r['name'])
        self.assertEqual(off, {n for s, n in corrections() if s == 'netlib'})

    def test_fixed_edge(self):
        fix = corrections()['tsplib95-tsp', 'linhp318']
        self.assertEqual(Decimal(fix['corrected']) - Decimal(fix['listed']), 3869)


if __name__ == '__main__':
    unittest.main()
