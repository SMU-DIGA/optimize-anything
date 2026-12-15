"""Small, independently enumerated checks for the TSP branch-and-cut proposals."""
from copy import deepcopy
from importlib.util import find_spec
from itertools import combinations, permutations
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/rsi'))
from tsp20 import search21


def _length(cost, route):
    return sum(cost[i][j] for i, j in zip(route, route[1:]+route[:1]))


def _random_matrix(n, seed):
    random = Random(seed)
    cost = [[random.randrange(1, 10000) for _ in range(n)] for _ in range(n)]
    return [[0 if i == j else cost[min(i, j)][max(i, j)] for j in range(n)]
            for i in range(n)]


class Separation(unittest.TestCase):
    def test_disjoint_cycles_and_connected_fractional_cut(self):
        edges = list(combinations(range(3), 2)) + list(combinations(range(3, 6), 2))
        support = [(a, b, 1.) for a, b in edges]
        self.assertEqual(search21._separate(6, support), [(0, 1, 2)])
        # Mixing two covers from disjoint crossing patterns leaves capacity one.
        cover = [(a, b, .5 if a in (0, 3) and b in (1, 4) else 1.) for a, b in edges]
        cover.extend([(0, 3, .5), (1, 4, .5)])
        self.assertIn((0, 1, 2), search21._separate(6, cover))

    def test_odd_crossing_set(self):
        halves = [(i, j, .5) for i, j in combinations(range(6), 2) if i//3 == j//3]
        matching = [(i, i+3, 1.) for i in range(3)]
        support = halves + matching
        self.assertFalse(search21._separate(6, support))
        self.assertIn(((0, 1, 2), ((0, 3), (1, 4), (2, 5))),
                      list(search21._odd_sets(6, support)))

    def test_already_closed_and_invalid_data(self):
        cost = [[0, 3, 1], [3, 0, 2], [1, 2, 0]]
        tour = [1, 0, 2]
        with patch.object(search21, '_Search', side_effect=AssertionError):
            self.assertEqual(search21.improve(cost, tour, 6), dict(tour=tour, proof=None))
        with self.assertRaises(ValueError):
            search21.improve(cost, [1, 1, 2], 0)
        cost[0][1] += 1
        with self.assertRaises(ValueError):
            search21.improve(cost, tour, 0)


@unittest.skipUnless(find_spec('numpy') and find_spec('highspy'), 'Continuous HiGHS required')
class Enumeration(unittest.TestCase):
    def _replay(self, cost, proof, fixed):
        # Evaluate the exported crossing inequalities literally. The search
        # itself uses only the sparse internal-edge rows and floating duals.
        scale, prices = proof['scale'], proof['prices']
        edges = list(combinations(range(len(cost)), 2))
        remainder = {(i, j): scale*cost[i][j] - prices[i] - prices[j] for i, j in edges}
        constant = 2*sum(prices)
        for side, special, price in proof['blossoms'] + [[s, [], p] for s, p in proof['cuts']]:
            self.assertGreater(price, 0)
            crossing = {(i, j) for i, j in edges if (i in side) != (j in side)}
            self.assertTrue(crossing)
            odd = set(map(tuple, special))
            if special:
                self.assertEqual(len(special), len(odd))
                self.assertEqual(len(odd) % 2, 1)
                self.assertTrue(odd <= crossing)
            constant += (1-len(odd) if odd else 2)*price
            for edge in crossing:
                remainder[edge] += price if edge in odd else -price
        value = constant + sum(fixed[e]*r if e in fixed else min(0, r) for e, r in remainder.items())
        bound = -(-value // scale)
        if proof['split']:
            a, b, left, right = proof['split']
            self.assertIn((a, b), remainder)
            self.assertNotIn((a, b), fixed)
            children = [self._replay(cost, child, fixed | {(a, b): v})
                        for v, child in enumerate((left, right))]
            bound = max(bound, min(children))
        return bound

    def _case(self, cost, closed=True):
        vertices = list(range(len(cost)))
        original = deepcopy(cost)
        optimum = min(_length(cost, (0, *route)) for route in permutations(vertices[1:]))
        result = search21.improve(cost, vertices.copy(), 0)
        self.assertEqual(cost, original)
        self.assertEqual(sorted(result['tour']), vertices)
        self.assertLessEqual(_length(cost, result['tour']), _length(cost, vertices))
        bound = self._replay(cost, result['proof'], {})
        self.assertLessEqual(bound, optimum)
        if closed:
            self.assertEqual(bound, optimum)
            self.assertEqual(_length(cost, result['tour']), optimum)
        return result

    def test_subtour_certificate(self):
        self._case([[0 if i == j else 1 if i//3 == j//3 else 25 for i in range(6)]
                    for j in range(6)])

    def test_parity_certificate(self):
        cost = [[0 if i == j else 1 if abs(i-j) == 3 else 2 if i//3 == j//3 else 30
                 for j in range(6)] for i in range(6)]
        self.assertTrue(self._case(cost)['proof']['blossoms'])

    def test_branch_and_truncation(self):
        cost = _random_matrix(8, 29)
        result = self._case(cost)
        self.assertTrue(result['proof']['split'])
        self.assertEqual(result, search21.improve(cost, list(range(8)), 0))
        with patch.object(search21, 'MAX_NODES', 1):
            self.assertIsNone(self._case(cost, closed=False)['proof']['split'])

    def test_small_exhaustive(self):
        for n in range(3, 9):
            for seed in (3, 11, 99):
                with self.subTest(n=n, seed=seed):
                    self._case(_random_matrix(n, seed))


if __name__ == '__main__':
    unittest.main()
