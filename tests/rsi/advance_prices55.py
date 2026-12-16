"""Coverage and safety checks for optional LP proposals on packing tails."""
from fractions import Fraction
from importlib.util import find_spec
from itertools import product
from math import inf
from pathlib import Path
from random import Random
import sys
from unittest import TestCase, skipUnless

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rsi'))
from advance import prices55 as prices


def tiny():
    return dict(cost=[-4, -3, -1], lower=[0]*3, upper=[1]*3, integer=[True]*3,
                rows=[(None, {0: 2, 1: 3, 2: 3}, 4)], offset=Fraction(7, 3))


class PriceGuards(TestCase):
    def test_invalid_or_empty_search(self):
        for weights in ([], [-1], [1, 2], [1.0], [True], [10**9+1]):
            self.assertEqual(prices.propose(tiny(), weights, inf, width=1), [])
        for options in (dict(width=0), dict(width=3), dict(width=1, target=7),
                        dict(width=1, target=-1), dict(width=1, limit=0)):
            self.assertEqual(prices.propose(tiny(), [10**6], inf, **options), [])
        self.assertEqual(prices.propose(tiny(), [10**6], 0, width=1), [])
        p = dict(tiny(), integer=[False]*3)
        self.assertEqual(prices.propose(p, [10**6], inf, width=1), [])


@skipUnless(find_spec('numpy'), 'optional NumPy dependency')
class TailSampling(TestCase):
    def test_all_small_prefixes_against_enumeration(self):
        import numpy as np
        rng = Random(55)
        for depth in range(1, 9):
            for _ in range(5):
                r = np.array([[rng.randint(-5, 5) for _ in range(depth)] for _ in range(4)])
                gaps = np.array([rng.randint(0, 16) for _ in range(4)])
                expected = {x for x in product((0, 1), repeat=depth)
                            if all(sum(max(0, a)-a*z for a, z in zip(row, x)) <= gap
                                   for row, gap in zip(r, gaps))}
                points = prices._sample(np, np.random.default_rng(0), r, gaps, depth, inf)
                self.assertEqual(set() if points is None else set(map(tuple, points)), expected)

    @skipUnless(find_spec('highspy'), 'optional continuous LP dependency')
    def test_price_excludes_tail_but_keeps_improving_completions(self):
        # Root price 1 gives an upper bound of 4 on x0=x2=0. Reoptimizing
        # the free item yields price 0 and a new bound of 3 instead.
        p = tiny()
        scale = 10**6
        stats = dict(lp_calls=1)
        pool = prices.propose(p, [scale], inf, width=1, target=4, stats=stats)
        self.assertTrue(2 < stats['lp_calls'] <= 234)
        self.assertIn([0], pool)
        self.assertNotIn([scale], pool)
        self.assertEqual(len(set(map(tuple, pool))), len(pool))
        self.assertEqual(len(prices.propose(p, [scale], inf, width=1, target=4, limit=1)), 1)
        for y, in pool:
            self.assertTrue(type(y) is int and 0 <= y <= 10**9)
            for a, b, c in product((0, 1), repeat=3):
                if 2*a+3*b+3*c <= 4:
                    upper = (4*a+c)*scale + (4-2*a-3*c)*y + max(0, 3*scale-3*y)
                    self.assertGreaterEqual(upper, (4*a+3*b+c)*scale)
