"""Verify a HiGHS-only follow-up without changing the frozen ten-second comparison."""
from collections import Counter
import csv
from fractions import Fraction as F
from pathlib import Path
from statistics import mean
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import reserve55 as check


class Reserve55(unittest.TestCase):
    def test_full_allowance_and_watchdog(self):
        model = dict(variables=100, constraints=10)
        trial = dict(status='time_limit', elapsed_s=10.25, setup_s=0.18, internal_s=10.,
                     rows=10, cols=100, integer=True, objective=-500, bound=-515, nodes=100)
        self.assertEqual(check.normalized(model, trial), trial)
        for key, value in [('internal_s', 8.7), ('setup_s', 0), ('rows', 5), ('nodes', -1),
                           ('status', 'optimal'), ('objective', float('inf'))]:
            with self.assertRaises(ValueError):
                check.normalized(model, dict(trial, **{key: value}))
        with self.assertRaises(ValueError):
            check.normalized(model, dict(status='wall_limit', elapsed_s=10.25))
        for late in (dict(status='wall_limit', elapsed_s=15.), dict(trial, elapsed_s=15.01)):
            answer = check.normalized(model, late)
            self.assertEqual((answer['status'], answer['objective'], answer['bound']),
                             ('wall_limit', None, None))

    def test_original_unchanged_and_full_allowance_recalculated(self):
        blob = (check.PUBLIC/check.JOURNAL).read_bytes()
        self.assertEqual(check.digest(blob), check.ARCHIVE)
        files = check.report(blob)
        for filename, body in files.items():
            self.assertEqual(body, (check.PUBLIC/filename).read_bytes())
        result = check.decode(files['reserve.json'])
        original = check.decode((check.PUBLIC/check.panel.SUMMARY).read_bytes())
        self.assertTrue(result['diagnostic_only'])
        spec = result['protocol']
        self.assertEqual(spec['original_trials'], original['sha256'][check.panel.JOURNAL])
        self.assertEqual((spec['internal_seconds'], spec['wall_seconds'], spec['threads'],
                          spec['queues'], spec['repeats']), (10, 15, 1, 2, 2))
        self.assertEqual(result['v55'], original['v55'])
        self.assertEqual(result['highs_wall'], original['highs'])
        records = [check.decode(line) for line in blob.splitlines()[1:]]
        self.assertEqual((result['models'], result['trials'], len(records)), (12, 24, 24))
        self.assertEqual(result['beyond_original_wall'], sum(r['result']['elapsed_s'] > 10 for r in records))
        with (check.PUBLIC/'reserve.csv').open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        gaps = []
        for row in rows:
            runs = [r['result'] for r in records if r['name'] == row['name']]
            self.assertEqual(len(runs), 2)
            for key, field, aggregate in [('objective', 'upper', max), ('bound', 'lower', min)]:
                values = [F(str(r[key])) for r in runs if r['elapsed_s'] <= 15 and r.get(key) is not None]
                self.assertEqual(row['highs_full_'+field], str(aggregate(values)) if len(values) == 2 else '')
            if row['highs_full_upper'] and row['highs_full_lower']:
                u, b = F(row['highs_full_upper']), F(row['highs_full_lower'])
                gaps.append(100*abs(u-b)/max(1, abs(u)))
        self.assertEqual(result['highs_full']['mean_gap_pct'], round(float(mean(gaps)), 6) if gaps else None)
        for key in ('cost', 'bound'):
            self.assertEqual(result['v55_vs_wall_'+key], original['highs_'+key])
            field = 'v55_vs_full_'+key
            self.assertEqual(Counter(r[field] for r in rows), Counter(result[field]))

    def test_changed_schedule_and_limits_rejected(self):
        lines = (check.PUBLIC/check.JOURNAL).read_bytes().splitlines(keepends=True)
        meta = check.decode(lines[0])
        meta['protocol']['internal_seconds'] = 8.7
        wrong = [check.encode(meta)+b'\n', *lines[1:]]
        for changed in (wrong, lines[:-1], [lines[0], *lines[:0:-1]]):
            with self.assertRaises(ValueError):
                check.report(b''.join(changed))


if __name__ == '__main__':
    unittest.main()
