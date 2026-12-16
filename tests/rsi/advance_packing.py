"""Tiny independent oracles for structured mixed binary packing proposals."""
from fractions import Fraction as F
from importlib.util import find_spec
from itertools import product
from pathlib import Path
import sys
from time import monotonic
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance.packing import improve
from milp.model import parse
from milp.verify import objective


def instance(n, k, rows):
    return dict(integer=[True]*n + [False]*k, lower=[F(0)]*(n+k),
                upper=[F(1)]*n + [None]*k, cost=[F(0)]*n + [F(1)]*k,
                rows=rows, offset=F(0))


def choice(*indices):
    return F(1), dict.fromkeys(indices, F(1)), F(1)


class Packing(unittest.TestCase):
    def test_no_proposal_on_expired_budget_or_unsupported_domain(self):
        p = instance(2, 1, [choice(0, 1), (F(3), {0: F(1), 2: F(1)}, None)])
        self.assertIsNone(improve(p, None, monotonic() - 1))
        p['upper'][0] = F(2)
        self.assertIsNone(improve(p, None, monotonic() + 1))
        p['upper'][0] = F(1)
        p['rows'][1][1][2] = F(-1)
        self.assertIsNone(improve(p, None, monotonic() + 1))

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'optional continuous LP backend')
    def test_minimax_cover_reconstructs_exact_fraction(self):
        p = parse(b"""NAME COVER
ROWS
 N COST
 L LIMIT
 G LEFT
 G RIGHT
COLUMNS
 A LIMIT 1 LEFT 4
 B LIMIT 1 RIGHT 4
 C LIMIT 1 LEFT 2
 C RIGHT 2
 S COST 1 LEFT 3
 S RIGHT 3
RHS
 R LIMIT 1 LEFT 3
 R RIGHT 3
BOUNDS
 BV X A
 BV X B
 BV X C
ENDATA
""")
        x = improve(p, None, monotonic() + 2)
        self.assertEqual(x, [0, 0, 1, F(1, 3)])
        self.assertEqual(objective(p, x), F(1, 3))

    @unittest.skipUnless(find_spec('numpy'), 'optional vectorized proposals')
    def test_multiple_choice_peak_and_exact_guard(self):
        p = instance(4, 1, [choice(0, 1), choice(2, 3),
                            (None, {0: F(3), 2: F(4), 4: F(-1)}, F(0)),
                            (None, {1: F(3), 3: F(4), 4: F(-1)}, F(0))])
        point = list(map(F, [1, 0, 1, 0, 7]))
        x = improve(p, point, monotonic() + 1)
        self.assertEqual(objective(p, x), 4)
        self.assertEqual(point, [1, 0, 1, 0, 7])
        self.assertIsNone(improve(p, x, monotonic() + 1))
        p['upper'][4] = F(3)
        self.assertIsNone(improve(p, None, monotonic() + 1))

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'optional continuous LP backend')
    def test_assignment_pattern_cost_matches_enumeration(self):
        jobs = [(3, 7), (2, 5), (7, 4)]
        capacities = [4, 3]
        rows = [choice(2*j, 2*j+1) for j in range(3)]
        for i, cap in enumerate(capacities):
            group = {2*j+i: F(1) for j in range(3)}
            rows.append((F(1), group, None))
            load = {2*j+i: F(job[i]) for j, job in enumerate(jobs)}
            rows.append((None, dict(load) | {6+i: F(-1)}, F(cap)))
        p = instance(6, 2, rows)

        def cost(bins):
            return sum(max(0, sum(job[i] for job, b in zip(jobs, bins) if b == i) - cap)
                       for i, cap in enumerate(capacities))

        best = min(cost(bins) for bins in product(range(2), repeat=3) if len(set(bins)) == 2)
        self.assertEqual(objective(p, improve(p, None, monotonic() + 2)), best)


if __name__ == '__main__':
    unittest.main()
