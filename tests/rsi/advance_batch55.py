"""Cross-check native box queries, improving plans, and fail-closed replay."""
from fractions import Fraction as F
from itertools import product
import os
from pathlib import Path
from random import Random
import subprocess
import sys
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools/rsi'))
from advance import batch55 as b, cuts
from milp.verify import objective

BIN = Path(os.environ.get('OA_BIN', ROOT/'target/debug/optimize-anything')).resolve()


def problem(profit, capacity, rows):
    n = len(profit)
    return dict(cost=[-c for c in profit], integer=[True]*n, lower=[0]*n, upper=[1]*n,
                offset=F(7,3), rows=[(None,dict(enumerate(a)),v) for a,v in zip(rows,capacity)])


def recipe(y, width, target, extra=()):
    return dict(kind='batch_core',weights=list(map(str,y)),width=str(width),
                target=str(target),prices=[list(map(str,row)) for row in extra])


class Batch(TestCase):
    def setUp(self):
        active = patch.object(b,'EXECUTABLE',str(BIN))
        self.addCleanup(active.stop)
        active.start()

    def test_exact_search_agrees_with_enumeration(self):
        rng = Random(550001)
        for i in range(96):
            n, m = rng.randint(4,11), rng.randint(1,12)
            profit = [rng.randrange(11) for _ in range(n)]
            rows = [[rng.randrange(8) for _ in range(n)] for _ in range(m)]
            capacity = [rng.randrange(sum(row)+1) for row in rows]
            p = problem(profit,capacity,rows)
            best = max(sum(c*t for c,t in zip(profit,x)) for x in product((0,1),repeat=n)
                       if all(sum(a*t for a,t in zip(r,x)) <= cap for r,cap in zip(rows,capacity)))
            y = [rng.choice([0,1,10**6,rng.randrange(2*10**6)]) for _ in rows]
            extra = [[rng.randrange(2*10**6) for _ in rows] for _ in range(i%5)]
            width = rng.randint(1,n)
            bound = recipe(y,width,best+1,extra)
            self.assertEqual(cuts.replay(p,bound), p['offset']-best)
            if best:
                with self.assertRaisesRegex(ValueError,'Profitable'):
                    b.verify(p,dict(bound,target=str(best)))
                result = b._run(p,y,extra,width,1)
                self.assertEqual(result['target'],best+1)
                self.assertEqual(objective(p,result['point']),p['offset']-best)

    def test_zero_budget_ties_and_high_bit(self):
        p = problem([1]*12,[6],[[1]*12])
        with self.assertRaisesRegex(ValueError,'Profitable'):
            b.verify(p,recipe([10**6],5,6,[[10**6]]))
        p = problem([1]*127+[10**9],[0],[[1]*127+[0]])
        result = b._run(p,[2*10**6],[],5,10**9)
        self.assertEqual(result['point'],[0]*127+[1])
        self.assertEqual(result['target'],10**9+1)

    def test_bad_recipe_and_input(self):
        p = problem([1,2],[2],[[1,1]])
        r = recipe([1],1,4)
        for key, value in [('target','0'), ('target','04'), ('target',4), ('width','3'),
                           ('width','0'), ('weights',[True]), ('weights',['1000000001']),
                           ('prices',None), ('prices',[['1']]*25), ('prices',[[]]),
                           ('prices',[['-1']]), ('slack',False), ('tree',[]), ('point',None)]:
            with self.assertRaises(ValueError):
                b.verify(p,dict(r,**{key:value}))
        with self.assertRaises(ValueError):
            b.verify(dict(p,integer=[True,False]),r)
        with self.assertRaises(ValueError):
            b.verify(problem([1]*3,[1],[[10**9]*3]),recipe([1],1,4))
        p = problem([10**9]*2,[10**9]*12,[[10**9]*2]*12)
        self.assertEqual(b.verify(p,recipe([10**6]*12,1,10**9+1)),p['offset']-10**9)
        for price in [recipe([10**9]*12,1,10**9+1), recipe([1]*12,2,2,[[10**9]*12])]:
            with self.assertRaisesRegex(ValueError,'rejected'):
                b.verify(p,price)

    def test_missing_or_interrupted_checker(self):
        p = problem([1],[2],[[1]])
        for path in [None,'optimize-anything']:
            with patch.object(b,'EXECUTABLE',path), self.assertRaises(ValueError):
                b.verify(p,recipe([1],1,2))
        with patch.object(subprocess,'run',side_effect=subprocess.TimeoutExpired('batch',1)), self.assertRaises(ValueError):
            b.verify(p,recipe([1],1,2))
        for bad in [b'{}', b'{"target":2,"point":null}', b'{"capacity":[]}', b' '*66000]:
            run = subprocess.run([BIN,'__oa_batch55'],input=bad,capture_output=True)
            self.assertNotEqual(run.returncode,0)
            self.assertFalse(run.stdout)
