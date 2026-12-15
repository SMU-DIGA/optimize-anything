"""Primal-only residual proposals must pass the original rational verifier."""
from fractions import Fraction
from importlib.util import find_spec
from pathlib import Path
import sys
from time import monotonic
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from v7.verify import verify
from v10.neighborhood import propose


def model(minimax=False):
    n = 24
    if minimax:
        # x chooses multiples of six, so 12 overshoots by one and is closest.
        rows = [('E', [6]*n + [1, -1, 0], 11),
                ('G', [0]*n + [-1, 0, 1], 0),
                ('G', [0]*n + [0, -1, 1], 0)]
        costs, upper, point = [0, 0, Fraction(3, 2)], [None]*3, ['11', '0', '11']
    else:
        # A continuous column fixed to zero may carry an arbitrary coefficient.
        rows = [('E', [1]*n + [1, 7], 9)]
        costs, upper, point = [1, -1], [None, 0], ['9', '0']
    return (dict(names=list(map(str, range(n + len(costs)))), cost=[0]*n + costs,
                 upper=[1]*n + upper, integer=[True]*n + [False]*len(costs), rows=rows),
            ['0']*n + point)


def objective(p, x):
    return verify(p, dict(rule='lp', point=x, dual=['0'] * len(p['rows'])))[0]


class Neighborhood(unittest.TestCase):
    @unittest.skipUnless(find_spec('numpy'), 'Search uses NumPy, certificate replay does not')
    def test_reconstruct_and_check_improvements(self):
        for minimax, expected in [(False, 0), (True, Fraction(3, 2))]:
            p, old = model(minimax)
            new = propose(p, old, monotonic() + 5)
            self.assertIsNotNone(new)
            self.assertEqual(objective(p, new), expected)
            self.assertLess(objective(p, new), objective(p, old))
            self.assertIsNone(propose(p, new, monotonic() + 5))

    def test_declines_expired_or_unsupported(self):
        p, old = model(True)
        self.assertIsNone(propose(p, old, monotonic() - 1))
        p['rows'].pop()  # Missing epigraph inequality.
        self.assertIsNone(propose(p, old, monotonic() + 5))
        p, old = model()
        p['rows'][0][1][0] = Fraction(3, 2)
        self.assertIsNone(propose(p, old, monotonic() + 5))

    @unittest.skipUnless(find_spec('numpy'), 'Search uses NumPy')
    def test_declines_unsafe_integer_products(self):
        p, old = model()
        p['rows'][0][1][0] = 2**63
        self.assertIsNone(propose(p, old, monotonic() + 5))


if __name__ == '__main__':
    unittest.main()
