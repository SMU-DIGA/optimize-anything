"""Cross-check accelerated point and price replay against the rational kernel."""
from fractions import Fraction as F
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import exact56
from milp import verify


BASE = dict(cost=[F(3, 2)], offset=F(1, 3), integer=[True], lower=[-2], upper=[4],
            rows=[(F(-5, 3), {0: 1}, None)])


def sample(rng):
    """Build a feasible point, then choose signed prices independently."""
    def value():
        return F(rng.randint(-8, 8), rng.randint(1, 11))

    def interval(v):
        return (v - abs(value()) if rng.randrange(6) else None,
                v + abs(value()) if rng.randrange(6) else None)

    n = rng.randint(1, 10)
    integer = [rng.choice((True, False)) for _ in range(n)]
    x = [rng.randint(-5, 5) if flag else value() for flag in integer]
    lo, hi = zip(*(interval(v) for v in x))
    lattice = rng.choice((True, False))
    cost = [value() if flag or not lattice else 0 for flag in integer]
    rows, prices = [], []
    for _ in range(rng.randint(0, 10)):
        row = {j: value() for j in range(n) if rng.randrange(2)}
        a, b = interval(sum(x[j]*c for j, c in row.items()))
        rows.append((a, row, b))
        prices.append(value() if rng.randrange(3) else 0)
    p = dict(integer=integer, cost=cost, lower=lo, upper=hi, rows=rows, offset=value())
    return p, x, prices


class ExactReplay(unittest.TestCase):
    def test_random_sparse_models(self):
        rng = Random(56)
        finite = 0
        for i in range(500):
            p, x, y = sample(rng)
            with self.subTest(i=i):
                upper = exact56.objective(p, x)
                lower = exact56.bound(p, y)
                self.assertEqual(upper, verify.objective(p, x))
                self.assertEqual(lower, verify.bound(p, y))
                if lower is not None:
                    finite += 1
                    self.assertLessEqual(lower, upper)
        self.assertGreater(finite, 0)
        self.assertLess(finite, 500)

    def test_negative_lattice_and_continuous_cost(self):
        y = [F(3, 2)]
        self.assertEqual(exact56.bound(BASE, y), F(-7, 6))
        self.assertEqual(exact56.bound(dict(BASE, integer=[False]), y), F(-13, 6))
        self.assertEqual(exact56.objective(BASE, [-1]), F(-7, 6))

    def test_active_infinite_endpoints(self):
        self.assertIsNone(exact56.bound(BASE, [-1]))
        self.assertIsNone(exact56.bound(dict(BASE, lower=[None]), [0]))
        self.assertIsNone(exact56.bound(dict(BASE, upper=[None]), [2]))
        # Exactly zero residual on a free column needs neither endpoint.
        free = dict(BASE, lower=[None], upper=[None])
        self.assertEqual(exact56.bound(free, [F(3, 2)]), F(-7, 6))
        self.assertIsNone(exact56.bound(free, [F(3, 2) + F(1, 10**50)]))

    def test_invalid_points_and_vectors(self):
        for fn in (exact56.objective, exact56.bound):
            for vector in ([], [0, 0], [True], [0.0], ['0']):
                with self.subTest(fn=fn, vector=vector), self.assertRaisesRegex(ValueError, 'exact vector'):
                    fn(BASE, vector)
        for x, error in (([5], 'Outside domain'), ([F(1, 2)], 'Fractional integer'),
                         ([-2], 'Row violation')):
            with self.subTest(x=x), self.assertRaisesRegex(ValueError, error):
                exact56.objective(BASE, x)

    def test_excessive_denominators_delegate_without_rounding(self):
        tiny = F(1, 2**550 + 1)
        for p, x in ((dict(BASE, cost=[tiny]), [1]),
                     (dict(BASE, rows=[(tiny, {0: tiny}, tiny)]), [1])):
            with patch.object(verify, 'objective', wraps=verify.objective) as reference:
                actual = exact56.objective(p, x)
                reference.assert_called_once_with(p, x)
            self.assertEqual(actual, verify.objective(p, x))
        for p, y in ((BASE, [tiny]), (dict(BASE, cost=[tiny]), [0]),
                     (dict(BASE, lower=[tiny]), [0]),
                     (dict(BASE, rows=[(0, {0: tiny}, 1)]), [1])):
            with patch.object(verify, 'bound', wraps=verify.bound) as reference:
                actual = exact56.bound(p, y)
                reference.assert_called_once_with(p, y)
            self.assertEqual(actual, verify.bound(p, y))


if __name__ == '__main__':
    unittest.main()
