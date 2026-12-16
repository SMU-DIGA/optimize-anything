"""Rebuild paired scores and reject changed component reports."""
import csv
from fractions import Fraction
from pathlib import Path
from statistics import median
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import ablation42 as ab


class Bounds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = list(ab.inputs())
        cls.blob = (ab.PUBLIC / ab.ARCHIVE).read_bytes()
        cls.lines = ab.gzip.decompress(cls.blob).splitlines(keepends=True)

    def test_exact_replay_and_scores(self):
        files = ab.report(self.panel, self.blob)
        for name, raw in files.items():
            self.assertEqual((ab.PUBLIC / name).read_bytes(), raw)
        info = ab.decode(files['ablation.json'])
        records = list(csv.DictReader(files['ablation.csv'].decode().splitlines()))
        self.assertTrue(info['diagnostic_only'])
        self.assertEqual((len(records), info['trials']), (32, 96))
        self.assertEqual(ab.digest(self.blob), '581140b82b0b9b4e1dbd68e2b89828a7a3bcccebacc4fb9eb1e603eee09f961e')
        example = next(r for r in records if r['name'] == 'backbone-3')
        self.assertEqual([example[s+'_gap_pct'] for s in ('v41', *ab.STAGES)],
                         ['59.554803', '20.572454', '6.595169', '5.194269'])
        self.assertEqual([sum(Fraction(r[s+'_proposed']) < Fraction(r['v41_lower']) for r in records)
                          for s in ab.STAGES], [5, 5, 3])
        for group, size in (('all', 32), ('transfer', 20), ('stress', 12)):
            rows = [r for r in records if group == 'all' or r['panel'] == group]
            self.assertEqual(len(rows), size)
            result = info['all'] if group == 'all' else info['by_panel'][group]
            for stage in ab.STAGES:
                gaps, deltas = [], []
                for r in rows:
                    lower, upper = Fraction(r['v41_lower']), Fraction(r['upper'])
                    trial = r[stage+'_proposed']
                    final = Fraction(r[stage+'_lower'])
                    self.assertEqual(final, max(lower, Fraction(trial)) if trial else lower)
                    self.assertLessEqual(final, upper)
                    divisor = max(1, abs(upper))
                    gaps.append(100*(upper-final)/divisor)
                    deltas.append(100*(lower-final)/divisor)
                score = result[stage]
                self.assertEqual(score['median_gap_pct'], round(float(median(gaps)), 6))
                self.assertEqual(score['median_change_pp'], round(float(median(deltas)), 6))
                self.assertEqual(score['wins'], sum(x < 0 for x in deltas))
                self.assertEqual(score['optimal'], gaps.count(0))
                self.assertEqual(score['tight'], sum(x <= 1 for x in gaps))

    def test_refuse_missing_trial_changed_budget_and_invalid_evidence(self):
        for data in (self.lines[:-1], self.lines[::-1], self.lines+[self.lines[0]]):
            with self.assertRaises(ValueError):
                ab.report(self.panel, ab.gzip.compress(b''.join(data)))
        for i, line in enumerate(self.lines):
            trial = ab.decode(line)
            if trial['cert'] is None:
                continue
            meta, raw, upper, _ = self.panel[i // len(ab.STAGES)]
            damaged = dict(trial['cert'], rows=[['-1']])
            for change in (dict(stage='v41'), dict(calls=999), dict(cert=damaged)):
                with self.assertRaises(ValueError):
                    ab.verify(ab.encode(dict(trial, **change)) + b'\n', meta, raw, trial['stage'], upper)
            break
        else:
            self.fail('Missing certificate')


if __name__ == '__main__':
    unittest.main()
