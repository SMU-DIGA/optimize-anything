"""Offline checks for the native development panel and external proof replay."""
from collections import Counter
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import feedback_native as native
from tools.benchmarks.peers import decode, digest, encode


class NativeFeedback(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rows = native.cases()

    def test_offline_panel(self):
        self.assertEqual(Counter(r['track'] for r in self.rows),
                         {'convex-qp': 3, 'nonconvex': 3, 'tsp': 3, 'cvrp': 3})
        self.assertEqual(len({r['sha256'] for r in self.rows}), 12)
        self.assertEqual({r['sense'] for r in self.rows}, {'min', 'max'})
        self.assertEqual(sum(r['reference_kind'] == 'unknown' for r in self.rows), 4)
        native.stage(self.rows, self.root)
        for row in self.rows:
            raw = (self.root / (row['sha256'] + '.json')).read_bytes()
            self.assertEqual(digest(raw), row['sha256'])
            self.assertNotIn(b'reference', raw)
            body = decode(raw)['model']
            model = body.get('linear', body)
            self.assertEqual((model['name'], model.get('sense', 'min')), (row['name'], row['sense']))
        with self.assertRaises(ValueError):
            native.stage([dict(self.rows[0], reference='0')], self.root)
        with self.assertRaises(ValueError):
            native.stage(self.rows[:1] * 2, self.root / 'duplicates')

    def test_checker_binding_and_mismatches(self):
        case = self.rows[0]
        native.stage([case], self.root)
        path = self.root / (case['sha256'] + '.json')
        proof = dict(problem=decode(path.read_bytes()), schema_version=3, evidence={})
        claim = dict(accepted=True, claim='exact_convex_quadratic_optimal')
        fields = dict(objective='-35/4', global_bound='-35/4', absolute_gap='0',
                      solution=['3/2', '1/2', '1/2'])
        solved = dict(bundle=proof, verification=claim, result=dict(fields, status='optimal'))
        checked = dict(fields, **claim)

        def run(cmd, **kwargs):
            if cmd[1] == 'solve':
                self.assertEqual(cmd[2].read_bytes(), path.read_bytes())
                cmd[-1].write_bytes(encode(proof))
                return CompletedProcess(cmd, 0, encode(solved))
            self.assertEqual(cmd, ['trusted-checker', '-'])
            self.assertEqual(decode(kwargs['input']), proof)
            return CompletedProcess(cmd, 0, encode(checked))

        def attempt():
            return native.attempt('candidate', 'trusted-checker', path, {}, 10)

        with patch.object(native.subprocess, 'run', side_effect=run):
            row = attempt()
            self.assertEqual((row['status'], row['objective'], row['bound']),
                             ('exact_convex_quadratic_optimal', '-35/4', '-35/4'))
            self.assertEqual(native.verify(path, row['proof'], 'trusted-checker'),
                             (row['status'], row['objective'], row['bound']))
            checked['objective'] = '999'
            self.assertEqual(attempt()['status'], 'invalid_proof')
            checked.update(fields, accepted=False)
            self.assertEqual(attempt()['status'], 'invalid_proof')
            checked.update(claim)
            proof['problem']['model']['linear']['objective'][0] = '0'
            with self.assertRaisesRegex(ValueError, 'different problem'):
                native.verify(path, proof, 'trusted-checker')
            self.assertEqual(attempt()['status'], 'invalid_proof')

    def test_unverified_attempts_keep_no_endpoints(self):
        path = ROOT / 'examples/cvrp.json'
        failures = [TimeoutExpired('solve', 10), CompletedProcess([], 1, b''),
                    CompletedProcess([], 1, b'{"result":{"status":"unknown"}}'),
                    CompletedProcess([], 0, b'{}')]
        with patch.object(native.subprocess, 'run', side_effect=failures):
            for status in ('wall_limit', 'rejected', 'no_claim', 'invalid_proof'):
                trial = native.attempt('candidate', 'trusted-checker', path, {}, 10)
                self.assertEqual(trial['status'], status)
                self.assertGreater(trial['elapsed_ns'], 0)
                self.assertTrue(all(trial[k] is None for k in ('proof', 'objective', 'bound')))


if __name__ == '__main__':
    unittest.main()
