"""Audit component controls and the additional repeatability check on original bytes."""
import gzip
import json
from pathlib import Path
import sys
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import ablation41 as ab, stress41


class Components(TestCase):
    def test_archived_points_and_modes(self):
        outputs = ab.report((ab.PUBLIC/ab.ARCHIVE).read_bytes())
        for filename, body in outputs.items():
            self.assertEqual((ab.PUBLIC/filename).read_bytes(), body)
        table = json.loads(outputs['ablation.json'])['comparisons']
        self.assertEqual([table[k]['improved'] for k in ab.MODES], [1, 4, 3, 5])
        self.assertEqual(table['joint']['blocks'], table['frozen']['blocks'])
        self.assertEqual(table['joint']['added'], 1)

    def test_reject_missing_row_excess_budget_or_invalid_point(self):
        lines = gzip.decompress((ab.PUBLIC/ab.ARCHIVE).read_bytes()).splitlines()
        with self.assertRaises(ValueError):
            ab.report(gzip.compress(b'\n'.join(lines[1:])))
        for mutation in ('budget', 'point', 'disabled'):
            row = json.loads(lines[0])
            if mutation == 'budget':
                row['stats']['blocks'] = 241
            elif mutation == 'point':
                row['point'][0] = '-1'
            else:
                row['stats']['solves'] = 1
            with self.assertRaises(ValueError):
                ab.report(gzip.compress(b'\n'.join([ab.encode(row), *lines[1:]])))

    def test_extra_runs_replay_same_point_from_both_binaries(self):
        runs = json.loads(gzip.decompress((ab.PUBLIC/'sensitivity.json.gz').read_bytes()))
        raw = next(raw for m, raw, _ in stress41.generate() if m['name'] == 'salvage-5')
        hashes = dict(package='3777b855fca4bb8e1cb6cb33954723f4da0dc548cbe69e775860441347d72e02',
                      candidate='1d589f5e170c7b33a600517da177db95d368a0745cd0ec52d40fc4295a0903b9')
        self.assertEqual([r['binary'] for r in runs], ['candidate', 'package', 'package',
                                                      'candidate', 'candidate', 'package'])
        for i, r in enumerate(runs):
            self.assertEqual(r['repeat'], i//2)
            self.assertEqual(r['sha256'], hashes[r['binary']])
            self.assertTrue(0 < r['seconds_40'] <= r['seconds_41'])
            prior = ab.check.replay(raw, dict(r['bundle'], evidence=r['stage40']))
            final = ab.check.replay(raw, r['bundle'])
            self.assertEqual((prior['objective'], final['objective']), ('7333', '7289'))
            self.assertEqual(prior['global_bound'], final['global_bound'])
