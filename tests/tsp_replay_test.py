"""Negative cases and a separate exhaustive check of the v20–21 proof rules."""
from collections import Counter
from copy import deepcopy
from itertools import combinations, permutations
from pathlib import Path
from random import Random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools/rsi'))
from tsp20.panel import models
from tsp20.replay import STAGES, check_trial, decision, schedule
from tsp20.verify import branching, check, one_tree

C = [[0,3,2,6],[3,0,3,5],[2,3,0,4],[6,5,4,0]]
T = [0,1,3,2]


def node(n=4):
    return dict(scale=1, prices=[0]*n, cuts=[], blossoms=[], split=None)


class Certificate(unittest.TestCase):
    def test_assignment_and_cycle(self):
        w = dict(tour=T, row_dual=[2,3,2,4], col_dual=[0]*4)
        self.assertEqual(check(C, 'base', w), (14, 11))
        for change in (dict(tour=[0,1,3,1]),dict(tour=T[:-1]),dict(tour=[False,1,3,2]),
                       dict(row_dual=[3,3,2,4]),dict(cost=1)):
            with self.assertRaises(ValueError):
                check(C, 'base', dict(w, **change))

    def test_tree_and_bad_node(self):
        w = dict(root=0,scale=1,penalties=[0]*4)
        self.assertEqual(one_tree(C,w), 12)
        for change in (dict(scale=0),dict(root=True),dict(root=4),dict(penalties=[0,1,2])):
            with self.assertRaises(ValueError):
                one_tree(C,dict(w, **change))
        bad = [
            dict(blossoms=[[[0],[[0,1],[0,2]],1]]),  # even
            dict(blossoms=[[[0],[[0,1],[0,1],[0,2]],1]]),  # repeated
            dict(blossoms=[[[0],[[1,2]],1]]),  # both endpoints outside
            dict(blossoms=[[[0],[[0,2]],-1]]),
            dict(cuts=[[[0,0],4]]),dict(cuts=[[[1,2],-1]]),dict(split=[0,1,node()]),
            dict(split=[0,1,dict(node(),split=[0,1,node(),node()]),node()]),
            dict(prices=[1.0]*4),dict(scale=-1),dict(split=[1,4,node(),node()])]
        for change in bad:
            with self.assertRaises(ValueError):
                branching(C,dict(node(),**change))

    def test_minimum_over_children(self):
        # A favorable right child alone cannot raise the lower bound.
        self.assertEqual(branching(C, dict(node(),split=[0,1,node(),node()])), 0)
        strong = dict(node(), prices=[1]*4)
        self.assertEqual(branching(C, dict(strong,split=[0,1,node(),node()])), 8)
        self.assertEqual(branching(C, dict(node(),split=[0,1,strong,strong])), 8)

    def test_arbitrary_prices_on_enumerated_tours(self):
        rng = Random(1921)
        for n in range(4,9):
            vertices = list(range(n))
            for _ in range(6):
                c = [[0]*n for _ in vertices]
                for i,j in combinations(vertices,2):
                    c[i][j] = c[j][i] = rng.randrange(1,80)
                def price():
                    side = sorted(rng.sample(vertices,rng.randint(2,n-2)))
                    cross = [(a,b) for a,b in combinations(vertices,2) if (a in side)!=(b in side)]
                    f = sorted(map(list,rng.sample(cross,3)))
                    return dict(scale=3, prices=[rng.randrange(-10,90) for _ in vertices],
                                cuts=[[side,rng.randrange(1,20)]],
                                blossoms=[[side,f,rng.randrange(1,40)]], split=None)
                root = dict(price(), split=[0,1,price(),price()])
                bound = branching(c,root)
                opt = min(sum(c[u][v] for u,v in zip((0,)+route,route+(0,)))
                          for route in permutations(vertices[1:]))
                self.assertLessEqual(bound,opt)


class Records(unittest.TestCase):
    def test_published_panel_and_schedule(self):
        panel = models()
        self.assertEqual(Counter(s['split'] for s in panel.values()),{'regression':2,'related':6,'held_out':32})
        self.assertEqual(len({s['series'] for s in panel.values() if s['split']=='held_out'}),17)
        self.assertEqual(Counter(r['name'] for r in schedule(panel)),{name:3 for name in panel})

    def test_tampered_archive(self):
        spec = dict(input_sha256='input',matrix_sha256='matrix')
        row = dict(**spec,wall_s=0.8,status='ok',stages={})
        proofs = {}
        for k,(v,w) in enumerate(zip(STAGES, [
                dict(tour=T,row_dual=[2,3,2,4],col_dual=[0]*4),
                dict(tour=T,tree=dict(root=0,scale=1,penalties=[0]*4)),
                dict(tour=T,proof=node())],strict=True)):
            proofs[v] = dict(model='matrix',stage=v,witness=w)
            row['stages'][v] = dict(cost=14,lower=[11,12,12][k],seconds=0.2*(k+1),proof_sha256=v)
        check_trial(row,spec,proofs,set(),C)
        for change in [dict(cost=13),dict(lower=14),dict(seconds=0.1),dict(proof_sha256='v20')]:
            bad = deepcopy(row)
            bad['stages']['v21'].update(change)
            with self.assertRaises(ValueError):
                check_trial(bad,spec,proofs,set(),C)
        with self.assertRaises(ValueError):
            check_trial(dict(row,wall_s=10.1),spec,proofs,set(),C)

    def test_independent_gates_and_no_regression(self):
        panel = {k:dict(split='held_out' if k<4 else 'regression') for k in range(5)}
        stages = dict(base=dict(cost=12,lower=6),v20=dict(cost=11,lower=9),v21=dict(cost=10,lower=10))
        a = {k:[deepcopy(stages) for i in range(3)] for k in panel}
        def passes(old,new):
            return decision(panel,a,old,new,{4:dict(cost=12,lower=6)})['passed']
        self.assertTrue(passes('base','v20'))
        self.assertTrue(passes('v20','v21'))
        for k in range(4):
            for r in a[k]:
                r['v21']['lower'] = 9
        self.assertFalse(passes('v20','v21'))  # improving only regression proofs
        a[1][2]['v20']['cost'] = 13
        self.assertFalse(passes('base','v20'))
        a[1][2]['v20']['cost'] = None
        self.assertFalse(passes('base','v20'))


if __name__ == '__main__':
    unittest.main()
