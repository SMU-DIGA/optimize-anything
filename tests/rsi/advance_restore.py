"""Small, independently checked structural repair cases."""
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
from time import monotonic
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
sys.path.insert(0, str(ROOT / 'artifacts/architecture/highspy'))
from advance.restore import restore
from milp.model import parse
from milp.verify import objective


def periodic(lo=b'4', hi=b'5'):
    return parse(b"""NAME cyclic
ROWS
 N c
 G left
 L right
COLUMNS
 y left -1 right -1
 z left 7 right 7
 x left 1 right 1
 x c 1
RHS
 r left """ + lo + b" right " + hi + b"""
BOUNDS
 UP b y 3
 BV b z
 UP b x 2
ENDATA
""")


class RestoreTests(unittest.TestCase):
    def test_paired_periodic_rows_need_a_wrap(self):
        p = periodic()
        original = deepcopy(p)
        x = restore(p, monotonic() + 1)
        self.assertEqual(x[1], 1)
        self.assertTrue(all(type(v) is F for v in x))
        objective(p, x)
        self.assertEqual(p, original)

    def test_failures_are_not_infeasibility_proofs(self):
        self.assertIsNone(restore(periodic(), monotonic() - 1))
        self.assertIsNone(restore(periodic(b'3', b'3'), monotonic() + 1))
        p = periodic()
        p['rows'][0][1][2] = F(1, 2)
        self.assertIsNone(restore(p, monotonic() + 1))

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'requires highspy')
    def test_separation_with_two_directions(self):
        p = parse(b"""NAME order
ROWS
 N cost
 E choose
 G left
 G right
COLUMNS
 u choose 1 left -10
 y left 1 right -1
 y cost 1
 x left -1 right 1
 x cost 1
 v choose 1 right -10
RHS
 r choose 1 left -7
 r right -7
BOUNDS
 BV b u
 UI b x 5
 UI b y 5
 BV b v
ENDATA
""")
        x = restore(p, monotonic() + 1)
        self.assertEqual(objective(p, x), 3)
        self.assertEqual(abs(x[1] - x[2]), 3)

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'requires highspy')
    def test_refit_private_slack_keeps_decimal_rhs(self):
        p = parse(b"""NAME slack
ROWS
 N cost
 E cycle
COLUMNS
 z cycle -5
 x cycle 1 cost 2
 y cycle 1 cost 1
RHS
 r cycle 1.2
BOUNDS
 BV b z
 UP b x 2
 UP b y 3
ENDATA
""")
        x = restore(p, monotonic() + 1)
        self.assertEqual(objective(p, x), F(6, 5))
        self.assertEqual(x[2], F(6, 5))


if __name__ == '__main__':
    unittest.main()
