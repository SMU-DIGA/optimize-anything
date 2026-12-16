"""Brute force the exact replay rule, including counterfeit targets and work caps."""
from fractions import Fraction as F
from itertools import product
from pathlib import Path
from random import Random
import sys
from time import monotonic
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools/rsi'))
from advance import check, core54 as c, cuts, scan54
from milp.verify import objective


def binary(n, m, rng):
    rows = []
    for _ in range(m):
        weights = {i:rng.randrange(9) for i in range(n)}
        rows.append((None, weights, rng.randrange(1+sum(weights.values()))))
    return dict(lower=[0]*n, upper=[1]*n, cost=[-rng.randrange(10) for _ in range(n)],
                integer=[True]*n, rows=rows, offset=F(-11,3))


def optimum(p):
    best = 0
    for x in product((0,1), repeat=len(p['cost'])):
        if all(sum(a*x[j] for j,a in row.items()) <= b for _,row,b in p['rows']):
            best = max(best, -sum(t*z for t,z in zip(x,p['cost'])))
    return best


def cert(y, width, target):
    return dict(kind='binary_core', weights=list(map(str,y)), width=str(width), target=str(target))


class BinaryCore(TestCase):
    def test_all_small_targets(self):
        rng = Random(540001)
        for i in range(300):
            n, m = rng.randrange(1,10), rng.randrange(1,6)
            p = binary(n,m,rng)
            y = [rng.choice((0,1,c.SCALE,rng.randrange(3*c.SCALE))) for _ in range(m)]
            bound = optimum(p)
            for width in {1, n, rng.randrange(1,n+1)}:
                proof = cert(y,width,bound+1)
                self.assertEqual(cuts.replay(p,proof),p['offset']-bound)
                if bound:
                    with self.assertRaisesRegex(ValueError,'Profitable completion'):
                        cuts.replay(p,cert(y,width,bound))
            point, evidence = scan54._scan(p,y,[0]*n,monotonic()+5,{},64)
            self.assertLessEqual(c.verify(p,evidence),p['offset']-bound)
            self.assertGreaterEqual(objective(p,point),p['offset']-bound)

    def test_loss_budget_buckets_overcount(self):
        rng = Random(540002)
        for _ in range(130):
            losses = sorted(rng.randrange(0,20000) if rng.randrange(3) else 0 for _ in range(10))
            totals = sorted(c._sums(losses))
            visits = rng.randrange(1,len(totals)+1)
            wanted = rng.randrange(1,120000)
            budget = scan54._budget(losses,wanted,visits)
            self.assertLessEqual(budget,wanted)
            self.assertLessEqual(sum(t<=budget for t in totals),visits)

    def test_zero_cost_ties_and_interruption_are_not_proofs(self):
        p = binary(7,1,Random(0))
        p.update(cost=[-1]*7, rows=[(None,dict.fromkeys(range(7),1),2)])
        proof = cert([c.SCALE],1,2)
        with self.assertRaises(ValueError):
            c.verify(p,proof)
        # A zero multiplier needs a traversal even for a valid target.
        with patch.object(c,'MAX_VISITS',1):
            with self.assertRaisesRegex(ValueError,'traversal'):
                c.verify(p,cert([0],1,3))
        _, evidence = scan54._scan(p,[0],[0]*7,0,{},100)
        self.assertIsNone(evidence)

    def test_integer_inclusive_boundary(self):
        p = binary(2,1,Random(1))
        p.update(cost=[-10**9,-10**9], rows=[(None,{0:10**9,1:10**9},10**9)])
        for weight in (0,c.SCALE,10**15):
            self.assertEqual(c.verify(p,cert([weight],1,10**9+1)),p['offset']-10**9)
            with self.assertRaises(ValueError):
                c.verify(p,cert([weight],1,10**9))

    def test_wire_format_and_unsupported_models(self):
        p = binary(2,1,Random(2))
        proof = cert([0],1,30)
        self.assertEqual(check.canonical(p,dict(point=['0','0'],prices=None,cuts=proof))[1],
                         p['offset']-29)
        for key, values in [('target',[True,1,'0','01','-1','+1','１','1/1','9'*17]),
                            ('width',['0','3','-1',1]), ('kind',['other',None]),
                            ('weights',[None,[],['0','0'],['-1'],['01'],['1.0'],[1],[str(10**15+1)]]),
                            ('untrusted',[1])]:
            for bad in values:
                with self.assertRaises(ValueError):
                    c.verify(p,dict(proof,**{key:bad}))
        for bad in [dict(integer=[True,False]),dict(lower=[-1,0]),dict(upper=[1,2]),
                    dict(cost=[1,0]),dict(cost=[F(-1,2),0]),dict(rows=[(0,{0:1},1)]),
                    dict(rows=[(None,{1:-1},1)]),dict(rows=[(None,{1:1},None)]),
                    dict(rows=[(None,{1:F(1,2)},1)]),dict(rows=[(None,{1:1},-1)])]:
            with self.assertRaises(ValueError):
                c.verify(dict(p,**bad),proof)
