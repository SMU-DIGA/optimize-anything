"""Cumulative checkpoints, held-out gates, and independent point replay."""
from copy import deepcopy
from fractions import Fraction as F
from pathlib import Path
import sys
from time import monotonic
import unittest

TOOLS = Path(__file__).resolve().parents[1]/'tools'
sys.path[:0] = [str(TOOLS/'rsi/milp'), str(TOOLS/'benchmarks')]
from rounds import digest, encode, schedule, screen
from review import check_trial, compare, quality, stamps, summarize
from milp.improve import stage
from milp.model import parse


RAW = b"""NAME model
ROWS
 N cost
 G row
COLUMNS
    x cost 1 row 2
RHS
    rhs row 1
BOUNDS
 UI box x 3
ENDATA
"""


class Rounds(unittest.TestCase):
    def test_frozen_panel(self):
        panel = screen()
        order = list(schedule(panel))
        self.assertEqual(len(order), 126)
        for i in range(3):
            names = [s['name'] for s in order if s['repeat'] == i]
            self.assertEqual(len(set(names)), 42)
            self.assertEqual(sum(panel[n]['split'] == 'held_out' for n in names), 9)

    def test_stage_keeps_exact_incumbent(self):
        def search(p, x, end, offer):
            self.assertFalse(offer([F(1, 2)]))
            self.assertFalse(offer([F(3)]))
            self.assertTrue(offer([F(1)]))
            self.assertFalse(offer([F(0)]))

        start = monotonic()
        x, cost, part = stage(search, parse(RAW), [F(2)], F(2), F(1), start, start+1)
        self.assertEqual((x, cost), ([1], 1))
        self.assertEqual((part['offered'], part['rejected'], len(part['events'])), (4, 2, 1))

    def test_thresholds_and_unreported_repeats(self):
        self.assertEqual(quality(F('-99'), 'opt', '-100')[1:], (1, 0))
        self.assertEqual(quality(F(0), 'best', '0'), (None, 0, 0))
        times = {}
        stamps(0.1, F(-99), F(-100), times)
        self.assertEqual(times, {'first': 0.1})
        stamps(0.2, F(-100), F(-101), times)
        stamps(0.3, F(-101), F(-101), times)
        self.assertEqual(times, dict(first=0.1, target=0.2, proof=0.3))
        ok = dict(cost=F(2), lower=F(1), seconds=0.4, stop='ok', first=0.2)
        missing = dict(cost=None, lower=F(1), seconds=0.9, stop='no_proposal')
        row = summarize({}, 'v14', [ok, ok, missing], ('opt', '2'))
        self.assertEqual((row['first_ms'], row['median_ms'], row['within_1pct']), (None, 400, 0))

    def test_held_out_gain_and_loss(self):
        models = {'a': dict(split='held_out'), 'b': dict(split='regression')}
        old = dict(cost=F(3), lower=F(1), failed=False)
        better = dict(old, cost=F(2))
        runs = {(n, v): [old if v == 'v12' else better]*3 for n in models for v in ('v12','v13')}

        def passed():
            return compare(models, runs, 'v12', 'v13', {'b':old})['passed']

        self.assertTrue(passed())
        runs['a','v13'][1] = old
        self.assertFalse(passed())
        runs['a','v13'][1] = better
        runs['b','v13'][0] = dict(better, lower=F(0))
        self.assertFalse(passed())
        runs['b','v13'][0] = dict(better, failed=True)
        self.assertFalse(passed())

    def test_replay_rejects_swaps_forged_values_and_timing(self):
        sha = digest(RAW)
        model = dict(sha256=sha, variables=1)
        proof = dict(proof=dict(model=sha, prices=['1/2'], point=['2']))
        point = dict(model=sha, point=['1'])
        proofs = {digest(encode(p)): p for p in (proof, point)}
        record = dict(status='checked', route='sparse', lower='1', box='0', objective='2',
                      proof_sha256=digest(encode(proof)))
        event = dict(seconds=0.2, objective='1', proof_sha256=digest(encode(point)))
        run = dict(status='ok', wall_s=0.5, v12=dict(seconds=0.1, record=record),
                   v13=dict(seconds=0.3, events=[event], offered=1, rejected=0, stop='improved'),
                   v14=dict(seconds=0.4, events=[], offered=0, rejected=0, stop='proved'))
        rows = check_trial(run, model, proofs, set(), RAW)
        self.assertEqual((rows[2]['first'], rows[2]['proof']), (0.1, 0.2))
        for change in (dict(objective='3/2'), dict(seconds=0.09), dict(seconds=0.31),
                       dict(proof_sha256='bogus')):
            bad = deepcopy(run)
            bad['v13']['events'][0].update(change)
            with self.assertRaises(ValueError):
                check_trial(bad, model, proofs, set(), RAW)
        with self.assertRaises(ValueError):
            check_trial(run, dict(model, sha256='other'), proofs, set(), RAW)


if __name__ == '__main__':
    unittest.main()
