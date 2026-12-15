"""Offline v7 evidence integrity, interval scoring and regression guards."""
from collections import defaultdict
from fractions import Fraction as F
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

RSI = Path(__file__).resolve().parents[2] / 'tools/rsi'
sys.path[:0] = [str(RSI), str(RSI / 'v7')]
from v7 import audit


PINS = {
    'protocol.json': '79eba458c0d90d676b5aa05edd64d1f043fe518b4021b6fab3402ff3ea014154',
    'run.json': '92704145278b59c0654d5a728eb6225805eb0c888734503e77e94602d82b9423',
    'proofs.jsonl.gz': '74e5531225626aa7b3ece1ce099575645c762dd7cdfd3b8e5e24863bc38bed87',
    'trials.jsonl.gz': 'd0c7290ed20670bb50b201f2a9c1aca55099bf1632be14fb02882a306c84ab4f',
}


class RoundSeven(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = audit.inputs(public=False)
        cls.models = audit.frozen(cls.data)
        cls.groups = defaultdict(list)
        records = audit.records(audit.PUBLIC / 'trials.jsonl.gz')
        for slot, r in zip(audit.schedule(cls.models), records, strict=True):
            name, _, _, engine = slot
            audit.validate(r, slot, cls.models[name])
            cls.groups[name, engine].append(r)

    def test_pinned_evidence_and_schedule(self):
        for f, expected in PINS.items():
            self.assertEqual(audit.digest((audit.PUBLIC / f).read_bytes()), expected, f)
        audit.check_source(audit.PUBLIC)
        hashes = [audit.digest(audit.encode(p)) for p in audit.records(audit.PUBLIC / 'proofs.jsonl.gz')]
        self.assertCountEqual(hashes, {r['proof_sha256'] for runs in self.groups.values()
                                       for r in runs if 'proof_sha256' in r})
        self.assertEqual(len(self.groups), 144)
        for (name, _), runs in self.groups.items():
            public = self.models[name]['family'] == 'public'
            self.assertEqual(sorted(r['position'] for r in runs), [1, 2, 3, 4] if public else [1, 1, 2, 2])

    def test_published_scores(self):
        result, table = audit.score(self.models, self.groups)
        self.assertEqual((result['attempts'], result['models']), (576, 66))
        self.assertEqual(result['generated']['n'], 60)
        self.assertEqual(result['public']['n'], 6)
        files = {k: v for k, v in PINS.items() if k != 'protocol.json'}
        self.assertEqual(dict(result, files=files), audit.read(audit.PUBLIC / 'summary.json'))
        self.assertEqual(table, (audit.PUBLIC / 'results.csv').read_bytes())
        for block in [result['generated'], result['public'], *result['families'].values()]:
            for engine in audit.OA:
                stats = block[engine]
                self.assertTrue(stats['proved'] <= stats['bounded'] <= stats['checked'] <= block['n'])

    def test_schedule_and_tampering(self):
        row = self.groups['packing-12-3101', 'v7'][0]
        slot = (row['name'], 1, 1, 'v7')
        model = self.models[row['name']]
        self.assertEqual(row['claim'], 'certified_interval')
        for change in (dict(name='pk1'), dict(repeat=2), dict(repeat=True), dict(position=1.),
                       dict(engine='v6'), dict(rows=99), dict(cols=99), dict(mps_sha256='0'*64),
                       dict(check_s=-1), dict(elapsed_s=True), dict(elapsed_s=float('nan')),
                       dict(elapsed_s=audit.WALL+.1), dict(status='wall_limit'),
                       dict(checked_objective=0), dict(max_violation=1.1e-6), dict(point={}),
                       dict(route='residual'), dict(route='unsupported'), dict(claim='exact_optimal'),
                       dict(lower=row['objective']), dict(lower=str(F(row['objective'])+1))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.validate(dict(row, **change), slot, model)
        for field in ('proof_sha256', 'claim', 'point', 'objective', 'lower', 'checked_objective',
                      'max_violation'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit.validate({k: v for k, v in row.items() if k != field}, slot, model)
        for e in ('copt', 'highs'):
            peer = self.groups['gen-ip002', e][0]
            with self.assertRaises(ValueError):
                audit.validate(dict(peer, claim='exact_optimal', proof_sha256='0'*64),
                               (peer['name'], 1, peer['position'], e), self.models[peer['name']])
            self.assertIsNone(audit.bound(peer))

    def test_repeated_proof_cannot_change_interval(self):
        name = 'packing-12-3101'
        first, second, *_ = self.groups[name, 'v7']
        self.assertEqual(first['proof_sha256'], second['proof_sha256'])
        original = audit.records

        def records(path):
            for r in original(path):
                if path.name == 'trials.jsonl.gz' and r == second:
                    yield dict(r, lower=str(F(r['lower'])-1))
                else:
                    yield r

        # Verify the original once, then reject reuse of its hash with a changed bound.
        with patch.object(audit, 'records', records), self.assertRaisesRegex(ValueError, 'Inconsistent'):
            audit.replay(audit.PUBLIC, self.models, {name: self.data[name]}, None, False)

    def test_missing_or_duplicate_run(self):
        key = 'cover-12-3101', 'v7'
        groups = dict(self.groups)
        runs = groups.pop(key)
        with self.assertRaises(ValueError):
            audit.score(self.models, groups)
        for altered in (runs[:3], runs[1:]+runs[:1], runs[:3]+runs[:1]):
            with self.assertRaises(ValueError):
                audit.score(self.models, {**groups, key: altered})

    def test_contradictory_optima(self):
        key = 'residual-12-3101', 'v7'
        runs = self.groups[key]
        bad = dict(runs[-1], objective='2', lower='2', checked_objective=2.)
        with self.assertRaisesRegex(ValueError, 'Inconsistent exact'):
            audit.score(self.models, {**self.groups, key: runs[:-1]+[bad]})


class IntegerClaims(unittest.TestCase):
    def test_compound_proof(self):
        # 2x + s = 1. LP permits x=1/2, but x binary forces s=1.
        raw = b"""NAME          T
ROWS
 N  COST
 E  R
COLUMNS
    M0        'MARKER'                 'INTORG'
    X         R                    2
    M1        'MARKER'                 'INTEND'
    S         COST                 1
    S         R                    1
RHS
    B         R                    1
BOUNDS
 UP U         X                    1
ENDATA
"""
        r = dict(route='residual', point={'X': '0', 'S': '1'}, objective='1', lower='1')
        proof = dict(point=['0', '1'], dual=['0'], rule='residual')
        self.assertEqual(audit.replay_proof(proof, r, raw, None), 'residual')
        lp = dict(proof, rule='lp')
        self.assertEqual(audit.replay_proof(lp, dict(r, route='lp', lower='0'), raw, None), 'lp')
        for p, rec, data in [(lp, r, raw), (proof, dict(r, lower='0'), raw),
                             (proof, dict(r, objective='0'), raw), (proof, dict(r, point={}), raw),
                             (dict(proof, dual=['2']), r, raw), (lp, dict(r, route='lp'), raw),
                             (proof, r, raw.replace(b'2\n', b'1\n'))]:
            with self.subTest(proof=p, record=rec), self.assertRaises(ValueError):
                audit.replay_proof(p, rec, data, None)

    def setUp(self):
        # Score-only fixture with exactly enough successes to pass each gate.
        self.models = audit.read(audit.PUBLIC / 'protocol.json')['models']
        generated = sorted(n for n, m in self.models.items() if m['family'] != 'public')
        public = sorted(set(self.models)-set(generated))
        self.groups = defaultdict(list)
        for n, repeat, _, e in audit.schedule(self.models):
            r = dict(repeat=repeat, elapsed_s=.01, check_s=0., checked_objective=10.,
                     objective='10', status='node_limit', claim='exact_feasible')
            if e not in audit.OA:
                del r['claim']
                r['status'] = 'optimal'
            elif e == 'v7':
                if n in public[:2]:
                    r.update(objective='9', checked_objective=9.)
                if n in generated[:8] or n == public[0]:
                    r.update(claim='exact_optimal', lower=r['objective'])
                elif n in generated[8:20]:
                    r.update(claim='certified_interval', lower='8')
            self.groups[n, e].append(r)
        self.public, self.generated = public, generated

    def score(self):
        return audit.score(self.models, self.groups)[0]

    def test_thresholds(self):
        result = self.score()
        self.assertTrue(result['score_gates_pass'])
        self.assertEqual(result['additional'], {'proved': 8, 'bounded': 20})
        for name, change in [(self.generated[0], dict(claim='certified_interval', lower='9')),
                             (self.generated[19], dict(claim='exact_feasible')),
                             (self.public[0], dict(claim='certified_interval', lower='8')),
                             (self.public[1], dict(objective='10', checked_objective=10.))]:
            with self.subTest(name=name), patch.dict(self.groups[name, 'v7'][3], change):
                self.assertFalse(self.score()['score_gates_pass'])

    def test_gained_point_is_not_an_improvement_of_an_existing_point(self):
        name = self.public[1]
        del self.groups[name, 'v6'][1]['checked_objective']
        result = self.score()
        self.assertEqual(result['public']['gained_points'], [name])
        self.assertEqual(result['public']['improved'], self.public[:1])
        self.assertFalse(result['score_gates_pass'])

    def test_single_regression(self):
        for group, name in [('public', self.public[-1]), ('generated', self.generated[-1])]:
            old, new = self.groups[name, 'v6'][2], self.groups[name, 'v7'][2]
            # The exact worst-case objective distinguishes a change smaller than float resolution.
            with patch.dict(new, objective=str(F(10)+F(1, 10**20))):
                result = self.score()
                self.assertEqual(result[group]['worse'], [name])
                self.assertFalse(result['score_gates_pass'])
            with patch.dict(new, {}, clear=False):
                del new['checked_objective']
                result = self.score()
                self.assertEqual(result[group]['lost_points'], [name])
                self.assertFalse(result['score_gates_pass'])
            self.assertEqual(old['claim'], 'exact_feasible')
        # Leave enough gains to meet both numeric thresholds after losing one old optimum.
        for i in (20, 21):
            for row in self.groups[self.generated[i], 'v7']:
                row.update(claim='exact_optimal', lower='10')
        for row in self.groups[self.generated[-1], 'v6']:
            row.update(claim='exact_integer_optimal')
        result = self.score()
        self.assertEqual(result['generated']['lost_proofs'], [self.generated[-1]])
        self.assertEqual(result['additional'], {'proved': 9, 'bounded': 21})
        self.assertFalse(result['score_gates_pass'])


if __name__ == '__main__':
    unittest.main()
