"""Small inventory network oracles for v33. Numerical search never certifies the bound."""
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
from time import monotonic
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance.intensify import improve
from milp.verify import objective


def network(mode):
    # Two periods with demand 1, fixed setup fee 5 and unit holding cost.
    # Columns are production, setup, forward stock, and optional reverse stock.
    cost = [0, 0, 5, 5, 1]
    flags = [False, False, True, True, False]
    point = [1, 1, 1, 1, 0]
    rows = [
        (1, {0: 1, 4: -1}, 1),
        (1, {1: 1, 4: 1}, 1),
        (None, {0: 1, 2: -2}, 0),
        (None, {1: 1, 3: -2}, 0),
    ]
    if mode == 'capacity':
        rows.extend([(None, {0: 1, 2: 1}, 3), (None, {1: 1, 3: 1}, 3)])
    else:
        rows[0][1][5], rows[1][1][5] = 1, -1
        cost.append(2)
        flags.append(False)
        point.append(0)
        if mode == 'cycle':
            # One shared supplier. Its opening cost is independent of the
            # number of deliveries. Both periods have at most two units.
            cost.append(3)
            flags.append(True)
            point.append(1)
            rows.extend(
                [(None, {0: 1, 1: 1, 6: -3}, 0), (None, {0: 1, 5: 1}, 2), (None, {1: 1, 4: 1}, 2)]
            )
        else:
            rows.extend([(None, {2: 1}, 1), (None, {3: 1}, 1)])
    matrix = [
        (None if lo is None else F(lo), {j: F(v) for j, v in row.items()}, F(hi))
        for lo, row, hi in rows
    ]
    return dict(
        cost=list(map(F, cost)),
        offset=F(0),
        rows=matrix,
        integer=flags,
        lower=[F(0)] * len(cost),
        upper=[F(1) if b else None for b in flags],
    ), list(map(F, point))


class Intensify(unittest.TestCase):
    def test_bypass_unsupported_or_expired_request(self):
        p, x = network('path')
        self.assertIsNone(improve(p, None, monotonic() + 1))
        self.assertIsNone(improve(p, x, monotonic() - 1))
        p['upper'][2] = F(2)
        self.assertIsNone(improve(p, x, monotonic() + 1))

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'optional continuous LP engine')
    def test_exact_refit_for_all_three_networks(self):
        for mode, optimum in [('path', 6), ('cycle', 9), ('capacity', 6)]:
            with self.subTest(mode=mode):
                p, point = network(mode)
                before = point.copy()
                trial = improve(p, point, monotonic() + 2)
                self.assertEqual(point, before)
                self.assertEqual(objective(p, trial), optimum)
                self.assertTrue(all(type(v) is F for v in trial))
                self.assertIsNone(improve(p, trial, monotonic() + 2))

    @unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'optional continuous LP engine')
    def test_refit_rejects_capacity_violation(self):
        p, point = network('path')
        p['upper'][0] = p['upper'][1] = F(1)
        self.assertEqual(objective(p, point), 10)
        self.assertIsNone(improve(p, point, monotonic() + 2))


if __name__ == '__main__':
    unittest.main()
