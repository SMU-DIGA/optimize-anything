"""Exhaustive support counts, separating examples and fail-open resource boundaries."""
from fractions import Fraction as F
from itertools import product
from math import comb
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import row_strength40 as study
from tools.rsi.advance import support40


class RowStrength(unittest.TestCase):
    def test_archive_and_combinatorial_denominators(self):
        data = study.measure()
        self.assertEqual(study.OUTPUT.read_bytes(), study.encode(data))
        # For a given size the average weight is 5 by reversal of 1, ..., 9.
        multiplicities = [comb(8+n, n) for n in range(7)]
        self.assertEqual(data['rows'], sum(multiplicities))
        self.assertEqual(data['assignments'], sum(m << n for n, m in enumerate(multiplicities)))
        self.assertEqual(data['queries'], sum((5*n + 3)*m for n, m in enumerate(multiplicities)))
        self.assertEqual(data['reachable'] + data['impossible'], data['queries'])
        self.assertEqual(data['impossible'], 52063)
        self.assertEqual(data['conventional_gcd']['rejected'], 14441)
        self.assertEqual([data['levels'][k]['rejected'] for k in study.LEVELS], [10010, 36098, 52063])
        for level in data['levels'].values():
            for metric in ('false_deletions', 'complement_mismatches', 'scale_mismatches'):
                self.assertEqual(level[metric], 0)

    def test_separating_examples(self):
        for weights, d, expected in [
            ((), 0, (True, True, True)),
            ((2, 4), 3, (True, False, False)),
            ((2, 3), 1, (True, False, False)),
            ((2, 3, 5), 4, (True, True, False)),
            ((2, 2, 3, 5), 4, (True, True, True)),
        ]:
            with self.subTest(weights=weights, demand=d):
                counts = {w: weights.count(w) for w in set(weights)}
                self.assertEqual(d in study.reachable(weights), expected[-1])
                for demand in (d, sum(weights)-d):
                    self.assertEqual(tuple(study.possible(counts, demand, level)
                                           for level in study.LEVELS), expected)

    def test_resource_limits_never_delete_an_unprocessed_solution(self):
        # The 257th shift would realize the target, but the work cap is 256.
        self.assertTrue(study.possible({1: 256, 257: 1, 1000: 1}, 257))
        # At normalized targets beyond 2048, even a hole can be retained.
        weights = (1, 2047, 4096)
        self.assertNotIn(2049, study.reachable(weights))
        self.assertTrue(study.possible(dict.fromkeys(weights, 1), 2049))
        self.assertFalse(study.possible(dict.fromkeys(weights, 1), 2046))

    def test_signed_rational_row_with_shared_weight_and_fixed_choice(self):
        # Compare actual conditional binary decisions against the original,
        # unscaled equality. z is a general integer with nonintegral bounds.
        p = dict(lower=[0, 0, F(-7, 3)], upper=[1, 1, F(5, 2)], integer=[True]*3)
        row = {0: F(2, 3), 1: F(-2, 3), 2: F(5, 3)}
        for a, fixed in product(range(-13, 14), ({}, {0: 0}, {1: 1})):
            d = F(a, 3)
            compiled = support40.compile_row(p, d, row, d)
            valid = [x for x in product(range(2), range(2), range(-2, 3))
                     if all(x[j] == v for j, v in fixed.items())
                     and sum(c*x[j] for j, c in row.items()) == d]
            forced = support40.filter_row(compiled, fixed)
            if not valid:
                self.assertIsNone(forced)
            else:
                expected = [(j, valid[0][j]) for j in range(2)
                            if j not in fixed and len({x[j] for x in valid}) == 1]
                self.assertEqual(forced, expected)

    def test_single_row_support_does_not_imply_joint_feasibility(self):
        # x + y = 1 and x - y = 0 both support either value for x in isolation.
        for second_sign in (1, 2):
            row = (1, [(0, 1, 1, 1), (1, 1, 1, second_sign)])
            self.assertEqual(support40.filter_row(row, {}), [])
        self.assertFalse(any(x+y == 1 and x-y == 0 for x, y in product(range(2), repeat=2)))


if __name__ == '__main__':
    unittest.main()
