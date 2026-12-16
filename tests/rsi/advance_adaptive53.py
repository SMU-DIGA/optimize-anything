"""Differential and adversarial checks for the v44–53 search policies."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from itertools import product
from math import inf
from pathlib import Path
from random import Random
import sys
from time import monotonic
from unittest import TestCase, skipUnless
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
from advance_search43 import _enumerate, _epigraphs, _nonnegative, _signed
from advance import adaptive53 as search, check, cover42, parity51, search43, tree43
from milp.verify import objective


def binary(n, rows):
    return dict(cost=[1]*n, lower=[0]*n, upper=[1]*n, rows=rows, offset=F(-7, 3),
                integer=[True]*n, names=[f'x{i}' for i in range(n)])


def cycle(n):
    # Alternate signs and sides. The same fractional cover is tight on every edge.
    return binary(n, [(1, {i: 1, (i+1) % n: 1}, None) if i % 2 else
                      (None, {i: -1, (i+1) % n: -1}, -1) for i in range(n)])


def cert(price):
    return dict(kind='branch_cut', root=dict(price=price), rows=[])


class Parity(TestCase):
    def separate(self, p, general):
        n = len(p['cost'])
        basis = cover42.Basis(p)
        proposals = list(parity51.separate(basis, [0.5]*n, inf, general))
        seen = set()
        for _, score, spec in proposals:
            self.assertGreater(score, 0)
            self.assertNotIn(tuple(spec[0]), seen)
            seen.add(tuple(spec[0]))
            self.assertLessEqual(len(spec[0]), 8)
            lo, row, hi = basis.derive(spec)
            self.assertIsNone(hi)
            self.assertLess(sum(row.values())/2, lo)
            for x in product((0, 1), repeat=n):
                try:
                    objective(p, x)
                except ValueError:
                    continue
                self.assertGreaterEqual(sum(a*x[j] for j, a in row.items()), lo)
        return [origin for origin, _, _ in proposals]

    def test_odd_circuits_even_cycles_and_provenance_limit(self):
        for n in range(3, 10):
            for general in (False, True):
                self.assertEqual(self.separate(cycle(n), general), ['cycles'] if n in (3, 5, 7) else [])
        basis = cover42.Basis(cycle(3))
        self.assertEqual(list(parity51.separate(basis, [.5]*3, 0, True)), [])

    def test_gf2_dependent_rows_and_mixed_skip(self):
        p = binary(3, [(1, {0: 1, 1: 1}, None), (None, {0: -1, 1: -1, 2: -2}, -2)])
        self.assertEqual(self.separate(p, False), [])
        self.assertEqual(self.separate(p, True), ['parity'])
        p['integer'][-1] = False
        self.assertEqual(self.separate(p, True), [])
        p['integer'][-1] = True
        p['rows'][1][1][2] = F(-3, 2)
        self.assertEqual(self.separate(p, True), [])

    def test_random_signed_cuts_against_all_binary_points(self):
        rng, total = Random(5107), 0
        for _ in range(32):
            rows = []
            for _ in range(10):
                row = {j: rng.choice([-2, -1, 1, 2]) for j in rng.sample(range(5), rng.randint(1, 5))}
                d = F(sum(row.values()), 2)
                rows.append((d, row, None) if rng.randrange(2) else (None, row, d))
            total += len(self.separate(binary(5, rows), True))
        self.assertGreater(total, 0)


class Policy(TestCase):
    def test_budget_and_feedback(self):
        p = binary(12, [(None, {j: 2 for j in range(12)}, 9)])
        self.assertTrue(search.Separation(p, False).dense)
        policy = search.Separation(cycle(3), False)
        self.assertTrue(policy.allow(0, 0, 1))
        policy.feedback(-inf, 0, inf, 2)
        policy.feedback(0, 0, 10, 2)
        self.assertFalse(policy.allow(1, 0, 8))
        policy.feedback(0, F(1, 100), 100, 200)
        self.assertFalse(policy.allow(0, 0, 1))
        self.assertEqual((policy.generated, policy.gains), (3, 2))
        for opts in (dict(calls=0), dict(nodes=0), dict(nodes=256), dict(clock=lambda: inf)):
            stats = {}
            self.assertEqual(search.search(p, None, monotonic()+1, stats, **opts), (None, None))
            self.assertFalse(stats['ran'])

    def test_merge_endpoints_and_rejected_witness(self):
        p = dict(binary(1, [(1, {0: 1}, None)]), upper=[4])
        old = dict(point=['4'], prices=['0'])
        lower = cert([['0', '1']])
        better = search.merge(p, old, None, lower)
        self.assertEqual(check.canonical(p, better), (4+p['offset'], 1+p['offset']))
        better = search.merge(p, better, [2], cert([]))
        self.assertEqual(check.canonical(p, better), (2+p['offset'], 1+p['offset']))
        stale = cert([['0', '-1']])  # absent upper side
        self.assertEqual(search.merge(p, better, [3], stale), better)
        self.assertFalse(search.closed(p, better))
        self.assertTrue(search.closed(p, search.merge(p, better, [1], None)))
        self.assertRaises(ValueError, search.merge, p, better, [0], None)
        self.assertEqual(old, dict(point=['4'], prices=['0']))

    def test_restarts_share_only_incumbent_and_global_evidence(self):
        p = dict(binary(1, [(1, {0: 1}, None)]), upper=[4])
        for level, cuts, expected in [(52, 0, 2), (53, 0, 1), (53, 1, 2)]:
            log = []

            def search_once(model, x, end, stats, *, bare, initial, calls, **options):
                log.append((x, bare, initial, calls))
                stats.update(cuts=0 if bare else cuts, lp_calls=calls, nodes=1, depth=0)
                if bare:
                    return [1], cert([])
                return [2], cert([['0', '1']])

            stats = {}
            with patch.object(search, 'search', side_effect=search_once):
                x, proof = search.portfolio(p, [4], inf, stats, calls=12, initial=('initial',), level=level)
            self.assertEqual(len(log), expected)
            self.assertEqual(log[0], ([4], False, ('initial',), 8))
            if expected == 2:
                self.assertEqual(log[1], ([2], True, (), 4))
            self.assertEqual(x, [3-expected])
            self.assertEqual(tree43.verify(p, proof), p['offset']+1)
            self.assertEqual(stats['lp_calls'], 8 if expected == 1 else 12)


@skipUnless(find_spec('highspy') and find_spec('numpy'), 'Optional numerical packages')
class Adaptive(TestCase):
    def sweep(self, models):
        counts = Counter()
        for i, p in enumerate(models):
            original = deepcopy(p)
            opt = min(_enumerate(p), default=None)
            for engine in (search.search, search.portfolio):
                with self.subTest(index=i, engine=engine.__name__):
                    stats = {}
                    # Interleave early stages while running the full portfolio on every case.
                    options = dict(level=44+i % 10) if engine == search.search else {}
                    x, proof = engine(p, None, monotonic()+10, stats, **options)
                    self.assertEqual(original, p)
                    self.assertLessEqual(stats['lp_calls'], 255)
                    self.assertLessEqual(stats['depth'], 24)
                    self.assertIsNotNone(proof)
                    bound = tree43.verify(p, proof)
                    if opt is not None:
                        self.assertIsNotNone(bound)
                        self.assertLessEqual(bound, opt)
                    if x is not None:
                        self.assertIsNotNone(opt)
                        self.assertGreaterEqual(objective(p, x), opt)
                    evidence = search.merge(p, None, x, proof)
                    replay = check.report(p, check.internal(check.wire(evidence)))
                    self.assertTrue(replay['accepted'])
                    self.assertEqual(replay['global_bound'], str(bound) if bound is not None else None)
                    counts['exact'] += bound == opt
                    for attempt in stats.get('attempts', [stats]):
                        self.assertLessEqual(attempt['nodes'], 255)
                        for k in ('rays', 'dives', 'probes', 'dive_found', 'conflicts', 'cuts'):
                            counts[k] += attempt[k]
        self.assertGreater(counts['exact'], 300)
        for field in ('rays', 'dives', 'probes', 'dive_found', 'conflicts'):
            self.assertGreater(counts[field], 0, field)
        return counts

    def test_signed_mixed_and_binary_boxes(self):
        self.assertEqual(self.sweep(_signed())['cuts'], 0)
        self.assertGreater(self.sweep(_nonnegative())['cuts'], 0)

    def test_odd_cycle_and_per_call_limit(self):
        p = cycle(5)
        stats = {}
        x, proof = search.search(p, None, monotonic()+10, stats, level=50, calls=2)
        self.assertEqual(stats['cycles'], 1)
        self.assertEqual(stats['lp_calls'], 2)
        self.assertEqual(tree43.verify(p, proof), p['offset'] + 3)
        if x is not None:
            self.assertGreaterEqual(objective(p, x), p['offset']+3)

    def test_unchecked_price_and_interruption_before_sibling(self):
        p, stats = _epigraphs(2, 1), {}
        start = monotonic()
        end = start+10

        def clock():
            return start if stats['lp_calls'] < 2 else end

        _, proof = search.search(p, None, end, stats, bare=True, level=46, clock=clock)
        self.assertEqual((stats['nodes'], stats['evaluated'], stats['stopped']), (1, 2, 'time'))
        self.assertEqual(tree43.verify(p, proof), 0)
        with patch.object(search43, '_sparse', return_value=[]):
            _, missing = search.search(p, None, end, {}, calls=1)
        self.assertIsNone(missing)

    def test_v49_conflict_and_repricing_controls(self):
        from tools.benchmarks.starts42 import count_runs

        # Left side conflicts with 3x >= 1. In the second case both sides
        # are feasible, but the left incumbent meets the parent price.
        cases = [
            (dict(binary(1, [(1, {0: 3}, None)]), upper=[2]), [2], [1], F(-4, 3), 'conflicts'),
            (dict(binary(2, [(None, {0: 3, 1: -3}, 2)]), cost=[-1, 2]),
             [1, 1], [0, 0], F(-7, 3), 'repriced'),
        ]
        for p, start, solution, optimum, shortcut in cases:
            self.assertEqual(min(_enumerate(p)), optimum)
            for level, calls in ((48, 3), (49, 2)):
                stats = {}
                with count_runs() as actual:
                    x, proof = search.search(p, start, monotonic()+10, stats, bare=True, level=level)
                self.assertEqual(len(actual), calls)
                self.assertEqual(stats['lp_calls'], calls)
                self.assertEqual(stats['nodes'], 3)
                self.assertEqual(stats['conflicts']+stats['repriced'], int(level == 49))
                self.assertEqual(stats[shortcut], int(level == 49))
                self.assertEqual(x, solution)
                self.assertEqual(objective(p, x), optimum)
                self.assertEqual(tree43.verify(p, proof), optimum)
