"""The CVRP checker accepts hand-made optima and valid bounds only, and native runs agree with brute force."""
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from tools.tracks.check.cvrp import check, distance, lagrangian_bound, read, route_bound

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get('OA_TRACKS', ROOT/'target/release/oa-tracks'))


def instance(points, demand, capacity, depot=1):
    rows = ''.join(f'{i}\t{x}\t{y}\n' for i, (x, y) in enumerate(points, 1))
    loads = ''.join(f'{i}\t{q}\n' for i, q in enumerate(demand, 1))
    return (f'NAME : x\nTYPE : CVRP\nDIMENSION : {len(points)}\nEDGE_WEIGHT_TYPE : EUC_2D\nCAPACITY : {capacity}\n'
            f'NODE_COORD_SECTION\n{rows}DEMAND_SECTION\n{loads}DEPOT_SECTION\n\t{depot}\n\t-1\nEOF\n').encode()


def scattered(n, capacity, seed):
    rng = random.Random(seed)
    return instance([(rng.randrange(90), rng.randrange(90)) for _ in range(n + 1)], [0] + [rng.randint(1, 9) for _ in range(n)], capacity)


# Two customers on each side of the depot, which is node 2. A vehicle holds two of them.
CROSS = instance([(10, 0), (0, 0), (20, 0), (-10, 0), (-20, 0)], [1, 0, 1, 1, 1], 2, depot=2)


def optimum(raw):
    """Best partition into routes, by dynamic programming over customer sets."""
    capacity, depot, points, demand = read(raw)
    nodes = sorted(points.keys() - {depot})
    n = len(nodes)

    def d(a, b):
        return distance(points[a], points[b])
    path, tour = {}, {}
    for s in range(1, 1 << n):
        members = [i for i in range(n) if s >> i & 1]
        for j in members:
            rest = s & ~(1 << j)
            path[s, j] = min((path[rest, i] + d(nodes[i], nodes[j]) for i in members if i != j), default=d(depot, nodes[j]))
        if sum(demand[nodes[i]] for i in members) <= capacity:
            tour[s] = min(path[s, j] + d(nodes[j], depot) for j in members)
    best = {0: 0}
    for s in range(1, 1 << n):
        best[s] = min(best[s & ~part] + cost for part, cost in tour.items() if part & ~s == 0)
    return best[(1 << n) - 1]


def solve(raw, method, seconds):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'x.vrp'
        path.write_bytes(raw)
        done = subprocess.run([BINARY, 'cvrp', path, '--time', str(seconds), '--method', method], capture_output=True, check=True)
    return json.loads(done.stdout)


class Checker(unittest.TestCase):
    def test_cross(self):
        self.assertEqual(check(CROSS, {'solution': [[1, 3], [5, 4]]})['objective'], 80)
        self.assertEqual(check(CROSS, {'solution': [[1], [3], [4], [5]]})['objective'], 120)
        self.assertEqual(optimum(CROSS), 80)

    def test_wrong_routes(self):
        for routes in ([[1, 3, 4], [5]], [[1, 3], [4]], [[1, 3], [4, 5, 5]], [[1, 3], [2, 4, 5]], [[1, 3], [4, 5.0]],
                       [[1, 3], [4, 6]], [1, 3, 4, 5], 'x'):
            with self.assertRaises(ValueError):
                check(CROSS, {'solution': routes})

    def test_any_prices_give_a_valid_bound(self):
        rng = random.Random(3)
        for seed in range(12):
            raw = scattered(7, 18, seed)
            capacity, depot, points, demand = read(raw)
            customers = sorted(points.keys() - {depot})
            best = optimum(raw)
            for _ in range(30):
                cuts = [[rng.sample(customers, rng.randint(1, 7)), rng.randint(0, 60)] for _ in range(rng.randrange(5))]
                evidence = dict(scale=rng.randint(1, 5), pi=[[v, rng.randint(-20, 200)] for v in customers], cuts=cuts)
                self.assertLessEqual(lagrangian_bound(capacity, depot, points, demand, evidence), best)

    def test_route_prices_give_a_valid_bound_or_are_refused(self):
        rng = random.Random(5)
        accepted = 0
        for seed in range(12):
            raw = scattered(7, 18, seed)
            capacity, depot, points, demand = read(raw)
            customers = sorted(points.keys() - {depot})
            best = optimum(raw)
            for _ in range(40):
                level = rng.randint(0, 60)
                evidence = dict(kind='ng-routes', scale=rng.randint(1, 3), pi=[[v, rng.randint(level//2, level)] for v in customers],
                                cuts=[[rng.sample(customers, rng.randint(1, 7)), rng.randint(0, 12)] for _ in range(rng.randrange(4))],
                                near=[[v, rng.sample([u for u in customers if u != v], rng.randrange(7))] for v in customers])
                cheapest = self.cheapest_route(capacity, depot, points, demand, evidence)
                try:
                    self.assertLessEqual(route_bound(capacity, depot, points, demand, evidence), best)
                    self.assertGreaterEqual(cheapest, 0)
                    accepted += 1
                except ValueError:
                    # With all others as neighbours no route repeats a customer, so the refusal must have a reason.
                    full = [[v, [u for u in customers if u != v]] for v in customers]
                    if cheapest >= 0:
                        route_bound(capacity, depot, points, demand, evidence | dict(near=full))
        self.assertGreater(accepted, 50)

    @staticmethod
    def cheapest_route(capacity, depot, points, demand, evidence):
        """Least cost of a route less the prices that it collects, over all orders of all customer sets."""
        price = dict(evidence['pi'])
        best = 0

        def grow(route, load):
            nonlocal best
            if route:
                path = [depot, *route, depot]
                cost = evidence['scale']*sum(distance(points[a], points[b]) for a, b in zip(path, path[1:])) - sum(price[v] for v in route)
                for members, y in evidence['cuts']:
                    cost -= y*sum((a in members) != (b in members) for a, b in zip(path, path[1:]))
                best = min(best, cost)
            for v in price:
                if v not in route and load + demand[v] <= capacity:
                    grow([*route, v], load + demand[v])
        grow([], 0)
        return best

    def test_routes_that_turn_straight_back_do_not_count(self):
        # A route over 2, 3, 2 would collect 300 for a cost of 202. The pricing of the solver leaves such routes out.
        raw = instance([(0, 0), (100, 0), (101, 0)], [0, 1, 1], 4)
        evidence = dict(kind='ng-routes', scale=1, pi=[[2, 100], [3, 100]], cuts=[], near=[[2, []], [3, []]])
        self.assertEqual(check(raw, {'evidence': evidence})['bound'], 200)
        with self.assertRaises(ValueError):
            check(raw, {'evidence': evidence | dict(pi=[[2, 100], [3, 103]])})

    def test_malformed_route_evidence(self):
        near = [[v, []] for v in (1, 3, 4, 5)]
        good = dict(kind='ng-routes', scale=1, pi=[[1, 10], [3, 30], [4, 10], [5, 30]], cuts=[], near=near)
        self.assertEqual(check(CROSS, {'evidence': good})['bound'], 80)
        for wrong in (dict(pi=[[1, 11], [3, 30], [4, 10], [5, 30]]), dict(near=near[1:]), dict(near=[[1, [2]], *near[1:]]),
                      dict(cuts=[[[3, 5], -1]]), dict(cuts=[[[3], 1]]), dict(cuts=[[[2, 3], 0]]), dict(scale=0), dict(pi=[[1, 10]])):
            with self.assertRaises((ValueError, KeyError)):
                check(CROSS, {'evidence': good | wrong})

    def test_malformed_evidence(self):
        good = dict(scale=1, pi=[[v, 0] for v in (1, 3, 4, 5)], cuts=[[[3, 5], 1]])
        self.assertGreater(check(CROSS, {'evidence': good})['bound'], 0)
        for wrong in (dict(scale=0), dict(pi=[[1, 0]]), dict(pi=[[v, 0] for v in (1, 2, 4, 5)]), dict(cuts=[[[3, 5], -1]]),
                      dict(cuts=[[[2, 3], 1]]), dict(cuts=[[[3, 3], 1]]), dict(cuts=[[[], 1]]), dict(cuts=[[[3], .5]])):
            with self.assertRaises(ValueError):
                check(CROSS, {'evidence': good | wrong})


@unittest.skipUnless(BINARY.exists(), 'oa-tracks is not built')
class Native(unittest.TestCase):
    def test_brute_force(self):
        for seed, capacity in enumerate((9, 15, 22, 100)):
            raw = scattered(8, capacity, seed)
            best = optimum(raw)
            for method in ('hgs', 'sisr', 'auto'):
                verdict = check(raw, solve(raw, method, 0.3))
                self.assertEqual(verdict['objective'], best)
                self.assertLessEqual(verdict['bound'], best)
        self.assertEqual(check(CROSS, solve(CROSS, 'hgs', 0.2))['objective'], 80)

    def test_route_prices_of_longer_routes(self):
        # Many more customers than neighbours, so that the class of routes matters.
        for seed in range(6):
            raw = scattered(45, 60 + 20*seed, seed)
            verdict = check(raw, solve(raw, 'auto', 1.5))
            self.assertEqual(verdict['bound_kind'], 'route-prices')
            self.assertGreater(verdict['bound'], 0.9*verdict['objective'])


if __name__ == '__main__':
    unittest.main()
