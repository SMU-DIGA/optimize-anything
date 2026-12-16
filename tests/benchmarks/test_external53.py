"""Check the v53 public holdout, reference guards and paired exact gap gate."""
from collections import Counter
import csv
from fractions import Fraction as F
import gzip
from pathlib import Path
from statistics import mean, median
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import external53 as ext


def runs(upper, lower):
    status = 'exact_integer_optimal' if upper is not None and upper == lower else 'certified_global_gap'
    return [dict(status=status, objective=upper, bound=lower, elapsed_s=1) for _ in range(2)]


def case(name, before=(100, 93), after=(100, 97), ref='100', kind='optimum', numerical=(100, 100)):
    model = dict(name=name, group=name, reference_kind=kind, reference=ref)
    samples = {(name, e): runs(*pair) for e, pair in zip(ext.ENGINES, (before, after, numerical), strict=True)}
    return model, samples


def score(*cases):
    return ext.score([m for m, _ in cases], {k: v for _, data in cases for k, v in data.items()})


class Public53(unittest.TestCase):
    def test_frozen_panel(self):
        spec = ext.frozen()
        self.assertEqual(spec['cli_options'], {'v43': [], 'v53': ['--adaptive']})
        self.assertEqual((spec['wall_seconds'], spec['threads'], spec['queues'], spec['repeats']), (10, 1, 2, 2))
        models = spec['models']
        self.assertEqual(Counter(m['group'] for m in models), dict(cap=5, gap=10, mknap=6, scp=4))
        self.assertEqual(sum(m['continuous'] > 0 for m in models), 5)
        self.assertEqual(Counter(m['reference_kind'] for m in models),
                         dict(feasible=6, rounded_optimum=5, optimum=14))
        order = list(ext.schedule(models))
        self.assertEqual([t['queue'] for t in order], [0, 1]*25)
        self.assertEqual({(t['name'], t['repeat']) for t in order},
                         {(m['name'], rep) for m in models for rep in (0, 1)})
        with (ROOT/'docs/benchmarks/mip.csv').open(newline='') as stream:
            original = {r['sha256'] for r in csv.DictReader(stream)}
        original.update(m['sha256'] for m in ext.old.frozen()['models'])
        self.assertEqual(len({m['sha256'] for m in models}-original), 25)
        self.assertEqual(ext.select([f'scp4{i}' for i in range(1, 11)], 4),
                         ['scp46', 'scp42', 'scp410', 'scp47'])
        self.assertEqual({m['name']: m['reference'] for m in models if m['group'] == 'mknap'},
                         {f'mknapcb1-{i}': str(-v) for i, v in zip((1, 4, 18, 19, 23, 28),
                            (24381, 23534, 45020, 43441, 59802, 61520), strict=True)})
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'source').mkdir()
            (root/'source/scp42.txt').write_text('truncated')
            with self.assertRaisesRegex(ValueError, 'Wrong source'):
                ext.source(root, 'scp42')

    def test_covering_and_rejection(self):
        sys.path.insert(0, str(ROOT/'tools/rsi'))
        from milp.model import parse
        inputs = '2 3 17 8 6 2 2 3 1 1'
        m = parse(ext.old.write_mps(*ext.covering(inputs)))
        self.assertEqual(m['cost'], [17, 8, 6])
        self.assertEqual(m['integer'], [True]*3)
        self.assertEqual(m['rows'], [(1, {1: 1, 2: 1}, None), (1, {0: 1}, None)])
        for suffix in ('2 0 3', '1 4', '2 2 2', '0', '1 1 2'):
            with self.assertRaises(ValueError):
                ext.covering('1 3 17 8 6 '+suffix)

    def test_reference_type_and_precision(self):
        better = ((-101, -105), (-101, -103))
        valid = case('feasible', *better, ref='-100', kind='feasible', numerical=(-101, -101))
        invalid = case('optimum', *better, ref='-100', numerical=(-101, -101))
        cap = case('cap', after=('99.9995', 97), kind='rounded_optimum', numerical=(100, 95))
        strict = case('exact', after=('99.999999999', 97), numerical=(100, 95))
        self.assertEqual([r['conflict'] for r in score(valid, invalid, cap, strict)], [False, True, False, True])
        high = case('high', after=(100, 97), numerical=(99.999901, 98))
        low = case('low', after=(100, 97), numerical=(99.999899, 98))
        self.assertEqual(ext.acceptance(score(high, low))['conflicts'], ['low'])
        # The offending lower bound occurs in just one run and would disappear under min().
        model, samples = valid
        samples['feasible', 'v53'][1]['bound'] = -99
        self.assertTrue(score((model, samples))[0]['conflict'])

    def test_gate_on_shared_stable_pairs(self):
        ok = [case('a'), case('b', before=(103, 94), after=(101, 94))]
        fixed = [case(k, before=(100, 100), after=(100, 100)) for k in 'cde']
        absent = case('f', before=(100, None), after=(100, 96))
        result = ext.acceptance(score(*ok, *fixed, absent))
        self.assertTrue(result['accepted'])
        self.assertEqual(result['improved_groups'], ['a', 'b'])
        self.assertEqual(result['shared_gaps'], 5)
        self.assertEqual(result['unpaired_gaps'], ['f'])
        self.assertEqual(result['median_gap_pct'], dict(v43=0, v53=0))
        self.assertLess(result['mean_gap_pct']['v53'], result['mean_gap_pct']['v43'])
        # A lost endpoint cannot vanish behind a better average.
        broken = case('g')
        broken[1]['g', 'v53'][1] = dict(status='wall_limit', objective=None, bound=None, elapsed_s=10)
        result = ext.acceptance(score(*ok, broken))
        self.assertFalse(result['accepted'])
        self.assertEqual(result['lost']['bounded'], ['g'])
        self.assertEqual(result['lost']['point'], ['g'])
        self.assertFalse(ext.acceptance(score(absent))['accepted'])

    def test_opposite_changes_and_gate_failures(self):
        first = case('a', before=(100, 90), after=(101, 95))
        second = case('b')
        result = ext.acceptance(score(first, second))
        self.assertEqual(result['improved'], ['a', 'b'])
        self.assertEqual(result['regressed'], ['a'])
        self.assertTrue(result['accepted'])
        more = case('a', before=(100, 90), after=('101.00000001', 95))
        self.assertFalse(ext.acceptance(score(more, second))['accepted'])
        # Two wins, one regression, but the mean gets worse.
        loss = case('c', before=(100, 95), after=(100, 50))
        self.assertFalse(ext.acceptance(score(case('a'), second, loss))['accepted'])
        self.assertFalse(ext.acceptance(score(case('a'), loss))['accepted'])

    def test_archive_and_gate_from_rows(self):
        blob = (ext.PUBLIC/ext.JOURNAL).read_bytes()
        self.assertEqual(ext.digest(blob), ext.ARCHIVE)
        files = ext.report(blob)
        for name, body in files.items():
            self.assertEqual(body, (ext.PUBLIC/name).read_bytes())
        summary = ext.decode(files[ext.SUMMARY])
        self.assertEqual((summary['models'], summary['trials']), (25, 150))
        with (ext.PUBLIC/ext.RESULTS).open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 25)
        for peer in ('v43', 'highs'):
            times = [F(r['v53_median_ms'])/F(r[peer+'_median_ms']) for r in rows]
            self.assertEqual(summary['paired_timing'][peer], dict(
                faster=sum(t < 1 for t in times), slower=sum(t > 1 for t in times),
                tied=sum(t == 1 for t in times), median_ratio=round(float(median(times)), 6)))
        unfinished = [r for r in rows if not int(r['v43_optimal'])]
        self.assertEqual(summary['baseline_open_models'], [r['name'] for r in unfinished])
        self.assertEqual(summary['baseline_open_groups'], sorted({r['group'] for r in unfinished}))
        deltas = {r['name']: [sign*(F(r['v53_'+k])-F(r['v43_'+k]))
                             for k, sign in [('lower', 1), ('upper', -1)]
                             if r['v53_'+k] and r['v43_'+k]] for r in rows}
        wins = [r for r in rows if any(d > 0 for d in deltas[r['name']])]
        losses = [name for name, ds in deltas.items() if any(d < 0 for d in ds)]
        self.assertEqual(summary['improved'], [r['name'] for r in wins])
        self.assertEqual(summary['regressed'], losses)
        retained = all(r['v43_'+k] <= r['v53_'+k] for r in rows
                       for k in ('point', 'bounded', 'optimal', 'tight'))
        costs = all(100*(F(r['v53_upper'])-F(r['v43_upper'])) <= max(1, abs(F(r['v43_upper'])))
                    for r in rows if r['v43_upper'] and r['v53_upper'])
        paired = [r for r in rows if len(deltas[r['name']]) == 2]
        gaps = {e: [100*abs(F(r[e+'_upper'])-F(r[e+'_lower']))/max(1, abs(F(r[e+'_upper'])))
                    for r in paired] for e in ('v43', 'v53')}
        self.assertEqual(summary['shared_gaps'], len(paired))
        for name, stat in [('mean', mean), ('median', median)]:
            self.assertEqual(summary[name+'_gap_pct'],
                             {e: round(float(stat(g)), 6) if g else None for e, g in gaps.items()})
        expected = (retained and costs and not summary['conflicts'] and len({r['group'] for r in wins}) >= 2
                    and len(wins) > len(losses) and bool(paired) and mean(gaps['v53']) < mean(gaps['v43']))
        self.assertIs(summary['accepted'], expected)

    def test_tamper_detection(self):
        lines = gzip.decompress((ext.PUBLIC/ext.JOURNAL).read_bytes()).splitlines(keepends=True)
        meta = ext.decode(lines[0])
        meta['v53']['binary_sha256'] = ext.BASELINE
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
