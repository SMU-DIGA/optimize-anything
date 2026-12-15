"""Small exact checks for the v18 continuous feasibility pump."""
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/rsi'))
from milp import repair18
from milp.verify import objective


class Limits(unittest.TestCase):
    def test_no_work(self):
        with patch.object(repair18, 'solve_lp') as solve:
            repair18.improve({}, None, monotonic() - 1, self.fail)
            repair18.improve(dict(integer=[False]), None, monotonic() + 1, self.fail)
            solve.assert_not_called()


@unittest.skipUnless(find_spec('numpy') and find_spec('highspy'), 'Continuous HiGHS required')
class Pump(unittest.TestCase):
    def test_original_cost_and_exact_continuous_coordinate(self):
        p = dict(
            cost=[F(1), F(6)],
            integer=[True, False],
            lower=[F(0)] * 2,
            upper=[F(1), None],
            offset=F(-2),
            rows=[(F(5), {0: F(4), 1: F(3)}, None)],
        )
        point = [F(0), F(5, 3)]
        original = deepcopy((p, point))
        offered = []
        repair18.improve(p, point, monotonic() + 2, lambda x: offered.append(x) or True)
        self.assertEqual((p, point), original)
        self.assertEqual(offered, [[F(1), F(1, 3)]])
        self.assertEqual(objective(p, offered[0]), 1)

    def test_negative_general_integer_and_no_auxiliary_leak(self):
        p = dict(
            cost=[F(1)],
            integer=[True],
            lower=[F(-4)],
            upper=[F(4)],
            offset=F(0),
            rows=[(F(-11), {0: F(5)}, None)],
        )
        offered = []
        repair18.improve(p, None, monotonic() + 2, lambda x: offered.append(x) or True)
        self.assertEqual(offered, [[F(-2)]])
        self.assertEqual(objective(p, offered[0]), -2)

    def test_empty_domain(self):
        p = dict(
            cost=[F(1)], integer=[True], lower=[F(1, 4)], upper=[F(1, 2)], offset=F(0), rows=[]
        )
        repair18.improve(p, None, monotonic() + 2, self.fail)


if __name__ == '__main__':
    unittest.main()
