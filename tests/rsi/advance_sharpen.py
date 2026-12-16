"""Exact combinatorial bounds on tiny enumerated models and malformed witnesses."""
from copy import deepcopy
from fractions import Fraction as F
from itertools import product
from pathlib import Path
import sys
from time import monotonic
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
from advance.sharpen import propose, verify
from milp.verify import objective


def model(cost, discrete, upper, rows):
    return dict(cost=list(map(F, cost)), integer=discrete, lower=[F(0)] * len(cost),
                upper=list(map(F, upper)), offset=F(-1, 2),
                rows=[(None if lo is None else F(lo), {j: F(a) for j, a in row.items()},
                       None if hi is None else F(hi)) for lo, row, hi in rows])


def minimum(p, points):
    costs = []
    for x in points:
        try:
            costs.append(objective(p, x))
        except ValueError:
            pass
    return min(costs)


def chain():
    # Column 1 can carry flow in the opposite direction across the first cut.
    return model([0, 0, 0, 2, 5, 3], [False] * 3 + [True] * 3, [1] * 6, [
        (-1, {0: -1, 1: 1}, -1),
        (0, {0: 1, 1: -1, 2: -1}, 0),
        (1, {2: 1}, 1),
        (None, {0: 1, 3: -2}, 0),
        (None, {1: 1, 4: -1}, 0),
        (None, {2: 1, 5: -2}, 0)])


def assignment():
    # Three items in two nonempty bins. Each bin has two separately paid overflows.
    rows = [(1, {i: 1, i+3: 1}, 1) for i in range(3)]
    for b in range(2):
        items = range(3*b, 3*b+3)
        rows.append((1, dict.fromkeys(items, 1), None))
        for r, (weight, limit) in enumerate([(2, 3), (1, 10)]):
            row = dict.fromkeys(items, weight)
            row[6+2*b+r] = -1
            rows.append((None, row, limit))
    return model([0]*6 + [1]*4, [True]*6 + [False]*4, [1]*6 + [5]*4, rows)


class Sharpen(unittest.TestCase):
    def test_signed_aggregate_and_disjoint_charges(self):
        p = chain()
        proof = dict(kind='sharpen', rule='cuts', groups=[['0'], ['0', '1']])
        best = minimum(p, product(range(2), repeat=6))
        self.assertEqual(best, F(9, 2))
        self.assertEqual(verify(p, proof), best)
        self.assertEqual(verify(p, propose(p, None, monotonic()+1)), best)
        self.assertIsNone(propose(p, None, monotonic()-1))
        for groups in [[['0'], ['0']], [['0', '1'], ['2']], [['0', '1', '2']],
                       [['3']], [[0]], [['00']], [['-1']], [['0', '0']]]:
            with self.assertRaises(ValueError):
                verify(p, dict(proof, groups=groups))

    def test_shared_indicator_and_negative_domains(self):
        p = chain()
        proof = dict(kind='sharpen', rule='cuts', groups=[['0'], ['2']])
        for key, j, value in [('lower', 1, -1), ('integer', 3, False), ('cost', 4, -1)]:
            changed = deepcopy(p)
            changed[key][j] = value
            with self.assertRaises(ValueError):
                verify(changed, proof)
        # Different flow columns use a single paid indicator.
        p['rows'][-1] = (None, {2: F(1), 3: F(-1)}, F(0))
        with self.assertRaises(ValueError):
            verify(p, proof)

    def test_private_steps_against_enumeration(self):
        proof = dict(kind='sharpen', rule='steps')
        for h in range(-1, 4):
            p = model([3, -1, -3, 2, -4, 2], [False] + [True]*5, [2, 1, 1, 5, 1, 5], [
                (None, {0: -1, 1: 5, 2: 3, 3: -2}, h),
                (None, {0: -1, 1: 5, 4: 3, 5: -2}, 1),
                (None, {0: 1}, 2)])
            points = product([F(i, 2) for i in range(5)], range(2), range(2),
                             range(6), range(2), range(6))
            self.assertEqual(verify(p, proof), minimum(p, points))
        for i in (1, 2, 3):
            changed = deepcopy(p)
            changed['integer'][i] = False
            with self.assertRaises(ValueError):
                verify(changed, proof)
        for i, value in [(0, 1), (1, -11), (3, 1)]:
            changed = deepcopy(p)
            changed['cost'][i] = value
            with self.assertRaises(ValueError):
                verify(changed, proof)

    def test_pattern_prices_against_all_assignments(self):
        p = assignment()
        proof = dict(kind='sharpen', rule='patterns', prices=['1', '1', '1', '-1'])
        points = (list(bits) + [1-b for b in bits] + [max(0, 2*sum(bits)-3), 0,
                  max(0, 3-2*sum(bits)), 0] for bits in product(range(2), repeat=3))
        self.assertEqual(verify(p, proof), minimum(p, points))
        # Prices 3,3,3,-5 pay for every singleton and pair but violate the triple.
        for prices in [['3', '3', '3', '-5'], ['1', '1', 1, '-1'], ['01', '1', '1', '-1']]:
            with self.assertRaises(ValueError):
                verify(p, dict(proof, prices=prices))
        p['rows'][5][1][6] = p['rows'][5][1].pop(7)
        with self.assertRaises(ValueError):
            verify(p, proof)


if __name__ == '__main__':
    unittest.main()
