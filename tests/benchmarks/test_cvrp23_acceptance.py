"""Test the two size-of-gain and repeatability criteria independently."""
import copy
from fractions import Fraction
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.rsi.cvrp22 import replay


class Acceptance(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(replay.frozen()['protocol'], replay.PROTOCOL)
        self.assertEqual(len(replay.schedule()), 462)
        self.assertEqual(len({(s['name'], s['seed']) for s in replay.schedule()}), 462)
        self.assertEqual(len(replay.old_endpoints()), 100)

    def test_both_panels_must_pass_each_target(self):
        rules = json.loads((replay.PUBLIC/'protocol.json').read_bytes())['gate']
        exact = {
            split: dict(base=dict(median_error_pct=4),
                        v22=dict(improved=wins, median_error_pct=2, median_gap_pct=20),
                        v23=dict(improved=wins, median_gap_pct=10))
            for split, wins in [('regression', 85), ('held_out', 38)]
        }
        self.assertTrue(all(g['passed'] for g in replay.gates(exact, rules).values()))
        for split in exact:
            for stage, key in [('v22', 'median_error_pct'), ('v23', 'median_gap_pct')]:
                for change in ('magnitude', 'breadth'):
                    data = copy.deepcopy(exact)
                    if change == 'magnitude':
                        data[split][stage][key] += Fraction(1, 10**10)
                    else:
                        data[split][stage]['improved'] -= 1
                    scores = replay.gates(data, rules)
                    self.assertFalse(scores[stage]['passed'])
                    self.assertTrue(scores['v22' if stage == 'v23' else 'v23']['passed'])

    def test_worst_endpoints_and_paired_wins(self):
        model = dict(name='example', customers='2', reference='100', split='held_out', optimal='yes')
        trials = [dict(base=dict(cost=103, lower=80, seconds=0.1),
                       v22=dict(cost=c, lower=80, seconds=0.2),
                       v23=dict(cost=c, lower=l, seconds=t))
                  for c, l, t in [(100, 100, 0.5), (101, 80, 0.4), (103, 99, 0.6)]]
        result = replay.score(model, trials, 'v23')
        self.assertEqual((result['cost'], result['lower'], result['median_ms']), (103, 80, 500))
        self.assertEqual(result['gap_pct'], Fraction(2300, 103))
        group = replay.describe([replay.score(model, trials, k) for k in replay.STAGES])
        self.assertEqual(group['v23']['median_ms'], 500)
        self.assertEqual(group['v23']['median_gap_pct'], result['gap_pct'])
        self.assertFalse(result['stable'] or result['improved'] or result['within_1pct'])
        self.assertFalse(replay.score(model, trials, 'v22')['improved'])
        trials[-1]['v22']['cost'] = trials[-1]['v23']['cost'] = 101
        trials[1]['v23']['lower'] = 100
        self.assertTrue(replay.score(model, trials, 'v22')['improved'])
        result = replay.score(model, trials, 'v23')
        self.assertTrue(result['improved'] and result['within_1pct'])
        self.assertFalse(result['certified_1pct'] or result['optimal'])

    def test_clock_and_witness_must_match_each_stage(self):
        model = dict(name='test', split='held_out', customers=1, reference=10, optimal='yes')
        proofs, stages = {}, {}
        for i, key in enumerate(replay.STAGES):
            witness = ({'routes': [[1]], 'labels': [0,5]}, {'routes': [[1]]}, {'flow': None})[i]
            proofs[key] = dict(name='test', stage=key, witness=witness)
            stages[key] = dict(proof_sha256=key, cost=10, lower=8, seconds=float(i+1))
        def audit():
            replay.check_record(model, stages, proofs, set(), None, {})
        audit()
        for field, value in [('seconds',2.), ('seconds',11.), ('proof_sha256','v22'),
                             ('cost',11), ('lower',9), ('lower',7)]:
            with self.subTest(field=field,value=value):
                original = stages['v23'][field]
                stages['v23'][field] = value
                with self.assertRaises(ValueError):
                    audit()
                stages['v23'][field] = original
