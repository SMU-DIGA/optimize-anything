"""Independent checks for equality-based continuous point proposals."""
from fractions import Fraction as F
from pathlib import Path
from random import Random
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import uniform59
from milp import verify


def model(n, rows):
    return dict(cost=list(range(n)), offset=F(-1, 3), integer=[False]*n,
                lower=[0]*n, upper=[None]*n, rows=rows)


def propose(p):
    return uniform59.point(p, monotonic() + 1)


class UniformPoint(unittest.TestCase):
    def test_scaled_signed_equations_and_permutations(self):
        rows = [(-2, {0: -2, 1: -2}, -2),
                (0, {0: 1, 2: -1, 3: -1}, 0),
                (0, {1: 1, 2: -1, 3: -1}, 0),
                (0, {2: 1, 4: -1, 5: 2}, 0),
                (F(1, 2), {4: 1}, 1)]
        expected = [F(1, 2), F(1, 2), F(1, 4), F(1, 4), F(15, 28), F(1, 7)]
        rng = Random(59)
        for _ in range(30):
            order = rng.sample(range(6), 6)
            rng.shuffle(rows)
            p = model(6, [(lo, {order[j]: a for j, a in rng.sample(list(row.items()), len(row))}, hi)
                          for lo, row, hi in rows])
            p['lower'][order[5]] = p['upper'][order[5]] = expected[5]
            x = propose(p)
            self.assertIsNotNone(x)
            self.assertEqual([x[j] for j in order], expected)
            self.assertTrue(all(type(v) is F for v in x))
            verify.objective(p, x)

    def test_validate_original_inequalities_and_boxes(self):
        p = model(2, [(1, {0: 1, 1: 1}, 1)])
        p['rows'].append((None, {0: 1}, F(1, 2) - F(1, 10**16)))
        self.assertIsNone(propose(p))
        p['rows'].pop()
        p['upper'][0] = F(1, 3)
        self.assertIsNone(propose(p))
        verify.objective(p, [0, 1])  # A failed split can still have a feasible LP.

    def test_decline_conflicts_incomplete_points_and_discrete_models(self):
        split = (1, {0: 1, 1: 1}, 1)
        for rows in ([split, (0, {1: 1}, 0)], [split, (1, {}, 1)],
                     [(0, {0: 1, 1: -1}, 0)], [(0, {1: 0}, 0)], [(0, {0: 1}, 0)]):
            self.assertIsNone(propose(model(2, rows)))
        p = model(2, [split])
        p['integer'][0] = True
        self.assertIsNone(propose(p))

    def test_deadline_work_and_token_caps(self):
        p = model(3, [(1, {0: 1, 1: 1}, 1), (0, {1: 1, 2: -1}, 0)])
        self.assertIsNone(uniform59.point(p, monotonic() - 1))
        with patch.object(uniform59, 'MAX_WORK', 12):  # Replay and one pass only.
            self.assertIsNone(propose(p))
        self.assertEqual(propose(p), [F(1, 2)]*3)
        divisor = 1 << uniform59.MAX_BITS
        self.assertIsNone(propose(model(1, [(1, {0: divisor}, 1)])))


if __name__ == '__main__':
    unittest.main()
