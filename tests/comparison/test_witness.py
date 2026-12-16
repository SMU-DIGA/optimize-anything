"""The CLI archive can be tested offline with a two-trial rational LP."""
import gzip
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/benchmarks'))
import gap_witnesses as archive

# Minimize X subject to 3 X >= 1.
MODEL = b'NAME T\nROWS\n N OBJ\n G CUT\nCOLUMNS\n X OBJ 1 CUT 3\nRHS\n R CUT 1\nENDATA\n'
SHA = archive.cli.digest(MODEL)
PROOF = dict(format='oa-mps-1', sha256=SHA, evidence=dict(point=['1/3'], prices=['1/3']))


class WitnessArchive(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.logs = Path(tmp.name)
        self.output = self.logs / 'published'
        panel = {('lp', 'third'): dict(family='lp', name='third', sha256=SHA)}
        for module, method, data in [(archive.gap_copt, 'panel', panel),
                                     (archive.cli, 'models', {('lp', 'third'): SHA})]:
            stub = patch.object(module, method, return_value=data)
            stub.start()
            self.addCleanup(stub.stop)
        self.write(0)
        self.write(1)

    def write(self, repeat, **changes):
        row = dict(family='lp', name='third', repeat=repeat, queue=repeat, sha256=SHA,
                   binary=archive.RELEASE['binary_sha256'], status='exact_optimal',
                   elapsed_s=0.5, proof=PROOF, info=['1/3', '1/3'])
        row.update(changes)
        path = self.logs / f'lp-third-{repeat}.json.gz'
        path.write_bytes(gzip.compress(archive.cli.encode(row)))

    def test_shared_proof_replays_once_and_damaged_bytes_fail_offline(self):
        rows = archive.publish(self.logs, self.output)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['proof'], rows[1]['proof'])
        path = self.output / archive.PROOFS
        self.assertEqual(gzip.decompress(path.read_bytes()), archive.cli.encode(PROOF) + b'\n')
        with patch.object(archive.cli, 'read_model', return_value=MODEL) as read:
            self.assertEqual(archive.check(self.output, replay=True), rows)
            read.assert_called_once_with('lp', 'third', SHA)
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, 'digest'):
            archive.check(self.output)

    def test_replay_catches_consistently_misreported_objective(self):
        for repeat in range(2):
            self.write(repeat, info=['2/3', '2/3'])
        archive.publish(self.logs, self.output)
        with patch.object(archive.cli, 'read_model', return_value=MODEL):
            with self.assertRaisesRegex(ValueError, 'Replay mismatch'):
                archive.check(self.output, replay=True)

    def test_wrong_queue_binary_and_conflicting_shared_claim_are_rejected(self):
        for change in [dict(queue=0), dict(binary='0' * 64), dict(info=['0', '0']), dict(proof=None)]:
            with self.subTest(change=change):
                self.write(1, **change)
                with self.assertRaises(ValueError):
                    archive.publish(self.logs, self.output)

    def test_rejection_reason_excludes_private_path(self):
        self.write(1, status='rejected', proof=None, info='/private/example/input.mps exceeds 16 MiB')
        rows = archive.publish(self.logs, self.output)
        self.assertEqual(rows[1]['result']['reason'], 'file_limit')
        self.assertNotIn(b'/private', (self.output / archive.TRIALS).read_bytes())


if __name__ == '__main__':
    unittest.main()
