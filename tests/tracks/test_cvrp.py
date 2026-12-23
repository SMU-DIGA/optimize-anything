"""The CVRP checker accepts hand-made optima and valid bounds only, and native runs agree with brute force."""
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from tools.tracks.check.cvrp import check, distance, lagrangian_bound, read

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


if __name__ == '__main__':
    unittest.main()
