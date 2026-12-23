"""Route prices are accepted exactly when no route costs less, by enumeration, and native bounds hold."""
from itertools import permutations
import json
import random
from types import SimpleNamespace
import unittest

from tests.tracks import test_pdptw as requests, test_vrp as routing
from tools.tracks.check import pdptw, vrp

KINDS = 'VRPTW', 'PCVRPTW', 'MDVRPTW', 'SDVRPTW', 'VRPB', 'HFVRP'


def bonus(route, cuts, triples):
    """What the cuts add to the prices of a route."""
    path = [None, *route, None]
    crossed = sum(y*sum((a in s) != (b in s) for a, b in zip(path, path[1:])) for s, y in cuts)
    return crossed - sum(y*(sum(v in t for v in route)//2) for t, y in triples)


def prices(rng, nodes, most, optional, cuts=True):
    """Random evidence without prices for the vehicles."""
    pi = {v: rng.randrange(most) for v in nodes}
    pi = {v: min(x, optional.get(v, x)) for v, x in pi.items()}
    must = [v for v in nodes if v not in optional]
    sets = [[rng.sample(must, rng.randint(1, len(must))), rng.randrange(most//4)] for _ in range(2)] if cuts and must else []
    triples = [[rng.sample(nodes, 3), rng.randrange(most//2)] for _ in range(2)]
    return dict(kind='route-prices', scale=1, pi=[*pi.items()], cuts=sets, triples=triples, near=[[v, nodes] for v in nodes])


class Checker(unittest.TestCase):
    def test_routing_against_enumeration(self):
        negative = 0
        for kind in KINDS:
            for seed in range(6):
                raw = routing.sample(kind, 5, seed)
                p, rng = vrp.read(raw), random.Random(seed)
                evidence = prices(rng, p.clients, 60*p.scale, {v: q for v, q in p.prize.items() if q > 0})
                pi, fleet, spent = dict(evidence['pi']), [], 0
                # Limits on the duration are no part of the relaxation when there are windows.
                for vehicles in vrp.groups(p).values():
                    least = 0
                    for size in range(1, 6):
                        for r in permutations(p.clients, size):
                            try:
                                q = SimpleNamespace(**vars(p) | dict(clients=r, duration=None))
                                value = vrp.cost(q, [[vehicles[0], list(r)]])
                            except ValueError:
                                continue
                            least = min(least, value - sum(pi[v] for v in r) - bonus(r, evidence['cuts'], evidence['triples']))
                    fleet.append([vehicles[0], -least, 1])
                    spent -= least*len(vehicles)
                with self.subTest(kind=kind, seed=seed):
                    largest = max(p.capacity.values())
                    total = sum(pi.values()) - spent - sum(y for _, y in evidence['triples'])
                    for s, y in evidence['cuts']:
                        total += 2*y*max(-(-sum(q[v] for v in s)//largest) for q in (p.demand, p.backhaul))
                    self.assertEqual(vrp.route_bound(p, evidence | dict(fleet=fleet)), total)
                    best = routing.optimum(raw)
                    if best is not None:
                        self.assertLessEqual(total, best)
                    for i, (vehicle, y, width) in enumerate(fleet):
                        if y:
                            negative += 1
                            short = fleet[:i] + [[vehicle, y - 1, width]] + fleet[i + 1:]
                            with self.assertRaisesRegex(ValueError, 'costs less'):
                                vrp.route_bound(p, evidence | dict(fleet=short))
        self.assertGreater(negative, 20)

    def test_requests_against_enumeration(self):
        negative = 0
        for seed in range(12):
            raw = requests.scattered(3, 3, 12, seed)
            parts, rng = pdptw.read(raw), random.Random(seed)
            nodes = sorted(parts[3].keys() - {parts[2]})
            evidence = prices(rng, nodes, 120_000, {}, cuts=False)
            pi, least = dict(evidence['pi']), 0
            for size in (2, 4, 6):
                for r in permutations(nodes, size):
                    # The same input with the visited requests alone.
                    points = {v: parts[3][v] for v in (parts[2], *r)}
                    rows = {v: parts[4][v] for v in points}
                    try:
                        value = self.alone(parts, points, rows, r)
                    except ValueError:
                        continue
                    least = min(least, value - sum(pi[v] for v in r) - bonus(r, [], evidence['triples']))
            with self.subTest(seed=seed):
                bound = pdptw.route_bound(*parts, evidence | dict(fleet=[[1, -least, 1]]))
                self.assertEqual(bound, sum(pi.values()) + 3*least - sum(y for _, y in evidence['triples']))
                self.assertLessEqual(bound, requests.optimum(raw))
                if least:
                    negative += 1
                    with self.assertRaisesRegex(ValueError, 'costs less'):
                        pdptw.route_bound(*parts, evidence | dict(fleet=[[1, -least - 1, 1]]))
        self.assertGreater(negative, 5)

    @staticmethod
    def alone(parts, points, rows, route):
        """Cost of one route, by the rules of the problem."""
        _, capacity, depot, *_ = parts
        last, load, time, total, aboard = depot, 0, rows[depot][1], 0, set()
        for v in route:
            q, early, late, service, other = rows[v]
            leg = pdptw.distance(points[last], points[v])
            time, load, total = max(time + leg, early), load + q, total + leg
            if time > late or load > capacity or q < 0 and other not in aboard:
                raise ValueError
            time += service
            aboard = aboard | {v} if q > 0 else aboard - {other}
            last = v
        leg = pdptw.distance(points[last], points[depot])
        if aboard or time + leg > rows[depot][2]:
            raise ValueError
        return total + leg

    def test_malformed_evidence(self):
        p = vrp.read(routing.TIMED)
        good = dict(kind='route-prices', scale=1, pi=[[2, 0], [3, 0], [4, 0]], cuts=[], triples=[], near=[[2, []], [3, []], [4, []]], fleet=[[1, 0, 1]])
        self.assertEqual(vrp.route_bound(p, good), 0)
        for change in (dict(pi=[[2, 0], [3, 0]]), dict(pi=[[2, 0], [3, 0], [3, 0]]), dict(scale=0), dict(cuts=[[[2, 2], 1]]), dict(cuts=[[[2], -1]]),
                       dict(triples=[[[2, 3], 1]]), dict(triples=[[[2, 3, 4], -1]]), dict(fleet=[]), dict(fleet=[[1, -1, 1]]),
                       dict(fleet=[[1, 0, 0]]), dict(near=[[2, []], [3, []]]), dict(pi=[[2, 0.5], [3, 0], [4, 0]])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                vrp.route_bound(p, good | change)
        p = vrp.read(routing.PRIZE)
        for change in (dict(pi=[[2, 151], [3, 0], [4, 0]]), dict(cuts=[[[2], 1]])):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'prize|optional'):
                vrp.route_bound(p, good | change)

    def test_fewer_neighbours_never_help(self):
        # Two clients close to each other: without memory a route may go back and forth.
        rng = random.Random(1)
        for seed in range(6):
            raw = routing.sample('VRPTW', 6, seed)
            p = vrp.read(raw)
            evidence = prices(rng, p.clients, 500, {})
            worst = []
            for near in (p.clients, []):
                low, high = 0, 10**6
                while low < high:
                    middle = (low + high)//2
                    try:
                        vrp.route_bound(p, evidence | dict(fleet=[[1, middle, 1]], near=[[v, near] for v in p.clients]))
                        high = middle
                    except ValueError:
                        low = middle + 1
                worst.append(low)
            self.assertLessEqual(worst[0], worst[1])
            self.assertLess(worst[1], 10**6)


@unittest.skipUnless(routing.BINARY.exists(), 'oa-tracks is not built')
class Native(unittest.TestCase):
    def test_bounds_hold(self):
        tight = count = 0
        for kind in KINDS:
            for seed in range(4):
                raw = routing.sample(kind, 7, seed)
                best = routing.optimum(raw)
                if best is None:
                    continue
                result = json.loads(routing.run(raw, 'auto', 0.6).stdout)
                with self.subTest(kind=kind, seed=seed):
                    got = vrp.check(raw, result)
                    self.assertEqual(got['bound'], result['bound'])
                    self.assertLessEqual(got['bound'], best)
                    count, tight = count + 1, tight + (got['bound'] >= 0.9*best)
        self.assertGreater(tight, count//2)

    def test_bounds_of_requests_hold(self):
        for seed in range(6):
            raw = requests.scattered(5, 4, 12, seed)
            best = requests.optimum(raw)
            if best is None:
                continue
            result = requests.solve(raw, 0.6, 'auto')
            with self.subTest(seed=seed):
                got = pdptw.check(raw, result)
                self.assertEqual(got['bound'], result['bound'])
                self.assertLessEqual(got['bound'], best)
                self.assertGreater(got['bound'], 0.7*best)


if __name__ == '__main__':
    unittest.main()
