"""Independently recompute the v54 transfer gate and exercise counterexamples."""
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
from tools.benchmarks import external54 as ext


def example(name, before=(-100, -110), after=(-100, -104), peer=(-100, -105)):
    model = dict(name=name, group=name.split('-')[0], reference_kind='feasible', reference='-100')
    samples = {}
    for engine, (plan, bound) in zip(ext.ENGINES, (before, after, peer), strict=True):
        status = 'exact_integer_optimal' if plan == bound else 'certified_global_gap'
        samples[name, engine] = [dict(status=status, objective=plan, bound=bound, elapsed_s=1)
                                 for _ in range(2)]
    return model, samples


def score(cases):
    return ext.score([m for m, _ in cases], {k: v for _, data in cases for k, v in data.items()})


class Knapsack54(unittest.TestCase):
    def test_frozen_panel(self):
        p = ext.frozen()
        self.assertEqual(p['cli_options'], {'v53': ['--adaptive'], 'v54': ['--adaptive']})
        self.assertEqual((p['wall_seconds'],p['threads'],p['queues'],p['repeats']), (10,1,2,2))
        panel = p['models']
        self.assertEqual(len(panel), 12)
        self.assertEqual(Counter((m['constraints'], m['tightness']) for m in panel),
                         {(n, t): 2 for n in (5,10) for t in ('0.25','0.50','0.75')})
        for m in panel:
            self.assertEqual((m['continuous'],m['variables'],m['nonzeros']),
                             (0,100,100*m['constraints']))
            self.assertEqual(m['reference_kind'], 'feasible')
        self.assertEqual([m['reference'] for m in panel], list(map(str, (
            -24274, -25591, -41968, -42545, -61091, -59822,
            -22772, -22511, -42995, -42344, -58978, -61437))))
        with (ROOT/'docs/benchmarks/mip.csv').open(newline='') as stream:
            old = {r['sha256'] for r in csv.DictReader(stream)}
        for spec in (ext.prev.old.frozen(), ext.prev.frozen()):
            old.update(m['sha256'] for m in spec['models'])
        self.assertEqual(len({m['sha256'] for m in panel} - old), 12)
        order = list(ext.schedule(panel))
        self.assertEqual([t['queue'] for t in order], [0,1]*12)
        self.assertEqual({(t['repeat'], t['name']) for t in order},
                         {(k, m['name']) for m in panel for k in (0,1)})
        with TemporaryDirectory() as td:
            folder = Path(td)
            (folder/'source').mkdir()
            (folder/'source/mknapcb4.txt').write_text('bad')
            with self.assertRaisesRegex(ValueError, 'Wrong source'):
                ext.source(folder, 'mknapcb4')

    def test_every_group_needs_two_distinct_gains(self):
        cases = [example(f'{group}-{i}') for group in ext.GROUPS for i in (1,2)]
        self.assertTrue(ext.acceptance(score(cases))['accepted'])
        partial = [*cases[:3], example('m5-3'), example('m5-4')]
        result = ext.acceptance(score(partial))
        self.assertEqual(result['improved_by_group'], {'m5':4,'m10':1})
        self.assertFalse(result['accepted'])
        both = example('m10-3', after=(-101, -102))
        self.assertTrue(ext.acceptance(score([*partial, both]))['accepted'])
        one = score([both])[0]
        self.assertEqual((one['v53_cost'],one['v53_bound']), ('win','win'))
        self.assertFalse(one['conflict'])  # A feasible reference may be beaten.
        self.assertEqual(ext.summarize([one])['v54']['reached_reference'], 1)
        self.assertEqual(ext.summarize([one])['v54']['matches_reference'], 0)

    def test_conflict_in_one_repeat(self):
        bad = example('m5-1', before=(-99, -110), after=(-99, -104), peer=(-99, -104))
        bad[1]['m5-1','v54'][1]['bound'] = '-99.999999'
        self.assertTrue(score([bad])[0]['conflict'])
        bad[1]['m5-1','v54'][1]['bound'] = -100
        self.assertFalse(score([bad])[0]['conflict'])
        for endpoint, conflict in [('-99.999901',False),('-99.999899',True)]:
            bad[1]['m5-1','highs'][0]['bound'] = endpoint
            self.assertEqual(score([bad])[0]['conflict'],conflict)

    def test_retention_and_weakest_endpoint(self):
        cases = [example(f'{group}-{i}') for group in ext.GROUPS for i in (1,2)]
        trade = example('m10-3', after=(-99,-104))
        result = ext.acceptance(score([*cases,trade]))
        self.assertIn('m10-3', result['improved'])
        self.assertIn('m10-3', result['regressed'])
        self.assertTrue(result['accepted'])
        trade[1]['m10-3','v54'][0]['objective'] = '-98.999999999'
        self.assertFalse(ext.acceptance(score([*cases,trade]))['accepted'])
        lost = example('m10-3')
        lost[1]['m10-3','v54'][0] = dict(status='wall_limit', objective=None, bound=None, elapsed_s=10)
        result = ext.acceptance(score([*cases,lost]))
        self.assertEqual(result['shared_gaps'], 4)
        self.assertEqual(result['lost']['point'], ['m10-3'])
        self.assertEqual(result['lost']['bounded'], ['m10-3'])
        self.assertFalse(result['accepted'])
        lost = example('m10-3',before=(-100,-100))
        result = ext.acceptance(score([*cases,lost]))
        self.assertEqual(result['lost']['optimal'], ['m10-3'])
        self.assertEqual(result['lost']['tight'], ['m10-3'])
        self.assertFalse(result['accepted'])
        # A majority of gains is insufficient if the mean gap does not fall.
        for endpoint in (-134,-135):
            drop = example('m10-3', after=(-100,endpoint))
            self.assertFalse(ext.acceptance(score([*cases,drop]))['accepted'])

    def test_archive_and_gate_recalculated_from_csv(self):
        blob = (ext.PUBLIC/ext.JOURNAL).read_bytes()
        self.assertEqual(ext.digest(blob), ext.ARCHIVE)
        files = ext.report(blob)
        for name, body in files.items():
            self.assertEqual(body, (ext.PUBLIC/name).read_bytes())
        result = ext.decode(files[ext.SUMMARY])
        self.assertEqual((result['models'], result['trials']), (12,72))
        with (ext.PUBLIC/ext.RESULTS).open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows),12)
        for peer in ('v53','highs'):
            times = [F(r['v54_median_ms'])/F(r[peer+'_median_ms']) for r in rows]
            self.assertEqual(result['paired_timing'][peer],dict(
                faster=sum(t<1 for t in times),slower=sum(t>1 for t in times),
                tied=sum(t==1 for t in times),median_ratio=round(float(median(times)),6)))
        deltas = {r['name']: [sign*(F(r['v54_'+k])-F(r['v53_'+k]))
                              for k,sign in [('lower',1),('upper',-1)] if r['v54_'+k] and r['v53_'+k]]
                  for r in rows}
        gains = [r for r in rows if any(d>0 for d in deltas[r['name']])]
        losses = [name for name,v in deltas.items() if any(d<0 for d in v)]
        by_group = {g: sum(r['group']==g for r in gains) for g in ('m5','m10')}
        self.assertEqual(result['improved_by_group'],by_group)
        self.assertEqual(result['improved'],[r['name'] for r in gains])
        self.assertEqual(result['regressed'],losses)
        paired = [r for r in rows if len(deltas[r['name']])==2]
        gaps = {e: [100*abs(F(r[e+'_upper'])-F(r[e+'_lower']))/max(1,abs(F(r[e+'_upper']))) for r in paired]
                for e in ('v53','v54')}
        for key, stat in [('mean',mean),('median',median)]:
            self.assertEqual(result[key+'_gap_pct'],{e:round(float(stat(a)),6) if a else None
                                                     for e,a in gaps.items()})
        safe = all(r['v54_'+k]>=r['v53_'+k] for r in rows for k in ('point','bounded','tight','optimal'))
        cost = all(100*(F(r['v54_upper'])-F(r['v53_upper'])) <= max(1,abs(F(r['v53_upper'])))
                   for r in rows if r['v54_upper'] and r['v53_upper'])
        expected = (safe and cost and not result['conflicts'] and min(by_group.values())>=2
                    and len(gains)>len(losses) and bool(paired) and mean(gaps['v54'])<mean(gaps['v53']))
        self.assertIs(result['accepted'],expected)

    def test_archive_rejects_reordering_truncation_and_wrong_metadata(self):
        lines = gzip.decompress((ext.PUBLIC/ext.JOURNAL).read_bytes()).splitlines(keepends=True)
        meta = ext.decode(lines[0])
        meta['v54']['binary_sha256'] = ext.BASELINE
        wrong = [ext.encode(meta)+b'\n', *lines[1:]]
        index = next(i for i in range(1,len(lines)) if ext.decode(lines[i])['proof'])
        trial = ext.decode(lines[index])
        trial['proof']['sha256'] = '0'*64
        corrupt = lines.copy()
        corrupt[index] = ext.encode(trial)+b'\n'
        for changed in (wrong,corrupt,lines[:-1],[lines[0],*lines[:0:-1]]):
            with self.assertRaises(ValueError):
                ext.audit(gzip.compress(b''.join(changed)))


if __name__ == '__main__':
    unittest.main()
