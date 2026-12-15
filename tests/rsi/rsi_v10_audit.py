"""Check the frozen panel, paired scoring and bindings of the public evidence."""
from collections import Counter, defaultdict
from fractions import Fraction as F
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rsi'))
from v10 import audit, comparison
from v10.panel10 import OA, PEERS, SIZES, generated

PROTOCOL = '01d04ae5bd42b92c5544c0aa5689ec39e4d089bd2e0e523ae9b28da0a81ee20a'
PINS = {
    "proofs.jsonl.gz": "6b991da23471fb5ebe1ec3623d9dc2572d37ac01d79bb29bf79a3e807eec6d60",
    "run.json": "a47707a62a71ef3bc7d8a024ab7dc8460c596a257a007c57c15aa97e38b70947",
    "trials.jsonl.gz": "c015909d550e46965bde16dd14dc674d4b5f11b4c67832eac2dc9083ab8b44cb"
}


class MixedProtocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = audit.inputs(public=False)
        cls.models = audit.frozen(cls.data)
        cls.panels = {k:sorted(n for n, m in cls.models.items() if m['panel'] == k)
                      for k in (*SIZES, 'public', 'controls')}

    def test_frozen_mixed_models(self):
        self.assertEqual(audit.digest((audit.PUBLIC/'protocol.json').read_bytes()), PROTOCOL)
        self.assertEqual({k:len(v) for k,v in self.panels.items()},
                         dict(fresh=20, residual=12, public=6, controls=2))
        for panel, name, n, _ in generated():
            p = audit.parse(self.data[name])
            cover = panel == 'fresh'
            m = 4 if cover else 6
            self.assertEqual(p['integer'], [True]*n + [False]*m)
            self.assertEqual(p['upper'], [1]*n + [1 if cover else None]*m)
            self.assertEqual(p['cost'], [int(cover)]*n + [1]*m)
            self.assertEqual(len(p['rows']), n if cover else 6)
            for j in range(n+m):
                self.assertTrue(any(row[j] for _,row,_ in p['rows']))
            for i,(kind,a,b) in enumerate(p['rows']):
                if cover:
                    self.assertEqual(kind, 'G')
                    self.assertTrue(0 < b <= sum(a))
                    self.assertTrue(set(a) <= {0,1})
                else:
                    self.assertEqual(kind, 'E')
                    self.assertEqual(a[n:], [int(i == j) for j in range(6)])
                    self.assertTrue(all(1 <= x <= 99 for x in a[:n]))
        first, second = self.panels['fresh'][:2]
        with self.assertRaises(ValueError):
            audit.frozen(dict(self.data, **{first:self.data[second]}))

    def test_balanced_schedule(self):
        slots = list(audit.schedule(self.models))
        self.assertEqual(len(slots), 368)
        counts = Counter((name, engine, pos) for name, _, pos, engine in slots)
        for n, model in self.models.items():
            for e in (*OA, *PEERS):
                expected = [1]*4 if model['panel']=='public' else [2,2,0,0] if e in OA else [0]*4
                self.assertEqual([counts[n,e,i] for i in range(1,5)], expected)

    def test_published_evidence(self):
        audit.check_source(audit.PUBLIC)
        self.assertEqual({f:audit.digest((audit.PUBLIC/f).read_bytes()) for f in audit.FILES}, PINS)
        groups = defaultdict(list)
        journal = audit.prior.records(audit.PUBLIC/'trials.jsonl.gz')
        for slot, r in zip(audit.schedule(self.models), journal, strict=True):
            n, _, _, e = slot
            audit.validate(r, slot, self.models[n])
            groups[n,e].append(r)
        scores, table = audit.score(self.models, groups)
        self.assertEqual((scores['models'], scores['attempts']), (40, 368))
        self.assertEqual(dict(scores, files=PINS), audit.read(audit.PUBLIC/'summary.json'))
        self.assertEqual(table, (audit.PUBLIC/'results.csv').read_bytes())
        archive = {audit.digest(audit.encode(p)):p
                   for p in audit.prior.records(audit.PUBLIC/'proofs.jsonl.gz')}
        self.assertEqual(set(archive), {r['proof_sha256'] for runs in groups.values()
                                        for r in runs if 'proof_sha256' in r})
        tree = next(r for (n,e),runs in groups.items() if n in self.panels['public']
                    for r in runs if r.get('route') == 'tree')
        proof = archive[tree['proof_sha256']]
        self.assertEqual(audit.replay_proof(proof, tree, None, None), 'needs public input')
        with self.assertRaises(ValueError):
            audit.replay_proof(proof, dict(tree, engine='v8'), None, None)
        r = next(r for (n,e),runs in groups.items() if n in self.panels['fresh'] and e == 'v10'
                 for r in runs if r.get('route') == 'lp')
        slot = tuple(r[k] for k in ('name','repeat','position','engine'))
        for change in (dict(engine='v8'), dict(repeat=True), dict(position=0),
                       dict(mps_sha256=''), dict(elapsed_s=11.), dict(lower='100000')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.validate(dict(r, **change), slot, self.models[r['name']])
        proof, raw = archive[r['proof_sha256']], self.data[r['name']]
        self.assertEqual(audit.replay_proof(proof, r, raw, None), 'lp')
        for change in (dict(engine='highs'), dict(lower='-1'), dict(objective='-1'), dict(point={})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.replay_proof(proof, dict(r, **change), raw, None)

    def setUp(self):
        self.groups = defaultdict(list)
        self.fresh, self.public = self.panels['fresh'], self.panels['public']
        for n, repeat, _, e in audit.schedule(self.models):
            record = dict(repeat=repeat, elapsed_s=.1, check_s=.01, checked_objective=10.)
            if e in OA:
                exact = e == 'v10' and n in self.fresh[:4]
                record.update(status='verified_candidate', objective='10',
                              claim='exact_optimal' if exact else 'certified_interval',
                              lower='10' if exact else '9')
                if e == 'v10' and n == self.public[0]:
                    record['lower'] = '19/2'
            else:
                record['status'] = 'optimal'
            self.groups[n,e].append(record)

    def score(self):
        return audit.score(self.models, self.groups)[0]

    def test_distinct_gates(self):
        result = self.score()
        self.assertTrue(result['score_gates_pass'])
        self.assertEqual(result['public']['stronger_bounds'], [self.public[0]])
        self.assertEqual(result['fresh']['v10']['par2_ms'], 16020)
        self.assertEqual(result['additional'], {'proved':4})
        for key, sizes in SIZES.items():
            self.assertEqual([(r['size'], r['n']) for r in result['scaling'][key]],
                             [(s, 4) for s in sizes])
        with patch.dict(self.groups[self.public[0], 'v10'][1], lower='9'):
            self.assertFalse(self.score()['score_gates_pass'])
        for r in self.groups[self.panels['residual'][0], 'v10']:
            r.update(claim='exact_optimal', lower='10')
        self.groups[self.fresh[0], 'v10'][1].update(claim='certified_interval', lower='9')
        self.assertFalse(self.score()['score_gates_pass'])

    def test_one_bad_repeat_preserves_no_credit(self):
        for panel, names in self.panels.items():
            name = names[-1]
            r = self.groups[name, 'v10'][1]
            for key, change in [('worse', dict(objective=str(F(10)+F(1, 10**20)))),
                                ('weaker_bounds', dict(lower=str(F(9)-F(1, 10**20)))),
                                ('weaker_bounds', dict(claim='exact_feasible'))]:
                with self.subTest(panel=panel, key=key), patch.dict(r, change):
                    result = self.score()
                    self.assertEqual(result[panel][key], [name])
                    self.assertFalse(result['score_gates_pass'])
            with patch.dict(r, {}):
                del r['checked_objective']
                self.assertEqual(self.score()[panel]['lost_points'], [name])
                self.assertFalse(self.score()['score_gates_pass'])

    def test_peer_tolerance_unpaired_and_worst(self):
        a, b, c, d, *rest = self.public
        self.groups[a, 'copt'][3]['checked_objective'] = 10.000001
        self.groups[b, 'copt'][0]['checked_objective'] = 10.0000011
        for r in self.groups[c, 'copt']:
            r['checked_objective'] = 9.
        del self.groups[d, 'copt'][2]['checked_objective']
        result = self.score()['public']
        self.assertEqual(result['wtl']['v10']['copt'],
                         dict(wins=[b], losses=[c], ties=[a,*rest], unpaired=[d]))
        self.assertEqual(result['wtl']['v8']['highs']['ties'], self.public)
        self.assertEqual(result['copt']['checked'], 5)
        self.assertNotIn('proved', result['copt'])

    def test_peer_bounds_are_separate_and_worst_across_attempts(self):
        name = self.public[0]
        peers = self.groups[name, 'copt']
        for r in peers:
            r['bound'] = 9.9
        peers[1]['bound'] = 7.75
        peers[2]['checked_objective'] = 11.5

        def endpoints():
            return {r['engine']:r for r in comparison.rows(self.groups, [name])}

        result = endpoints()
        self.assertEqual(result['copt']['bound_kind'], 'reported_numerical')
        self.assertEqual(result['copt']['weakest_lower'], '7.75')
        self.assertEqual(result['copt']['open_gap'], '3.75')
        self.assertEqual(result['highs']['open_gap'], '')
        self.assertEqual(result['v10']['bound_kind'], 'certified')
        self.assertEqual(result['v10']['open_gap'], '0.5')
        del peers[0]['bound']
        self.assertEqual(endpoints()['copt']['weakest_lower'], '')

    def test_missing_attempt_or_model(self):
        key = self.public[-1], 'highs'
        self.groups[key].pop()
        with self.assertRaises(ValueError):
            self.score()
        del self.groups[key]
        with self.assertRaises(ValueError):
            self.score()


if __name__ == '__main__':
    unittest.main()
