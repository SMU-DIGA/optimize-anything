"""The TSP checker accepts hand-made optima and valid bounds only, and native runs agree with brute force."""
from itertools import permutations
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from tools.tracks.check.tsp import check, one_tree_bound, read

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

    def test_bound_of_a_larger_instance(self):
        raw = instance(150)
        verdict = check(raw, solve(raw, 'eax', 1))
        self.assertGreater(verdict['bound'], 0.97*verdict['objective'])


if __name__ == '__main__':
    unittest.main()
