"""Exercise binary search and exact reconstruction independently of any LP solver."""
from copy import deepcopy
from fractions import Fraction as F
from pathlib import Path
import sys
from time import monotonic
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance.flip39 import improve
from milp.verify import objective


def model(costs, rows):
    n = len(costs)
    return dict(
        cost=list(map(F, costs)),
        rows=rows,
        lower=[F(0)] * n,
        upper=[F(1)] * n,
        integer=[True] * n,
        offset=F(2, 3),
    )


class Flip(unittest.TestCase):
    def test_cover_with_and_without_incumbent(self):
        p = model(
            [1, 1, 1, 1],
            [(1, {0: 1, 1: 1}, None), (1, {0: 1, 2: 1}, None), (1, {2: 1, 3: 1}, None)],
        )
        x = [F(1)] * 4
        original = deepcopy(p)
        for seed in (x, None):
            y = improve(p, seed, monotonic() + 0.05)
            self.assertEqual(objective(p, y), F(8, 3))
            self.assertTrue(all(type(v) is F for v in y))
        self.assertEqual(p, original)
        self.assertEqual(x, [F(1)] * 4)
        self.assertIsNone(improve(p, y, monotonic() + 0.01))

    def test_signed_ranged_rows_and_exchange(self):
        p = model([7, 1, -3], [(1, {0: 1, 1: 1}, 1), (-1, {0: 1, 2: -1}, F(1, 3))])
        x = [1, 0, 1]
        self.assertEqual(improve(p, x, monotonic() + 0.05), [0, 1, 1])

    def test_private_continuous_and_fixed_columns(self):
        for sign in (-1, 1):
            # y = 3/5 - x/2. The private variable has a nonzero lower bound.
            p = model([0, 0, 1], [(0, {0: F(sign, 2), 1: F(-3 * sign, 5), 2: sign}, 0)])
            p['lower'][1:] = [F(1), F(1, 10)]
            p['integer'][2] = False
            x = [0, 1, F(3, 5)]
            y = improve(p, x, monotonic() + 0.05)
            self.assertEqual(y, [1, 1, F(1, 10)])
            self.assertEqual(objective(p, y), F(23, 30))
            p['lower'][2] += F(1, 10**60)
            self.assertIsNone(improve(p, x, monotonic() + 0.01))

    def test_infeasible_unsupported_and_expired(self):
        p = model([1, 2], [(F(1, 3), {0: F(1, 2), 1: 1}, F(1, 3))])
        self.assertIsNone(improve(p, None, monotonic() + 0.1))
        p['rows'] = [(1, {0: 1, 1: 1}, 1)]
        self.assertIsNone(improve(p, None, monotonic() - 1))
        p['integer'][1] = False
        p['rows'].append((None, {1: 1}, 1))
        self.assertIsNone(improve(p, None, monotonic() + 0.1))
        p['upper'][0] = F(2)
        self.assertIsNone(improve(p, None, monotonic() + 0.1))


if __name__ == '__main__':
    unittest.main()
