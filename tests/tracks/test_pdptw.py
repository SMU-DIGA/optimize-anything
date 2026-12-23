"""The PDPTW checker accepts hand-made optima only, and native runs agree with brute force."""
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from tools.tracks.check.pdptw import check, distance, read

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get('OA_TRACKS', ROOT/'target/release/oa-tracks'))


def instance(points, requests, vehicles, capacity, horizon, depot=1):
    """`requests` are (pickup, delivery, demand, window of the pickup, window of the delivery, service)."""
    rows = {depot: (0, 0, horizon, 0, 0, 0)}
    for a, b, q, first, second, service in requests:
        rows[a] = (q, *first, service, 0, b)
        rows[b] = (-q, *second, service, a, 0)
    return (f'NAME: x\nTYPE: PDPTW\nDIMENSION: {len(points)}\nVEHICLES: {vehicles}\nCAPACITY: {capacity}\nEDGE_WEIGHT_TYPE: EUC_2D\n'
            + 'NODE_COORD_SECTION\n' + ''.join(f'{i} {x} {y}\n' for i, (x, y) in enumerate(points, 1))
            + 'PICKUP_AND_DELIVERY_SECTION\n' + ''.join(f'{v} {" ".join(map(str, rows[v]))}\n' for v in sorted(rows))
            + f'DEPOT_SECTION\n{depot}\n-1\nEOF\n').encode()


# On a line with the depot, node 3, in the middle: one request to the right, one to the left, one unit of service.
LINE = dict(points=[(10, 0), (20, 0), (0, 0), (-10, 0), (-20, 0)], depot=3, vehicles=2, capacity=5, horizon=100,
            requests=[(1, 2, 4, (0, 15), (0, 40), 1), (5, 4, 2, (20, 70), (0, 90), 1)])


def line(**changes):
    return instance(**LINE | changes)


def scattered(requests, vehicles, capacity, seed):
    """Every request can be served alone, so with enough vehicles there is a solution."""
    rng = random.Random(seed)
    points = [(rng.randrange(50), rng.randrange(50)) for _ in range(2*requests + 1)]
    table = []
    for r in range(requests):
        a, b = 2*r + 2, 2*r + 3
        start = distance(points[0], points[a - 1])//1000 + 1 + rng.randrange(80)
        end = start + 60 + 2 + distance(points[a - 1], points[b - 1])//1000 + 1 + rng.randrange(40)
        table.append((a, b, rng.randint(1, 9), (max(0, start - rng.randrange(50)), start + rng.randrange(60)), (end - rng.randrange(100), end), 2))
    return instance(points, table, vehicles, capacity, 500)


def optimum(raw):
    """Least cost, by depth-first search over all routes of every set of requests and a partition of the sets."""
    vehicles, capacity, depot, points, rows = read(raw)
    pickups = sorted(v for v in rows if rows[v][0] > 0)
    bit = {v: 1 << i for i, v in enumerate(pickups)}
    tour = {}

    def extend(last, time, load, cost, begun, done):
        if begun == done and begun:
            back = distance(points[last], points[depot])
            if time + back <= rows[depot][2]:
                tour[done] = min(tour.get(done, cost + back), cost + back)
        for v in pickups:
            for w, ready in ((v, not begun & bit[v]), (rows[v][4], begun & ~done & bit[v])):
                q, early, late, service, _ = rows[w]
                leg = distance(points[last], points[w])
                start = max(early, time + leg)
                if ready and start <= late and load + q <= capacity:
                    extend(w, start + service, load + q, cost + leg, begun | bit[v], done if w == v else done | bit[v])
    extend(depot, rows[depot][1], 0, 0, 0, 0)
    best = {(0, 0): 0}
    for s in range(1, 1 << len(pickups)):
        for k in range(1, vehicles + 1):
            options = [best[s & ~part, k - 1] + cost for part, cost in tour.items() if part & ~s == 0 and (s & ~part, k - 1) in best]
            if options:
                best[s, k] = min(options)
    return min((c for (s, _), c in best.items() if s == (1 << len(pickups)) - 1), default=None)


def solve(raw, seconds, method):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'x.vrp'
        path.write_bytes(raw)
        done = subprocess.run([BINARY, 'pdptw', path, '--time', str(seconds), '--method', method], capture_output=True)
    return json.loads(done.stdout) if done.returncode == 0 else done.stderr.decode()


class Checker(unittest.TestCase):
    def test_line(self):
        self.assertEqual(check(line(), {'solution': [[1, 2, 5, 4]]})['objective'], 80_000)
        self.assertEqual(check(line(), {'solution': [[1, 2], [], [5, 4]]})['objective'], 80_000)
        self.assertEqual(optimum(line()), 80_000)
        self.assertIsNone(check(line(), {'solution': None})['objective'])

    def rejects(self, raw, solution, reason):
        with self.assertRaisesRegex(ValueError, reason):
            check(raw, {'solution': solution})

    def test_every_constraint(self):
        good = [[1, 2, 5, 4]]
        for routes in ([[1, 2]], [[1, 2, 5, 4, 4]], [[1, 2, 5, 3, 4]], [[1, 2, 5, 6]], [[1, 2, 5, 4.0]], [[1, 2, 5, True]]):
            self.rejects(line(), routes, 'every customer once')
        for routes in ([1, 2, 5, 4], 'x'):
            self.rejects(line(), routes, 'list of routes')
        self.rejects(line(), [[2, 1, 5, 4]], 'before its pickup')
        self.rejects(line(), [[1, 4], [5, 2]], 'before its pickup')
        self.rejects(line(vehicles=1), [[1, 2], [5, 4]], 'More routes')
        self.rejects(line(capacity=3), good, 'load')
        self.rejects(line(capacity=5, points=[(1, 0), (20, 0), (0, 0), (-10, 0), (2, 0)]), [[1, 5, 2, 4]], 'load')
        self.rejects(line(horizon=83), good, 'depot closes')
        self.assertEqual(check(line(horizon=84), {'solution': good})['objective'], 80_000)

    def test_windows(self):
        first, second = LINE['requests']
        # Node 5 is reached at 62: out at 10 and 20 with a unit of service each, then 40 to the left.
        for late, fine in ((62, True), (61, False)):
            raw = line(requests=[first, (5, 4, 2, (20, late), (0, 90), 1)])
            if fine:
                self.assertEqual(check(raw, {'solution': [[1, 2, 5, 4]]})['objective'], 80_000)
            else:
                self.rejects(raw, [[1, 2, 5, 4]], 'after its window')
        # Waiting until 70 leads to node 4 at 81.
        self.rejects(line(requests=[first, (5, 4, 2, (70, 70), (0, 80), 1)]), [[1, 2, 5, 4]], 'after its window')
        check(line(requests=[first, (5, 4, 2, (70, 70), (0, 81), 1)]), {'solution': [[1, 2, 5, 4]]})

    def test_rounding(self):
        self.assertEqual([distance((0, 0), p) for p in ((1, 1), (1, 2), (3, 4), (10**6, 1))], [1414, 2236, 5000, 10**9])

    def test_inconsistent_input(self):
        raw = line()
        for old, new in ((b'1 4 0 15 1 0 2', b'1 4 0 15 1 0 4'), (b'2 -4', b'2 -3'), (b'TYPE: PDPTW', b'TYPE: CVRP'),
                         (b'3 0 0 100 0 0 0', b'3 0 0 100 1 0 0'), (b'\n-1\n', b'\n1\n-1\n')):
            self.assertIn(old, raw)
            with self.assertRaises(ValueError):
                check(raw.replace(old, new), {'solution': [[1, 2, 5, 4]]})


@unittest.skipUnless(BINARY.exists(), 'oa-tracks is not built')
class Native(unittest.TestCase):
    def test_brute_force(self):
        limited = 0
        for seed in range(8):
            free = optimum(scattered(6, 6, 12, seed))
            for vehicles in (6, 3, 2):
                raw = scattered(6, vehicles, 12, seed)
                best = optimum(raw)
                limited += best is not None and best > free
                for method in ('auto', 'sisr'):
                    answer = solve(raw, 0.2, method)
                    if best is None:
                        self.assertIn('No feasible routes', answer)
                    else:
                        self.assertEqual(check(raw, answer)['objective'], best)
        self.assertGreater(limited, 0)

    def test_line(self):
        self.assertEqual(check(line(), solve(line(), 0.2, 'auto'))['objective'], 80_000)


if __name__ == '__main__':
    unittest.main()
