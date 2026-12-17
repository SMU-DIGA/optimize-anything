"""Independent totals from the three published MIPLIB tables."""
import csv
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import audit57, final_catalog as c, permutation57, transfer57


class Miplib57(unittest.TestCase):
    def test_diagnostic_points(self):
        raw = transfer57.PUBLIC.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),
                         '67f156adc60d2a1e3be98322768efc742600389a7994585435cff0966527d436')
        data = json.loads(raw)
        summary = json.loads((audit57.OUT/'summary.json').read_bytes())
        self.assertEqual(data['binary_sha256'], summary['binary_sha256']['v57'])
        groups = transfer57.replay(data)
        self.assertEqual({k:v['models'] for k,v in groups.items()},
                         dict(resource=6, matching=6, network=6, recourse=6))

    def test_checked_permutations_cover_all_gains(self):
        # Full replay requires the original MIPLIB downloads. Offline we
        # accept only the exact archive already checked against those inputs.
        raw = permutation57.ARCHIVE.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),
                         '2f050f1682e888ef70c9fc5e193df2e1ecdedfe81ea0f08bb585c637f36fbc44')
        data = json.loads(gzip.decompress(raw))
        totals = permutation57.replay(data, inputs=False)
        self.assertEqual(set(totals), set(audit57.analyze()['changes']['feasible']['right_only']))
        self.assertEqual(len(totals), 9)
        self.assertEqual(sum(t['shuffled'] == 3 for t in totals.values()), 6)
        self.assertEqual([r['objective'] for r in data['records'] if r['name']=='ex9'], ['81']*4)

    def test_permutation_replay(self):
        raw = (audit57.OUT/'ring.mps').read_bytes()
        p = transfer57.check.read(raw)
        row = dict(name='ring', sha256=sha256(raw).hexdigest())
        records = []
        for seed in permutation57.SEEDS:
            _, old = permutation57.permute(p, seed)
            point = [str(int(p['names'][j][1] == p['names'][j][2])) for j in old]
            records.append(dict(**row, seed=seed, point=point, objective='4', active=True,
                                method='matching'))
        data = dict(binary_sha256='test', records=records)
        with patch.object(permutation57, 'gains', return_value=('test', [row])), \
                patch.object(permutation57, 'original', return_value=p):
            self.assertEqual(permutation57.replay(data), {'ring':dict(original=True, shuffled=3)})
            records[1]['active'] = False
            with self.assertRaises(ValueError):
                permutation57.replay(data)
            records[1].update(active=True, point=records[0]['point'])
            with self.assertRaises(ValueError):
                permutation57.replay(data)

    def test_compared_archives(self):
        study = json.loads((audit57.OUT/'summary.json').read_bytes())
        self.assertEqual(study, audit57.analyze())
        self.assertEqual((study['models'], study['baseline']), (240, 'v56-package'))
        expected = {r['name']: r['sha256'] for r in c.catalog('milp')}
        runs = {}
        for key in audit57.RUNS:
            with (c.PUBLIC/f'miplib-{key}.csv').open(newline='') as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 240)
            self.assertEqual({r['name']:r['sha256'] for r in rows},expected)
            runs[key] = {r['name']:r for r in rows}
            certificates = sum(r['oa_status_'+k].startswith(('certified_', 'exact_'))
                               for r in rows for k in ('1','2'))
            self.assertEqual(study['certificates'][key], certificates)
        primary = runs['v56-package']
        new = runs['v57']
        changes = study['changes']
        for k, result in changes.items():
            field = 'oa_'+k
            a = {n for n, r in primary.items() if r[field]=='True'}
            b = {n for n, r in new.items() if r[field]=='True'}
            self.assertEqual(result, dict(both=len(a&b), neither=240-len(a|b),
                                         right_only=sorted(b-a), left_only=sorted(a-b)))
        worse = [n for n, r in new.items() if r['oa_objective'] and primary[n]['oa_objective']
                 and Fraction(r['oa_objective']) > Fraction(primary[n]['oa_objective'])]
        self.assertEqual(study['common']['objective']['worse'],worse)
        self.assertEqual(study['prior_peer_only']['models'],37)
        self.assertEqual(sum(v if isinstance(v,int) else len(v)
                             for v in study['finished'].values()),240)
        self.assertEqual(len(study['bound_only']),
                         sum(bool(r['oa_bound'] and not r['oa_objective']) for r in new.values()))


if __name__ == '__main__':
    unittest.main()
