"""Small synthetic LP relaxations and exact checks, without benchmark data."""
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools/rsi'))
from milp import dual
from milp.verify import bound, objective


def problem(cost, rows, lower, upper):
    return dict(names=[f'x{j}' for j in range(len(cost))], cost=list(map(F, cost)),
                integer=[False]*len(cost), offset=F(0), lower=lower, upper=upper, rows=rows)


class Recovery(unittest.TestCase):
    def test_price_signs_and_simple_fractions(self):
        rows = [(None, {}, F(2)), (F(1), {}, None), (F(0), {}, F(1))]
        self.assertEqual(dual._rationalize(rows, [2., -4., 2/3]), [0, 0, F(2, 3)])

    def test_scaling_either_direction_and_free_columns(self):
        row = (F(2), {0: F(3)}, F(2))
        for lo, hi, price in [(F(0), None, F(1)), (None, F(5), F(1, 4)), (None, None, F(1))]:
            p = problem([1], [row], [lo], [hi])
            self.assertIsNone(bound(p, [price]))
            fixed = dual._rescale(p, [price])
            self.assertEqual(bound(p, fixed), objective(p, [F(2, 3)]))
        p = problem([1, 2], [(F(0), {0: F(1), 1: F(1)}, F(0))], [None]*2, [None]*2)
        self.assertIsNone(dual._rescale(p, [F(1)]))

    def test_expired(self):
        self.assertEqual(dual.propose({}, monotonic()-1), (None, None))


@unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'HiGHS required for continuous proposals')
class ContinuousLP(unittest.TestCase):
    def test_fractional_seed_and_integer_lattice(self):
        p = problem([2], [(F(5), {0: F(3)}, None)], [F(0)], [F(4)])
        p['offset'], p['integer'] = F(1, 4), [True]
        y, seed = dual.propose(p, monotonic()+4)
        self.assertEqual(y, [F(2, 3)])
        self.assertAlmostEqual(seed[0], 5/3)
        self.assertEqual(bound(p, y), objective(p, [F(2)]))
        self.assertGreater(bound(p, y), bound(p, [F(0)]))
        fixed = dual.solve_lp(p, monotonic()+4, {0: 3})
        self.assertEqual(fixed.getOptionValue('threads')[1], 1)
        self.assertEqual(fixed.getOptionValue('solver')[1], 'simplex')
        self.assertFalse(fixed.getLp().integrality_)
        self.assertEqual(fixed.getSolution().col_value, [3.0])
        self.assertIsNone(dual.solve_lp(p, monotonic()+4, {0: 5}))
        self.assertEqual(dual.propose(p, monotonic()+4), (y, seed))

    def test_ranged_and_negative_prices(self):
        rows = [(F(1), {0: F(2)}, F(3)), (None, {1: F(3)}, F(5))]
        p = problem([1, -1], rows, [None, F(-5)], [F(5), None])
        y, seed = dual.propose(p, monotonic()+4)
        self.assertIsNone(bound(p, [0, 0]))
        self.assertEqual(y, [F(1, 2), F(-1, 3)])
        self.assertEqual(bound(p, y), objective(p, [F(1, 2), F(5, 3)]))
        self.assertAlmostEqual(seed[1], 5/3)

    def test_coupled_free_columns_need_exact_repair(self):
        n = 1_000_003
        rows = [(F(5), {0: F(2), 1: F(1)}, F(5)), (F(n+2), {0: F(1), 1: F(n)}, F(n+2))]
        p = problem([1, 0], rows, [None]*2, [None]*2)
        model = dual.solve_lp(p, monotonic()+4)
        self.assertIsNone(bound(p, dual._rationalize(rows, model.getSolution().row_dual)))
        with patch.object(dual, 'MAX_BASIS_WORK', 0):
            self.assertIsNone(dual._basis_prices(p, model.getBasis(), monotonic()+4))
        y, seed = dual.propose(p, monotonic()+4)
        self.assertEqual(y, [F(n, 2*n-1), F(-1, 2*n-1)])
        self.assertEqual(bound(p, y), objective(p, [F(2), F(1)]))
        self.assertAlmostEqual(seed[0], 2)

    def test_no_seed_from_nonoptimal_or_unrepresentable_model(self):
        p = problem([-1], [], [F(0)], [None])
        self.assertEqual(dual.propose(p, monotonic()+4), (None, None))
        p['rows'] = [(None, {0: F(1)}, F(-1))]
        self.assertEqual(dual.propose(p, monotonic()+4), (None, None))
        p['cost'] = [F(10)**999]
        self.assertEqual(dual.propose(p, monotonic()+4), (None, None))


if __name__ == '__main__':
    unittest.main()
