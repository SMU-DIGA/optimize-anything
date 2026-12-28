"""Exact checker and native methods for mixed-integer programs, against brute force."""
from fractions import Fraction as F
from itertools import product
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from tools.tracks.check import mip

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get('OA_TRACKS', ROOT/'target/release/oa-tracks'))
METHODS = 'portfolio', 'local-mip', 'feasibility-jump', 'fix-propagate-repair', 'dive', 'relaxation'

# min -3x -2y + z, x + y + w <= 4.5, z - 0.1 x = 0.2, x and y integral in [0, 3], w in [0, 1] costs -1.
SMALL = b"""NAME small
ROWS
 N C
 L A
 E B
COLUMNS
 M1 'MARKER' 'INTORG'
 x C -3 A 1
 x B -0.1
 y C -2 A 1
 M2 'MARKER' 'INTEND'
 w C -1 A 1
 z C 1 B 1
RHS
 R A 4.5 B 0.2
BOUNDS
 UP b x 3
 UP b y 3
 UP b w 1
ENDATA
"""


def write(rows, cost, box, integer):
    """MPS bytes of min cost x with rows (low, coefficients, high)."""
    kinds, sides, ranges = [], [], []
    for i, (low, _, high) in enumerate(rows):
        kinds.append(f' {"E" if low == high else "L" if low is None else "G"} r{i}')
        sides.append(f' R r{i} {high if low is None else low}')
        if None not in (low, high) and low != high:
            ranges.append(f' G r{i} {high - low}')
    columns, bounds = [], []
    for j, c in enumerate(cost):
        columns.append(f" M{j} 'MARKER' '{'INTORG' if integer[j] else 'INTEND'}'" if integer[j] else '')
        columns += [f' x{j} C {c}', *(f' x{j} r{i} {row[j]}' for i, (_, row, _) in enumerate(rows) if row[j])]
        columns.append(f" N{j} 'MARKER' 'INTEND'" if integer[j] else '')
        bounds += [f' LO b x{j} {box[j][0]}', f' PL b x{j}' if box[j][1] is None else f' UP b x{j} {box[j][1]}']
    text = ['NAME T', 'ROWS', ' N C', *kinds, 'COLUMNS', *filter(None, columns), 'RHS', *sides,
            *(['RANGES', *ranges] if ranges else []), 'BOUNDS', *bounds, 'ENDATA', '']
    return '\n'.join(text).encode()


def solve(raw, method, seconds=0.5, seed=1):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'m.mps'
        path.write_bytes(raw)
        done = subprocess.run([BINARY, 'mip', path, '--method', method, '--time', str(seconds), '--seed', str(seed)],
                              capture_output=True, timeout=30, check=True)
    return json.loads(done.stdout)


class Checker(unittest.TestCase):
    def test_optimum(self):
        # x = 3, y = 1, w = 0.5, z = 0.5 is the best point.
        r = mip.check(SMALL, dict(solution=[3, 1, 0.5, 0.5], evidence={'row_prices': [-2, 1]}))
        self.assertEqual((r['objective'], r['exact_feasible'], r['violation']), (-11, True, 0))
        # Reduced costs: x -3+2+0.1, y 0, w 1, z 0.
        self.assertEqual(r['bound'], F(-9) + F(2, 10) - 3*F(9, 10))
        self.assertEqual(mip.check(SMALL, dict(solution=[3, 1, '0.5', '5e-1']))['objective'], -11)

    def test_tolerance_is_reported(self):
        r = mip.check(SMALL, dict(solution=[3, 1, 0.5, 0.5000001]))
        self.assertFalse(r['exact_feasible'])
        self.assertAlmostEqual(r['violation'], 1e-7)

    def test_rejects(self):
        for x in ([3, 1, 0.5], [3, 1.0000001, 0.4, 0.5], [3, 1, 0.5, 0.51], [3, 2, 0, 0.5], [4, 0, 0, 0.6],
                  [3, 1, -1e-12, 0.5], [3, 1, 'nan', 0.5], [3, 1, True, 0.5], [3, 1, None, 0.5], 'text',
                  [3, 1, float('inf'), 0.5]):
            with self.assertRaises(ValueError, msg=str(x)):
                mip.check(SMALL, dict(solution=x))
        with self.assertRaises(ValueError):
            mip.check(SMALL, dict(solution=None, evidence={'row_prices': [1]}))

    def test_prices_without_a_bound(self):
        # A positive price on a row without a lower side, and a reduced cost against an infinite bound.
        for y in ([1, 0], [0, 2]):
            self.assertIsNone(mip.check(SMALL, dict(solution=None, evidence={'row_prices': y}))['bound'])
        empty = mip.check(SMALL, dict(solution=None))
        self.assertIsNone(empty['objective'])


@unittest.skipUnless(BINARY.exists(), 'native binary is not built')
class Native(unittest.TestCase):
    def test_small_mixed_model(self):
        for method in METHODS:
            r = mip.check(SMALL, solve(SMALL, method))
            if method == 'relaxation':
                self.assertLessEqual(r['bound'], -11)
                continue
            self.assertEqual((r['objective'], r['exact_feasible']), (-11, True), method)

    def test_brute_force(self):
        rng = random.Random(5)
        reached = {m: 0 for m in METHODS}
        cases = 12
        for case in range(cases):
            n, m = rng.randint(3, 6), rng.randint(1, 4)
            box = [(a := rng.randint(-2, 1), a + rng.randint(1, 3)) for _ in range(n)]
            inside = [rng.randint(*b) for b in box]
            rows = []
            for _ in range(m):
                row = [rng.randint(-4, 5) for _ in range(n)]
                v = sum(a*b for a, b in zip(row, inside))
                rows.append(rng.choice([(v, row, v), (None, row, v + 1), (v - 1, row, None), (v - 1, row, v + 2)]))
            cost = [rng.randint(-5, 5) for _ in range(n)]
            raw = write(rows, cost, box, [True]*n)
            best = min(sum(c*v for c, v in zip(cost, x)) for x in product(*(range(a, b + 1) for a, b in box))
                       if all((low is None or low <= s) and (high is None or s <= high)
                              for low, row, high in rows for s in [sum(a*v for a, v in zip(row, x))]))
            for method in METHODS:
                r = mip.check(raw, solve(raw, method, 0.3, case + 1))
                if r['bound'] is not None:
                    self.assertLessEqual(r['bound'], best, (case, method))
                if r['objective'] is not None:
                    self.assertGreaterEqual(r['objective'], best, (case, method))
                    self.assertTrue(r['exact_feasible'])
                    reached[method] += r['objective'] == best
        self.assertEqual(reached['portfolio'], cases, reached)
        self.assertGreaterEqual(reached['local-mip'], cases - 2, reached)

    def test_rows_with_indicators(self):
        """The optimum of small models by brute force, where some rows count only while a 0-1 column has a value."""
        rng = random.Random(23)
        reached = active = 0
        for case in range(20):
            n = rng.randint(4, 6)
            box = [(0, 1), (0, 1)] + [(a := rng.randint(-2, 1), a + rng.randint(1, 3)) for _ in range(n - 2)]
            inside = [rng.randint(*b) for b in box]
            rows, only = [], {}
            for i in range(rng.randint(2, 5)):
                row = [rng.randint(-4, 5) for _ in range(n)]
                v = sum(a*b for a, b in zip(row, inside))
                rows.append(rng.choice([(v, row, v), (None, row, v + 1), (v - 1, row, None), (v - 1, row, v + 2)]))
                if rng.random() < .7:
                    only[i] = rng.randint(0, 1), rng.randint(0, 1)
            cost = [rng.randint(-5, 5) for _ in range(n)]
            raw = write(rows, cost, box, [True]*n)
            extra = ''.join(f' IF r{i} x{j} {v}\n' for i, (j, v) in only.items())
            raw = raw.replace(b'ENDATA', b'INDICATORS\n' + extra.encode() + b'ENDATA')

            def fits(x, only):
                return all((low is None or low <= s) and (high is None or s <= high) for i, (low, row, high) in enumerate(rows)
                           if i not in only or x[only[i][0]] == only[i][1] for s in [sum(a*v for a, v in zip(row, x))])
            points = list(product(*(range(a, b + 1) for a, b in box)))
            best = min(sum(c*v for c, v in zip(cost, x)) for x in points if fits(x, only))
            active += best < min(sum(c*v for c, v in zip(cost, x)) for x in points if fits(x, {}))
            for x in rng.sample(points, 20):
                if fits(x, only):
                    self.assertTrue(mip.check(raw, dict(solution=list(x)))['exact_feasible'])
                else:
                    with self.assertRaises(ValueError):
                        mip.check(raw, dict(solution=list(x)))
            result = solve(raw, 'auto', 0.5, case + 1)
            if only:
                self.assertIsNone(result['bound'])
            r = mip.check(raw, result)
            self.assertGreaterEqual(r['objective'], best, case)
            reached += r['objective'] == best
        self.assertGreater(active, 5)
        self.assertEqual(reached, 20)

    def test_certified_optimum(self):
        """Small mixed models get a tree that proves the optimum, and the same tree proves no more than that."""
        rng = random.Random(11)
        trees = 0
        cases = 12
        for case in range(cases):
            n = rng.randint(4, 8)
            whole = [j < 3 or rng.random() < 0.7 for j in range(n)]
            box = [(0, rng.choice([1, 2, 3, 2.5, 3.25])) for _ in range(n)]
            rows = [(None, [rng.randint(1, 9) for _ in range(n)], rng.randint(8, 25)) for _ in range(rng.randint(1, 3))]
            rows.append((1, [rng.choice([0, 1, 1.5]) if j else 1 for j in range(n)], None))
            raw = write(rows, [-rng.randint(1, 12) for _ in range(n)], box, whole)
            result = solve(raw, 'branch-and-cut', 1, case + 1)
            verdict = mip.check(raw, result)
            self.assertTrue(verdict['exact_feasible'])
            tree = result['evidence'].get('tree')
            if tree is None:
                self.assertIn('status', result['stats']['proof'], case)
                continue
            trees += 1
            gap = verdict['objective'] - verdict['bound']
            self.assertTrue(0 <= gap <= abs(verdict['objective'])/10**6, (case, gap))
            m = mip.model(raw)
            # Numbers beyond 64 bits are strings.
            target, scale = int(tree['target']), int(tree['scale'])
            for change in ({'target': str(target + 2*scale + abs(target)//10**5)}, {'proof': tree['proof'][4:]}):
                try:
                    bound = mip.tree.bound(m, {**tree, **change})
                except (ValueError, IndexError):
                    continue
                self.assertLessEqual(bound, verdict['objective'])
        self.assertGreaterEqual(trees, cases - 2)

    def test_bound_without_a_finished_search(self):
        """Lot sizes for several goods on one machine. A short run cannot finish, and its bound still beats the plain relaxation."""
        rng = random.Random(23)
        goods, periods = 6, 14
        size = goods*periods
        opened = better = 0
        for case in range(3):
            need = [[rng.randint(5, 40) for _ in range(periods)] for _ in range(goods)]
            room = max(sum(sum(d[:t + 1]) for d in need)/(t + 1) for t in range(periods))
            room = int(1.25*room) + 60
            # Columns are the set-ups, the lots and the stock at the end of a period.
            rows = []
            for g in range(goods):
                for t in range(periods):
                    row = [0]*(3*size)
                    row[size + g*periods + t] = 1
                    row[2*size + g*periods + t] = -1
                    if t:
                        row[2*size + g*periods + t - 1] = 1
                    rows.append((need[g][t], row, need[g][t]))
                    row = [0]*(3*size)
                    row[size + g*periods + t], row[g*periods + t] = 1, -room
                    rows.append((None, row, 0))
            for t in range(periods):
                row = [0]*(3*size)
                for g in range(goods):
                    row[size + g*periods + t], row[g*periods + t] = 1, 12
                rows.append((None, row, room))
            cost = [rng.randint(80, 300) for _ in range(size)] + [0]*size + [rng.randint(1, 4) for _ in range(size)]
            raw = write(rows, cost, [(0, 1)]*size + [(0, room)]*size + [(0, None)]*size, [True]*size + [False]*(2*size))
            plain = mip.check(raw, solve(raw, 'relaxation', 2))['bound']
            result = solve(raw, 'portfolio', 4, case + 1)
            checked = mip.check(raw, result)
            self.assertLessEqual(checked['bound'], checked['objective'])
            self.assertLessEqual(F(result['bound']), checked['bound'] + F(1, 10**6))
            opened += result['stats']['proof']['status'] != 'closed'
            better += checked['bound'] > plain + (checked['objective'] - plain)/4
        self.assertGreater(opened, 0)
        self.assertEqual(better, 3)

    def test_lemmas_from_the_presolve(self):
        """Large coefficients give a weak relaxation. The presolve cuts them, and each step it needs gets its own proof."""
        n = 12
        lines = ['NAME L', 'ROWS', ' N C', ' E ONE'] + [f' {k} R{j}' for j in range(n) for k in ('G',)]
        lines += ['COLUMNS', " M0 'MARKER' 'INTORG'"]
        for j in range(n):
            lines += [f' Z{j} ONE 1 R{j} -60000']
        lines += [" M1 'MARKER' 'INTEND'", ' T C 1'] + [f' T R{j} 1' for j in range(n)]
        # T >= 100 + 7.25 j if Z_j holds.
        lines += ['RHS', ' B ONE 1'] + [f' B R{j} {100 + 7.25*j - 60000}' for j in range(n)]
        lines += ['BOUNDS'] + [f' BV B Z{j}' for j in range(n)] + [' UP B T 60000', 'ENDATA', '']
        raw = '\n'.join(lines).encode()
        result = solve(raw, 'branch-and-cut', 5)
        checked = mip.check(raw, result)
        self.assertAlmostEqual(float(checked['objective']), 100, 6)
        self.assertGreater(checked['bound'], 99.999)
        self.assertTrue(result['evidence']['tree']['lemmas'])

    def test_lemma_with_the_number_of_its_place(self):
        """Here a proved row has the same number in the exact model as in the program, and was once left out."""
        rows = [(14, [2, 5, 0, 0, -1, 0, 7, 0], None), (-7, [0, 0, -2, 5, 1, -8, -5, 0], -7), (-14, [0, 0, 0, -5, -8, 8, 1, -4], None)]
        raw = write(rows, [3, 14, 11, -6, 14, 3, 2, 19], [(0, 7)] + [(0, 1)]*6 + [(0, None)], [True]*7 + [False])
        result = solve(raw, 'portfolio')
        self.assertNotIn('status', result['stats'])
        checked = mip.check(raw, result)
        self.assertEqual(checked['objective'], 25)
        self.assertGreater(checked['bound'], 24.999)

    def test_whole_columns_without_a_bound(self):
        """The upper end of a whole column may come from a lemma, or only from the value to beat. Both get splits."""
        # Parity: x1 + x2 + x3 - 2 y = 1 and similar rows, with y free upwards.
        rows = [(1, [1, 1, 1, 0, -2, 0], 1), (1, [0, 1, 1, 1, 0, -2], 1), (1, [1, 0, 0, 1, 0, 0], None)]
        raw = write(rows, [3, 2, 4, 3, 0, 0], [(0, 1)]*4 + [(0, None)]*2, [True]*6)
        checked = mip.check(raw, solve(raw, 'portfolio'))
        self.assertEqual((checked['objective'], checked['bound']), (6, 6))
        # Nothing but the cost bounds these columns.
        rows = [(3.5, [2, 3, -1], None), (None, [3, -5, 1], 0.5)]
        raw = write(rows, [5, 7, 1], [(0, None)]*3, [True]*3)
        checked = mip.check(raw, solve(raw, 'portfolio'))
        best = min(5*a + 7*b + c for a in range(9) for b in range(9) for c in range(20) if 2*a + 3*b - c >= 3.5 and 3*a - 5*b + c <= 0.5)
        self.assertEqual((checked['objective'], checked['bound']), (best, best))

    def test_decimals_stay_exact(self):
        # 0.1 a + 0.7 b + c = 0.8 with continuous c in [0, 0.05]: the only integer choice is a = b = 1 or a = 8.
        raw = write([(F(8, 10), [F(1, 10), F(7, 10), 1], F(8, 10))], [2, 5, 1], [(0, 9), (0, 9), (0, F(1, 20))], [True, True, False])
        raw = raw.replace(b'7/10', b'0.7').replace(b'1/10', b'0.1').replace(b'4/5', b'0.8').replace(b'1/20', b'0.05')
        r = mip.check(raw, solve(raw, 'portfolio'))
        self.assertEqual((r['objective'], r['exact_feasible']), (7, True))

    def test_fixed_charges(self):
        rng = random.Random(3)
        for case in range(6):
            n = rng.randint(3, 6)
            room = [rng.randint(3, 9) for _ in range(n)]
            charge, price = ([rng.randint(low, 20) for _ in range(n)] for low in (5, 1))
            need = rng.randint(4, sum(room))
            # Columns are the open flags, then the flows.
            rows = [(need, [0]*n + [1]*n, need)]
            rows += [(None, [-room[i]*(i == j) for j in range(n)] + [int(i == j) for j in range(n)], 0) for i in range(n)]
            raw = write(rows, charge + price, [(0, 1)]*n + [(0, 10)]*n, [True]*n + [False]*n)
            best = None
            for flags in product((0, 1), repeat=n):
                left, cost = need, sum(c*f for c, f in zip(charge, flags))
                for c, i in sorted((price[i], i) for i in range(n) if flags[i]):
                    used = min(left, room[i])
                    left, cost = left - used, cost + c*used
                if left == 0 and (best is None or cost < best):
                    best = cost
            r = mip.check(raw, solve(raw, 'slope-scaling', 0.3, case + 1))
            self.assertGreaterEqual(r['objective'], best)
            self.assertTrue(r['exact_feasible'])
            self.assertEqual(mip.check(raw, solve(raw, 'portfolio', 0.5, case + 1))['objective'], best)

    def test_infeasible_model_gives_no_point(self):
        raw = write([(3, [2, 2], 3)], [1, 1], [(0, 5), (0, 5)], [True, True])
        for method in METHODS:
            self.assertIsNone(solve(raw, method, 0.2)['solution'], method)


if __name__ == '__main__':
    unittest.main()
