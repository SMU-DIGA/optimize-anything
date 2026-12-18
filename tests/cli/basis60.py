"""Check signed digit refinement and original-coordinate witness recovery."""
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import basis60, check, lp
from milp import verify


def small():
    # Minimize x - y + 1/4. At the optimum y = 2, x = 1/3 and
    # the second constraint has a nonzero basic slack.
    return dict(cost=[F(1), F(-1)], offset=F(1, 4), integer=[False]*2,
                lower=[F(0), F(0)], upper=[None, F(2)],
                rows=[(F(3), {0: F(3), 1: F(1)}, None), (None, {0: F(1)}, F(4))])


class Basis(unittest.TestCase):
    def test_signed_digits_and_resource_limits(self):
        base = 1 << basis60._BITS
        self.assertEqual(basis60._fold([-1, 7, -8]), -base**2 + 7*base - 8)
        p = small()
        self.assertIsNone(basis60.proof(p, object(), monotonic()-1))
        self.assertIsNone(basis60.proof(p, None, monotonic()+1))
        with patch.object(basis60, '_MAX_NNZ', 2):
            self.assertIsNone(basis60.proof(p, object(), monotonic()+1))
        p['integer'][0] = True
        self.assertIsNone(basis60.proof(p, object(), monotonic()+1))

    def test_order_slacks_and_rejection_of_wrong_reconstruction(self):
        states = SimpleNamespace(kBasic=0, kLower=1, kUpper=2)
        basis = SimpleNamespace(valid=True, col_status=[0, 2], row_status=[1, 0])
        solver = SimpleNamespace(getBasis=lambda: basis,
                                 getBasicVariables=lambda: (0, SimpleNamespace(tolist=lambda: [-2, 0])),
                                 getBasisSolve=None, getBasisTransposeSolve=None)
        api = SimpleNamespace(HighsBasisStatus=states, HighsStatus=SimpleNamespace(kOk=0))
        with patch.dict(sys.modules, highspy=api):
            rows, rhs, costs, x = basis60._system(small(), basis, [-2, 0])
            self.assertEqual(rows, [{1: 3}, {0: 1, 1: 1}])
            self.assertEqual((rhs, costs, x), ([1, 0], [0, 1], [0, 2]))
            for point, prices in ((F(1, 3)-F(1, 10**50), F(1, 3)), (F(1, 3), F(0))):
                with patch.object(basis60, '_solve', side_effect=([-point, point], [prices, F(0)])):
                    self.assertIsNone(basis60.proof(small(), solver, monotonic()+1))


@unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'optional numerical dependencies')
class Numeric(unittest.TestCase):
    def test_original_endpoints_and_offset(self):
        p = small()
        model = lp.solve_lp(p, monotonic()+2)
        result = basis60.proof(p, model, monotonic()+3)
        self.assertEqual(result, dict(point=['1/3', '2'], prices=['1/3', '0']))
        self.assertEqual(check.canonical(p, result), (F(-17, 12), F(-17, 12)))

    def test_denominators_exceed_old_sparse_factor_limit(self):
        n = 261
        rows = [(F(1), {i: F(10003), **({i-1: F(-1)} if i else {})}, F(1)) for i in range(n)]
        p = dict(cost=[F(0)]*(n-1)+[F(1)], offset=F(0), integer=[False]*n,
                 lower=[F(0)]*n, upper=[None]*n, rows=rows)
        model = lp.solve_lp(p, monotonic()+2)
        result = basis60.proof(p, model, monotonic()+5)
        value = (1-F(1, 10003)**n)/10002
        self.assertGreater(value.denominator.bit_length(), 3000)
        self.assertEqual(verify.objective(p, list(map(F, result['point']))), value)
        self.assertEqual(verify.bound(p, list(map(F, result['prices']))), value)


if __name__ == '__main__':
    unittest.main()
