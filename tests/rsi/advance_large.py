"""Synthetic controls for batch diving, exact row propagation, and the expanded panel."""
from fractions import Fraction as F
from importlib.util import find_spec
from itertools import product
from pathlib import Path
from random import Random
import sys
from time import monotonic
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rsi'))
from advance import check, large, panel, propagate
from milp.verify import objective


def problem(lo, hi, rows, flags=None):
    n = len(lo)
    return dict(cost=[F(1)]*n, offset=F(0), lower=lo, upper=hi,
                names=list(map(str,range(n))), integer=flags or [True]*n, rows=rows)


class Domains(unittest.TestCase):
    def test_both_signs_and_open_ends(self):
        p = problem([None,F(0)], [None,F(1)], [
            (F(0), {0:F(-1),1:F(1)}, None),
            (None, {0:F(-2)}, F(-3))])
        self.assertTrue(propagate.verify(p, propagate.RULE))
        p['upper'][1] = F(2)
        self.assertEqual(objective(p,[2,2]),4)
        with self.assertRaises(ValueError):
            propagate.verify(p, propagate.RULE)

    def test_mixed_rows_do_not_force_integrality(self):
        row = (F(1,3), {0:F(2,3),1:F(-4,3)}, F(1,3))
        p = problem([F(0),F(0)],[F(1),F(1)], [row])
        self.assertEqual(propagate.propose(p,monotonic()+1),propagate.RULE)
        p['integer'][1] = False
        self.assertEqual(objective(p,[1,F(1,4)]),F(5,4))
        self.assertIsNone(propagate.propose(p,monotonic()+1))
        self.assertIsNone(propagate.propose(p,monotonic()-1))

    def test_against_exact_domain_enumeration(self):
        rng = Random(36)
        found = 0
        for _ in range(250):
            rows = []
            for _ in range(3):
                coefs = {k:F(rng.randint(-3,3),rng.randint(1,3)) for k in range(3)}
                rhs = F(rng.randint(-5,5),rng.randint(1,3))
                rows.append((rhs if rng.randrange(2) else None, coefs, rhs+rng.randrange(4)))
            p = problem([F(-1)]*3,[F(1)]*3,rows)
            cert = propagate.propose(p,monotonic()+1)
            if cert:
                found += 1
                self.assertTrue(propagate.verify(p,cert))
                for x in product(range(-1,2),repeat=3):
                    with self.assertRaises(ValueError):
                        objective(p,list(x))
        self.assertGreater(found,50)

    def test_frozen_dimension_selection(self):
        self.assertEqual(len(panel.additional()),31)
        self.assertTrue(panel.additional().keys().isdisjoint(panel.cases()))

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'optional continuous LP solver')
    def test_fractional_basis_and_rounded_box(self):
        # Two mutually exclusive choices. Both an all-zero and an all-one
        # assignment violate rows. The relaxation can use a half unit.
        p = problem([F(0)]*3,[F(1)]*3,[(F(1),{0:F(2),1:F(2)},F(2)),
                                      (F(1,3),{2:F(1)},F(1,3))],[True,True,False])
        witness = large.solve(p,monotonic()+3)
        answer = check.report(p,witness)
        self.assertEqual(answer['objective'],'4/3')
        self.assertLessEqual(F(answer['global_bound']), F(answer['objective']))


if __name__=='__main__':
    unittest.main()
