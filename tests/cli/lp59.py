"""Check v59 proposals against the independent Fraction implementation."""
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
from advance import check, lp, lp59, sparse56
from milp import verify


def model(cost, rows):
    n = len(cost)
    return dict(cost=list(map(F, cost)), integer=[False]*n, offset=F(-1, 7),
                lower=[F(0)]*n, upper=[None]*n, names=list(map(str, range(n))),
                rows=[(None if a is None else F(a), {j: F(v) for j, v in row.items()},
                       None if b is None else F(b)) for a, row, b in rows])


class Correction(unittest.TestCase):
    def test_rectangular_redundant_and_ranged_rows(self):
        p = model([2, 3, 0], [(1, {0: 3, 1: 2}, 1), (-2, {0: -6, 1: -4}, -2),
                              (F(1, 7), {1: 1}, F(1, 3)), (None, {2: 1}, 3)])
        p['upper'][2] = F(3)
        x = lp59.project(p, [1/5, 1/5 + 1e-9, 3 - 1e-10], monotonic() + 1)
        self.assertEqual(x[2], 3)
        self.assertEqual(3*x[0] + 2*x[1], 1)
        verify.objective(p, x)
        incompatible = F(1)-F(1, 10**20)
        p['rows'].append((incompatible, {0: F(3), 1: F(2)}, incompatible))
        self.assertIsNone(lp59.project(p, [0.2, 0.2, 3], monotonic() + 1))

    def test_no_tolerance_for_original_inequalities_or_boxes(self):
        p = model([1], [(1, {0: 3}, 1), (None, {0: 1}, F(1, 3)-F(1, 10**18))])
        self.assertIsNone(lp59.project(p, [1/3], monotonic() + 1))
        p['upper'][0] = p['rows'].pop()[2]
        self.assertIsNone(lp59.project(p, [1/3], monotonic() + 1))

    def test_random_sparse_systems_against_exact_product(self):
        rng = Random(59)
        for n in range(1, 20):
            x = [F(rng.randint(1, 50), 7) for _ in range(n)]
            equations = []
            for _ in range(n + 3):
                row = {j: F(rng.choice([-2, 1, 3]), 11) for j in range(n) if rng.randrange(3) == 0}
                b = sum(a*x[j] for j, a in row.items())
                equations.append((b, row, b))
            p = model([1]*n, equations)
            point = lp59.project(p, [float(v) for v in x], monotonic() + 1)
            self.assertIsNotNone(point)
            verify.objective(p, point)

    def test_expiry_budget_and_bad_proposals(self):
        p = model([1], [(1, {0: 1}, 1)])
        self.assertIsNone(lp59._correct({0: {0: F(1)}}, {0: F(1)}, [0], monotonic()+1, 0))
        self.assertIsNone(lp59.fallback(p, None, False, monotonic() - 1))
        for v in ([], [1, 2], [float('nan')], [float('inf')]):
            self.assertIsNone(lp59.project(p, v, monotonic() + 1))
        p['integer'][0] = True
        self.assertIsNone(lp59.project(p, [1], monotonic() + 1))
        self.assertIsNone(lp59.fallback(p, None, False, monotonic() + 1))

    def test_partial_endpoints_and_empty_box(self):
        p = model([1], [(1, {0: 3}, None)])
        numeric = SimpleNamespace(getObjectiveValue=lambda: 123.0)
        # A bad price would require an infinite endpoint. Keep the box bound.
        with patch.object(lp59, '_prices', return_value=[F(1)]), \
                patch.object(lp59, '_interior', side_effect=RuntimeError):
            proof = lp59.fallback(p, numeric, False, monotonic()+1)
        self.assertEqual(check.canonical(p, proof), (None, F(-1, 7)))
        p['cost'] = [F(-1)]
        self.assertIsNone(lp59.fallback(p, None, False, monotonic()+1))
        p['rows'] = [(F(1), {0: F(3)}, F(1))]
        proof = lp59.fallback(p, None, False, monotonic()+1)
        self.assertEqual(check.canonical(p, proof), (F(-1, 3)-F(1, 7), None))

    def test_keep_sparse_prices_and_recover_only_a_missing_point(self):
        p = model([1, 3], [(1, {0: 1, 1: 1}, 1)])
        stats = {}
        with patch.object(sparse56, '_relax', return_value=None):
            proof = sparse56.solve(p, monotonic()+1, stats)
        self.assertEqual(proof, dict(point=['1/2', '1/2'], prices=['0']))
        self.assertEqual(stats['recovery'], 'equal_shares')
        self.assertEqual(check.report(p, proof)['claim'], 'certified_global_gap')


@unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'optional numerical dependencies')
class Proposals(unittest.TestCase):
    def test_rejected_tiny_negative_basic_value_triggers_retry(self):
        import highspy as h
        # x - y = -6.5e-11. A basis with y at its lower bound would require x < 0.
        rhs = F(-65, 10**12)
        p = model([0, 1], [(rhs, {0: 1, 1: -1}, rhs)])
        solver = lp.solve_lp(p, monotonic()+2)
        basis = solver.getBasis()
        basis.col_status = [h.HighsBasisStatus.kBasic, h.HighsBasisStatus.kLower]
        solver.setBasis(basis)
        steps = []
        with patch.object(lp, 'solve_lp', return_value=solver):
            proof = lp.solve(p, monotonic()+2, 59, lambda *step: steps.append(step))
        self.assertEqual(steps, [(24, None), (25, None), (59, proof)])
        self.assertEqual(proof, dict(point=['0', str(-rhs)], prices=['-1']))
        self.assertEqual(check.report(p, proof)['claim'], 'exact_optimal')

    def test_scaled_basis_is_recovered_in_original_units(self):
        p = model([1], [(1, {0: 3}, None)])
        solver = lp.solve_lp(p, monotonic()+2)
        proof = lp59._rescale(p, solver, monotonic()+2)
        self.assertEqual(proof, dict(point=['1/3'], prices=['1/3']))
        self.assertEqual(check.canonical(p, proof), (F(4, 21), F(4, 21)))

    def test_interior_and_perturbed_dual_use_original_objective(self):
        p = model([1, 2], [(1, {0: 3, 1: 1}, 1)])
        solver = lp.solve_lp(p, monotonic()+3)
        lp._refine(solver, monotonic()+2)
        proof = lp59.fallback(p, solver, False, monotonic()+3)
        u, l = check.canonical(p, proof)
        self.assertEqual(verify.objective(p, list(map(F, proof['point']))), u)
        self.assertEqual(verify.bound(p, list(map(F, proof['prices']))), l)
        self.assertLess(l, F(4, 21))
        self.assertLessEqual(F(4, 21), u)
        self.assertLess(u-l, F(1, 1000))

    def test_large_continuous_basis_survives_sparse_dispatch(self):
        # Cross both the 1,024-column dive limit and the 16,384-row LP limit.
        # Snap-to-grid alone cannot represent the optimum with this denominator.
        p = model([1]*1025, [(1, {0: 1000003}, 1)] + [(0, {}, None)]*16384)
        from advance import search56
        stats = {}
        proof, _ = search56.solve(p, monotonic()+6, stats, False, {})
        self.assertEqual(stats['recovery'], 'basis')
        self.assertEqual(verify.objective(p, list(map(F, proof['point']))), F(1, 1000003)-F(1, 7))
        self.assertEqual(check.report(p, proof)['claim'], 'exact_optimal')


if __name__ == '__main__':
    unittest.main()
