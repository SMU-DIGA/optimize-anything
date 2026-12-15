"""Offline exact-bound checks with malformed proofs and small exhaustive oracles."""
from copy import deepcopy
from fractions import Fraction as F
from itertools import product
from pathlib import Path
from random import Random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from v7.verify import verify


def model(cost, integer, upper, rows):
    return dict(names=[str(i) for i in range(len(cost))], cost=list(map(F, cost)),
                integer=integer, upper=[None if v is None else F(v) for v in upper],
                rows=[(k, list(map(F, a)), F(b)) for k, a, b in rows])


def witness(x, y, rule='lp'):
    return dict(point=list(map(str, x)), dual=list(map(str, y)), rule=rule)


class Bounds(unittest.TestCase):
    def test_rational_lattice_with_both_cost_signs(self):
        p = model(['-6/5', '9/10'], [True, True], [None, None],
                  [('L', [2, 0], 5), ('G', [0, 1], '1/2')])
        # The raw bound is -51/20 and the objective is a multiple of 3/10.
        w = witness([2, 1], ['-3/5', '9/10'])
        self.assertEqual(verify(p, w), (F('-3/2'), F('-12/5')))
        p['integer'][1] = False
        self.assertEqual(verify(p, w), (F('-3/2'), F('-51/20')))
        p['cost'][1] = F(0)
        # A zero-cost continuous column does not invalidate lattice rounding.
        self.assertEqual(verify(p, witness([2, '.5'], ['-3/5', 0])), (F('-12/5'),) * 2)

    def test_original_upper_bound_and_signed_price(self):
        p = model([-7, 2], [True, False], [3, None], [('E', [1, 1], 4)])
        w = witness([3, 1], [2])
        self.assertEqual(verify(p, w), (-19, -19))
        self.assertEqual(verify(p, witness([3, 1], [-1])), (-19, -22))
        p['upper'][0] = None
        with self.assertRaisesRegex(ValueError, 'finite upper'):
            verify(p, w)

    def test_signs_and_feasibility(self):
        p = model([1, 1], [True, False], [1, None],
                  [('L', [1, 0], 1), ('G', [0, 1], 1), ('E', [1, 1], 2)])
        self.assertEqual(verify(p, witness([1, 1], [0, 0, 1])), (2, 2))
        for y in ([1, 0, 0], [0, -1, 0]):
            with self.assertRaisesRegex(ValueError, 'sign'):
                verify(p, witness([1, 1], y))
        for x in ([0, 1], [1, '0.999999999999999999'], ['1/2', '3/2'], [2, 0], [-1, 3]):
            with self.subTest(x=x), self.assertRaises(ValueError):
                verify(p, witness(x, [0, 0, 1]))

    def test_reject_missing_extra_or_lossy_values(self):
        p = model([1], [True], [1], [('E', [1], 1)])
        w = witness([1], [1])
        for change in (dict(rule='reference'), dict(lower='1'), dict(point=[]), dict(dual=['0', '0']),
                       dict(point=[1.0]), dict(dual=[True]), dict(point=['1/0']), dict(dual=['NaN']),
                       dict(point=['1e0']), dict(point=['1' * 4097])):
            with self.subTest(fields=change.keys()), self.assertRaises(ValueError):
                verify(p, dict(w, **change))


def residual(a, rhs):
    m, n = len(a), len(a[0])
    # Reverse the slacks to ensure replay follows the matrix, never a name or order.
    return model([0]*n + [1]*m, [True]*n + [False]*m, [1]*n + [None]*m,
                 [('E', row + [int(i+j == m-1) for j in range(m)], rhs[i])
                  for i, row in enumerate(a)])


class Residual(unittest.TestCase):
    def test_nonzero_better_slack(self):
        p = residual([[2, 4], [3, 0]], [5, 3])
        self.assertEqual(verify(p, witness([1, 0, 0, 3], [0, 0], 'residual')), (3, 3))
        worse = witness([0, 1, 3, 1], [0, 0], 'residual')
        with self.assertRaisesRegex(ValueError, 'Cheaper'):
            verify(p, worse)
        self.assertEqual(verify(p, dict(worse, rule='lp')), (4, 0))

    def test_eligibility_even_when_zero_is_attained(self):
        p = residual([[2], [1]], [0, 0])
        w = witness([0, 0, 0], [0, 0], 'residual')
        self.assertEqual(verify(p, w), (0, 0))
        for field, i, replacement in [('cost', 0, 1), ('cost', 1, 0), ('integer', 0, False),
                                      ('upper', 0, 2), ('upper', 1, 1),
                                      ('rows', 0, ('L', [2, 0, 1], 0)),
                                      ('rows', 0, ('E', [2, 1, 0], 0)),
                                      ('rows', 0, ('E', [2, 0, 2], 0)),
                                      ('rows', 0, ('E', [F('1/2'), 0, 1], 0)),
                                      ('rows', 0, ('E', [-2, 0, 1], 0))]:
            altered = deepcopy(p)
            altered[field][i] = replacement
            with self.subTest(field=field, replacement=replacement), self.assertRaises(ValueError):
                verify(altered, w)

    def test_work_limits(self):
        p = residual([[1]*36]*8, [4]+[0]*7)
        with self.assertRaisesRegex(ValueError, 'work limit'):
            verify(p, witness([0]*43 + [4], [0]*8, 'residual'))
        p = residual([[6]], [5])
        with self.assertRaisesRegex(ValueError, 'objective limit'):
            verify(p, witness([0, 5], [0], 'residual'))

    def test_exhaustive_oracle(self):
        rng = Random(702)
        accepted = rejected = 0
        for n in range(1, 8):
            for _ in range(12):
                m = rng.randrange(1, 4)
                a = [[rng.randrange(5) for _ in range(n)] for _ in range(m)]
                rhs = [rng.randrange(1, 7) for _ in range(m)]
                p = residual(a, rhs)
                points = []
                for choice in product((0, 1), repeat=n):
                    slack = [b - sum(v*t for v, t in zip(choice, row)) for row, b in zip(a, rhs)]
                    if min(slack) >= 0 and sum(slack) <= 4:
                        points.append((sum(slack), list(choice) + slack[::-1]))
                for value, x in points:
                    w = witness(x, [0]*m, 'residual')
                    if value == min(points)[0]:
                        self.assertEqual(verify(p, w), (value, value))
                        accepted += 1
                    else:
                        with self.assertRaisesRegex(ValueError, 'Cheaper'):
                            verify(p, w)
                        rejected += 1
        self.assertGreater(min(accepted, rejected), 50)


if __name__ == '__main__':
    unittest.main()
