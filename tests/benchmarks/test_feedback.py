"""Development set invariants and end-to-end journal checks without external data."""
import argparse
import csv
import gzip
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import feedback as panel, feedback_report as report
from tools.benchmarks.peers import decode, encode


def result(point, bound, status='certified_global_gap'):
    return dict(status=status, objective=point, bound=bound, elapsed_ns=10, proof=None)


class Feedback(unittest.TestCase):
    def test_frozen_roster_and_scopes(self):
        rows = panel.panel('all')
        self.assertEqual(len(rows), 38)
        self.assertEqual(len({c['track'] for c in rows}), 12)
        self.assertEqual(panel.panel('cli'), panel.panel('mps') + panel.panel('json'))
        self.assertEqual(rows, panel.panel('cli') + panel.panel('research'))
        self.assertEqual(len(panel.panel('milp')), 6)
        with self.assertRaises(ValueError):
            panel.panel('missing')
        with patch.object(panel, 'WALL', 10), self.assertRaises(ValueError):
            panel.panel('all')

    def test_worse_endpoints_and_direction(self):
        trials = [result('2', '0'), result('1/2', '-1')]
        self.assertEqual(report.paired(trials, 'min')['objective'], '2')
        self.assertEqual(report.paired(trials, 'min')['bound'], '-1')
        self.assertEqual(report.paired(trials, 'max')['objective'], '1/2')
        self.assertEqual(report.paired(trials, 'max')['bound'], '0')
        self.assertEqual(report.change('1/2', '2', False), 'improved')
        self.assertEqual(report.change('2', '3', True), 'worse')
        self.assertEqual(report.change('0', None, True), 'lost')
        self.assertEqual(report.change(None, '0', True), 'gained')

    def test_repeat_disagreement_and_lost_proof(self):
        case = panel.panel('milp')[0]
        runs = [dict(r, engine=e) for r, (_, e) in zip([
            result('81', '81', 'exact_integer_optimal'), result('83', '70'),
            result(None, None, 'wall_limit'), result('81', '81', 'exact_integer_optimal')
        ], panel.order(0))]
        row = report.compare(case, runs)
        self.assertIsNone(row['candidate_objective'])
        self.assertIsNone(row['time_ratio'])
        self.assertIn('optimal_lost', row['flags'])
        self.assertEqual(row['objective_by_repeat'], 'worse|lost')
        self.assertEqual(row['bound_change'], 'lost')
        runs[2].update(result('80', '80', 'exact_integer_optimal'))
        self.assertIn('conflict', report.compare(case, runs)['flags'])

    def test_collect_and_rebuild_or_reject_bad_journals(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            exe = Path(sys.executable)
            args = argparse.Namespace(command='run', scope='tsp', candidate=exe,
                                      checker=exe, baseline=exe, python=exe, output=root/'out')
            failed = result(None, None, 'rejected')
            with patch.object(panel.feedback_native, 'attempt', return_value=failed) as attempt:
                archive = panel.run(args, root, {}, monotonic_ns())
                self.assertEqual(attempt.call_count, 12)
            args.command = 'replay'
            summary, table = report.report(archive, root/'checked', args, {})
            self.assertFalse(summary['publishable'])
            self.assertTrue(summary['development_only'])
            self.assertEqual(len(summary['tracks']['tsp']['failures']), 3)
            self.assertEqual(len(list(csv.DictReader(StringIO(table)))), 3)
            card = report.scorecard(summary)
            local = card['development_feedback']
            self.assertFalse(local['publishable'])
            self.assertEqual(local['tracks']['tsp']['failed_attempts']['candidate'], {'rejected': 6})
            self.assertNotIn(b'tsp-directed-6', encode(local))
            self.assertEqual(card['final_evaluation'], decode(
                (ROOT / 'docs/scorecard/scorecard.json').read_bytes())['final_evaluation'])
            with gzip.open(archive) as fh:
                header, *groups = map(decode, fh)
            first, *rest = groups
            r, *others = first
            for broken in [rest, groups + [first], [others, *rest],
                           [[dict(r, repeat=9), *others], *rest],
                           [[dict(r, elapsed_ns=0), *others], *rest],
                           [[dict(r, objective='0'), *others], *rest],
                           [[dict(r, name='swapped'), *others], *rest]]:
                with gzip.open(archive, 'wb') as fh:
                    for obj in [header, *broken]:
                        fh.write(encode(obj) + b'\n')
                with self.assertRaises(ValueError), TemporaryDirectory() as staging:
                    report.report(archive, Path(staging), args, {})


if __name__ == '__main__':
    unittest.main()
