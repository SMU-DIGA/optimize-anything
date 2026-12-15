"""Small adversarial witnesses exercise the checker without a solver or public data."""
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools/rsi'))
from milp.model import parse
from milp.verify import bound, objective, replay

MODEL = b"""NAME tiny
ROWS
 N obj
 G load
 L capacity
COLUMNS
 x obj 0.5 load 2
 x capacity 1
 y obj -1.5 load 1
 y capacity 1
RHS
 b load 2.5 capacity 2
 b obj -0.25
BOUNDS
 UI b x 3
 UI b y 2
ENDATA
"""


class Certificates(unittest.TestCase):
    def test_dual_never_exceeds_discrete_optimum(self):
        p = parse(MODEL)
        feasible = [(i,j) for i,j in product(range(4), range(3)) if 2*i+j>=2.5 and i+j<=2]
        optimum = min(objective(p, x) for x in feasible)
        self.assertEqual(optimum, F('-0.75'))
        for a,b in product(range(12),repeat=2):
            self.assertLessEqual(bound(p, [F(a,3), F(-b,4)]), optimum)
        self.assertIsNone(bound(p, [-1, 0]))
        self.assertIsNone(bound(p, [0, 1]))

    def test_unbounded_columns_and_lattice(self):
        p = parse(MODEL)
        p['upper'][1] = None
        self.assertIsNone(bound(p, [0,0]))
        self.assertEqual(bound(p, [F('0.25'), -2]), F('-2.75'))
        p['integer'][1] = False  # No rounding when a cost is continuous.
        self.assertEqual(bound(p, [F('0.25'), -2]), F('-3.125'))
        p['lower'][0] = None
        self.assertIsNone(bound(p, [F('0.25'), -2]))

    def test_tampering(self):
        proof = dict(model=sha256(MODEL).hexdigest(), point=['1','1'], prices=['0','0'])
        self.assertEqual(replay(MODEL, proof), (F('-0.75'), F('-2.75'), F('-2.75')))
        for mutation in [dict(model=''), dict(point=['0','1']), dict(point=['1','2']),
                         dict(point=['3/2','0']), dict(prices=['0','1']), dict(prices=['0']),
                         dict(prices=['0','0/0']), dict(point=[1,1]), dict(upper=0),
                         dict(point=None,prices=None)]:
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                replay(MODEL, dict(proof, **mutation))


if __name__ == '__main__':
    unittest.main()
