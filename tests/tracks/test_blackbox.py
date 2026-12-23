"""The ask and tell protocol of the native methods and the evaluator of `tools.tracks.bbob`."""
import math
import os
from pathlib import Path
import sys
import unittest

from tools.tracks.bbob import FINAL, command, numbers, serve

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get('OA_TRACKS', ROOT/'target/release/oa-tracks'))
METHODS = 'hybrid', 'lq-cma-es', 'trust', 'bfgs', 'cma-es', 'lshade'


def sphere(x):
    return sum((v - 1)**2 for v in x)


class Evaluator(unittest.TestCase):
    def script(self, text, budget=10):
        return serve(sphere, [sys.executable, '-c', text], 2, budget, 10)

    def test_counts_and_stops_at_the_budget(self):
        endless = 'import sys\nwhile True:\n print("0 1", flush=True)\n if not sys.stdin.readline().strip(): break'
        self.assertEqual(self.script(endless)[:2], (1.0, 10))

    def test_ignored_stop_cannot_win_evaluations(self):
        rude = 'import sys\nfor i in range(50):\n print(i/50, 1, flush=True)\n sys.stdin.readline()'
        best, used, _ = self.script(rude)
        self.assertEqual(used, 10)
        self.assertAlmostEqual(best, (1 - 9/50)**2)

    def test_bad_points_are_errors(self):
        for point in ('0', '0 6', '0 nan', '0 1 2', 'x y'):
            with self.assertRaises(ValueError):
                self.script(f'print("{point}", flush=True); input()')

    def test_failure_is_reported(self):
        self.assertIn('broken', self.script('import sys; sys.exit("broken")')[2])

    def test_final_instances_stay_unused(self):
        self.assertEqual(numbers('1-3,7'), [1, 2, 3, 7])
        self.assertTrue({1, 5, 71, 80} <= FINAL and 101 not in FINAL)


@unittest.skipUnless(BINARY.exists(), 'needs the oa-tracks binary')
class Native(unittest.TestCase):
    def run_method(self, method, f, dimension, budget, seed=1):
        points = []

        def g(x):
            points.append(tuple(x))
            return f(x)
        best, used, note = serve(g, command('native:' + method, dimension, budget, 20, seed, BINARY),
                                 dimension, budget, 25)
        self.assertEqual(note, '')
        self.assertEqual(used, len(points))
        return best, points

    def test_methods_solve_a_sphere_and_repeat(self):
        for method in METHODS:
            with self.subTest(method):
                best, points = self.run_method(method, sphere, 3, 600)
                self.assertLess(best, 1e-2 if method == 'lshade' else 1e-8)
                self.assertEqual(points, self.run_method(method, sphere, 3, 600)[1])

    def test_odd_values_and_small_budgets(self):
        for method in METHODS:
            for f in (lambda x: math.nan, lambda x: math.inf, lambda x: 0.0):
                for budget in (1, 5):
                    self.assertLessEqual(len(self.run_method(method, f, 1, budget)[1]), budget)


if __name__ == '__main__':
    unittest.main()
