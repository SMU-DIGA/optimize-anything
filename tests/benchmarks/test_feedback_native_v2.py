"""Offline panel checks with tiny local substitutes for third-party route originals."""
from collections import Counter
from fractions import Fraction
from functools import lru_cache
from math import prod
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import feedback_native as v1, feedback_native_v2 as panel
from tools.benchmarks.peers import decode, digest, encode


class NativeFeedbackV2(unittest.TestCase):
    def test_offline_panel_and_retained_controls(self):
        with patch.object(panel.tsp, 'originals', side_effect=AssertionError), \
                patch.object(panel.x, 'download', side_effect=AssertionError), \
                patch.object(panel.xml, '_extract', side_effect=AssertionError):
            rows = panel.cases()
        self.assertEqual(len({r['sha256'] for r in rows}), 36)
        self.assertEqual({r['name'] for r in rows if r['boundary']}, {'tight-qp-9', 'coupled-degree8-9'})
        for track in ('convex-qp', 'nonconvex', 'tsp', 'cvrp'):
            group = [r for r in rows if r['track'] == track]
            self.assertEqual(Counter(r['size_band'] for r in group), dict(small=3, medium=3, large=3))
            self.assertEqual(Counter(r['difficulty'] for r in group), dict(easy=3, medium=3, hard=3))
        lookup = {r['name']: r for r in rows}
        for control in v1.cases():
            self.assertEqual({k: lookup[control['name']][k] for k in control}, control)
        self.assertEqual(lookup['ch150']['reference'], '6528')
        self.assertEqual(lookup['X-n256-k16']['reference'], '18839')
        self.assertEqual(Counter(lookup[n]['suite'] for n in panel.ROUTES),
                         {'tsplib95-tsp': 6, 'cvrplib-x': 3, 'cvrplib-xml100': 2})

    def test_generated_pressure_cases(self):
        rows = [r for r in panel.cases() if r['name'] not in panel.ROUTES]
        with TemporaryDirectory() as tmp:
            panel.stage(rows, tmp)
            for row in rows:
                raw = (Path(tmp) / (row['sha256'] + '.json')).read_bytes()
                self.assertEqual(digest(raw), row['sha256'])
                self.assertNotIn(b'reference', raw)
                body = decode(raw)['model']
                m = body.get('linear', body)
                self.assertEqual(row['size'], panel._size(row['track'], m))
                if row['suite'] == 'oa-tight':
                    n = len(m['variables'])
                    self.assertEqual(len(m['constraints']) + 2*n, 64)
                    self.assertEqual(row['boundary'], n > 8)
                    self.assertEqual(Fraction(row['reference']), Fraction(3*n, 4))
                    for c in m['constraints']:
                        self.assertEqual(sum(map(Fraction, c['coefficients'])) / 2, Fraction(c['rhs']))
                if row['suite'] == 'oa-coupled':
                    n = len(m['variables'])
                    self.assertEqual(row['boundary'], n > 8)
                    self.assertEqual(max(sum(t['powers']) for t in m['objective']), 8)
                    for x in ([1]*n, [-1]*n, [i % 3 - 1 for i in range(n)]):
                        value = sum(int(t['coefficient'])*prod(a**p for a, p in zip(x, t['powers']))
                                    for t in m['objective'])
                        self.assertEqual(value, sum((a**4-1)**2 for a in x)
                                         + sum((a-b)**2 for a, b in zip(x, x[1:])))
                if row['name'] == 'grid-pairs-16':
                    self.assertEqual(self.grid_optimum(m), int(row['reference']))

    def grid_optimum(self, m):
        # Every route serves one or two customers. Enumerate both possibilities.
        d = m['distances']
        self.assertEqual((m['capacity'], m['demands']), (2, [0]+[1]*16))

        @lru_cache(None)
        def best(remaining):
            if not remaining:
                return 0
            i, tail = remaining[0], remaining[1:]
            costs = [2*d[0][i] + best(tail)]
            for k, j in enumerate(tail):
                costs.append(d[0][i] + d[i][j] + d[j][0] + best(tail[:k] + tail[k+1:]))
            return min(costs)

        return best(tuple(range(1, 17)))

    def test_route_authentication_and_nearest_integer_rounding(self):
        raw = (b'NAME : fixture\nTYPE : CVRP\nDIMENSION : 2\nCAPACITY : 4\nEDGE_WEIGHT_TYPE : EUC_2D\n'
               b'NODE_COORD_SECTION\n1 0 0\n2 2 2\nDEMAND_SECTION\n1 0\n2 2\nDEPOT_SECTION\n1\n-1\nEOF\n')
        src = dict(name='fixture', family='cvrp', sha256=digest(raw), source='test')
        converted = encode(dict(kind='combinatorial', model=dict(type='vehicle_routing', name='fixture',
                           demands=[0, 2], capacity=4, distances=[[0, 3], [3, 0]])))
        case = dict(name='fixture', track='cvrp', sha256=digest(converted))
        with TemporaryDirectory() as tmp, patch.object(panel.x, 'CACHE', Path(tmp)), \
                patch.object(panel.x, 'download', return_value=raw) as download, \
                patch.object(panel, '_selected', return_value=[(case, src)]):
            with self.assertRaises(FileNotFoundError):
                panel.prepare(False)
            download.assert_not_called()
            self.assertEqual(panel.prepare(), 1)
            self.assertEqual(panel.prepare(False), 1)
            download.assert_called_once_with('test')
            with patch.object(panel.vehicle, '_distance', return_value=0), \
                    self.assertRaisesRegex(ValueError, 'Changed native input'):
                panel.prepare(False)
            (Path(tmp) / 'instances/fixture.vrp').write_bytes(raw + b' ')
            with self.assertRaisesRegex(ValueError, 'Changed original route'):
                panel.prepare(False)


if __name__ == '__main__':
    unittest.main()
