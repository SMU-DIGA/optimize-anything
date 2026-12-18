"""Exact reduction and lifting checks for continuous equality systems."""
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
from random import Random
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import check, equitable60, search56
from milp import verify


def model(cost, equations):
    n = len(cost)
    return dict(cost=list(map(F, cost)), lower=[F(0)]*n, upper=[None]*n,
                integer=[False]*n, offset=F(-1, 7), names=list(map(str, range(n))),
                rows=[(F(b), {j: F(a) for j, a in row.items()}, F(b)) for b, row in equations])


def weighted(seed):
    # Two a columns and three b columns. Each b has its own first equation,
    # each a its own second. Neither group consists of identical columns.
    rng = Random(seed)
    order = rng.sample(range(5), 5)
    a, b = order[:2], order[2:]
    equations = [(F(1, 6), {**dict.fromkeys(a, F(2, 3)), j: -1}) for j in b]
    equations += [(1, {**dict.fromkeys(b, F(1, 6)), j: 1}) for j in a]
    rng.shuffle(equations)
    cost = [F(-1, 3) if j in a else F(1, 2) for j in range(5)]
    return model(cost, [(v, dict(rng.sample(list(row.items()), len(row)))) for v, row in equations])


class Reduction(unittest.TestCase):
    def test_signed_rational_blocks_under_row_and_column_permutations(self):
        for seed in range(20):
            p = weighted(seed)
            before = deepcopy(p)
            q, rows, cols = equitable60.reduce(p, monotonic() + 1)
            self.assertEqual(p, before)
            self.assertEqual(q['offset'], p['offset'])
            self.assertCountEqual(q['cost'], [F(-2, 3), F(3, 2)])
            self.assertEqual(len(q['rows']), 2)
            for i, (lo, row, hi) in enumerate(p['rows']):
                grouped = {k: sum(v for j, v in row.items() if cols[j] == k) for k in range(2)}
                self.assertEqual(q['rows'][rows[i]], (lo, grouped, hi))
            for j, cost in enumerate(p['cost']):
                self.assertEqual(q['cost'][cols[j]], cost * cols.count(cols[j]))

    def test_refinement_propagates_along_identical_paths(self):
        # The distinguished cost at the left endpoint must eventually split
        # interior vertices with the same initial incidence pattern.
        p = model([2, 1, 1, 1, 1, 1]*2,
                  [(1, {j: 1, j+1: 1}) for j in range(12) if j % 6 != 5])
        q, rows, cols = equitable60.reduce(p, monotonic() + 1)
        self.assertEqual((len(q['rows']), len(q['cost'])), (5, 6))
        self.assertEqual(rows[:5], rows[5:])
        self.assertEqual(cols[:6], cols[6:])
        p['cost'][0] += F(1, 10**25)
        self.assertIsNone(equitable60.reduce(p, monotonic() + 1))

    def test_both_dimensions_must_shrink(self):
        for p in (model([1, 1], [(1, {0: 1, 1: 1})]),
                  model([1], [(1, {0: 1})]*2),
                  model([1, 1], [(1, {0: 1}), (1, {1: 1 + F(1, 10**25)})]),
                  model([1, 1], [(1, {0: 1}), (1 + F(1, 10**25), {1: 1})])):
            self.assertIsNone(equitable60.reduce(p, monotonic() + 1))

    def test_never_return_an_unfinished_partition(self):
        # This long path takes more than twelve rounds to distinguish every
        # pair of vertices. Its endpoints have different costs.
        p = model([2] + [1]*63, [(1, {j: 1, j+1: 1}) for j in range(63)])
        self.assertIsNone(equitable60.reduce(p, monotonic() + 1))

    def test_deadline_and_unsupported_domains(self):
        p = weighted(60)
        self.assertIsNone(equitable60.reduce(p, monotonic() - 1))
        self.assertIsNone(equitable60.solve(p, monotonic() - 1))
        for field, value in [('lower', None), ('lower', F(1)), ('upper', F(3)),
                             ('integer', True), ('rows', (None, {0: F(1)}, F(1)))]:
            p = weighted(60)
            p[field][0] = value
            self.assertIsNone(equitable60.reduce(p, monotonic() + 1))

    def test_proposal_failure_leaves_regular_search_available(self):
        for error in (ValueError(), RuntimeError(), OverflowError()):
            with patch.object(equitable60, 'solve', side_effect=error) as attempt:
                stats = {}
                self.assertIsNone(search56.solve(weighted(60), monotonic() + 2, stats, False, {}))
                attempt.assert_called_once()
                self.assertFalse(stats.get('ran'))


@unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'optional numerical dependencies')
class Lift(unittest.TestCase):
    def test_sparse_dispatch_lifts_both_endpoints(self):
        p, stats = weighted(60), {}
        proof, _ = search56.solve(p, monotonic() + 3, stats, False, {})
        self.assertEqual(stats['method'], 'equitable_partition')
        self.assertEqual(check.canonical(p, proof), (F(199, 420), F(199, 420)))

    def test_multiplicities_recover_exact_point_and_signed_prices(self):
        for seed in range(5):
            p = weighted(seed)
            proof = equitable60.solve(p, monotonic() + 3)
            self.assertIsNotNone(proof)
            self.assertEqual(check.report(p, proof)['claim'], 'exact_optimal')
            x, y = (list(map(F, proof[key])) for key in ('point', 'prices'))
            self.assertEqual(x, [F(13, 20) if c < 0 else F(7, 10) for c in p['cost']])
            self.assertEqual(y, [F(2, 5) if lo == 1 else F(-11, 30) for lo, _, _ in p['rows']])
            self.assertEqual(verify.objective(p, x), F(199, 420))
            self.assertEqual(verify.bound(p, y), F(199, 420))

    def test_redundant_rows_and_zero_block(self):
        p = model([1, 1], [(0, {0: 1, 1: -1}), (0, {0: -1, 1: 1})] +
                  [(1, {0: 1, 1: 1})]*2)
        proof = equitable60.solve(p, monotonic() + 3)
        self.assertEqual(check.canonical(p, proof), (F(6, 7), F(6, 7)))

    def test_bad_reduced_price_is_rechecked_on_the_original_model(self):
        p = model([1, 1], [(1, {0: 1, 1: 1})]*2)
        wrong = dict(point=['1/2'], prices=[str(1 - F(1, 10**25))])
        with patch.object(equitable60.lp, '_second', return_value=wrong):
            self.assertIsNone(equitable60.solve(p, monotonic() + 3))

    def test_infeasible_or_unbounded_reduction_never_certifies_an_optimum(self):
        for p in (model([1, 1], [(-1, {0: 1, 1: 1})]*2),
                  model([-1, -1], [(0, {0: 1, 1: -1}), (0, {0: -1, 1: 1})])):
            self.assertIsNone(equitable60.solve(p, monotonic() + 3))


if __name__ == '__main__':
    unittest.main()
