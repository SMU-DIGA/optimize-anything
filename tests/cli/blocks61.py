"""Repeated gated capacities must close on the original rows in any order."""
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
from random import Random
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import blocks61
from milp import verify


def example(total=4, seed=0):
    # Three budgets across four interchangeable blocks. Each local pair
    # shares two units. A gate conflict forces either the middle or both ends.
    rng = Random(seed)
    order = list(range(24))
    rng.shuffle(order)
    integer = [False]*24
    rows = []

    def add(row, rhs):
        rows.append((None, {order[j]: F(a) for j, a in row.items()}, F(rhs)))

    for j in range(12):
        integer[order[j+12]] = True
        add({j: 1, j+12: -total}, 0)
    for g in range(3):
        add(dict.fromkeys(range(g, 12, 3), 1), total)
    for j in range(0, 12, 3):
        add({j: 1, j+1: 1}, 2)
        add({j+1: 1, j+2: 1}, 2)
        add({j+12: 1, j+13: 1}, 1)
        add({j+1: 1, j+2: 1, j+12: 7}, 9)
    rng.shuffle(rows)
    return dict(cost=[F(0) if b else F(-1) for b in integer], integer=integer,
                lower=[F(0)]*24, upper=[F(1) if b else None for b in integer],
                offset=F(3, 7), rows=rows)


class Blocks(unittest.TestCase):
    def test_deadline_and_shape_limits(self):
        p = example()
        self.assertIsNone(blocks61.propose(p, monotonic()-1))
        with patch.object(blocks61, '_MAX_GROUPS', 2):
            self.assertIsNone(blocks61.propose(p, monotonic()+1))
        with patch.object(blocks61, '_MAX_PATTERNS', 1):
            self.assertIsNone(blocks61.propose(p, monotonic()+1))
        p['lower'][0] = None
        self.assertIsNone(blocks61.propose(p, monotonic()+1))
        p['lower'][0] = F(0)
        # A side condition on just one copy breaks the repeated template.
        p['rows'].append((None, {p['integer'].index(True): F(1)}, F(1)))
        self.assertIsNone(blocks61.propose(p, monotonic()+1))

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'continuous LP dependencies')
    def test_original_order_prices_and_offset(self):
        for total, amount in ((4, 12), (6, 14)):
            for seed in range(3):
                p = example(total, seed)
                x, y = blocks61.propose(p, monotonic()+2)
                self.assertEqual(verify.objective(p, x), p['offset']-amount)
                self.assertEqual(verify.bound(p, y), p['offset']-amount)
                self.assertEqual(sum(v != 0 for v in y), 3 if total == 4 else 5)

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'continuous LP dependencies')
    def test_infeasible_integer_patterns_and_invalid_lift(self):
        # The conflict only allows two units at a time on each outer
        # group, so an odd aggregate target cannot be tiled.
        self.assertIsNone(blocks61.propose(example(5), monotonic()+2))
        p = example()
        p['upper'][p['integer'].index(False)] = F(0)
        with patch.object(blocks61, '_assign', return_value=[{0: 2}]*4):
            self.assertIsNone(blocks61.propose(p, monotonic()+2))


if __name__ == '__main__':
    unittest.main()
