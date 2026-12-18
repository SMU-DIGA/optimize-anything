"""Sparse MILP proposals have to pass the ordinary original-model checks."""
from fractions import Fraction as F
from pathlib import Path
import sys
from time import monotonic
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rsi'))
from advance import check, start61
from milp import verify


class Starts(unittest.TestCase):
    def test_one_free_coordinate_and_unusable_rows(self):
        p = dict(cost=[1, 0, 0], lower=[None, 0, 0], upper=[None, 1, None],
                 integer=[False, True, False], offset=F(-1, 3),
                 rows=[(None, {0: 1}, 1), (1, {0: 1, 2: 1}, None), (5, {0: 2, 1: -1}, None)])
        y = start61.single_price(p, monotonic()+1)
        self.assertEqual(y, [0, 0, F(1, 2)])
        self.assertEqual(verify.bound(p, y), F(13, 6))
        self.assertIsNone(start61.single_price(p, monotonic()-1))
        p['cost'][2] = -1
        self.assertIsNone(start61.single_price(p, monotonic()+1))

    def test_implications_and_last_group(self):
        p = dict(cost=[0, 1, 0, 1, 0], lower=[0]*5, upper=[1]*5,
                 integer=[True]*5, offset=0, rows=[
                     (1, {0: 1, 1: 1}, 1), (0, {0: -1, 2: 1}, None),
                     (1, {3: 1, 2: 1}, 1), (0, {2: -1, 4: 1}, None)])
        x = start61.close_choices(p, monotonic()+1)
        self.assertEqual(x, [1, 0, 1, 0, 1])
        self.assertEqual(verify.objective(p, x), 0)
        self.assertIsNone(start61.close_choices(p, monotonic()-1))
        p['rows'].append((None, {4: 1}, 0))
        with self.assertRaises(ValueError):
            verify.objective(p, start61.close_choices(p, monotonic()+1))

    def test_switches_delays_and_impossible_cycle(self):
        p = dict(cost=[0, 2, 0, 3], lower=[0]*4, upper=[None, 1, None, 1],
                 integer=[False, True, False, True], offset=F(1, 3),
                 rows=[(2, {1: 2, 3: 3}, None), (-1, {2: 1, 0: -1, 1: -3}, None)])
        x, y = start61.differences(p, monotonic()+1)
        self.assertEqual(x, [0, 1, 2, 0])
        self.assertEqual(check.canonical(p, dict(point=list(map(str, x)), prices=list(map(str, y)))),
                         (F(7, 3), F(7, 3)))
        self.assertIsNone(start61.differences(p, monotonic()-1))
        p['rows'].append((0, {0: 1, 2: -1}, None))
        self.assertIsNone(start61.differences(p, monotonic()+1))


if __name__ == '__main__':
    unittest.main()
