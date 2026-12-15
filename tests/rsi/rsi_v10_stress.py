"""The stress panel stays exploratory and independent of the primary decision."""
from collections import Counter, defaultdict
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rsi'))
from v10 import audit, stress

PROTOCOL = '386a7afbcbc8c9944608e0d2d3cf40688aefd8457ea4b08c856c1112b3497fc8'
PINS = {
    "proofs.jsonl.gz": "d00d52f17f899897e54972730a622aa375f76bba539c96f053a99d61cf36c3dc",
    "run.json": "ee4fcf044dec082c610e8b7fc5c609a06f7af3df8f59340883c61ef41205fe92",
    "trials.jsonl.gz": "4d99626d3cfb25b59bfed690ba3b683215035e1c8d5f954ae5f118276528e387"
}


class StressPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = stress.inputs()
        cls.models = stress.frozen(cls.data)

    def test_sparse_mixed_panel(self):
        self.assertEqual(stress.digest((stress.PUBLIC/'protocol.json').read_bytes()), PROTOCOL)
        self.assertEqual(Counter(m['discrete'] for m in self.models.values()),
                         {n:4 for n in (24, 32, 40, 56, 72)})
        for name, raw in self.data.items():
            n = self.models[name]['discrete']
            p = audit.parse(raw)
            self.assertEqual(p['integer'], [True]*n + [False]*8)
            self.assertEqual(p['cost'], [1]*(n+8))
            self.assertEqual(p['upper'], [1]*(n+8))
            self.assertEqual(len(p['rows']), n)
            for kind, a, b in p['rows']:
                self.assertEqual((kind, b, sum(a)), ('G', 2, 6))
                self.assertTrue(set(a) <= {0, 1})
            self.assertTrue(all(any(row[j] for _,row,_ in p['rows']) for j in range(n+8)))
        first, second, *_ = self.data
        with self.assertRaises(ValueError):
            stress.frozen(dict(self.data, **{first:self.data[second]}))

    def test_independent_scoring(self):
        groups = defaultdict(list)
        order = Counter()
        for n, repeat, pos, e in stress.schedule(self.models):
            order[n,e,pos] += 1
            exact = e == 'v10' and repeat != 4
            groups[n,e].append(dict(repeat=repeat, status='verified_candidate', elapsed_s=.1,
                objective='10', checked_objective=10., check_s=.01, lower='10' if exact else
                '19/2' if e == 'v10' else '9', claim='exact_optimal' if exact else 'certified_interval'))
        self.assertEqual(order, {(n,e,p):2 for n in self.models for e in ('v8','v10') for p in (1,2)})
        result, _ = stress.score(self.models, groups)
        self.assertTrue(result['post_hoc'])
        self.assertNotIn('score_gates_pass', result)
        self.assertNotIn('fresh', result)
        self.assertEqual(result['additional'], {'proved':0})
        self.assertEqual(result['stress']['v10']['par2_ms'], 5075)
        self.assertEqual(result['stress']['stronger_bounds'], sorted(self.models))
        self.assertEqual([x['size'] for x in result['scaling']['stress']], list(stress.SIZES))
        groups[n,e].pop()
        with self.assertRaises(ValueError):
            stress.score(self.models, groups)

    def test_evidence(self):
        audit.check_source(stress.PUBLIC)
        meta = stress.read(stress.PUBLIC/'run.json')
        self.assertEqual(meta['stress'], stress.hashes())
        primary = stress.read(audit.PUBLIC/'run.json')
        for key in ('source', 'v7', 'v8', 'v10', 'binaries', 'packages'):
            self.assertEqual(meta[key], primary[key])
        self.assertEqual({f:stress.digest((stress.PUBLIC/f).read_bytes()) for f in audit.FILES}, PINS)
        groups = defaultdict(list)
        journal = audit.prior.records(stress.PUBLIC/'trials.jsonl.gz')
        for slot, r in zip(stress.schedule(self.models), journal, strict=True):
            name, _, _, engine = slot
            audit.validate(r, slot, self.models[name])
            groups[name, engine].append(r)
        scores, table = stress.score(self.models, groups)
        self.assertEqual((scores['models'], scores['attempts']), (20, 160))
        self.assertEqual(dict(scores, files=PINS), stress.read(stress.PUBLIC/'summary.json'))
        self.assertEqual(table, (stress.PUBLIC/'results.csv').read_bytes())


if __name__ == '__main__':
    unittest.main()
