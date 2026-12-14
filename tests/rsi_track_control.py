"""Exercise the v4 regression guard without a build, source cache or network."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
import track_control as control
import run


class Offline(unittest.TestCase):
    def setUp(self):
        self.rows = control._published()
        self.binaries = {control.SOLVER: 'a' * 64, control.CHECKER: 'b' * 64}
        self.data = control._report(self.binaries, 'c' * 64, self.rows)

    def test_matches_first_candidate(self):
        with patch.object(run, 'invoke', side_effect=AssertionError('executed a binary')):
            control.verify_control(json.loads(json.dumps(self.data)))
        rows = {r['name']: r for r in self.rows}
        self.assertEqual(len(rows), 45)
        self.assertEqual(sum(r['split'] == 'train' for r in self.rows), 23)
        self.assertEqual(rows['miplib3-flugpl']['claim'], 'no_claim')
        self.assertIsNone(rows['miplib3-flugpl']['checked_objective'])
        self.assertEqual(rows['miplib3-markshare1']['reference_error'], '103')
        self.assertEqual(rows['sfu-goldstein-price']['reference_error'], '275')

    def test_rejects_semantic_changes_even_with_fresh_digest(self):
        for key in self.rows[-1]:
            changed = deepcopy(self.rows)
            changed[-1][key] = 'changed'
            with self.subTest(field=key), self.assertRaises(ValueError):
                control.verify_control(control._report(self.binaries, 'c' * 64, changed))
        for changed in (self.rows[:-1], self.rows[::-1], self.rows[1:] + self.rows[-1:]):
            with self.assertRaises(ValueError):
                control.verify_control(control._report(self.binaries, 'c' * 64, changed))

    def test_rejects_bad_shape_metadata_and_changed_hashes(self):
        for change in (dict(rule='bland'), dict(corpus_sha256='0' * 64), dict(version='v3'),
                       dict(manifest_sha256='x'), dict(rows=None), dict(report_sha256='0' * 64),
                       dict(binaries={}), dict(binaries={**self.binaries, control.CHECKER: 'e' * 64}),
                       dict(seconds=9), dict(path='/tmp/example')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                control.verify_control({**self.data, **change})
        with self.assertRaises(ValueError):
            control.verify_control(None)


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.build = Path(tmp.name).resolve()
        lab, checker = self.build / control.SOLVER, self.build / control.CHECKER
        lab.write_bytes(b'fake lab')
        checker.write_bytes(b'fake checker')
        sources = dict(original={}, baseline={}, candidate={})
        sources_patch = patch.object(control, 'SOURCES', run.manifest_digest(sources))
        sources_patch.start()
        self.addCleanup(sources_patch.stop)
        self.meta = dict(**sources, version='v4', defaults={lab.name: run.digest(lab)},
                         binaries={'candidate': run.digest(lab), checker.name: run.digest(checker)})
        for i, field in enumerate(('v1_patch_sha256', 'v2_patch_sha256', 'baseline_patch_sha256', 'patch_sha256'), 1):
            self.meta[field] = run.digest(ROOT / f'tools/rsi/candidates/search-v{i}.patch')
        (self.build / 'manifest.json').write_text(json.dumps(self.meta))

    def test_manifest_and_binary_rejection_before_running(self):
        with patch.object(run, 'select_cases', side_effect=AssertionError('manifest check was skipped')):
            for changes in (dict(version='v3'), dict(original={'fake': 'source'}),
                            dict(defaults={}), dict(patch_sha256='c' * 64), {}):
                (self.build / 'manifest.json').write_text(json.dumps({**self.meta, **changes}))
                if not changes:
                    (self.build / control.CHECKER).write_bytes(b'changed checker')
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    control.run_control(self.build, self.build)

    def test_replay_protects_all_inputs_and_drops_timings(self):
        rows = control._published()
        manifest = [{k: r[k] for k in ('name', 'split', 'semantic_sha256')} for r in rows]
        splits = {s: [dict(name=r['name'], model={}) for r in rows if r['split'] == s]
                  for s in ('train', 'holdout')}

        def evaluate(solver, inputs, checker, protected, work, args):
            self.assertEqual(solver['command'], [str(self.build / control.SOLVER), '--rule', 'dantzig'])
            self.assertEqual(checker, self.build / control.CHECKER)
            self.assertEqual((args.repeats, args.corpus, len(inputs)), (1, 'combined', 45))
            for path in (checker, solver['command'][0], *(x['path'] for x in inputs)):
                self.assertEqual(protected[str(path)], run.digest(path))
            return dict(eligible=True, cases=[dict(r, reported_termination=[r['reported_termination']],
                                                   median_seconds=1, filename=str(work)) for r in rows])

        with (patch.object(run, 'select_cases', return_value=(splits, manifest)),
              patch.object(control, 'CORPUS', run.manifest_digest(manifest)),
              patch.object(run, 'evaluate', side_effect=evaluate) as replay):
            data = control.run_control(self.build, self.build)
            replay.assert_called_once()
            control.verify_control(data)
            self.assertEqual(data['rows'], rows)
            self.assertNotIn(str(self.build), json.dumps(data))


if __name__ == '__main__':
    unittest.main()
