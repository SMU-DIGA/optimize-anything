"""Exact checker, native methods and baselines for quadratic models, against enumeration."""
from fractions import Fraction as F
from itertools import product
import json
import math
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from tools.tracks.check import qplib

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get('OA_TRACKS', ROOT/'target/release/oa-tracks'))
PYTHON = ROOT/'artifacts/tracks/env/bin/python'
INF = '1.79769313486232E+308'


def section(values, default):
    known = [(i + 1, v) for i, v in enumerate(values) if v != default]
    return [default, len(known), *(f'{i} {v}' for i, v in known)]


def write(code, n, quad, c, rows=(), box=None, kinds=None, sense='minimize', constant=0):
    """QPLIB bytes. Terms (i, j, v) mean v*x_i*x_j. Rows are (low, linear terms, products, high), None is open."""
    out = ['T', code, sense, n] + ([] if code[2] in 'NB' else [len(rows)])
    if code[0] != 'L':
        out += [len(quad), *(f'{max(i, j) + 1} {min(i, j) + 1} {2*v}' for i, j, v in quad)]
    out += section(c, 0) + [constant]
    if code[2] not in 'NB':
        if code[2] in 'DCQ':
            terms = [f'{r + 1} {max(i, j) + 1} {min(i, j) + 1} {2*v}' for r, row in enumerate(rows) for i, j, v in row[2]]
            out += [len(terms), *terms]
        terms = [f'{r + 1} {j + 1} {v}' for r, row in enumerate(rows) for j, v in row[1]]
        out += [len(terms), *terms]
    out.append(INF)
    if code[2] not in 'NB':
        out += section(['-' + INF if r[0] is None else r[0] for r in rows], '-' + INF)
        out += section([INF if r[3] is None else r[3] for r in rows], INF)
    if code[1] != 'B':
        out += section(['-' + INF if b[0] is None else b[0] for b in box], 0)
        out += section([INF if b[1] is None else b[1] for b in box], INF)
    if code[1] in 'MG':
        out += section(kinds, 0)
    # Starting points and names follow in the format. Readers may stop before them.
    out += section([0]*n, 0) + ([] if code[2] in 'NB' else section([0]*len(rows), 0)) + section([0]*n, 0) + [0, 0]
    return '\n'.join(map(str, out)).encode() + b'\n'


def brute(n, quad, c, rows, grid, sense=1):
    """Best value over all points of the grid, or None."""
    best = None
    for x in product(*grid):
        for low, linear, quads, high in rows:
            a = sum(v*x[j] for j, v in linear) + sum(v*x[i]*x[j] for i, j, v in quads)
            if low is not None and a < low or high is not None and a > high:
                break
        else:
            value = sense*(sum(a*b for a, b in zip(c, x)) + sum(v*x[i]*x[j] for i, j, v in quad))
            best = value if best is None else min(best, value)
    return None if best is None else sense*best


# min x*y - 2x - y + 3 with x + y <= 3 and x*x + y*y >= 2, x integer in [0, 2], y in [0, 1.5].
# At x = 2 the objective is y - 1 and the rows hold for every y <= 1: the optimum is (2, 0) with -1.
SMALL = write('QMQ', 2, [(0, 1, 1)], [-2, -1], [(None, [(0, 1), (1, 1)], [], 3), (2, [], [(0, 0, 1), (1, 1, 1)], None)],
              [(0, 2), (0, 1.5)], [1, 0], constant=3)


class Checker(unittest.TestCase):
    def test_accepts_the_optimum(self):
        out = qplib.check(SMALL, dict(solution=[2, 0.0]))
        self.assertEqual((out['objective'], out['exact_feasible'], out['violation'], out['bound']), (-1, True, 0.0, None))
        self.assertEqual(qplib.check(SMALL, dict(solution=['2', '0.5E0']))['objective'], F(-1, 2))

    def test_rejects_tampered_points(self):
        for bad in ([1.5, 1], [3, 0], [2, -1e-12], [2, 1.5], [0, 0], [2], [2, 0, 0], [2, math.nan], [2, True], [2, None],
                    ['2', '0x1'], ['2', '1_0'], ['2', '1/2'], [2, '1E999999999'], 'text', {'0': 2}):
            with self.subTest(str(bad)), self.assertRaises(ValueError):
                qplib.check(SMALL, dict(solution=bad))

    def test_tolerance_is_relative_and_reported(self):
        out = qplib.check(SMALL, dict(solution=[2, 1.000002]))
        self.assertFalse(out['exact_feasible'])
        self.assertAlmostEqual(out['violation'], 2e-6/3)
        with self.assertRaises(ValueError):
            qplib.check(SMALL, dict(solution=[2, 1.000004]))

    def test_entries_count_half_and_once(self):
        # The text says 2 1 6 and 2 2 5: 3*x*y + 2.5*y*y.
        text = write('QCB', 2, [(0, 1, 3), (1, 1, 2.5)], [0, 0], box=[(-9, 9)]*2)
        self.assertIn(b'2 1 6\n2 2 5.0\n', text)
        self.assertEqual(qplib.check(text, dict(solution=[2, 1]))['objective'], F(17, 2))

    def test_no_solution_is_no_error(self):
        self.assertIsNone(qplib.check(SMALL, dict(solution=None))['objective'])

    def test_interval_bound(self):
        evidence = dict(evidence={'kind': 'interval'})
        out = qplib.check(SMALL, dict(solution=[2, 0], **evidence))
        self.assertEqual((out['bound_kind'], out['bound']), ('interval', F(-5, 2)))
        qplib.check(SMALL, dict(bound=-2.5, **evidence))
        with self.assertRaises(ValueError):
            qplib.check(SMALL, dict(bound=-2.4, **evidence))
        # A claim without its evidence never becomes a bound.
        self.assertIsNone(qplib.check(SMALL, dict(bound=-1, solution=[2, 0]))['bound'])

    def test_interval_bound_is_valid(self):
        rng = random.Random(5)
        for k in range(40):
            quad = [(i, j, rng.randint(-5, 5)) for i in range(3) for j in range(i + 1)]
            c = [rng.randint(-5, 5) for _ in range(3)]
            box = [(a, a + rng.randint(0, 3)) for a in (rng.randint(-3, 1) for _ in range(3))]
            sense = 1 if k % 2 else -1
            text = write('QIB', 3, quad, c, box=box, sense='minimize' if k % 2 else 'maximize')
            best = brute(3, quad, c, [], [range(a, b + 1) for a, b in box], sense)
            bound = qplib.check(text, dict(evidence={'kind': 'interval'}))['bound']
            self.assertLessEqual(sense*bound, sense*best)

    def test_malformed_input(self):
        for text in (b'', b'T\nQXL\n', SMALL[:60], SMALL.replace(b'minimize', b'improve')):
            with self.assertRaises((ValueError, IndexError)):
                qplib.check(text, dict(solution=[2, 0]))


# min x*y with x + y >= 1 on [-1, 2]^2: -2 at (-1, 2).
TREE = write('QCQ', 2, [(0, 1, 1)], [0, 0], [(1, [(0, 1), (1, 1)], [], None)], [(-1, 2)]*2)


def tree(nodes, duals, factors=()):
    return dict(kind='tree', nodes=nodes, duals=duals, factors=list(factors))


class Proof(unittest.TestCase):
    PLAIN = dict(cost=1, rows=[], shares=[])

    def bound(self, evidence, text=TREE, **more):
        return qplib.check(text, dict(evidence=evidence, **more))['bound']

    def test_planes_by_hand(self):
        # x*y >= -x - y - 1 is -5 at (2, 2), and x*y >= 2x + 2y - 4 is -8 at (-1, -1).
        self.assertEqual(self.bound(tree([['d', 0]], [self.PLAIN])), -5)
        self.assertEqual(self.bound(tree([['d', 0]], [dict(self.PLAIN, shares=[[0, 1, 0]])])), -8)
        # Halves of both are x/2 + y/2 - 5/2, and half of the row leaves -2.
        half = dict(cost=1, rows=[[0, 0.5]], shares=[[0, 1, 0.5]])
        self.assertEqual(self.bound(tree([['d', 0]], [half])), -2)
        self.assertEqual(self.bound(tree([['s', 0, 0.5], ['d', 0], ['d', 0]], [half]), bound=-2), -2)

    def test_leaves_without_points(self):
        # x <= -1 leaves only y = 2, and x <= -1.5 is outside.
        evidence = tree([['s', 0, -1], ['r', -1], ['d', 0]], [dict(cost=1, rows=[[0, 0.5]], shares=[[0, 1, 0.5]])])
        self.assertEqual(self.bound(evidence), -2)
        text = TREE.replace(b'-' + INF.encode() + b'\n1\n1 1', b'-' + INF.encode() + b'\n1\n1 3.5')
        self.assertNotEqual(text, TREE)
        inner = [['s', 0, 1], ['r', 0], ['d', 0]]
        self.assertEqual(self.bound(tree(inner, [self.PLAIN]), text), -2)
        empty = dict(cost=0, rows=[[0, 1]], shares=[])
        self.assertEqual(self.bound(tree([['s', 0, 1], ['d', 1], ['d', 0]], [self.PLAIN, empty]), text), -2)
        with self.assertRaises(ValueError):
            self.bound(tree([['s', 0, 1], ['d', 0], ['d', 1]], [self.PLAIN, empty]), text)
        with self.assertRaises(ValueError):
            self.bound(tree([['s', 0, 1], ['d', 0], ['r', 0]], [self.PLAIN]), text)

    def test_rejects_tampered_trees(self):
        half = dict(cost=1, rows=[[0, 0.5]], shares=[[0, 1, 0.5]])
        good = tree([['s', 0, 0.5], ['d', 0], ['d', 0]], [half])
        self.bound(good, bound=-2)
        for name, bad in dict(
                missing_leaf=good | dict(nodes=good['nodes'][:2]), extra_leaf=good | dict(nodes=good['nodes'] + [['d', 0]]),
                outside=good | dict(nodes=[['s', 0, 2.5], ['d', 0], ['d', 0]]), variable=good | dict(nodes=[['s', 2, 0.5], ['d', 0], ['d', 0]]),
                sign=good | dict(duals=[dict(half, rows=[[0, -0.5]])]), row=good | dict(duals=[dict(half, rows=[[1, 0.5]])]),
                negative=good | dict(duals=[dict(half, rows=[[-1, 0.5]])]), share=good | dict(duals=[dict(half, shares=[[0, 1, 1.5]])]),
                weaker=good | dict(duals=[dict(half, rows=[[0, 0.2]])]), nan=good | dict(duals=[dict(half, rows=[[0, math.nan]])]),
                weight=good | dict(duals=[dict(half, cost=2)]), empty=good | dict(duals=[dict(half, cost=0)]),
                dual=good | dict(nodes=[['d', 1]]), kind=good | dict(nodes=[['x', 0]]), row_leaf=good | dict(nodes=[['r', 0]]),
                no_nodes=dict(kind='tree'), factor=good | dict(factors=[[0, 1, 0, 0]])).items():
            with self.subTest(name), self.assertRaises(ValueError):
                self.bound(bad, bound=-2)

    def test_splits_of_integers_leave_no_gap(self):
        text = write('QIN', 2, [(0, 1, 1)], [0, 0], box=[(-1, 2)]*2)
        self.assertEqual(self.bound(tree([['s', 0, 0], ['d', 0], ['d', 0]], [self.PLAIN]), text), -3)
        for value in (0.5, 2):
            with self.assertRaises(ValueError):
                self.bound(tree([['s', 0, value], ['d', 0], ['d', 0]], [self.PLAIN]), text)

    def test_open_sides(self):
        text = write('QCQ', 2, [(0, 1, 1)], [0, 0], [(1, [(0, 1), (1, 1)], [], None)], [(0, None)]*2)
        self.assertEqual(self.bound(tree([['d', 0]], [self.PLAIN]), text), 0)
        with self.assertRaises(ValueError):
            self.bound(tree([['d', 0]], [dict(self.PLAIN, shares=[[0, 1, 0.5]])]), text)

    def test_least_value_of_a_parabola(self):
        # 4x^2 + x is -1/16 at x = -1/8, although all numbers are whole. On the integers it is 0.
        for code, best in ('QCN', F(-1, 16)), ('QIN', 0):
            text = write(code, 1, [(0, 0, 4)], [1], box=[(-1, 2)])
            self.assertAlmostEqual(float(self.bound(tree([['d', 0]], [self.PLAIN]), text)), float(best), places=12)

    def test_bound_factors(self):
        # (x + y - 1)*(x + 1) >= 0 needs x*x, which the objective has here.
        text = write('QCQ', 2, [(0, 1, 1), (0, 0, 1)], [0, 0], [(1, [(0, 1), (1, 1)], [], None)], [(-1, 2)]*2)
        dual = dict(cost=1, rows=[[1, 1]], shares=[])
        # The objective minus the factor is 1 - y.
        self.assertEqual(self.bound(tree([['d', 0]], [dual], [[0, 0, 0, 0]]), text), -1)
        with self.assertRaises(ValueError):
            self.bound(tree([['d', 0]], [dict(dual, rows=[[1, -1]])], [[0, 0, 0, 0]]), text)

    def test_random_prices_never_pass_the_optimum(self):
        rng = random.Random(11)
        for k in range(150):
            n = 3
            quad = [(i, j, rng.randint(-4, 4)) for i in range(n) for j in range(i + 1)]
            c = [rng.randint(-5, 5) for _ in range(n)]
            rows = [(None, [(j, rng.randint(-2, 3)) for j in range(n)], [], rng.randint(0, 6)),
                    (-6, [(0, 1)], [(2, 1, 1), (1, 1, -1)], 5)]
            box = [(a, a + rng.randint(1, 4)) for a in (rng.randint(-3, 1) for _ in range(n))]
            sense = 1 if k % 2 else -1
            text = write('QIQ' if k % 3 else 'QCQ', n, quad, c, rows, box, sense='minimize' if k % 2 else 'maximize')
            best = brute(n, quad, c, rows, [range(a, b + 1) for a, b in box], sense)
            if best is None:
                continue
            duals = [dict(cost=1, rows=[[0, -rng.randint(0, 3)], [1, rng.randint(-2, 2)], [2, -rng.randint(0, 2)]],
                          shares=[[i, j, rng.randint(0, 4)/4] for i in range(n) for j in range(i)]) for _ in range(2)]
            j = rng.randrange(n)
            nodes = [['s', j, box[j][0]], ['d', 0], ['s', (j + 1) % n, box[(j + 1) % n][0]], ['d', 1], ['d', 0]]
            bound = self.bound(tree(nodes, duals, [[0, 1, 1, 0]]), text)
            self.assertLessEqual(sense*bound, sense*best)


def assignment(n, rng):
    x = lambda i, k: i*n + k
    rows = [(1, [(x(i, k), 1) for k in range(n)], [], 1) for i in range(n)]
    rows += [(1, [(x(i, k), 1) for i in range(n)], [], 1) for k in range(n)]
    flow, far = ([[rng.randint(0, 9) for _ in range(n)] for _ in range(n)] for _ in range(2))
    quad = [(x(i, k), x(j, l), flow[i][j]*far[k][l]) for i in range(n) for j in range(i)
            for k in range(n) for l in range(n) if k != l and flow[i][j]*far[k][l]]
    return n*n, quad, [rng.randint(0, 9) for _ in range(n*n)], rows


def groups(count, size, rng):
    n = count*size
    rows = [(1, [(g*size + k, 1) for k in range(size)], [], 1) for g in range(count)]
    # A loose capacity for the first label.
    rows.append((None, [(g*size, rng.randint(1, 4)) for g in range(count)], [], 2*count))
    quad = [(i, j, rng.randint(-9, 9)) for i in range(n) for j in range(i) if i//size != j//size and rng.random() < 0.6]
    return n, quad, [rng.randint(-9, 9) for _ in range(n)], rows


def order(k, rng):
    """All triangles of a linear order of k vertices. Variable (u, v) with u < v is 1 if u comes first."""
    pairs = [(u, v) for u in range(k) for v in range(u + 1, k)]
    at = {p: i for i, p in enumerate(pairs)}
    rows = []
    for u in range(k):
        for v in range(u + 1, k):
            for w in range(v + 1, k):
                terms = [(at[u, v], 1), (at[v, w], 1), (at[u, w], -1)]
                rows += [(0, terms, [], None), (None, terms, [], 1)]
    n = len(pairs)
    quad = [(i, j, rng.randint(-9, 9)) for i in range(n) for j in range(i) if rng.random() < 0.5]
    return n, quad, [rng.randint(-9, 9) for _ in range(n)], rows


def clusters(k, rng, together):
    """Pairs of k elements with transitive "together" or metric "apart", and one quadratic row."""
    pairs = [(u, v) for u in range(k) for v in range(u + 1, k)]
    rng.shuffle(pairs)
    at = {p: i for i, p in enumerate(pairs)}
    rows = []
    for u in range(k):
        for v in range(u + 1, k):
            for w in range(v + 1, k):
                e = [at[u, v], at[v, w], at[u, w]]
                for odd in e:
                    sign = 1 if together else -1
                    rows.append((None, [(j, -sign if j == odd else sign) for j in e], [], int(together)))
    n = len(pairs)
    near = [at[min(0, v), max(0, v)] for v in range(1, k)]
    rows.append((3, [(j, 1) for j in near], [(max(near[0], near[1]), min(near[0], near[1]), 2)], None))
    quad = [(i, j, rng.randint(-9, 9)) for i in range(n) for j in range(i) if rng.random() < 0.3]
    return n, quad, [rng.randint(-9, 9) for _ in range(n)], rows


def cover(n, rng):
    """Unstructured rows with a planted point, one of them quadratic."""
    x = [rng.randint(0, 1) for _ in range(n)]
    rows = []
    for _ in range(3):
        terms = [(j, rng.randint(-4, 6)) for j in rng.sample(range(n), 4)]
        a = sum(v*x[j] for j, v in terms)
        rows.append((None, terms, [], a + 1) if rng.random() < 0.5 else (a, terms, [], None))
    products = [(i, j, rng.randint(-3, 3)) for i, j in [(1, 0), (3, 2), (4, 1)]]
    rows.append((None, [(5, 2)], products, 2*x[5] + sum(v*x[i]*x[j] for i, j, v in products)))
    quad = [(i, j, rng.randint(-9, 9)) for i in range(n) for j in range(i) if rng.random() < 0.6]
    return n, quad, [rng.randint(-9, 9) for _ in range(n)], rows


def solve(text, method, seconds=0.5, seed=1, command=None):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'t.qplib'
        path.write_bytes(text)
        tail = ['--time', str(seconds), '--seed', str(seed)]
        if command is None:
            command = [str(BINARY), 'qplib', str(path), *tail, '--method', method]
        else:
            command = [*command, method, str(path), *tail]
        done = subprocess.run(command, capture_output=True, timeout=60, cwd=ROOT)
    return done.returncode, json.loads(done.stdout) if not done.returncode else done.stderr.decode()


@unittest.skipUnless(BINARY.exists(), 'needs the oa-tracks binary')
class Native(unittest.TestCase):
    def agree(self, text, best, method, seconds=0.5):
        code, result = solve(text, method, seconds)
        self.assertEqual(code, 0, result)
        out = qplib.check(text, result)
        self.assertIsNotNone(out['objective'], method)
        self.assertAlmostEqual(float(out['objective']), float(best), delta=1e-5*max(1, abs(best)), msg=method)
        self.assertAlmostEqual(result['objective'], float(out['objective']), delta=1e-6*max(1, abs(best)))
        return result

    def binary(self, parts, methods):
        n, quad, c, rows = parts
        for sense, name in ((1, 'minimize'), (-1, 'maximize')):
            best = brute(n, quad, c, rows, [(0, 1)]*n, sense)
            code = 'QB' + ('N' if not rows else 'Q' if any(r[2] for r in rows) else 'L')
            text = write(code, n, quad, c, rows, sense=name)
            for method in methods:
                with self.subTest(f'{method} {name}'):
                    self.assertTrue(qplib.check(text, self.agree(text, best, method))['exact_feasible'])

    def test_unconstrained_binary(self):
        for seed in range(3):
            self.binary(cover(12, random.Random(seed))[:3] + ([],), ('auto', 'relink', 'weighted', 'jump'))

    def test_square_assignment(self):
        for seed in range(2):
            self.binary(assignment(4, random.Random(seed)), ('auto', 'assignment', 'groups', 'weighted'))

    def test_groups_with_a_capacity(self):
        for seed in range(2):
            self.binary(groups(4, 3, random.Random(seed)), ('auto', 'groups', 'weighted', 'jump'))

    def test_linear_order(self):
        for seed in range(2):
            self.binary(order(5, random.Random(seed)), ('auto', 'ordering', 'weighted'))

    def test_partition_of_a_set(self):
        for seed in range(4):
            self.binary(clusters(5, random.Random(seed), seed % 2), ('auto', 'clusters', 'weighted'))

    def test_general_binary_rows(self):
        for seed in range(3):
            self.binary(cover(10, random.Random(seed)), ('auto', 'weighted', 'jump'))

    def test_vertices_of_a_concave_box(self):
        rng = random.Random(3)
        for _ in range(3):
            n = 8
            quad = [(i, j, rng.randint(-9, 9) if i != j else -rng.randint(1, 5)) for i in range(n) for j in range(i + 1)]
            c = [rng.randint(-9, 9) for _ in range(n)]
            box = [(-1, rng.randint(1, 3)) for _ in range(n)]
            # Concave in every coordinate, so a vertex is optimal.
            best = brute(n, quad, c, [], box)
            for method in ('vertex', 'auto'):
                with self.subTest(method):
                    self.agree(write('QCB', n, quad, c, box=box), best, method)

    def test_integers(self):
        rng = random.Random(4)
        for k in range(4):
            n = 5
            quad = [(i, j, rng.randint(-4, 4)) for i in range(n) for j in range(i + 1)]
            c = [rng.randint(-9, 9) for _ in range(n)]
            rows = [(-6, [(j, rng.randint(-2, 3)) for j in range(n)], [], 7), (None, [(0, 1)], [(2, 1, 1), (3, 3, 1)], 5)]
            box = [(-2, 3)]*n
            best = brute(n, quad, c, rows, [range(-2, 4)]*n)
            with self.subTest(k):
                self.agree(write('QIQ', n, quad, c, rows, box), best, 'auto', 1)

    def test_mixed_and_continuous(self):
        self.agree(SMALL, -1, 'auto')
        self.agree(SMALL, -1, 'jump')
        # min x^2 + y^2 with x + y = 1, both free.
        text = write('CCL', 2, [(0, 0, 1), (1, 1, 1)], [0, 0], [(1, [(0, 1), (1, 1)], [], 1)], [(None, None)]*2)
        self.agree(text, 0.5, 'auto')
        # max x with x^2 + y^2 <= 4 and x*y = 1: x^2 = 2 + sqrt(3).
        rows = [(None, [], [(0, 0, 1), (1, 1, 1)], 4), (1, [], [(0, 1, 1)], 1)]
        text = write('LCQ', 2, [], [1, 0], rows, [(None, None)]*2, sense='maximize')
        self.agree(text, math.sqrt(2 + math.sqrt(3)), 'auto')

    def test_costs_of_switches(self):
        # Flows s in [0, 3] with s_j <= 3*b_j or s_j*(1 - b_j) = 0 cover a demand, so integral flows are optimal.
        rng = random.Random(7)
        for k in range(3):
            n = 5
            price, fee = [rng.randint(1, 5) for _ in range(n)], [rng.randint(1, 20) for _ in range(n)]
            demand = rng.randint(4, 12)
            best = min(sum(p*v + f*(v > 0) for p, f, v in zip(price, fee, s))
                       for s in product(range(4), repeat=n) if sum(s) >= demand)
            rows = [(demand, [(j, 1) for j in range(n)], [], None)]
            for j in range(n):
                rows.append((0, [(j, 1)], [(j, n + j, -1)], 0) if j % 2 else (None, [(j, 1), (n + j, -3)], [], 0))
            text = write('LMQ', 2*n, [], price + fee, rows, [(0, 3)]*n + [(0, 1)]*n, [0]*n + [1]*n)
            with self.subTest(k):
                self.agree(text, best, 'auto', 1)

    def test_cone_with_defined_variables(self):
        # min t + 3b with 2000 <= x <= 3000b and x^2 <= t*b, written as x^2 + v^2 <= w^2 with
        # v = (t - b)/2 and w = (t + b)/2: b = 1 and t = 4e6. The squares of v and w cancel to 13 digits.
        rows = [(None, [(0, 1), (1, -3000)], [], 0), (0, [(2, 0.5), (1, -0.5), (3, -1)], [], 0),
                (0, [(2, 0.5), (1, 0.5), (4, -1)], [], 0), (None, [], [(0, 0, 1), (3, 3, 1), (4, 4, -1)], 0)]
        text = write('LMQ', 5, [], [0, 3, 1, 0, 0], rows, [(2000, None), (0, 1), (0, None), (None, None), (None, None)], [0, 1, 0, 0, 0])
        self.agree(text, 4000003, 'auto')

    def test_cost_variable_of_one_row(self):
        # min z with z >= (x - 1/2)^2 + b*x - b, x continuous, b binary: b = 1 and x = 0 give -3/4.
        rows = [(0.25, [(2, 1), (0, 1), (1, 1)], [(0, 0, -1), (0, 1, -1)], None)]
        text = write('LGQ', 3, [], [0, 0, 1], rows, [(0, 2), (0, 1), (None, None)], [0, 1, 0])
        self.agree(text, -0.75, 'auto')

    def test_trees_reach_the_optimum(self):
        rng = random.Random(9)
        for k in range(12):
            n = 5
            quad = [(i, j, rng.randint(-4, 4)) for i in range(n) for j in range(i + 1) if rng.random() < 0.6] if k % 4 else []
            c = [rng.randint(-9, 9) for _ in range(n)]
            rows = [(-6, [(j, rng.randint(-2, 3)) for j in range(n)], [], 7), (None, [(0, 1)], [(2, 1, 1), (3, 3, 1)], 5)]
            box = [(-2, 3)]*n
            sense = 1 if k % 2 else -1
            best = brute(n, quad, c, rows, [range(-2, 4)]*n, sense)
            text = write('QIQ' if quad else 'LIQ', n, quad, c, rows, box, sense='minimize' if k % 2 else 'maximize')
            with self.subTest(k):
                out = qplib.check(text, self.agree(text, best, 'mdt', 3))
                self.assertLessEqual(sense*float(out['bound']), sense*best)
                self.assertAlmostEqual(float(out['bound']), best, delta=1e-5*max(1, abs(best)))

    def test_pooling(self):
        # Haverly's first pooling problem, whose optimum is 400: flows a, b, c, to x and y, and the quality p.
        # Variables: a, b, cx, cy, px, py, p with a + b = px + py.
        rows = [(0, [(0, 1), (1, 1), (4, -1), (5, -1)], [], 0), (0, [(0, 3), (1, 1)], [(6, 4, -1), (6, 5, -1)], 0),
                (None, [(2, -0.5), (4, -2.5)], [(6, 4, 1)], 0), (None, [(3, 0.5), (5, -1.5)], [(6, 5, 1)], 0),
                (None, [(2, 1), (4, 1)], [], 100), (None, [(3, 1), (5, 1)], [], 200)]
        profit = [-6, -16, -1, 5, 9, 15, 0]
        text = write('LCQ', 7, [], profit, rows, [(0, 300)]*6 + [(1, 3)], sense='maximize')
        for method in ('mdt', 'auto'):
            result = self.agree(text, 400, method, 3)
            self.assertAlmostEqual(float(qplib.check(text, result)['bound']), 400, delta=1e-3)

    def test_tampered_native_tree(self):
        result = solve(SMALL, 'mdt', 1)[1]
        good = result['evidence']
        self.assertEqual(good['kind'], 'tree')
        self.assertAlmostEqual(float(qplib.check(SMALL, result)['bound']), -1, places=5)
        for k in range(len(good['nodes'])):
            nodes = good['nodes'][:k] + good['nodes'][k + 1:]
            with self.assertRaises(ValueError):
                qplib.check(SMALL, dict(result, evidence=dict(good, nodes=nodes)))

    def test_same_seed_same_first_point(self):
        parts = cover(12, random.Random(1))
        text = write('QBQ', *parts)
        first, second = (solve(text, 'weighted')[1] for _ in range(2))
        self.assertEqual(first['trace'][0][1], second['trace'][0][1])
        self.assertEqual(first['solution'], second['solution'])

    def test_infeasible_and_unsupported(self):
        text = write('QBL', 2, [(0, 1, 1)], [0, 0], [(3, [(0, 1), (1, 1)], [], None)])
        for method in ('auto', 'jump'):
            code, result = solve(text, method, 0.3)
            self.assertEqual((code, result['solution']), (0, None))
        for method in ('relink', 'assignment', 'groups', 'ordering', 'clusters', 'vertex'):
            code, message = solve(SMALL, method, 0.3)
            self.assertNotEqual(code, 0)
            self.assertIn('needs', message)
        for bad in (b'', b'T\nQXL\n', SMALL[:60]):
            self.assertNotEqual(solve(bad, 'auto', 0.3)[0], 0)
            self.assertNotIn('panicked', solve(bad, 'auto', 0.3)[1])


class Water(unittest.TestCase):
    def test_conversion(self):
        text = """\\ comment
Minimize
 obj: 2 x1 + 0 x2 + 1e1 b3 + [ 2 x1 * x2 - 4 x1 ^2 ] / 2

Subject To
 e1: - x1 + 2.5e1 x2
   + [ 3 x1 * x2 + x2^2 ] >= -1.5
 e2: x1 + b3 <= 4

Bounds
 x1 <= 1e2
 -5 <= x2 <= 7

Binary
 b3

End
"""
        from tools.tracks import water
        data = water.convert('t', text)
        # x = (1, 2, 1): 2 + 10 + 2 - 2 = 12.
        self.assertEqual(qplib.check(data, dict(solution=[1, 2, 1]))['objective'], 12)
        model = qplib.Model(data)
        self.assertEqual((model.lb, model.ub, model.integer), ([0, -5, 0], [100, 7, 1], [False, False, True]))
        self.assertEqual((model.lo, model.hi), ([F(-3, 2), None], [None, 4]))
        with self.assertRaises(ValueError):
            qplib.check(data, dict(solution=[1, -1, 1]))


@unittest.skipUnless(PYTHON.exists(), 'needs the environment of the baselines')
class Baselines(unittest.TestCase):
    COMMAND = str(PYTHON), '-m', 'tools.tracks.baselines.qplib'

    def test_small_models(self):
        parts = groups(3, 3, random.Random(1))
        best = brute(*parts, [(0, 1)]*9)
        for method in ('scip', 'cpsat'):
            with self.subTest(method):
                text = write('QBL', *parts)
                code, result = solve(text, method, 5, command=self.COMMAND)
                self.assertEqual(code, 0, result)
                self.assertEqual(qplib.check(text, result)['objective'], best)
        code, result = solve(SMALL, 'scip', 5, command=self.COMMAND)
        self.assertAlmostEqual(float(qplib.check(SMALL, result)['objective']), -1, places=5)

    def test_highs_takes_convex_continuous_models_only(self):
        text = write('CCL', 2, [(0, 0, 1), (1, 1, 1)], [0, 0], [(1, [(0, 1), (1, 1)], [], 1)], [(None, None)]*2)
        code, result = solve(text, 'highs', 5, command=self.COMMAND)
        self.assertEqual(code, 0, result)
        self.assertAlmostEqual(float(qplib.check(text, result)['objective']), 0.5, places=5)
        self.assertNotEqual(solve(SMALL, 'highs', 5, command=self.COMMAND)[0], 0)
        self.assertNotEqual(solve(SMALL, 'cpsat', 5, command=self.COMMAND)[0], 0)


if __name__ == '__main__':
    unittest.main()
