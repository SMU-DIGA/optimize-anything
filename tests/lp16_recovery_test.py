"""Exact reconstructed LP proofs, archived credit, and conservative repeat scoring."""
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import random
import sys
from time import monotonic
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools/rsi/lp16'))
from audit_lp import replay, summarize, validate
from lp16.reader import read
from lp16.recover import factor
from lp16.worker import solve
from run_lp import schedule


FIXED = b"""NAME          TEST     metadata
ROWS
 N  OBJ
 G  MY ROW
COLUMNS
    MY X      OBJ                  2   MY ROW             3
RHS
    RHS       MY ROW               1   OBJ               -7
ENDATA
"""


class Reconstruction(unittest.TestCase):
    def test_fixed_field_labels_offset_and_tampering(self):
        p = read(FIXED)
        self.assertEqual(p['offset'], 7)
        proof = dict(point=['1/3'],prices=['2/3'])
        replay(p,proof,F(23,3))
        for fake in [dict(proof,point=['1/4']), dict(proof,prices=['0']), dict(proof,point=['2/6'])]:
            with self.assertRaises(ValueError):
                replay(p,fake,F(23,3))
        with self.assertRaises(ValueError):
            replay(p,proof,F(2,3))

    def test_both_triangular_solves(self):
        rng = random.Random(3)
        for n in range(1,20):
            rows = {}
            x = {j:F(rng.randint(-7,7),13) for j in range(n)}
            y = {i:F(rng.randint(-9,9),11) for i in range(n)}
            for i in range(n):
                row = {j:F(rng.choice((-1,1)),2) for j in range(n) if i != j and rng.random() < .2}
                row[i] = F(1+len(row))
                rows[i] = row
            rhs = {i:sum(a*x[j] for j,a in row.items()) for i,row in rows.items()}
            costs = {j:sum(row.get(j,0)*y[i] for i,row in rows.items()) for j in x}
            self.assertEqual(factor(rows,rhs,costs,monotonic()+2), (x,y))

    def test_singular_and_work_limits(self):
        self.assertIsNone(factor({0:{0:F(1)},1:{0:F(1)}}, {0:F(0),1:F(0)},
                                 {0:F(1),1:F(1)}, monotonic()+2))
        for end,cap in [(monotonic()-1, 10), (monotonic()+1,0)]:
            self.assertIsNone(factor({0:{0:F(1)}},{0:F(2)},{0:F(3)},end,work=cap))

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'Continuous HiGHS required')
    def test_fraction_fit_and_basis_fallback(self):
        for a,stage in [(3,'v15'), (100000007,'v16')]:
            raw = f'NAME X\nROWS\n N obj\n G r\nCOLUMNS\n    x obj 2 r {a}\nRHS\n    rhs r 5\nENDATA\n'.encode()
            start = monotonic()
            result = solve(raw,start,start+5,4)
            self.assertEqual(result[stage]['status'],'proved')
            if stage == 'v16':
                self.assertEqual(result['v15']['status'],'fit_failed')
            replay(read(raw), result['proof'], F(10,a))


class Accounting(unittest.TestCase):
    def test_all_repeats(self):
        order = list(schedule())
        self.assertEqual(len(order),196)
        for r in range(2):
            self.assertEqual(len({s['name'] for s in order if s['repeat']==r}),98)

    def test_no_time_credit_for_archives_or_one_success(self):
        models = {n:dict(variables=1,constraints=2,sha256=n) for n in 'abc'}
        ok,miss = (F(1),.2,'proved'),(None,.4,'fit_failed')
        groups = {(n,e):[miss,miss] for n in models for e in ('v9','v15','v16')}
        groups['a','v9'] = [ok,ok]
        groups['a','v15'] = [ok,miss]
        groups['b','v15'] = groups['b','v16'] = [ok,ok]
        groups['c','v16'] = [ok,(F(1),1.01,'proved')]
        summary,_ = summarize(models,groups)
        a,b = (summary['total'][v] for v in ('v15','v16'))
        self.assertEqual((a['proved'],a['fresh'],a['archived_only'],a['under_1s']), (2,1,1,1))
        self.assertEqual((b['proved'],b['fresh'],b['archived_only'],b['under_1s']), (3,2,1,1))
        self.assertEqual(summary['v16']['gains'],['c'])
        groups['c','v16'][1] = (F(2),.1,'proved')
        with self.assertRaises(ValueError):
            summarize(models,groups)

    def test_reject_false_timing_and_missing_evidence(self):
        a = dict(seconds=.1,status='fit_failed')
        b = dict(seconds=.2,status='proved')
        run = dict(v15=a,v16=b,objective='1',proof_sha256='xyz',status='ok',wall_s=.25)
        self.assertEqual(validate(run,10)[1][0],1)
        for fake in [dict(run,wall_s=.15), dict(run,v15=dict(a,seconds=.22)),
                     dict(run,v15=dict(a,status='reader')),
                     {k:v for k,v in run.items() if k!='proof_sha256'}]:
            with self.assertRaises(ValueError):
                validate(fake,10)


if __name__ == '__main__':
    unittest.main()
