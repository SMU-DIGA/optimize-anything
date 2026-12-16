"""Freeze the v41 independent transfer test and its paired decision criteria."""
from collections import Counter
from fractions import Fraction as F
import gzip
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import transfer40, transfer41 as transfer


def record(name, group, base, candidate):
    def result(x):
        return dict(point=x is not None, upper=x, bounded=True, tight=False, optimal=False)
    return dict(name=name, group=group, v40=result(base), v41=result(candidate),
                v40_cost=transfer.pair(candidate, base, False))


def runs(upper, lower):
    return [dict(objective=upper, bound=lower, status='time_limit', elapsed_s=1)] * 2


class Transfer41(unittest.TestCase):
    def test_precommitted_mixed_panel_and_blinded_order(self):
        spec = transfer.frozen()
        self.assertEqual(Counter(row['group'] for row in spec['models']),
                         dict(dispatch=5, backbone=5, irrigation=5, campaign=5))
        self.assertEqual(len({r['seed'] for r in spec['models']}), 20)
        previous = {r['sha256'] for r in transfer40.frozen()['models']}
        self.assertFalse(previous.intersection(r['sha256'] for r in spec['models']))
        for record, (meta, raw, witness) in zip(spec['models'], transfer.generate(), strict=True):
            self.assertEqual(record, meta)
            self.assertNotIn(record['name'].encode(), raw)
            self.assertNotIn(record['seed'].encode(), raw)
            self.assertEqual(transfer.digest(raw), record['sha256'])
            self.assertEqual(len(witness), record['variables'])
            self.assertTrue(0 < record['continuous'] < record['variables'])
            self.assertGreater(record['constructed_cost'], 0)
        order = list(transfer.schedule(spec['models']))
        self.assertEqual(len(order), 40)
        self.assertEqual({(t['name'], t['repeat']) for t in order},
                         {(m['name'], i) for m in spec['models'] for i in range(2)})
        self.assertEqual(Counter(t['queue'] for t in order), {0: 20, 1: 20})
        self.assertEqual(order, list(transfer.schedule(spec['models'][::-1])))
        self.assertEqual(transfer.digest(transfer.encode(order)), spec['schedule_sha256'])

    def test_acceptance_requires_breadth_and_no_hidden_regression(self):
        left = record('a', 'group1', F(100), F(90))
        right = record('b', 'group2', F(100), F(99))
        wins = [left, right]
        self.assertTrue(transfer.acceptance(wins)['accepted'])
        self.assertFalse(transfer.acceptance([left, dict(right, group='group1')])['accepted'])
        self.assertFalse(transfer.acceptance([*wins, record('c', 'group2', 1, None),
                                             record('d', 'group3', None, 1)])['accepted'])
        for metric in ('point', 'bounded', 'tight', 'optimal'):
            changed = dict(left, v40=dict(left['v40'], **{metric: True}),
                           v41=dict(left['v41'], **{metric: False}))
            out = transfer.acceptance([changed, right])
            self.assertFalse(out['accepted'])
            self.assertEqual(out['lost'][metric], ['a'])
        # The gate is exact. A regression infinitesimally over 1% rounds to
        # 1% in the display but must still trigger rejection.
        loss = record('c', 'group2', F(100), F(101))
        self.assertTrue(transfer.acceptance([*wins, loss])['accepted'])
        excessive = record('d', 'group2', F(100), F(101) + F(1, 10**15))
        decision = transfer.acceptance([*wins, excessive])
        self.assertFalse(decision['accepted'])
        self.assertEqual(decision['regressions_over_one_pct'], ['d'])
        self.assertFalse(transfer.acceptance([*wins, loss, dict(loss, name='e')])['accepted'])

    def test_numeric_costs_and_bounds_have_opposite_directions(self):
        rows = [dict(name='first', group='demo', constructed_cost=21),
                dict(name='second', group='demo', constructed_cost=40)]
        samples = {('first', 'v40'): runs(20, 15), ('first', 'v41'): runs(19, 16),
                   ('first', 'highs'): runs(19.000001, 16.000001),
                   ('second', 'v40'): runs(None, 0), ('second', 'v41'): runs(32, 1),
                   ('second', 'highs'): runs(16, 8)}
        first, second = transfer.score(rows, samples)
        self.assertEqual((first['v40_cost'], first['v40_bound']), ('win', 'win'))
        self.assertEqual((first['highs_cost'], first['highs_bound']), ('tie', 'tie'))
        self.assertEqual((second['highs_cost'], second['highs_bound']), ('loss', 'loss'))
        self.assertEqual((first['v40_delta_pct'], second['v40_delta_pct']), (-5, None))
        report = transfer.summarize([first, second])
        self.assertEqual(report['highs_delta']['worst_pct'], 100)
        common = report['shared_vs_highs']
        self.assertEqual(common['shared'], 1)
        self.assertEqual(common['v41']['within_one_pct'], 1)
        self.assertEqual(common['v40']['within_one_pct'], 0)
        self.assertIsNone(transfer.changes([second], 'v40')['median_pct'])
        samples['first', 'v41'] = runs(21, 20)
        with self.assertRaisesRegex(ValueError, 'Bound contradicts'):
            transfer.score(rows, samples)

    def test_archive_replays_and_summary_rebuilds(self):
        blob = (transfer.PUBLIC / transfer.JOURNAL).read_bytes()
        files = transfer.report(blob, verify=True)
        for name, content in files.items():
            self.assertEqual(content, (transfer.PUBLIC / name).read_bytes())
        summary = transfer.decode(files[transfer.SUMMARY])
        self.assertEqual((summary['models'], summary['trials']), (20, 120))
        for rival in ('v40', 'highs'):
            for key, field in (('point', 'cost'), ('bounded', 'bound')):
                counts = summary[rival+'_'+field]
                self.assertEqual(sum(counts.values()), 20)
                self.assertEqual(summary['v41'][key] - summary[rival][key],
                                 counts['oa_only'] - counts['peer_only'])
            self.assertEqual(summary[rival+'_delta']['shared'], sum(
                summary[rival+'_cost'][key] for key in ('win', 'tie', 'loss')))
        for engine in transfer.ENGINES:
            for field in ('point', 'bounded', 'tight', 'optimal'):
                self.assertEqual(sum(g[engine][field] for g in summary['by_group'].values()),
                                 summary[engine][field])

    def test_wrong_executable_missing_trial_and_misbound_certificate(self):
        lines = gzip.decompress((transfer.PUBLIC / transfer.JOURNAL).read_bytes()).splitlines(keepends=True)
        meta = transfer.decode(lines[0])
        meta['runs']['v41']['binary_sha256'] = 'b'*64
        wrong = [transfer.encode(meta) + b'\n', *lines[1:]]
        index = next(i for i in range(1, len(lines)) if transfer.decode(lines[i])['proof'] is not None)
        trial = transfer.decode(lines[index])
        trial['proof']['sha256'] = 'a'*64
        corrupt = lines.copy()
        corrupt[index] = transfer.encode(trial) + b'\n'
        for changed in [wrong, lines[:-1], [lines[0]]+lines[1:][::-1], corrupt]:
            with self.assertRaises(ValueError):
                transfer.audit(gzip.compress(b''.join(changed)), verify=False)


if __name__ == '__main__':
    unittest.main()
