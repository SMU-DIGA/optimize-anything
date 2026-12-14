#!/usr/bin/env python3
"""Check paired ordering, diagnostics and replay validation with tiny local fixtures."""
import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/scaling'))
import expanded_bench as bench


class ExpandedBench(unittest.TestCase):
    def test_pairs(self):
        runs = list(bench.schedule(39, 3))
        self.assertEqual(runs, list(bench.schedule(39, 3)))
        self.assertEqual(len(set(runs)), 234)
        first = {}
        for a, b in zip(runs[::2], runs[1::2]):
            self.assertEqual(a[:2], b[:2])
            self.assertEqual({a[2], b[2]}, {'baseline', 'candidate'})
            if a[1] in first:
                self.assertNotEqual(first[a[1]], a[2])
            first[a[1]] = a[2]

    def test_timeout_and_refusals(self):
        row, raw, _ = bench.solve([sys.executable, '-c', 'import time; time.sleep(2)'], .05)
        self.assertIsNone(raw)
        self.assertGreater(row['elapsed_ms'], 0)
        message = '错误：当前后端支持 1–64 个连续、整数或二元变量。'
        row = dict(n=128, m=127, exit=1)
        self.assertTrue(bench.refusal(row, message))
        self.assertFalse(bench.refusal(dict(row, exit=-9), message))
        self.assertFalse(bench.refusal(dict(row, n=64), message))
        self.assertFalse(bench.refusal(row, 'panic: invalid model'))
        self.assertTrue(bench.refusal(dict(row, n=1025), '错误：仅支持 1–1024 个变量。'))
        self.assertTrue(bench.refusal(dict(row, m=2049), '错误：仅支持最多 2048 条原始线性约束。'))

    def test_infeasible(self):
        report = dict(accepted=True, claim='exact_infeasible')
        reply = dict(result=dict(status='infeasible_candidate'), verification=report)
        self.assertEqual(bench.classify(reply, report, 'infeasible'), 'infeasible')
        for expected in ('0', None):
            with self.assertRaises(ValueError):
                bench.classify(reply, report, expected)
        with self.assertRaises(ValueError):
            bench.classify(reply, dict(report, accepted=False), 'infeasible')

    def test_record_rejections_and_continue(self):
        lp = dict(variables=[dict(name='x')], constraints=[])
        bundle = dict(model=lp, certificate=dict(primal=['1']))
        checked = dict(accepted=True, claim='exact_optimal', solution=['1'], objective='1',
                       global_bound='1', absolute_gap='0')
        result = dict(status='optimal_candidate', objective='1', solution=['1'],
                      global_bound='1', absolute_gap='0')
        good = dict(result=result, verification=checked, bundle=bundle)
        with self.assertRaises(ValueError):
            bench.classify(good, checked, '2')
        replies = [
            (0, dict(good, result=dict(result, objective='2'))),
            (0, dict(good, bundle=dict(bundle, model=dict(lp, name='changed')))),
            (0, dict(good, bundle=None)),
            (1, dict(result=dict(status='arithmetic_limit'))),
            (0, good),
            (0, good),
        ]
        stats = dict(exit=0, elapsed_ms=1)
        samples = [('test', 1, seed, lp, '1') for seed in range(3)]
        binaries = {key: Path(__file__) for key in ('baseline', 'candidate', 'checker')}
        with tempfile.TemporaryDirectory() as temp, patch.object(bench, 'cases', return_value=samples), \
                patch.object(bench, 'solve', side_effect=[
                    (dict(stats, exit=code), bench.encode(reply), '') for code, reply in replies]), \
                patch.object(bench, 'measure', return_value=(stats, checked)):
            out = Path(temp)
            with self.assertRaisesRegex(RuntimeError, '3 errors'):
                bench.benchmark(binaries, out, 1, 2)
            with (out / 'runs.csv').open(newline='') as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual([r['outcome'] for r in rows], ['error'] * 3 + ['unproven', 'exact', 'exact'])
            self.assertEqual(json.loads((out / 'meta.json').read_text())['total'], 6)
            archive = (out / rows[-1]['bundle_path']).read_bytes()
            self.assertEqual(json.loads(archive), bundle)
            self.assertEqual(bench.digest(archive), rows[-1]['bundle_sha256'])
            self.assertEqual(len(list((out / 'bundles').glob('*.json'))), 1)


if __name__ == '__main__':
    unittest.main()
