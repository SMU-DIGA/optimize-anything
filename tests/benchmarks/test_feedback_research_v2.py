"""V2 development research coverage, input identity and equal-budget replay."""
from collections import Counter
from importlib.util import find_spec
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main, skipUnless

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import feedback_research as old, feedback_research_v2 as research
from tools.benchmarks.peers import decode, encode


class ResearchPanel(TestCase):
    def test_strata_and_continuity(self):
        rows = research.cases()
        identities = {r['sha256'] for r in rows}
        self.assertEqual(len(rows), 30)
        self.assertEqual(len(identities), 30)
        self.assertTrue({r['sha256'] for r in old.cases()} <= identities)
        self.assertTrue(all(r['boundary'] is False for r in rows))
        jobs = [r for r in rows if r['track'] == 'scheduling']
        for n, band in [(30, 'small'), (60, 'medium'), (90, 'medium'), (120, 'large')]:
            levels = {r['difficulty'] for r in jobs if r['size'] == f'{n} jobs' and r['size_band'] == band}
            self.assertEqual(levels, {'easy', 'medium', 'hard'})
        bbob = [r for r in rows if r['track'] == 'bbob']
        self.assertEqual(Counter((r['size'], r['size_band']) for r in bbob), {
            (f'{d} dimensions', band): 3 for band, dims in [
                ('small', (2, 3)), ('medium', (5, 10)), ('large', (20, 40))] for d in dims})
        self.assertEqual(len({r['name'].split('_')[1] for r in bbob}), 18)

    def test_frozen_descriptor(self):
        rows = [r for r in research.cases() if r['track'] == 'bbob']
        with TemporaryDirectory() as tmp:
            research.stage(rows, tmp)
            for row in rows:
                raw = (Path(tmp) / (row['sha256'] + '.research')).read_bytes()
                f, d, i = research.descriptor(raw)
                self.assertEqual(row['name'], f'bbob_f{f:03d}_i{i:02d}_d{d:02d}')
            for change in [dict(instance=1), dict(function=23.0), dict(dimension=20),
                           dict(id='bbob_f023_i80_d40', instance=80), dict(coco_experiment='2.8.1')]:
                with self.assertRaisesRegex(ValueError, 'BBOB'):
                    research.descriptor(encode(dict(decode(raw), **change)) + b'\n')

    @skipUnless((ROOT / 'artifacts/benchmarks/psplib/j120.sm.zip').is_file()
                and (ROOT / 'artifacts/rsi/tracks-schedule/j30.sm.zip').is_file(),
                'Requires cached PSPLIB sources')
    def test_project_loads(self):
        rows = [r for r in research.cases() if r['track'] == 'scheduling']
        with TemporaryDirectory() as tmp:
            research.stage(rows, tmp)
            for row in rows:
                raw = (Path(tmp) / (row['sha256'] + '.research')).read_bytes()
                project = old._schedule(raw, 19)
                finish = []
                for t, preds in zip(project['durations'], project['parents']):
                    finish.append(t + max((finish[j] for j in preds), default=0))
                load = max(sum(t * q[k] for t, q in zip(project['durations'], project['demands'])) / cap
                           for k, cap in enumerate(project['capacities'])) / finish[-1]
                self.assertEqual(round(load, 3), research.PROJECTS[row['name']])
                self.assertEqual(row['difficulty'], 'easy' if load < 0.5 else 'medium' if load <= 1 else 'hard')

    @skipUnless(find_spec('cocoex'), 'Requires the COCO environment')
    def test_high_dimension_budget_and_replay(self):
        rows = research.cases()
        with TemporaryDirectory() as tmp:
            for d in (20, 40):
                row = next(r for r in rows if r['size'] == f'{d} dimensions')
                research.stage([row], tmp)
                path = Path(tmp) / (row['sha256'] + '.research')
                for engine in ('baseline', 'candidate'):
                    trial = research.attempt(engine, row, path, None, 30, sys.executable, repeat=1)
                    self.assertEqual(trial['status'], 'verified_point')
                    self.assertIsNone(trial['bound'])
                    proof = trial['proof']
                    self.assertEqual(proof['seed'], 43)
                    self.assertEqual(proof['evidence']['evaluations'], 100 * d)
                    self.assertEqual(len(proof['evidence']['point']), d)
                for change in [dict(evaluations=100*d+1), dict(objective='9999999')]:
                    tampered = dict(proof, evidence=dict(proof['evidence'], **change))
                    with self.assertRaisesRegex(ValueError, 'replay'):
                        research.verify(row, path, tampered, sys.executable)


if __name__ == '__main__':
    main()
