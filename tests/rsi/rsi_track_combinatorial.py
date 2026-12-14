"""Offline tests for the experimental combinatorial methods and verifiers."""
from collections import Counter
from fractions import Fraction as F
import gzip
from hashlib import sha256
from itertools import permutations, product
import json
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
import track_combinatorial as track


def problem(body):
    return dict(kind='combinatorial', model=dict(body, name='generated'))


def digest(model):
    return sha256(json.dumps(model, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class Methods(unittest.TestCase):
    def exact(self, model, optimum):
        before = digest(model)
        witness = json.loads(json.dumps(track.solve(model)))
        self.assertEqual(digest(model), before)
        with patch.object(track, 'solve', side_effect=AssertionError('Solver ran during verification')):
            checked = track.verify(model, witness)
        self.assertEqual(checked, dict(objective=str(optimum), bound=str(optimum)))
        with self.assertRaises(ValueError):
            track.verify(model, dict(witness, objective=str(optimum)))
        return witness

    def test_repository_models(self):
        for name, optimum in [('knapsack', 16), ('assignment', 9), ('tsp', 80)]:
            data = json.loads((ROOT / 'examples' / f'{name}.json').read_text())
            self.exact(data, optimum)

    def test_knapsack_against_enumeration(self):
        rng = Random(1129)
        for n in range(1, 10):
            weights = [F(rng.randrange(10), rng.randint(1, 4)) for _ in range(n)]
            values = [F(rng.randint(-3, 19), rng.randint(1, 5)) for _ in range(n)]
            cap = sum(weights) / 2
            expected = max(sum(v*b for v, b in zip(values, bits))
                           for bits in product([0, 1], repeat=n)
                           if sum(w*b for w, b in zip(weights, bits)) <= cap)
            self.exact(problem(track._items(weights, values, cap)), expected)

    def test_knapsack_boundary_and_corruption(self):
        model = problem(track._items(['0', '0', '1/2', '1'], ['3/2', '-1', '2', '10'], '.75'))
        self.exact(model, '7/2')
        for bad in [[0, 0], [True], [3], [], [-1], [0, 2, 1], [10]]:
            with self.assertRaises(ValueError):
                track.verify(model, {'selected': bad})
        for weights in [[1, 1000000], ['1/0'], ['-1'], ['NaN'], ['1e-4'], [1]*513]:
            with self.assertRaises(ValueError):
                track.solve(problem(track._items(weights, [1]*len(weights), 1000000)))

    def test_rectangular_assignment_against_permutations(self):
        rng = Random(8081)
        for n, m in [(1, 3), (3, 3), (4, 6), (5, 7)]:
            costs = [[F(rng.randint(-7, 9), rng.randint(1, 7)) for _ in range(m)] for _ in range(n)]
            expected = min(sum(costs[i][j] for i, j in enumerate(match))
                           for match in permutations(range(m), n))
            model = problem(track._matrix(costs, False))
            self.exact(model, expected)
        self.assertIsNone(track.solve(problem(track._matrix([[4], [3]], False))))

    def test_assignment_dual_and_witness_corruption(self):
        model = problem(track._matrix([[0, 9]], False))
        # Matching column 1 costs 9. A positive column potential could falsely
        # certify this suboptimal solution even with all reduced costs >= 0.
        with self.assertRaises(ValueError):
            track.verify(model, dict(jobs=[1], row_dual=['0'], col_dual=['0', '9']))
        model = problem(track._matrix([[2, 8], [6, 1]], False))
        witness = self.exact(model, 3)
        for bad in [dict(jobs=[0, 0]), dict(jobs=[0, 2]), dict(jobs=[1, 0]),
                    dict(row_dual=['900', '1']), dict(col_dual=[])]:
            with self.assertRaises(ValueError):
                track.verify(model, {**witness, **bad})

    def test_directed_tour_against_enumeration(self):
        rng = Random(441)
        for n in range(2, 8):
            costs = [[F(rng.randint(-7, 21), 3) for _ in range(n)] for _ in range(n)]
            expected = min(sum(costs[i][j] for i, j in zip((0, *visits), (*visits, 0)))
                           for visits in permutations(range(1, n)))
            self.exact(problem(track._matrix(costs, True)), expected)
        model = problem(track._matrix([[0, 2, 5], [5, 0, 2], [2, 5, 0]], True))
        for bad in [[0, 2, 1], [0, 0, 2], [0, 1], [0, 1, 2, 0]]:
            with self.assertRaises(ValueError):
                track.verify(model, {'tour': bad})

    def test_large_tour_bound_and_budget(self):
        # The n arcs of cost -1/3 make a Hamiltonian cycle. The other arcs
        # cost more, so the assignment relaxation is exact for this example.
        n = track.EXACT_CITIES + 1
        cycle = [['-1/3' if j == (i+1) % n else '90' for j in range(n)] for i in range(n)]
        model = problem(track._matrix(cycle, True))
        with patch.object(track, '_held_karp', side_effect=AssertionError):
            witness = self.exact(model, F(-n, 3))
        for bad in [dict(tour=[0]*n), dict(row_dual=['3']*n), dict(col_dual=['1']*n)]:
            with self.assertRaises(ValueError):
                track.verify(model, {**witness, **bad})
        for n, tsp in [(track.MAX_CITIES+1, True), (track.MAX_ASSIGN+1, False)]:
            with self.assertRaises(ValueError):
                track.solve(problem(track._matrix([[0]*n]*n, tsp)))

    def test_every_fixture_and_split(self):
        rows = track.cases()
        self.assertEqual(len({r['name'] for r in rows}), len(rows))
        self.assertEqual(len({digest(r['model']) for r in rows}), len(rows))
        # Pin the converted OR-Tools numeric inputs independently of the raw
        # source file hashes so this check works on a fresh offline checkout.
        hashes = {'knapsack': 'a93064889fd9631d3e50c2ec457f5dd906a111175fe718d024dd4822c1cc94b9',
                  'assignment': 'd874b889efe1663b70aa8c98beb3e5f3b7907f935e4a4204c7f65cc7504f83de',
                  'tsp': '47fb467a37c141de3e8c824f530ee6795b69f3f632266c6fea57c88044bf4bec'}
        counts = Counter()
        for row in rows:
            m = row['model']
            counts[row['split'], track.algorithm(m)] += 1
            if row['name'].startswith('ortools-'):
                self.assertEqual(digest(m), hashes.pop(row['family']))
                self.assertEqual(row['source'], track.PUBLIC[row['family']][0])
            result = track.verify(m, track.solve(m))
            if 'reference' in row:
                self.assertEqual(row['reference'], result['objective'])
            if row['family'] == 'tsp' and len(m['model']['cities']) > track.EXACT_CITIES:
                self.assertLessEqual(F(result['bound']), F(result['objective']))
            else:
                self.assertEqual(result['bound'], result['objective'])
        self.assertFalse(hashes)
        self.assertEqual(len(counts), 8)
        self.assertGreaterEqual(min(counts.values()), 2)

    def test_pinned_conversions_are_fail_closed(self):
        tsp = (b'NAME: toy\nTYPE: TSP\nCOMMENT: test\nDIMENSION: 3\nEDGE_WEIGHT_TYPE: EXPLICIT\n'
               b'EDGE_WEIGHT_FORMAT: LOWER_DIAG_ROW\nEDGE_WEIGHT_SECTION\n0 2 0 3 4 0\nEOF\n')
        assignment = b'2\n2 8 6 1\n'
        raw = gzip.compress(tsp)
        sources = (('toy', 'train', '9', 'https://example.org/toy.tsp.gz', sha256(raw).hexdigest()),
                   ('matrix', 'holdout', '3', 'https://example.org/matrix.txt', sha256(assignment).hexdigest()))
        with TemporaryDirectory() as tmp, patch.object(track, 'LIBRARY', sources):
            (Path(tmp) / 'toy.tsp.gz').write_bytes(raw)
            file = Path(tmp) / 'matrix.txt'
            file.write_bytes(assignment)
            for row in track.library_cases(tmp):
                self.exact(row['model'], row['reference'])
            file.write_bytes(b'2\n1 2 3 4\n')
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                track.library_cases(tmp)
        for bad in [tsp.replace(b'0 2', b'1 2'), tsp.replace(b'EOF', b'0 EOF'),
                    tsp.replace(b'EXPLICIT', b'EUC_2D'), tsp.replace(b'LOWER_DIAG_ROW', b'UPPER_ROW')]:
            with self.assertRaises(ValueError):
                track._tsplib(bad, 'toy')
        with self.assertRaises(ValueError):
            track._orlib(b'2 1 2 3')


if __name__ == '__main__':
    unittest.main()
