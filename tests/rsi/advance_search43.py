"""Numerical tree proposals checked against exact, independently solved tiny MILPs."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from itertools import product
from math import ceil, floor
from pathlib import Path
from random import Random
import sys
from time import monotonic
from unittest import TestCase, skipUnless
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/rsi'))
from advance import check, search43, tree43
from milp.verify import objective


def _signed():
    rng = Random(43)

    def q():
        return F(rng.choice([-5, -3, -1, 1, 2, 4]), rng.randint(1, 4))

    for _ in range(180):
        cost, offset = [q(), q(), q()], q()
        rows = []
        for i in range(rng.randint(1, 6)):
            rhs, row = q(), {0:q(), 1:q(), 2:q()}
            rows.append((rhs, row, None) if i%2 else (None, row, rhs))
        yield dict(lower=[-1, -1, F(-2, 3)], upper=[1, 1, F(3, 2)], cost=cost,
                   offset=offset, integer=[True, True, False], rows=rows, names=['x','y','t'])


def _nonnegative():
    rng = Random(430)
    for t in range(180):
        n = 6 + t%2  # six binary decisions and optionally one continuous column
        cost = [F(rng.randint(-5, 9), rng.randint(1, 4)) for _ in range(n)]
        rows = []
        for i in range(8):
            row = {j:F(rng.choice([-7, -2, 1, 3, 4, 8]), rng.randint(1, 5)) for j in range(n)}
            rhs = sum(row.values())/2 + F(rng.randint(1, 7), 3)*(-1)**i
            rows.append((rhs, row, None) if i%2 else (None, row, rhs))
        yield dict(lower=[0]*n, upper=[1]*n, cost=cost, offset=F(rng.randint(-10, 10), 3),
                   rows=rows, integer=[j < 6 for j in range(n)], names=list(map(str, range(n))))


def _enumerate(p):
    """Enumerate every integer assignment and optimize the remaining interval."""
    k = sum(p['integer'])
    domains = [range(ceil(p['lower'][j]), floor(p['upper'][j])+1) for j in range(k)]
    mixed = k < len(p['cost'])
    for x in product(*domains):
        if mixed:
            lo, hi = p['lower'][k], p['upper'][k]
        for a, row, b in p['rows']:
            total = sum(row[j]*v for j, v in enumerate(x))
            if not mixed:
                if (a is not None and total < a) or (b is not None and total > b):
                    break
                continue
            z = ((a if a is not None else b) - total) / row[k]
            if (a is not None) == (row[k] > 0):
                lo = max(lo, z)
            else:
                hi = min(hi, z)
            if lo > hi:
                break
        else:
            if mixed:
                x += (hi if p['cost'][k] < 0 else lo,)
            yield p['offset'] + sum(c*v for c, v in zip(p['cost'], x, strict=True))


def _epigraphs(n, copies):
    # Each binary contributes copies*|x_i - 1/2|. Give every epigraph
    # variable its own two rows. Every finite lower bound must price at
    # least one of them, since this continuous variable has no box bounds.
    m = n*copies
    return dict(lower=[0]*n + [None]*m, upper=[1]*n + [None]*m,
                cost=[0]*n + [1]*m, offset=0, integer=[True]*n + [False]*m,
                rows=[(F(a, 2), {i:a, n+i*copies+j:1}, None)
                      for i in range(n) for j in range(copies) for a in (1, -1)])


@skipUnless(find_spec('highspy') and find_spec('numpy'), 'Optional numerical packages')
class Search(TestCase):
    def sweep(self, models, configurations):
        counts = Counter()
        for index, p in enumerate(models):
            original = deepcopy(p)
            optimum = min(_enumerate(p), default=None)
            for options in configurations:
                with self.subTest(index=index, options=options):
                    stats = {}
                    point, cert = search43.search(p, None, monotonic()+10, stats, **options)
                    self.assertEqual(p, original)
                    self.assertLessEqual(stats['nodes'], options.get('max_nodes', 255))
                    self.assertIsNotNone(cert)
                    value = tree43.verify(p, cert)
                    if optimum is not None:
                        self.assertIsNotNone(value)
                        self.assertLessEqual(value, optimum)
                    if point is not None:
                        self.assertIsNotNone(optimum)
                        self.assertGreaterEqual(objective(p, point), optimum)
                    if value is None:
                        evidence = dict(contradiction=cert)
                    else:
                        tokens = list(map(str, point)) if point is not None else None
                        evidence = dict(point=tokens, prices=None, cuts=cert)
                    result = check.report(p, check.internal(check.wire(evidence)))
                    self.assertTrue(result['accepted'])
                    self.assertEqual(result['global_bound'], None if value is None else str(value))
                    counts['exact'] += value == optimum
                    for name in ('splits', 'rays', 'feedback'):
                        counts[name] += stats[name]
        return counts

    def test_signed_boxes_with_and_without_separation(self):
        counts = self.sweep(_signed(), [dict(use_cuts=True), dict(use_cuts=False)])
        self.assertGreater(counts['exact'], 300)
        self.assertGreater(counts['rays'], 0)
        self.assertGreater(counts['splits'], 0)

    def test_nonnegative_boxes_under_three_node_limits(self):
        counts = self.sweep(_nonnegative(), [dict(max_nodes=n) for n in (1, 3, 255)])
        self.assertGreater(counts['feedback'], 0)
        self.assertGreater(counts['exact'], 100)

    def test_interruption_between_siblings_keeps_the_parent(self):
        p = _epigraphs(2, 1)
        stats = {}
        start = monotonic()
        end = start+10

        def clock():
            return end if stats['lp_calls'] >= 4 else start

        _, cert = search43.search(p, None, end, stats, clock=clock)
        self.assertEqual((stats['stopped'], stats['splits'], stats['nodes']), ('time', 1, 4))
        self.assertEqual(tree43.verify(p, cert), F(1, 2))
        # A finite numerical LP without any replayable price cannot justify
        # even the root's lower bound.
        with patch.object(tree43, 'priced', side_effect=ValueError):
            _, cert = search43.search(p, None, end, {}, max_nodes=3)
            self.assertIsNone(cert)

    def test_real_price_budget_keeps_a_finite_frontier(self):
        p = _epigraphs(7, 40)
        stats = {}
        _, cert = search43.search(p, None, monotonic()+30, stats)
        self.assertEqual(stats['stopped'], 'proof_limit')
        bound = tree43.verify(p, cert)
        self.assertGreater(bound, 0)
        self.assertLessEqual(bound, 7*40//2)
