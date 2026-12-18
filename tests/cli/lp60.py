"""Exercise v60 timing, active-set projection and the exact fallback."""
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import basis60, check, clock, lp, lp59
from milp import verify


def segment():
    return dict(cost=[F(1), F(2)], integer=[False]*2, offset=F(-1, 3),
                lower=[F(0)]*2, upper=[None]*2, rows=[(F(1), {0: F(1), 1: F(1)}, F(1))])


class Polishing(unittest.TestCase):
    def test_project_near_vertex_and_repair_equality(self):
        p = segment()
        x = lp59._polish(p, [.5, .5], [1, 1e-12], monotonic()+2)
        self.assertEqual(sum(x), 1)
        self.assertTrue(F(2, 3) < verify.objective(p, x) < F(2, 3) + F(1, 10**5))

    def test_back_away_if_a_nontight_row_is_violated(self):
        p = segment()
        p['rows'].append((F(1, 10000), {1: F(1)}, None))
        x = lp59._polish(p, [.5, .5], [1, 0], monotonic()+2)
        self.assertEqual(x[1], F(1, 2000))
        verify.objective(p, x)
        self.assertIsNone(lp59._polish(p, [.5, .5], [1, 0], monotonic()-1))
        self.assertIsNone(lp59._polish(p, [.5, .5], [float('nan'), 0], monotonic()+1))
        self.assertIsNone(lp59._polish(p, [.5, .5], [0], monotonic()+1))

    def test_invalid_price_and_failed_polish_use_old_proposals(self):
        p = segment()
        model = SimpleNamespace(getObjectiveValue=lambda: 2/3,
                                getSolution=lambda: SimpleNamespace(col_value=[1, 0]))
        with patch.object(lp59, '_prices', side_effect=[[F(2)], [F(1)]]) as prices, \
                patch.object(lp59, '_tight_point', side_effect=RuntimeError), \
                patch.object(lp59, '_interior', return_value=[F(1), F(0)]):
            z = lp59.fallback(p, model, False, monotonic()+2, tighten=True)
        self.assertEqual([call.kwargs['margin'] for call in prices.call_args_list], [1e-13, 1e-9])
        self.assertEqual(check.canonical(p, z), (F(2, 3), F(2, 3)))

    def test_large_basis_leaves_real_time_for_worker_replay(self):
        p = segment()
        with patch.object(lp, '_refine', return_value=None), \
                patch.object(lp, '_second', return_value=None), \
                patch.object(basis60, 'proof', return_value=None) as refine, \
                patch.object(clock, 'SCALE', 3):
            now = monotonic()
            self.assertIsNone(lp._large_basis(p, object(), now+5))
            refine.assert_not_called()
            self.assertIsNone(lp._large_basis(p, object(), now+8))
            self.assertAlmostEqual(refine.call_args.args[2], now+3, delta=.2)

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'optional numerical dependencies')
    def test_tightening_leaves_no_extra_row_on_original_solver(self):
        p = segment()
        model = lp.solve_lp(p, monotonic()+2)
        z = lp59.fallback(p, model, False, monotonic()+4, tighten=True)
        self.assertEqual(model.getNumRow(), len(p['rows']))
        u, l = check.canonical(p, z)
        self.assertLessEqual(l, F(2, 3))
        self.assertGreaterEqual(u, F(2, 3))
        self.assertLess(u-l, F(1, 10**6))


if __name__ == '__main__':
    unittest.main()
