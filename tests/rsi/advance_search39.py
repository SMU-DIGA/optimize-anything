"""Integration of the v39 proposals, exact checks, historical trace and LP-only default."""
from fractions import Fraction
from pathlib import Path
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import check, dive39, flip39, hybrid, large, worker


# Exercise the large-model path without requiring any numerical libraries.
N = 3073
RAW = ('\n'.join(['NAME TEST', 'ROWS', ' N OBJ', ' G COVER', 'COLUMNS',
                  ' X OBJ 2 COVER 1', ' Y OBJ 1 COVER 1',
                  *(f' Z{i} OBJ 1' for i in range(N-2)),
                  'RHS', ' R COVER 1', 'BOUNDS', ' BV B X', ' BV B Y',
                  'ENDATA', ''])).encode()


def point(x, y):
    return [x, y] + [0] * (N-2)


class Integration(unittest.TestCase):
    def solve(self, flip, dive, price='0'):
        prior = dict(prices=[price], point=list(map(str, point(1, 0))))
        with patch.object(large, 'solve', return_value=prior), \
                patch.object(flip39, 'improve', side_effect=flip) as first, \
                patch.object(dive39, 'improve', side_effect=dive) as second, \
                patch.object(hybrid, 'improve', side_effect=AssertionError):
            solved = worker.solve(RAW, monotonic(), trace=True)
        self.assertEqual(solved['result']['proposal'], 'continuous_lp')
        self.assertEqual(solved['stages']['39'][1], 'final')
        self.assertEqual(solved['bundle']['evidence']['prices'], [price])
        report = check.replay(RAW, solved['bundle'])
        return report, first, second, solved['stages']['38'][1]

    def test_better_solution_keeps_bound_and_historical_point(self):
        report, first, second, old = self.solve(lambda *_: point(0, 1), AssertionError, '1')
        self.assertTrue(first.called)
        self.assertFalse(second.called)
        self.assertEqual(old['point'][:2], ['1', '0'])
        self.assertEqual((report['objective'], report['global_bound']), ('1', '1'))

    def test_inexact_or_worse_offer_cannot_overwrite_incumbent(self):
        report, _, second, old = self.solve(lambda *_: point(0, Fraction(1) - Fraction(1, 10**18)),
                                             lambda *_: point(1, 1))
        self.assertTrue(second.called)
        self.assertEqual(old, 'final')
        self.assertEqual(report['objective'], '2')

    def test_numeric_failure_does_not_erase_checked_endpoint(self):
        report, _, second, _ = self.solve(OverflowError, lambda *_: point(0, 1))
        self.assertTrue(second.called)
        self.assertEqual(report['objective'], '1')


if __name__ == '__main__':
    unittest.main()
