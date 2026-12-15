"""Offline fixtures for v13 discrete moves, independent of MIPLIB."""
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
from time import monotonic
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/rsi'))
from milp.polish import improve
from milp.verify import objective


def problem(cost, rows, binary):
    return dict(
        cost=list(map(F, cost)),
        offset=F(0),
        rows=rows,
        integer=[j < binary for j in range(len(cost))],
        lower=[F(0)] * len(cost),
        upper=[F(1)] * binary + [None] * (len(cost) - binary),
    )


class Polish(unittest.TestCase):
    def search(self, model, point):
        candidates = []
        start = list(map(F, point)) if point is not None else None
        improve(model, start, monotonic() + 3, candidates.append)
        if start is not None:
            self.assertEqual(start, point)
        self.assertEqual(len(candidates), 1)
        return objective(model, candidates[0])

    def test_packing_without_seed(self):
        rows = [(None, {0: 1, 1: 1}, 1), (None, {1: 1, 2: 1}, 1)]
        self.assertEqual(self.search(problem([-1] * 4, rows, 4), None), -3)

    def test_cost_order_and_shared_slack(self):
        model = problem([2, 7], [(1, {0: 1, 1: 1}, None)], 2)
        self.assertEqual(self.search(model, [1, 1]), 2)

    def test_integer_rounding_and_signs(self):
        model = problem([-2, 1], [(-5, {0: -2}, 0), (2, {1: 3}, None)], 1)
        model['upper'][0] = None
        self.assertEqual(self.search(model, [1, 2]), -4 + F(2, 3))

    @unittest.skipUnless(find_spec('numpy'), 'NumPy required for batch ranking')
    def test_assignment_swap_with_exact_slack(self):
        rows = [(1, {i: 1, j: 1}, 1) for i, j in ((0, 1), (2, 3), (0, 2), (1, 3))]
        rows += [(0, {0: -4, 1: -1, 4: 3}, None)]
        model = problem([0, 0, 0, 0, 1], rows, 4)
        self.assertEqual(self.search(model, [1, 0, 0, 1, F(4, 3)]), F(1, 3))

    def test_expired_and_unsupported(self):
        improve({}, [], monotonic() - 1, self.fail)
        improve(problem([-1], [(None, {0: 2}, 1)], 1), None, monotonic() + 1, self.fail)


if __name__ == '__main__':
    unittest.main()
