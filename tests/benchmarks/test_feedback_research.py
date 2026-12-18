"""Offline checks for the research-only portion of the development panel."""
from collections import Counter
from importlib.util import find_spec
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main, skipUnless

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import feedback_research as research


class ResearchPanel(TestCase):
    def test_coverage(self):
        panel = research.cases()
        self.assertEqual(len({r['sha256'] for r in panel}), 8)
        self.assertEqual(Counter(r['suite'] for r in panel),
                         {'psplib-j30': 1, 'psplib-j60': 1, 'psplib-j90': 1,
                          'psplib-j120': 1, 'coco-bbob': 4})
        self.assertEqual(Counter(r['reference_kind'] for r in panel),
                         {'optimal': 2, 'feasible': 2, 'unknown': 4})
        with TemporaryDirectory() as tmp:
            for rows in ([panel[0]] * 2, [dict(panel[0], reference='0')]):
                with self.assertRaisesRegex(ValueError, 'research case'):
                    research.stage(rows, tmp)

    def test_schedule_replay(self):
        # Minimal .sm layout with one real job, independent of the PSPLIB cache.
        lines = [''] * 33
        lines[5] = 'jobs : 3'
        lines[18:21] = ['1 1 1 2', '2 1 1 3', '3 1 0']
        lines[25:28] = ['1 1 0 0', '2 1 7 1', '3 1 0 0']
        lines[-2] = '1'
        raw = ('\n'.join(lines) + '\n').encode()
        case = dict(track='scheduling', sha256=research.digest(raw))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'input.research'
            path.write_bytes(raw)
            for rep, engine in enumerate(('baseline', 'candidate')):
                trial = research.attempt(engine, case, path, None, 10, sys.executable, rep)
                self.assertEqual(trial['status'], 'verified_point')
                self.assertEqual((trial['objective'], trial['bound']), ('7', '7'))
                proof = trial['proof']
                self.assertEqual(proof['seed'], (19, 43)[rep])
                with self.assertRaisesRegex(ValueError, 'evidence'):
                    research.verify(case, path, proof, sys.executable, repeat=1-rep)
                proof['evidence']['starts'][-1] = 0
                with self.assertRaisesRegex(ValueError, 'replay'):
                    research.verify(case, path, proof, sys.executable)

    @skipUnless(find_spec('cocoex'), 'Requires the COCO environment')
    def test_fresh_bbob_evaluation(self):
        case = next(r for r in research.cases() if r['track'] == 'bbob')
        with TemporaryDirectory() as tmp:
            research.stage([case], Path(tmp))
            path = Path(tmp) / (case['sha256'] + '.research')
            trial = research.attempt('candidate', case, path, None, 10, sys.executable)
            self.assertEqual(trial['status'], 'verified_point')
            self.assertIsNone(trial['bound'])
            proof = trial['proof']
            self.assertEqual(proof['evidence']['evaluations'], 200)
            proof['evidence']['objective'] = '123456789'
            with self.assertRaisesRegex(ValueError, 'replay'):
                research.verify(case, path, proof, sys.executable)


if __name__ == '__main__':
    main()
