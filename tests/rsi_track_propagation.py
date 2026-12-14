"""Check the RCPSP propagator against exhaustive integer starts on tiny DAGs."""
from pathlib import Path
from random import Random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/rsi'))
import schedule_propagation as propagation


def exhaustive(model):
    """Enumerate arbitrary starts, including idle periods, without a schedule builder."""
    p, demands, caps = model['durations'], model['demands'], model['capacities']
    best = sum(p)  # Always feasible by placing jobs consecutively in ID order.
    starts = [0]

    def visit(j):
        nonlocal best
        if j == len(p)-1:
            best = min(best, max(start + p[i] for i, start in enumerate(starts)))
            return
        for start in range(best - p[j]):
            if any(starts[i] + p[i] > start for i in model['parents'][j]):
                continue
            if any(demands[j][r] + sum(demands[i][r] for i in range(1, j)
                                       if starts[i] <= t < starts[i] + p[i]) > cap
                   for t in range(start, start + p[j]) for r, cap in enumerate(caps)):
                continue
            starts.append(start)
            visit(j+1)
            starts.pop()

    visit(1)
    return best


class SchedulePropagation(unittest.TestCase):
    def test_random_dags_against_exhaustive_integer_schedules(self):
        rng = Random(97423)
        for index in range(100):
            n = 2 + index % 4
            caps = [rng.randint(1, 5) for _ in range(2)]
            model = dict(seed=index, capacities=caps,
                         durations=[0] + [rng.randint(1, 3) for _ in range(n)] + [0],
                         parents=[[]] + [[i for i in range(1, j) if rng.random() < 0.28] or [0]
                                         for j in range(1, n+1)] + [list(range(1, n+1))],
                         demands=[[0, 0]] + [[rng.randint(0, cap) for cap in caps]
                                              for _ in range(n)] + [[0, 0]])
            optimum = exhaustive(model)
            horizon = sum(model['durations'])
            with self.subTest(index=index):
                bound = propagation.tighten(model, 0, horizon)
                self.assertLessEqual(bound, optimum)
                self.assertEqual(propagation.tighten(model, 0, optimum), bound)

    def test_compulsory_part_is_not_charged_twice(self):
        # Job 0 occupies [0, 3). Job 1 may start at 3, exactly when 0 finishes.
        early, late = [0, 1], [0, 5]
        resources = [(1, [(0, 1), (1, 1)])]
        self.assertTrue(propagation._timetable(early, late, [3, 2], resources, 7))
        self.assertEqual((early, late), ([0, 3], [0, 5]))
        self.assertFalse(propagation._timetable([0, 2], [0, 2], [3, 2], resources, 4))

    def test_work_overload_without_compulsory_parts(self):
        # At deadline 8, five two-slot jobs have to fit into [2, 6). Their
        # compulsory parts are empty but ten units of work exceed capacity eight.
        model = dict(seed=7, capacities=[2], durations=[0]+[2]*7+[0],
                     parents=[[], [0]] + [[1]]*5 + [list(range(2, 7)), [7]],
                     demands=[[0], [0]] + [[1]]*5 + [[0], [0]])
        bound = propagation.tighten(model, 6, 14)
        self.assertGreaterEqual(bound, 9)
        self.assertLessEqual(bound, exhaustive(model))

    def test_reject_inconsistent_starting_bounds(self):
        model = dict(seed=1, capacities=[3], durations=[0, 2, 2, 0],
                     parents=[[], [0], [0], [1, 2]], demands=[[0], [1], [1], [0]])
        for lower, upper in [(-1, 4), (2.0, 4), (3, 4), (1, 1), (4, 2), (2, 5)]:
            with self.subTest(lower=lower, upper=upper), self.assertRaises(ValueError):
                propagation.tighten(model, lower, upper)


if __name__ == '__main__':
    unittest.main()
