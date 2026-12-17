"""Coverage telemetry fixtures only. No measurements or solver results."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from tools.benchmarks import final_coverage as coverage
from tools.benchmarks import final_catalog as c
from tools.benchmarks.peers import decode, encode

CAP = coverage.WALL*10**9


def event(task, status='completed'):
    engine = task['engine']
    record = dict(task, status=status, elapsed_ns=CAP if status=='timeout' else 500,
                  launch_id=f"{task['task_id']:032x}", engine_version='1.0.0',
                  engine_sha256=sha256(engine.encode()).hexdigest(),
                  config_sha256=sha256((engine+'-flags').encode()).hexdigest(),
                  input_sha256=task['sha256'])
    if task['track']=='bbob':
        record.update(evaluations=task['evaluation_limit'],final_target_hit=False)
    return record


class Coverage(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.log = self.root/'launches.jsonl'

    def plan(self,track='tsp',peer='example'):
        path = self.root/track/'plan.jsonl'
        n = coverage.write_plan(track,peer,path)
        data = list(map(decode,path.read_bytes().splitlines()))
        self.assertEqual(n,4*len(c.catalog(track)))
        self.assertEqual(n,len(data))
        return data

    def write(self, records):
        self.log.write_bytes(b''.join(encode(r)+b'\n' for r in records))

    def test_queue_includes_every_model_with_no_reference_data(self):
        plan = self.plan()
        self.assertEqual(len(plan),444)
        self.assertEqual([t['engine'] for t in plan[:8]],
                         ['oa','example','example','oa','example','oa','oa','example'])
        for i,row in enumerate(c.catalog('tsp')):
            trials = plan[4*i:4*i+4]
            self.assertEqual({(r['engine'],r['repeat']) for r in trials},
                             {('oa',0),('oa',1),('example',0),('example',1)})
            for task in trials:
                self.assertFalse({'source','reference','reference_kind'} & task.keys())
                self.assertEqual(task['input'],f'inputs/{i:05}.{row["format"]}')
                self.assertEqual(task['sha256'],row['sha256'])
                self.assertIs(task['cold_start'],True)
                self.assertEqual((task['threads'],task['wall_seconds']),(1,30))
        with self.assertRaises(FileExistsError):
            coverage.write_plan('tsp','example',self.root/'tsp'/'plan.jsonl')

    def test_coverage_only_all_failures_and_multiple_suites(self):
        plan = self.plan('assignment')
        statuses = sorted(coverage.TERMINAL-{'completed'})
        records = [event(t,statuses[i%len(statuses)]) for i,t in enumerate(plan)]
        self.write(reversed(records))
        result = coverage.audit('assignment','example',self.log)
        self.assertIs(result['coverage_only'],True)
        self.assertIs(result['publishable'],False)
        self.assertEqual((result['models'],result['trials']),(84,336))
        self.assertEqual(result['journal_sha256'],sha256(self.log.read_bytes()).hexdigest())
        self.assertEqual(set(result['suites']),{'or-gap','or-gap-min'})
        self.assertEqual(json.loads(encode(result)),result)
        for suite, counts in result['suites'].items():
            for engine in ('oa','example'):
                actual = Counter(r['status'] for r in records
                                 if r['suite']==suite and r['engine']==engine)
                self.assertEqual(counts['terminal_counts'][engine],actual)
                self.assertEqual(sum(actual.values()),counts['models']*2)
        self.assertNotIn('optimal',result)
        self.assertNotIn('score',result)

    def test_missing_or_relabelled_records_rejected(self):
        records = [event(t) for t in self.plan('facility')]
        for invalid in [[],records[::2],records[:-1],records[1:]+[records[1]],records+[records[-1]]]:
            self.write(invalid)
            with self.assertRaises(ValueError):
                coverage.audit('facility','example',self.log)
        for key,wrong in [
                ('task_id',False), ('task_id',-1), ('protocol','v0'), ('track','tsp'),
                ('population_sha256','1'*64), ('peer','other'), ('engine','example'),
                ('repeat',1), ('threads',True), ('cold_start',1), ('cold_start',False),
                ('wall_seconds',11), ('sha256','2'*64), ('input_sha256','3'*64),
                ('input','inputs/00001.mps'), ('suite','custom'), ('name','renamed'),
                ('status','not_run'), ('status','optimal'), ('elapsed_ns',CAP+1),
                ('elapsed_ns',False), ('elapsed_ns',0), ('status','timeout'),
                ('engine_version','latest'), ('engine_version','1.0.1'),
                ('engine_sha256','0'*64), ('config_sha256','4'*64),
                ('launch_id',records[1]['launch_id']), ('proof',{}), ('reference',42)]:
            with self.subTest(field=key,wrong=wrong):
                self.write([dict(records[0],**{key:wrong}),*records[1:]])
                with self.assertRaises(ValueError):
                    coverage.audit('facility','example',self.log)
        self.write(records)
        with self.assertRaises(ValueError):
            coverage.audit('facility','copt',self.log)
        first = encode(records[0])
        for invalid in (b'{}',b'',b'null',b' '*4097,b'{"engine":"oa",'+first[1:]):
            self.log.write_bytes(invalid+b'\n')
            with self.assertRaisesRegex(ValueError,'line 1'):
                coverage.audit('facility','example',self.log)

    def test_model_identity_and_configuration_are_frozen(self):
        for track,peer in [('all','example'),('tsp','oa'),('tsp','x/y'),('tsp','')]:
            with self.assertRaises(ValueError):
                coverage.write_plan(track,peer,self.root/'bad.jsonl')
        self.write(event(t) for t in self.plan('milp','highs'))
        with self.assertRaisesRegex(ValueError,'HiGHS'):
            coverage.audit('milp','highs',self.log)

    def test_bbob_cap_and_target_metadata(self):
        plan = self.plan('bbob')
        self.assertEqual(len(plan),8640)
        self.assertEqual({t['evaluation_limit'] for t in plan},{200,300,500,1000,2000,4000})
        for task in plan:
            self.assertEqual(task['coco_version'],'2.8.2')
            self.assertEqual(task['evaluation_limit'],100*int(task['name'][-2:]))
        self.write(event(t) for t in plan)
        result = coverage.audit('bbob','example',self.log)
        self.assertEqual(result['models'],2160)
        self.assertIs(result['publishable'],False)
        for bad in [dict(evaluation_limit=201),dict(evaluations=201),dict(evaluations=-1),
                    dict(evaluations=True),dict(evaluations=0),dict(coco_version='2.7.0'),
                    dict(final_target_hit=1),dict(status='error',final_target_hit=True)]:
            self.write([dict(event(plan[0]),**bad)])
            with self.assertRaisesRegex(ValueError,'line 1'):
                coverage.audit('bbob','example',self.log)


if __name__ == '__main__':
    main()
