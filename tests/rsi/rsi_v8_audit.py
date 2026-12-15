"""Offline protocol, certificate identity and score checks for paired packing experiments."""
from collections import defaultdict
from fractions import Fraction as F
from itertools import product
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

RSI = Path(__file__).resolve().parents[2]/'tools/rsi'
sys.path.insert(0, str(RSI))
from v8 import audit
from v8.panel8 import panels
from v8.search import search
from v8.verify import WorkLimit, verify

PROTOCOL = '6e766ed3ec456a339022ec69e98ec87a906becdb06ff6386f15839de6fe8f2ce'

PINS = {
    'run.json': 'ccd02a442eff2667b7fb97dd39e11d0dc7a59cd25aaaf21c9ad8ddf77262423d',
    'proofs.jsonl.gz': 'b91eb67a1489596e57c8903e62511bc5921bffbafeedb6c1e4a77b994230f763',
    'trials.jsonl.gz': '3360e2c7685fff984979bc1f20af700bcce73aaf997ceb94a4dba7ec891ab34f',
}


class PackingProtocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = audit.inputs(public=False)
        cls.models = audit.frozen(cls.data)

    def test_frozen_design(self):
        self.assertEqual(audit.digest((audit.PUBLIC/'protocol.json').read_bytes()), PROTOCOL)
        self.assertEqual({k:len(v) for k, v in panels().items()},
                         dict(fresh=20, regression=20, controls=10, public=6))
        schedule = defaultdict(list)
        for name, repeat, position, engine in audit.schedule(self.models):
            schedule[name, engine].append((repeat, position))
        self.assertEqual(len(schedule), 112)
        for slots in schedule.values():
            self.assertEqual([r for r, _ in slots], [1, 2, 3, 4])
            self.assertEqual(sorted(p for _, p in slots), [1, 1, 2, 2])
        case = panels()['fresh'][0]
        with self.assertRaises(ValueError):
            audit.frozen(dict(self.data, **{case:self.data[panels()['regression'][0]]}))

    def test_published_evidence(self):
        audit.check_source(audit.PUBLIC)
        self.assertEqual({f:audit.digest((audit.PUBLIC/f).read_bytes()) for f in audit.FILES}, PINS)
        journal = audit.prior.records(audit.PUBLIC/'trials.jsonl.gz')
        groups = defaultdict(list)
        for slot, r in zip(audit.schedule(self.models), journal, strict=True):
            n, _, _, engine = slot
            audit.validate(r, slot, self.models[n])
            groups[n, engine].append(r)

        # The 36 repeated v7 inputs reproduce the original proof bytes on all
        # four attempts. This includes the six public cases even without MPS.
        history = audit.prior.records(audit.prior.PUBLIC/'trials.jsonl.gz')
        old = {(r['name'],r['repeat']):r['proof_sha256'] for r in history
               if r['engine'] == 'v7' and r['name'] in self.models}
        paired = {(n,r['repeat']):r['proof_sha256'] for (n,e), runs in groups.items()
                  if e == 'v7' and self.models[n]['panel'] != 'fresh' for r in runs}
        self.assertEqual(len(old), 36*4)
        self.assertEqual(old, paired)

        archived = {audit.digest(audit.encode(p)):p
                    for p in audit.prior.records(audit.PUBLIC/'proofs.jsonl.gz')}
        self.assertEqual(set(archived), {r['proof_sha256'] for runs in groups.values()
                                         for r in runs if 'proof_sha256' in r})
        scores, table = audit.score(self.models, groups)
        self.assertEqual((scores['models'], scores['attempts']), (56, 448))
        self.assertEqual(dict(scores, files=PINS), audit.read(audit.PUBLIC/'summary.json'))
        self.assertEqual(table, (audit.PUBLIC/'results.csv').read_bytes())

        record = next(r for runs in groups.values() for r in runs if r.get('route') == 'packing')
        slot = tuple(record[k] for k in ('name','repeat','position','engine'))
        for change in (dict(engine='v7'), dict(repeat=True), dict(position=0),
                       dict(mps_sha256=''), dict(elapsed_s=11.), dict(claim='certified_interval')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.validate(dict(record, **change), slot, self.models[record['name']])
        proof = archived[record['proof_sha256']]
        raw = self.data[record['name']]
        self.assertEqual(audit.replay_proof(proof, record, raw, None), 'packing')
        for change in (dict(engine='v7'), dict(lower='0'), dict(objective='1'), dict(point={})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.replay_proof(proof, dict(record, **change), raw, None)

    def setUp(self):
        self.groups = defaultdict(list)
        self.fresh = panels()['fresh']
        for name, repeat, _, engine in audit.schedule(self.models):
            exact = engine == 'v8' and name in self.fresh[:4]
            self.groups[name, engine].append(dict(
                repeat=repeat, claim='exact_optimal' if exact else 'certified_interval',
                objective='10', lower='10' if exact else '9', checked_objective=10.,
                status='verified_candidate', elapsed_s=.1, check_s=.01))

    def score(self):
        return audit.score(self.models, self.groups)[0]

    def test_required_gain_only_on_fresh_cases(self):
        result = self.score()
        self.assertTrue(result['score_gates_pass'])
        self.assertEqual(result['additional'], {'proved':4})
        self.assertEqual(result['fresh']['v8']['par2_ms'], 16020)
        self.assertEqual([s['n'] for s in result['scaling']['fresh']], [4]*5)
        self.groups[self.fresh[0], 'v8'][2].update(claim='certified_interval', lower='9')
        for r in self.groups[panels()['regression'][0], 'v8']:
            r.update(claim='exact_optimal', lower='10')
        result = self.score()
        self.assertEqual(result['fresh']['v8']['proved'], 3)
        self.assertEqual(result['regression']['v8']['proved'], 1)
        self.assertFalse(result['score_gates_pass'])

    def test_one_bad_repetition_fails_in_each_panel(self):
        for panel, names in panels().items():
            name = names[-1]
            run = self.groups[name, 'v8'][2]
            for key, change in [('worse', dict(objective=str(F(10)+F(1, 10**20)))),
                                ('weaker_bounds', dict(lower=str(F(9)-F(1, 10**20)))),
                                ('weaker_bounds', dict(claim='exact_feasible'))]:
                with self.subTest(panel=panel, key=key), patch.dict(run, change):
                    result = self.score()
                    self.assertEqual(result[panel][key], [name])
                    self.assertFalse(result['score_gates_pass'])
            with patch.dict(run, {}):
                del run['checked_objective']
                self.assertEqual(self.score()[panel]['lost_points'], [name])
                self.assertFalse(self.score()['score_gates_pass'])

    def test_missing_attempt_or_model(self):
        key = self.fresh[-1], 'v7'
        self.groups[key].pop()
        with self.assertRaises(ValueError):
            self.score()
        del self.groups[key]
        with self.assertRaises(ValueError):
            self.score()


class IndependentReplay(unittest.TestCase):
    def test_mixed_boxes_crossing_the_4096_assignment_limit(self):
        # Force both a prefix and a suffix. Include fixed, binary and nonbinary
        # variables, zero weights and a dual rounded to zero at a half step.
        rng = Random(8320)
        for upper in ([8]*4, [8,4,6,1,7], [0,8,1,8,4,5], [2]*8):
            n = len(upper)
            profits = [rng.randrange(1, 20) for _ in upper]
            rows = []
            for i in range(3):
                a = [rng.randrange(10) for _ in upper]
                a[i] = 0
                rows.append(('L', a, sum(u*v for u,v in zip(upper, a))//2))
            p = dict(names=list(range(n)), integer=[True]*n, upper=upper,
                     cost=[-v for v in profits], rows=rows)
            points = product(*(range(u+1) for u in upper))
            optimum = min(sum(c*x for c,x in zip(p['cost'], z)) for z in points
                          if all(sum(v*x for v,x in zip(a, z)) <= b for _, a,b in rows))
            self.assertLess(optimum, 0)
            for prices in (['0']*3, ['-1/2097152','-17/7','-100000']):
                with self.subTest(box=upper, prices=prices):
                    proof = dict(rule='packing', point=['0']*n, dual=prices)
                    with self.assertRaisesRegex(ValueError, 'better packing'):
                        verify(p, proof)
                    x, complete = search(p, proof)
                    self.assertTrue(complete)
                    self.assertEqual(verify(p, dict(proof, point=list(map(str, x)))),
                                     (optimum, optimum))

    def test_actual_replay_limit_does_not_prove_optimality(self):
        # At price -2 the relaxation cannot prune enough of this binary box.
        # Even a genuinely optimal witness must be rejected on incomplete replay.
        n = 30
        p = dict(names=list(range(n)), integer=[True]*n, upper=[1]*n,
                 cost=[-1]*n, rows=[('L', [1]*n, n)])
        proof = dict(rule='lp', point=['1']*n, dual=['-2'])
        self.assertEqual(verify(p, proof), (-n, -2*n))
        with self.assertRaises(WorkLimit):
            verify(p, dict(proof, rule='packing'))


if __name__ == '__main__':
    unittest.main()
