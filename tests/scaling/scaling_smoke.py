#!/usr/bin/env python3
"""Fast, dependency-free checks for the scaling runner and the published snapshot."""
import csv
import json
from pathlib import Path
import os
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/scaling'))
from bench import classify, digest, measure, run
from report import summarize


class ScalingTests(unittest.TestCase):
    def test_claim_requires_matching_input_and_replay(self):
        model = {'name': 'original'}
        result = {'objective': '2', 'solution': ['1'], 'global_bound': '2', 'absolute_gap': '0'}
        claim = {'claim': 'exact_optimal', 'accepted': True}
        reply = dict(bundle={'model': model}, result=result, verification=claim)
        replay = dict(**result, **claim)
        self.assertEqual(classify(model, reply, replay), 'exact')
        for changed in [{'accepted': False}, {'objective': '3'}, {'claim': 'exact_feasible'}]:
            with self.assertRaises(ValueError):
                classify(model, reply, dict(replay, **changed))
        with self.assertRaises(ValueError):
            classify({'name': 'other'}, reply, replay)

    def test_timeout_is_not_a_solved_model(self):
        metrics, result = measure([sys.executable, '-c', 'import time; time.sleep(5)'], .05)
        self.assertIsNone(result)
        self.assertNotEqual(metrics['exit'], 0)

    def test_cli_replays_a_small_proof(self):
        binary = Path(os.environ.get('OA_BIN', ROOT/'target/debug/oa')).resolve()
        with tempfile.TemporaryDirectory() as directory:
            result = run(binary, Path(directory)/'case.json', ('pairs', 4, 1), 10)
            self.assertEqual(result['outcome'], 'exact')
            self.assertGreater(result['bundle_bytes'], 0)

    def test_snapshot_includes_all_runs_and_retries_only_timeouts(self):
        directory = ROOT/'docs/scaling'
        metadata, groups = summarize(directory)
        expected = [row for series in groups.values() for row in series]
        with (directory/'summary.csv').open() as f:
            self.assertEqual(list(csv.DictReader(f)), [
                {k: str(v) if v is not None else '' for k,v in row.items()} for row in expected])
        retry = directory/'extended'
        other = json.loads((retry/'meta.json').read_text())
        self.assertEqual(metadata['binary_sha256'], other['binary_sha256'])
        self.assertEqual(other['parent_sha256'], digest((directory/'runs.csv').read_bytes()))
        with (directory/'runs.csv').open() as f:
            timed_out = [r['input_sha256'] for r in csv.DictReader(f) if r['outcome']=='timeout']
        with (retry/'runs.csv').open() as f:
            self.assertEqual(timed_out, [r['input_sha256'] for r in csv.DictReader(f)])


if __name__ == '__main__':
    unittest.main()
