"""Check capacity proposals against the unmodified rational model."""
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
from random import Random
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import construct61
from milp import verify


def model(cost, rows, upper=None):
    n = len(cost)
    return dict(cost=cost, lower=[0]*n, upper=upper or [1]*n,
                integer=[True]*n, offset=F(-1, 7), rows=rows)


def packing(seed):
    rng = Random(seed)
    order = rng.sample(range(9), 9)
    a, b, gates = order[:3], order[3:6], order[6:]
    rows = [(4, dict.fromkeys(a, 1), 4), (3, dict.fromkeys(b, 1), 3)]
    rows += [(None, {i: 2*k, y: -6*k, j: 3*k}, 0)
             for k, (i, j, y) in enumerate(zip(a, b, gates), 1)]
    rng.shuffle(rows)
    return model([int(j in gates) for j in range(9)], rows,
                 [3 if j in a else 2 if j in b else 1 for j in range(9)])


def assignment():
    rows = [(2, {0: 1, 1: 1, 2: 1}, 2),
            (1, {3: 1, 4: 1}, None), (1, {5: 1, 6: 1}, None),
            (1, {7: 1, 8: 1}, None)]
    for y, i, j in [(0, 3, 5), (1, 6, 7), (2, 4, 8)]:
        rows += [(None, {i: 1, y: -1}, 0),
                 (None, {i: F(2, 3), y: -1, j: F(1, 3)}, 0)]
    return model([0, 0, 0, 1, 7, 2, 3, 1, 8], rows)


class Construction(unittest.TestCase):
    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'optional LP solver')
    def test_pattern_rounding_and_prices_in_original_demand_order(self):
        for seed in range(8):
            p, stats = packing(seed), {}
            before = deepcopy(p)
            x = construct61.point(p, monotonic() + 3, stats)
            self.assertEqual(p, before)
            self.assertEqual(verify.objective(p, x), 3 + p['offset'])
            prices = ['1/3' if d == 4 else '1/2' for d, _, hi in p['rows'] if d == hi]
            self.assertEqual(stats, dict(pattern_prices=prices))

    def test_assignment_with_fractional_loads_and_redundant_links(self):
        p, stats = assignment(), {}
        before = deepcopy(p)
        x = construct61.point(p, monotonic() + 1, stats)
        self.assertEqual(p, before)
        self.assertEqual(stats, {})
        self.assertEqual(verify.objective(p, x), 4 + p['offset'])

    def test_original_links_are_replayed_without_tolerance(self):
        p = assignment()
        p['rows'][4][1][3] += F(1, 10**25)
        self.assertIsNone(construct61.point(p, monotonic() + 1))

    def test_no_lp_solution_or_excessive_enumeration(self):
        p, stats = packing(0), {}
        with patch.object(construct61, 'solve_lp', return_value=None) as solve:
            self.assertIsNone(construct61.point(p, monotonic() + 1, stats))
            solve.assert_called_once()
            self.assertEqual(stats, {})
            p['upper'] = [None]*9
            for lo, row, hi in p['rows']:
                if lo is None:
                    gate = next(j for j, a in row.items() if a < 0)
                    row[gate] *= 1000
            self.assertIsNone(construct61.point(p, monotonic() + 1))
            solve.assert_called_once()

    def test_deadline_unsupported_groups_and_impossible_capacity(self):
        self.assertIsNone(construct61.point(assignment(), monotonic() - 1))
        for field, value in [('lower', -1), ('integer', False),
                             ('rows', (1, {0: 1, 1: 1, 2: 1}, 1)),
                             ('rows', (1, {3: 1, 6: 1}, 1))]:
            p = assignment()
            p[field][0] = value
            self.assertIsNone(construct61.point(p, monotonic() + 1))


if __name__ == '__main__':
    unittest.main()
