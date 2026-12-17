"""Check conditional matching proposals against exhaustive tiny assignments."""
from itertools import product
from pathlib import Path
from random import Random
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import exact56, support57


def instance(copies=1):
    # A complete 3 by 3 matching. Parallel columns share position and item.
    n = 9 * copies
    groups = [{j: 1 for j in range(n) if j // copies // 3 == i} for i in range(3)]
    groups += [{j: 1 for j in range(n) if j // copies % 3 == i} for i in range(3)]
    rows = [(1, row, 1) for row in groups]
    for j in range(n):
        nxt = (j // copies // 3 + 1) % 3
        # Include an unusable support sharing j's item.
        rows.append((None, {j: 1, **{k: -1 for k in groups[nxt]}}, 0))
    return dict(cost=list(range(n)), integer=[True]*n, lower=[0]*n, upper=[1]*n,
                offset=0, rows=rows)


def run(p, end=None, stats=None):
    groups = [row for lo, row, hi in p['rows'] if lo == hi == 1]
    return support57.propose(p, groups, list(range(len(p['cost']))),
                             monotonic()+1 if end is None else end,
                             {} if stats is None else stats)


def oracle(vectors, rows):
    return {x for x in vectors if all(
        (lo is None or lo <= val) and val <= hi
        for lo, row, hi in rows for val in [sum(a*x[j] for j, a in row.items())])}


class SupportSearch(unittest.TestCase):
    def test_unary_zero_and_price_replay(self):
        from advance import check, project57
        p = instance()
        p.update(cost=[1]*9, names=[f'x{k}' for k in range(9)])
        p['rows'].append((None, {0: 1}, 0))
        result = project57.supported(p, monotonic()+1, {})
        self.assertIsNotNone(result)
        proof, report = result
        self.assertEqual(proof['point'][0], '0')
        self.assertEqual(check.report(p, proof), report)
        self.assertEqual(report['claim'], 'exact_integer_optimal')
        self.assertEqual(report['objective'], '3')

    def test_parallel_edges_and_forced_item(self):
        p = instance(2)
        # Force one position to an item while keeping both orientations open.
        p['rows'].extend((None, {j: 1}, 0) for j in range(2, 6))
        stats = {}
        x = run(p, stats=stats)
        self.assertIsNotNone(x)
        self.assertGreater(stats['nodes'], 0)
        self.assertEqual(sum(x[:2]), 1)
        exact56.objective(p, x)
        p['rows'].extend((None, {j: 1}, 0) for j in range(8, 12))
        self.assertIsNone(run(p))

    def test_permuted_random_implications(self):
        rng = Random(57)
        base = instance()
        valid = oracle(product((0, 1), repeat=9), base['rows'])
        self.assertEqual(len(valid), 6)
        statuses = set()
        for _ in range(80):
            p = instance()
            extra = []
            for _ in range(rng.randrange(18)):
                j = rng.randrange(9)
                i = (j // 3 + rng.randint(1, 2)) % 3
                support = {k: -1 for k in range(3*i, 3*i+3) if rng.randrange(2)}
                extra.append((None, {j: 1, **support}, 0))
            expected = oracle(valid, extra)
            order = rng.sample(range(9), 9)
            p['rows'] = [(l, {order[k]: v for k, v in row.items()}, u)
                         for l, row, u in p['rows'] + extra]
            rng.shuffle(p['rows'])
            hit = run(p)
            self.assertEqual(hit is not None, bool(expected))
            statuses.add(hit is not None)
            if hit is not None:
                self.assertIn(tuple(hit[j] for j in order), expected)
                exact56.objective(p, hit)
        self.assertEqual(statuses, {False, True})

    def test_decline_malformed_or_unsupported(self):
        for row in ((None, {0: 1, 3: 1}, 0), (None, {0: 1, 4: -2}, 0),
                    (None, {0: 1, 4: -1, 8: -1}, 0), (0, {0: 1}, 0)):
            p = instance()
            p['rows'].append(row)
            self.assertIsNone(run(p))
        for key, value in (('integer', False), ('lower', None), ('upper', 2)):
            p = instance()
            p[key][0] = value
            self.assertIsNone(run(p))
        p = instance()
        p['rows'][0][1].pop(0)
        self.assertIsNone(run(p))

    def test_limits_are_no_claim(self):
        p = instance()
        self.assertIsNone(run(p, end=0))
        for guard in ('MAX_NODES', 'MAX_GROUPS', 'MAX_COLUMNS', 'MAX_SUPPORT', 'MAX_WIDTH'):
            with patch.object(support57, guard, 1):
                self.assertIsNone(run(p))


if __name__ == '__main__':
    unittest.main()
