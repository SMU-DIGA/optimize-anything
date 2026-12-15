"""Check the public experiment without downloading models or solving anything."""
from collections import Counter, defaultdict
import csv
import gzip
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/benchmarks'))
import audit
import lp
import protocol as p


class PublicExperiment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = p.frozen()
        cls.slots = list(p.schedule(cls.data))
        cls.trials = list(audit.records(p.PUBLIC/'trials.jsonl.gz'))

    def test_anchors_and_populations(self):
        for name, expected in {
            'protocol.json': '90b749f948e80b55665ea124e3f80b69f90a7af3a90556e39748138f81eb8a46',
            'summary.json': '8ab8b228ec82c3e959f37a54563b0431378b39ddc14fef4eb6e7ce310c3c8320',
        }.items():
            self.assertEqual(p.digest((p.PUBLIC/name).read_bytes()), expected)
        counts = Counter((m['family'], m['split']) for m in self.data.values())
        self.assertEqual(counts, {('lp','fresh'):71, ('lp','prior'):27,
                                  ('mip','fresh'):234, ('mip','prior'):6,
                                  ('convex','fresh'):126, ('convex','prior'):12,
                                  ('nonconvex','fresh'):102})
        self.assertEqual(Counter(m['scope'] for m in self.data.values() if m['split']=='fresh'),
                         dict(attempt=78, outside_dimensions=227,
                              unsupported_variables=225, unsupported_rows=3))

    def test_netlib_sources_and_tampering(self):
        rows = lp.catalog()
        self.assertEqual({r['name'] for r in rows if 'ralna/' in r['source']},
                         {'pilot.ja','pilot.we','qap8','qap12','qap15','stocfor3','truss'})
        self.assertEqual(len(lp.prior()), 27)
        self.assertEqual(lp.member('pilot.we'), 'PILOT-WE.SIF')
        with TemporaryDirectory() as tmp:
            bad = Path(tmp)/'lp.csv'
            bad.write_bytes(lp.CSV.read_bytes().replace(b'25fv47', b'fake'))
            with patch.object(lp, 'CSV', bad), self.assertRaisesRegex(ValueError, 'catalog mismatch'):
                lp.catalog()
        with self.assertRaisesRegex(ValueError, 'Nonlinear'):
            lp.dimensions(b'NAME X\nROWS\nCOLUMNS\nQUADOBJ\nENDATA\n')

    def test_crossover(self):
        self.assertEqual(len(self.slots), 444)
        pair = defaultdict(list)
        for slot, record in zip(self.slots, self.trials, strict=True):
            family, name, repeat, _, engine = slot
            audit.validate(record, slot, self.data[family,name])
            pair[family,name,repeat].append(engine)
        self.assertEqual(Counter(k[0] for k in pair), {'lp':196,'mip':26})
        for (family, name, repeat), engines in pair.items():
            self.assertCountEqual(engines, p.ENGINES[family])
            self.assertEqual(engines[::-1], pair[family,name,3-repeat])

    def test_result_accounting(self):
        report = audit.audit(p.PUBLIC)
        self.assertEqual((report['proofs'],report['rejected']), (61,0))
        groups = report['families']
        for family, split, old, new in [('lp','fresh',9,23), ('lp','prior',18,27),
                                        ('mip','fresh',0,0), ('mip','prior',1,1)]:
            block = groups[family][split]
            self.assertEqual([block['engines'][e]['proved'] for e in p.ENGINES[family]], [old,new])
            self.assertEqual(len(block['changes']['new_proofs']), new-old)
            self.assertFalse(block['changes']['lost_proofs'])
        with (p.PUBLIC/'results.csv').open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 916)
        self.assertEqual(Counter(r['status'] for r in rows if not r['proved']), {'not_run':694})
        self.assertEqual({(r['family'],r['name']) for r in rows}, self.data.keys())
        self.assertEqual(Counter(r['status'] for r in rows if r['engine']=='v10'
                                 and r['split']=='fresh'), {'not_run':227,'import_error|import_error':7})

    def test_weakest_endpoint_and_rejections(self):
        first = dict(claim='certified_interval', status='verified_candidate',
                     objective='3/2', lower='1', proof_sha256='a', elapsed_s=0.1)
        second = dict(first, objective='2', lower='5/4', proof_sha256='b')
        good = audit.describe([(first,'accepted'),(second,'accepted')])
        self.assertEqual((good['bounded'],good['proved'],good['absolute_gap']), (1,0,1))
        bad = audit.describe([(first,'accepted'),(second,'rejected: bad bound')])
        self.assertEqual((bad['checked'],bad['bounded'],bad['absolute_gap']), (0,0,None))
        self.assertEqual(bad['par2_ms'], 20000)
        with self.assertRaises(ValueError):
            audit.describe([(first,'accepted')])

    def test_tampered_trials(self):
        slot, first = self.slots[0], self.trials[0]
        spec = self.data[slot[:2]]
        for change in (dict(repeat=True),dict(sha256='wrong'),dict(elapsed_s=11),
                       dict(status='import_error'),dict(elapsed_s=float('nan'))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.validate(dict(first, **change), slot, spec)
        with self.assertRaises(ValueError):
            audit.declared({k:v for k,v in first.items() if k!='proof_sha256'})
        with self.assertRaises(ValueError):
            p.decode('{"claim":1,"claim":2}')

    def test_replay_rejects_incomplete_or_reused_records(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            for name in ('run.json','checks.json','proofs.jsonl.gz'):
                shutil.copyfile(p.PUBLIC/name, d/name)
            first = self.trials[0]
            for rows in (self.trials[:-1], self.trials+[first],
                         [dict(first,proof_sha256='0'*64)], [first,first]):
                with gzip.open(d/'trials.jsonl.gz', 'wb') as out:
                    for r in rows:
                        out.write(p.encode(r)+b'\n')
                with self.assertRaises(ValueError):
                    audit.replay(d, self.data)
            with self.assertRaisesRegex(ValueError, 'full replay'):
                audit.audit(d, write=True)


if __name__ == '__main__':
    unittest.main()
