"""Check paired scores, the serial schedule, and independent replay bindings."""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from v9 import audit


PINS = {
    'protocol.json': '768bd0dfecaf9ca6188bcdf6a852588949b27a9e8a0002f33764d221cdbdff29',
    'run.json': '27854961455f981148d4dbf026c4e34adef3062c879d3fec7f4a5d482619247d',
    'proofs.jsonl.gz': '550234165ef9f40cf09ece8d508f59bfabb34312e1cd6c2001c634cbc1d294fe',
    'trials.jsonl.gz': 'cc87684ea598b44bdfe350e8049c4ff6470dc8486d17b679a15dbbe744284c79',
}


class RoundNine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = audit.frozen()
        cls.groups = defaultdict(list)
        cls.proofs = {audit.digest(audit.encode(p)): p
                      for p in audit.records(audit.PUBLIC/'proofs.jsonl.gz')}
        journal = audit.records(audit.PUBLIC/'trials.jsonl.gz')
        for slot, record in zip(audit.schedule(cls.models), journal, strict=True):
            name, _, _, engine = slot
            audit.validate(record, slot, cls.models[name])
            cls.groups[name, engine].append(record)

    def test_evidence(self):
        for name, key in PINS.items():
            self.assertEqual(audit.digest((audit.PUBLIC/name).read_bytes()), key)
        self.assertEqual(audit.source_hashes(), audit.read(audit.PUBLIC/'run.json')['v9'])
        self.assertEqual(len(self.groups), 228)
        self.assertEqual(self.proofs.keys(), {r['proof_sha256'] for trials in self.groups.values()
                                              for r in trials if 'proof_sha256' in r})
        for (name, _), trials in self.groups.items():
            positions = sorted(r['position'] for r in trials)
            self.assertEqual(positions, [1,2,3,4] if name.startswith('netlib-') else [1,1,2,2])

    def test_scores(self):
        summary, table = audit.score(self.models, self.groups)
        self.assertEqual((summary['models'], summary['attempts']), (87, 912))
        self.assertEqual(summary['panels']['netlib27']['n'], 27)
        self.assertEqual(summary['panels']['synthetic60']['n'], 60)
        files = {k:v for k,v in PINS.items() if k != 'protocol.json'}
        self.assertEqual(dict(summary, files=files), audit.read(audit.PUBLIC/'summary.json'))
        self.assertEqual(table, (audit.PUBLIC/'results.csv').read_bytes())

    def test_reject_bad_record(self):
        name = 'box-dense-16-4901'
        record = self.groups[name,'v9'][0]
        slot = (name, record['repeat'], record['position'], 'v9')
        self.assertEqual(record['route'], 'bounded')
        for delta in (dict(repeat=True), dict(position=5), dict(engine='v6'), dict(rows=17),
                      dict(mps_sha256='0'*64), dict(objective='0'), dict(claim='exact_feasible'),
                      dict(point={}), dict(status='wall_limit'), dict(elapsed_s=0),
                      dict(elapsed_s=float('nan')), dict(max_violation=2e-6),
                      dict(route='unsupported'), dict(rejected='invalid')):
            with self.subTest(change=delta), self.assertRaises(ValueError):
                audit.validate(dict(record, **delta), slot, self.models[name])
        forged = deepcopy(self.proofs[record['proof_sha256']])
        forged['point']['X0'] = '-12345678'
        with self.assertRaisesRegex(ValueError, 'Unbound'):
            audit.replay_proof(forged, record, None, None)
        # The candidate route cannot be attributed to v6 or to a native peer.
        for other in ('v6', 'copt', 'highs'):
            with self.assertRaises(ValueError):
                audit.validate(dict(record, engine=other), (*slot[:3], other), self.models[name])

    def test_missing_and_inconsistent_scores(self):
        groups = dict(self.groups)
        key = 'box-dense-16-4901', 'v9'
        trials = groups.pop(key)
        with self.assertRaises(ValueError):
            audit.score(self.models, groups)
        for changed in (trials[:3], trials[2:]+trials[:2], trials[:-1]+[dict(trials[-1], objective='-12345678')]):
            with self.assertRaises(ValueError):
                audit.score(self.models, {**groups, key: changed})

    def test_rejection_gate(self):
        groups = dict(self.groups)
        key = 'netlib-sc105', 'v9'
        runs = groups[key]
        groups[key] = runs[:3] + [dict(repeat=4, status='time_limit', elapsed_s=9.75, check_s=0)]
        rejected, _ = audit.score(self.models, groups)
        self.assertIn('netlib-sc105', rejected['lost_proofs'])
        self.assertIn('netlib-sc105', rejected['lost_points'])
        self.assertIn('netlib-sc105', rejected['lost_history'])
        self.assertFalse(rejected['score_gates_pass'])


if __name__ == '__main__':
    unittest.main()
