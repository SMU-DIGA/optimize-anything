"""Protect the equal-work comparison against missing controls and edited counters."""
import gzip
from unittest import TestCase

from tools.benchmarks import ablation40 as ab


class Ablation(TestCase):
    def setUp(self):
        self.archive = (ab.PUBLIC / ab.WITNESSES).read_bytes()

    def test_all_levels_for_every_model(self):
        report = ab.report(self.archive)
        for name, body in report.items():
            self.assertEqual(body, (ab.PUBLIC / name).read_bytes())
        data = ab.decode(report['ablation.json'])
        for panel, n in [('pilot', 9), ('synthetic', 20)]:
            runs = data['comparisons'][panel]
            self.assertEqual(set(runs), {'off', 'interval', 'gcd', 'full'})
            for trial in runs.values():
                self.assertEqual(trial['models'], n)
                self.assertLessEqual(trial['solves'], n*data['max_lp_calls'])

    def test_counter_and_schedule_mutations(self):
        lines = gzip.decompress(self.archive).splitlines()
        for key, value in [('solves', 129), ('implied', 1), ('scans', False)]:
            row = ab.decode(lines[0])
            row['stats'][key] = value
            with self.assertRaises(ValueError):
                ab.report(gzip.compress(b'\n'.join([ab.encode(row), *lines[1:]])))
        for changed in (lines[:-1], lines[1:] + lines[:1]):
            with self.assertRaises(ValueError):
                ab.report(gzip.compress(b'\n'.join(changed)))
