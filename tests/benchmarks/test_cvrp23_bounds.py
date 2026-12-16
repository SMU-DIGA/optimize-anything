"""Exact lower-bound replay against small enumerated vehicle routing optima."""
from fractions import Fraction
from itertools import combinations, permutations
from math import ceil
from pathlib import Path
from random import Random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks.cvrp.verify import _distance, _parse
from tools.rsi.cvrp22.check import check

SCALE = 1_000_000


def instance(capacity, demands, customers):
    points = [(0, 0), *customers]
    lines = ['NAME : example', 'TYPE : CVRP', f'DIMENSION : {len(points)}',
             'EDGE_WEIGHT_TYPE : EUC_2D', f'CAPACITY : {capacity}', 'NODE_COORD_SECTION']
    lines.extend(f'{i+1} {x} {y}' for i, (x, y) in enumerate(points))
    lines.append('DEMAND_SECTION')
    lines.extend(f'{i+1} {q}' for i, q in enumerate([0, *demands]))
    return '\n'.join([*lines, 'DEPOT_SECTION', '1', '-1', 'EOF', '']).encode('ascii')


def optimum(raw):
    """Every customer ordering, with every placement of returns to the depot."""
    points, q, cap = _parse(raw)
    n = len(q) - 1
    d = [[_distance(i, j) for j in points] for i in points]
    best = 2 * sum(d[0])
    for order in permutations(range(1, n + 1)):
        for mask in range(1 << (n - 1)):
            load = previous = cost = 0
            for k, i in enumerate(order):
                load += q[i]
                if load > cap:
                    break
                cost += d[previous][i]
                previous = i
                if (mask >> k) & 1:
                    cost += d[i][0]
                    load = previous = 0
            else:
                best = min(best, cost + d[previous][0])
    return best


def enumerate_prices(raw, witness):
    """Independently minimize each edge term over all integral prefix loads."""
    points, q, cap = _parse(raw)
    degree, load, cuts = (witness[name] for name in ('degree', 'load', 'cuts'))
    value = 2 * sum(degree) + sum(Fraction(2*x*y, cap) for x, y in zip(q, load))
    for side, mu in cuts:
        value -= mu * (len(side) - ceil(Fraction(sum(q[i] for i in side), cap)))
    for i, j in combinations(range(len(q)), 2):
        base = SCALE * _distance(points[i], points[j]) - degree[i] - degree[j]
        base += sum(mu for side, mu in cuts if i in side and j in side)
        costs = [0]
        for served in range(q[i], cap - q[j] + 1):
            signed = Fraction(2*served, cap) - 1
            costs.append(base + signed * (load[j] - load[i]))
        value += min(costs) * (1 if i else 2)
    return ceil(value / SCALE)


class BoundsReplay(unittest.TestCase):
    def test_depot_edge_twice_and_incompatible_customer_pairs(self):
        # Each customer must be served alone. A huge price on its degree
        # cancels only when both copies of the depot edge are charged.
        raw = instance(3, [2, 2], [(3, 4), (6, 8)])
        witness = dict(degree=[0, 10**50, 10**50], load=[0, 0, 0], cuts=[])
        self.assertEqual(check(raw, witness), 30)
        self.assertEqual(optimum(raw), 30)

    def test_rounded_capacity_cut_closes_the_gap(self):
        raw = instance(4, [2, 2, 2], [(3, 4)] * 3)
        witness = dict(degree=[0] + [5*SCALE]*3, load=[0]*4, cuts=[])
        self.assertEqual(check(raw, witness), 0)
        witness['cuts'].append([[1, 2, 3], 10*SCALE])
        self.assertEqual(check(raw, witness), 20)
        self.assertEqual(optimum(raw), 20)

    def test_round_up_once_for_positive_and_negative_values(self):
        raw = instance(3, [1], [(3, 4)])
        for price, expected in [(5*SCALE, 4), (-1, 0), (-2*SCALE, -1)]:
            witness = dict(degree=[0, 0], load=[0, price], cuts=[])
            self.assertEqual(check(raw, witness), expected)

    def test_small_optima_and_enumerated_flows(self):
        rng = Random(23)
        for n in range(1, 6):
            for sample in range(5):
                cap = rng.randint(2, 9)
                raw = instance(cap, [rng.randint(1, cap) for _ in range(n)],
                               [(rng.randint(-6, 6), rng.randint(-6, 6)) for _ in range(n)])
                exact = optimum(raw)
                for trial in range(12):
                    witness = {
                        key: [0] + [rng.randint(-3*SCALE, 8*SCALE) for _ in range(n)]
                        for key in ('degree', 'load')
                    }
                    witness['cuts'] = [
                        [list(side), rng.randint(1, 5*SCALE)]
                        for size in range(2, n + 1)
                        for side in combinations(range(1, n + 1), size) if rng.randrange(3) == 0
                    ]
                    with self.subTest(n=n, sample=sample, trial=trial):
                        value = check(raw, witness)
                        self.assertEqual(value, enumerate_prices(raw, witness))
                        self.assertLessEqual(value, exact)

    def test_reject_malformed_prices_and_cuts(self):
        raw = instance(4, [2, 2], [(0, 1), (3, 4)])
        valid = dict(degree=[0, 1, 2], load=[0, -1, 2], cuts=[])
        mutations = [None, [], {}, dict(valid, objective=99)]
        for field in ('degree', 'load'):
            for vector in (None, (), (0, 1, 2), [0, 1], [0, 0, 0, 0], [1, 0, 0],
                           [False, 0, 0], [0, True, 0], [0, 1.0, 0], [0, 0, '0']):
                mutations.append({**valid, field: vector})
        for cuts in (None, {}, (), [None], [[]], [[[1]]], [[[1], 1, 2]],
                     [[[1], 1], [[1], 2]]):
            mutations.append(dict(valid, cuts=cuts))
        for side in (None, [], (1,), [1, 1], [2, 1], [0], [-1], [3], [True], [1.0], [[]]):
            mutations.append(dict(valid, cuts=[[side, 1]]))
        for mu in (None, -1, 0, True, 1.0, '1'):
            mutations.append(dict(valid, cuts=[[[1, 2], mu]]))
        for witness in mutations:
            with self.subTest(witness=witness), self.assertRaises(ValueError):
                check(raw, witness)
        with self.assertRaises(ValueError):
            check(raw.replace(b'CAPACITY : 4', b'CAPACITY : 1'), valid)


if __name__ == '__main__':
    unittest.main()
