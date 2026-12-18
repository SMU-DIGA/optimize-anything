"""Offline tests for large sparse continuous proposals and exact price rays."""
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
from random import Random
import sys
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import sparse56 as solver
from milp import verify


def model(cost, lower, upper, rows, integer=None):
    return dict(cost=cost, lower=lower, upper=upper, rows=rows, offset=F(3, 7),
                integer=integer or [False] * len(cost))


class PriceRay(unittest.TestCase):
    def scale(self, p, w):
        return solver.best_scale(p, w, monotonic() + 2)

    def test_shared_hinge_and_negative_row_price(self):
        # The first two columns change endpoints at the same t = 1/3.
        p = model([1, 2, 2], [0, 0, 0], [1, 1, 1],
                  [(None, {0: -3, 1: -6, 2: -1}, -5)])
        self.assertEqual(self.scale(p, [-1]), F(1, 3))
        self.assertEqual(self.scale(p, [-9]), F(1, 27))
        self.assertIsNone(self.scale(p, [1]))

    def test_missing_endpoints(self):
        # Lower-only x and upper-only y constrain t to [1/2, 2/3].
        p = model([2, 1], [0, None], [None, 3], [(1, {0: 3, 1: 2}, None)])
        self.assertEqual(self.scale(p, [1]), F(1, 2))
        p['rows'][0] = (7, {0: 3, 1: 2}, None)
        self.assertEqual(self.scale(p, [1]), F(2, 3))
        p['lower'][0] = None  # Free x requires exactly zero residual.
        self.assertEqual(self.scale(p, [1]), F(2, 3))
        p['cost'][1] = 2
        self.assertIsNone(self.scale(p, [1]))
        self.assertIsNone(self.scale(p, [0]))

    def test_exhaustive_breakpoints(self):
        """Compare to the reference bound at every hinge and interval endpoint."""
        rng = Random(56)
        for _ in range(400):
            n, m = rng.randint(1, 10), rng.randint(1, 4)
            def draw():
                return F(rng.randint(-8, 8), rng.randint(1, 7))
            x = [draw() for _ in range(n)]
            cost = [draw() for _ in x]
            lo = [v - abs(draw()) if rng.randrange(4) else None for v in x]
            hi = [v + abs(draw()) if rng.randrange(4) else None for v in x]
            rows, w, v = [], [], [F(0)] * n
            for i in range(m):
                a = {j: draw() for j in range(n) if rng.randrange(3)}
                rhs = sum(a[j] * x[j] for j in a)
                rows.append((rhs - abs(draw()), a, rhs + abs(draw())))
                w.append(rng.randint(-3, 3))
                for j in a:
                    v[j] += w[-1] * a[j]
            p = model(cost, lo, hi, rows)
            knots = {F(0), F(1)} | {c / a for c, a in zip(cost, v) if a and c * a > 0}
            def evaluate(t):
                return verify.bound(p, [t * z for z in w])
            candidates = [b for t in knots if (b := evaluate(t)) is not None]
            best = self.scale(p, w)
            if candidates:
                self.assertIsNotNone(best)
                self.assertEqual(evaluate(best), max(candidates))
            else:
                self.assertIsNone(best)

    def test_expired_and_excessive_denominator(self):
        p = model([1], [0], [1], [(1, {0: F(1, 10**60)}, None)])
        self.assertIsNone(self.scale(p, [1]))
        self.assertIsNone(solver.solve(p, monotonic() - 1, {}))
        self.assertIsNone(solver.best_scale(p, [1], monotonic() - 1))


class Witnesses(unittest.TestCase):
    def test_partial_simplex_vector_can_only_propose(self):
        # Timeout directions and primal guesses do not need solver validity.
        # Recompute against the original model, rejecting the invalid point.
        p = model([1, 3], [0, 0], [1, 1], [(1, {0: 2, 1: -1}, None),
                                             (None, {0: 2, 1: 1}, 2)], [True, True])
        sol = SimpleNamespace(row_dual=[0.01, 5.0], col_value=[0, 1],
                              value_valid=False, dual_valid=False)
        with patch.object(solver, '_relax', return_value=SimpleNamespace(getSolution=lambda: sol)):
            out = solver.solve(p, monotonic() + 3, {})
        self.assertIsNone(out['point'])
        self.assertEqual(out['prices'], ['1/2', '0'])
        self.assertEqual(verify.bound(p, verify.decode(out['prices'], 2)), p['offset'] + 1)

    def test_signed_prefix_with_fractional_endpoints(self):
        p = model([3, 2, -5, -1], [0] * 4, [1] * 4,
                  [(F(1, 3), {0: F(1, 2), 1: -1, 2: 1}, F(2, 3)),
                   (None, {2: 1, 3: 1}, 1)], [True] * 4)
        # Prefix lengths 1 and 3 are feasible. The cheaper one uses three bits.
        x = solver._prefix(p, [0.9, 0.7, 0.6, 0.2], monotonic() + 1)
        self.assertEqual(x, [1, 1, 1, 0])
        self.assertEqual(verify.objective(p, x), p['offset'])

    def test_mixed_free_zero_point(self):
        p = model([1, 0], [None, None], [None, None], [(0, {0: 1}, 0)], [True, False])
        with patch.object(solver, '_relax', return_value=None):
            self.assertEqual(solver.solve(p, monotonic() + 3, {}),
                             dict(point=['0', '0'], prices=['1']))
            # A cost on the unconstrained coordinate still allows a point only.
            p['cost'].reverse()
            self.assertEqual(solver.solve(p, monotonic() + 3, {}),
                             dict(point=['0', '0'], prices=None))

    def test_no_finite_price_or_point(self):
        p = model([-1], [0], [None], [(2, {0: 1}, None)], [True])
        with patch.object(solver, '_relax', return_value=None):
            self.assertIsNone(solver.solve(p, monotonic() + 3, {}))

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'continuous LP unavailable')
    def test_large_mixed_relaxation_independent_replay(self):
        n = 8193
        p = model([1, 2] + [0] * (n - 2), [0] * n, [1] * n,
                  [(F(3, 2), {0: 1, 1: 1}, None)], [True, False] + [True] * (n - 2))
        stats = {}
        out = solver.solve(p, monotonic() + 5, stats)
        self.assertTrue(stats['ray'])
        self.assertEqual(stats['lp_calls'], 1)
        self.assertEqual(verify.bound(p, verify.decode(out['prices'], 1)), p['offset'] + 2)
        self.assertEqual(verify.objective(p, verify.decode(out['point'], n)), p['offset'] + 2)

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'continuous LP unavailable')
    def test_dive_does_not_leak_restricted_bound(self):
        # Relaxed x=2/3 gives 4/3. Fixing x=1 improves the point to 2.
        p = model([2, 5], [0, 0], [1, 1], [(2, {0: 3, 1: 2}, None)], [True, False])
        stats = {}
        out = solver.solve(p, monotonic() + 5, stats)
        self.assertGreater(stats['lp_calls'], 1)
        self.assertLessEqual(stats['lp_calls'], solver.MAX_LP_CALLS)
        self.assertEqual(verify.bound(p, verify.decode(out['prices'], 1)), p['offset'] + F(4, 3))
        self.assertEqual(verify.objective(p, verify.decode(out['point'], 2)), p['offset'] + 2)


if __name__ == '__main__':
    unittest.main()
