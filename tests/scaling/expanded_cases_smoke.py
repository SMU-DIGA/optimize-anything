#!/usr/bin/env python3
"""Check the fixed workload without a solver, a network or numerical packages."""
from collections import Counter
import csv
from fractions import Fraction
import hashlib
from itertools import permutations
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/scaling'))
from expanded_cases import cases


def solve_square(matrix, rhs):
    """Small exact elimination for the strictly diagonally dominant blocks."""
    rows = [list(map(Fraction, row)) + [Fraction(b)] for row, b in zip(matrix, rhs)]
    for i, row in enumerate(rows):
        pivot = row[i]
        rows[i] = [v / pivot for v in row]
        for j, other in enumerate(rows):
            if i != j and other[i]:
                rows[j] = [v - other[i] * w for v, w in zip(other, rows[i])]
    return [r[-1] for r in rows]


class ExpandedCases(unittest.TestCase):
    def test_manifest(self):
        with (ROOT / 'docs/scaling/runs.csv').open(newline='') as stream:
            original = {(r['family'], int(r['size']), int(r['seed'])): r['input_sha256']
                        for r in csv.DictReader(stream)}
        digest = hashlib.sha256()
        counts = Counter()
        seen = set()
        for family, size, seed, lp, expected in cases():
            key = family, size, seed
            self.assertNotIn(key, seen)
            seen.add(key)
            counts[family] += 1
            self.assertEqual(len(lp['variables']), size)
            self.assertEqual(len(lp['objective']), size)
            self.assertTrue(all(v['kind'] == 'continuous' for v in lp['variables']))
            self.assertTrue(all(len(r['coefficients']) == size for r in lp['constraints']))
            data = json.dumps(lp, sort_keys=True, separators=(',', ':')).encode()
            self.assertLess(len(data), 8 * 1024 * 1024)
            sha = hashlib.sha256(data).hexdigest()
            digest.update(json.dumps([family, size, seed, sha, expected]).encode() + b'\n')
            if family in ('sparse', 'dense'):
                self.assertIsNone(expected)
                if size <= 64:
                    self.assertEqual(sha, original[key])
            elif family == 'unbalanced':
                self.assertEqual(expected, 'infeasible')
                self.assertEqual(lp['objective'], balanced['objective'])
                self.assertEqual(lp['constraints'][:-1], balanced['constraints'][:-1])
                last = lp['constraints'][-1]
                self.assertEqual(last, dict(balanced['constraints'][-1], rhs='3'))
                self.assertTrue(all(r['relation'] == 'eq' for r in lp['constraints']))
                # Each set of equations sums to total shipment, yet their
                # required totals differ by one, even over continuous flows.
                rows = lp['constraints']
                split = size // rows[0]['coefficients'].count('1')
                totals = []
                for group in (rows[:split], rows[split:]):
                    columns = zip(*(r['coefficients'] for r in group))
                    self.assertTrue(all(sum(map(int, col)) == 1 for col in columns))
                    totals.append(sum(int(r['rhs']) for r in group))
                self.assertEqual(totals[0] + 1, totals[1])
            elif family == 'transport':
                balanced = lp
            elif family == 'boundary':
                self.assertEqual(Fraction(expected), Fraction(size, 2))
                for row in lp['constraints']:
                    self.assertEqual(sum(map(int, row['coefficients'])), 2 * Fraction(row['rhs']))
        self.assertEqual(len(seen), 39)
        self.assertEqual(counts['boundary'], 3)
        self.assertEqual(digest.hexdigest(),
                         'd5c9130ec26932a22cd96c6135f0731e2af75783049ad6d268a6840a392aae18')

    def test_small_optima(self):
        # First grid point. Enumerate independent sets and 8-unit shipments.
        batch = iter(cases())
        _, n, _, path, expected = next(batch)
        weights = list(map(int, path['objective']))
        optimum = max(sum(w for j, w in enumerate(weights) if mask >> j & 1)
                      for mask in range(1 << n) if not mask & (mask << 1))
        self.assertEqual(str(optimum), expected)
        _, _, _, blocks, expected = next(batch)
        value = 0
        for start in range(0, n, 8):
            rows = blocks['constraints'][start:start + 8]
            cols = [row['coefficients'].index('4') for row in rows]
            a = [[row['coefficients'][i] for i in cols] for row in rows]
            b = [Fraction(row['rhs']) for row in rows]
            c = [int(blocks['objective'][i]) for i in cols]
            x = solve_square(a, b)
            y = solve_square(zip(*a), c)
            self.assertTrue(all(-1 <= v <= 1 for v in x))
            self.assertTrue(all(v >= 0 if r['relation'] == 'le' else v <= 0
                                for r, v in zip(rows, y)))
            primal = sum(v * w for v, w in zip(c, x))
            self.assertEqual(primal, sum(v * w for v, w in zip(b, y)))
            value += primal
        self.assertEqual(str(value), expected)
        _, _, _, transport, expected = next(batch)
        costs = list(map(int, transport['objective']))
        optimum = min(sum(costs[4 * (i // 2) + dest] for i, dest in enumerate(destinations))
                      for destinations in permutations(list(range(4)) * 2))
        self.assertEqual(str(optimum), expected)


if __name__ == '__main__':
    unittest.main()
