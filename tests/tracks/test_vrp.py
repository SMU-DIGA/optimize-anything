"""The checker of the vehicle routing family accepts hand-made optima only, and native runs agree with brute force."""
from itertools import permutations
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
from types import SimpleNamespace
import unittest

from tools.tracks.check.vrp import check, cost, published, read, reference

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get('OA_TRACKS', ROOT/'target/release/oa-tracks'))
INPUTS = ROOT/'artifacts/tracks/inputs/vrplib'


def instance(kind, points, demand, depots=1, **fields):
    """Lower-case fields are sections with one row per node or vehicle, the others are lines of the head."""
    head = {'TYPE': kind, 'DIMENSION': len(points), 'EDGE_WEIGHT_TYPE': 'EUC_2D'} | {k: v for k, v in fields.items() if k.isupper()}
    sections = {'node_coord': points, 'demand': demand} | {k: v for k, v in fields.items() if k.islower()}
    text = ''.join(f'{k} : {v}\n' for k, v in head.items())
    for name, rows in sections.items():
        text += name.upper() + '_SECTION\n'
        text += ''.join(f"{i}\t{' '.join(map(str, r)) if isinstance(r, (tuple, list)) else r}\n" for i, r in enumerate(rows, 1))
    return (text + 'DEPOT_SECTION\n' + ''.join(f'{d}\n' for d in range(1, depots + 1)) + '-1\nEOF\n').encode()


LINE = [(0, 0), (10, 0), (20, 0), (-10, 0)]
TIMED = instance('VRPTW', LINE, [0, 1, 1, 1], VEHICLES=2, CAPACITY=2, SERVICE_TIME=5,
                 time_window=[(0, 100), (0, 30), (0, 30), (40, 60)])
LIMITED = instance('MDVRPTW', [(0, 0), (100, 0), (10, 0), (90, 0)], [0, 0, 1, 1], depots=2, VEHICLES=2, CAPACITY=9,
                   VEHICLES_MAX_DURATION=30, service_time=[0, 0, 5, 5], time_window=[(0, 500), (0, 500), (100, 200), (0, 200)],
                   vehicles_depot=[1, 2])
FLEET = instance('HFVRP', LINE, [0, 1, 1, 3], VEHICLES=3, capacity=[2, 2, 4], vehicles_fixed_cost=[5, 5, 50],
                 vehicles_unit_distance_cost=[1, 1, 2])
BACK = instance('VRPB', LINE, [0, 2, 0, 1], CAPACITY=3, backhaul=[0, 0, 3, 0])
PRIZE = instance('PCVRPTW', LINE, [0, 1, 1, 1], VEHICLES=1, CAPACITY=2, SERVICE_TIME=0,
                 time_window=[(0, 100)]*4, prize=[0, 15, 25, 5])
SITES = instance('SDVRPTW', LINE, [0, 1, 1, 1], VEHICLES=2, VEHICLES_MAX_DURATION=100, service_time=[0]*4,
                 time_window=[(0, 100)]*4, capacity=[3, 3], vehicles_allowed_clients=[(2, 3), (4,)])


def sample(kind, n, seed):
    """A small input, feasible in most cases."""
    rng = random.Random(seed)
    depots = 2 if kind == 'MDVRPTW' else 1
    size, fleet, fields = n + depots, 4, {}

    def rows(depot, client):
        return [depot]*depots + [client() for _ in range(n)]
    demand = rows(0, lambda: rng.randint(1, 9))
    if kind != 'VRPB':
        fields['VEHICLES'] = fleet
    if kind in ('HFVRP', 'SDVRPTW'):
        fields['capacity'] = [15, 15, 25, 25]
    else:
        fields['CAPACITY'] = 20
    if kind.endswith('TW'):
        fields['time_window'] = rows((0, 700), lambda: (lambda a: (a, a + rng.randint(40, 200)))(rng.randint(0, 250)))
        fields['service_time'] = rows(0, lambda: 10)
    if kind == 'VRPB':
        fields['backhaul'] = [0]*size
        for i in range(depots, size, 3):
            fields['backhaul'][i], demand[i] = demand[i], 0
    if kind == 'PCVRPTW':
        fields['prize'] = rows(0, lambda: rng.randint(0, 70))
    if kind == 'MDVRPTW':
        fields['vehicles_depot'] = [1, 1, 2, 2]
    if kind in ('MDVRPTW', 'SDVRPTW'):
        fields['VEHICLES_MAX_DURATION'] = 330
    if kind == 'SDVRPTW':
        fields['vehicles_allowed_clients'] = [list(range(2, size + 1)), list(range(2, size + 1, 2)), list(range(2, size)), list(range(3, size + 1))]
    if kind == 'HFVRP':
        fields |= dict(vehicles_fixed_cost=[20, 20, 30, 30], vehicles_unit_distance_cost=[2, 2, 3, 3])
    return instance(kind, [(rng.randrange(90), rng.randrange(90)) for _ in range(size)], demand, depots, **fields)


def optimum(raw):
    """Best objective or None, by a table over vehicles and client sets with every order tried."""
    p = read(raw)
    bit = {v: 1 << i for i, v in enumerate(p.clients)}
    known, tours = {}, []
    for k in range(1, min(p.fleet, len(p.clients)) + 1):
        key = (p.capacity[k], p.depot[k], p.fixed[k], p.unit[k], None if p.allowed is None else frozenset(p.allowed[k]))
        if key not in known:
            known[key] = best = {}
            for size in range(1, len(p.clients) + 1):
                for r in permutations(p.clients, size):
                    if max(sum(p.demand[v] for v in r), sum(p.backhaul[v] for v in r)) > p.capacity[k]:
                        continue
                    try:
                        value = cost(SimpleNamespace(**vars(p) | dict(clients=r)), [[k, list(r)]])
                    except ValueError:
                        continue
                    s = sum(bit[v] for v in r)
                    best[s] = min(value, best.get(s, value))
        tours.append(known[key])
    table = {0: 0}
    for tour in tours:
        new = dict(table)
        for s, a in table.items():
            for t, b in tour.items():
                if not s & t and a + b < new.get(s | t, a + b + 1):
                    new[s | t] = a + b
        table = new
    ends = [a + sum(p.prize[v] for v in p.clients if not s & bit[v]) for s, a in table.items()
            if all(s & bit[v] or p.prize[v] > 0 for v in p.clients)]
    return min(ends, default=None)


def run(raw, method, seconds):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'x.vrp'
        path.write_bytes(raw)
        return subprocess.run([BINARY, 'vrp', path, '--time', str(seconds), '--method', method], capture_output=True)


class Checker(unittest.TestCase):
    def accept(self, raw, routes, value):
        self.assertEqual(check(raw, {'solution': routes}), dict(objective=value, bound=None, bound_kind=None))

    def reject(self, raw, routes, reason):
        with self.assertRaisesRegex(ValueError, reason):
            check(raw, {'solution': routes})

    def test_optima(self):
        for raw, routes, value in ((TIMED, [[2, [2, 3]], [1, [4]]], 600), (LIMITED, [[1, [3]], [2, [4]]], 40_000),
                                   (FLEET, [[1, [2, 3]], [3, [4]]], 135_000), (BACK, [[1, [4, 2, 3]]], 60),
                                   (PRIZE, [[1, [2, 3]]], 450), (SITES, [[1, [3, 2]], [2, [4]]], 60_000)):
            self.accept(raw, routes, value)
            self.assertEqual(optimum(raw), value)

    def test_visits(self):
        for routes in ([[1, [2, 3]]], [[1, [2, 3]], [2, [4, 4]]], [[1, [2, 3]], [2, [1, 4]]], [[1, [2, 3]], [2, [4, 5]]]):
            self.reject(TIMED, routes, 'missing|visited twice')
        for routes in ('x', [[1, 2, 3]], [[1, [2, 3.0]]], [[1, []]], [[True, [2]]], [2, 3, 4]):
            self.reject(TIMED, routes, 'Expected')

    def test_vehicles(self):
        self.reject(TIMED, [[1, [2, 3]], [1, [4]]], 'used twice')
        self.reject(TIMED, [[1, [2, 3]], [3, [4]]], 'unknown')
        self.reject(TIMED, [[0, [2, 3]], [1, [4]]], 'unknown')
        self.reject(SITES, [[2, [3, 2]], [1, [4]]], 'may not visit')

    def test_capacity(self):
        self.reject(TIMED, [[1, [2, 3, 4]]], 'capacity')
        self.reject(FLEET, [[1, [4]], [2, [2, 3]]], 'capacity')
        self.reject(instance('VRPB', LINE, [0, 2, 0, 1], CAPACITY=2, backhaul=[0, 0, 1, 0]), [[1, [2, 4, 3]]], 'capacity')

    def test_time(self):
        self.reject(TIMED, [[1, [3, 2]], [2, [4]]], 'time window')
        late = instance('VRPTW', LINE, [0, 1, 1, 1], VEHICLES=2, CAPACITY=2, SERVICE_TIME=6, time_window=[(0, 100), (0, 30), (0, 25), (40, 60)])
        self.reject(late, [[1, [2, 3]], [2, [4]]], 'time window')
        home = instance('VRPTW', LINE, [0, 1, 1, 1], VEHICLES=2, CAPACITY=2, SERVICE_TIME=5, time_window=[(0, 54), (0, 30), (0, 30), (40, 60)])
        self.reject(home, [[1, [2, 3]], [2, [4]]], 'time window')

    def test_duration(self):
        # Waiting for the window at 100 costs nothing, since the vehicle starts later.
        self.accept(LIMITED, [[1, [3]], [2, [4]]], 40_000)
        self.reject(LIMITED, [[1, [3, 4]]], 'maximum duration')
        self.reject(LIMITED, [[2, [3]], [1, [4]]], 'maximum duration')

    def test_backhaul(self):
        self.reject(BACK, [[1, [2, 3, 4]]], 'linehaul')
        self.reject(BACK, [[1, [2, 4]], [2, [3]]], 'linehaul')

    def test_prizes(self):
        self.accept(PRIZE, [], 450)
        self.accept(PRIZE, [[1, [2]]], 500)
        must = instance('PCVRPTW', LINE, [0, 1, 1, 1], VEHICLES=1, CAPACITY=2, SERVICE_TIME=0, time_window=[(0, 100)]*4, prize=[0, 15, 0, 5])
        self.reject(must, [[1, [2]]], 'missing')

    def test_unsupported_input(self):
        for old, new in ((b'EUC_2D', b'GEO'), (b'TYPE : VRPTW', b'TYPE : CVRP'), (b'SERVICE_TIME', b'RELEASE_TIME'), (b'TIME_WINDOW_S', b'WINDOW_S')):
            with self.assertRaises(ValueError):
                check(TIMED.replace(old, new), {'solution': [[1, [2, 3]], [2, [4]]]})

    @unittest.skipUnless(INPUTS.exists(), 'inputs are not here')
    def test_published_costs(self):
        for family in ('VRPTW/Solomon', 'MDVRPTW', 'PCVRPTW', 'VRPB', 'HFVRP', 'SDVRPTW'):
            for path in sorted((INPUTS/family).glob('*.vrp'))[::7]:
                raw, text = path.read_bytes(), path.with_suffix('.sol').read_text()
                routes, _ = published(text)
                # Costs printed with two decimals agree up to the rounding of distances to thousandths.
                slack = 100*200 if family == 'HFVRP' and '.' in text.split('Cost')[1] else 0
                self.assertLessEqual(abs(cost(read(raw), routes) - reference(raw, text)), slack, path.name)


@unittest.skipUnless(BINARY.exists(), 'oa-tracks is not built')
class Native(unittest.TestCase):
    def test_brute_force(self):
        for kind in ('VRPTW', 'PCVRPTW', 'MDVRPTW', 'SDVRPTW', 'VRPB', 'HFVRP'):
            for seed in range(4):
                raw = sample(kind, 6, seed)
                best = optimum(raw)
                for method in ('auto', 'hgs', 'sisr'):
                    with self.subTest(kind=kind, seed=seed, method=method):
                        done = run(raw, method, 0.3)
                        if best is None:
                            self.assertNotEqual(done.returncode, 0)
                        else:
                            self.assertEqual(done.returncode, 0, done.stderr)
                            result = json.loads(done.stdout)
                            self.assertEqual(check(raw, result)['objective'], best)
                            self.assertEqual(result['objective'], best)

    def test_unsupported_input(self):
        self.assertIn(b'RELEASE_TIME', run(TIMED.replace(b'SERVICE_TIME', b'RELEASE_TIME'), 'auto', 0.1).stderr)


if __name__ == '__main__':
    unittest.main()
