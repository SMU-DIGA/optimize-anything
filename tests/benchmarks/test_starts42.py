"""Check archived costs, start selection, pairings and exact solve counts."""
import csv
from importlib.util import find_spec
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import starts42 as bench


class RestartDesign(unittest.TestCase):
    def test_selection(self):
        # A rank-1 start at distance two ties a rank-2 start at distance one.
        p = dict(integer=[True, True, False])
        rows = [[1, 1, 5], [0, 1, 2], [0, 0, 2]]
        self.assertEqual(bench.choose(p, rows), dict(best=2, diverse=1))
        self.assertEqual(bench.choose(p, [[1, 0, 1], [1, 0, 0]]), dict(best=1, diverse=1))
        self.assertEqual(bench.choose(p, [[0, 0, 90]]), dict(best=0, diverse=0))

    def test_paired_budget_and_frozen_pool(self):
        protocol = (bench.PUBLIC / bench.SPEC).read_bytes()
        self.assertEqual(bench.digest(protocol), '8ace650fed147d05cf3a815ceff838b1a0081861c7ea299639c0ca1457703c1a')
        pool = bench.frozen()
        self.assertEqual(len(list(bench.cases(pool))), 12)
        self.assertEqual(bench.PAIRS['single'], ('best', 'best'))
        self.assertEqual(bench.PAIRS['mixed'], ('best', 'diverse'))
        self.assertEqual(bench.PAIRS['swapped'], ('diverse', 'best'))
        self.assertEqual(len(set(bench.SLOTS)), 2)
        self.assertEqual(len(bench.SLOTS) * bench.CALLS, 4600)
        pool[0]['points'].reverse()
        with self.assertRaises(ValueError):
            list(bench.cases(pool))

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'Needs numerical packages')
    def test_every_actual_run_counted(self):
        p = dict(integer=[True, True, False], cost=[0, 8, 1], offset=0, lower=[0, 0, 0],
                 upper=[1, 1, 3], rows=[(1, {0: 1, 1: 1}, 1), (0, {0: -3, 2: 1}, 0)])
        with bench.count_runs() as runs:
            self.assertEqual(bench.search(p, [0, 1, 0], 42, calls=10), ['1', '0', '3'])
        self.assertEqual(len(runs), 10)


class RestartAudit(unittest.TestCase):
    def setUp(self):
        self.pool = bench.frozen()
        data = bench.gzip.decompress((bench.PUBLIC / bench.TRIALS).read_bytes())
        self.assertEqual(bench.digest(data), '756e4fdbf28705d4b30d11cb5c5f10aee161ed18d03b782e57ec04c1c1c89e00')
        self.trials = bench.decode(data)

    def test_all_original_costs_and_pairings(self):
        files = bench.report(self.pool, self.trials)
        for name, raw in files.items():
            self.assertEqual((bench.PUBLIC / name).read_bytes(), raw)
        summary = bench.decode(files['starts.json'])
        self.assertTrue(summary['diagnostic_only'])
        self.assertEqual((summary['models'], summary['distinct'], summary['pool_points']), (12, 12, 152))
        self.assertEqual(summary['slots'], 48)
        self.assertEqual(summary['calls_per_strategy'], 12*4600)
        with (bench.PUBLIC / 'starts.csv').open(newline='') as f:
            rows = list(csv.DictReader(f))
        for row in rows:
            self.assertEqual(int(row['single']), min(int(row['best_42']), int(row['best_43'])))
            self.assertEqual(int(row['mixed']), min(int(row['best_42']), int(row['diverse_43'])))
            self.assertEqual(int(row['swapped']), min(int(row['diverse_42']), int(row['best_43'])))
        for strategy, record in [('mixed', (1, 6, 5)), ('swapped', (2, 7, 3))]:
            self.assertEqual(tuple(summary[strategy][k] for k in ('wins', 'ties', 'losses')), record)

    def test_reject_changed_work_start_seed_plan_or_count(self):
        a, *rest = self.trials
        for change in (dict(calls=2299), dict(calls=2301), dict(seed=43), dict(start=-1),
                       dict(point=['-1', *a['point'][1:]])):
            with self.assertRaises(ValueError):
                bench.report(self.pool, [dict(a, **change), *rest])
        for altered in (rest, self.trials + [a], self.trials[::-1]):
            with self.assertRaises(ValueError):
                bench.report(self.pool, altered)


if __name__ == '__main__':
    unittest.main()
