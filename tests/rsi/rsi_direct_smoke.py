"""Offline checks for the CLI measurements published alongside the RSI history."""
import csv
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
import direct
from reports import direct_summary as summary


class ComparisonTests(unittest.TestCase):
    def test_v4_cli_comparison(self):
        data = summary.load(ROOT / 'docs/rsi-defaults-v4.csv', summary.V4_STAGES)
        for baseline, expected in [('product', [55.62, 54.70]), ('v3', [26.32, 24.42])]:
            groups = summary.cli_changes(*data, candidate='v4', baseline=baseline)
            self.assertEqual([round(100 * c.reduction, 2) for c in groups['all']], expected)
        for build in (1, 2):
            for paired in (False, True):
                for _, _, stages, _ in direct.schedule(build, paired, summary.V4_STAGES):
                    self.assertEqual(set(stages), {'v3', 'v4'} if paired else set(summary.V4_STAGES))

    def test_cli_impact(self):
        groups = summary.cli_changes(*summary.load(ROOT / 'docs/rsi-history/rsi-defaults.csv'))
        for i, total in enumerate(groups['all']):
            heavy, other = groups['miplib3'][i], groups['other'][i]
            self.assertAlmostEqual(heavy.before + other.before, total.before)
            self.assertAlmostEqual(heavy.after + other.after, total.after)
            self.assertEqual((heavy.faster, heavy.slower), (4, 0))
            self.assertEqual((total.faster, total.slower), [(25, 20), (28, 17)][i])
            self.assertEqual(round(total.reduction * 100, 2), [41.93, 39.96][i])
            self.assertEqual(round(total.median_reduction * 100, 2), [3.21, 1.06][i])
            self.assertEqual(round(100 * heavy.saved / total.saved, 2), [95.66, 96.67][i])
            self.assertEqual(round(other.reduction * 100, 2), [6.69, 4.38][i])

    def test_schedule(self):
        for build in (1, 2):
            initial = list(direct.schedule(build, False))
            self.assertEqual(len(initial), 90)
            self.assertEqual({(entry, i) for entry, i, _, _ in initial},
                             {(entry, i) for entry in direct.ENTRY for i in range(45)})
            for entry in direct.ENTRY:
                for version in direct.STAGES:
                    self.assertEqual(sum(e == entry and stages[0] == version
                                         for e, _, stages, _ in initial), 15)
            paired = list(direct.schedule(build, True))
            self.assertEqual(len(paired), 270)
            for i in range(45):
                order = [stages for entry, n, stages, _ in paired if n == i and entry == 'oa']
                self.assertEqual(order.count(('v2', 'v3')), 3)
                self.assertEqual(order.count(('v3', 'v2')), 3)

    def reject(self, filename, change):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for file in ('rsi-defaults.csv', 'rsi-paired.csv'):
                shutil.copyfile(ROOT / 'docs/rsi-history' / file, root / file)
            with (root / filename).open(newline='') as f:
                rows = list(csv.DictReader(f))
            change(rows)
            with (root / filename).open('w', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            with self.assertRaises(ValueError):
                summary.render(root / 'rsi-defaults.csv', 'en')

    def test_broken_comparison(self):
        for change in (lambda rows: rows.pop(),
                       lambda rows: rows.append(rows[0]),
                       lambda rows: rows[0].update(median_seconds='0'),
                       lambda rows: rows[0].update(semantic_sha256='f' * 64),
                       lambda rows: rows[1].update(checked_objective='-1')):
            with self.subTest(change=change):
                self.reject('rsi-defaults.csv', change)

    def test_interleaving_and_replay(self):
        for change in (lambda rows: rows[0].update(order='2'),
                       lambda rows: rows[1].update(binary_sha256='f' * 64),
                       lambda rows: rows[1].update(claim='no_claim'),
                       lambda rows: rows[0].update(samples_seconds='[1]'),
                       lambda rows: rows.pop()):
            with self.subTest(change=change):
                self.reject('rsi-paired.csv', change)


if __name__ == '__main__':
    unittest.main()
