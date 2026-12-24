"""The Rust checker of the product and the Python checkers reach the same verdict and the same numbers.

They were written separately from the same rules. Both see proposals of the solver and many damaged copies.
"""
import copy
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from tools.tracks import routing_random
from tools.tracks.check import cvrp, pdptw, tsp, vrp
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


if __name__ == '__main__':
    unittest.main()
