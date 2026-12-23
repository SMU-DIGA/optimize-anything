"""The TSP checker accepts hand-made optima and valid bounds only, and native runs agree with brute force."""
from itertools import permutations
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from tools.tracks.check.tsp import check, cut_bound, one_tree_bound, read

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get('OA_TRACKS', ROOT/'target/release/oa-tracks'))
SQUARE = b'''NAME: square
TYPE: TSP
DIMENSION: 4
EDGE_WEIGHT_TYPE: EUC_2D
NODE_COORD_SECTION
1 0 0
2 10 10
3 10 0
4 0 10
EOF
'''


def instance(n, kind='EUC_2D', seed=1, extra=''):
    rng = random.Random(seed)
    rows = ''.join(f'{i} {rng.randrange(90)} {rng.randrange(90)}\n' for i in range(1, n + 1))
    return f'TYPE: TSP\nDIMENSION: {n}\nEDGE_WEIGHT_TYPE: {kind}\n{extra}NODE_COORD_SECTION\n{rows}EOF\n'.encode()


def optimum(raw):
    n, d, fixed = read(raw)
    best = None
    for order in permutations(range(1, n)):
        tour = (0, *order)
        edges = {(min(a, b), max(a, b)) for a, b in zip(tour, tour[1:] + tour[:1])}
        if fixed <= edges:
            length = sum(d(a, b) for a, b in edges)
            best = length if best is None else min(best, length)
    return best


def comb(n, rng):
    """A random handle and one or three disjoint teeth that cross its border."""
    while True:
        cities = rng.sample(range(1, n + 1), n)
        handle = cities[:rng.randint(1, n - 1)]
        inner, outer = [c for c in cities if c in handle], [c for c in cities if c not in handle]
        t = rng.choice((1, 3))
        if min(len(inner), len(outer)) >= t:
            teeth = [[inner.pop(), outer.pop()] for _ in range(t)]
            for c in inner + outer:
                if rng.random() < .3:
                    rng.choice(teeth).append(c)
            if all(len(s) < n for s in teeth):
                return [handle, *teeth]


def random_evidence(n, rng, depth=2, size=60):
    """Random prices of random cuts on a random tree of branches."""
    sets, cuts, nodes = [], [], [None]

    def add(s):
        sets.append(s)
        return len(sets) - 1
    for _ in range(4):
        cuts.append([add(rng.sample(range(1, n + 1), rng.randint(1, n - 1)))])
        cuts.append([add(s) for s in comb(n, rng)])

    def fill(at, path):
        if len(path) < depth and rng.random() < .7:
            two = len(nodes)
            nodes.extend((None, None))
            nodes[at] = [add(rng.sample(range(1, n + 1), rng.randint(1, n - 1))), two, two + 1]
            fill(two, path + [False])
            fill(two + 1, path + [True])
        else:
            nodes[at] = dict(pi=[rng.randint(-size//3, size) for _ in range(n)],
                             cuts=[[k, rng.randint(0, size//3)] for k in range(len(cuts)) if rng.random() < .6],
                             branch=[rng.randint(0 if four else -size, size) for four in path])
    fill(0, [])
    return dict(scale=rng.randint(1, 3), sets=sets, cuts=cuts, nodes=nodes)


def slow_leaf(n, d, fixed, evidence, node, path):
    """The bound of a leaf straight from its definition."""
    sets, cuts = [set(s) for s in evidence['sets']], evidence['cuts']
    rows = [(cuts[k], 2 if len(cuts[k]) == 1 else 3*len(cuts[k]) - 2, y) for k, y in node['cuts']]
    rows += [([k], 4 if four else 2, y) for (k, four), y in zip(path, node['branch'])]
    total = 2*sum(node['pi']) + sum(right*y for _, right, y in rows)
    for i in range(n):
        for j in range(i + 1, n):
            c = evidence['scale']*d(i, j) - node['pi'][i] - node['pi'][j]
            c -= sum(y*sum((i + 1 in sets[k]) != (j + 1 in sets[k]) for k in row) for row, _, y in rows)
            total += c if (i, j) in fixed else min(0, c)
    return -(-total//evidence['scale'])


def slow_bound(n, d, fixed, evidence, at=0, path=()):
    node = evidence['nodes'][at]
    if isinstance(node, dict):
        return slow_leaf(n, d, fixed, evidence, node, path)
    k, two, four = node
    return min(slow_bound(n, d, fixed, evidence, two, (*path, (k, False))), slow_bound(n, d, fixed, evidence, four, (*path, (k, True))))


def solve(raw, method, seconds):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'x.tsp'
        path.write_bytes(raw)
        done = subprocess.run([BINARY, 'tsp', path, '--time', str(seconds), '--method', method], capture_output=True, check=True)
    return json.loads(done.stdout)


class Checker(unittest.TestCase):
    def test_square(self):
        self.assertEqual(check(SQUARE, {'solution': [1, 3, 2, 4]})['objective'], 40)
        self.assertEqual(check(SQUARE, {'solution': [1, 2, 3, 4]})['objective'], 48)
        self.assertEqual(check(SQUARE, {})['objective'], None)

    def test_wrong_tours(self):
        for tour in ([1, 2, 3], [1, 2, 3, 3], [0, 1, 2, 3], [1, 2, 3, 5], [1, 2, 3, 4.0], [1, 2, 3, True], 'x'):
            with self.assertRaises(ValueError):
                check(SQUARE, {'solution': tour})

    def test_known_metrics(self):
        # Lengths of the canonical tours 1..n published in the TSPLIB documentation.
        for name, n, length in (('pcb442', 442, 221440), ('gr666', 666, 423710), ('att532', 532, 309636)):
            path = ROOT/f'artifacts/tracks/inputs/tsp/{name}.tsp'
            if path.exists():
                self.assertEqual(check(path.read_bytes(), {'solution': list(range(1, n + 1))})['objective'], length)

    def test_fixed_edge(self):
        raw = SQUARE.replace(b'NODE_COORD', b'FIXED_EDGES_SECTION\n1 2\n-1\nNODE_COORD')
        self.assertEqual(check(raw, {'solution': [1, 2, 3, 4]})['objective'], 48)
        with self.assertRaises(ValueError):
            check(raw, {'solution': [1, 3, 2, 4]})

    def test_any_prices_give_a_valid_bound(self):
        rng = random.Random(5)
        for seed in range(12):
            extra = 'FIXED_EDGES_SECTION\n1 2\n4 2\n-1\n' if seed % 2 else ''
            raw = instance(7, seed=seed, extra=extra)
            n, d, fixed = read(raw)
            best = optimum(raw)
            for _ in range(20):
                evidence = dict(scale=rng.randint(1, 9), special=rng.randint(1, n), pi=[rng.randint(-99, 99) for _ in range(n)])
                self.assertLessEqual(one_tree_bound(n, d, evidence, fixed), best)

    def test_malformed_evidence(self):
        good = dict(scale=1, special=1, pi=[0]*4)
        self.assertEqual(check(SQUARE, {'solution': None, 'evidence': good})['bound'], 40)
        for wrong in (dict(scale=0), dict(special=5), dict(pi=[0]*3), dict(pi=[0, 0, 0, .5]), dict(scale=True)):
            with self.assertRaises(ValueError):
                check(SQUARE, {'solution': None, 'evidence': good | wrong})


    def test_any_prices_of_cuts_give_a_valid_bound(self):
        rng = random.Random(6)
        for seed in range(16):
            extra = 'FIXED_EDGES_SECTION\n1 2\n4 2\n-1\n' if seed % 2 else ''
            raw = instance(7, seed=seed, extra=extra)
            n, d, fixed = read(raw)
            best = optimum(raw)
            for size in (3, 10, 30, 90)*10:
                evidence = random_evidence(n, rng, size=size)
                bound = cut_bound(n, d, evidence, fixed)
                self.assertEqual(bound, slow_bound(n, d, fixed, evidence))
                self.assertLessEqual(bound, best)

    def test_every_tour_satisfies_the_cuts(self):
        rng = random.Random(7)
        for _ in range(2000):
            n = rng.randint(4, 9)
            tour, sets = rng.sample(range(1, n + 1), n), comb(n, rng)
            crossed = sum((tour[i - 1] in s) != (tour[i] in s) for s in sets for i in range(n))
            self.assertGreaterEqual(crossed, 3*len(sets) - 2)

    def test_malformed_cuts(self):
        raw = instance(9)
        leaf = dict(pi=[0]*9, cuts=[[0, 1], [1, 2]], branch=[])
        good = dict(scale=1, sets=[[1, 2], [1, 2, 3], [1, 4], [2, 5], [3, 6], [3, 5], [7, 8]], cuts=[[0], [1, 2, 3, 4]], nodes=[leaf])
        self.assertIsNotNone(check(raw, {'evidence': good})['bound'])
        tree = [[0, 1, 2], leaf | dict(branch=[-1]), leaf | dict(branch=[1])]
        self.assertEqual(check(raw, {'evidence': good | dict(nodes=tree)})['bound_kind'], 'cutting-planes')
        for wrong in (
            dict(scale=0), dict(nodes=[leaf | dict(pi=[0]*8)]), dict(nodes=[leaf | dict(cuts=[[0, -1]])]),
            dict(nodes=[leaf | dict(cuts=[[2, 1]])]), dict(nodes=[leaf | dict(cuts=[[-1, 1]])]), dict(nodes=[leaf | dict(cuts=[[0, .5]])]),
            dict(nodes=[leaf | dict(branch=[1])]), dict(sets=[[]] + good['sets'][1:]), dict(sets=[[1, 1]] + good['sets'][1:]),
            dict(sets=[[1, 10]] + good['sets'][1:]), dict(sets=[list(range(1, 10))] + good['sets'][1:]),
            dict(cuts=[[0], [1, 2, 3]]),        # two teeth
            dict(cuts=[[0], [1, 2, 3, 5]]),     # teeth 2 and 5 share a city
            dict(cuts=[[0], [1, 2, 3, 6]]),     # a tooth outside the handle
            dict(cuts=[[0], [1, 2, 3, 0]]),     # a tooth within the handle
            dict(nodes=[[0, 0, 0]]), dict(nodes=[[0, 1, 1], leaf | dict(branch=[0])]),
            dict(nodes=tree[:2]), dict(nodes=[tree[0], tree[1], leaf | dict(branch=[-1])]),
        ):
            with self.assertRaises(ValueError, msg=str(wrong)):
                check(raw, {'evidence': good | wrong})
        # Prices beyond what the tour allows can only lower the bound, never raise it over the tour.
        with self.assertRaises(ValueError):
            check(SQUARE, {'solution': [1, 3, 2, 4], 'evidence': dict(scale=1, sets=[], cuts=[], nodes=[dict(pi=[9]*4, cuts=[], branch=[])]) | dict(scale=-1)})


@unittest.skipUnless(BINARY.exists(), 'oa-tracks is not built')
class Native(unittest.TestCase):
    def test_brute_force(self):
        for seed, kind in enumerate(('EUC_2D', 'CEIL_2D', 'ATT', 'GEO')):
            for extra in ('', 'FIXED_EDGES_SECTION\n1 5\n3 5\n-1\n'):
                raw = instance(9, kind, seed, extra)
                best = optimum(raw)
                for method in ('eax', 'lin-kernighan', 'or-opt'):
                    verdict = check(raw, solve(raw, method, 0.1))
                    self.assertEqual(verdict['objective'], best)
                    self.assertLessEqual(verdict['bound'], best)

    def test_small_instances_are_proven_optimal(self):
        for n, kind, extra in ((12, 'EUC_2D', ''), (30, 'GEO', ''), (60, 'ATT', ''), (100, 'CEIL_2D', ''), (120, 'EUC_2D', ''),
                               (60, 'EUC_2D', 'FIXED_EDGES_SECTION\n1 2\n2 3\n7 5\n-1\n')):
            raw = instance(n, kind, n, extra)
            result = solve(raw, 'eax', 10)
            verdict = check(raw, result)
            self.assertEqual(verdict['objective'], verdict['bound'])
            self.assertEqual(verdict['bound'], result['bound'])

    def test_tampered_evidence_changes_the_bound_or_fails(self):
        raw = instance(100, seed=3)
        result = solve(raw, 'eax', 5)
        self.assertIn('nodes', result['evidence'])
        rng = random.Random(1)
        leaves = [x for x in result['evidence']['nodes'] if isinstance(x, dict)]
        for _ in range(30):
            leaf = rng.choice(leaves)
            c = rng.randrange(100)
            leaf['pi'][c] += 10**rng.randint(3, 7)
            try:
                self.assertLessEqual(check(raw, result)['bound'], result['bound'])
            except ValueError:
                pass
            leaf['pi'][c] -= 1

    def test_bound_of_a_larger_instance(self):
        raw = instance(150)
        verdict = check(raw, solve(raw, 'eax', 1))
        self.assertGreater(verdict['bound'], 0.995*verdict['objective'])


if __name__ == '__main__':
    unittest.main()
