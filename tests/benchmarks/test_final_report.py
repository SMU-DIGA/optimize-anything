"""End-to-end rules for full-track journals. All fixtures here are offline."""
import csv
from fractions import Fraction as F
import gzip
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from tools.benchmarks import final_catalog as c, final_report as r, final_runner as runner
from tools.benchmarks.peers import encode


class FinalReport(unittest.TestCase):
    def test_population_and_inputs(self):
        spec = c.check()
        self.assertEqual((spec['models'],spec['suites'],len(spec['tracks'])),(15885,20,12))
        self.assertEqual(sum(item['input_bytes'] for item in spec['tracks'].values()),10043880475)
        self.assertEqual(sum(len(c.catalog(k)) for k in c.MPS),883)
        self.assertEqual(spec['tracks']['milp']['references'],dict(optimal=232,infeasible=7,feasible=1))
        self.assertEqual(spec['tracks']['lp']['references'],dict(rounded_optimum=97,unknown=1))
        self.assertEqual(spec['tracks']['bbob']['models'],2160)
        for name,entry in spec['tracks'].items():
            self.assertEqual(entry['population_sha256'],c.digest(encode(c.catalog(name))))
        with TemporaryDirectory() as directory:
            root = Path(directory)
            original = (c.PUBLIC/'linear.csv').read_bytes()
            (root/'linear.csv').write_bytes(original.replace(b'25fv47',b'hidden'))
            with self.assertRaisesRegex(ValueError,'Changed final roster'):
                c.catalog('lp',root)

    def test_archive_and_reference_exceptions(self):
        stats = r.check_archive()
        self.assertEqual(stats['trials'],392)
        self.assertEqual(stats['comparison'],dict(agree=91,open=7))
        oa,peer = stats['results']['oa'],stats['results']['highs']
        self.assertEqual(oa['trial_status'],dict(exact_optimal=182,no_claim=10,rejected=4))
        self.assertEqual(peer['trial_status'],dict(optimal=192,time_limit=4))
        self.assertEqual((oa['references']['differs'],peer['references']['differs']),(8,11))

    def test_coverage_failures(self):
        # 98 real identifiers with deliberately unsuccessful attempts, no witnesses.
        rows = c.catalog('lp')
        meta = json.loads((c.PUBLIC/'netlib.json').read_bytes())['meta']
        trials = [dict(suite=row['suite'],name=row['name'],sha256=row['sha256'],engine=engine,
                       repeat=rep,status='wall_limit',elapsed_ns=r.CAP,objective=None,bound=None,proof=None)
                  for i,row in enumerate(rows) for rep,engine in runner.order(i)]
        def read(header,events,*,replay=True):
            with TemporaryDirectory() as td, patch.object(c,'sources',return_value=iter((row,None) for row in rows)):
                file = Path(td)/'trial.gz'
                file.write_bytes(gzip.compress(b''.join(encode(t)+b'\n' for t in [header,*events])))
                return r.report('lp',file,replay=replay)
        stats, data = read(meta,trials)
        self.assertEqual(stats['results']['oa']['unresolved'],98)
        self.assertEqual(stats['results']['highs']['capped_ns'],196*r.CAP)
        self.assertEqual(len(list(csv.DictReader(StringIO(data.decode())))),98)
        for bad in (trials[:-1],trials+[trials[-1]],trials[1:],trials[:1]+trials[:-1]):
            with self.assertRaises(ValueError):
                read(meta,bad)
        for change in [dict(threads=True),dict(wall_seconds=20),dict(track='milp'),
                       dict(population_sha256='0'*64),dict(cli_flags=['--hybrid'])]:
            with self.assertRaises(ValueError):
                read(dict(meta,**change),trials)
        with self.assertRaisesRegex(ValueError,'Unverified journal'):
            read(meta,trials,replay=False)

    def test_replay_and_strict_records(self):
        row = c.catalog('lp')[0]
        t = dict(suite=row['suite'],name=row['name'],sha256=row['sha256'],engine='oa',repeat=0,
                 status='exact_optimal',elapsed_ns=5,objective='5',bound='5',
                 proof=dict(sha256=row['sha256'],format='oa-mps-1',evidence={}))
        def verify(proof):
            return dict(accepted=True,claim='exact_optimal',objective='5',global_bound='5')
        r.trial(t,row,0,'oa',verify)
        for change in (dict(repeat=False),dict(elapsed_ns=True),dict(elapsed_ns=r.CAP+1),
                       dict(status='wall_limit',objective=None,bound=None,proof=None),
                       dict(objective='6',bound='6'),dict(proof=None),dict(status='invalid_proof'),
                       dict(proof=dict(t['proof'],sha256='0'*64)),dict(sha256='0'*64),dict(extra=False)):
            with self.assertRaises(ValueError):
                r.trial(dict(t,**change),row,0,'oa',verify)
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            r.record(BytesIO(b'{"repeat":0,"repeat":1}\n'))

    def test_worse_repeat_and_conflicts(self):
        row = c.catalog('lp')[0]
        one = ('certified_global_gap',F(100),F(99),8)
        two = ('certified_global_gap',F(101),F(100),10)
        a = r.summarize_pair(row,'oa',[one,two])
        self.assertEqual((a['objective'],a['bound'],a['within_1pct']),(101,99,False))
        only = r.summarize_pair(row,'oa',[one,('no_claim',None,None,1)])
        self.assertFalse(only['feasible'] or only['bounded'] or only['within_1pct'])
        self.assertEqual(r.compare(a,dict(a,bound=F(103))),'conflict')
        with self.assertRaisesRegex(ValueError,'Contradictory'):
            r.summarize_pair(row,'oa',[one,('exact_infeasible',None,None,1)])


if __name__=='__main__':
    unittest.main()
