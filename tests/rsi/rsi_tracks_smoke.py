"""Exercise independent selection, frozen controls and offline publication checks."""
import copy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
import tracks
from track_policy import compare, decisions


class TracksTest(unittest.TestCase):
    def test_evidence_lattice(self):
        old = tracks.outcome('4', '3')
        row = dict(track='linear', sense='min', baseline=old)
        for after, verdict in [(tracks.outcome('4', '7/2'), 'win'),
                               (tracks.outcome('3', None), 'loss'),
                               (tracks.outcome('7/2', '5/2'), 'loss'),
                               (tracks.outcome('5', '4'), 'loss'),
                               (tracks.empty('no_point'), 'loss'), (old, 'tie')]:
            self.assertEqual(compare(dict(row, candidate=after)), verdict)
        self.assertEqual(compare(dict(row, baseline=tracks.empty('size'), candidate=old)), 'extension')
        self.assertEqual(compare(dict(row, sense='max', baseline=tracks.outcome('-4', '-3'),
                                      candidate=tracks.outcome('-7/2', '-3'))), 'win')
        for invalid in (dict(row, name='bad', reference='0', candidate=old),
                        dict(row, candidate=tracks.outcome('5', '5')),
                        dict(row, candidate=tracks.empty('infeasible')),
                        dict(row, track='blackbox', budget=10, candidate=old)):
            with self.assertRaises(ValueError):
                compare(invalid)

    def test_independent_decisions(self):
        data = tracks.read_records(tracks.PUBLISHED)
        rows = tracks.derive(data, 2)
        selected = decisions(rows)
        self.assertEqual(selected['convex']['decision'], 'keep')
        self.assertGreater(selected['convex']['methods']['specialist']['holdout']['win'], 0)
        self.assertEqual(selected['nonconvex']['decision'], 'promote')
        r = next(r for r in rows if r['name'] == 'cutest-hs45')
        r['candidate'] = tracks.empty('no_point')
        changed = decisions(rows)
        self.assertEqual(changed['nonconvex']['decision'], 'keep')
        self.assertEqual(changed['combinatorial'], selected['combinatorial'])
        # A failing holdout cannot turn the runner-up into the training choice.
        for row in rows:
            if row['method'] == 'cma' and row['split'] == 'holdout':
                row['candidate'] = copy.copy(row['baseline'])
        bb = decisions(rows)['blackbox']
        self.assertEqual(bb['training_choice'], 'cma')
        self.assertIsNone(bb['retained'])

    def test_publication(self):
        report = tracks.audit(tracks.PUBLISHED, tracks.BUILD)
        self.assertEqual((report['cases'], report['comparisons']), (211, 263))
        self.assertEqual(report['regression'], dict(total=45, losses=[]))
        records = tracks.read_records(tracks.PUBLISHED)
        with self.assertRaises(ValueError):
            tracks.derive(records[:-1], 2)
        records[0]['case']['split'] = 'holdout'
        with self.assertRaises(ValueError):
            tracks.derive(records, 2)
        rows = tracks.derive(tracks.read_records(tracks.PUBLISHED), 2)
        shared = next(r for r in rows if r['name'] == 'production')
        shared['candidate'] = tracks.empty('no_point')
        self.assertEqual(tracks.regression(rows, report['control'])['losses'], ['production'])

    def test_reviewed_replay_is_limited_to_exact_sources_and_archive(self):
        current = tracks.code_inventory()
        for name in ('run', 'tracks', 'track_linear'):
            changed = {**current, f'tools/rsi/{name}.py': '0' * 64}
            with self.subTest(name=name), patch.object(tracks, 'code_inventory', return_value=changed):
                with self.assertRaisesRegex(ValueError, 'experiment code changed'):
                    tracks.audit(tracks.PUBLISHED, tracks.BUILD)
        with TemporaryDirectory() as tmp:
            raw = (tracks.PUBLISHED / 'summary.json').read_bytes()
            (Path(tmp) / 'summary.json').write_bytes(raw + b'\n')
            with self.assertRaisesRegex(ValueError, 'experiment code changed'):
                tracks.audit(Path(tmp), tracks.BUILD)

    def test_cli_and_forgery(self):
        cmd = [sys.executable, str(ROOT / 'tools/rsi/tracks.py')]
        model = str(ROOT / 'examples/production.json')
        with TemporaryDirectory() as tmp:
            proof = Path(tmp) / 'proof.json'
            proof.write_bytes(subprocess.check_output(cmd + ['solve', 'linear', model]))
            check = cmd + ['verify', 'linear', model, str(proof)]
            self.assertEqual(json.loads(subprocess.check_output(check)), dict(objective='9', bound='9'))
            value = json.loads(proof.read_text())
            value['dual'][0] = '-1'
            proof.write_text(json.dumps(value))
            self.assertNotEqual(subprocess.run(check, capture_output=True).returncode, 0)


if __name__ == '__main__':
    unittest.main()
