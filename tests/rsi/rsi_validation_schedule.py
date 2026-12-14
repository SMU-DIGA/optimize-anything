"""PSPLIB matched-prefix and expanded validation checks, offline by default."""
import csv
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
import validation_schedule as panel

schedule = panel.schedule
cache = panel.schedule_audit.PANEL


class ValidationSchedule(unittest.TestCase):
    def test_prefixes_match_independent_searches(self):
        for case in schedule.cases():
            model = case['model']
            for method, search in [('restart', panel.schedule_audit.restarts), ('lns', schedule.solve)]:
                with patch.object(schedule, 'verify', wraps=schedule.verify) as observer:
                    checkpoints = panel.trajectory(model, method)
                    self.assertEqual(observer.call_count, 64)
                self.assertEqual(list(checkpoints), [1, 4, 16, 64])
                for budget, witness in checkpoints.items():
                    with patch.object(schedule, 'LNS_BUDGET', budget):
                        self.assertEqual(witness, search(model)['starts'])

    def test_validation_does_not_trust_returned_witness_or_reference(self):
        model = schedule.cases()[0]['model']
        traces = {k: panel.trajectory(model, k) for k in panel.METHODS}
        with self.assertRaisesRegex(ValueError, 'Lower bound contradicts'):
            list(panel.compare({}, model, 0, traces))
        with self.assertRaisesRegex(ValueError, 'Contradiction'):
            list(panel.compare({}, model, 10000, traces))
        traces['lns'][16][0] = 1
        with self.assertRaisesRegex(ValueError, 'Invalid start times'):
            list(panel.compare({}, model, traces['lns'][64][-1], traces))

    def test_mixed_budget_and_missing_rows_rejected(self):
        model = schedule.cases()[0]['model']
        with patch.object(schedule, 'LNS_BUDGET', 63):
            with self.assertRaisesRegex(ValueError, 'Search trace mismatch'):
                panel.trajectory(model, 'restart')
        with self.assertRaisesRegex(ValueError, 'Incomplete schedule grid'):
            list(panel.summarize([]))

    def test_public_grid_and_summary_without_cache(self):
        with (panel.OUT / 'schedule.csv').open() as f:
            rows = [{k: v if k in ('name', 'lns_result', 'restart_starts', 'lns_starts')
                     else int(v) for k, v in row.items()} for row in csv.DictReader(f)]
        self.assertEqual(len(rows), 432 * 4)
        self.assertEqual({r['name'] for r in rows},
                         {f'j30{g}_{i}' for g in range(1, 49) for i in range(2, 11)})
        self.assertEqual(len({r['seed'] for r in rows}), 432)
        for r in rows:
            a, b = r['restart'], r['lns']
            self.assertEqual(r['lns_result'], 'win' if b < a else 'loss' if b > a else 'tie')
            self.assertTrue(r['initial_bound'] <= r['propagated_bound'] <= r['reference'] <= min(a, b))
            for key in panel.METHODS:
                times = list(map(int, r[key + '_starts'].split()))
                self.assertEqual(len(times), 32)
                self.assertEqual(times[-1], r[key])
        for name, data in panel.artifacts(rows).items():
            self.assertEqual((panel.OUT / name).read_bytes(), data.encode(), name)

    @unittest.skipUnless(all((cache / f).is_file() for f in schedule.FILES), 'Optional PSPLIB cache')
    def test_no_repeated_models_even_if_search_seeds_change(self):
        def model_key(model):
            return json.dumps({k: v for k, v in model.items() if k != 'seed'}, sort_keys=True)

        previous = {model_key(case['model']) for case in schedule.library_cases(cache)}
        expanded = {model_key(model) for _, model, _ in panel.cases(cache)}
        self.assertEqual((len(previous), len(expanded)), (48, 432))
        self.assertTrue(previous.isdisjoint(expanded))

    @unittest.skipUnless(all((cache / f).is_file() for f in schedule.FILES), 'Optional PSPLIB cache')
    def test_full_witness_replay_without_search(self):
        data = (panel.OUT / 'schedule.csv').read_text()
        with patch.object(schedule, '_serial', side_effect=AssertionError('unexpected search')):
            rows = list(panel.evaluate(cache, data))
            self.assertEqual(panel.csv_text(rows), data)
            with self.assertRaisesRegex(ValueError, 'Missing, reordered or substituted'):
                list(panel.evaluate(cache, data.replace('j301_2,', 'j301_1,', 1)))


if __name__ == '__main__':
    unittest.main()
