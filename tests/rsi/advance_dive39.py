"""Small independent oracles for continuous-LP dives."""
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import dive39
from milp.model import parse
from milp.verify import objective


def exchange():
    # Two available production plans. Changing a plan flips three bits
    # simultaneously, then the continuous recourse is exactly 1/3.
    return parse(b"""NAME exchange
ROWS
 N cost
 E one
 E two
 G demand
COLUMNS
 a cost 7 one 1
 a two 1
 b cost 1 one 1
 c cost 2 two 1
 x cost 1 demand 3
RHS
 r one 1 two 1
 r demand 1
BOUNDS
 BV b a
 BV b b
 BV b c
ENDATA
""")


@unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'optional continuous LP engine')
class Dive(unittest.TestCase):
    def test_connected_exchange_and_exact_continuous_refit(self):
        p = exchange()
        point = [F(1), F(0), F(0), F(1, 3)]
        before = deepcopy((p, point))
        trial = dive39.improve(p, point, monotonic() + 2)
        self.assertEqual(objective(p, trial), F(10, 3))
        self.assertEqual(trial, [0, 1, 1, F(1, 3)])
        self.assertTrue(all(type(v) is F for v in trial))
        self.assertEqual(before, (p, point))
        self.assertIsNone(dive39.improve(p, trial, monotonic() + 2))

    def test_first_point_with_negative_general_integer(self):
        p = parse(b"""NAME split
ROWS
 N price
 G demand
COLUMNS
 y price 1 demand 4
 x price 3 demand 1
RHS
 r demand -7
BOUNDS
 LI b y -3
 UI b y 2
 UP b x 0.5
ENDATA
""")
        # y=-1.75 in the LP. Its nearest integer -2 is infeasible.
        trial = dive39.improve(p, None, monotonic() + 2)
        self.assertEqual(objective(p, trial), -1)
        self.assertEqual(trial, [-1, 0])

    def test_inexact_recovery_cannot_escape(self):
        p = exchange()
        invalid = [F(0), F(1), F(1), F(1, 3) - F(1, 10**18)]
        with patch.object(dive39, '_recover', return_value=invalid) as recover:
            self.assertIsNone(dive39.improve(p, None, monotonic() + 1))
            self.assertTrue(recover.called)

    def test_inconsistent_integral_domain(self):
        p = exchange()
        p['lower'][0], p['upper'][0] = F(1, 4), F(3, 4)
        self.assertIsNone(dive39.improve(p, None, monotonic() + 1))


class Bypass(unittest.TestCase):
    def test_expired_and_no_discrete_columns(self):
        p = exchange()
        with patch.object(dive39, 'solve_lp', side_effect=AssertionError):
            self.assertIsNone(dive39.improve(p, None, monotonic() - 1))
            p['integer'] = [False] * len(p['cost'])
            self.assertIsNone(dive39.improve(p, None, monotonic() + 1))


if __name__ == '__main__':
    unittest.main()
