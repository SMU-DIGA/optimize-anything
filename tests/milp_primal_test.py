"""Synthetic MILP tests. No benchmark inputs or reference answers required."""
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools/rsi'))
from milp import primal
from milp.verify import objective


def binary(n, rows):
    return dict(names=[f'x{j}' for j in range(n)], cost=[F(1)]*n,
                integer=[True]*n, offset=F(0), lower=[F(0)]*n, upper=[F(1)]*n, rows=rows)


class Proposals(unittest.TestCase):
    def test_parity_and_even_slacks(self):
        p = binary(4, [(F(0), {0: F(1), 1: F(1), 2: F(-2)}, F(0)),
                       (F(-1), {0: F(1), 3: F(-2)}, F(-1))])
        p['upper'][2:] = [None, None]
        x = primal.propose(p, None, monotonic()+2)
        self.assertEqual(x, [1, 1, 1, 1])
        self.assertTrue(all(type(v) is F for v in x))
        self.assertEqual(objective(p, x), 4)

    def test_no_tolerance(self):
        tiny = F(1, 10**12)
        p = binary(1, [(tiny, {0: F(1)}, tiny)])
        self.assertIsNone(primal.propose(p, [1e-12], monotonic()+2))

    def test_expiry_and_empty_integer_domain(self):
        self.assertIsNone(primal.propose({}, None, monotonic()-1))
        p = binary(1, [])
        p['lower'], p['upper'] = [F(1, 4)], [F(3, 4)]
        self.assertIsNone(primal.propose(p, None, monotonic()+2))

    def test_negative_bounds_and_budget(self):
        p = binary(1, [])
        p['lower'], p['upper'] = [F(-5, 2)], [F(-3, 2)]
        with patch.object(primal, 'solve_lp', return_value=None) as solve:
            self.assertEqual(primal.propose(p, [-1.5], monotonic()+2), [-2])
            solve.reset_mock()
            self.assertIsNone(primal._dive(p, [-1.5], [0], round, 1, monotonic()+2))
            self.assertEqual(solve.call_count, 1)


@unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'HiGHS required for continuous proposals')
class ContinuousLP(unittest.TestCase):
    def test_reconstruct_beyond_rounding_precision(self):
        n = 1_000_003
        p = binary(2, [(F(2), {0: F(1), 1: F(n)}, F(2))])
        p['integer'][1], p['cost'][0] = False, F(0)
        original = deepcopy(p)
        for _ in range(2):
            x = primal.propose(p, [1., 1/n], monotonic()+4)
            self.assertEqual(x, [1, F(1, n)])
            self.assertEqual(objective(p, x), F(1, n))
        self.assertEqual(p, original)

    def test_backtrack_fractional_root(self):
        p = binary(2, [(F(1), {0: F(1), 1: F(1)}, F(1)),
                       (F(1, 4), {0: F(1)}, None)])
        x = primal._dive(p, [.25, .75], [0, 1], round, 2, monotonic()+4)
        self.assertEqual(x, [1, 0])
        self.assertEqual(objective(p, x), 1)

    def test_missing_seed_unbounded_objective(self):
        p = binary(1, [(F(3), {0: F(1)}, None)])
        p['upper'], p['cost'] = [None], [F(-1)]
        self.assertEqual(primal.propose(p, None, monotonic()+4), [3])


if __name__ == '__main__':
    unittest.main()
