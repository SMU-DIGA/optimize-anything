"""Rebuild scale diagnostics, including every failed attempt, without external data."""
import argparse
from collections import Counter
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
from tools.benchmarks import feedback as f, feedback_report as report
from tools.benchmarks.peers import decode, encode


class StratifiedFeedback(unittest.TestCase):
    def test_frozen_rosters_and_cross_sections(self):
        rows = f.panel('all', 120)
        self.assertEqual(rows, f.panel('cli', 120) + f.panel('research', 120))
        self.assertEqual(len(f.panel('cli', 120)), 90)
        self.assertEqual(len({r['sha256'] for r in rows} & {r['sha256'] for r in f.panel('all')}), 36)
        self.assertEqual(Counter(r['difficulty'] for r in rows), dict(easy=31, medium=44, hard=45))
        self.assertEqual(sum(c['boundary'] for c in rows), 4)
        for band, n in zip(f.BANDS, (37, 42, 41), strict=True):
            subset = f.panel('all', 120, band)
            self.assertEqual(len(subset), n)
            self.assertEqual(set(c['track'] for c in subset if not c['boundary']), set(f.SPLITS))
        self.assertEqual(len(f.panel('milp', 120, 'large')), 8)
        with self.assertRaises(ValueError):
            f.panel('all', 38, 'large')
        with self.assertRaises(ValueError):
            f.panel('all', 120, 'tiny')
        with patch.object(f, 'WALL', 10), self.assertRaisesRegex(ValueError, 'Changed feedback'):
            f.panel('all', 120)
        wrong = [dict(c, boundary=True) if c['track'] == 'lp' else c for c in rows]
        with self.assertRaisesRegex(ValueError, 'only limit probes'):
            f.check_split(wrong)

    def test_boundary_times_and_endpoints(self):
        cases = f.panel('convex-qp', 120, 'large')
        records = [dict(engine=e, elapsed_ns=1, status='exact_optimal', objective='0', bound='0')
                   for _, e in f.order(0)]
        table = [report.compare(dict(c, reference='0'), records) for c in cases]
        for row in table:
            self.assertEqual(row['time_ratio'], None if row['boundary'] else 1)
        stats = report.by_size(table)['large']
        self.assertEqual(stats['ordinary']['paired_objectives'], 2)
        self.assertEqual(stats['limit_probes']['paired_bounds'], 1)

    def test_difference_from_rounded_reference_and_conflicting_proofs(self):
        case = dict(f.panel('lp', 120)[0], reference='8', reference_kind='rounded_optimum')
        records = [dict(engine=e, elapsed_ns=1, status='exact_optimal', objective='9', bound='9')
                   for _, e in f.order(0)]
        self.assertEqual(report.compare(case, records)['flags'], 'reference_differs')
        exact = dict(case, reference_kind='optimal')
        self.assertIn('reference_conflict', report.compare(exact, records)['flags'])
        self.assertIsNone(report.compare(exact, records)['time_ratio'])
        competing = dict(case, reference_kind='feasible', sense='max')
        self.assertFalse(report.compare(competing, records)['flags'])
        self.assertIn('reference_conflict', report.compare(dict(competing, reference='10'), records)['flags'])
        records[0].update(objective='8', bound='8')
        mixed = report.compare(case, records)
        self.assertIn('conflict', mixed['flags'])
        self.assertIsNone(mixed['time_ratio'])

    def test_scope_replay_and_probe_accounting(self):
        with TemporaryDirectory() as tmp:
            root, exe = Path(tmp), Path(sys.executable)
            args = argparse.Namespace(command='run', scope='convex-qp', panel=120, size_band='large',
                                      baseline=exe, candidate=exe, python=exe, checker=exe, output=root/'out')
            failed = dict(status='rejected', objective=None, bound=None, proof=None, elapsed_ns=10)
            with patch.object(f.feedback_native, 'attempt', return_value=failed) as attempt:
                archive = f.run(args, root, {}, monotonic_ns())
                self.assertEqual(attempt.call_count, 12)
            args.command = 'replay'
            summary, csv_text = report.report(archive, root/'checked', args, {})
            self.assertEqual((summary['models'], summary['trials']), (3, 12))
            rows = list(csv.DictReader(StringIO(csv_text)))
            self.assertEqual([r['size_band'] for r in rows], ['large'] * 3)
            self.assertEqual(sum(r['boundary'] == 'True' for r in rows), 1)
            local = report.scorecard(summary)['development_feedback']
            self.assertEqual((local['panel'], local['size_band']), (120, 'large'))
            self.assertFalse(local['publishable'])
            self.assertNotIn(b'tight-qp-', encode(local))
            group = local['tracks']['convex-qp']
            self.assertEqual(group['failed_attempts']['candidate'], {'rejected': 6})
            band = group['by_size']['large']
            self.assertEqual(band['models'], 3)
            self.assertEqual(band['ordinary']['failed_attempts']['candidate'], {'rejected': 4})
            self.assertEqual(band['limit_probes']['failed_attempts']['candidate'], {'rejected': 2})
            with gzip.open(archive) as stream:
                header, *groups = map(decode, stream)
            changed = dict(header['environment'], packages={'numpy': 'unknown'})
            for h, data in [(dict(header, panel=38), groups), (dict(header, panel=120.0), groups),
                            (dict(header, environment=changed), groups),
                            (dict(header, size_band=None), groups), (header, groups[:-1])]:
                with gzip.open(archive, 'wb') as stream:
                    for record in [h, *data]:
                        stream.write(encode(record) + b'\n')
                with self.assertRaises(ValueError), TemporaryDirectory() as staging:
                    report.report(archive, Path(staging), args, {})

    def test_research_sources_are_bound_to_panel(self):
        sources = f.research_sources(120)
        self.assertTrue(f.research_sources().items() <= sources.items())
        self.assertIn('validation_bbob.py', sources)
        self.assertIn('feedback_research_v2.py', sources)


if __name__ == '__main__':
    unittest.main()
