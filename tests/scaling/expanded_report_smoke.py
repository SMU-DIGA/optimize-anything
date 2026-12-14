#!/usr/bin/env python3
"""Check denominators, numerical comparisons and reference validation."""
import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/scaling'))
import expanded_report as report
import expanded_audit as audit


class ExpandedReport(unittest.TestCase):
    def setUp(self):
        root = report.ROOT
        self.ref = report.records(root / 'reference.csv')[0]
        self.runs = [r for r in report.records(root / 'seed-0/runs.csv')
                     if r['input_sha256'] == self.ref['input_sha256']]

    def test_incomplete_or_mixed(self):
        self.assertEqual(len(self.runs), 10)
        with self.assertRaises(ValueError):
            report.summarize(self.runs[:-1], self.ref)
        side = self.runs[0]['solver']
        self.runs[0].update(outcome='timeout', objective='')
        result = report.summarize(self.runs, self.ref)
        self.assertEqual(result[side], 'mixed')
        self.assertEqual(result[side + '_proofs'], 4)
        self.assertEqual(result[side + '_median_ms'], '')

    def test_refusal_requires_matching_dimensions(self):
        run = next(r for r in report.records(report.ROOT / 'seed-41/runs.csv')
                   if r['solver'] == 'baseline' and r['family'] == 'path' and r['n'] == '128')
        audit.check_row(None, run, 2000, {})
        with self.assertRaises(ValueError):
            audit.check_row(None, dict(run, solver='candidate'), 2000, {})

    def test_reference_must_match(self):
        valid = report.summarize(self.runs, self.ref)
        self.assertEqual(valid['candidate_proofs'], 5)
        for key, value in [('objective', '0'), ('input_sha256', 'bad'), ('tolerance', '0.5'),
                           ('max_violation', 'nan'), ('status', 'error'), ('objective_error', '0.1')]:
            ref = copy.copy(self.ref)
            ref[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                report.summarize(self.runs, ref)


if __name__ == '__main__':
    unittest.main()
