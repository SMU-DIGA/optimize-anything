"""Offline checks of paired RSI quality and timing statistics."""
from decimal import Decimal
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.rsi.reports import timing


def runs(solve, check=1):
    return [timing.Trial(i, True, True, False, Decimal(solve), Decimal(check)) for i in range(1, 5)]


class Timing(unittest.TestCase):
    def test_archived_panels_and_published_csv(self):
        records = timing.rows()
        self.assertEqual(timing.csv_bytes(records), timing.OUTPUT.read_bytes())
        self.assertEqual(len(records), 21)
        pairs = [(180, 133, 145), (27, 4, 18), (60, 32, 46), (20, 8, 19),
                 (60, 12, 60), (20, 20, 20), (20, 2, 18)]
        for i, (n, old, new) in enumerate(pairs):
            before, after = records[2*i:2*i+2]
            self.assertEqual((before['proved'], after['proved']), (old, new))
            for r in (before, after):
                self.assertEqual((r['criterion'], r['n'], r['common']), ('proved', n, old))
                self.assertIsNone(r['reported_optimal'])
        self.assertEqual(records[0]['solve_ms'], 6.982)
        self.assertEqual(records[1]['total_ms'], 6.520)
        self.assertEqual(records[13]['total_p90_ms'], 242.624)

    def test_peers_distinguish_reported_optima_and_checked_solutions(self):
        records = timing.rows()
        lp = [r for r in records if r['panel'] == 'v9-netlib']
        published = json.loads((timing.DOCS / 'rsi-v9/summary.json').read_bytes())['shared_lp_ms']
        self.assertEqual([r['engine'] for r in lp], ['v9', 'copt', 'highs'])
        for r in lp:
            self.assertEqual((r['common'], r['criterion']), (27, 'checked'))
            self.assertEqual(r['solve_ms'], published[r['engine']]['elapsed_s'])
            self.assertEqual(r['check_ms'], published[r['engine']]['check_s'])
        mip = [r for r in records if r['panel'] == 'v10-miplib']
        self.assertEqual([r['engine'] for r in mip], ['v8', 'v10', 'copt', 'highs'])
        self.assertEqual([r['proved'] for r in mip], [1, 1, None, None])
        self.assertEqual([r['reported_optimal'] for r in mip], [None, None, 1, 0])
        self.assertTrue(all(r['common'] == r['checked'] == 6 for r in mip))

    def test_sum_only_within_a_repeat(self):
        attempts = runs(1)
        attempts[0] = attempts[0]._replace(solve=Decimal(101))
        attempts[1] = attempts[1]._replace(check=Decimal(101))
        row, = timing.summarize('test', ('a',), {'x'}, {('x', 'a'): attempts})
        self.assertEqual((row['solve_ms'], row['check_ms'], row['total_ms']), (1, 1, 52))

    def test_nearest_rank_and_common_panel_exclude_partial_success(self):
        engines = ('a', 'b')
        names = set(range(1, 12))
        groups = {(name, e): runs(name) for name in names for e in engines}
        for name in names:
            groups[name, 'a'][0] = groups[name, 'a'][0]._replace(solve=Decimal(1000))
        groups[11, 'b'][3] = groups[11, 'b'][3]._replace(proved=False)
        a, b = timing.summarize('test', engines, names, groups)
        self.assertEqual((a['proved'], b['proved'], b['checked']), (11, 10, 11))
        for row in (a, b):
            self.assertEqual((row['n'], row['common']), (11, 10))
            self.assertEqual((row['solve_ms'], row['solve_p90_ms']), (5.5, 9))

    def test_corrupt_clocks_repeats_and_journal(self):
        for bad in (dict(repeat=2), dict(solve=Decimal('NaN')), dict(check=Decimal('-1'))):
            attempts = runs(5)
            attempts[0] = attempts[0]._replace(**bad)
            with self.assertRaises(ValueError):
                timing.summarize('test', ('a',), {'x'}, {('x', 'a'): attempts})
        with TemporaryDirectory() as directory:
            folder = Path(directory) / 'rsi-v5'
            folder.mkdir()
            (folder / 'summary.json').write_text('{}')
            (folder / 'paired.csv').write_text('truncated')
            with self.assertRaisesRegex(ValueError, 'Changed v5 measurements'):
                timing.archive(folder)


if __name__ == '__main__':
    unittest.main()
