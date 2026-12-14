"""Independent checks for the serial schedule builder and the RCPSP verifier."""
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
import track_schedule as schedule
import schedule_audit

CACHE = ROOT / 'artifacts/rsi/tracks-schedule'
TINY = dict(durations=[0, 2, 3, 0], demands=[[0], [2], [2], [0]], capacities=[2],
            parents=[[], [0], [0], [1, 2]], seed=77)


class SchedulingTests(unittest.TestCase):
    def test_equal_search_budgets(self):
        for model in [TINY, schedule.cases()[0]['model']]:
            for search in (schedule_audit.restarts, schedule.solve):
                with patch.object(schedule, '_serial', wraps=schedule._serial) as construct:
                    proof = search(model)
                    self.assertEqual(construct.call_count, 64)
                self.assertEqual(proof, search(model))
                schedule.verify(model, proof)

    @unittest.skipUnless(all((CACHE / f).is_file() for f in schedule.FILES), 'Optional PSPLIB cache')
    def test_matched_replay(self):
        self.assertEqual(schedule_audit.generate(), schedule_audit.OUTPUT.read_text())

    def test_half_open_intervals_and_work_bound(self):
        # Both jobs require the full resource. One may start as the other ends.
        for starts in [[0, 0, 2, 5], [0, 3, 0, 5]]:
            self.assertEqual(schedule.verify(TINY, dict(starts=starts)), dict(objective='5', bound='5'))
        # The precedence path now dominates the work bound.
        parallel = dict(TINY, capacities=[5])
        self.assertEqual(schedule.verify(parallel, dict(starts=[0, 0, 0, 3])), dict(objective='3', bound='3'))

    def test_bad_schedules_and_bad_graphs(self):
        for starts in [[0, 0, 1, 4], [0, 0, 2, 4], [0, -1, 2, 5], [0, 0, 2.0, 5],
                       [0, 0, True, 5], [0, 0, 2], [0, 0, 2, 6], [1, 0, 2, 5]]:
            with self.subTest(starts=starts), self.assertRaises(ValueError):
                schedule.verify(TINY, dict(starts=starts))
        with self.assertRaises(ValueError):
            schedule.verify(TINY, dict(starts=[0, 0, 2, 5], bound='5'))
        for change in [dict(parents=[[], [2], [1], [1, 2]]), dict(parents=[[], [0], [0], [2]]),
                       dict(capacities=[1]), dict(durations=[0, 2, -1, 0]), dict(seed=False)]:
            with self.assertRaises(ValueError):
                schedule.solve(dict(TINY, **change))

    def test_fixed_budget_reproducible_and_no_worse_than_serial(self):
        for case in schedule.cases():
            m = case['model']
            initial = schedule.verify(m, schedule.solve(m, 'serial'))
            with patch.object(schedule, '_serial', wraps=schedule._serial) as construct:
                plan = schedule.solve(m, 'lns')
                checked = schedule.verify(m, plan)
                self.assertEqual(construct.call_count, 64)
            self.assertEqual(json.loads(json.dumps(plan)), schedule.solve(m, 'lns'))
            self.assertEqual(checked['bound'], initial['bound'])
            self.assertLessEqual(int(checked['bound']), int(checked['objective']))
            self.assertLessEqual(int(checked['objective']), int(initial['objective']))

    def test_cache_is_verified_and_read_only_by_default(self):
        with TemporaryDirectory() as tmp, patch.object(schedule, 'urlopen', return_value=BytesIO(b'bad')) as fetch:
            with self.assertRaises(FileNotFoundError):
                schedule.library_cases(tmp)
            fetch.assert_not_called()
            with self.assertRaises(ValueError):
                schedule.download(tmp)
            self.assertFalse(list(Path(tmp).iterdir()))
            path = Path(tmp) / 'j30.sm.zip'
            path.write_bytes(b'corrupted')
            with self.assertRaises(ValueError):
                schedule.download(tmp)
            self.assertEqual(path.read_bytes(), b'corrupted')
            fetch.assert_called_once()

    @unittest.skipUnless(all((CACHE / f).is_file() for f in schedule.FILES), 'Optional PSPLIB cache')
    def test_psplib_references_and_bounds(self):
        panel = schedule.library_cases(CACHE)
        self.assertEqual(len({case['name'] for case in panel}), 48)
        self.assertEqual(sum(case['split'] == 'holdout' for case in panel), 24)
        self.assertEqual(panel[0]['reference'], '43')
        for case in panel:
            model = case['model']
            self.assertEqual(len(model['durations']), 32)
            evidence = schedule.solve(model, 'serial')
            result = schedule.verify(model, evidence)
            self.assertLessEqual(int(result['bound']), int(case['reference']))
            self.assertLessEqual(int(case['reference']), int(result['objective']))


if __name__ == '__main__':
    unittest.main()
