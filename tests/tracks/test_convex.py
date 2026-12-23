"""Exact checker and native methods for convex programs, against enumeration of active sets."""
from fractions import Fraction as F
from itertools import combinations
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from tools.tracks.check import convex

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get('OA_TRACKS', ROOT/'target/release/oa-tracks'))
METHODS = 'ipm', 'admm', 'pdhg'


def write(cost, rows, box, quadratic=(), offset=0):
    """QPS bytes of min offset + cost x + x'Qx/2 with rows (low, coefficients, high)."""
    kinds, sides, ranges = [], [f' R C {-offset}'], []
    for i, (low, _, high) in enumerate(rows):
        kinds.append(f' {"E" if low == high else "L" if low is None else "G"} r{i}')
        sides.append(f' R r{i} {high if low is None else low}')
        if None not in (low, high) and low != high:
            ranges.append(f' G r{i} {high - low}')
    columns, bounds = [], []
    for j, c in enumerate(cost):
        columns += [f' x{j} C {c}', *(f' x{j} r{i} {row[j]}' for i, (_, row, _) in enumerate(rows) if row[j])]
        low, high = box[j]
        bounds += [f' MI b x{j}' if low is None else f' LO b x{j} {low}', *([] if high is None else [f' UP b x{j} {high}'])]
    square = ['QUADOBJ', *(f' x{i} x{j} {v}' for i, j, v in quadratic)] if quadratic else []
    return '\n'.join(['NAME T', 'ROWS', ' N C', *kinds, 'COLUMNS', *columns, 'RHS', *sides,
                      *(['RANGES', *ranges] if ranges else []), 'BOUNDS', *bounds, *square, 'ENDATA', '']).encode()


# min x^2 + y^2 - 2x - 4y + 1 with x + y <= 2: x = 1/2, y = 3/2, price -1, value -7/2.
SMALL = write([-2, -4], [(None, [1, 1], 2)], [(0, None), (0, 5)], [(0, 0, 2), (1, 1, 2)], 1)
BEST = dict(solution=[0.5, 1.5], evidence={'row_prices': [-1]})


def gauss(matrix, right):
    """Solution of a square rational system, None if singular."""
    a = [[F(v) for v in row] + [F(b)] for row, b in zip(matrix, right)]
    for k in range(len(a)):
        p = next((i for i in range(k, len(a)) if a[i][k]), None)
        if p is None:
            return None
        a[k], a[p] = a[p], a[k]
        a[k] = [v/a[k][k] for v in a[k]]
        for i in range(len(a)):
            if i != k and a[i][k]:
                a[i] = [v - a[i][k]*w for v, w in zip(a[i], a[k])]
    return [row[-1] for row in a]


def optimum(cost, rows, box, q):
    """Least value over the stationary points of all active sets, for a bounded optimum."""
    n = len(cost)
    limits = [(row, s) for low, row, high in rows for s in {low, high} - {None}]
    limits += [([int(i == j) for i in range(n)], s) for j in range(n) for s in {*box[j]} - {None}]
    best = None
    for size in range(n + 1):
        for active in combinations(limits, size):
            k = [[*q[i], *(row[i] for row, _ in active)] for i in range(n)]
            k += [[*row, *[0]*size] for row, _ in active]
            x = gauss(k, [-c for c in cost] + [s for _, s in active])
            if x is None:
                continue
            x = x[:n]
            inside = all((low is None or low <= v) and (high is None or v <= high) for (low, high), v in [
                *zip(box, x), *(((low, high), sum(a*b for a, b in zip(row, x))) for low, row, high in rows)])
            if inside:
                value = sum(c*v for c, v in zip(cost, x)) + sum(q[i][j]*x[i]*x[j] for i in range(n) for j in range(n))/2
                best = value if best is None else min(best, value)
    return best


def sample(rng, linear):
    n, m = rng.randint(2, 3), rng.randint(1, 3)
    inside = [rng.randint(-2, 2) for _ in range(n)]
    box = [(v - rng.randint(0, 2), v + rng.randint(1, 3)) for v in inside]
    if not linear:
        box = [(rng.choice([low, None]), rng.choice([high, None])) for low, high in box]
    rows = []
    for _ in range(m):
        row = [rng.randint(-3, 4) for _ in range(n)]
        v = sum(a*b for a, b in zip(row, inside))
        rows.append(rng.choice([(v, row, v), (None, row, v + 1), (v - 1, row, None), (v - 1, row, v + 2)]))
    root = [[rng.randint(-2, 2) for _ in range(n)] for _ in range(n)]
    q = [[0 if linear else sum(r[i]*r[j] for r in root) + (i == j) for j in range(n)] for i in range(n)]
    return [rng.randint(-5, 5) for _ in range(n)], rows, box, q


def solve(raw, method, seconds=2, seed=1, code=0):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'m.qps'
        path.write_bytes(raw)
        done = subprocess.run([BINARY, 'convex', path, '--method', method, '--time', str(seconds), '--seed', str(seed)],
                              capture_output=True, timeout=30)
    if done.returncode != code:
        raise AssertionError(f'exit {done.returncode}: {done.stderr.decode()[-300:]}')
    return json.loads(done.stdout) if not code else done.stderr.decode()


class Checker(unittest.TestCase):
    def test_optimum(self):
        r = convex.check(SMALL, BEST)
        self.assertEqual((r['objective'], r['bound'], r['violation']), (F(-7, 2), F(-7, 2), 0))
        self.assertTrue(r['exact_feasible'])
        self.assertEqual((r['duality_gap'], r['dual_residual']), (0, 0))
        self.assertIn('proved by diagonal dominance', r['bound_kind'])
        self.assertIsNone(convex.check(SMALL, dict(solution=[0.5, 1.5]))['bound'])

    def test_any_evidence_gives_a_valid_bound(self):
        rng = random.Random(3)
        for _ in range(50):
            evidence = {'row_prices': [rng.uniform(-4, 2)], 'point': [rng.uniform(-3, 3), rng.uniform(-3, 6)]}
            bound = convex.check(SMALL, BEST | dict(evidence=evidence))['bound']
            self.assertLessEqual(bound, F(-7, 2))

    def test_no_solution_is_no_result(self):
        self.assertIsNone(convex.check(SMALL, dict(solution=None))['objective'])

    def test_rejects(self):
        for x in ([0.5], [0.5, 1.5, 0], [0.5, 1.50001], [-1e-5, 1], [0, 5.1], ['0.5', 1.5], [None, 1], [True, 1],
                  [float('nan'), 1], [float('inf'), 1], 'text'):
            with self.assertRaises(ValueError, msg=str(x)):
                convex.check(SMALL, dict(solution=x))
        for y in ([], [1, 2], [float('nan')], ['1'], 3):
            with self.assertRaises(ValueError, msg=str(y)):
                convex.check(SMALL, BEST | dict(evidence={'row_prices': y}))
        with self.assertRaises(ValueError):
            convex.check(SMALL, BEST | dict(evidence={'row_prices': [-1], 'point': [0]}))

    def test_tolerance_is_reported(self):
        r = convex.check(SMALL, BEST | dict(solution=[0.5, 1.5 + 1e-7]))
        self.assertFalse(r['exact_feasible'])
        self.assertAlmostEqual(r['violation'], 1e-7, 12)

    def test_curvature(self):
        def quadratic(*entries):
            return write([0, 0], [], [(-1, 1), (-1, 1)], entries)
        point = dict(solution=[0, 0], evidence={'row_prices': []})
        for entries in ([(0, 0, -1)], [(0, 1, 1)], [(0, 0, 1), (0, 1, 2), (1, 1, 3)]):
            with self.assertRaises(ValueError, msg=str(entries)):
                convex.check(quadratic(*entries), point)
        r = convex.check(quadratic((0, 0, 1), (0, 1, 2), (1, 1, 4)), point)
        self.assertEqual(r['bound'], 0)
        self.assertIn('exact elimination', r['bound_kind'])

    def test_infinite_bounds(self):
        # min -x with x + y <= 9 and no price: the row still implies x <= 9.
        point = dict(solution=[1, 0], evidence={'row_prices': [0]})
        self.assertEqual(convex.check(write([-1, 0], [(None, [1, 1], 9)], [(0, None)]*2), point)['bound'], -9)
        # min x + y with x + y >= 1: a price above 1 is wrong, a change of the price itself repairs the bound.
        point = dict(solution=[1, 0], evidence={'row_prices': [1.5]})
        r = convex.check(write([1, 1], [(1, [1, 1], None)], [(0, None)]*2), point)
        self.assertEqual(r['bound'], 1)
        self.assertIn('repaired', r['bound_kind'])
        # No price can help where the problem is unbounded.
        r = convex.check(write([-1, 1], [(1, [1, 1], None)], [(0, None)]*2), point)
        self.assertIsNone(r['bound'])

    def test_random_bounds(self):
        rng = random.Random(4)
        finite = 0
        for case in range(60):
            cost, rows, box, q = sample(rng, case % 3 == 0)
            best = optimum(cost, rows, box, q)
            raw = write(cost, rows, box, [(i, j, q[i][j]) for i in range(len(q)) for j in range(i + 1) if q[i][j]])
            p = convex.load(raw)
            for _ in range(5):
                x = [round(rng.uniform(-3, 3)*2**20) for _ in cost]
                y = [rng.uniform(-3, 3).as_integer_ratio() for _ in rows]
                bound = convex.dual(p, x, 20, y)['strict']
                if bound is not None:
                    finite += 1
                    self.assertLessEqual(bound, best, case)
        self.assertGreater(finite, 150)


@unittest.skipUnless(BINARY.exists(), 'native binary is not built')
class Native(unittest.TestCase):
    def near(self, raw, best, method, slack=1e-6):
        r = convex.check(raw, solve(raw, method))
        self.assertLess(abs(F(r['objective']) - best), slack*(1 + abs(best)), method)
        if r['bound'] is not None:
            self.assertLessEqual(r['bound'], best, method)
        return r

    def test_small(self):
        for method in METHODS:
            self.near(SMALL, F(-7, 2), method)

    def test_enumeration(self):
        rng = random.Random(7)
        bounded = 0
        for case in range(24):
            cost, rows, box, q = sample(rng, case % 2 == 0)
            best = optimum(cost, rows, box, q)
            raw = write(cost, rows, box, [(i, j, q[i][j]) for i in range(len(q)) for j in range(i + 1) if q[i][j]])
            for method in METHODS:
                with self.subTest(case=case, method=method):
                    r = self.near(raw, best, method)
                    bounded += r['bound'] is not None and best - F(r['bound']) < 1e-5*(1 + abs(best))
        self.assertGreater(bounded, 60)

    def test_edge_cases(self):
        cases = [
            (write([1, -1], [], [(2, 3), (2, 3)]), -1),
            (write([1, 1], [(1, [1, 1], 1)], [(1, 1), (0, 0)]), 1),
            (write([0, 0], [(1, [1, 1], 1)], [(None, None)]*2), 0),
            (write([-2], [], [(None, None)], [(0, 0, 2)]), -1),
            (write([1, 0], [(1, [2, 0], None), (None, [0, 0], 3)], [(None, None), (0, None)]), F(1, 2)),
            # Dependent rows.
            (write([1, 2], [(2, [1, 1], 2), (4, [2, 2], 4)], [(0, None)]*2), 2)]
        for k, (raw, best) in enumerate(cases):
            for method in METHODS:
                with self.subTest(case=k, method=method):
                    self.near(raw, best, method)

    def test_bad_input_is_no_crash(self):
        integer = SMALL.replace(b' x0 C', b" M 'MARKER' 'INTORG'\n x0 C", 1)
        for method in METHODS:
            self.assertIn('nteger', solve(integer, method, code=2))
            solve(b'', method, code=2)
            solve(SMALL[:60], method, code=2)
            # Infeasible and unbounded problems end with some point that the checker judges.
            solve(write([1], [(3, [1], None)], [(0, 1)]), method, 0.5)
            solve(write([-1, 0], [(0, [1, -1], 0)], [(0, None)]*2), method, 0.5)


if __name__ == '__main__':
    unittest.main()
