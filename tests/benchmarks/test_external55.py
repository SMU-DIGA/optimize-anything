"""Independently derive the v55 holdout, paired gate and tamper checks."""
from collections import Counter
import csv
from fractions import Fraction as F
import gzip
from hashlib import sha256
from pathlib import Path
from statistics import mean, median
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import external55 as ext


def example(name, before=(-100, -110), after=(-100, -104), peer=(-100, -105)):
    model = dict(name=name, group=name.split('-')[0], reference_kind='feasible', reference='-100')
    samples = {}
    for engine, (plan, bound) in zip(ext.ENGINES, (before, after, peer), strict=True):
        status = 'exact_integer_optimal' if plan == bound else 'certified_global_gap'
        samples[name, engine] = [dict(status=status, objective=plan, bound=bound, elapsed_s=1)
                                 for _ in range(2)]
    return model, samples


def improvements():
    return [example(f'{g}-{i}') for g in ('t25', 't50', 't75') for i in (1, 2)]


def score(cases):
    return ext.score([m for m, _ in cases], {k: v for _, data in cases for k, v in data.items()})


class Knapsack55(unittest.TestCase):
    def test_frozen_panel(self):
        spec = ext.frozen()
        self.assertEqual(spec['cli_options'], {'v54': ['--adaptive'], 'v55': ['--adaptive']})
        self.assertEqual((spec['wall_seconds'], spec['threads'], spec['queues'], spec['repeats']),
                         (10, 1, 2, 2))
        self.assertEqual(spec['baseline_sha256'], ext.prev.CANDIDATE)
        panel = spec['models']
        prior = {m['name'] for m in ext.prev.frozen()['models']}
        for i, ratio in enumerate(('0.25', '0.50', '0.75')):
            pool = {f'mknapcb4-{k}' for k in range(1+10*i, 11+10*i)} - prior
            self.assertEqual(len(pool), 8)
            ranked = sorted(pool, key=lambda n: sha256(('oa-v55-knapsack/'+n).encode()).digest())
            self.assertEqual([m['name'] for m in panel if m['tightness'] == ratio], ranked[:4])
        self.assertEqual(Counter(m['group'] for m in panel), dict(t25=4, t50=4, t75=4))
        for m in panel:
            self.assertEqual((m['continuous'], m['variables'], m['constraints'], m['nonzeros']),
                             (0, 100, 10, 1000))
            self.assertEqual(m['reference_kind'], 'feasible')
        self.assertEqual([int(m['reference']) for m in panel],
                         [-22777, -22751, -22131, -22702, -41884, -42212, -41395, -43559,
                          -60633, -58391, -60205, -60803])
        with (ROOT/'docs/benchmarks/mip.csv').open(newline='') as stream:
            old = {r['sha256'] for r in csv.DictReader(stream)}
        for source in (ext.shared.old, ext.shared, ext.prev):
            old.update(m['sha256'] for m in source.frozen()['models'])
        self.assertEqual(len({m['sha256'] for m in panel} - old), 12)
        order = list(ext.schedule(panel))
        self.assertEqual([t['queue'] for t in order], [0, 1]*12)
        self.assertEqual({(t['repeat'], t['name']) for t in order},
                         {(k, m['name']) for m in panel for k in (0, 1)})

    def test_changed_panel_rejected(self):
        panel = ext.frozen()['models']
        with self.assertRaisesRegex(ValueError, 'Changed selection'):
            ext.protocol(panel[::-1])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            ext.protocol([*panel[:-1], panel[0]])
        with TemporaryDirectory() as td:
            folder = Path(td)
            (folder/'source').mkdir()
            (folder/'source/mknapcb4.txt').write_text('bad')
            with self.assertRaisesRegex(ValueError, 'Wrong source'):
                ext.source(folder, 'mknapcb4')

    def test_six_distinct_improvements_covering_three_strata(self):
        cases = improvements()
        self.assertTrue(ext.acceptance(score(cases))['accepted'])
        missing = [*cases[:4], example('t25-3'), example('t50-3')]
        result = ext.acceptance(score(missing))
        self.assertEqual(result['improved_by_group'], dict(t25=3, t50=3, t75=0))
        self.assertFalse(result['accepted'])
        both = example('t75-3', after=(-101, -102))
        self.assertFalse(ext.acceptance(score([*cases[:4], both]))['accepted'])
        self.assertTrue(ext.acceptance(score([*cases[:4], both, example('t25-3')]))['accepted'])
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            ext.acceptance(score([*cases[:4], both, both]))
        one = score([both])[0]
        self.assertEqual((one['v54_cost'], one['v54_bound']), ('win', 'win'))
        self.assertFalse(one['conflict'])
        self.assertEqual(ext.summarize([one])['v55']['reached_reference'], 1)
        self.assertEqual(ext.summarize([one])['v55']['matches_reference'], 0)

    def test_conflict_in_one_repeat(self):
        bad = example('t75-3', before=(-99, -110), after=(-99, -104), peer=(-99, -104))
        bad[1]['t75-3', 'v55'][1]['bound'] = '-99.999999'
        self.assertTrue(score([bad])[0]['conflict'])
        self.assertFalse(ext.acceptance(score([*improvements(), bad]))['accepted'])
        bad[1]['t75-3', 'v55'][1]['bound'] = -100
        self.assertFalse(score([bad])[0]['conflict'])
        for endpoint, conflict in [('-99.999901', False), ('-99.999899', True)]:
            bad[1]['t75-3', 'highs'][0]['bound'] = endpoint
            self.assertEqual(score([bad])[0]['conflict'], conflict)

    def test_retention_and_weakest_endpoint(self):
        cases = improvements()
        trade = example('t50-3', after=(-99, -104))
        result = ext.acceptance(score([*cases, trade]))
        self.assertIn('t50-3', result['improved'])
        self.assertIn('t50-3', result['regressed'])
        self.assertTrue(result['accepted'])
        trade[1]['t50-3', 'v55'][0]['objective'] = '-98.999999999'
        self.assertFalse(ext.acceptance(score([*cases, trade]))['accepted'])
        lost = example('t50-3')
        lost[1]['t50-3', 'v55'][0] = dict(status='wall_limit', objective=None, bound=None, elapsed_s=10)
        result = ext.acceptance(score([*cases, lost]))
        self.assertEqual(result['shared_gaps'], 6)
        self.assertEqual(result['lost']['point'], ['t50-3'])
        self.assertEqual(result['lost']['bounded'], ['t50-3'])
        self.assertFalse(result['accepted'])
        lost = example('t50-3', before=(-100, -100))
        result = ext.acceptance(score([*cases, lost]))
        self.assertEqual(result['lost']['optimal'], ['t50-3'])
        self.assertEqual(result['lost']['tight'], ['t50-3'])
        self.assertFalse(result['accepted'])

    def test_strictly_lower_gap_and_more_gains_than_losses(self):
        cases = improvements()
        for endpoint in (-146, -147):
            drop = example('t50-3', after=(-100, endpoint))
            self.assertFalse(ext.acceptance(score([*cases, drop]))['accepted'])
        losses = [example(f'{g}-{i}', after=(-100, -111))
                  for g in ('t25', 't50', 't75') for i in (3, 4)]
        self.assertTrue(ext.acceptance(score(cases+losses[:-1]))['accepted'])
        self.assertFalse(ext.acceptance(score(cases+losses))['accepted'])

    def test_archive_and_gate_recalculated_from_csv(self):
        blob = (ext.PUBLIC/ext.JOURNAL).read_bytes()
        self.assertEqual(ext.digest(blob), ext.ARCHIVE)
        files = ext.report(blob)
        for name, body in files.items():
            self.assertEqual(body, (ext.PUBLIC/name).read_bytes())
        result = ext.decode(files[ext.SUMMARY])
        self.assertEqual((result['models'], result['trials']), (12, 72))
        with (ext.PUBLIC/ext.RESULTS).open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 12)
        for peer in ('v54', 'highs'):
            times = [F(r['v55_median_ms'])/F(r[peer+'_median_ms']) for r in rows]
            self.assertEqual(result['paired_timing'][peer], dict(
                faster=sum(t < 1 for t in times), slower=sum(t > 1 for t in times),
                tied=sum(t == 1 for t in times), median_ratio=round(float(median(times)), 6)))
        deltas = {r['name']: [sign*(F(r['v55_'+k])-F(r['v54_'+k]))
                              for k, sign in [('lower', 1), ('upper', -1)]
                              if r['v55_'+k] and r['v54_'+k]] for r in rows}
        gains = [r for r in rows if any(d > 0 for d in deltas[r['name']])]
        losses = [name for name, v in deltas.items() if any(d < 0 for d in v)]
        by_group = {g: sum(r['group'] == g for r in gains) for g in ('t25', 't50', 't75')}
        self.assertEqual(result['improved_by_group'], by_group)
        self.assertEqual(result['improved'], [r['name'] for r in gains])
        self.assertEqual(result['regressed'], losses)
        paired = [r for r in rows if len(deltas[r['name']]) == 2]
        gaps = {e: [100*abs(F(r[e+'_upper'])-F(r[e+'_lower']))/max(1, abs(F(r[e+'_upper'])))
                    for r in paired] for e in ('v54', 'v55')}
        for key, stat in [('mean', mean), ('median', median)]:
            self.assertEqual(result[key+'_gap_pct'], {e: round(float(stat(a)), 6) if a else None
                                                      for e, a in gaps.items()})
        safe = all(r['v55_'+k] >= r['v54_'+k] for r in rows for k in ('point', 'bounded', 'tight', 'optimal'))
        cost = all(100*(F(r['v55_upper'])-F(r['v54_upper'])) <= max(1, abs(F(r['v54_upper'])))
                   for r in rows if r['v55_upper'] and r['v54_upper'])
        expected = (safe and cost and not result['conflicts'] and min(by_group.values()) >= 1
                    and len(gains) >= 6 and len(gains) > len(losses) and bool(paired)
                    and mean(gaps['v55']) < mean(gaps['v54']))
        self.assertIs(result['accepted'], expected)

    def test_csv_endpoints_match_both_raw_trials(self):
        lines = gzip.decompress((ext.PUBLIC/ext.JOURNAL).read_bytes()).splitlines()
        trials = [ext.decode(line) for line in lines[1:]]
        with (ext.PUBLIC/ext.RESULTS).open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        for row in rows:
            plans = [(F(row['reference']), False)]
            bounds = []
            for engine in ('v54', 'v55', 'highs'):
                runs = [t['result'] for t in trials if t['name'] == row['name'] and t['engine'] == engine]
                self.assertEqual(len(runs), 2)
                for key, endpoint, aggregate, all_values in (
                        ('objective', 'upper', max, plans), ('bound', 'lower', min, bounds)):
                    values = [F(str(r[key])) for r in runs if r['elapsed_s'] <= 10 and r.get(key) is not None]
                    expected = str(aggregate(values)) if len(values) == 2 else ''
                    self.assertEqual(row[engine+'_'+endpoint], expected)
                    all_values.extend((v, engine == 'highs') for v in values)
            conflict = any(b > u + (max(1, abs(u))/10**6 if peer_b or peer_u else 0)
                           for b, peer_b in bounds for u, peer_u in plans)
            self.assertEqual(row['conflict'], str(conflict))

    def test_archive_rejects_reordering_truncation_and_wrong_metadata(self):
        lines = gzip.decompress((ext.PUBLIC/ext.JOURNAL).read_bytes()).splitlines(keepends=True)
        meta = ext.decode(lines[0])
        meta['v55']['binary_sha256'] = ext.BASELINE
        wrong = [ext.encode(meta)+b'\n', *lines[1:]]
        prior = ext.decode(lines[1])
        prior['result']['elapsed_s'] += 0.001
        with self.assertRaisesRegex(ValueError, 'Changed baseline trials'):
            ext.audit(gzip.compress(b''.join([lines[0], ext.encode(prior)+b'\n', *lines[2:]])))
        index = next(i for i, line in enumerate(lines[1:], 1) if ext.decode(line)['engine'] == 'v55')
        trial = ext.decode(lines[index])
        trial['proof'] = dict(trial['proof'] or {}, sha256='0'*64)
        corrupt = lines.copy()
        corrupt[index] = ext.encode(trial)+b'\n'
        for changed in (wrong, corrupt, lines[:-1], [lines[0], *lines[:0:-1]]):
            with self.assertRaises(ValueError):
                ext.audit(gzip.compress(b''.join(changed)))


if __name__ == '__main__':
    unittest.main()
