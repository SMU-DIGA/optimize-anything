"""Negative archive cases and gates for the v17–19 extension of the v14 run."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction as F
from io import BytesIO
from pathlib import Path
import sys
import unittest

TOOLS = Path(__file__).resolve().parents[1]/'tools'
sys.path[:0] = [str(TOOLS/'rsi/milp'), str(TOOLS/'benchmarks')]
from series import archive, decode, digest, encode, rounds, screen
from replay19 import bound_gain, check_trial, decision

RAW = b"""NAME test
ROWS
 N cost
 G minimum
COLUMNS
    x cost 1 minimum 2
RHS
    rhs minimum 3
BOUNDS
 UI upper x 5
ENDATA
"""


def fixture():
    model = dict(variables=1, sha256=digest(RAW))
    original = dict(route='sparse', status='checked', objective='4', lower='0', box='0',
                    proof=dict(model=model['sha256'], point=['4'], prices=['0']))

    def search(when, cost=None):
        events = [] if cost is None else [dict(point=[cost], seconds=when-0.05, objective=cost)]
        return dict(events=events, offered=len(events), rejected=0, seconds=when,
                    stop='improved' if events else 'no_proposal')

    trial = dict(status='ok', wall_s=1.0, v12=dict(record=original, seconds=0.1),
                 v13=search(0.2), v14=search(0.3),
                 v17=dict(seconds=0.4, lower='2', stop='improved', certificate=dict(prices=['1/2'])),
                 v18=search(0.5, '3'), v19=search(0.7, '2'))
    stream = BytesIO()
    archive(trial, model['sha256'], stream, set())
    proofs = {digest(line):decode(line) for line in stream.getvalue().splitlines()}
    return trial, model, proofs


class Series(unittest.TestCase):
    def test_complete_schedule(self):
        models = screen()
        steps = list(rounds.schedule(models))
        self.assertEqual(len(steps), 192)
        self.assertEqual(set(Counter(s['name'] for s in steps).values()), {3})
        self.assertEqual({n for n,m in models.items() if m['split']=='regression'},
                         {n for n,m in rounds.screen().items() if m['split']!='outside'})

    def test_cumulative_events(self):
        trial, model, proofs = fixture()
        used = set()
        rows = check_trial(trial, model, proofs, used, RAW)
        self.assertEqual(used, proofs.keys())
        self.assertEqual([(r['lower'], r['cost']) for r in rows], [(0,4),(2,4),(2,3),(2,2)])
        self.assertEqual(rows[-1]['first'], 0.1)
        self.assertAlmostEqual(rows[-1]['target'], 0.65)
        self.assertEqual(rows[-1]['target'], rows[-1]['proof'])

    def test_tampering(self):
        trial, model, proofs = fixture()
        for version, change in [('v17', dict(lower='1')), ('v17', dict(seconds=0.29)),
                                ('v17', dict(proof_sha256=trial['v12']['record']['proof_sha256'])),
                                ('v18', dict(lower='2')), ('v19', dict(rejected=1)),
                                ('v19', dict(seconds=0.55)), ('v19', dict(stop='no_proposal'))]:
            bad = deepcopy(trial)
            bad[version].update(change)
            with self.assertRaises(ValueError):
                check_trial(bad, model, proofs, set(), RAW)
        trial['v18']['events'][0].update(objective='5/2')
        with self.assertRaises(ValueError):
            check_trial(trial, model, proofs, set(), RAW)

    def test_minimum_bound_gain(self):
        old = dict(lower=F(-100), cost=F(1))
        tiny = dict(old, lower=F(-100) + F(1, 10**5))
        self.assertFalse(bound_gain(old, tiny))
        self.assertTrue(bound_gain(old, dict(tiny, cost=tiny['lower'])))
        self.assertTrue(bound_gain(old, dict(old, lower=F(-100)+F(1, 10**4))))
        self.assertTrue(bound_gain(dict(lower=None), old))

    def test_holdout_and_regression(self):
        models = {'x':dict(split='held_out'), 'y':dict(split='regression')}
        base = dict(cost=F(3), lower=F(0), failed=False)
        stronger = dict(base, lower=F(1))
        trials = {(n,v):[base if v == 'v14' else stronger]*3
                  for n in models for v in ('v14','v17')}

        def keep():
            return decision(models, trials, 'v14', 'v17', {'y':base})['passed']

        self.assertTrue(keep())
        trials['x','v17'][1] = base
        self.assertFalse(keep())
        trials['x','v17'][1] = stronger
        trials['y','v17'][0] = dict(stronger, cost=None)
        self.assertFalse(keep())


if __name__ == '__main__':
    unittest.main()
