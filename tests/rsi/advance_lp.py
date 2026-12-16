#!/usr/bin/env python3
"""Offline LP recovery tests. Only the simplex integration tests need highspy."""
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
from random import Random
import sys
from time import monotonic
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
sys.path.insert(0, str(ROOT / 'artifacts/architecture/highspy'))
from advance import lp
from lp16.reader import read
from milp.verify import bound, objective


SMALL = b"""NAME small
ROWS
 N cost
 G sum
COLUMNS
 x cost 1 sum 2
 y cost 2 sum 1
RHS
 rhs sum 4 cost 3
BOUNDS
 UP b x 1
ENDATA
"""


def chain(n):
    """An upper bound on denominator sizes can reject a perfectly valid basis."""
    rows = ['NAME chain', 'ROWS', ' N cost', *(f' E e{i}' for i in range(n)), 'COLUMNS']
    rows += [f' x{i} e{i} 10003 ' + (f'e{i+1} -1' if i+1 < n else 'cost 1') for i in range(n)]
    rows += ['RHS', *(f' r e{i} 1' for i in range(n)), 'ENDATA']
    return read('\n'.join(rows).encode())


class ExactFactorTests(unittest.TestCase):
    def test_signed_sparse_rational_rows_and_transpose(self):
        rng = Random(1029)
        for n in range(1, 21):
            rows, rhs, costs = {}, {}, {}
            for i in range(n):
                row = {j: F(rng.choice([-9, -2, 5]), rng.randrange(1, 20))
                       for j in range(n) if i != j and rng.random() < 0.28}
                row[i] = rng.choice([-1, 1]) * (1 + sum(map(abs, row.values()), F(0)))
                rows[i] = row
                rhs[i] = F(rng.randrange(-50, 50), rng.randrange(1, 19))
                costs[i] = F(rng.randrange(-50, 50), rng.randrange(1, 19))
            x, y = lp._factor({i: row.copy() for i, row in rows.items()},
                              rhs.copy(), costs.copy(), monotonic() + 3)
            for i, row in rows.items():
                self.assertEqual(sum(a*x[k] for k, a in row.items()), rhs[i])
                self.assertEqual(sum(other.get(i, 0)*y[k] for k, other in rows.items()), costs[i])

    def test_singular_expired_or_out_of_work(self):
        rhs = {0: F(1), 1: F(0)}
        for diag, work, left in [(1, 100, 2), (-1, 0, 2), (-1, 100, -1)]:
            rows = {0: {0: F(1), 1: F(1)}, 1: {0: F(1), 1: F(diag)}}
            self.assertIsNone(lp._factor(rows, rhs.copy(), rhs.copy(), monotonic() + left, work))

    def test_deadline_and_recoverable_failure_checkpoint(self):
        p = read(SMALL)
        for seconds in (-1, 5):
            steps = []
            with patch.object(lp, 'solve_lp', side_effect=ValueError) as simplex:
                result = lp.solve(p, monotonic() + seconds, 25, lambda *v: steps.append(v))
            self.assertEqual(simplex.call_count, int(seconds > 0))
            self.assertIsNone(result)
            self.assertEqual(steps, [(24, None)])

    def test_output_limits(self):
        self.assertTrue(lp._fits(dict(point=['1' * 4095 + '/' + '2' * 4096]), 8192))
        self.assertFalse(lp._fits(dict(point=['1' * 4097]), 8192))
        self.assertFalse(lp._fits(dict(point=['1' * 4096] * 6144), 8192))
        self.assertFalse(lp._fits(dict(point=['1' * 2049]), 2048))


@unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'requires highspy')
class SimplexTests(unittest.TestCase):
    def test_v24_proof_passes_through_unchanged(self):
        p = read(SMALL)
        steps = []
        with patch.object(lp, '_second', side_effect=AssertionError):
            proof = lp.solve(p, monotonic() + 5, 25, lambda *v: steps.append(v))
        self.assertEqual(steps, [(24, proof)])
        self.assertEqual(proof, lp.solve(p, monotonic() + 5, 24))
        self.assertEqual(objective(p, list(map(F, proof['point']))), 2)
        self.assertEqual(bound(p, list(map(F, proof['prices']))), 2)

    def test_large_denominator_recovery(self):
        p, steps = chain(261), []
        proof = lp.solve(p, monotonic() + 5, 25, lambda *v: steps.append(v))
        self.assertEqual(steps, [(24, None)])
        self.assertGreater(len(proof['point'][-1]), 2048)
        x, y = list(map(F, proof['point'])), list(map(F, proof['prices']))
        self.assertEqual(objective(p, x), (1 - F(1, 10003)**261) / 10002)
        self.assertEqual(objective(p, x), bound(p, y))
        x[-1] += F(1, 10**1100)
        with self.assertRaises(ValueError):
            objective(p, x)


if __name__ == '__main__':
    unittest.main()
