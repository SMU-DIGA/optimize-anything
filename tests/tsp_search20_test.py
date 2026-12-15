"""Small exhaustive oracles for the symmetric TSP tour and 1-tree search."""
from itertools import combinations, permutations
from pathlib import Path
from random import Random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools/rsi'))
from tsp20.search20 import _exchange, _one_tree, _three_opt, improve
from tsp20.verify import check


def matrix(n, rng):
    c = [[0]*n for _ in range(n)]
    for i, j in combinations(range(n), 2):
        c[i][j] = c[j][i] = rng.randrange(50)
    return c


def length(cost, route):
    return sum(cost[i][j] for i, j in zip(route, route[1:]+route[:1]))


def brute_tree(c, root, pi):
    """Enumerate every connected set of n-2 nonroot edges and every root pair."""
    rest = sorted(set(range(len(c))) - {root})

    def weight(i, j):
        return c[i][j] + pi[i] + pi[j]

    pair = min(weight(root, i)+weight(root, j) for i, j in combinations(rest, 2))
    costs = []
    for edges in combinations(combinations(rest, 2), len(rest)-1):
        reached = {rest[0]}
        for _ in edges:
            for a, b in edges:
                if a in reached or b in reached:
                    reached.update((a, b))
        if len(reached) == len(rest):
            costs.append(sum(weight(i, j) for i, j in edges))
    return min(costs) + pair - 2*sum(pi)


class Search20(unittest.TestCase):
    def test_prim_agrees_with_all_trees(self):
        rng = Random(45)
        for n in range(3, 7):
            c = matrix(n, rng)
            for root in range(n):
                pi = [rng.randrange(-100, 100) for _ in c]
                value, degrees, _, incident = _one_tree(c, root, pi)
                self.assertEqual(value, brute_tree(c, root, pi))
                self.assertEqual(sum(degrees), 2*n)
                self.assertEqual(degrees[root], 2)
                self.assertEqual(len(set(incident)), 2)
                self.assertNotIn(root, incident)

    def test_tour_and_prices_against_every_cycle(self):
        rng = Random(20)
        for n in range(3, 9):
            for _ in range(5):
                c = matrix(n, rng)
                tour = rng.sample(range(n), n)
                old = tour[:]
                optimum = min(length(c, (0,)+p) for p in permutations(range(1, n)))
                result = improve(c, tour, -1)
                self.assertEqual(tour, old)
                self.assertEqual(sorted(result['tour']), list(range(n)))
                upper = length(c, result['tour'])
                self.assertLessEqual(upper, length(c, old))
                self.assertGreaterEqual(upper, optimum)
                checked, lower = check(c, 'v20', result, (length(c, old), -1))
                self.assertEqual(checked, upper)
                self.assertLessEqual(lower, optimum)
                self.assertGreater(lower, -1)

    def test_moves_strictly_shorten_even_across_the_wrap(self):
        rng = Random(9)
        for n in range(4, 22):
            c = matrix(n, rng)
            pi = [rng.randrange(-30, 30) for _ in c]
            adjusted = [[w+pi[i]+pi[j] for j, w in enumerate(row)] for i, row in enumerate(c)]
            near = [sorted((j for j in range(n) if i != j), key=row.__getitem__)
                    for i, row in enumerate(adjusted)]
            tour = rng.sample(range(n), n)
            for k in range(n):
                order = tour[k:] + tour[:k]
                for move in (_three_opt(c, order, near), _exchange(order, near, adjusted)):
                    if move is not None:
                        self.assertEqual(sorted(move), list(range(n)))
                        self.assertLess(length(c, move), length(c, tour))

    def test_close_cycle_and_retain_existing_proof(self):
        n = 12
        c = [[min(abs(i-j), n-abs(i-j)) for j in range(n)] for i in range(n)]
        start = list(range(1, n, 2)) + list(range(0, n, 2))
        result = improve(c, start, 0)
        self.assertEqual(length(c, result['tour']), n)
        self.assertEqual(result, improve(c, start, 0))
        self.assertEqual(result['tree']['penalties'], [0]*n)
        self.assertEqual(improve(c, result['tour'], n), dict(tour=result['tour'], tree=None))

    def test_reject_invalid_domain(self):
        c = matrix(5, Random(20))
        with self.assertRaises(ValueError):
            improve(c, [0, 1, 2, 3, 3], 0)
        with self.assertRaises(ValueError):
            improve(c, list(range(5)), 999)
        c[1][2] += 1
        with self.assertRaises(ValueError):
            improve(c, list(range(5)), 0)


if __name__ == '__main__':
    unittest.main()
