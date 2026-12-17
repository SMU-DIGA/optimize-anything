"""Check v56 exact-cover exclusion against exhaustive binary assignments."""
from fractions import Fraction as F
from itertools import product
from math import lcm
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import cover56 as cover


def model(m, supports, costs, offset=0):
    n = len(costs)
    rows = [(1, {j: 1 for j, s in enumerate(supports) if (s >> i) & 1}, 1)
            for i in range(m)]
    return dict(rows=rows, cost=costs, offset=offset, integer=[True]*n,
                lower=[0]*n, upper=[1]*n)


def enumerate_covers(p):
    """Use the original rows and costs, independently of prices or scaling."""
    values = {}
    for x in product((0, 1), repeat=len(p['cost'])):
        if all(sum(x[j] for j in row) == 1 for _, row, _ in p['rows']):
            selected = tuple(j for j, bit in enumerate(x) if bit)
            values[selected] = sum(p['cost'][j] for j in selected)
    return values


class CoverExclusion(unittest.TestCase):
    def test_negative_residuals_and_identical_support(self):
        # All charges tie at zero. Only the last column beats -13/6.
        p = model(2, [1, 2, 3, 3], [F(-5, 2), F(1, 3), F(-3, 2), F(-7, 3)], F(-4, 5))
        y = [F(-3, 2), F(1, 2)]
        data = cover.Instance(p, y)
        self.assertEqual(data.scale, 6)
        self.assertEqual(data.cost, [-15, 2, -9, -14])
        self.assertEqual(data.supports, [1, 2, 3, 3])
        self.assertEqual(data.base, -24)
        self.assertEqual(data.charge, [0]*4)
        self.assertEqual(cover.exclude(data, -13)[0], [3])
        self.assertIsNone(cover.exclude(data, -14)[0])
        self.assertEqual(cover.verify(p, y, '-7/3'), F(-47, 15))
        with self.assertRaisesRegex(ValueError, 'Cheaper cover'):
            cover.verify(p, y, '-13/6')

    def test_strict_initial_and_remaining_budget(self):
        p = model(2, [1, 2, 3, 3], [1, 2, 3, 3])
        data = cover.Instance(p, [0, 0])
        # The joint columns tie the initial budget. The second singleton
        # ties the remaining budget after taking the first singleton.
        point, _, core = cover.exclude(data, 3)
        self.assertEqual(core, 2)
        self.assertIsNone(point)
        point, _, core = cover.exclude(data, 4)
        self.assertEqual(core, 4)
        self.assertIn(tuple(sorted(point)), enumerate_covers(p))

    def test_offset_and_lattice_rounding(self):
        p = model(2, [1, 2, 3], [-4, 2, 0], F(-2, 3))
        y = [0, F(1, 2)]
        # Raw -7/2 rounds up to -2 on the even cost lattice.
        self.assertEqual(cover.verify(p, y, '-7/2'), F(-8, 3))
        for token in ('-4', '-13/4', str(1 << 400)):
            with self.subTest(token=token), self.assertRaisesRegex(ValueError, 'threshold'):
                cover.verify(p, y, token)
        for token in ('-2/2', '1.0', None, 2):
            with self.subTest(token=token), self.assertRaises(ValueError):
                cover.verify(p, y, token)

    def test_conflicting_triangle(self):
        p = model(3, [3, 5, 6], [0, 0, 0])
        self.assertEqual(enumerate_covers(p), {})
        self.assertIsNone(cover.exclude(cover.Instance(p, [0]*3), 1)[0])

    def test_large_masks(self):
        m = 73
        p = model(m, [1 << i for i in range(m)], [1]*m)
        data = cover.Instance(p, [0]*m)
        self.assertIsNone(cover.exclude(data, m)[0])
        self.assertEqual(sorted(cover.exclude(data, m+1)[0]), list(range(m)))

    def test_invalid_domains_and_precision(self):
        p = model(1, [1], [1])
        with self.assertRaisesRegex(ValueError, 'Empty column'):
            cover.verify(model(1, [1, 0], [1, -1]), [0], '1')
        for bad in (dict(p, integer=[False]), dict(p, upper=[2]), dict(p, lower=[-1]),
                    dict(p, rows=[(1, {0: 2}, 1)]), dict(p, rows=[(0, {0: 1}, 1)]),
                    dict(p, rows=[(1, {}, 1)]), dict(p, rows=[])):
            with self.subTest(p=bad), self.assertRaisesRegex(ValueError, 'binary exact cover'):
                cover.Instance(bad, [0])
        for y in ([], [0, 1]):
            with self.assertRaises(ValueError):
                cover.Instance(p, y)
        for value in (F(1, 1 << 160), 1 << 200):
            with self.assertRaisesRegex(ValueError, 'precision'):
                cover.Instance(p, [value])
            with self.assertRaisesRegex(ValueError, 'precision'):
                cover.Instance(dict(p, cost=[value]), [0])

    def test_resource_exhaustion_cannot_certify(self):
        p = model(2, [1, 2, 3], [1, 2, 3])
        # A cheaper solution exists. No incomplete traversal may certify 4.
        with patch.object(cover, 'MAX_CORE', 2), self.assertRaisesRegex(ValueError, 'columns'):
            cover.verify(p, [0, 0], '4')
        for limit, value in (('MAX_NODES', 1), ('MAX_WORK', 0)):
            with self.subTest(limit=limit), patch.object(cover, limit, value):
                with self.assertRaises(cover.WorkLimit):
                    cover.verify(p, [0, 0], '4')

    def test_random_models_against_exhaustive_search(self):
        for seed in (56, 560967, 1729):
            rng = Random(seed)
            for case in range(100):
                m, n = rng.randint(1, 7), rng.randint(1, 10)
                supports = [rng.randrange(1, 1 << m) for _ in range(n)]
                for i in range(m):
                    supports[rng.randrange(n)] |= 1 << i
                costs = [F(rng.randint(-13, 13), rng.choice((1, 2, 3, 5, 7))) for _ in range(n)]
                y = [F(rng.randint(-11, 11), rng.choice((1, 2, 3, 5, 7))) for _ in range(m)]
                p = model(m, supports, costs, F(rng.randint(-5, 5), 11))
                with self.subTest(seed=seed, case=case):
                    self.check_thresholds(p, y)

    def check_thresholds(self, p, y):
        values = enumerate_covers(p)
        best = min(values.values(), default=None)
        data = cover.Instance(p, y)
        self.assertEqual(data.scale, lcm(*(v.denominator for v in p['cost'] + y)))
        step = F(1, data.scale)
        base = data.base * step
        targets = {base + step, base + 27}
        if best is not None:
            self.assertLessEqual(base, best)
            targets.update((best - step, best, best + step))
        for target in sorted(targets):
            with self.subTest(target=target):
                point, _, _ = cover.exclude(data, int(target * data.scale))
                cheaper = best is not None and best < target
                self.assertEqual(point is not None, cheaper)
                if cheaper:
                    selected = tuple(sorted(point))
                    self.assertIn(selected, values)
                    self.assertLess(values[selected], target)
                    with self.assertRaisesRegex(ValueError, 'Cheaper cover'):
                        cover.verify(p, y, str(target))
                elif target <= base:
                    with self.assertRaisesRegex(ValueError, 'threshold'):
                        cover.verify(p, y, str(target))
                else:
                    bound = cover.verify(p, y, str(target))
                    self.assertGreaterEqual(bound, p['offset'] + target)
                    if best is not None:
                        self.assertLessEqual(bound, p['offset'] + best)


if __name__ == '__main__':
    unittest.main()
