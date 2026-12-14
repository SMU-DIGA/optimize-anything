"""Independent oracle, design and failure-path checks for the fixed scaling sweep.

No compiled binary, benchmark output, source hash or host timing is required.
"""
from collections import Counter
from fractions import Fraction as F
import gzip
from itertools import groupby, permutations, product
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
import validation_scale as scale


class Design(unittest.TestCase):
    def test_balanced_slots_per_input_and_per_size(self):
        engines = {'original', 'v3', 'v4'}
        plan = list(scale.design())
        self.assertEqual(plan, list(scale.design()))
        seen, orders = set(), Counter()
        for key, group in groupby(plan, lambda x: x[0]):
            self.assertNotIn(key, seen)
            seen.add(key)
            rows = [slot for _, slot in group]
            self.assertEqual([(r, p) for r, p, _ in rows], list(product(range(1, 4), repeat=2)))
            self.assertEqual({(p, k) for _, p, k in rows}, set(product(range(1, 4), engines)))
            for rep in range(1, 4):
                order = tuple(k for r, _, k in rows if r == rep)
                self.assertEqual(set(order), engines)
                orders[key[:2], rep, order] += 1
        grid = [(f, n) for f, sizes in scale.GRIDS.items() for n in sizes]
        self.assertEqual(len(grid), 25)
        self.assertEqual(seen, {(f, n, s) for f, n in grid for s in range(701, 713)})
        for slot in product(grid, range(1, 4), permutations(engines)):
            self.assertEqual(orders[slot], 2)

    def test_unique_mathematics_after_stripping_labels(self):
        seen = set()
        for family, sizes in scale.GRIDS.items():
            for n, seed in product(sizes, scale.SEEDS):
                problem, optimum = scale.make(family, n, seed)
                model = problem['model']['linear'] if family == 'qp' else problem
                del model['name']
                self.assertEqual(len(model['variables']), n)
                self.assertEqual(len(model['constraints']), n if family == 'ring' else 1)
                for row in model['constraints']:
                    del row['name']
                    self.assertEqual(row['relation'], 'le')
                    self.assertEqual(len(row['coefficients']), n)
                for v in model['variables']:
                    del v['name']
                    self.assertEqual((v['lower'], v['upper']), ('0', '1'))
                    self.assertEqual(v['kind'], 'binary' if family == 'binary' else 'continuous')
                self.assertEqual(str(F(optimum)), optimum)
                seen.add(scale.digest(scale.encode(problem)))
        self.assertEqual(len(seen), 300)


class Oracles(unittest.TestCase):
    def test_knapsack_by_vertex_enumeration(self):
        for family, seed in product(('binary', 'capacity'), scale.SEEDS):
            m, optimum = scale.make(family, 8, seed)
            self.assertEqual(m['sense'], 'max')
            row, = m['constraints']
            weights = list(map(int, row['coefficients']))
            gains = list(map(int, m['objective']))
            best = 0
            # A fractional vertex has at most one coordinate off a box face.
            for point in product((0, 1), repeat=8):
                left = int(row['rhs']) - sum(w * x for w, x in zip(weights, point))
                if left < 0:
                    continue
                value = sum(p * x for p, x in zip(gains, point))
                best = max(best, value)
                if family == 'capacity':
                    for x, p, w in zip(point, gains, weights):
                        if not x and left < w:
                            best = max(best, value + F(left * p, w))
            self.assertEqual(F(optimum), best)

    def test_even_ring_integer_optimum_and_half_point_agree(self):
        for seed in scale.SEEDS:
            m, optimum = scale.make('ring', 8, seed)
            self.assertEqual(m['sense'], 'max')
            objective = list(map(int, m['objective']))
            edges = []
            for row in m['constraints']:
                self.assertEqual(Counter(row['coefficients']), {'0': 6, '1': 2})
                self.assertEqual(row['rhs'], '1')
                edges.append(tuple(i for i, a in enumerate(row['coefficients']) if a == '1'))
            best = max(sum(c * x for c, x in zip(objective, point))
                       for point in product((0, 1), repeat=8)
                       if all(point[i] + point[j] <= 1 for i, j in edges))
            self.assertEqual(best, F(sum(objective), 2))
            self.assertEqual(F(optimum), best)

    def test_qp_by_dual_bound_and_attaining_point(self):
        for n, seed in product(scale.GRIDS['qp'], scale.SEEDS):
            problem, optimum = scale.make('qp', n, seed)
            q = problem['model']['quadratic']
            m = problem['model']['linear']
            self.assertEqual(m['sense'], 'min')
            row, = m['constraints']
            b = F(row['rhs'])
            d = [F(q[i][i]) for i in range(n)]
            self.assertTrue(all(t > 0 for t in d))
            self.assertTrue(all(q[i][j] == '0' for i in range(n) for j in range(n) if i != j))
            terms = list(zip(map(F, row['coefficients']), map(F, m['objective']), d))
            # Complete squares in the Lagrangian and maximize its scalar dual.
            price = -(b + sum(a*c/t for a, c, t in terms)) / sum(a*a/t for a, c, t in terms)
            self.assertGreater(price, 0)
            lower = -price*b - sum((c+price*a)**2/(2*t) for a, c, t in terms)
            point = [-(c+price*a)/t for a, c, t in terms]
            self.assertTrue(all(0 < x < 1 for x in point))
            self.assertEqual(sum(x*a for x, (a, _, _) in zip(point, terms)), b)
            self.assertEqual(lower, F(optimum))


class Runner(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.model = dict(sense='max', variables=[dict(kind='continuous', lower='0', upper='1')],
                          constraints=[], objective=['3'])
        self.envelope = dict(result=dict(status='optimal_candidate', solution=['1'], objective='3'),
                             bundle=dict(model=self.model, certificate=dict(primal=['1'])))
        self.check = dict(accepted=True, claim='exact_optimal', objective='3', solution=['1'])

    def attempt(self, optimum='3', solver_code=0, checker_code=0):
        def process(data, code):
            return None if data is None else subprocess.CompletedProcess([], code, scale.encode(data), b'')
        events = [(17, process(self.envelope, solver_code)), (29, process(self.check, checker_code))]
        with patch.object(scale, 'timed', side_effect=events) as timed:
            out = scale.attempt(self.tmp, self.tmp/'input', 'v4', self.model, 'capacity', optimum, self.tmp)
            if out[4]:
                data = scale.encode(self.envelope['bundle'])
                self.assertEqual(scale.digest(data), out[4])
                self.assertEqual(gzip.decompress((self.tmp/out[4]).read_bytes()), data)
                timed.assert_called_with([self.tmp/scale.CHECKER, '-'], scale.VERIFY_MS, data)
            return out

    def test_verification_rejection_and_incorrect_claims(self):
        self.assertEqual(self.attempt()[:4], (17, 29, 'exact_optimal', '3'))
        with self.assertRaises(ValueError):
            self.attempt(checker_code=1)
        with self.assertRaises(ValueError):
            self.attempt(optimum='4')
        for invalid in (dict(accepted=False), dict(claim='exact_integer_optimal'),
                        dict(objective='2'), dict(claim='exact_feasible')):
            with patch.dict(self.check, invalid), self.assertRaises(ValueError):
                self.attempt()
        for invalid in (dict(solution=['0']), dict(status='unsupported'), dict(objective='2')):
            with patch.dict(self.envelope['result'], invalid), self.assertRaises(ValueError):
                self.attempt()
        self.envelope['bundle']['model'] = dict(self.model, objective=['4'])
        with self.assertRaises(ValueError):
            self.attempt()

    def test_feasibility_cannot_beat_oracle_or_upgrade_to_exact(self):
        self.envelope['result']['status'] = 'arithmetic_limit'
        self.envelope['bundle'] = dict(model=self.model, feasible_solution=['1'])
        self.check['claim'] = 'exact_feasible'
        self.assertEqual(self.attempt('3')[2], 'exact_feasible')
        self.assertEqual(self.attempt('4')[2], 'exact_feasible')
        with self.assertRaises(ValueError):
            self.attempt('2')

    def test_timeouts_and_unsupported_inputs_stay_in_denominator(self):
        self.check = None
        self.assertEqual(self.attempt()[:4], (17, 29, 'check_timeout', ''))
        self.envelope = None
        self.assertEqual(self.attempt(), (17, 0, 'timeout', '', ''))
        self.envelope = dict(result=dict(status='unsupported'))
        self.assertEqual(self.attempt(solver_code=1), (17, 0, 'unsupported', '', ''))
        self.envelope['result']['objective'] = '3'
        with self.assertRaises(ValueError):
            self.attempt()

    def test_deadline_accounts_for_parent_observed_overrun(self):
        proc = subprocess.CompletedProcess([], 0)
        for ns, expected in [(1000000, proc), (1000001, None)]:
            with patch.object(scale, 'perf_counter_ns', side_effect=[0, ns]), \
                    patch.object(scale.subprocess, 'run', return_value=proc):
                self.assertIs(scale.timed(['fixture'], 1)[1], expected)


if __name__ == '__main__':
    unittest.main()
