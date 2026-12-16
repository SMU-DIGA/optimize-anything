"""Audit the v40 regression panels without a solver, internet or MPS cache."""
from pathlib import Path
import gzip
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import audit40 as audit


class Regression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blob = (audit.PUBLIC/audit.JOURNAL).read_bytes()
        cls.lines = gzip.decompress(cls.blob).splitlines(keepends=True)
        _, cls.order, _ = audit.plan('prior42')

    def test_public_outputs_and_both_panels(self):
        outputs = audit.report(self.blob)
        for name, data in outputs.items():
            self.assertEqual((audit.PUBLIC/name).read_bytes(), data)
        summary = audit.decode(outputs[audit.SUMMARY])
        self.assertEqual((summary['models'], summary['trials']), (97, 291))
        self.assertEqual((summary['cli_certificates'], summary['proofs']), (288, 109))
        for key, total, known in [('dev55', 55, 50), ('prior42', 42, 38)]:
            panel = summary[key]
            self.assertEqual((panel['trials'], panel['models'], panel['known']), (3*total, total, known))
            self.assertEqual(sum(panel['v39_cost'].values()), known)
            for metric in ('point', 'quality', 'closed', 'dual'):
                pairs = panel['v39_'+metric]
                self.assertEqual(panel['v40'][metric], pairs['shared']+len(pairs['gained']))
                self.assertEqual(panel['v39'][metric], pairs['shared']+len(pairs['lost']))
        self.assertEqual(summary['prior42']['v40']['rejected'], 1)

    def test_reordered_missing_or_wrong_binary(self):
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            audit.report(gzip.compress(b''.join(self.lines[:-1])))
        trial = audit.decode(self.lines[0])
        for line in (self.lines[1], audit.encode(dict(trial, binary='wrong'))+b'\n',
                     audit.encode(dict(trial, queue=1))+b'\n'):
            with self.assertRaisesRegex(ValueError, 'binary or schedule'):
                audit.check_trial(line, 'prior42', self.order[0], False)

    def test_mutated_witness_and_misbound_input(self):
        i = next(i for i in range(len(self.order)) if audit.decode(self.lines[i])['proof'])
        trial = audit.decode(self.lines[i])
        for proof in (dict(trial['proof'], evidence={}), dict(trial['proof'], sha256='f'*64)):
            row = dict(trial, proof=proof)
            if proof['sha256'] != trial['sha256']:
                row['proof_sha256'] = audit.digest(audit.encode(proof))
            with self.assertRaisesRegex(ValueError, 'witness or model'):
                audit.check_trial(audit.encode(row)+b'\n', 'prior42', self.order[i], False)

    def test_only_the_disputed_infeasibility_is_neutralized(self):
        models, _, _ = audit.plan('prior42')
        row, = [m for m in models if m['reference_conflict'] == 'True']
        runs = [audit.decode(line)['result'] for line in self.lines
                if audit.decode(line)['sha256'] == row['sha256']]
        result = audit.assess(row, runs)
        self.assertEqual(result['status'], '|'.join(['exact_infeasible']*3))
        self.assertFalse(result['infeasible'] or result['closed'] or result['point'])
        other = next(m for m in models if m['reference_conflict'] == 'False' and m['reference'] == 'opt')
        with self.assertRaisesRegex(ValueError, 'Reference contradiction'):
            audit.assess(other, runs)
        with self.assertRaisesRegex(ValueError, 'conflict'):
            audit.assess(dict(other, reference_conflict='True'), runs)

    def test_endpoint_on_a_late_process_is_invalid(self):
        i = next(i for i in range(len(self.order)) if audit.decode(self.lines[i])['proof'])
        trial = audit.decode(self.lines[i])
        trial['result']['elapsed_s'] = 10.001
        with self.assertRaisesRegex(ValueError, 'wall time'):
            audit.check_trial(audit.encode(trial)+b'\n', 'prior42', self.order[i], False)


if __name__ == '__main__':
    unittest.main()
