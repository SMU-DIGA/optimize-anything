"""The CVRP checker accepts hand-made optima and valid bounds only, and native runs agree with brute force."""
import json
import os
from pathlib import Path
from itertools import permutations
import random
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.tracks.check.cvrp import branch_bound, check, distance, lagrangian_bound, read, route_bound
from tools.tracks.check.listing import Pricing
from tools.tracks.cvrp_random import generate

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

    def test_neighbours_decide_about_turns_straight_back(self):
        # A route over 2, 3, 2 would collect 300 for a cost of 202.
        raw = instance([(0, 0), (100, 0), (101, 0)], [0, 1, 1], 4)
        evidence = dict(kind='ng-routes', scale=1, pi=[[2, 100], [3, 100]], cuts=[], near=[[2, [3]], [3, [2]]])
        self.assertEqual(check(raw, {'evidence': evidence})['bound'], 200)
        for wrong in (dict(pi=[[2, 100], [3, 103]]), dict(near=[[2, []], [3, []]])):
            with self.assertRaises(ValueError):
                check(raw, {'evidence': evidence | wrong})

    @staticmethod
    def priced(rng, n, share):
        """A random pricing problem with triples, and its true lengths. `share` of all pairs are neighbours."""
        points = [(rng.randrange(60), rng.randrange(60)) for _ in range(n + 1)]
        real = [[distance(a, b) for b in points[1:]] for a in points[1:]]
        back = [distance(points[0], p) for p in points[1:]]
        load, capacity, level = [rng.randint(1, 6) for _ in range(n)], rng.randint(8, 24), rng.randint(20, 90)
        member, keep, charge = [0]*n, [0]*n, [rng.randint(0, 40) for _ in range(rng.randrange(5))]
        for t in range(len(charge)):
            chosen = rng.sample(range(n), 3)
            for i in range(n):
                member[i] |= (i in chosen) << t
                keep[i] |= (i in chosen or rng.random() < .5) << t
        near = [sum(1 << k for k in range(n) if k != i and rng.random() < share) for i in range(n)]
        price = [rng.randint(level//3, level) for _ in range(n)]
        return Pricing(capacity, load, back, real, price, near, member, keep, charge), real, back

    @staticmethod
    def routes(pricing, real, back):
        """(customers, length, reduced cost) of every order of every set within the capacity."""
        def grow(j, visited, load, length, cost, state):
            yield visited, length + back[j], cost + back[j]
            for k in range(pricing.n):
                if not visited >> k & 1 and load + pricing.load[k] <= pricing.capacity:
                    still = state & pricing.keep[k]
                    more = sum(y for t, y in enumerate(pricing.charge) if still & pricing.member[k] & 1 << t)
                    yield from grow(k, visited | 1 << k, load + pricing.load[k], length + real[j][k],
                                    cost + real[j][k] - pricing.price[k] + more, still ^ pricing.member[k])
        for j in range(pricing.n):
            if pricing.load[j] <= pricing.capacity:
                yield from grow(j, 1 << j, pricing.load[j], back[j], back[j] - pricing.price[j], pricing.member[j])

    def test_least_and_listed_routes_agree_with_enumeration(self):
        rng, below, listed = random.Random(8), 0, 0
        for trial in range(150):
            pricing, real, back = self.priced(rng, 6, 1 if trial % 2 else .6)
            every = list(self.routes(pricing, real, back))
            least = min(0, min(cost for _, _, cost in every))
            found = pricing.least()
            self.assertLessEqual(found, least)
            if trial % 2:
                # With all others as neighbours no route repeats a customer.
                self.assertEqual(found, least)
                below += least < 0
            shortest = {}
            for members, length, cost in every:
                shortest[members] = min(shortest.get(members, (length, cost)), (length, cost))
            gap = rng.randint(0, 60)
            routes = pricing.listed(gap, real, back)
            for members, (length, cost) in shortest.items():
                if cost <= gap:
                    self.assertEqual(routes[members], length)
                    listed += 1
            for members, length in routes.items():
                self.assertGreaterEqual(length, shortest[members][0])
        self.assertGreater(below, 30)
        self.assertGreater(listed, 1000)

    def test_orders_of_the_same_length_with_a_price_for_a_branch(self):
        """Orders of the same length can differ in crossings, and so in reduced cost. In each of these cases a
        listing that keeps only the first of them loses a route that is needed."""
        listed = []

        class Recorded(Pricing):
            def listed(self, gap, real, back):
                found = super().listed(gap, real, back)
                shortest = {}
                for r in (r for k in range(1, self.n + 1) for r in permutations(range(self.n), k)):
                    if sum(self.load[j] for j in r) <= self.capacity:
                        cost, state = self.out[r[0]] - self.price[r[0]], self.member[r[0]]
                        for j, k in zip(r, r[1:]):
                            still = state & self.keep[k]
                            cost += self.edge[j][k] - self.price[k] + self.fee(still & self.member[k])
                            state = still ^ self.member[k]
                        order = back[r[0]] + sum(real[j][k] for j, k in zip(r, r[1:])) + back[r[-1]], cost + self.out[r[-1]]
                        members = sum(1 << j for j in r)
                        shortest[members] = min(shortest.get(members, order), order)
                listed.append((found, {m: length for m, (length, cost) in shortest.items() if cost <= gap}))
                return found

        cases = json.loads((Path(__file__).parent/'cvrp-equal-lengths.json').read_text())
        with patch('tools.tracks.check.cvrp.Pricing', Recorded):
            for case in cases:
                points = {v: (x, y) for v, x, y, _ in case['nodes']}
                demand = {v: q for v, _, _, q in case['nodes']}
                members, k, low = case['side']
                try:
                    route_bound(case['capacity'], 1, points, demand, case['evidence'], ((members, 2*k if low else 2*k + 2, -1 if low else 1),))
                except ValueError:
                    pass
        self.assertEqual(len(listed), len(cases))
        for found, needed in listed:
            self.assertEqual(needed, {m: found.get(m) for m in needed})

    def test_branches_give_a_valid_bound_or_are_refused(self):
        rng, accepted = random.Random(6), 0
        for seed in range(12):
            raw = scattered(7, 18, seed)
            data = read(raw)
            customers = sorted(data[2].keys() - {data[1]})
            best = optimum(raw)
            for _ in range(30):
                level, near = rng.randint(0, 50), [[v, [u for u in customers if u != v]] for v in customers]

                def leaf(depth):
                    return dict(kind='ng-routes', scale=1, pi=[[v, rng.randint(level//2, level)] for v in customers], cuts=[], near=near,
                                triples=[[rng.sample(customers, 3), customers, rng.randint(0, 9)]], branches=[[i, rng.randint(0, 9)] for i in range(depth)])

                def split(a, b):
                    return dict(set=rng.sample(customers, rng.randint(1, 6)), routes=rng.randint(1, 2), next=[a, b])
                evidence = dict(kind='branches', steps=[split(1, 2), leaf(1), split(3, 4), leaf(2), leaf(2)])
                try:
                    self.assertLessEqual(branch_bound(*data, evidence), best)
                    accepted += 1
                except ValueError:
                    pass
        self.assertGreater(accepted, 50)

    def test_malformed_branches(self):
        near = [[v, []] for v in (1, 3, 4, 5)]
        leaf = dict(kind='ng-routes', scale=1, pi=[[1, 5], [3, 5], [4, 5], [5, 5]], cuts=[], near=near, branches=[[0, 1]])
        split = dict(set=[1, 3], routes=1, next=[1, 2])
        self.assertGreater(check(CROSS, {'evidence': dict(kind='branches', steps=[split, leaf, leaf])})['bound'], 0)
        for steps in ([split, leaf], [split | dict(next=[1, 1]), leaf, leaf], [split | dict(next=[0, 1]), leaf, leaf], [split | dict(next=[1, -1]), leaf, leaf],
                      [split | dict(set=[2]), leaf, leaf], [split, leaf, leaf | dict(branches=[[1, 1]])], [split, leaf, leaf | dict(branches=[[0, -1]])],
                      [split, leaf, leaf | dict(kind='branches')], [split | dict(next=[1]), leaf, leaf], []):
            with self.assertRaises((ValueError, KeyError, IndexError)):
                check(CROSS, {'evidence': dict(kind='branches', steps=steps)})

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

    def test_random_instances_follow_the_format(self):
        for seed in range(40):
            text, _ = generate(50, random.Random(seed))
            self.assertEqual(text, generate(50, random.Random(seed))[0])
            capacity, depot, points, demand = read(text.encode())
            self.assertEqual((depot, len(points), len(set(points.values()))), (1, 51, 51))
            self.assertTrue(all(0 < demand[v] <= capacity for v in points if v != depot))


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
        kinds = set()
        for seed in range(6):
            raw = scattered(45, 60 + 20*seed, seed)
            verdict = check(raw, solve(raw, 'auto', 1.5))
            kinds.add(verdict['bound_kind'])
            self.assertGreater(verdict['bound'], 0.9*verdict['objective'])
        self.assertLessEqual(kinds, {'route-prices', 'listed-routes', 'branches'})

    def test_changed_evidence_is_refused_or_stays_valid(self):
        rng, listed, refused = random.Random(3), 0, 0
        for seed in range(6):
            raw = scattered(28, 30, 50 + seed)
            result = solve(raw, 'auto', 2)
            # No bound may exceed the cost of a plan.
            best = check(raw, result)['objective']
            if result['evidence'].get('kind') != 'listed-routes':
                continue
            listed += 1
            for _ in range(60):
                evidence = json.loads(json.dumps(result['evidence']))
                pool = evidence['pool']
                step = rng.choice([s for s in pool['steps'] if 'pi' in s] or [{}])
                kind = rng.randrange(5)
                if kind == 0:
                    evidence['upper'] += rng.choice((-9, -1, 1, 9))
                elif kind == 1 and step:
                    rng.choice(step['pi'])[1] += rng.randint(-20, 20)*pool['scale']
                elif kind == 2 and step.get('cuts'):
                    rng.choice(step['cuts'])[1] += rng.randint(-20, 20)*pool['scale']
                elif kind == 3:
                    rng.choice(evidence['pi'])[1] += rng.randint(-20, 20)*evidence['scale']
                elif len(pool['steps']) > 1:
                    pool['steps'].pop()
                try:
                    self.assertLessEqual(check(raw, dict(evidence=evidence))['bound'], best)
                except (ValueError, KeyError, IndexError):
                    refused += 1
        self.assertGreater(listed, 2)
        self.assertGreater(refused, 20)


if __name__ == '__main__':
    unittest.main()
