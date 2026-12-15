"""Offline tests for LP bounds, rounded primal moves and exact acceptance."""
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
if find_spec('numpy'):
    from v7 import root
    from v7.verify import verify


def model(cost, upper, rows, integer=None):
    return dict(names=[f'x{i}' for i in range(len(cost))], integer=integer or [True]*len(cost),
                upper=[None if u is None else F(u) for u in upper], cost=list(map(F, cost)),
                rows=[(k, list(map(F, a)), F(b)) for k, a, b in rows])


@unittest.skipUnless(find_spec('numpy'), 'NumPy is needed to propose bases')
class Relaxation(unittest.TestCase):
    def replay(self, problem, start):
        answer = root.propose(problem, start)
        self.assertEqual(len(answer['dual']), len(problem['rows']))
        return verify(problem, dict(answer, rule='lp'))

    def test_fractional_relaxation_with_packing_and_covering(self):
        # LP optimum ±5/2. Integrality lets the independent verifier round the bound.
        for kind, cost, old, target in [('G', 1, '10', 3), ('L', -1, '0', -2)]:
            p = model([cost], [None], [(kind, [2], 5)])
            self.assertEqual(self.replay(p, [old]), (target, target))
            self.assertEqual(self.replay(p, None), (target, target))

    def test_bound_prices_and_continuous_fraction(self):
        # The upper bound price on x is essential. y=2/3 is continuous.
        p = model([-2, 1], [4, None], [('E', [0, 3], 2)], [True, False])
        self.assertEqual(self.replay(p, ['0', '2/3']), (F(-22, 3), F(-22, 3)))
        p['upper'][0] = None
        self.assertIsNone(root.propose(p, None))

    def test_binary_relaxation_keeps_an_open_bound(self):
        p = model([1]*3, [1]*3, [('G', [3, 2, 2], 4)])
        self.assertEqual(self.replay(p, ['1', '1', '0']), (2, 2))
        p = model([1]*4, [1]*4, [('G', [int(i in (a,b)) for i in range(4)], 1)
                                 for a in range(4) for b in range(a)])
        self.assertEqual(self.replay(p, ['1', '1', '1', '0']), (3, 2))

    def test_reject_floating_false_positive_or_regression(self):
        p = model([-1], [None], [('L', [1], '1.99999999999')])
        for bad in ([2], [0], [F(3, 2)], None):
            with self.subTest(candidate=bad), patch.object(root, '_walk', return_value=bad):
                self.assertEqual(self.replay(p, ['1']), (-1, -1))

    def test_no_feasible_integer_point(self):
        p = model([1], [None], [('E', [2], 1)])
        answer = root.propose(p, ['1/2'])
        self.assertIsNone(answer['point'])
        self.assertEqual(answer['dual'], ['1/2'])


if __name__ == '__main__':
    unittest.main()
