"""Small exact checks for the v19 restricted LP branching search."""
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/rsi'))
from milp import neighborhood19
from milp.verify import objective


class Limits(unittest.TestCase):
    def test_deadline_and_no_integer_columns(self):
        with patch.object(neighborhood19, 'solve_lp') as solve:
            neighborhood19.improve({}, None, monotonic() - 1, self.fail)
            neighborhood19.improve(dict(integer=[False]), None, monotonic() + 1, self.fail)
            solve.assert_not_called()


@unittest.skipUnless(find_spec('numpy') and find_spec('highspy'), 'Continuous HiGHS required')
class Neighborhood(unittest.TestCase):
    def test_infeasible_nearest_child_with_negative_coordinate(self):
        p = dict(
            cost=[F(1)],
            integer=[True],
            lower=[F(-4)],
            upper=[F(4)],
            offset=F(0),
            rows=[(F(-14), {0: F(5)}, None)],
        )
        offered = []
        neighborhood19.improve(p, None, monotonic() + 2, lambda x: offered.append(x) or True)
        self.assertEqual(offered, [[F(-2)]])
        self.assertEqual(objective(p, offered[0]), -2)

    def test_free_both_switches_to_preserve_equality(self):
        p = dict(
            cost=[F(1), F(0), F(5)],
            integer=[True, True, False],
            lower=[F(0)] * 3,
            upper=[F(1), F(1), None],
            offset=F(0),
            rows=[(F(1), {0: F(1), 1: F(1)}, F(1)), (F(5), {0: F(4), 2: F(3)}, None)],
        )
        point = [F(0), F(1), F(5, 3)]
        original = deepcopy((p, point))
        offered = []
        neighborhood19.improve(p, point, monotonic() + 2, lambda x: offered.append(x) or True)
        self.assertEqual((p, point), original)
        self.assertEqual(offered, [[F(1), F(0), F(1, 3)]])
        self.assertEqual(objective(p, offered[0]), F(8, 3))

    def test_integer_infeasible_has_no_offer(self):
        p = dict(
            cost=[F(1)],
            integer=[True],
            lower=[F(0)],
            upper=[F(1)],
            offset=F(0),
            rows=[(F(1), {0: F(2)}, F(1))],
        )
        neighborhood19.improve(p, None, monotonic() + 2, self.fail)


if __name__ == '__main__':
    unittest.main()
