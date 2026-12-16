"""Regression checks for frozen synthetic application transfers."""
from collections import Counter
from fractions import Fraction
import gzip
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import transfer40 as transfer


class Transfer(unittest.TestCase):
    def test_generator_and_prespecified_coverage(self):
        spec = transfer.frozen()
        self.assertEqual(Counter(row['group'] for row in spec['models']),
                         dict(roster=5, freight=5, factory=5, blending=5))
        self.assertEqual(len({r['seed'] for r in spec['models']}), 20)
        for record, (meta, raw, witness) in zip(spec['models'], transfer.generate(), strict=True):
            self.assertEqual(record, meta)
            self.assertNotIn(record['name'].encode(), raw)
            self.assertEqual(transfer.digest(raw), record['sha256'])
            self.assertEqual(len(witness), record['variables'])
            self.assertTrue(100 <= len(witness) <= 1000)
            self.assertIn(b'\n E  ', raw)
            self.assertEqual(record['continuous'] > 0, record['group'] in ('factory', 'blending'))
        order = list(transfer.schedule(spec['models']))
        self.assertEqual(len(order), 40)
        self.assertEqual({(t['name'], t['repeat']) for t in order},
                         {(m['name'], i) for m in spec['models'] for i in (0, 1)})
        self.assertEqual(Counter(t['queue'] for t in order), {0: 20, 1: 20})
        self.assertEqual(order, list(transfer.schedule(spec['models'][::-1])))

    def test_both_runs_required_and_worst_endpoints_combined(self):
        def run(upper, lower):
            return dict(objective=upper, bound=lower, status='time_limit', elapsed_s=0.5)

        poor = transfer.assess([run(99, 98), run(100, 99)])
        self.assertEqual((poor['upper'], poor['lower'], poor['tight']), (100, 98, False))
        close = transfer.assess([run(100, 99), run(100, 100)])
        self.assertTrue(close['tight'])
        partial = transfer.assess([run(0, 0), run(None, 0)])
        self.assertEqual((partial['points'], partial['point'], partial['bounded']), (1, False, True))
        self.assertFalse(partial['tight'])
        with self.assertRaises(ValueError):
            transfer.assess([run(1, 1)])

    def test_exact_cli_tie_numerical_peer_tie_and_missing_values(self):
        exact = Fraction(-1)
        for numerical, expected in [(True, 'tie'), (False, 'loss')]:
            self.assertEqual(transfer.pair(exact + Fraction(1, 10**6), exact, numerical), expected)
        for a, b, expected in [(1, 2, 'win'), (None, 0, 'peer_only'),
                               (0, None, 'oa_only'), (None, None, 'neither')]:
            self.assertEqual(transfer.pair(a, b, False), expected)

    def test_peer_cannot_return_an_endpoint_after_deadline(self):
        model = dict(family='mip', name='check', variables=5, constraints=3)
        trial = dict(engine='highs', proof=None,
                     result=dict(elapsed_s=10.01, objective=8, bound=8, status='optimal'))
        result = transfer.normalized(model, trial)
        self.assertEqual((result['status'], result['objective'], result['bound']), ('wall_limit', None, None))
        self.assertEqual(trial['result']['objective'], 8)

    def test_archive_replays_on_regenerated_inputs(self):
        blob = (transfer.PUBLIC / transfer.JOURNAL).read_bytes()
        files = transfer.report(blob, verify=True)
        for name, content in files.items():
            self.assertEqual(content, (transfer.PUBLIC / name).read_bytes())
        summary = transfer.decode(files[transfer.SUMMARY])
        self.assertEqual((summary['models'], summary['trials']), (20, 120))
        for rival in ('v39', 'highs'):
            costs = summary[rival+'_cost']
            self.assertEqual(sum(costs.values()), 20)
            self.assertEqual(summary['v40']['point'] - summary[rival]['point'],
                             costs['oa_only'] - costs['peer_only'])
        for engine in transfer.ENGINES:
            self.assertEqual(sum(g[engine]['point'] for g in summary['by_group'].values()),
                             summary[engine]['point'])

    def test_missing_reordered_or_misbound_attempt(self):
        lines = gzip.decompress((transfer.PUBLIC / transfer.JOURNAL).read_bytes()).splitlines(keepends=True)
        index = next(i for i in range(1, len(lines)) if transfer.decode(lines[i])['proof'] is not None)
        trial = transfer.decode(lines[index])
        trial['proof']['sha256'] = 'a'*64
        corrupt = lines.copy()
        corrupt[index] = transfer.encode(trial) + b'\n'
        for changed in [lines[:-1], [lines[0]]+lines[1:][::-1], corrupt]:
            with self.assertRaises(ValueError):
                transfer.audit(gzip.compress(b''.join(changed)), verify=False)


if __name__ == '__main__':
    unittest.main()
