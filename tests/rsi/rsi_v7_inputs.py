"""MIP domain and residual search regressions independent of the measured public cases."""
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rsi'))
from v7.mps import parse
from v7.residual import propose
from v7.verify import verify


MPS = b"""NAME          TEST
ROWS
 N  OBJ
 E  ROW
COLUMNS
    MARK0     'MARKER'                 'INTORG'
    A         ROW                  2
    B         ROW                  4
    MARK1     'MARKER'                 'INTEND'
    S         ROW                  1   OBJ                  1
RHS
    RHS       ROW                  3
BOUNDS
 UP BND       A                    1
 UP BND       B                    1
ENDATA
"""


class OriginalMPS(unittest.TestCase):
    def test_marker_boundary(self):
        p = parse(MPS)
        self.assertEqual(p['integer'], [True,True,False])
        self.assertEqual(p['upper'], [1,1,None])
        self.assertEqual(p['cost'], [0,0,1])
        self.assertEqual(p['rows'], [('E',[2,4,1],3)])
        x, exact = propose(p)
        self.assertTrue(exact)
        self.assertEqual(verify(p,dict(point=x,dual=['0'],rule='residual')), (1,1))

    def test_explicit_general_and_fixed_zero(self):
        raw = MPS.replace(b' UP BND       A                    1',b' LI BND       A                    0')
        raw = raw.replace(b'ENDATA', b' FX BND       S                    0\nENDATA')
        p = parse(raw)
        self.assertEqual(p['upper'],[None,1,0])
        self.assertEqual(p['integer'],[True,True,False])
        self.assertIsNone(propose(p))

    def test_fail_closed_on_ambiguous_input(self):
        for a,b in [(b"'INTEND'",b"'INTORG'"),(b' UP BND       A                    1\n',b''),
                    (b'BOUNDS',b'RANGES'), (b'ENDATA',b''),
                    (b' E  ROW',b' E  ROW\n L  ROW'),(b' E  ROW',b' N  COST\n E  ROW'),
                    (b'BOUNDS',b'    RHS       OBJ                  1\nBOUNDS'),
                    (b'BOUNDS',b'    RHS       ROW                  2\nBOUNDS'),
                    (b'BOUNDS',b'    OTHER     ROW                  2\nBOUNDS'),
                    (b' UP BND       A', b' LO BND       A'),(b' UP BND       A', b' FX BND       A'),
                    (b' UP BND       A', b' UP BND       B'),(b'ENDATA',b'ENDATA\nEXTRA')]:
            with self.subTest(mutation=(a,b)), self.assertRaises(ValueError):
                parse(MPS.replace(a,b))

    def test_no_binary_claim_for_mixed_items(self):
        p = parse(MPS)
        p['integer'][0] = False
        self.assertIsNone(propose(p))
        p = parse(MPS)
        p['rows'][0][1][0] = F(1,2)
        self.assertIsNone(propose(p))

    @unittest.skipUnless(find_spec('numpy'), 'NumPy needed for tabu proposals')
    def test_epigraph_repair_cannot_be_a_residual_proof(self):
        p = dict(names=['x','s','t','u'],integer=[True,False,False,False],
                 cost=list(map(F,[0,0,0,1])),upper=[F(1),None,None,None],
                 rows=[(k,list(map(F,a)),F(b)) for k,a,b in [
                     ('E',[3,1,-1,0],2),('G',[0,-1,0,1],0),('G',[0,0,-1,1],0)]])
        x, exact = propose(p)
        self.assertFalse(exact)
        self.assertEqual(verify(p, dict(point=x,dual=['0']*3,rule='lp')),(1,0))
        with self.assertRaises(ValueError):
            verify(p, dict(point=x,dual=['0']*3,rule='residual'))


if __name__ == '__main__':
    unittest.main()
