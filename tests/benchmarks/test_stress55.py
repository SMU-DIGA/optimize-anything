"""Check the 250-item control independently of the v55 acceptance panel."""
from collections import Counter
import csv
from fractions import Fraction
import gzip
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import stress55 as stress


class SizeControl(unittest.TestCase):
    def test_selection_and_freeze(self):
        spec = stress.decode((stress.PUBLIC/stress.MANIFEST).read_bytes())
        self.assertEqual(stress.digest((stress.PUBLIC/stress.MANIFEST).read_bytes()), stress.FROZEN)
        self.assertEqual((spec['wall_seconds'], spec['repeats'], spec['threads'], spec['queues']),
                         (10, 2, 1, 2))
        self.assertEqual(spec['cli_options'], ['--adaptive'])
        self.assertEqual(spec['cli_sha256']['v54'], stress.old.CANDIDATE)
        known = list(stress.prior())
        excluded = {m['name'] for m in known}
        chosen = []
        for start in (1, 11, 21):
            names = [f'mknapcb5-{i}' for i in range(start, start+10)]
            chosen.extend(sorted(set(names)-excluded,
                                 key=lambda s: stress.digest((spec['seed']+s).encode()))[:2])
        models = spec['models']
        self.assertEqual([m['name'] for m in models], chosen)
        self.assertEqual(Counter(m['tightness'] for m in models), {'0.25': 2, '0.50': 2, '0.75': 2})
        self.assertEqual(len({m['sha256'] for m in models}-{m['sha256'] for m in known}), 6)
        for m in models:
            self.assertEqual((m['variables'], m['constraints'], m['nonzeros'], m['continuous']),
                             (250, 10, 2500, 0))
            self.assertEqual(m['reference_kind'], 'feasible')

    def test_keep_timeouts_and_reconstruct_common_gaps(self):
        blob = (stress.PUBLIC/stress.JOURNAL).read_bytes()
        self.assertEqual(stress.digest(blob), stress.ARCHIVE)
        outputs = stress.report(blob)
        for name, data in outputs.items():
            self.assertEqual((stress.PUBLIC/name).read_bytes(), data)
        summary = stress.decode(outputs[stress.SUMMARY])
        self.assertNotIn('accepted', summary)
        self.assertEqual((summary['models'], summary['trials'], summary['eligible']), (6, 36, 0))
        records = [stress.decode(row) for row in gzip.decompress(blob).splitlines()[1:]]
        self.assertEqual(Counter((r['engine'], r['repeat']) for r in records),
                         {(e, i): 6 for e in stress.ENGINES for i in range(2)})
        rows = list(csv.DictReader(outputs[stress.RESULTS].decode().splitlines()))
        shared = [r for r in rows if all(r[e+'_upper'] and r[e+'_lower'] for e in stress.ENGINES)]
        self.assertEqual(summary['shared'], [r['name'] for r in shared])
        for e in stress.ENGINES:
            limits = [r for r in records if r['engine'] == e and r['result']['status'] == 'wall_limit']
            self.assertEqual(summary[e]['wall_limits'], len(limits))
            for limit in limits:
                row = next(r for r in rows if r['name'] == limit['name'])
                self.assertEqual((row[e+'_upper'], row[e+'_lower']), ('', ''))
            gaps = []
            for r in shared:
                lo, hi = Fraction(r[e+'_lower']), Fraction(r[e+'_upper'])
                gaps.append(100*abs(hi-lo)/max(1, abs(hi)))
            mean = round(float(sum(gaps)/len(gaps)), 6) if gaps else None
            self.assertEqual(summary['shared_mean_gap_pct'][e], mean)
        for kinds in summary['proof_kinds'].values():
            self.assertNotIn('batch_core', kinds)

    def test_disallowed_endpoint_conflict(self):
        model = dict(name='example', reference_kind='feasible', reference='-100')
        samples = {}
        for e in stress.ENGINES:
            samples['example', e] = [dict(status='certified_global_gap', elapsed_s=1,
                                          objective=-90, bound=-95) for _ in range(2)]
        with self.assertRaises(ValueError):
            stress.score([model], samples)


if __name__ == '__main__':
    unittest.main()
