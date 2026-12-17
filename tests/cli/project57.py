"""Independent original-row checks for projected matching and completion."""
from fractions import Fraction as F
from importlib.util import find_spec
from itertools import permutations
import json
import os
from pathlib import Path
from random import Random
import subprocess
import sys
from time import monotonic
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/rsi'))
from advance import batch55, check, project57 as alg
from milp import verify

BINARY = Path(os.getenv('OA_BIN', ROOT/'target/debug/optimize-anything')).resolve()


def instance(costs, rows, continuous=0):
    n = len(costs)
    return dict(rows=rows, cost=list(map(F, costs)), lower=[0]*n, offset=F(2, 5),
                upper=[1]*(n-continuous)+[None]*continuous,
                integer=[True]*(n-continuous)+[False]*continuous)


def group(*idx):
    return 1, dict.fromkeys(idx, 1), 1


def accepted(p, points):
    def accept(x):
        if x is None:
            return False
        try:
            verify.objective(p, x)
        except ValueError:
            return False
        points.append(x.copy())
        return True
    return accept


class Projection(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(batch55, 'EXECUTABLE', str(BINARY))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_mixed_signs_membership_and_forced_zero(self):
        p = instance([1]*5, [group(0, 1), group(2, 3), (None, {0:2}, 1),
                             (None, {1:1, 2:1, 4:1}, 1), (1, {2:1, 3:-1}, 1)])
        cols, groups, request = alg.structure(p)
        self.assertEqual(cols, [1,2,3])
        self.assertEqual(request, dict(rows=[[0], [1,2]], conflicts=[[0,1]]))
        self.assertEqual(len(groups), 2)
        p['integer'][1] = False
        self.assertEqual(alg.structure(p)[0], [2,3])
        p['rows'].append((None, {2:1}, 0))
        p['rows'].append((None, {3:1}, 0))
        self.assertIsNone(alg.structure(p))

    def test_penalty_minimum_on_shared_rows(self):
        # Each side row touches one group. Compare all permutations, using
        # actual violations, without reusing the scoring formula as oracle.
        rng = Random(20057)
        for n in (2,3,4,5):
            groups = [group(*range(n*i,n*i+n)) for i in range(n)]
            groups += [group(*range(j,n*n,n)) for j in range(n)]
            sides = []
            for i in range(n):
                for _ in range(3):
                    row = {i*n+j:rng.choice([-2, -1, 2, 3]) for j in range(n)}
                    sides.append((rng.choice([None,-1,0]), row, rng.choice([0,1])))
            costs = [rng.randrange(-9,9) for _ in range(n*n)]
            p = instance(costs, groups+sides)
            cols, rows, req = alg.structure(p)
            end = monotonic()+2
            scores = alg._scores(p, cols, rows, [0]*len(cols), end)
            info = {}
            picked = alg._project(req, scores, end, info)
            self.assertEqual(info['method'], 'matching')
            def key(chosen):
                bad = sum(not verify.inside(sum(a for j,a in row.items() if j in chosen), lo, hi)
                          for lo,row,hi in sides)
                return bad, sum(costs[j] for j in chosen)
            assignments = [{i*n+j for i,j in enumerate(perm)} for perm in permutations(range(n))]
            self.assertIn(picked, assignments)
            self.assertEqual(key(picked), min(map(key, assignments)))

    def test_local_cover_is_not_a_full_witness(self):
        p = instance([0]*4, [group(0,1), group(2,3), (3,dict.fromkeys(range(4),1),None)])
        points, log = [], {}
        alg.propose(p, monotonic()+1, log, accepted(p, points))
        self.assertEqual(log['projection']['method'], 'cover')
        self.assertFalse(log['projection']['accepted'])
        self.assertEqual(points, [])
        with patch.object(alg, '_project', return_value=set()):
            alg.propose(p, monotonic()+1, log, accepted(p, points))
        self.assertFalse(points)
        self.assertIsNone(alg.attempt(p, monotonic()-1, {}, self.fail))

    def test_rational_repair_and_bounds(self):
        p = instance([1,2,0], [group(0,1), (1, {0:-1, 2:3}, None)], 1)
        x = alg._fill(p,[1,0,0],{0:1,1:0},monotonic()+1)
        self.assertEqual(x,[1,0,F(2,3)])
        verify.objective(p,x)
        p['upper'][2] = F(1,2)
        self.assertIsNone(alg._fill(p,[1,0,0],{0:1,1:0},monotonic()+1))
        p['rows'].append((None,{2:-4},-1))
        self.assertEqual(alg._corner(p)[2], F(1,4))

    def test_capacity_switches(self):
        p = instance([1,1,0,0,0,0], [group(2,3),group(4,5),
                     (None,{0:-4,2:3,4:2},0),(None,{1:-4,3:3,5:2},0)])
        cols, groups, _ = alg.structure(p)
        x = alg._pack(p,groups,cols,[0]*6,monotonic()+1)
        self.assertEqual(verify.objective(p,x), F(12,5))

    def test_flow_candidate_checks_capacity_and_extra_rows(self):
        p = instance([1,1,0,0], [(-3,{2:-1},-3),(1,{2:1,3:-1},1),(2,{3:1},2),
                     (None,{0:-3,2:1},0),(None,{1:-2,3:1},0)], 2)
        x = alg._flow(p,monotonic()+1)
        self.assertEqual(x,[1,1,3,2])
        verify.objective(p,x)
        p['rows'].append((None,{0:1,1:1},1))
        self.assertFalse(accepted(p,[])(alg._flow(p,monotonic()+1)))

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'continuous LP dependencies')
    def test_lp_completion_with_projection_fixed(self):
        p = instance([2,1,0,0], [group(0,1), (1,{2:1,3:1},1),(0,{2:1,3:-2},0)], 2)
        points = []
        self.assertTrue(alg._complete(p,{0:1,1:0},monotonic()+2,{},accepted(p,points)))
        self.assertEqual(points,[[1,0,F(2,3),F(1,3)]])
        self.assertFalse(alg._complete(p,{0:1,1:1},monotonic()+2,{},self.fail))

    def test_cli_replay_and_tampering(self):
        mps = ROOT/'docs/rsi-v57/ring.mps'
        out = json.loads(subprocess.check_output(
            [BINARY, 'solve', mps, '--rsi-trace', '--json'], timeout=15))
        self.assertEqual(out['stages']['57'][1], 'final')
        self.assertEqual(out['result']['proposal'], 'supported_matching')
        cert = out['bundle']
        self.assertEqual(set(cert['evidence']), {'point','prices'})
        self.assertEqual(check.replay(mps.read_bytes(),cert)['claim'], 'exact_integer_optimal')
        cert['evidence']['point'] = ['0']*16
        with self.assertRaises(ValueError):
            check.replay(mps.read_bytes(),cert)


if __name__ == '__main__':
    unittest.main()
