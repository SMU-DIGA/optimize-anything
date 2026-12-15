"""Independent feasibility checks for deterministic multicover search."""
from fractions import Fraction
from itertools import combinations
from pathlib import Path
from random import Random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rsi'))
from v7.cover import improve


def problem(n, continuous, rows):
    return dict(names=[str(j) for j in range(n)], cost=[1]*n, upper=[1]*n,
                integer=[j not in continuous for j in range(n)],
                rows=[('G', [int(j in indices) for j in range(n)], rhs) for indices, rhs in rows])


class Cover(unittest.TestCase):
    def checked(self, p, incumbent):
        x = improve(p, incumbent)
        self.assertEqual(x, improve(p, incumbent))
        if x is None:
            return None
        self.assertEqual(len(x), len(p['names']))
        y = list(map(Fraction, x))
        for v, integer in zip(y, p['integer']):
            self.assertTrue(0 <= v <= 1 and (not integer or v.denominator == 1))
        for _, a, b in p['rows']:
            self.assertGreaterEqual(sum(c*v for c, v in zip(a, y)), b)
        if incumbent is not None:
            self.assertLess(sum(y), sum(map(Fraction, incumbent)))
        return y

    def test_half_cover_of_four_clique(self):
        # Three vertices cover every edge. Four halves cover them at cost 2.
        p = problem(5, range(4), [(pair, 1) for pair in combinations(range(4), 2)])
        incumbent = ['1', '1', '1', '0', '0']
        self.assertEqual(self.checked(p, incumbent), [Fraction(1, 2)]*4 + [0])
        p['integer'] = [True]*5
        self.assertIsNone(self.checked(p, incumbent))

    def test_random_multicover(self):
        r = Random(67)
        for n in [6, 10, 24]:
            p = problem(n, range(4), [(r.sample(range(n), 4), r.randint(1, 3)) for _ in range(n)])
            self.assertIsNotNone(self.checked(p, None))
            self.checked(p, ['1']*n)

    def test_rejects_out_of_scope(self):
        p = problem(3, [], [([0, 1], 1)])
        for patch in [dict(cost=[1, 1, 2]), dict(cost=[0]*3), dict(upper=[1, None, 1]),
                      dict(rows=[('L', [1, 1, 1], 1)]), dict(rows=[('G', [1, 2, 1], 1)]),
                      dict(rows=[('G', [1, 1, 1], Fraction(1, 2))])]:
            self.assertIsNone(improve(dict(p, **patch), None))
        self.assertIsNone(improve(problem(3, [], [([0, 1], 3)]), None))


if __name__ == '__main__':
    unittest.main()
