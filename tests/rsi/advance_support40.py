"""Production search filter vs explicit integer solutions and a strict separation."""
from copy import deepcopy
from fractions import Fraction as F
from itertools import product
from pathlib import Path
import random
import sys
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import rowproof40, search40, support40 as support


class Support(TestCase):
    def test_separation_family(self):
        # RowSupport.separation_family proves infeasibility for every k.
        # Test that both weaker levels retain *every* binary choice here.
        for k in range(110):
            weights = [2, 3, 3, 5, 5] + [19] * (2*k)
            row = (9 + 19*k, [(j, w, 1, 1) for j, w in enumerate(weights)])
            for level in ('interval', 'gcd'):
                self.assertEqual(support.filter_row(row, {}, level), [], (k, level))
            if k == 108:
                # The global query is skipped, but fixing a weight-19 bit
                # folds both conditional demands to 2042, within budget.
                self.assertTrue(support.possible({2: 1, 3: 2, 5: 2, 19: 216}, row[0]))
            if k <= 108:
                self.assertIsNone(support.filter_row(row, {}), k)
            else:
                # Even the smallest conditional target is beyond the DP budget, preserve choices.
                self.assertEqual(support.filter_row(row, {}), [])
        # An unreachable residue cannot justify an unfinished DP.
        self.assertTrue(support.possible({4: 800, 7: 1}, 1102))

    def test_fractional_domains_and_negative_coefficients(self):
        # Compare the full filter against every completion of a partial state.
        rng = random.Random(71932)
        domains = [range(2)] * 4 + [range(-2, 2), range(2, 5)]
        p = dict(integer=[True]*6, lower=[d.start-F(1, 3) for d in domains],
                 upper=[d.stop-F(3, 5) for d in domains])
        for _ in range(250):
            row = {j: F(rng.choice((-5, -3, -2, 1, 2, 3)), rng.randint(1, 4))
                   for j in range(6)}
            fixed = {rng.randrange(4): rng.randrange(2)}
            points = [x for x in product(*domains) if all(x[j] == v for j, v in fixed.items())]

            def activity(x):
                return sum(c*x[j] for j, c in row.items())

            target = rng.choice((activity(rng.choice(points)), F(rng.randrange(-10, 11), 3)))
            feasible = [x for x in points if activity(x) == target]
            truth = [(j, feasible[0][j]) for j in range(4) if j not in fixed
                     and len({x[j] for x in feasible}) == 1] if feasible else None
            compiled = support.compile_row(p, target, row, target)
            before = deepcopy((compiled, fixed))
            self.assertEqual(support.filter_row(compiled, fixed), truth)
            self.assertEqual((compiled, fixed), before)

    def test_branch_assignments_and_trail_slicing(self):
        # The first row fixes an unrelated variable. It must not enter the proof.
        p = dict(integer=[True]*5, cost=[0]*5, lower=[0]*5, upper=[1]*5,
                 rows=[(1, {4: 1}, 1), (1, {0: 1, 1: 1}, 1),
                       (1, {1: 1, 2: 1}, 1)])
        s = support.System(p, float('inf'))
        for value in (1, 0):
            fixed = {0: value}
            self.assertTrue(s.close(fixed, (0,), float('inf')))
            self.assertEqual(fixed, {0: value, 1: 1-value, 2: value})
        self.assertIsNone(s.contradiction(float('inf')))
        p['rows'] += [(1, {0: 1}, 1), (0, {2: 1}, 0)]
        s = support.System(p, float('inf'))
        self.assertIsNone(s.contradiction(0))
        proof = s.contradiction(float('inf'))
        self.assertFalse(any(i == '0' for i, _, _ in proof['trail']))
        self.assertTrue(rowproof40.verify(p, proof))

    def test_fractional_box_split_and_propagated_bit(self):
        # Preserve a propagated value inside an older, wider LP branch.
        lower, upper = [1, 0], [1, 7]
        bounds = {0: (1, 1.2), 1: (0, 3)}
        self.assertTrue(search40._intersect(lower, upper, bounds, {0: 1}))
        self.assertEqual((lower, upper), ([1, 0], [1, 3]))
        self.assertFalse(search40._intersect([0], [0], bounds, {0: 0}))

    def test_unbounded_or_mixed_equations_are_skipped(self):
        p = dict(integer=[True, False], lower=[0, 0], upper=[1, 1])
        self.assertIsNone(support.compile_row(p, 1, {0: 2, 1: 2}, 1))
        p.update(integer=[True, True], upper=[1, None])
        self.assertIsNone(support.compile_row(p, 1, {0: 2, 1: 2}, 1))
        self.assertIsNone(support.compile_row(p, 1, {0: 2}, 2))
