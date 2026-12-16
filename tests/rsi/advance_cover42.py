"""Adversarial replay and independent small-domain enumeration for residual cover cuts."""
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from itertools import product
from pathlib import Path
from random import Random
import sys
from time import monotonic
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/rsi'))
from advance import check, cover42, separate42
from milp.verify import objective


class Covers(TestCase):
    def setUp(self):
        self.p = check.read((ROOT/'docs/rsi-v42/service.mps').read_bytes())
        self.proof = dict(kind='residual_cover', rows=[[str(k)] for k in range(4, 8)],
                          prices=['11']*4+['0']*4+['10']*4)

    def test_separates_the_relaxation_and_replays_split(self):
        p = self.p
        self.assertEqual(cover42.verify(p, self.proof), 198)
        fractional = [F(i, 10) for i in range(3, 7)] + list(range(3, 7))
        self.assertEqual(objective(dict(p, integer=[False]*8), fractional), 104)
        with self.assertRaises(ValueError):
            objective(p, fractional)
        split = deepcopy(self.proof)
        prices = split.pop('prices')
        split.update(column=1, floor=0, left=prices, right=['0']*len(prices))
        self.assertEqual(cover42.verify(p, split), 40)
        # Both sides must prove the advertised bound. A split on flow is unsound.
        for j, k in ((4, 0), (0, -1), (0, 1), (False, 0)):
            with self.assertRaises(ValueError):
                cover42.verify(p, dict(split, column=j, floor=k))

    def test_reject_forged_cuts_and_prices(self):
        for edit in (dict(rows=[['0']]*4), dict(rows=[]), dict(rows=[['4']]*513),
                     dict(prices=['1']*11), dict(prices=['0']*11+['-1']),
                     dict(lower=198), dict(prices=['0']*11+[True])):
            with self.assertRaises(ValueError):
                cover42.verify(self.p, dict(self.proof, **edit))
        bad = deepcopy(self.p)
        bad['integer'][0] = False
        with self.assertRaises(ValueError):
            cover42.verify(bad, self.proof)
        bad = deepcopy(self.p)
        bad['lower'][5] = None
        with self.assertRaises(ValueError):
            cover42.verify(bad, self.proof)
        basis = cover42.Basis(self.p)
        for spec in ([['1'], ['4'], [], [], '0'], [['1'], ['4'], [], [], '3'],
                     [['1'], ['4'], ['4'], [], '4'], [['1'], ['4'], [], ['2'], '4'],
                     [['1','1'], ['4'], [], [], '4'], [['5'], [], [], [], '1'],
                     [['0'], [], [], [], '1'], [['-9'], [], [], [], '1']):
            with self.assertRaises(ValueError):
                basis.derive(spec)

    def test_random_signed_rows_and_overlapping_links(self):
        rng = Random(42)
        # Shared capacity, a second link with the opposite sign, a mixed row
        # with both endpoints. Enumerate feasible grid points independently.
        n = 0
        for _ in range(80):
            coeffs = {j:F(rng.choice([-5,-3,-1,1,2,7]), rng.randint(1, 3)) for j in range(5)}
            p = dict(lower=[0]*5, upper=[F(5, 2), 2, 2, 2, 2], cost=[1]*5,
                     integer=[True, True, False, False, False], offset=0,
                     rows=[(None, {0:-3, 2:1, 3:2}, 0), (0, {1:4, 4:-3}, None),
                           (F(-4,3), coeffs, F(8,3))])
            b = cover42.Basis(p)
            cuts = []
            for side in ('3', '-3'):
                for _ in range(7):
                    links, caps, flips = [], [], []
                    for j in (2, 3, 4):
                        rng.choice((links, caps, [])).append(str(j))
                    for j in (0, 1):
                        if rng.randrange(2):
                            flips.append(str(j))
                    spec = [[side], links, caps, flips, str(F(rng.randrange(2, 14), 5))]
                    try:
                        cuts.append(b.derive(spec))
                    except ValueError:
                        continue
            for point in product(range(3), range(3), (0, F(1, 2), 2), (0, 1), (0, F(2,3), 2)):
                try:
                    objective(p, list(point))
                except ValueError:
                    continue
                for lo, row, _ in cuts:
                    self.assertLessEqual(lo, sum(a*point[j] for j, a in row.items()))
                    n += 1
        self.assertGreater(n, 20000)

    def test_deadline_during_unmatched_balances(self):
        # An expired generator must stop even if no adjacency yields a group.
        p = dict(self.p, rows=[(1, {4:1}, 1)]*1800)
        with patch.object(separate42, 'monotonic', return_value=2):
            self.assertEqual(list(separate42._sources(p, [1]*8, True, 1)), [])
        self.assertIsNone(separate42.propose(p, monotonic()-1))

    def test_old_optimal_plan_is_never_needed_by_the_separator(self):
        if not (find_spec('highspy') and find_spec('numpy')):
            self.skipTest('numerical package missing')
        p = deepcopy(self.p)
        cert = separate42.propose(p, monotonic()+8)
        self.assertEqual(cover42.verify(p, cert), 198)
        self.assertEqual(p, self.p)
