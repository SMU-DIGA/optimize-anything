"""Independent checks for the frozen v42 input family, paired gate and witness journal."""
from collections import Counter
import csv
from fractions import Fraction as F
import gzip
from pathlib import Path
from statistics import median
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import transfer42 as transfer


def record(name, group, old=80, new=85, cost=100):
    def metrics(upper, lower):
        return dict(point=upper is not None, bounded=lower is not None,
                    upper=None if upper is None else F(upper), lower=None if lower is None else F(lower),
                    tight=False, optimal=False)
    return dict(name=name, group=group, v41=metrics(100, old), v42=metrics(cost, new),
                v41_bound=transfer.base.pair(-new if new is not None else None,
                                             -old if old is not None else None, False))


class Transfer42(unittest.TestCase):
    def test_blind_panel(self):
        spec = transfer.frozen()
        self.assertEqual(spec['engines'], ('v41', 'v42', 'highs'))
        models = spec['models']
        self.assertEqual(Counter(m['group'] for m in models),
                         dict(charging=5, filtration=5, leases=5, relief=5))
        self.assertEqual(len({m['seed'] for m in models}), 20)
        previous = {m['sha256'] for m in transfer.base.frozen()['models']}
        for saved, (m, raw, point) in zip(models, transfer.generate(), strict=True):
            self.assertEqual(saved, m)
            self.assertNotIn(m['sha256'], previous)
            self.assertEqual(m['sha256'], transfer.digest(raw))
            self.assertNotIn(m['name'].encode(), raw)
            self.assertNotIn(m['seed'].encode(), raw)
            self.assertTrue(0 < m['continuous'] < len(point) == m['variables'])
        tasks = list(transfer.base.schedule(models))
        self.assertEqual({(t['name'], t['repeat']) for t in tasks},
                         {(m['name'], rep) for m in models for rep in (0, 1)})
        self.assertEqual(Counter(t['queue'] for t in tasks), {0: 20, 1: 20})
        self.assertEqual(transfer.digest(transfer.encode(tasks)), spec['schedule_sha256'])

    def test_decision_requires_breadth_retention_and_exact_improvement(self):
        a, b = record('a', 'x'), record('b', 'y')
        wins = [a, b]
        self.assertTrue(transfer.acceptance(wins)['accepted'])
        self.assertFalse(transfer.acceptance([a, dict(b, group='x')])['accepted'])
        for key in ('point', 'bounded', 'tight', 'optimal'):
            loss = dict(a, v41=dict(a['v41'], **{key: True}), v42=dict(a['v42'], **{key: False}))
            decision = transfer.acceptance([loss, b])
            self.assertFalse(decision['accepted'])
            self.assertEqual(decision['lost'][key], ['a'])
        losses = [record('c', 'x', new=79), record('d', 'y', new=79)]
        self.assertFalse(transfer.acceptance(wins+losses)['accepted'])
        tied = [record(str(i), 'z', new=80) for i in range(3)]
        self.assertFalse(transfer.acceptance(wins+tied)['accepted'])
        # A tiny but real reduction cannot disappear through display rounding.
        tiny = [record(n, n, new=80+F(1, 10**14)) for n in ('x', 'y')]
        self.assertTrue(transfer.acceptance(tiny)['accepted'])
        self.assertTrue(transfer.acceptance(wins+[record('c', 'z', cost=101)])['accepted'])
        excessive = record('c', 'z', cost=101+F(1, 10**14))
        decision = transfer.acceptance(wins+[excessive])
        self.assertFalse(decision['accepted'])
        self.assertEqual(decision['regressions_over_one_pct'], ['c'])
        new_only = record('missing', 'z', old=None, new=5)
        decision = transfer.acceptance(wins+[new_only])
        self.assertEqual(decision['shared_gaps'], 2)
        self.assertEqual(decision['median_gap_pct'], dict(v41=20, v42=15))

    def test_both_attempts_and_engine_roles(self):
        def runs(pairs):
            return [dict(status='time_limit', objective=u, bound=l, elapsed_s=2) for u, l in pairs]
        panel = [dict(name='m', group='a', constructed_cost=120)]
        samples = {('m', 'v41'): runs([(100, 80), (101, 70)]),
                   ('m', 'v42'): runs([(102, 85), (100, 90)]),
                   ('m', 'highs'): runs([(100, 85.000001), (100, 88)])}
        r, = transfer.score(panel, samples)
        self.assertEqual((r['v41_cost'], r['v41_bound'], r['highs_bound']), ('loss', 'win', 'tie'))
        self.assertEqual((r['v42']['lower'], r['v42']['upper']), (85, 102))
        self.assertEqual((r['v41']['lower'], r['v41']['upper']), (70, 101))
        stats = transfer.summarize([r])
        self.assertEqual(stats['v41_bound']['win'], 1)
        self.assertEqual(stats['shared_vs_highs']['v42']['worst_pct'], 2)
        self.assertEqual(stats['shared_vs_highs']['v41']['worst_pct'], 1)
        samples['m', 'v41'] = runs([(100, 80), (None, 90)])
        r, = transfer.score(panel, samples)
        self.assertEqual(r['v41_cost'], 'oa_only')
        self.assertFalse(transfer.acceptance([r])['accepted'])
        samples['m', 'v42'] = runs([(105, 101), (102, 90)])
        with self.assertRaisesRegex(ValueError, 'Bound contradicts'):
            transfer.score(panel, samples)

    def test_replay_and_independent_csv_gate(self):
        folder = transfer.PUBLIC
        files = transfer.report((folder/transfer.JOURNAL).read_bytes(), verify=True)
        for name, data in files.items():
            self.assertEqual(data, (folder/name).read_bytes())
        summary = transfer.decode(files[transfer.SUMMARY])
        self.assertEqual((summary['models'], summary['trials']), (20, 120))
        with (folder/transfer.RESULTS).open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 20)
        shared = [r for r in rows if r['v41_lower'] and r['v42_lower']]
        wins = [r for r in shared if F(r['v42_lower']) > F(r['v41_lower'])]
        losses = [r for r in shared if F(r['v42_lower']) < F(r['v41_lower'])]
        self.assertEqual(summary['v41_bound']['win'], len(wins))
        self.assertEqual(summary['v41_bound']['loss'], len(losses))
        retained = all(r['v41_'+key] <= r['v42_'+key] for r in rows
                       for key in ('point', 'bounded', 'optimal', 'tight'))
        costs = all(100*(F(r['v42_upper'])-F(r['v41_upper'])) <= max(1, abs(F(r['v41_upper'])))
                    for r in rows if r['v41_upper'] and r['v42_upper'])
        common = [r for r in shared if r['v41_upper'] and r['v42_upper']]
        gaps = {e: [abs(F(r[e+'_upper'])-F(r[e+'_lower']))/max(1, abs(F(r[e+'_upper'])))
                    for r in common] for e in ('v41', 'v42')}
        self.assertEqual(summary['shared_gaps'], len(common))
        expected = (retained and costs and len({r['group'] for r in wins}) >= 2 and len(wins) > len(losses)
                    and bool(common) and median(gaps['v42']) < median(gaps['v41']))
        self.assertIs(summary['accepted'], expected)

    def test_no_reordered_trial_bad_proof_or_wrong_binary(self):
        lines = gzip.decompress((transfer.PUBLIC/transfer.JOURNAL).read_bytes()).splitlines(keepends=True)
        meta = transfer.decode(lines[0])
        meta['v42']['binary_sha256'] = transfer.BASELINE
        wrong = [transfer.encode(meta)+b'\n', *lines[1:]]
        index = next(i for i in range(1, len(lines)) if transfer.decode(lines[i])['proof'])
        trial = transfer.decode(lines[index])
        trial['proof']['sha256'] = 'a'*64
        corrupt = lines.copy()
        corrupt[index] = transfer.encode(trial)+b'\n'
        for changed in (wrong, corrupt, lines[:-1], [lines[0], *lines[:0:-1]]):
            with self.assertRaises(ValueError):
                transfer.audit(gzip.compress(b''.join(changed)), verify=False)


if __name__ == '__main__':
    unittest.main()
