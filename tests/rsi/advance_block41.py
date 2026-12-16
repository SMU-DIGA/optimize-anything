"""Check joint neighborhoods against original rows, exhaustive choices and adverse proposals."""
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from itertools import product
from pathlib import Path
from random import Random
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import block41 as block, refit41, worker, check, large, dive39, flip39
from milp.verify import objective

NUMERIC = find_spec('numpy') and find_spec('highspy')


def route(q, fee):
    return dict(integer=[True, True, False], cost=[0, fee, 1], offset=0,
                lower=[0]*3, upper=[1, 1, q],
                rows=[(1, {0: 1, 1: 1}, 1), (0, {0: -q, 2: 1}, 0)])


class Joint(unittest.TestCase):
    def test_separation(self):
        for q in (F(1, 3), F(3), F(1007, 39)):
            p = route(q, 2*q)
            start = [0, 1, 0]
            saved = deepcopy(p)
            self.assertIsNone(block.improve(p, start, monotonic()+1, responses=False))
            trial = block.improve(p, start, monotonic()+1)
            self.assertEqual(trial, [1, 0, q])
            self.assertEqual(objective(p, trial), q)
            self.assertEqual(start, [0, 1, 0])
            self.assertEqual(p, saved)
            self.assertIsNone(block.improve(p, trial, monotonic()+1))
            self.assertIsNone(block.improve(p, start, 0))
            self.assertIsNone(block.improve(p, start, monotonic()+1, attempts=0))

    def test_unaffected_rows_cap_response(self):
        p = route(F(3), 9)
        p['rows'].append((None, {2: 1}, 2))
        self.assertIsNone(block.improve(p, [0, 1, 0], monotonic()+1))

    def test_exact_shared_cost_sign_and_domain(self):
        self.assertEqual(block.endpoint(-3, 7, False, -1, [(-3, -2, 1)]), F(2, 3))
        self.assertEqual(block.endpoint(-3, 7, True, 1, [(-3, -2, 1)]), 0)
        self.assertIsNone(block.endpoint(0, 2, True, -1, [(3, 1, 2)]))
        self.assertIsNone(block.endpoint(0, 2, False, 0, [(0, 1, None)]))

    @unittest.skipUnless(NUMERIC, 'optional NumPy')
    def test_joint_block_vs_enumeration(self):
        # A two-sided row with a signed continuous response, a private
        # integer response subject to another bound, and an integer row.
        rng = Random(4031)
        for _ in range(150):
            a, b, c = (rng.choice([-3, -1, 1, 2, 4]) for _ in range(3))
            cost = [F(rng.randint(-8, 8), rng.randint(1, 5)) for _ in range(4)]
            p = dict(integer=[True, True, True, False], cost=cost, offset=F(1, 5),
                     lower=[-2, 0, 0, -2], upper=[2, 3, 2, 3],
                     rows=[(F(-1, 2), {0:a, 1:b, 3:c}, F(7, 3)),
                           (None, {0:a, 2:-2}, 1), (None, {2:2}, 3),
                           (-3, {0:b, 1:-1}, 3)])
            feasible = []
            for x, y, z in product(range(-2, 3), range(4), range(3)):
                r = a*x+b*y
                for u in (-2, 3, (F(-1, 2)-r)/c, (F(7, 3)-r)/c):
                    try:
                        feasible.append(objective(p, [x, y, z, u]))
                    except ValueError:
                        pass
            g = block.Graph(p)
            for merge in (True, False):
                move = g.block([0]*4, [block._unit(p, j) for j in (0, 1)],
                               monotonic()+2, dict(layers=0), merge=merge)
                if feasible:
                    self.assertIsNotNone(move)
                    self.assertEqual(objective(p, [move[j] for j in range(4)]), min(feasible))
                else:
                    self.assertIsNone(move)

    @unittest.skipUnless(NUMERIC, 'optional continuous LP engine')
    def test_refit_and_budget(self):
        p = route(F(1, 3), 4)
        before = [0, 1, 0]
        self.assertEqual(refit41.improve(p, before, monotonic()+2), [1, 0, F(1, 3)])
        self.assertIsNone(refit41.improve(p, before, monotonic()+2, limit=1))
        self.assertIsNone(refit41.improve(p, before, 0))
        self.assertEqual(before, [0, 1, 0])

    def test_enabled_only_by_request_and_preserves_evidence(self):
        n = 3073
        raw = ('\n'.join(['NAME trial', 'ROWS', ' N C', ' E CHOICE', ' E LINK',
                 'COLUMNS', ' X CHOICE 1 LINK -3', ' Z CHOICE 1 C 6', ' Y LINK 1 C 1',
                 *(f' D{i} C 1' for i in range(n-3)), 'RHS', ' R CHOICE 1', 'BOUNDS',
                 ' BV B X', ' BV B Z', ' UP B Y 3', 'ENDATA', ''])).encode()
        def values(*xs):
            return list(xs) + [0]*(n-3)
        prior = dict(point=list(map(str, values(0, 1, 0))), prices=['0', '0'])
        with patch.object(large, 'solve', return_value=prior), \
                patch.object(flip39, 'improve', return_value=None), \
                patch.object(dive39, 'improve', return_value=None), \
                patch.object(block, 'improve', return_value=values(1, 0, 3)) as search, \
                patch.object(refit41, 'improve', return_value=values(1, 0, 0)):
            default = worker.solve(raw, monotonic(), trace=True)
            search.assert_not_called()
            self.assertNotIn('41', default['stages'])
            self.assertNotIn('joint', default)
            trial = worker.solve(raw, monotonic(), trace=True, joint=True)
            self.assertEqual(trial['joint'], dict(ran=True, before='6', improved_objective='3'))
            self.assertEqual(trial['stages']['40'][1], prior)
            self.assertEqual(trial['stages']['41'][1], 'final')
            verified = check.replay(raw, trial['bundle'])
            self.assertEqual((verified['objective'], verified['global_bound']), ('3', '0'))
