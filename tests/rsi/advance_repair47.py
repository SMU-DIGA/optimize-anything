"""Exact basis reconstruction requires no numerical solver for these checks."""
from fractions import Fraction as F
from math import inf
from pathlib import Path
from random import Random
import sys
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rsi'))
from advance import repair47, tree43


class Repair(TestCase):
    def test_signed_free_columns_and_offset(self):
        p = dict(cost=[F(-7, 2), F(5, 3), -8], lower=[None, None, -1], upper=[None, None, 3],
                 integer=[False, False, True], offset=F(-23, 5),
                 rows=[(F(2, 3), {0: 2, 1: -1}, F(2, 3)), (-3, {0: 1, 1: 2}, -3)])
        seed = [['0', '-1'], ['1', '1']]
        self.assertRaises(ValueError, tree43.priced, p, seed)
        candidate = repair47._correct(p, {0, 1}, {0, 1}, seed, None, inf)
        self.assertEqual(candidate, [['0', '-26/15'], ['1', '-1/30']])
        lower = tree43.priced(p, candidate)
        x = [F(-1, 3), F(-4, 3), 3]
        self.assertEqual(lower, p['offset'] + sum(a*b for a, b in zip(x, p['cost'])))
        for floor, deadline in [(lower, inf), (lower+1, inf), (-inf, 0)]:
            self.assertIsNone(repair47._correct(p, {0, 1}, {0, 1}, seed, floor, deadline))

    def test_only_affected_components_and_fallback(self):
        source = {0: {0: 1}, 1: {1: 1, 2: 3}, 2: {2: -1}}
        self.assertEqual(repair47._components({0, 1, 2}, source, {0: 1, 1: 1}, [1, 1, 4]),
                         {1: {1: 1}, 2: {1: 3, 2: -1}})
        # Inconsistent hint on the bounded axis. A separately reconstructed
        # free axis is sufficient for an independently valid finite bound.
        p = dict(cost=[2, 1], lower=[None, -1], upper=[None, 2], integer=[False, True], offset=0,
                 rows=[(3, {0: 3}, 3), (0, {}, None)])
        proposal = repair47._correct(p, {0, 1}, {0, 1}, [], -inf, inf)
        self.assertEqual(tree43.priced(p, proposal), 1)
        self.assertIsNone(repair47._correct(p, {0}, {0, 1}, [], -inf, inf))
        p['rows'][0] = (None, {0: 3}, 3)
        self.assertIsNone(repair47._correct(p, {0}, {0}, [], -inf, inf))

    def test_degenerate_and_bounded_work(self):
        system = {0: {0: 1, 1: 1}, 1: {0: 2, 1: 2}}
        self.assertIsNone(repair47._solve(system, [1, 3], {}, inf))
        self.assertIsNone(repair47._solve(system, [1, 2], {}, inf, budget=1))
        self.assertIsNone(repair47._solve(system, [1, 2], {}, 0))
        self.assertEqual(repair47._solve(system, [1, 2], {0: F(1, 2)}, inf), {0: 1})
        self.assertIsNone(repair47._solve({0: {0: F(1, 2**520)}}, [1], {}, inf))
        self.assertIsNone(repair47._solve({0: {0: 1}}, [2**390], {}, inf))

    def test_random_sparse_rational_elimination(self):
        rng = Random(47007)
        for n in range(2, 25):
            solution = [F(rng.randrange(-13, 14), rng.randrange(1, 7)) for _ in range(n)]
            equations = {}
            for j in range(n):
                row = {i: F(rng.choice([-1, 1]), rng.randrange(1, 7)) for i in range(n)
                       if i != j and rng.randrange(4) == 0}
                row[j] = n  # strict diagonal dominance
                equations[j] = row
            rhs = [sum(solution[i]*v for i, v in row.items()) for row in equations.values()]
            self.assertEqual(repair47._solve(equations, rhs, {}, inf), dict(enumerate(solution)))
