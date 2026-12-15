"""Counterexamples and exact independent oracles for the v10 split rule."""
from fractions import Fraction as F
from importlib.util import find_spec
from itertools import combinations, product
from pathlib import Path
from random import Random
import sys
from time import monotonic
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rsi'))
from v10.verify import verify


def example():
    # min x+y, 2x+y >= 1, x binary and y continuous. LP value 1/2.
    p = dict(names=['x', 'y'], upper=[1, 1], integer=[True, False],
             cost=[1, 1], rows=[('G', [2, 1], 1)])
    proof = dict(rule='tree', point=['0', '1'], dual=['1/2'],
                 tree=[[0, 0], [1, [1]], [1, [0]]])
    return p, proof


class SplitReplay(unittest.TestCase):
    def test_open_nodes_do_not_vanish(self):
        p, proof = example()
        self.assertEqual(verify(p, proof), (1, 1))
        # Reusing the root on either side prevents an optimality claim.
        for side in (1, 2):
            tree = proof['tree'].copy()
            tree[side] = []
            self.assertEqual(verify(p, dict(proof, tree=tree)), (1, F(1, 2)))
        # Valid but unhelpful prices cannot reduce the original bound.
        self.assertEqual(verify(p, dict(proof, tree=[[1, [0]]])), (1, F(1, 2)))

    def test_reject_incomplete_and_forged_witnesses(self):
        p, proof = example()
        split, left, right = proof['tree']
        for tree in ([], [split], [split, left], [split, left, right, []],
                     [[1, 0], left, right], [[0, 1], left, right], [[-1, 0], left, right],
                     [[False, 0], left, right], [[0, False], left, right],
                     [split, split, left, right, right], [[1, [-1]]], [[1, [False]]],
                     [[0, [1]]], [[1, []]], [[1, [2**100]]], [[]]*4096):
            with self.subTest(tree=tree[:4]), self.assertRaises(ValueError):
                verify(p, dict(proof, tree=tree))
        for change in (dict(point=['1/2', '0']), dict(point=['0', '0']),
                       dict(rule='lp'), dict(override=True)):
            with self.assertRaises(ValueError):
                verify(p, dict(proof, **change))

    def test_free_upper_and_signed_rows(self):
        p, proof = example()
        p.update(upper=[None, None], rows=[('L', [-2, -1], -1)])
        proof['dual'] = ['-1/2']
        proof['tree'][1] = [1, [-1]]
        self.assertEqual(verify(p, proof), (1, 1))
        # The right child has no upper bound on x.
        with self.assertRaises(ValueError):
            verify(p, dict(proof, tree=[[0, 0], [1, [-1]], [1, [-1]]]))
        with self.assertRaises(ValueError):
            verify(p, dict(proof, tree=[[1, [1]]]))

    def test_paid_continuous_column_prevents_rounding(self):
        p, proof = example()
        p['rows'] = [('G', [3, 2], 1)]
        proof.update(point=['0', '1/2'], dual=['1/3'], tree=[[0, 0], [2, [1]], [1, [0]]])
        self.assertEqual(verify(p, proof), (F(1, 2), F(1, 2)))

    def test_against_exhaustive_mixed_optimum(self):
        # For each integral assignment, the cheapest continuous value is
        # the maximum remaining row deficit divided by its coefficient.
        rng = Random(842)
        for _ in range(80):
            rows = [('G', [rng.randrange(-2, 4) for _ in range(2)] + [rng.randrange(1, 5)],
                     rng.randrange(1, 6)) for _ in range(3)]
            p = dict(names=['x', 'y', 'z'], upper=[2, 2, 6], integer=[True, True, False],
                     cost=[rng.randrange(-3, 4), rng.randrange(-3, 4), F(3, 2)], rows=rows)
            def cost(x, y, z):
                return sum(a*t for a, t in zip(p['cost'], (x, y, z)))
            candidates = []
            for x, y in product(range(3), repeat=2):
                z = max([0] + [F(b-i*x-j*y, r) for _, (i, j, r), b in rows])
                if z <= 6:
                    candidates.append(cost(x, y, z))
            def leaf():
                return [rng.randrange(1, 10), [rng.randrange(5) for _ in rows]]
            tree = [[0, 0], leaf(), [0, 1], [1, 1], leaf(), leaf(), leaf()]
            point = ['0', '0', '6']
            hi, lo = verify(p, dict(rule='tree', point=point, dual=['0']*3, tree=tree))
            self.assertLessEqual(lo, min(candidates))
            self.assertGreaterEqual(hi, min(candidates))

    @unittest.skipUnless(find_spec('numpy'), 'Only the search requires NumPy')
    def test_search_against_exact_polygon_vertices(self):
        # Independent oracle. Fix every bit and intersect all pairs of
        # boundary lines of the two-dimensional continuous feasible set.
        from v10.tree import search
        rng = Random(6781)
        fractional = 0
        for _ in range(30):
            rows = [('G', [rng.randint(0, 6) for _ in range(3)]
                     + [rng.randint(1, 5), rng.randint(1, 5)], F(rng.randint(3, 15), 2))
                    for _ in range(4)]
            c = [F(rng.randint(1, 7), 3) for _ in range(5)]
            p = dict(names=list('abcxy'), integer=[True]*3+[False]*2,
                     upper=[1, 1, 1, 4, 4], cost=c, rows=rows)
            def dot(a, x):
                return sum(v*z for v, z in zip(a, x, strict=True))
            optimum = dot(c, p['upper'])
            for z in product(range(2), repeat=3):
                lines = [(a[3], a[4], b-dot(a[:3], z)) for _,a,b in rows]
                lines += [(1,0,0), (0,1,0), (-1,0,-4), (0,-1,-4)]
                for (a,b,u), (d,e,v) in combinations(lines, 2):
                    det = a*e-b*d
                    if det:
                        x, y = F(e*u-b*v,det), F(a*v-d*u,det)
                        if all(i*x+j*y >= k for i,j,k in lines):
                            optimum = min(optimum, dot(c, (*z, x, y)))
            prior = dict(point=['1','1','1','4','4'], dual=['0']*4)
            proof = search(p, prior, monotonic()+1)
            self.assertEqual(verify(p, proof), (optimum, optimum))
            fractional += any(F(v).denominator > 1 for v in proof['point'][3:])
        self.assertGreater(fractional, 0)

    @unittest.skipUnless(find_spec('numpy'), 'Only the search requires NumPy')
    def test_search_and_fractional_incumbent(self):
        from v10.tree import search
        p, prior = example()
        p['rows'] = [('G', [3, 2], 1)]
        prior.update(point=['1', '0'], dual=['1/3'])
        proof = search(p, prior, monotonic()+1)
        self.assertEqual(verify(p, proof), (F(1, 2), F(1, 2)))
        self.assertEqual(proof['point'], ['0', '1/2'])
        proof = search(p, prior, monotonic()-1)
        self.assertEqual(verify(p, proof), (1, F(1, 3)))


if __name__ == '__main__':
    unittest.main()
