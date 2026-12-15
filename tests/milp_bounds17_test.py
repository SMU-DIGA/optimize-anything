"""Test v17's exact lower certificates independently of any benchmark inputs."""
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from itertools import product
import json
from pathlib import Path
import sys
from time import monotonic
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools/rsi'))
from milp.bounds17 import propose
from milp.check17 import verify
from milp.verify import objective


def v_shaped():
    # y >= max(1-2x, 4x-2) with integer x, continuous y. The two branches
    # have different minima. The continuous relaxation can take x=1/2.
    return dict(cost=[F(0), F(1)], offset=F(1, 3), integer=[True, False],
                lower=[None, F(0)], upper=[None, None],
                rows=[(F(1), {0:F(2), 1:F(1)}, None), (F(-2), {0:F(-4), 1:F(1)}, None)])


SPLIT = dict(column=0, floor=0, left=['1','0'], right=['0','1'])


def xor():
    # x + z - 2u = -1, z - 2v = 0. Hence x = 1 and z = 0.
    return dict(cost=list(map(F, [2, -1, 0, 0])), offset=F(-1, 5), integer=[True]*4,
                lower=[F(0)]*4, upper=[F(1), F(1), None, None],
                rows=[(F(-1), {0:F(1), 1:F(1), 2:F(-2)}, F(-1)),
                      (F(0), {1:F(1), 3:F(-2)}, F(0))])


class Bound17(unittest.TestCase):
    def test_exact_split_and_unbounded_endpoints(self):
        p = v_shaped()
        old = deepcopy(p)
        self.assertEqual(verify(p, SPLIT), F(4, 3))
        self.assertEqual(verify(p, dict(SPLIT, left=['0','0'])), F(1, 3))
        self.assertEqual(p, old)
        for proof in (dict(prices=['1','0']), dict(SPLIT, left=['0','1']),
                      dict(SPLIT, right=['1','0'])):
            with self.assertRaises(ValueError):
                verify(p, proof)

    def test_invalid_split(self):
        for fields in [dict(column=True), dict(column=1), dict(column=-1), dict(column=2),
                       dict(floor=False), dict(floor=0.1), dict(floor=1 << 256),
                       dict(right=[]), dict(right=['0',1]), dict(left=['3/0','1'])]:
            with self.assertRaises(ValueError):
                verify(v_shaped(), dict(SPLIT, **fields))
        for p in (dict(v_shaped(), upper=[F(1,2), None]), dict(v_shaped(), lower=[F(1,2), F(0)])):
            with self.assertRaises(ValueError):
                verify(p, SPLIT)

    def test_forced_binary_certificate(self):
        p = xor()
        old = deepcopy(p)
        masks = propose(p, F(-1), monotonic()+2)
        self.assertEqual(verify(p, json.loads(json.dumps(masks))), F(9,5))
        self.assertEqual(verify(p, dict(parity=[3])), F(4,5))
        self.assertEqual(objective(p, [1, 0, 1, 0]), F(9,5))
        self.assertEqual(p, old)
        for invalid in [[], [0], [4], [1], [2,2], [3,3], [-1], [True], ['3']]:
            with self.assertRaises(ValueError):
                verify(p, dict(parity=invalid))

    def test_invalid_parity_assumptions(self):
        changes = [dict(integer=[True, True, False, True]), dict(upper=[F(2), F(1), None, None])]
        for row in [(F(1), {0:F(1)}, None), (F(0), {0:F(1,2)}, F(0)),
                    (F(1,2), {0:F(1)}, F(1,2))]:
            changes.append(dict(rows=[row, xor()['rows'][1]]))
        for fields in changes:
            with self.assertRaises(ValueError):
                verify(dict(xor(), **fields), dict(parity=[3]))

    def test_uniform_prices_and_impossible_proofs(self):
        p = dict(cost=[F(-1)]*3, offset=F(0), integer=[True]*3,
                 lower=[F(0)]*3, upper=[F(1)]*3,
                 rows=[(None, {j:F(1) for j in range(3) if j != i}, F(1)) for i in range(3)])
        prices = propose(p, -3, monotonic()+2)
        self.assertEqual(verify(p, prices), -1)
        for point in product((0, 1), repeat=3):
            if sum(point) <= 1:
                self.assertLessEqual(verify(p, prices), objective(p, point))
        for invalid in [None, {}, dict(left=['1']), dict(prices=['1']*3), dict(prices=[], parity=[])]:
            with self.assertRaises(ValueError):
                verify(p, invalid)
        self.assertIsNone(propose({}, None, monotonic()-1))

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'HiGHS continuous LP required')
    def test_continuous_probes(self):
        p = v_shaped()
        old = deepcopy(p)
        proof = propose(p, F(1,3), monotonic()+3)
        self.assertEqual(verify(p, proof), F(4,3))
        self.assertIsNone(propose(p, F(4,3), monotonic()+3))
        self.assertEqual(p, old)


if __name__ == '__main__':
    unittest.main()
