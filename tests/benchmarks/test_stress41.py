"""Keep the post-panel v41 diagnostic separate and replay every available proof."""
from collections import Counter
import csv
import gzip
from itertools import combinations
from pathlib import Path
from statistics import median
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import starts41, stress41 as stress


class Stress41(unittest.TestCase):
    def test_single_model_start_sensitivity(self):
        data = starts41.audit()
        with (stress.PUBLIC / 'starts.csv').open(newline='') as f:
            costs = [int(r['refit']) for r in csv.DictReader(f)]
        self.assertEqual((min(costs), median(costs), max(costs), costs[-1]), (5594, 7188, 8321, 7289))
        self.assertEqual(sum(a < b for a, b in combinations(costs, 2)), 109)
        self.assertEqual(sum(c < costs[-1] for c in costs), 13)
        rows = data['points']
        for changed in (rows[:-1], rows[::-1], [rows[0][:2], *rows[1:]]):
            with self.assertRaises(ValueError):
                starts41.report(dict(data, points=changed))
        rows[0][0][0] = '-1'
        with self.assertRaises(ValueError):
            starts41.report(data)

    def test_diagnostic_protocol_has_an_independent_schedule(self):
        spec = stress.frozen()
        self.assertTrue(spec['diagnostic_only'])
        self.assertNotIn('acceptance', spec)
        self.assertEqual(Counter(row['group'] for row in spec['models']), {'lots': 6, 'salvage': 6})
        self.assertEqual(len({m['slack_pct'] for m in spec['models']}), 5)
        self.assertEqual(len({m['integer_cap'] for m in spec['models']}), 6)
        order = list(stress.base.schedule(spec['models']))
        self.assertEqual(len(order), 24)
        self.assertEqual(Counter(t['queue'] for t in order), {0: 12, 1: 12})
        self.assertEqual(spec['schedule_sha256'], stress.digest(stress.encode(order)))
        for row, (m, data, point) in zip(spec['models'], stress.generate(), strict=True):
            self.assertEqual(m, row)
            self.assertEqual(m['sha256'], stress.digest(data))
            self.assertNotIn(m['name'].encode(), data)
            self.assertEqual(m['variables'], len(point))
            self.assertTrue(0 < m['continuous'] < len(point))
            self.assertIn(b'\n E  ', data)

    def test_full_replay_and_separate_scores(self):
        outputs = stress.report((stress.PUBLIC/stress.JOURNAL).read_bytes(), verify=True)
        for name, raw in outputs.items():
            self.assertEqual((stress.PUBLIC/name).read_bytes(), raw)
        stats = stress.decode(outputs[stress.SUMMARY])
        self.assertTrue(stats['diagnostic_only'])
        self.assertNotIn('accepted', stats)
        self.assertEqual((stats['trials'], stats['models']), (72, 12))
        for engine in stress.BINARIES:
            self.assertEqual(stats['runs'][engine]['binary_sha256'], stress.BINARIES[engine])
            for field in ('point', 'bounded', 'tight', 'optimal', 'wall_limits', 'time_limits'):
                self.assertEqual(stats[engine][field], sum(g[engine][field] for g in stats['by_group'].values()))
        for rival in ('v40', 'highs'):
            costs = stats[rival+'_cost']
            self.assertEqual(sum(costs.values()), 12)
            self.assertEqual(costs['win']+costs['tie']+costs['loss'], stats[rival+'_delta']['shared'])

    def test_no_dropped_models_or_modified_binaries(self):
        lines = gzip.decompress((stress.PUBLIC/stress.JOURNAL).read_bytes()).splitlines(keepends=True)
        runs = stress.decode(lines[0])
        runs['v41']['binary_sha256'] = runs['v40']['binary_sha256']
        edited = [stress.encode(runs) + b'\n', *lines[1:]]
        for change in (edited, lines[:-1], lines[:1]+lines[1:][::-1]):
            with self.assertRaises(ValueError):
                stress.report(gzip.compress(b''.join(change)), verify=False)


if __name__ == '__main__':
    unittest.main()
