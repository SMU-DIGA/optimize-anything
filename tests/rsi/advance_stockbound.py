"""Exhaustive small stock models and counterexamples to relaxed recognition."""
from copy import deepcopy
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path
from random import Random
import sys
from time import monotonic
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance.stockbound import propose, verify


def model(cost, bits, rows):
    return dict(
        cost=list(map(F, cost)),
        lower=[F(0)] * len(cost),
        integer=bits,
        upper=[F(1) if b else None for b in bits],
        offset=F(-7, 3),
        rows=[
            (None if l is None else F(l), {j: F(a) for j, a in row.items()}, F(h)) for l, row, h in rows
        ],
    )


def cycle(demand, cap, price, fees, assignment, opening):
    n = len(demand)
    rows = []
    sources = {}
    for i, d in enumerate(demand):
        prev = n + (i - 1) % n
        rows.extend(
            [
                (d, {i: 1, prev: 1, n + i: -1}, d),
                (None, {i: 1, 2 * n + i: -cap}, 0),
                (None, {i: 1, prev: 1}, cap),
            ]
        )
        sources.setdefault(assignment[i], []).append(i)
    for g, group in sources.items():
        rows.append((None, dict.fromkeys(group, 1) | {3 * n + g: -cap * n}, 0))
    return model(price + [0] * n + fees + opening, [False] * (2 * n) + [True] * (n + len(opening)), rows)


def optimum(demand, cap, price, fees, assignment, opening):
    # For any fixed gates the stock-flow matrix is a network matrix. Integer
    # capacities and demands admit an integral optimum. Enumerate every stock.
    best = None
    for stock in product(range(cap + 1), repeat=len(demand)):
        supply = [d + stock[i] - stock[i - 1] for i, d in enumerate(demand)]
        if any(x < 0 or x + stock[i - 1] > cap for i, x in enumerate(supply)):
            continue
        active = {i for i, x in enumerate(supply) if x}
        score = sum(fees[i] + price[i] * supply[i] for i in active)
        score += sum(opening[g] for g in {assignment[i] for i in active})
        if best is None or score < best:
            best = score
    return best


def paths(prices, fees):
    rows, cost, bits = [], [], []
    for r in range(2):
        a = 6 * r
        rows.extend(
            [
                (1, {a: 1, a + 2: -1, a + 3: 1}, 1),
                (1, {a + 1: 1, a + 2: 1, a + 3: -1}, 1),
                (None, {a: 1, a + 4: -2}, 0),
                (None, {a + 1: 1, a + 5: -2}, 0),
            ]
        )
        cost.extend(prices[r] + [1, 2] + fees[r])
        bits.extend([False] * 4 + [True] * 2)
    rows.extend([(None, {4: 1, 10: 1}, 1), (None, {5: 1, 11: 1}, 1)])
    return model(cost, bits, rows)


class Stock(unittest.TestCase):
    def certified(self, p):
        cert = propose(p, monotonic() + 2)
        self.assertIsNotNone(cert)
        return verify(p, json.loads(json.dumps(cert)))

    def test_cyclic_all_stock_states(self):
        rng = Random(35)
        for n in range(2, 6):
            for repeat in range(12):
                capacity = rng.randrange(2, 5)
                args = (
                    [rng.randint(1, capacity) for _ in range(n)],
                    capacity,
                    [F(rng.randrange(12), 4) for _ in range(n)],
                    [rng.randrange(6) for _ in range(n)],
                    [rng.randrange(2) for _ in range(n)],
                    [2, 5],
                )
                p = cycle(*args)
                self.assertEqual(self.certified(p), optimum(*args) + p['offset'], args)

    def test_pair_exclusion_and_price_scaling(self):
        rng = Random(36)
        for _ in range(40):
            prices = [[F(rng.randrange(12), 5) for _ in range(2)] for _ in range(2)]
            fees = [[rng.randrange(8) for _ in range(2)] for _ in range(2)]
            p = paths(prices, fees)
            # Both items need one setup and there is room for exactly two.
            best = min(
                sum(fees[i][t] + 2 * prices[i][t] + 1 + t for i, t in enumerate(order))
                for order in ((0, 1), (1, 0))
            )
            self.assertEqual(self.certified(p), best + p['offset'])

    def test_branch_evidence_and_counterexamples(self):
        p = paths([[0, 9], [0, 7]], [[1, 1], [1, 1]])
        cert = propose(p, monotonic() + 1)
        self.assertTrue(cert['tree'])
        weaker = dict(cert, tree=[])
        self.assertLess(verify(p, weaker), verify(p, cert))
        for wrong in (
            ['4', '11', [], []],
            ['4', '4', [], []],
            ['04', '10', [], []],
            ['4', 10, [], []],
            ['4', '10', []],
            ['4', '10', None, []],
        ):
            self.assertRaises(ValueError, verify, p, dict(cert, tree=wrong))
        p['rows'][-2] = (None, {4: F(1), 10: F(1)}, F(2))
        self.assertRaises(ValueError, verify, p, cert)

    def test_invalid_gate_capacity_stock_and_ignored_cost(self):
        p = cycle([1, 2, 1], 3, [1, 2, 3], [5, 4, 6], [0, 1, 0], [7, 8])
        cert = propose(p, monotonic() + 1)
        self.assertIsNone(propose(p, monotonic() - 1))
        self.assertRaises(ValueError, verify, p, dict(cert, bound='999999'))
        for field, index, value in [
            ('lower', 0, None),
            ('integer', 6, False),
            ('cost', 3, F(-1)),
            ('upper', 9, F(2)),
            ('cost', 0, F(1, 10**7)),
        ]:
            q = deepcopy(p)
            q[field][index] = value
            self.assertRaises(ValueError, verify, q, cert)
        for i, j, v in ((0, 3, -2), (1, 0, -1), (2, 5, 2), (-2, 0, -1)):
            q = deepcopy(p)
            q['rows'][i][1][j] = F(v)
            self.assertRaises(ValueError, verify, q, cert)


if __name__ == '__main__':
    unittest.main()
