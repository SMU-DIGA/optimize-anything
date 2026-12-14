"""Determinism, box, call accounting and COCO adapter tests for black-box RSI."""
from collections import defaultdict
from importlib.util import find_spec
import json
from pathlib import Path
from random import Random
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/rsi'))
import track_blackbox as bb


METHODS = ('random', 'de', 'cma')


class BlackBoxTests(unittest.TestCase):
    def test_fixed_instances_and_disjoint_families(self):
        for cases, count, copies in ((bb.cases(), 36, 3), (bb.bbob_cases(), 16, 2)):
            self.assertEqual(len(cases), count)
            self.assertEqual(len({case['name'] for case in cases}), count)
            families, dimensions, seeds = defaultdict(set), defaultdict(set), defaultdict(set)
            for case in cases:
                m = case['model']
                self.assertEqual(case['sense'], 'min')
                self.assertEqual(m['budget'], 100*m['dimension'])
                self.assertEqual((m['lower'], m['upper']), (-5, 5))
                families[case['split']].add(case['family'])
                dimensions[case['split']].add(m['dimension'])
                instance = (m['function'], m['dimension'], m['instance'])
                seeds[instance].add(m['seed'])
                if m['suite'] == 'bbob':
                    self.assertNotIn('reference', case)
                else:
                    self.assertEqual(case['reference'], '0')
                    rng = Random(m['instance'])
                    center = [rng.uniform(-3, 3) for _ in range(m['dimension'])]
                    self.assertEqual(bb._local(m)(center), 0)
                    self.assertGreater(bb._local(m)([0]*m['dimension']), 0)
            self.assertEqual(set(families), {'train', 'holdout'})
            self.assertTrue(families['train'].isdisjoint(families['holdout']))
            self.assertTrue(all(len(fs) >= 2 for fs in families.values()))
            self.assertTrue(all(len(ds) >= 2 for ds in dimensions.values()))
            self.assertTrue(all(len(s) == copies for s in seeds.values()))

    def test_json_roundtrip_and_reproducibility(self):
        for case in bb.cases()[::9]:
            m = case['model']
            for method in METHODS:
                with self.subTest(family=case['family'], method=method):
                    result = bb.solve(m, method)
                    saved = json.loads(json.dumps(result, allow_nan=False))
                    self.assertEqual(saved, bb.solve(m, method))
                    checked = bb.verify(m, saved)
                    self.assertEqual(checked, dict(objective=result['objective'], bound=None,
                                                   evaluations=m['budget']))

    def test_actual_calls_include_initialization_and_partial_batches(self):
        for method in METHODS:
            for budget in (1, 7, 61):
                m = dict(bb.cases()[0]['model'], budget=budget)
                calls = []

                def objective(point):
                    self.assertTrue(all(-5 <= x <= 5 for x in point))
                    calls.append(point.copy())
                    return sum(x*x for x in point)

                with self.subTest(method=method, budget=budget), patch.object(bb, '_local', return_value=objective):
                    result = bb.solve(m, method)
                    self.assertEqual(len(calls), budget)
                    self.assertEqual(result['point'], min(calls, key=lambda p: sum(x*x for x in p)))
                    bb.verify(m, result)
                    self.assertEqual(len(calls), budget + 1)
                    self.assertEqual(calls[-1], result['point'])

    def test_reject_false_claims_outside_box_and_wrong_counts(self):
        model = bb.cases()[0]['model']
        evidence = bb.solve(model, 'de')
        for change in [dict(point=[0]), dict(point=[True]*3), dict(point=[-6]*3),
                       dict(point=[float('nan')]*3), dict(point=[float('inf')]*3),
                       dict(objective='0'), dict(evaluations=299), dict(evaluations=301),
                       dict(evaluations=300.0), dict(method='exact'), dict(bound='0')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                bb.verify(model, dict(evidence, **change))
        for change in [dict(upper=float('inf')), dict(dimension=0), dict(seed=True), dict(budget=0),
                       dict(function='missing'), dict(suite='other')]:
            with self.assertRaises(ValueError):
                bb.solve(dict(model, **change), 'random')
        with self.assertRaises(ValueError):
            bb.solve(model, 'missing')

    def test_offline_coco_adapter(self):
        problems, options, requested = [], [], []
        increment = 1

        class Problem:
            id = 'bbob_f003_i01_d02'
            lower_bounds = [-5.0]*2
            upper_bounds = [5.0]*2
            evaluations = 0
            released = False

            def __call__(self, point):
                self.evaluations += increment
                return sum(x*x for x in point)

            def free(self):
                self.released = True

        class Suite:
            def __init__(self, *args):
                options.append(args)

            def get_problem_by_function_dimension_instance(self, f, d, instance):
                requested.append((f, d, instance))
                problem = Problem()
                problems.append(problem)
                return problem

        m = bb.bbob_cases()[0]['model']
        with patch.dict(sys.modules, cocoex=SimpleNamespace(Suite=Suite)):
            result = bb.solve(m, 'cma')
            bb.verify(m, result)
            self.assertEqual(options, [('bbob', 'instances: 1', 'dimensions: 2 function_indices: 3')]*2)
            self.assertEqual(requested, [(3, 2, 1)]*2)
            self.assertEqual([p.evaluations for p in problems], [m['budget'], 1])
            increment = 2
            with self.assertRaisesRegex(ValueError, 'count mismatch'):
                bb.solve(m, 'random')
            self.assertTrue(all(p.released for p in problems))
        with patch.dict(sys.modules, cocoex=None):
            with self.assertRaisesRegex(ValueError, 'coco-experiment'):
                bb.solve(m, 'de')

    @unittest.skipUnless(find_spec('cocoex'), 'Optional coco-experiment package')
    def test_real_bbob(self):
        for case in bb.bbob_cases()[::2]:
            m = case['model']
            with self.subTest(case=case['name']):
                result = bb.solve(m, 'de')
                self.assertEqual(bb.verify(m, result)['evaluations'], m['budget'])


if __name__ == '__main__':
    unittest.main()
