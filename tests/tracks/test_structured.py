"""Native methods for set covering, knapsacks, assignment and warehouses, against brute force."""
from fractions import Fraction as F
from itertools import product
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import time
import unittest

from tools.tracks.check import mip

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get('OA_TRACKS', ROOT/'target/release/oa-tracks'))


def write(rows, cost, shares=()):
    """MPS bytes of min cost x over [0, 1] with rows (kind, {column: value}, side). `shares` are continuous."""
    text = ['NAME T', 'ROWS', ' N C', *(f' {k} r{i}' for i, (k, _, _) in enumerate(rows)), 'COLUMNS']
    for j, c in enumerate(cost):
        whole = j not in shares
        text += [f" M{j} 'MARKER' 'INTORG'"]*whole + [f' x{j} C {c}']
        text += [f' x{j} r{i} {row[j]}' for i, (_, row, _) in enumerate(rows) if row.get(j)]
        text += [f" N{j} 'MARKER' 'INTEND'"]*whole
    text += ['RHS', *(f' R r{i} {b}' for i, (_, _, b) in enumerate(rows)), 'BOUNDS']
    return '\n'.join([*text, *(f' UP b x{j} 1' for j in range(len(cost))), 'ENDATA', '']).encode()


def solve(raw, method='structured', seconds=0.5, seed=1, more=()):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'x.mps'
        path.write_bytes(raw)
        return subprocess.run([str(BINARY), 'mip', str(path), '--time', str(seconds), '--seed', str(seed),
                               '--method', method, *more], capture_output=True, timeout=seconds + 10)


def shuffled(rng, rows, cost, shares=()):
    """The same model with rows and columns in random order."""
    order = rng.sample(range(len(cost)), len(cost))
    place = {j: k for k, j in enumerate(order)}
    rows = [(k, {place[j]: v for j, v in row.items()}, b) for k, row, b in rng.sample(rows, len(rows))]
    return rows, [cost[j] for j in order], {place[j] for j in shares}


def cover(rng):
    m, n = rng.randint(1, 8), rng.randint(2, 9)
    top = rng.choice([1, 9])
    rows = [('G', {j: 1 for j in rng.sample(range(n), rng.randint(1, n))}, 1) for _ in range(m)]
    return rows, [rng.randint(1 if rng.random() < 0.9 else -2, top) for _ in range(n)]


def knapsack(rng):
    m, n = rng.randint(1, 4), rng.randint(2, 9)
    rows = []
    for _ in range(m):
        weights = {j: F(rng.randint(0, 30), rng.choice([1, 1, 10])) for j in range(n)}
        weights = {j: float(w) for j, w in weights.items()}
        rows.append(('L', weights, round(sum(weights.values())*rng.choice([0, 0.3, 0.6]), 1)))
    return rows, [-rng.randint(-1, 20) for _ in range(n)]


def assignment(rng):
    agents, jobs = rng.randint(1, 3), rng.randint(1, 5)
    at = {k: j for j, k in enumerate((a, b) for a in range(agents) for b in range(jobs))}
    rows = [('E', {at[a, b]: 1 for a in range(agents)}, 1) for b in range(jobs)]
    rows += [('L', {at[a, b]: rng.randint(0 if b else 1, 9) for b in range(jobs)}, rng.randint(4, 20)) for a in range(agents)]
    sign = rng.choice([1, -1])
    return rows, [sign*rng.randint(1, 20) for _ in at]


def warehouses(rng):
    sites, people = rng.randint(1, 4), rng.randint(1, 5)
    demand = [rng.randint(0 if rng.random() < 0.2 else 1, 9) for _ in range(people)]
    size = [rng.randint(3, 20) for _ in range(sites)]
    if rng.random() < 0.3 and sum(demand) >= sites:
        # All sites together are just large enough.
        cuts = sorted(rng.sample(range(1, sum(demand)), sites - 1))
        size = [b - a for a, b in zip([0, *cuts], [*cuts, sum(demand)])]
    at = lambda i, j: sites + j*sites + i  # noqa: E731
    rows = [('E', {at(i, j): 1 for i in range(sites)}, 1) for j in range(people)]
    rows += [('L', {i: -size[i], **{at(i, j): demand[j] for j in range(people)}}, 0) for i in range(sites)]
    cost = [rng.randint(0, 40) for _ in range(sites)] + [rng.randint(0, 300)/10 for _ in range(sites*people)]
    return rows, cost, set(range(sites, len(cost)))


def binary_optimum(rows, cost):
    best = None
    rows = [(k, [(j, F(str(v))) for j, v in row.items()], F(str(b))) for k, row, b in rows]
    for x in product((0, 1), repeat=len(cost)):
        value = sum(c for c, v in zip(cost, x) if v)
        if best is not None and value >= best:
            continue
        sides = ((k, sum(v for j, v in row if x[j]), b) for k, row, b in rows)
        if all(a <= b if k == 'L' else a >= b if k == 'G' else a == b for k, a, b in sides):
            best = value
    return best


def flow_optimum(rows, cost, shares):
    """Opening decisions by enumeration and shipping by cycles of augmenting paths, all exact."""
    sites = [j for j in range(len(cost)) if j not in shares]
    size = {j: -row[j] for k, row, _ in rows if k == 'L' for j in sites if j in row}
    site = {j: next(s for s in sites if s in row) for k, row, _ in rows if k == 'L' for j in row if j in shares}
    demand = {j: v for k, row, _ in rows if k == 'L' for j, v in row.items() if j in shares}
    people = [list(row) for k, row, _ in rows if k == 'E']
    best = None
    for pick in product((0, 1), repeat=len(sites)):
        on = [s for s, v in zip(sites, pick) if v]
        total = sum(F(cost[s]) for s in on)
        edges, need = [], 0
        nodes = {'s': 0, 't': 1}
        for p, columns in enumerate(people):
            d = demand[columns[0]]
            if not d:
                total += min(F(str(cost[j])) for j in columns)
                continue
            need += d
            edges.append(('s', ('p', p), d, F(0)))
            edges += [(('p', p), site[j], d, F(str(cost[j]))/d) for j in columns if site[j] in on]
        edges += [(s, 't', size[s], F(0)) for s in on]
        for a, b, _, _ in edges:
            nodes.setdefault(a, len(nodes))
            nodes.setdefault(b, len(nodes))
        arcs = []
        for a, b, cap, c in edges:
            arcs += [[nodes[a], nodes[b], cap, c], [nodes[b], nodes[a], 0, -c]]
        sent = 0
        while sent < need:
            dist, last = {0: F(0)}, {}
            for _ in nodes:
                for e, (a, b, cap, c) in enumerate(arcs):
                    if cap and a in dist and (b not in dist or dist[a] + c < dist[b]):
                        dist[b], last[b] = dist[a] + c, e
            if 1 not in dist:
                break
            path, at = [], 1
            while at:
                path.append(last[at])
                at = arcs[last[at]][0]
            step = min(arcs[e][2] for e in path)
            for e in path:
                arcs[e][2] -= step
                arcs[e ^ 1][2] += step
            sent += step
            total += step*dist[1]
        if sent == need and (best is None or total < best):
            best = total
    return best


@unittest.skipUnless(BINARY.exists(), 'oa-tracks is not built')
class Structured(unittest.TestCase):
    def agree(self, make, method, optimum, rounds=25):
        rng = random.Random(7)
        for k in range(rounds):
            model = shuffled(rng, *make(rng))
            rows, cost, shares = model
            raw = write(rows, cost, shares)
            best = optimum(rows, cost, shares)
            done = solve(raw, 'structured' if k % 2 else method, 0.2, k)
            with self.subTest(method=method, k=k):
                if done.returncode:
                    self.assertIsNone(best, done.stderr)
                    continue
                result = json.loads(done.stdout)
                self.assertEqual(result['method'], method)
                verdict = mip.check(raw, result)
                if best is None:
                    self.assertIsNone(verdict['objective'])
                    continue
                self.assertTrue(verdict['exact_feasible'])
                self.assertEqual(verdict['objective'], best)
                self.assertLessEqual(verdict['bound'], verdict['objective'])
                self.assertLessEqual(F(result['bound']), verdict['bound'])
                # Small models get a certificate for the optimum itself.
                self.assertEqual(verdict['bound'], best)
                self.refuse_more(raw, result, best)

    def refuse_more(self, raw, result, best):
        """The same tree does not prove a bound above the optimum, and it needs its lemmas."""
        tree = result['evidence'].get('tree')
        if tree is None:
            return
        m = mip.model(raw)
        for change in ({'target': tree['target'] + 2*tree['scale'] + abs(tree['target'])//10**6}, {'proof': tree['proof'][4:]}):
            try:
                bound = mip.tree.bound(m, {**tree, **change})
            except (ValueError, IndexError):
                continue
            self.assertLessEqual(float(bound), float(best) + 1e-6)

    def test_solving_without_a_proof_ends_early(self):
        """The plan is as good on small models, there is no search for a proof of the optimum, and the run does not wait for the limit."""
        rng = random.Random(8)
        for make, method in ((cover, 'set-cover'), (knapsack, 'mkp'), (assignment, 'gap'), (warehouses, 'facility')):
            for k in range(6):
                rows, cost, shares = shuffled(rng, *make(rng))
                raw = write(rows, cost, shares)
                full = solve(raw, method, 0.3, k)
                begun = time.monotonic()
                quick = solve(raw, method, 40, k, ('--bound', 'no', '--until', 'quiet'))
                with self.subTest(method=method, k=k):
                    self.assertEqual(quick.returncode, full.returncode, quick.stderr)
                    if quick.returncode:
                        continue
                    a, b = json.loads(full.stdout), json.loads(quick.stdout)
                    if a['objective'] is None:
                        continue
                    self.assertLess(time.monotonic() - begun, 30)
                    self.assertFalse(b['stats'].get('proof_nodes'))
                    self.assertAlmostEqual(a['objective'], b['objective'], 6)
                    self.assertTrue(mip.check(raw, b)['exact_feasible'])

    def test_cover(self):
        self.agree(cover, 'set-cover', lambda r, c, _: binary_optimum(r, c))

    def test_knapsack(self):
        self.agree(knapsack, 'mkp', lambda r, c, _: binary_optimum(r, c))

    def test_assignment(self):
        self.agree(assignment, 'gap', lambda r, c, _: binary_optimum(r, c), 15)

    def test_warehouses(self):
        self.agree(warehouses, 'facility', flow_optimum, 100)

    def test_bounds_climb_after_the_search(self):
        """A quiet run raises its bound step by step in a small part of the time. The bound never passes the optimum."""
        rng = random.Random(41)
        for make, method in ((cover, 'set-cover'), (knapsack, 'mkp'), (assignment, 'gap')):
            climbed = met = 0
            for k in range(40):
                rows, cost, shares = shuffled(rng, *make(rng))
                raw, best = write(rows, cost, shares), binary_optimum(rows, cost)
                done = solve(raw, method, 5, k, ('--bound', 'no', '--until', 'quiet'))
                with self.subTest(method=method, k=k):
                    if best is None or done.returncode:
                        self.assertIsNone(best, done.stderr)
                        continue
                    result = json.loads(done.stdout)
                    verdict = mip.check(raw, result)
                    self.assertEqual(verdict['objective'], best)
                    self.assertLessEqual(verdict['bound'], best)
                    self.assertLessEqual(F(result['bound']), verdict['bound'])
                    self.refuse_more(raw, result, best)
                    climb = result['stats'].get('climb') or {'from': 0, 'to': 0}
                    self.assertGreaterEqual(climb['to'], climb['from'])
                    climbed += climb['to'] > climb['from']
                    met += verdict['bound'] == best
            with self.subTest(method=method):
                self.assertGreater(met, 30)
                self.assertGreater(climbed, 0)

    def test_free_bound_of_warehouses(self):
        """Without a search for a proof the bound still holds, and it halves the gap of the relaxation even with few sites."""
        rng = random.Random(31)
        gaps, relaxed = [], []
        for k in range(120):
            rows, cost, shares = warehouses(rng)
            if k % 3 == 0:
                # Sites and shares that pay for themselves.
                cost = [c - rng.randint(0, 15) for c in cost]
            rows, cost, shares = shuffled(rng, rows, cost, shares)
            raw, best = write(rows, cost, shares), flow_optimum(rows, cost, shares)
            done = solve(raw, 'facility', 0.1, k, ('--bound', 'no'))
            if best is None or done.returncode:
                self.assertIsNone(best, done.stderr)
                continue
            result = json.loads(done.stdout)
            with self.subTest(k=k):
                verdict = mip.check(raw, result)
                self.assertEqual(verdict['objective'], best)
                self.assertLessEqual(verdict['bound'], best)
                self.assertLessEqual(F(result['bound']), verdict['bound'])
                self.refuse_more(raw, result, best)
                if best > 0:
                    gaps.append(1 - verdict['bound']/best)
                    weak = mip.check(raw, {**result, 'bound': None, 'evidence': {'row_prices': result['evidence']['row_prices']}})
                    relaxed.append(1 - weak['bound']/best)
        self.assertGreater(len(gaps), 60)
        self.assertLess(float(sum(gaps)/sum(relaxed)), .6)

    def test_split_demand_stays_exact(self):
        # Three customers of 7 units share two sites of 11, so one share is a multiple of 1/7.
        rows = [('E', {2 + 2*j + i: 1 for i in range(2)}, 1) for j in range(3)]
        rows += [('L', {i: -11, **{2 + 2*j + i: 7 for j in range(3)}}, 0) for i in range(2)]
        raw = write(rows, [5, 5, 1, 2, 1, 2, 1, 2], set(range(2, 8)))
        verdict = mip.check(raw, json.loads(solve(raw).stdout))
        self.assertTrue(verdict['exact_feasible'])
        self.assertEqual(verdict['objective'], 10 + 3 + F(10, 7))
        self.assertEqual(verdict['bound'], verdict['objective'])

    def test_full_sites_stay_exact(self):
        # No open site has room, so nothing can absorb rounding.
        rows = [('E', {2 + 2*j + i: 1 for i in range(2)}, 1) for j in range(3)]
        rows += [('L', {i: -q, **{2 + 2*j + i: 7 for j in range(3)}}, 0) for i, q in enumerate((10, 11))]
        raw = write(rows, [5, 5, 1, 2, 1, 2, 1, 2], set(range(2, 8)))
        verdict = mip.check(raw, json.loads(solve(raw).stdout))
        self.assertTrue(verdict['exact_feasible'])
        self.assertEqual(verdict['bound'], verdict['objective'])

    def test_other_models_are_refused_with_a_reason(self):
        for rows, cost in (([('G', {0: 1, 1: 2}, 1)], [1, 1]), ([('L', {0: 1, 1: -1}, 1)], [-1, 1]),
                           ([('E', {0: 1, 1: 1}, 1), ('G', {0: 1}, 0)], [1, 1])):
            done = solve(write(rows, cost))
            self.assertEqual(done.returncode, 2)
            for name in (b'not set-cover', b'not mkp', b'not gap', b'not facility'):
                self.assertIn(name, done.stderr)
        self.assertIn(b'not mkp', solve(write([('G', {0: 1}, 1)], [1]), 'mkp').stderr)


if __name__ == '__main__':
    unittest.main()
