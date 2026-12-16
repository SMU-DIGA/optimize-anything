"""Differential tests for bounded, dual-guided packing neighborhoods."""
from fractions import Fraction as F
from importlib.util import find_spec
from itertools import product
from math import inf
from pathlib import Path
from random import Random
import sys
from unittest import TestCase, skipUnless

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rsi'))
from advance import coreprimal54 as search
from milp.verify import objective


def packing(profits, resources):
    n = len(profits)
    return dict(cost=[-p for p in profits], lower=[0]*n, upper=[1]*n, integer=[True]*n,
                offset=F(7, 3), rows=[(None, dict(enumerate(a)), b) for a, b in resources])


class Guards(TestCase):
    def test_deadline_and_rejected_inputs(self):
        p = packing([1, 2], [([1, 1], 1)])
        self.assertIsNone(search.propose(p, 0, [1], {}))
        for prices in ([], [-1], [1, 2]):
            self.assertIsNone(search.propose(p, inf, prices, {}))
        for q in (dict(p, integer=[True, False]), dict(p, cost=[F(-1, 2), -1]),
                  dict(p, rows=[(0, {0: 1}, 1)]), dict(p, lower=[1, 0]),
                  dict(p, rows=[(None, {0: -1}, 1)])):
            self.assertIsNone(search.propose(q, inf, [1], {}))


@skipUnless(find_spec('numpy'), 'optional NumPy dependency')
class Neighborhood(TestCase):
    def test_complete_small_sides_equal_enumeration(self):
        rng = Random(547)
        for size in range(1, 12):
            for trial in range(8):
                m = rng.randint(1, 5)
                rows = [([rng.randrange(0, 6) for _ in range(size)], rng.randrange(0, 3*size))
                        for _ in range(m)]
                c = [rng.randrange(0, 20) for _ in range(size)]
                p = packing(c, rows)
                y = [F(rng.randrange(6), rng.randrange(1, 5)) for _ in rows]
                candidate = search.propose(p, inf, y, {})
                self.assertTrue(all(type(v) is int and v in (0, 1) for v in candidate))
                best = max(sum(a*b for a,b in zip(c,x))
                           for x in product(range(2), repeat=size)
                           if all(sum(a*b for a,b in zip(x,r)) <= cap for r,cap in rows))
                self.assertEqual(objective(p,candidate), p['offset']-best, (size, trial))

    def test_coarse_masks_refine_invalid_leading_partners(self):
        import numpy as np
        free = np.array([10, 10])
        # A rounded-up prefix can include columns beyond the capacity.
        right = np.array([[i, i, 0] for i in range(70)])
        left = np.array([[12, 0, 0], [13, 4, 0], [50, 12, 0]])
        pair = search._join(np, left, right, free, -1, inf)
        self.assertEqual(pair, (0, 10, 22))
        self.assertIsNone(search._join(np, left, right, free, 22, inf))

    def test_labels_are_lowest_penalty_subsets(self):
        import numpy as np
        weights = np.array([0, 0, 1, 3, 4, 6, 8, 10], float)
        changes = np.arange(-8, 8).reshape(8, 2)
        for k in (1, 3, 17, 64, 256):
            bits, activity = search._labels(np, weights, changes, k, inf)
            masks = (bits[:, None] >> np.arange(8, dtype=np.uint64)) & 1
            np.testing.assert_array_equal(activity, masks.astype(np.int64) @ changes)
            all_masks = (np.arange(256)[:, None] >> np.arange(8)) & 1
            np.testing.assert_array_equal(masks @ weights, np.sort(all_masks @ weights)[:k])

    def test_wide_activity_and_grouped_search(self):
        # 32-bit activity overflows here. Each side exceeds the warm-up size.
        p = packing([10**9]*28, [([10**9]*28, 10**9)])
        stats = {}
        x = search.propose(p, inf, [1], stats)
        self.assertEqual(objective(p,x),p['offset']-10**9)
        self.assertEqual(stats['labels'], [16384,16384])
        self.assertGreater(stats['joins'],1)
