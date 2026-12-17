"""Check the wall-limit ratio and that restart dives return only exact, cheaper points."""
from fractions import Fraction
from pathlib import Path
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import clock, exact56

try:
    import highspy  # noqa: F401
    import numpy  # noqa: F401
    NUMERIC = True
except ImportError:
    NUMERIC = False


def cycle(n):
    """Cover every edge of an odd cycle. The relaxation sits at one half everywhere."""
    rows = [(1, {i: 1, (i + 1) % n: 1}, None) for i in range(n)]
    return dict(cost=[Fraction(1)]*n, integer=[True]*n, lower=[Fraction(0)]*n, upper=[Fraction(1)]*n,
                offset=Fraction(0), rows=[(Fraction(lo), {j: Fraction(a) for j, a in row.items()}, hi)
                                          for lo, row, hi in rows])


class Clock(unittest.TestCase):
    def test_default_ratio_changes_nothing(self):
        self.assertEqual((clock.SCALE, clock.real(0.35), clock.work(128)), (1.0, 0.35, 128))

    def test_longer_limit_scales_helper_time_and_counts(self):
        with patch.object(clock, 'SCALE', (30 - 1.3) / 8.7):
            self.assertAlmostEqual(clock.real(4.0), 4.0 * 28.7 / 8.7)
            self.assertEqual(clock.work(128), 422)


@unittest.skipUnless(NUMERIC, 'optional highspy and NumPy dependencies')
class Restart(unittest.TestCase):
    def search(self, p, value=None, seconds=1.5):
        from advance import sparse56
        accepted, stats = [], {}

        def offer(x):
            cost = exact56.objective(p, x)
            if (accepted or value is not None) and cost >= (accepted[-1] if accepted else value):
                return False
            accepted.append(cost)
            return True

        sparse56.restart(p, monotonic() + seconds, stats, offer, value)
        return accepted, stats

    def test_finds_an_exact_cover_and_improves_it(self):
        accepted, stats = self.search(cycle(9))
        self.assertTrue(stats['ran'] and stats['restarts'] >= 1 and accepted)
        self.assertEqual(accepted, sorted(accepted, reverse=True))
        self.assertEqual(len(set(accepted)), len(accepted))
        # Nine edges need at least five vertices.
        self.assertEqual(accepted[-1], 5)
        self.assertEqual(stats['restart_points'], len(accepted))

    def test_cost_row_admits_only_cheaper_points(self):
        accepted, stats = self.search(cycle(9), Fraction(5), seconds=0.5)
        self.assertEqual(accepted, [])
        self.assertGreaterEqual(stats['restarts'], 1)
        accepted, _ = self.search(cycle(9), Fraction(7), seconds=1.5)
        self.assertTrue(accepted and accepted[0] < 7 and accepted[-1] == 5)

    def test_expired_deadline_and_continuous_models_do_nothing(self):
        from advance import sparse56
        stats = {}
        sparse56.restart(cycle(5), monotonic() - 1, stats, self.fail)
        self.assertEqual(stats, dict(ran=True, lp_calls=0))


if __name__ == '__main__':
    unittest.main()
