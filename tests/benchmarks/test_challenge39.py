"""The v39 decision uses the worst run and cannot trade feasibility for solution quality."""
from fractions import Fraction as F
import gzip
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import challenge39 as study


def run(cost, bound=None, status='time_limit'):
    return dict(objective=cost, bound=bound, status=status, elapsed_s=1.0)


class Challenge(unittest.TestCase):
    def test_must_qualify_every_time(self):
        for ref, borderline in [(100, 101), (-100, -99), (0, F(1, 100))]:
            two = [run(ref)] * 2
            self.assertTrue(study.assess(two + [run(borderline)], ref)['quality'])
            self.assertFalse(study.assess(two + [run(borderline + F(1, 10**16))], ref)['quality'])
            partial = study.assess(two + [run(None)], ref)
            self.assertFalse(partial['point'] or partial['quality'])
            self.assertEqual(partial['points'], 2)
            with self.assertRaises(ValueError):
                study.assess(two, ref)

    def test_even_one_contradiction_invalidates_the_comparison(self):
        for bad in [run(0), run(None, 40), run(None, status='infeasible'), run(12, status='optimal')]:
            with self.assertRaises(ValueError):
                study.assess([run(None), run(10), bad], F(10))
        with self.assertRaises(ValueError):
            study.assess([run(None)] * 2 + [run(0)], None)

    def test_quality_must_improve_and_coverage_must_hold(self):
        for q, p, answer in [(4, 9, False), (5, 7, False), (5, 8, True)]:
            self.assertIs(study.passes(dict(v39=dict(quality=q, point=p),
                                            highs=dict(quality=4, point=8))), answer)

    def test_published_journals_reproduce_the_entire_panel(self):
        outputs = study.report(study.PUBLIC)
        for name, raw in outputs.items():
            self.assertEqual((study.PUBLIC / name).read_bytes(), raw)
        summary = study.decode(outputs['summary.json'])
        self.assertTrue(summary['diagnostic_only'])
        self.assertFalse(summary['accepted'])
        self.assertEqual(summary['reference_conflicts'], ['neos-1223462'])
        self.assertEqual(summary['without_conflicts']['known'], 37)
        for engine in study.ENGINES:
            for field in ('quality', 'point', 'closed'):
                self.assertEqual(summary['without_conflicts'][engine][field], summary[engine][field])
        self.assertEqual((summary['models'], summary['groups'], summary['known'], summary['trials']),
                         (42, 30, 38, 378))
        for peer in ('highs', 'v38'):
            self.assertEqual(sum(summary[peer + '_cost'].values()), 38)
            for field in ('point', 'quality'):
                info = summary[peer + '_' + field]
                self.assertEqual(summary['v39'][field] - summary[peer][field],
                                 len(info['gained']) - len(info['lost']))

    def test_strict_scoring_stops_on_the_reference_conflict(self):
        models, peers = study.fresh39_deadline.archive()
        cli, _ = study.audit_cli(study.PUBLIC, list(study.fresh39.schedule(models)))
        with self.assertRaisesRegex(ValueError, 'Reference contradiction'):
            study.score(models, cli + peers)
        rows = study.score(models, cli + peers, diagnostic=True)
        disputed, = [row for row in rows if row['reference_conflict']]
        for e in ('v38', 'v39'):
            self.assertIn('exact_infeasible', disputed[e]['status'])
            self.assertFalse(disputed[e]['closed'] or disputed[e]['point'])
        self.assertEqual(sum(r['highs']['wall_limits'] for r in rows), 20)
        self.assertTrue(all(r['highs']['wall_limits'] for r in rows if r['highs_cost'] == 'oa_only'))

    def test_missing_proof_and_reordered_trials(self):
        tasks = list(study.fresh39.schedule(study.fresh39.models()))
        lines = (study.PUBLIC / study.JOURNAL).read_bytes().splitlines(keepends=True)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / study.JOURNAL).write_bytes(b''.join(lines))
            (folder / study.PROOFS).write_bytes(gzip.compress(b''))
            with self.assertRaisesRegex(ValueError, 'Missing proofs'):
                study.audit_cli(folder, tasks)
            (folder / study.JOURNAL).write_bytes(b''.join(lines[::-1]))
            with self.assertRaisesRegex(ValueError, 'Changed CLI order'):
                study.audit_cli(folder, tasks)


if __name__ == '__main__':
    unittest.main()
