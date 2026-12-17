"""Offline CLI tests. Journal fixtures exercise routing, never solver performance."""
from contextlib import redirect_stderr, redirect_stdout
import gzip
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import final_catalog as c, final_eval as cli, final_report, final_runner


class FinalEval(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root/'new'/'export'

    def invoke(self, *args, error=False):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            if error:
                with self.assertRaises(SystemExit) as failure:
                    cli.main(list(map(str, args)))
                self.assertNotEqual(failure.exception.code, 0)
                self.assertEqual(out.getvalue(), '')
                return err.getvalue()
            cli.main(list(map(str, args)))
        return json.loads(out.getvalue())

    def test_check_includes_published_archive(self):
        with patch.object(final_report, 'check_archive') as archive:
            result = self.invoke('check')
            archive.assert_called_once_with()
            self.assertEqual((result['models'], result['tracks']), (c.SIZE, len(c.TRACKS)))
            archive.side_effect = ValueError('stale archive')
            self.assertIn('stale archive', self.invoke('check', error=True))

    def test_prepare_downloads_and_verify_stays_offline(self):
        with patch.object(c, 'verify', return_value=c.COUNTS) as verify:
            for command in ('prepare', 'verify'):
                self.assertEqual(self.invoke(command)['models'], c.SIZE)
                verify.assert_called_with('all', download=command == 'prepare')
                self.invoke(command, '--track', 'lp')
                verify.assert_called_with('lp', download=command == 'prepare')

    def test_export_and_coverage_bind_every_model_in_catalog_order(self):
        # Public COCO descriptors are deterministic without the optional objective library.
        from tools.benchmarks.final_bbob import descriptors
        items = list(descriptors())
        args = ('--track', 'bbob', '--peer', 'example')
        with patch.object(c, 'sources', return_value=reversed(items)) as sources:
            result = self.invoke('export', *args, '--output', self.output)
            sources.assert_called_once_with('bbob')
        self.assertEqual((result['models'], result['trials']), (2160, 8640))
        plan = self.output/'plan.jsonl'
        self.assertEqual(len(list((self.output/'inputs').iterdir())), len(items))
        journal = self.root/'coverage.jsonl'
        with plan.open('rb') as tasks, journal.open('wb') as log:
            for i, line in enumerate(tasks):
                task = json.loads(line)
                row, raw = items[i//4]
                self.assertEqual(task['name'], row['name'])
                if i % 4 == 0:
                    self.assertEqual((self.output/task['input']).read_bytes(), raw)
                task.update(status='unsupported_format', elapsed_ns=1, evaluations=0,
                            final_target_hit=False, launch_id=f'{i:032x}', engine_version='1.0',
                            engine_sha256='0'*64, config_sha256='1'*64, input_sha256=row['sha256'])
                log.write(json.dumps(task).encode()+b'\n')
        audit = self.invoke('coverage', *args, '--journal', journal)
        self.assertEqual(audit['trials'], result['trials'])
        self.assertIs(audit['publishable'], False)
        self.invoke('coverage', *args, '--journal', plan, error=True)
        self.invoke('export', *args, '--output', self.output, error=True)
        self.assertTrue(plan.exists())

    def test_export_streams_compressed_mps_and_rejects_partial_inputs(self):
        args = ('export', '--track', 'lp', '--peer', 'highs', '--output', self.output)
        raw = b'NAME          TEST\r\nENDATA\r\n'
        source = self.root/'source.gz'
        source.write_bytes(gzip.compress(raw))
        row = dict(c.catalog('lp')[0], sha256=sha256(raw).hexdigest(), bytes=str(len(raw)))
        with patch.object(c, 'catalog', return_value=[row]):
            for invalid in ([], [(row, raw+b' ')], [(row, raw), (row, raw)]):
                with patch.object(c, 'sources', return_value=invalid):
                    self.invoke(*args, error=True)
                    self.assertFalse(self.output.exists())
            with patch.object(c, 'sources', return_value=[(row, source)]):
                self.invoke(*args)
            self.assertEqual((self.output/'inputs/00000.mps').read_bytes(), raw)

    def test_run_replays_before_writing_results_and_replay_only_prints(self):
        binary, python = self.root/'oa', self.root/'python'
        archive = self.output/'trials.jsonl.gz'
        args = ('run', '--track', 'lp', '--binary', binary, '--python', python,
                '--output', self.output, '--adaptive')
        summary, table = {'models':98}, b'name,status\n'
        with patch.object(final_runner, 'collect') as collect, \
                patch.object(final_report, 'report', return_value=(summary, table)) as report, \
                patch.object(c, 'sources', return_value=[]) as sources:
            collect.side_effect = lambda *args: self.output.mkdir(parents=True)
            self.assertEqual(self.invoke(*args), summary)
            sources.assert_called_once_with('lp')
            collect.assert_called_once_with('lp', c.catalog('lp'), [], self.output, binary, python,
                                            True, 'quick')
            report.assert_called_once_with('lp', archive, replay=True, checker=binary)
            self.assertEqual((self.output/'results.csv').read_bytes(), table)
            self.assertEqual((self.output/'summary.json').read_bytes(), c.formatted(summary))
            report.return_value = ({'replayed':True}, b'other')
            checker = self.root/'trusted'
            result = self.invoke('replay', '--track', 'lp', '--checker', checker, '--journal', archive)
            report.assert_called_with('lp', archive, replay=True, checker=checker)
            self.assertEqual(result, {'replayed':True})
            self.assertEqual((self.output/'results.csv').read_bytes(), table)
            self.assertEqual((self.output/'summary.json').read_bytes(), c.formatted(summary))

    def test_run_selects_a_frozen_time_tier(self):
        with patch.object(final_runner, 'collect') as collect, \
                patch.object(final_report, 'report', return_value=({}, b'')), \
                patch.object(c, 'sources', return_value=[]):
            collect.side_effect = lambda *args: self.output.mkdir(parents=True)
            self.invoke('run', '--track', 'milp', '--binary', 'oa', '--python', 'python',
                        '--output', self.output, '--tier', 'extended')
            self.assertEqual(collect.call_args.args[-2:], (False, 'extended'))

    def test_no_partial_track_or_unchecked_report(self):
        for args in [('verify', '--track', 'or-mknap2'), ('prepare', '--limit', '2'),
                     ('export', '--track', 'all', '--peer', 'highs', '--output', self.output),
                     ('export', '--track', 'lp', '--peer', 'oa', '--output', self.output),
                     ('replay', '--track', 'lp', '--journal', 'archive'),
                     ('run', '--track', 'tsp', '--binary', 'oa', '--python', 'python',
                      '--output', self.output),
                     ('run', '--track', 'lp', '--binary', 'oa', '--python', 'python',
                      '--output', self.output, '--tier', '7200')]:
            self.invoke(*args, error=True)
            self.assertFalse(self.output.exists())

    def test_failed_verification_preserves_journal_without_scores(self):
        def collect(*args):
            self.output.mkdir(parents=True)
            (self.output/'trials.jsonl.gz').write_bytes(b'corrupt archive')

        with patch.object(final_runner, 'collect', side_effect=collect):
            self.invoke('run', '--track', 'lp', '--binary', sys.executable, '--python', sys.executable,
                        '--output', self.output, error=True)
        self.assertEqual(list(self.output.iterdir()), [self.output/'trials.jsonl.gz'])
        invalid = self.root/'truncated.xz'
        invalid.write_bytes(b'corrupt archive')
        self.invoke('replay', '--track', 'lp', '--checker', sys.executable,
                    '--journal', invalid, error=True)


if __name__ == '__main__':
    unittest.main()
