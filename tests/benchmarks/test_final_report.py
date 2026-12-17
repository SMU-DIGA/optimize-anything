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
from tools.benchmarks import final_worker as worker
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
        # Every track names its public ranking or states that none exists.
        self.assertEqual(spec['tracks']['milp']['leaderboard']['instances'],'same')
        self.assertEqual(spec['tracks']['lp']['leaderboard']['instances'],'none')
        self.assertIsNone(spec['tracks']['knapsack']['leaderboard'])
        self.assertEqual(spec['tracks']['qplib']['classes'],dict(qp=25,qcqp=109,miqp=144,miqcqp=175))
        self.assertEqual(sum('classes' in entry for entry in spec['tracks'].values()),1)
        self.assertEqual(spec['mps']['tiers'],dict(quick=10,standard=30))
        self.assertEqual(spec['mps']['wall_seconds'],30)
        self.assertEqual(spec['mps']['schema'],runner.SCHEMA)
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
        self.assertEqual(stats['objectives'],dict(tie=91,highs_only=5,neither=2))
        self.assertEqual((oa['near_reference'],peer['near_reference'],oa['reference_values']),(89,94,97))
        self.assertEqual(oa['solved_within_ms'],{'100':12,'1000':80,'10000':91})
        self.assertEqual((oa['shifted_geomean_ms'],peer['shifted_geomean_ms']),(915,341))
        # Distance from the reference optimum separates plans that a count of plans merges.
        milp = json.loads((c.PUBLIC/'miplib-v57.json').read_bytes())
        oa,peer = milp['results']['oa'],milp['results']['highs']
        self.assertEqual([(e['feasible'],e['near_reference'],e['reference_10pct']) for e in (oa,peer)],
                         [(104,31,55),(124,47,81)])
        self.assertEqual(milp['objectives'],dict(oa=17,highs=58,tie=15,oa_only=14,highs_only=34,neither=102))
        self.assertEqual(sum(milp['objectives'].values()),240)
        # The standard limit helps HiGHS far more than the stretched OA schedule.
        long = {k: json.loads((c.PUBLIC/(k+'.json')).read_bytes()) for k in r.STANDARD}
        self.assertEqual({k: (v['protocol'],v['meta']['wall_seconds'],v['meta']['schema'],v['archive_sha256'])
                          for k,v in long.items()},
                         {k: ('rsi-final-3',30,'oa-final-mps-2',sha) for k,(_,sha) in r.STANDARD.items()})
        lp,milp = (long[k]['results'] for k in ('netlib-v57-30s','miplib-v57-30s'))
        self.assertEqual([(e['optimal'],e['solved_within_ms']['30000'],e['shifted_geomean_ms'])
                          for e in (lp['oa'],lp['highs'])],[(91,91,1443),(96,96,485)])
        self.assertEqual([(e['feasible'],e['near_reference'],e['reference_10pct'],e['optimal'])
                          for e in (milp['oa'],milp['highs'])],[(112,35,62,14),(165,77,119,37)])
        self.assertEqual(milp['highs']['trial_status']['checkpoint'],26)
        self.assertEqual(long['miplib-v57-30s']['objectives'],
                         dict(oa=14,highs=72,tie=20,oa_only=6,highs_only=59,neither=69))

    def test_coverage_failures(self):
        # 98 real identifiers with deliberately unsuccessful attempts, no witnesses.
        rows = c.catalog('lp')
        meta = json.loads((c.PUBLIC/'netlib.json').read_bytes())['meta']
        quick = runner.TIERS['quick']*10**9
        trials = [dict(suite=row['suite'],name=row['name'],sha256=row['sha256'],engine=engine,
                       repeat=rep,status='wall_limit',elapsed_ns=quick,objective=None,bound=None,proof=None)
                  for i,row in enumerate(rows) for rep,engine in runner.order(i)]
        def read(header,events,*,replay=True):
            with TemporaryDirectory() as td, patch.object(c,'sources',return_value=iter((row,None) for row in rows)):
                file = Path(td)/'trial.gz'
                file.write_bytes(gzip.compress(b''.join(encode(t)+b'\n' for t in [header,*events])))
                return r.report('lp',file,replay=replay)
        stats, data = read(meta,trials)
        self.assertEqual(stats['results']['oa']['unresolved'],98)
        self.assertEqual(stats['results']['highs']['capped_ns'],196*quick)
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
        # Nothing finished, so every model is charged exactly the limit.
        self.assertEqual(stats['results']['oa']['shifted_geomean_ms'],10000)
        self.assertEqual(stats['results']['oa']['solved_within_ms'],{'100':0,'1000':0,'10000':0})
        self.assertEqual(stats['objectives'],dict(neither=98))

        # Current journals bind the live collector and may keep incumbents of stopped HiGHS runs.
        def header(tier):
            return dict(meta,schema=runner.SCHEMA,tier=tier,wall_seconds=runner.TIERS[tier],
                        worker_sha256=runner.file_sha(runner.WORKER),
                        collector_sha256=runner.file_sha(Path(runner.__file__)))
        kept = [dict(t,status='checkpoint',objective=7.5,bound=None if t['repeat'] else 1.0)
                if t['engine']=='highs' else t for t in trials]
        stats, data = read(header('quick'),kept)
        peer = stats['results']['highs']
        self.assertEqual((peer['feasible'],peer['bounded'],peer['unresolved']),(98,0,98))
        self.assertEqual((peer['capped_ns'],peer['trial_status']),(196*quick,dict(checkpoint=196)))
        self.assertEqual(stats['objectives'],dict(highs_only=98))
        with self.assertRaisesRegex(ValueError,'Invalid HiGHS result'):
            read(meta,kept)
        with self.assertRaisesRegex(ValueError,'Invalid HiGHS result'):
            read(header('quick'),[dict(t,objective=None) if t['engine']=='highs' else t for t in kept])
        # The standard limit charges and validates against its own length.
        slow = [dict(t,elapsed_ns=r.CAP) for t in trials]
        stats, data = read(header('standard'),slow)
        self.assertEqual(stats['results']['oa']['capped_ns'],196*30*10**9)
        self.assertEqual(stats['results']['oa']['shifted_geomean_ms'],30000)
        self.assertEqual(set(stats['results']['oa']['solved_within_ms']),{'100','1000','10000','30000'})
        for bad in [(header('standard'),trials),(dict(header('quick'),tier='long'),trials),
                    (dict(header('quick'),wall_seconds=60),trials),(dict(meta,tier='quick'),trials),
                    (dict(header('quick'),collector_sha256=runner.LEGACY_COLLECTOR),trials)]:
            with self.assertRaises(ValueError):
                read(*bad)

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

    def test_reference_distance_and_head_to_head(self):
        row = dict(c.catalog('lp')[0],reference_kind='optimal',reference='200')
        def pair(*costs):
            return r.summarize_pair(row,'oa',[('exact_feasible',F(x),None,5) for x in costs])
        near, far = pair(201,202), pair(202,221)
        # The worse run decides, and no bound is needed.
        self.assertEqual((near['reference_gap'],near['near_reference'],near['within_1pct']),(F(1,100),True,False))
        self.assertEqual((far['reference_gap'],far['near_reference'],far['reference_10pct']),(F(21,200),False,False))
        self.assertTrue(pair(210,220)['reference_10pct'])
        self.assertIsNone(far['solved_ns'])
        # A plan below a best-known value still counts as near it.
        self.assertTrue(r.summarize_pair(dict(row,reference_kind='feasible'),'oa',
                                         [('exact_feasible',F(150),None,5)]*2)['near_reference'])
        for kind in ('unknown','infeasible'):
            blank = r.summarize_pair(dict(row,reference_kind=kind,reference=''),'oa',
                                     [('exact_feasible',F(201),None,5)]*2)
            self.assertEqual((blank['reference_gap'],blank['near_reference']),(None,False))
        none = r.summarize_pair(row,'oa',[('no_claim',None,None,1)]*2)
        self.assertEqual((none['reference_gap'],none['near_reference'],none['reference_10pct']),(None,False,False))
        done = r.summarize_pair(row,'oa',[('exact_optimal',F(200),F(200),3),('exact_optimal',F(200),F(200),9)])
        self.assertEqual((done['solved_ns'],done['reference_gap']),(9,0))
        self.assertEqual([r.better(a,b) for a,b in [(near,far),(far,near),(near,near),(near,none),
                                                     (none,far),(none,none)]],
                         ['oa','highs','tie','oa_only','highs_only','neither'])
        self.assertEqual(r.better(dict(objective=F(10**9)),dict(objective=F(10**9+500))),'tie')

    def test_stopped_highs_keeps_only_timely_incumbents(self):
        with TemporaryDirectory() as td:
            path = Path(td)/'input.peer.partial'
            best = worker.Incumbent(path,start=worker.monotonic(),deadline=worker.monotonic()+30)
            best.see(None,3.0)
            self.assertFalse(path.exists())
            best.see(9.0,float('-inf'),True)
            best.see(12.0,4.0,True)
            best.see(8.0,5.0)
            kept = json.loads(path.read_text())
            self.assertEqual((kept['status'],kept['objective'],kept['bound']),('checkpoint',8.0,5.0))
            self.assertEqual(runner.checkpoint(path,10),dict(objective=8.0,bound=5.0))
            # Reports after the deadline are ignored by the worker and by the collector.
            best.deadline = 0
            best.see(1.0,1.0,True)
            self.assertEqual(json.loads(path.read_text())['objective'],8.0)
            for change in (dict(at_s=9.8),dict(at_s=-1.0),dict(status='optimal'),dict(objective=None),
                           dict(objective=8),dict(bound='5')):
                path.write_text(json.dumps(dict(kept,**change)))
                self.assertIsNone(runner.checkpoint(path,10))
            path.write_text('{"status":"checkpoint"')
            self.assertIsNone(runner.checkpoint(path,10))
            self.assertIsNone(runner.checkpoint(Path(td)/'missing',10))


if __name__=='__main__':
    unittest.main()
