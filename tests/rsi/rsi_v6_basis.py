"""Offline tests of the v6 proposal and exact basis reconstruction."""
from fractions import Fraction as F
from importlib.util import find_spec
from itertools import combinations
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
if find_spec('numpy'):
    from v6 import basis


def model(cost, rows):
    return dict(names=[f'x{i}' for i in range(len(cost))], cost=list(map(F, cost)),
                rows=[(f'r{i}', kind, {j: F(v) for j, v in enumerate(a) if v}, F(b))
                      for i, (kind, a, b) in enumerate(rows)])


@unittest.skipUnless(find_spec('numpy'), 'NumPy is needed only to propose bases')
class RationalBasis(unittest.TestCase):
    def test_mixed_signs_no_box_and_nonbinary_fractions(self):
        lp = model([1, -2, -3, 50], [
            ('L', [-3, 0, 0, 0], -1), ('G', [0, -5, 0, 0], -1),
            ('E', [0, 0, -7, 0], -1)])
        answer = basis.solve(lp)
        self.assertEqual(answer['point'], dict(x0='1/3', x1='1/5', x2='1/7', x3='0'))
        self.assertEqual(answer['dual'], dict(r0='-1/3', r1='2/5', r2='3/7'))
        self.assertEqual(answer['objective'], '-52/105')

    def test_dependent_equalities(self):
        lp = model([1, 2], [('E', [2, 3], 1), ('E', [-4, -6], -2),
                            ('G', [1, 0], 0), ('L', [1, 1], 1), ('E', [0, 0], 0)])
        answer = basis.solve(lp)
        self.assertEqual(answer['point'], dict(x0='1/2', x1='0'))
        self.assertEqual(answer['objective'], '1/2')

    def test_cycling_example(self):
        lp = model([-10, 57, 9, 24], [('L', [1, -11, -5, 18], 0),
                                       ('L', [1, -3, -1, 2], 0), ('L', [1, 0, 0, 0], 1)])
        self.assertEqual(basis.solve(lp)['objective'], '-1')
        with patch.object(basis, 'MAX_PIVOTS', 2):
            self.assertIsNone(basis.solve(lp))

    def test_no_claim_when_candidate_is_not_exactly_valid(self):
        for lp in [model([-1], [('G', [1], 0)]),
                   model([1], [('G', [1], 1), ('L', [1], 0)]),
                   model([0], [('E', [1], 1), ('E', [1], 1+F(1, 10**30))]),
                   model([-F(1, 10**30)], [('L', [1], 3)])]:
            with self.subTest(lp=lp):
                self.assertIsNone(basis.solve(lp))
        lp = model([-1, 1], [('L', [1, 0], 1)])
        for wrong_column in [1, 2, 3]:
            with patch.object(basis, '_search', return_value=([wrong_column], 1)):
                self.assertIsNone(basis.solve(lp))

    def test_exact_against_two_dimensional_vertex_enumeration(self):
        rng = Random(604)
        for seed in range(32):
            c, d = rng.randint(-9, 9), rng.randint(-9, 9)
            rows = [(1, 0, 5), (0, 1, 7)]
            rows += [(rng.randint(-4, 4), rng.randint(-4, 4), rng.randint(0, 18))
                     for _ in range(6)]
            lp = model([c, d], [('L', [a, b], rhs) for a, b, rhs in rows])
            lines = rows + [(-1, 0, 0), (0, -1, 0)]
            values = []
            for (a, b, u), (e, f, v) in combinations(lines, 2):
                det = a*f - b*e
                if det:
                    x, y = F(u*f - v*b, det), F(a*v - e*u, det)
                    if all(i*x + j*y <= k for i, j, k in lines):
                        values.append(c*x + d*y)
            with self.subTest(case=seed):
                self.assertEqual(F(basis.solve(lp)['objective']), min(values))


if __name__ == '__main__':
    unittest.main()
