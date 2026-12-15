"""Offline checks of the frozen v6 trial journal and acceptance gates, without solvers."""
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi/v6'))
import audit


PINS = {
    'protocol.json': '6e4d58a71554cba3c6ee77a7829020fcb04293632409a0b98f85eaa1a4f9d13d',
    'run.json': 'c81591f5ec086f472fc1a94fcd27e330ad8ee274f2e0251be524022c9eaebe34',
    'proofs.jsonl.gz': 'b26382bfc8bc44575b3c6e3a7a082c5577088a85ea64e7e0f79f3ad9155e66e2',
    'trials.jsonl.gz': '774ff0967c9670ca7f93553ca3c92abdfdef2bc097823e530659597fdb68e5e0',
}


class RoundSix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = audit.frozen()
        cls.groups = defaultdict(list)
        journal = audit.records(audit.PUBLIC / 'trials.jsonl.gz')
        for expected, record in zip(audit.schedule(cls.models), journal, strict=True):
            name, _, _, engine = expected
            audit.validate(record, expected, cls.models[name])
            cls.groups[name, engine].append(record)

    def test_frozen_evidence(self):
        for name, expected in PINS.items():
            self.assertEqual(sha256((audit.PUBLIC / name).read_bytes()).hexdigest(), expected, name)
        run = audit.read(audit.PUBLIC / 'run.json')
        self.assertEqual(run['source'], {k: audit.digest((audit.ROOT / k).read_bytes()) for k in audit.SOURCES})
        proofs = [audit.digest(audit.encode(p)) for p in audit.records(audit.PUBLIC / 'proofs.jsonl.gz')]
        self.assertCountEqual(proofs, {r['proof_sha256'] for runs in self.groups.values()
                                       for r in runs if 'proof_sha256' in r})

    def test_proof_is_bound_to_recorded_point_and_objective(self):
        proof = next(audit.records(audit.PUBLIC / 'proofs.jsonl.gz'))
        row = self.groups['netlib-adlittle', 'v6'][0]
        self.assertEqual(row['proof_sha256'], audit.digest(audit.encode(proof)))
        for mutation in (dict(objective='0'), dict(point={})):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                audit.replay_bundle(proof, dict(row, **mutation), None, None)

    def test_rebuild_published_scores(self):
        self.assertEqual(len(self.groups), 244)
        for (name, _), runs in self.groups.items():
            self.assertEqual([r['repeat'] for r in runs], [1, 2, 3, 4])
            public = 'source_sha256' in self.models[name]
            self.assertEqual(sorted(r['position'] for r in runs), [1, 2, 3, 4] if public else [1, 1, 2, 2])
        result, table = audit.score(self.models, self.groups)
        self.assertEqual(result['attempts'], 976)
        self.assertTrue(result['score_gates_pass'])
        self.assertEqual(result['additional'], 8)
        self.assertEqual(result['panels']['netlib7']['v6']['proved'], 7)
        self.assertEqual(result['panels']['netlib7']['v6']['hit'], 6)
        self.assertEqual(result['panels']['mip4']['v6']['proved'], 0)
        self.assertEqual(result['panels']['synthetic60']['v6']['proved'], 60)
        files = {name: h for name, h in PINS.items() if name != 'protocol.json'}
        self.assertEqual(dict(result, files=files), audit.read(audit.PUBLIC / 'summary.json'))
        self.assertEqual(table, (audit.PUBLIC / 'results.csv').read_bytes())

    def test_malformed_trials(self):
        row = self.groups['netlib-scagr7', 'v6'][0]
        expected = ('netlib-scagr7', 1, 1, 'v6')
        for mutation in (dict(repeat=2), dict(position=2), dict(repeat=True), dict(position=1.0),
                         dict(engine='v5'), dict(name='netlib-sc105'),
                         dict(mps_sha256='0' * 64), dict(rows=1), dict(cols=1),
                         dict(elapsed_s=0), dict(elapsed_s=True), dict(elapsed_s=audit.WALL + .01),
                         dict(check_s=-1), dict(check_s=float('nan')), dict(elapsed_s=float('inf')),
                         dict(status='wall_limit'), dict(claim='exact_feasible'), dict(route='v5'),
                         dict(point={}), dict(checked_objective=0), dict(max_violation=1.01e-6)):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                audit.validate(dict(row, **mutation), expected, self.models[expected[0]])
        for field in ('proof_sha256', 'claim', 'point', 'checked_objective', 'max_violation'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit.validate({k: v for k, v in row.items() if k != field}, expected, self.models[expected[0]])
        peer = self.groups['netlib-scagr7', 'highs'][0]
        with self.assertRaises(ValueError):
            audit.validate(dict(peer, claim='exact_optimal', proof_sha256=row['proof_sha256']),
                           ('netlib-scagr7', 1, 2, 'highs'), self.models[expected[0]])

    def test_reference_hits_are_independent_of_proof(self):
        for name, hit, proved in [('netlib-scagr7', False, True), ('markshare_4_0', True, False)]:
            for r in self.groups[name, 'v6']:
                self.assertEqual(audit.exact(r), proved)
                self.assertEqual(audit.hit(r, self.models[name]), hit)
        row = self.groups['sparse-16-2401', 'v6'][0]
        spec = self.models[row['name']]
        self.assertTrue(audit.hit(row, spec))
        wrong = Fraction(spec['reference']) + Fraction(1, 10**20)
        self.assertEqual(float(wrong), row['checked_objective'])
        self.assertFalse(audit.hit(row, dict(spec, reference=str(wrong))))

    def test_incomplete_or_duplicate_repetitions(self):
        key = ('netlib-sc105', 'v6')
        runs = self.groups[key]
        for i in range(4):
            with self.subTest(i=i), self.assertRaises(ValueError):
                audit.score(self.models, {**self.groups, key: runs[:i] + runs[i+1:]})
        with self.assertRaises(ValueError):
            audit.score(self.models, {**self.groups, key: runs[:3] + runs[:1]})

    def with_timeout(self, names):
        groups = dict(self.groups)
        for name in names:
            runs = self.groups[name, 'v6']
            slot = {k: runs[-1][k] for k in ('name', 'repeat', 'position', 'engine', 'mps_sha256')}
            last = dict(slot, status='wall_limit', elapsed_s=audit.WALL + .01, check_s=0)
            audit.validate(last, (name, 4, last['position'], 'v6'), self.models[name])
            groups[name, 'v6'] = runs[:-1] + [last]
        return audit.score(self.models, groups)[0]

    def test_one_timeout_removes_stable_credit(self):
        result = self.with_timeout(['netlib-sc105'])
        self.assertEqual(result['lost_points'], ['netlib-sc105'])
        self.assertEqual(result['lost_proofs'], ['netlib-sc105'])
        self.assertEqual(result['panels']['netlib7']['v6']['proved'], 6)
        self.assertFalse(result['score_gates_pass'])
        mip = self.with_timeout(['neos5'])
        self.assertEqual(mip['lost_proofs'], [])
        self.assertEqual(mip['lost_points'], ['neos5'])
        self.assertFalse(mip['score_gates_pass'])

    def test_one_feasible_only_result_loses_proof_but_keeps_point(self):
        key = ('netlib-sc105', 'v6')
        first, *rest = self.groups[key]
        feasible = dict(first, route='no_basis', status='iteration_limit', claim='exact_feasible')
        result, _ = audit.score(self.models, {**self.groups, key: [feasible, *rest]})
        self.assertEqual(result['lost_points'], [])
        self.assertEqual(result['lost_proofs'], ['netlib-sc105'])
        self.assertFalse(result['score_gates_pass'])

    def test_both_lp_thresholds(self):
        for panel, threshold in [('new17', 4), ('netlib7', 5)]:
            gains = [n for n, spec in self.models.items() if spec['panel'] == panel
                     and all(map(audit.exact, self.groups[n, 'v6']))
                     and not any(map(audit.exact, self.groups[n, 'v5']))]
            for target in (threshold, threshold - 1):
                original = 8 if panel == 'new17' else 7
                result = self.with_timeout(gains[:original - target])
                self.assertEqual(result['panels'][panel]['v6']['proved'], target)
                self.assertEqual(result['score_gates_pass'], target == threshold)

    def test_one_worse_objective_even_below_float_resolution(self):
        key = ('neos5', 'v6')
        first, *rest = self.groups[key]
        worse = Fraction(first['objective']) + Fraction(1, 10**20)
        self.assertEqual(float(worse), first['checked_objective'])
        groups = {**self.groups, key: [dict(first, objective=str(worse)), *rest]}
        result, _ = audit.score(self.models, groups)
        self.assertEqual(result['worse'], ['neos5'])
        self.assertFalse(result['score_gates_pass'])


if __name__ == '__main__':
    unittest.main()
