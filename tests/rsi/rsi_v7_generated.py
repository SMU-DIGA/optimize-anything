"""Offline panel invariants. No solver or external dependencies."""
from fractions import Fraction as F
from pathlib import Path
from random import Random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from benchmark_mps import load_mps
from v7.generated import cases
from v7.mps import parse


class IntegerInputs(unittest.TestCase):
    def test_anonymous_distinct_models(self):
        panel = list(cases())
        self.assertEqual(panel, list(cases()))
        self.assertEqual(len({raw for _, raw in panel}), 60)
        self.assertEqual([name for name, _ in panel],
                         [f'{f}-{n}-{s}' for f in ('packing', 'cover', 'residual')
                          for n in (12, 16, 20, 24, 28) for s in range(3101, 3105)])
        for name, raw in panel:
            with self.subTest(case=name):
                self.assertTrue(raw.startswith(b'NAME          TEST\nROWS\n'))
                self.assertNotIn(name.encode(), raw)
                self.assertFalse(any(line.startswith(b'*') for line in raw.splitlines()))
                p = parse(raw)
                old = load_mps(raw, 'model', positive_cost_box=True)
                self.assertEqual(p['names'], [v['name'] for v in old['variables']])
                self.assertEqual(p['integer'], [v['kind'] != 'continuous' for v in old['variables']])
                self.assertEqual(p['cost'], list(map(F, old['objective'])))
                self.assertEqual(p['rows'], [(row['relation'][0].upper(), list(map(F, row['coefficients'])),
                                              F(row['rhs'])) for row in old['constraints']])
                for u, v in zip(p['upper'], old['variables'], strict=True):
                    self.assertEqual(v['lower'], '0')
                    if u is not None:
                        self.assertEqual(F(v['upper']), u)

    def test_structure(self):
        for name, raw in cases():
            family, size, seed = name.split('-')
            n, seed = int(size), int(seed)
            p = parse(raw)
            with self.subTest(case=name):
                slack = 4 if family == 'residual' else 0
                self.assertEqual(p['integer'], [True]*n + [False]*slack)
                self.assertEqual(p['upper'], [3 if family == 'packing' else 1]*n + [None]*slack)
                if family == 'packing':
                    self.assertEqual(len(p['rows']), n//2)
                    self.assertTrue(all(-99 <= c <= -1 for c in p['cost']))
                    for kind, a, b in p['rows']:
                        self.assertEqual(kind, 'L')
                        self.assertTrue(all(1 <= x <= 99 for x in a))
                        self.assertIn(b, {3*sum(a)*pct//100 for pct in range(25, 46)})
                elif family == 'cover':
                    self.assertEqual(len(p['rows']), n)
                    self.assertEqual(p['cost'], [1]*n)
                    for kind, a, b in p['rows']:
                        self.assertEqual(kind, 'G')
                        self.assertTrue(set(a) <= {0, 1})
                        self.assertTrue(3 <= sum(a) <= n//2+1)
                        self.assertTrue(1 <= b <= min(3, sum(a)-1))
                else:
                    self.assertEqual(len(p['rows']), 4)
                    self.assertEqual(p['cost'], [0]*n + [1]*4)
                    subset = Random(name).sample(range(n), n//2)
                    total = 0
                    for i, (kind, a, b) in enumerate(p['rows']):
                        self.assertEqual(kind, 'E')
                        self.assertTrue(all(1 <= x <= 99 for x in a[:n]))
                        self.assertEqual(a[n:], [int(i == j) for j in range(4)])
                        residual = b - sum(a[j] for j in subset)
                        self.assertGreaterEqual(residual, 0)
                        total += residual
                    self.assertEqual(total, 1 + (seed-3101) % 2)


if __name__ == '__main__':
    unittest.main()
