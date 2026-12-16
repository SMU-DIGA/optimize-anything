"""Offline sparse integer proposal tests. Only simplex integration needs highspy."""
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
from time import monotonic
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
sys.path.insert(0, str(ROOT / 'artifacts/architecture/highspy'))
from advance import mip
from advance.primal import branch, residual
from milp import check17
from milp.model import parse
from milp.verify import bound, decode, objective


RESIDUAL = b"""NAME tiny
ROWS
 N cost
 E a
 E b
COLUMNS
 s cost 1 a 1
 i a 5 b 2
 j a 3 b 5
 t cost 1 b 1
RHS
 rhs a 9 b 7
BOUNDS
 BV z i
 BV z j
ENDATA
"""
PARITY = b"""NAME tiny
ROWS
 N cost
 E a
COLUMNS
 x cost 1 a 1
 y a 2
RHS
 rhs a 1
BOUNDS
 BV z x
 BV z y
ENDATA
"""


class Proposals(unittest.TestCase):
    def test_residual_join_keeps_input_order(self):
        p = parse(RESIDUAL)
        trials = []
        residual(p, None, monotonic() + 1, trials.append)
        self.assertEqual(trials, [[1, 1, 1, 0]])
        self.assertEqual(objective(p, trials[0]), 1)
        residual(p, None, monotonic() - 1, trials.append)
        p['rows'][0][1][1] = F(1, 2)
        residual(p, None, monotonic() + 1, trials.append)
        self.assertEqual(len(trials), 1)

    def test_expired_and_size_limits(self):
        with patch.object(mip.dual, 'propose', side_effect=AssertionError):
            proof = mip.solve(parse(PARITY), monotonic() - 1, 28)
        self.assertTrue(all(v is None for v in proof.values()))
        self.assertIsNone(mip._tokens([10**2048]))

    def test_failed_proposals_preserve_box_and_checked_point(self):
        p = parse(RESIDUAL)
        steps = []

        def invalid(p, x, stop, offer):
            self.assertFalse(offer([0, 1, 1, 0]))  # First row misses its right side.
            self.assertFalse(offer([9, 0, 0, 7]))

        with (patch.object(mip.dual, 'propose', side_effect=OverflowError),
              patch.object(mip.primal, 'propose', return_value=[9, 0, 0, 7]),
              patch.object(mip.polish, 'improve', side_effect=invalid),
              patch.object(mip.refine, 'improve', side_effect=OverflowError),
              patch.object(mip.repair18, 'improve'),
              patch.object(mip.neighborhood19, 'improve'),
              patch.object(mip.bounds17, 'propose', return_value={'parity': [0]})):
            proof = mip.solve(p, monotonic() + 2, 28, lambda *v: steps.append(v))
        self.assertEqual([k for k, _ in steps], [26, 27])
        self.assertEqual([objective(p, decode(r['point'], 4)) for _, r in steps], [16, 1])
        self.assertEqual(proof, steps[-1][1])
        self.assertEqual(bound(p, decode(proof['prices'], 2)), 0)
        self.assertIsNone(proof['bound17'])


@unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'requires highspy')
class ContinuousSimplex(unittest.TestCase):
    def test_verified_parity_improves_bound_only_in_last_stage(self):
        p = parse(PARITY)
        steps = []
        proof = mip.solve(p, monotonic() + 5, 28, lambda *v: steps.append(v))
        for _, earlier in steps:
            self.assertEqual(bound(p, decode(earlier['prices'], 1)), 0)
            self.assertIsNone(earlier['bound17'])
        self.assertEqual(objective(p, decode(proof['point'], 2)), 1)
        self.assertEqual(check17.verify(p, proof['bound17']), 1)

    def test_general_integer_undo_and_continuous_recovery(self):
        # Down at the root costs 2 + 3/2. The restored sibling costs 3.
        p = parse(b"""NAME mixed
ROWS
 N c
 G r
COLUMNS
 x c 1 r 1
 y c 3 r 1
RHS
 rhs r 2.5
BOUNDS
 UI b x 4
ENDATA
""")
        saved, costs = deepcopy(p), []

        def offer(x):
            costs.append(objective(p, x))
            return True

        branch(p, None, monotonic() + 5, offer)
        self.assertEqual(costs, [F(7, 2), F(3)])
        self.assertEqual(p, saved)


if __name__ == '__main__':
    unittest.main()
