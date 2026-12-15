"""v14 warm starts on small, independently checked rational models."""
from copy import deepcopy
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools/rsi'))
from milp import refine
from milp.verify import objective


def problem():
    return dict(cost=[F(1), F(1)], offset=F(0), integer=[True, False],
                lower=[F(0), F(0)], upper=[F(1), None],
                rows=[(F(5), {0: F(4), 1: F(3)}, None)])


class EarlyExit(unittest.TestCase):
    def test_no_lp_after_deadline_or_without_integer_search(self):
        with patch.object(refine, 'solve_lp') as solve:
            refine.improve({}, None, monotonic()-1, self.fail)
            refine.improve(dict(integer=[False]), None, monotonic()+2, self.fail)
            refine.improve(dict(integer=[True]), [F(0)], monotonic()+2, self.fail)
            solve.assert_not_called()


@unittest.skipUnless(find_spec('highspy') and find_spec('numpy'), 'Continuous HiGHS LP required')
class Refine(unittest.TestCase):
    def search(self, p, point):
        original = deepcopy((p, point))
        best = objective(p, point) if point is not None else None

        def offer(x):
            nonlocal best
            cost = objective(p, x)
            if best is None or cost < best:
                best = cost
                return True
            return False

        refine.improve(p, point, monotonic()+3, offer)
        self.assertEqual((p, point), original)
        return best

    def test_recover_continuous_value_from_warm_basis(self):
        p = problem()
        self.assertEqual(self.search(p, [F(0), F(5, 3)]), F(4, 3))
        self.assertEqual(self.search(p, None), F(4, 3))

    def test_failed_preferred_singleton_can_be_reversed(self):
        p = problem()
        p['rows'] = [(F(1), {0: F(4)}, None)]
        self.assertEqual(self.search(p, None), 1)

    def test_exchange_with_reoptimized_continuous_cost(self):
        p = dict(cost=[F(0), F(0), F(1)], offset=F(0),
                 integer=[True, True, False], lower=[F(0)]*3, upper=[F(1), F(1), None],
                 rows=[(F(1), {0: F(1), 1: F(1)}, F(1)),
                       (F(0), {0: F(-1), 1: F(1), 2: F(2)}, None),
                       (F(0), {0: F(1), 1: F(-1), 2: F(3)}, None)])
        # Suppress dive proposals to isolate exchanges. Neither single flip
        # can preserve the equality. The accepted swap changes the LP cost.
        recover = refine._recover

        def exchanges_only(p, model, end):
            lp = model.getLp()
            if list(lp.col_lower_[:2]) == list(lp.col_upper_[:2]):
                return recover(p, model, end)

        with patch.object(refine, '_recover', exchanges_only):
            self.assertEqual(self.search(p, [F(1), F(0), F(1, 2)]), F(1, 3))

    def test_empty_integer_domain_has_no_candidate(self):
        p = problem()
        p['lower'][0], p['upper'][0] = F(1, 3), F(2, 3)
        self.assertIsNone(self.search(p, None))

    def test_rejected_proposals_are_not_reused(self):
        p = problem()
        rejected = []

        def reject(x):
            rejected.append(objective(p, x))
            return False

        refine.improve(p, None, monotonic()+3, reject)
        self.assertIn(F(4, 3), rejected)


if __name__ == '__main__':
    unittest.main()
