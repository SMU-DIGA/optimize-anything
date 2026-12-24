#!/usr/bin/env python3
"""Exercise routes and tours, certificate replay, certificates of v23 and the original small TSP path."""
from copy import deepcopy
from functools import lru_cache
from itertools import combinations, islice, permutations
import json
import math
import os
import re
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get('OA_BIN', ROOT / 'target/debug/oa')).resolve()
# Written by the product before the routing searches of solver-tracks were connected.
V23 = json.loads((ROOT / 'tests/cli/route-certificates-v23.json').read_text())


def example(name):
    return json.loads((ROOT / 'examples' / f'{name}.json').read_text())


def tsp(matrix):
    return dict(kind='combinatorial', model=dict(
        type='traveling_salesperson', name='tour',
        cities=[str(i) for i in range(len(matrix))],
        distances=[list(map(str, row)) for row in matrix]))


def optimum(model, d):
    n = len(d)
    if model['type'] == 'traveling_salesperson':
        return min(sum(d[a][b] for a, b in zip((0,) + route, route + (0,)))
                   for route in permutations(range(1, n)))
    # Enumerate every remaining customer, both continuing the current route
    # and returning to the depot first. No triangle inequality is assumed.
    q, cap = model['demands'], model['capacity']

    @lru_cache(None)
    def visit(at, load, remaining):
        if not remaining:
            return d[at][0]
        best = float('inf')
        for i in remaining:
            tail = remaining - {i}
            if load + q[i] <= cap:
                best = min(best, d[at][i] + visit(i, load + q[i], tail))
            if at:
                best = min(best, d[at][0] + d[0][i] + visit(i, q[i], tail))
        return best

    return visit(0, 0, frozenset(range(1, n)))


def restricted_optimum(model):
    """Least total distance by trying all routes and all ways to combine them, or None."""
    d, n = model['distances'], len(model['demands'])
    windows, service = model.get('windows'), model.get('service', [0] * n)
    best = {}
    for size in range(1, n):
        for path in permutations(range(1, n), size):
            if sum(model['demands'][i] for i in path) > model['capacity']:
                continue
            at = now = cost = 0
            for i in (*path, 0):
                now += service[at] + d[at][i]
                cost += d[at][i]
                if windows:
                    now = max(now, windows[i][0]) if i else now
                    if now > windows[i][1]:
                        break
                at = i
            else:
                key = frozenset(path)
                best[key] = min(cost, best.get(key, cost))

    def plan(rest, vehicles):
        if not rest:
            return 0
        if not vehicles:
            return math.inf
        first = min(rest)
        return min((cost + plan(rest - part, vehicles - 1) for part, cost in best.items()
                    if first in part and part <= rest), default=math.inf)

    found = plan(frozenset(range(1, n)), model.get('vehicles', n))
    return None if found == math.inf else found


class RouteTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def invoke(self, command, obj, reject=False):
        path = self.work / 'input.json'
        path.write_text(json.dumps(obj))
        args = [BINARY, command, path, '--json']
        proof = self.work / 'proof.json'
        if command == 'solve':
            proof.unlink(missing_ok=True)
            args.extend(['--output', proof])
        run = subprocess.run(args, cwd=self.work, text=True, capture_output=True, timeout=30)
        self.assertEqual(run.returncode, int(reject), (run.stdout[:400], run.stderr))
        if reject:
            if command == 'solve':
                self.assertFalse(proof.exists())
            if run.stdout.strip():
                rejected = json.loads(run.stdout)
                self.assertFalse(rejected['accepted'])
                self.assertEqual(rejected['claim'], 'unverified')
            return
        out = json.loads(run.stdout)
        if command == 'solve':
            self.assertEqual(out['bundle'], json.loads(proof.read_text()))
            self.assertEqual(out['bundle']['problem'], obj)
        return out

    def checked(self, problem, expected=None):
        model = problem['model']
        solved = self.invoke('solve', problem)
        bundle, result = solved['bundle'], solved['result']
        replay = self.invoke('verify', bundle)
        for key in ('routes', 'solution', 'objective', 'global_bound', 'absolute_gap'):
            self.assertEqual(replay[key], result[key])
        d = [list(map(int, row)) for row in model['distances']]
        routes = replay['routes']
        visits, cost, successor = [], 0, [0] * (len(d) - 1)
        for route in routes:
            self.assertGreaterEqual(len(route), 3)
            self.assertEqual((route[0], route[-1]), (0, 0))
            visits.extend(route[1:-1])
            for i, j in zip(route, route[1:]):
                cost += d[i][j]
                if i:
                    successor[i - 1] = j
        self.assertEqual(sorted(visits), list(range(1, len(d))))
        if model['type'] == 'vehicle_routing':
            self.assertIn(result['algorithm'], ('route_search_with_route_prices', 'route_search_with_flow_prices'))
            self.assertEqual(replay['solution'], list(map(str, successor)))
            for route in routes:
                self.assertLessEqual(sum(model['demands'][i] for i in route), model['capacity'])
        else:
            self.assertIn(result['algorithm'], ('edge_assembly_with_cut_prices', 'symmetric_tsp_one_tree'))
            self.assertEqual(len(routes), 1)
            self.assertEqual(replay['solution'], list(map(str, routes[0][:-1])))
        exact = optimum(model, d) if expected is None else expected
        bound = int(replay['global_bound'])
        self.assertLessEqual(0, bound)
        self.assertLessEqual(bound, exact)
        self.assertLessEqual(exact, cost)
        self.assertEqual(replay['objective'], str(cost))
        self.assertEqual(replay['absolute_gap'], str(cost - bound))
        for v in (solved['verification'], replay):
            self.assertTrue(v['accepted'])
            self.assertEqual(v['claim'], 'exact_integer_optimal' if bound == cost else 'certified_global_gap')
        return bundle

    def tamper(self, bundle, **changes):
        fake = deepcopy(bundle)
        fake['evidence']['certificate'].update(changes)
        self.invoke('verify', fake, reject=True)

    def test_legacy_and_large_tours(self):
        # An asymmetric fractional distance remains valid for the small MILP.
        legacy = self.invoke('solve', tsp([[0, '1/2'], [3, 0]]))
        self.assertEqual(legacy['bundle']['evidence']['type'], 'reduced_linear')
        self.assertEqual(self.invoke('verify', legacy['bundle'])['objective'], '7/2')
        directed = [[0 if i == j else 1 + ((j - i - 1) % 7) for j in range(7)] for i in range(7)]
        legacy = self.invoke('solve', tsp(directed))
        self.assertEqual(legacy['bundle']['evidence']['type'], 'reduced_linear')
        self.assertEqual(self.invoke('verify', legacy['bundle'])['objective'], '7')
        self.checked(example('tour'))
        # Equal edges use the full city and distance limits.
        n = 150
        matrix = [[10**9 if i != j else 0 for j in range(n)] for i in range(n)]
        self.checked(tsp(matrix), n * 10**9)

    def test_tour_split_and_malformed_trees(self):
        # Eight-city nonmetric instance with an open root 1-tree relaxation.
        rows = [[49], [2, 28], [40, 61, 6], [33, 5, 40, 73], [55, 13, 76, 16, 74],
                [26, 66, 80, 41, 24, 71], [46, 66, 61, 68, 14, 13, 77]]
        d = [[0] * 8 for _ in range(8)]
        for i, row in enumerate(rows, 1):
            for j, cost in enumerate(row):
                d[i][j] = d[j][i] = cost
        bundle = self.checked(tsp(d))
        cert = bundle['evidence']['certificate']
        nodes = cert['nodes']
        self.assertIsNotNone(nodes[0]['split'])
        self.assertEqual(self.invoke('verify', bundle)['global_bound'], '145')
        self.tamper(bundle, tour=[0] * 8)
        self.tamper(bundle, nodes=nodes[:-1])
        self.tamper(bundle, nodes=nodes + [nodes[-1]])
        self.tamper(bundle, nodes=[dict(nodes[0], prices=[10**15 + 1] * 8), *nodes[1:]])
        self.tamper(bundle, nodes=[dict(nodes[0], split=[0, 8]), *nodes[1:]])
        self.tamper(bundle, nodes=[nodes[0], *nodes, nodes[-1]])  # ancestor edge repeated
        self.tamper(bundle, nodes=[nodes[-1]] * 64)
        chain = [dict(prices=[0] * 8, split=e) for e in islice(combinations(range(8), 2), 15)]
        self.tamper(bundle, nodes=chain + [nodes[-1]] * 16)  # complete but too deep
        weak = deepcopy(bundle)
        weak['evidence']['certificate']['nodes'] = [dict(prices=[0] * 8, split=None)]
        replay = self.invoke('verify', weak)
        self.assertEqual(replay['claim'], 'certified_global_gap')
        self.assertGreater(int(replay['absolute_gap']), 0)

    def test_new_evidence(self):
        bundle = self.checked(example('cvrp'), 308)
        cert = bundle['evidence']['certificate']
        self.assertEqual(bundle['evidence']['type'], 'routes')
        self.assertEqual(self.invoke('verify', bundle)['claim'], 'exact_integer_optimal')
        routes, evidence = cert['routes'], cert['evidence']
        self.tamper(bundle, routes=routes[1:])  # customers left out
        self.tamper(bundle, routes=routes + [routes[0]])
        self.tamper(bundle, routes=[sum(routes, [])])  # over capacity
        self.tamper(bundle, routes=[[0, *routes[0]], *routes[1:]])  # the depot as a customer
        self.tamper(bundle, evidence=None)
        customer, price = evidence['pi'][0]
        raised = [[customer, price + 100 * evidence['scale']], *evidence['pi'][1:]]
        self.tamper(bundle, evidence=dict(evidence, pi=raised))
        cheaper = deepcopy(bundle)
        d = cheaper['problem']['model']['distances']
        for i in range(len(d)):
            for j in range(len(d)):
                d[i][j] //= 2
        self.invoke('verify', cheaper, reject=True)
        bundle = self.checked(example('tour'))
        self.assertEqual(bundle['evidence']['type'], 'routes')
        tour = bundle['evidence']['certificate']['routes'][0]
        self.tamper(bundle, routes=[tour[:-1]])
        self.tamper(bundle, routes=[tour, tour])
        self.tamper(bundle, evidence=None)

    def test_vehicle_limit_and_time_windows(self):
        rng = random.Random(3)
        for case in range(8):
            n = rng.randint(4, 6)
            points = [(rng.randint(0, 60), rng.randint(0, 60)) for _ in range(n)]
            d = [[round(math.dist(a, b)) for b in points] for a in points]
            model = dict(type='vehicle_routing', name='small', capacity=14, distances=d,
                         demands=[0] + [rng.randint(1, 8) for _ in range(n - 1)])
            if case % 4 != 1:
                model['vehicles'] = rng.randint(2, 3)
            if case % 4 != 2:
                early = [rng.randint(0, 150) for _ in range(n - 1)]
                model.update(windows=[[0, 300]] + [[a, a + rng.randint(10, 80)] for a in early],
                             service=[0] + [rng.randint(0, 15) for _ in range(n - 1)])
            best = restricted_optimum(model)
            problem = dict(kind='combinatorial', model=model)
            with self.subTest(case=case):
                path, proof = self.work / 'small.json', self.work / 'small.cert.json'
                path.write_text(json.dumps(problem))
                proof.unlink(missing_ok=True)
                run = subprocess.run([BINARY, 'solve', path, '--json', '--time-limit', '3', '--output', proof],
                                     text=True, capture_output=True, timeout=60)
                if best is None:
                    self.assertFalse(proof.exists())
                    continue
                self.assertEqual(run.returncode, 0, run.stderr)
                replay = self.invoke('verify', json.loads(proof.read_text()))
                self.assertLessEqual(int(replay['global_bound']), best)
                self.assertEqual(int(replay['objective']), best)
                # One route per customer breaks the limit, and a window in the past is missed.
                bundle = json.loads(proof.read_text())
                if 'vehicles' in model:
                    self.tamper(bundle, routes=[[i] for i in range(1, n)] + [[1]])
                if 'windows' in model:
                    late = deepcopy(bundle)
                    late['problem']['model']['windows'][1] = [0, 0]
                    late['problem']['model']['distances'][0][1] = late['problem']['model']['distances'][1][0] = 500
                    self.invoke('verify', late, reject=True)
        for field, value in (('vehicles', 0), ('windows', [[0, 1]]), ('service', [0] * 9), ('customers', ['a'])):
            problem = example('cvrp')
            problem['model'][field] = value
            self.invoke('solve', problem, reject=True)

    def test_route_files(self):
        for name, best in (('depot.vrp', 4481), ('cities.tsp', None)):
            source, proof = ROOT / 'examples' / name, self.work / 'file.json'
            run = subprocess.run([BINARY, 'solve', source, '--time-limit', '20', '--json', '--output', proof],
                                 text=True, capture_output=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr)
            out = json.loads(run.stdout)
            self.assertEqual(out['claim'], 'exact_integer_optimal')
            self.assertEqual(out['objective'], best or out['global_bound'])
            verify = lambda model: subprocess.run([BINARY, 'verify', proof, '--model', model, '--json'],
                                                  text=True, capture_output=True, timeout=60)
            replay = verify(source)
            self.assertEqual((replay.returncode, json.loads(replay.stdout)), (0, out))
            other = self.work / name
            moved = re.sub(r'\n5(\s)', r'\n5\g<1>9', source.read_text(), count=1)  # one stop elsewhere
            self.assertNotEqual(moved, source.read_text())
            other.write_text(moved)
            # The plan may stay valid there, but its length comes from the new file.
            replay = verify(other)
            if replay.returncode == 0:
                self.assertNotEqual(json.loads(replay.stdout)['objective'], out['objective'])
        proof.write_text(json.dumps(dict(json.loads(proof.read_text()), track='cvrp')))
        self.assertEqual(verify(source).returncode, 1)
        for flags in (['--time-limit', '0'], ['--time-limit', '3601'], ['--trees'], ['--joint']):
            run = subprocess.run([BINARY, 'solve', ROOT / 'examples/depot.vrp', *flags], capture_output=True, timeout=30)
            self.assertNotEqual(run.returncode, 0)

    def test_tour_certificate_of_v23(self):
        self.assertEqual(self.invoke('verify', V23['tour'])['claim'], 'exact_integer_optimal')

    def test_vehicle_certificate_of_v23(self):
        bundle = V23['cvrp']
        self.assertEqual(self.invoke('verify', bundle)['objective'], '308')
        self.tamper(bundle, routes=[[i] for i in range(1, 8)])  # missing customer 8
        self.tamper(bundle, routes=[[i] for i in range(1, 9)] + [[1]])
        self.tamper(bundle, routes=[list(range(1, 9))])  # over capacity
        self.tamper(bundle, degree=[0] * 8)
        self.tamper(bundle, load=[1] + [0] * 8)
        for cuts in ([[[0, 1], 1]], [[[1, 2], -1]], [[[1, 2], 1]] * 2, [[[2, 1], 1]]):
            self.tamper(bundle, cuts=cuts)
        self.tamper(bundle, objective=0)
        wrong_model = deepcopy(bundle)
        wrong_model['problem'] = example('tour')
        self.invoke('verify', wrong_model, reject=True)

    def test_one_customer(self):
        self.checked(dict(kind='combinatorial', model=dict(type='vehicle_routing', name='singleton',
                          demands=[0, 1], capacity=1, distances=[[0, 9], [9, 0]])))

    def test_illegal_models(self):
        for name, i, j, value in [('tour', 0, 1, '4'), ('tour', 0, 0, '1'),
                                  ('cvrp', 0, 1, 99), ('cvrp', 0, 0, 1)]:
            problem = example(name)
            problem['model']['distances'][i][j] = value
            self.invoke('solve', problem, reject=True)
        for value in ('1/2', '-1', '1000000001'):
            problem = example('tour')
            d = problem['model']['distances']
            d[0][1] = d[1][0] = value
            self.invoke('solve', problem, reject=True)
        self.invoke('solve', tsp([[0] * 151 for _ in range(151)]), reject=True)
        for key, value in [('capacity', 0), ('capacity', 2), ('demands', [0, 1])]:
            problem = example('cvrp')
            problem['model'][key] = value
            self.invoke('solve', problem, reject=True)


if __name__ == '__main__':
    unittest.main()
