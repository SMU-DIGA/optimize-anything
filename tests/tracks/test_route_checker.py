"""The Rust checker of the product and the Python checkers reach the same verdict and the same numbers.

They were written separately from the same rules. Both see proposals of the solver and many damaged copies.
"""
import copy
from fractions import Fraction
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from tools.tracks import routing_random
from tools.tracks.check import cvrp, mip, pdptw, tsp, vrp
from tools.tracks.cvrp_random import generate

ROOT = Path(__file__).resolve().parents[2]
SOLVER = Path(os.environ.get('OA_TRACKS', ROOT/'target/release/oa-tracks'))
CHECKER = Path(os.environ.get('OA_ROUTE_CHECK', ROOT/'target/release/examples/route_check'))


def places(value, at=()):
    """Paths to all integers, by the names of the keys above them."""
    if type(value) is int:
        yield at
    for key, inner in value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ():
        yield from places(inner, at + (key,))


def damaged(base, rng):
    """A copy with one to three numbers changed. Rare kinds of numbers are as likely as common ones."""
    groups, out = {}, copy.deepcopy(base)
    for p in places(base):
        groups.setdefault(tuple(k for k in p if isinstance(k, str)), []).append(p)
    for _ in range(rng.choice((1, 1, 2, 3))):
        *way, last = rng.choice(groups[rng.choice(sorted(groups))])
        inner = out
        for k in way:
            inner = inner[k]
        old = inner[last]
        inner[last] = rng.choice((old + 1, old - 1, old + rng.randint(1, 50), round(old*1.02), round(old*.97), -old, 0))
    return out


class Agreement(unittest.TestCase):
    def compare(self, track, module, raw, seconds, count, seed):
        rng = random.Random(seed)
        with tempfile.TemporaryDirectory() as tmp:
            source, proposals = Path(tmp)/'input', Path(tmp)/'proposals'
            source.write_bytes(raw)
            run = subprocess.run([SOLVER, track, source, '--time', str(seconds)], check=True, capture_output=True, text=True)
            found = json.loads(run.stdout)
            rows = [dict(solution=found['solution'], evidence=found['evidence'])]
            rows += [damaged(rows[0], rng) for _ in range(count)]
            proposals.write_text(''.join(json.dumps(r) + '\n' for r in rows))
            out = subprocess.run([CHECKER, track, source, proposals], check=True, capture_output=True, text=True).stdout
        verdicts = [json.loads(line) for line in out.splitlines()]
        self.assertEqual(len(verdicts), len(rows))
        self.assertNotIn('error', verdicts[0])
        self.assertIsNotNone(verdicts[0]['bound'])
        refused = 0
        for row, verdict in zip(rows, verdicts):
            try:
                expected = module.check(raw, row)
            except (ValueError, KeyError, TypeError, IndexError):
                self.assertIn('error', verdict, row)
                refused += 1
            else:
                self.assertEqual(verdict, {k: expected[k] for k in ('objective', 'bound', 'bound_kind')}, row)
        self.assertGreater(refused, count//4)

    def test_vehicle_routes(self):
        for seed in range(4):
            with self.subTest(seed=seed):
                raw, _ = generate(12 + 4*seed, random.Random(seed))
                self.compare('cvrp', cvrp, raw.encode(), 2, 25, seed)

    def test_time_windows(self):
        for kind, track, module in (('VRPTW', 'vrp', vrp), ('PDPTW', 'pdptw', pdptw)):
            for seed in range(3):
                with self.subTest(kind=kind, seed=seed):
                    raw, _ = routing_random.generate(kind, 16 + 4*seed, random.Random(seed))
                    self.compare(track, module, raw.encode(), 2, 25, seed)

    def test_kinds_of_vehicles_depots_prizes_and_backhaul(self):
        rng, n = random.Random(5), 14
        points = [(rng.randint(0, 99), rng.randint(0, 99) + .5) for _ in range(n)]
        table = lambda name, rows: f'{name}\n' + ''.join(f'{i} {r}\n' for i, r in enumerate(rows, 1))
        head = lambda kind, extra: (f'TYPE : {kind}\nDIMENSION : {n}\nEDGE_WEIGHT_TYPE : EUC_2D\n{extra}'
                                    + table('NODE_COORD_SECTION', [f'{x} {y}' for x, y in points]))
        load = [0, 0] + [rng.randint(1, 9) for _ in range(n - 2)]
        fleet = 'VEHICLES : 8\n'
        two = (head('HFVRP', fleet) + table('DEMAND_SECTION', load) + table('CAPACITY_SECTION', [15]*4 + [30]*4)
               + table('VEHICLES_DEPOT_SECTION', [1, 2]*4) + table('VEHICLES_FIXED_COST_SECTION', [20]*4 + [35]*4)
               + table('VEHICLES_UNIT_DISTANCE_COST_SECTION', [1]*4 + [2]*4) + 'DEPOT_SECTION\n1\n2\n-1\nEOF\n')
        prizes = (head('PCVRPTW', fleet + 'CAPACITY : 25\n') + table('DEMAND_SECTION', [0, 3, *load[2:]])
                  + table('TIME_WINDOW_SECTION', ['0 900'] + [f'{a} {a + 200}' for a in (rng.randint(0, 300) for _ in range(n - 1))])
                  + table('PRIZE_SECTION', [0] + [rng.choice((0, 15, 60)) for _ in range(n - 1)]) + 'DEPOT_SECTION\n1\n-1\nEOF\n')
        turns = [i % 3 == 0 for i in range(n)]
        backhaul = (head('VRPB', fleet + 'CAPACITY : 25\n') + table('DEMAND_SECTION', [0] + [0 if b else 5 for b in turns[1:]])
                    + table('BACKHAUL_SECTION', [0] + [4 if b else 0 for b in turns[1:]]) + 'DEPOT_SECTION\n1\n-1\nEOF\n')
        for name, text in (('vehicles', two), ('prizes', prizes), ('backhaul', backhaul)):
            with self.subTest(name):
                self.compare('vrp', vrp, text.encode(), 2, 40, 1)

    def test_tours(self):
        for seed in range(6):
            with self.subTest(seed=seed):
                rng = random.Random(seed)
                n = rng.randint(12, 90)
                rows = ''.join(f'{i} {rng.randint(0, 999)} {rng.randint(0, 999)}\n' for i in range(1, n + 1))
                raw = f'TYPE : TSP\nDIMENSION : {n}\nEDGE_WEIGHT_TYPE : EUC_2D\nNODE_COORD_SECTION\n{rows}EOF\n'.encode()
                self.compare('tsp', tsp, raw, 1, 100, seed)


def program(rng, switched=False):
    """A small integer program that uses every section, with rows of every kind. `switched` adds lazy and indicator rows."""
    n, m = rng.randint(2, 7), rng.randint(1, 6)
    number = lambda: rng.choice((str(rng.randint(-9, 9) or 1), f'{rng.uniform(-9, 9):.3f}', f'{rng.randint(1, 99)}E-1', f'{rng.randint(1, 9)}.5D0'))  # noqa: E731
    kinds = [rng.choice('LGLGLGE') for _ in range(m)]
    # Most rows leave room around zero.
    sides = [rng.choice(('', number(), {'L': '40.5', 'G': '-3E1', 'E': '0'}[k], {'L': '9', 'G': '-9', 'E': ''}[k])) for k in kinds]
    whole = sorted(rng.sample(range(n), rng.randint(0, n)))
    lines = ['* a comment', 'NAME  T', 'ROWS', ' N  C', ' N  UNUSED', *(f' {kind}  R{i}' for i, kind in enumerate(kinds)), 'COLUMNS']
    for j in range(n):
        if j in whole:
            lines.append(f"    M{j}  'MARKER'  'INTORG'")
        entries = [('C', number()), ('UNUSED', '1')] + [(f'R{i}', number()) for i in range(m) if rng.random() < .7]
        for k in range(0, len(entries), 2):
            lines.append(f'    X{j}  ' + '  '.join(f'{a}  {b}' for a, b in entries[k:k + 2]))
        if j in whole:
            lines.append(f"    M{j}  'MARKER'  'INTEND'")
    lines += ['RHS', '    B  C  ' + number(), *(f'    B  R{i}  {side}' for i, side in enumerate(sides) if side)]
    lines += ['RANGES', *(f'    G  R{i}  {number()}' for i in range(m) if rng.random() < .3), 'BOUNDS']
    for j in range(n):
        kind = rng.choice(('', 'UP', 'UP', 'UI', 'UI', 'BV', 'BV', 'FR', 'MI', 'LO', 'FX', 'PL'))
        value = {'UP': rng.randint(0, 9), 'UI': rng.randint(0, 9), 'LO': -rng.randint(0, 9), 'FX': rng.randint(-2, 2)}.get(kind, '')
        if kind:
            lines.append(f' {kind}  W  X{j}  {value}'.rstrip())
    if switched:
        # The reference refuses a second bound for a column.
        lines = [line for line in lines if not any(line.startswith(' ') and line.split()[1:3] == ['W', f'X{j}'] for j in whole[:2])]
        lines += [f' BV  W  X{j}' for j in whole[:2]]
        if m > 1:
            lines.insert(lines.index('COLUMNS') - 1, 'LAZYCONS')
        lines.append('INDICATORS')
        lines += [f' IF  R{i}  X{rng.choice(whole[:2] or [0])}  {rng.randint(0, 1)}' for i in range(m) if rng.random() < .6]
    return '\n'.join([*lines, 'ENDATA', '']).encode(), n, m


@unittest.skipUnless(CHECKER.exists(), 'needs route_check')
class Programs(unittest.TestCase):
    def test_plans_and_prices_of_integer_programs(self):
        """Random proposals for random models: both refuse, or both find the same numbers."""
        accepted, bounded = self.compare(random.Random(11), 400, False)
        self.assertGreater(accepted, 500)
        self.assertGreater(bounded, 100)

    def test_rows_with_indicators(self):
        accepted, bounded = self.compare(random.Random(12), 300, True)
        self.assertGreater(accepted, 500)

    def test_trees_of_integer_programs(self):
        """Trees of the search for models with decimals everywhere, and spoiled ones: the same verdict and the same bound."""
        rng = random.Random(13)
        trees = refused = 0
        with tempfile.TemporaryDirectory() as tmp:
            source, proposals = Path(tmp)/'input', Path(tmp)/'proposals'
            for case in range(100):
                raw, n, m = program(rng)
                source.write_bytes(raw)
                done = subprocess.run([SOLVER, 'mip', source, '--time', '1', '--method', 'branch-and-cut', '--seed', str(case)], capture_output=True, text=True)
                found = json.loads(done.stdout) if not done.returncode else {}
                tree = (found.get('evidence') or {}).get('tree')
                if not tree or found.get('solution') is None:
                    continue
                trees += 1
                scale, target = int(tree['scale']), int(tree['target'])
                spoiled = [{}, {'target': str(target + abs(target)//50 + 3*scale)}, {'target': str(target - 1)}, {'scale': '0'}, {'scale': str(scale + 1)},
                           {'proof': tree['proof'][4:]}, {'proof': tree['proof'][:-4]}, {'proof': tree['proof'] + 'AAAA'}, {'proof': 'A'},
                           {'forms': [[[0, 1], [0, 1]]]}, {'forms': [[[n, 1]]]}, {'more': 1}]
                if tree.get('lemmas'):
                    f, s, t, p = tree['lemmas'][0]
                    spoiled += [{'lemmas': [[f, s, t + abs(t) + 5*s, p], *tree['lemmas'][1:]]}, {'lemmas': tree['lemmas'][1:]}, {'lemmas': [[f + 999, s, t, p]]}]
                rows = [dict(solution=found['solution'], evidence=dict(tree={**tree, **c})) for c in spoiled]
                proposals.write_text(''.join(json.dumps(r) + '\n' for r in rows))
                out = subprocess.run([CHECKER, 'mip', source, proposals], check=True, capture_output=True, text=True).stdout
                for row, line in zip(rows, out.splitlines(), strict=True):
                    mine = json.loads(line)
                    try:
                        want = mip.check(raw, row)
                    except (ValueError, IndexError) as error:
                        self.assertIn('error', mine, (raw.decode(), row, str(error)))
                        refused += 1
                        continue
                    self.assertNotIn('error', mine, (raw.decode(), row))
                    self.assertEqual(Fraction(mine['bound']), want['bound'])
        self.assertGreater(trees, 15)
        self.assertGreater(refused, 5*trees)

    def compare(self, rng, models, switched):
        accepted = bounded = 0
        for _ in range(models):
            raw, n, m = program(rng, switched)
            rows = []
            for _ in range(60):
                x = [rng.choice((0, 0, 0, 0, 1, 1, 2, -1, .5, '1/3', 1e-7)) for _ in range(n)]
                y = [rng.choice((0, 0, 0, 1, -1, .25, round(rng.uniform(-3, 3), 4))) for _ in range(m)]
                rows.append(dict(solution=x, evidence=rng.choice((dict(row_prices=y), {}))))
            with tempfile.TemporaryDirectory() as tmp:
                source, proposals = Path(tmp)/'input', Path(tmp)/'proposals'
                source.write_bytes(raw)
                proposals.write_text(''.join(json.dumps(r) + '\n' for r in rows))
                out = subprocess.run([CHECKER, 'mip', source, proposals], check=True, capture_output=True, text=True).stdout
            for row, line in zip(rows, out.splitlines(), strict=True):
                mine = json.loads(line)
                try:
                    want = mip.check(raw, row)
                except ValueError as error:
                    self.assertIn('error', mine, (raw.decode(), row, str(error)))
                    continue
                self.assertNotIn('error', mine, (raw.decode(), row))
                self.assertEqual(Fraction(mine['objective']), want['objective'])
                self.assertAlmostEqual(float(Fraction(mine['violation'])), want['violation'])
                self.assertEqual(mine['bound'] and Fraction(mine['bound']), want['bound'])
                accepted += 1
                bounded += want['bound'] is not None
        return accepted, bounded


if __name__ == '__main__':
    unittest.main()
