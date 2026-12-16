"""Check the v43 public conversion, reference guard and paired lower-bound gate."""
from collections import Counter
import csv
from fractions import Fraction as F
import gzip
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import external43 as ext


class Public43(unittest.TestCase):
    def test_frozen_panel(self):
        spec = ext.frozen()
        self.assertEqual(spec['cli_options'], {'v42': [], 'v43': ['--tree']})
        models = spec['models']
        self.assertEqual(Counter(m['group'] for m in models), dict(cap=4, gap=5, mknap=7))
        self.assertEqual(sum(m['continuous'] > 0 for m in models), 4)
        order = list(ext.base.schedule(models))
        self.assertEqual(Counter(t['queue'] for t in order), {0: 16, 1: 16})
        self.assertEqual({(t['name'], t['repeat']) for t in order},
                         {(m['name'], rep) for m in models for rep in (0, 1)})
        with (ROOT/'docs/benchmarks/mip.csv').open(newline='') as stream:
            original = {r['sha256'] for r in csv.DictReader(stream)}
        self.assertEqual(len({m['sha256'] for m in models}-original), 16)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'source').mkdir()
            (root/'source/cap41.txt').write_text('truncated')
            with self.assertRaisesRegex(ValueError, 'Wrong source'):
                ext.source(root, 'cap41')

    def test_transpose_sense_decimal_and_integrality(self):
        sys.path.insert(0, str(ROOT/'tools/rsi'))
        from milp.model import parse

        def model(group, text, ref):
            (cost, n, rows, printed), = ext.convert(group, text, [ref])
            self.assertEqual(F(printed), F(ref if group == 'cap' else -ref))
            return parse(ext.write_mps(cost, n, rows))

        cap = model('cap', '2 2 10 4.5 20 8 7 2 3 8 3.25 6', '9.75')
        self.assertEqual(cap['cost'], [F('4.5'), 8, 2, 3, F('3.25'), 6])
        self.assertEqual(cap['integer'], [True, True, False, False, False, False])
        self.assertEqual(cap['rows'], [(1, {2: 1, 3: 1}, 1), (1, {4: 1, 5: 1}, 1),
                                       (None, {0: -10, 2: 7, 4: 8}, 0),
                                       (None, {1: -20, 3: 7, 5: 8}, 0)])
        gap = model('gap', '1 2 2 8 9 10 11 2 3 4 5 3 4', 19)
        self.assertEqual(gap['cost'], [-8, -9, -10, -11])
        self.assertEqual(gap['rows'], [(1, {0: 1, 2: 1}, 1), (1, {1: 1, 3: 1}, 1),
                                       (None, {0: 2, 1: 3}, 3), (None, {2: 4, 3: 5}, 4)])
        knap = model('mknap', '1 3 2 61.5 15 0.5 61 1 0 2 1 3 1 2 4', F('61.5'))
        self.assertEqual(knap['cost'], [-15, F('-0.5'), -61])
        self.assertEqual(knap['rows'], [(None, {0: 1, 2: 2}, 2), (None, {0: 1, 1: 3, 2: 1}, 4)])
        for p in (gap, knap, cap):
            self.assertTrue(all(x == 0 for x in p['lower']))
            self.assertTrue(all(x == 1 for x in p['upper']))
        self.assertTrue(all(gap['integer']+knap['integer']))
        with self.assertRaisesRegex(ValueError, 'Unconsumed'):
            list(ext.convert('gap', '0 0'))

    def test_negative_objectives_reference_and_numerical_tolerance(self):
        def runs(u, l):
            return [dict(status='time_limit', objective=u, bound=l, elapsed_s=1)]*2
        models = [dict(name=n, group=n, reference='-100') for n in ('a', 'b')]
        samples = {(n, e): runs(-100, -104 if e == 'v42' else -102)
                   for n in ('a', 'b') for e in ext.ENGINES}
        samples['a', 'highs'] = runs(-100.0001, -102)
        self.assertTrue(ext.acceptance(ext.score(models, samples))['accepted'])
        samples['a', 'highs'] = runs(-100.00011, -102)
        result = ext.acceptance(ext.score(models, samples))
        self.assertEqual(result['conflicts'], ['a'])
        self.assertFalse(result['accepted'])
        samples['a', 'highs'] = runs(-100, -100)
        samples['a', 'v43'] = runs('-100.000000001', -102)
        self.assertFalse(ext.acceptance(ext.score(models, samples))['accepted'])
        samples['a', 'v43'] = runs(-99, -101)
        samples['a', 'v43'][1] = runs(-99, '-99.9999999')[0]
        self.assertEqual(ext.acceptance(ext.score(models, samples))['conflicts'], ['a'])

    def test_reconstruct_scores_and_gate_from_csv(self):
        files = ext.report((ext.PUBLIC/ext.JOURNAL).read_bytes())
        for name, body in files.items():
            self.assertEqual(body, (ext.PUBLIC/name).read_bytes())
        summary = ext.decode(files[ext.SUMMARY])
        self.assertEqual((summary['models'], summary['trials']), (16, 96))
        with (ext.PUBLIC/ext.RESULTS).open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 16)
        paired = [r for r in rows if r['v42_lower'] and r['v43_lower']]
        wins = [r for r in paired if F(r['v43_lower']) > F(r['v42_lower'])]
        losses = [r for r in paired if F(r['v43_lower']) < F(r['v42_lower'])]
        self.assertEqual(summary['v42_bound']['win'], len(wins))
        self.assertEqual(summary['v42_bound']['loss'], len(losses))
        retained = all(r['v42_'+k] <= r['v43_'+k] for r in rows
                       for k in ('point', 'bounded', 'optimal', 'tight'))
        costs = all(100*(F(r['v43_upper'])-F(r['v42_upper'])) <= max(1, abs(F(r['v42_upper'])))
                    for r in rows if r['v42_upper'] and r['v43_upper'])
        common = [r for r in paired if r['v42_upper'] and r['v43_upper']]
        gaps = {e: [abs(F(r[e+'_upper'])-F(r[e+'_lower']))/max(1, abs(F(r[e+'_upper'])))
                    for r in common] for e in ('v42', 'v43')}
        self.assertEqual(summary['shared_gaps'], len(common))
        expected = (retained and costs and not summary['conflicts']
                    and len({r['group'] for r in wins}) >= 2 and len(wins) > len(losses)
                    and bool(common) and median(gaps['v43']) < median(gaps['v42']))
        self.assertIs(summary['accepted'], expected)

    def test_diagnostic_accounting_and_caps(self):
        from tools.benchmarks import depth43 as depth
        cases = list(depth.cases(None))
        blob = (ext.PUBLIC/depth.JOURNAL).read_bytes()
        for name, raw in depth.report(cases, blob).items():
            self.assertEqual(raw, (ext.PUBLIC/name).read_bytes())
        lines = gzip.decompress(blob).splitlines(keepends=True)
        self.assertEqual(len(lines), 64)
        record = ext.decode(lines[1])
        self.assertEqual(record['stage'], 'bare')
        record['stats']['lp_calls'] = 256
        lines[1] = ext.encode(record)+b'\n'
        with self.assertRaisesRegex(ValueError, 'Excess search work'):
            depth.report(cases, gzip.compress(b''.join(lines)))

    def test_trial_order_binary_and_proof_identity(self):
        lines = gzip.decompress((ext.PUBLIC/ext.JOURNAL).read_bytes()).splitlines(keepends=True)
        meta = ext.decode(lines[0])
        meta['v43']['binary_sha256'] = ext.prior.CANDIDATE
        wrong = [ext.encode(meta)+b'\n', *lines[1:]]
        index = next(i for i in range(1, len(lines)) if ext.decode(lines[i])['proof'])
        trial = ext.decode(lines[index])
        trial['proof']['sha256'] = 'a'*64
        corrupt = lines.copy()
        corrupt[index] = ext.encode(trial)+b'\n'
        for changed in (wrong, corrupt, lines[:-1], [lines[0], *lines[:0:-1]]):
            with self.assertRaises(ValueError):
                ext.audit(gzip.compress(b''.join(changed)))


if __name__ == '__main__':
    unittest.main()
