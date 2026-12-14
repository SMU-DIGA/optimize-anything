"""Exact independent vertex and integer enumeration for the linear RSI track."""
from fractions import Fraction as F
from itertools import combinations, product
import json
from math import ceil, floor
from operator import eq, ge, le
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
import track_linear as track


def problem(sense, cost, domains, constraints):
    return dict(name='tiny', sense=sense, objective=list(map(str, cost)),
                variables=[dict(name=f'x{i}', kind=k, lower=str(l), upper=str(u))
                           for i, (k, l, u) in enumerate(domains)],
                constraints=[dict(name=f'r{i}', coefficients=[str(a), str(b)], relation=op, rhs=str(rhs))
                             for i, (a, b, op, rhs) in enumerate(constraints)])


def candidates(domains, constraints):
    """A feasible bounded LP has an optimal vertex. Use the original, uncut rows."""
    compare = {'le': le, 'ge': ge, 'eq': eq}
    (_, l, u), (_, v, w) = domains
    if domains[0][0] == 'integer':
        points = product(range(ceil(l), floor(u) + 1), range(ceil(v), floor(w) + 1))
    else:
        lines = [(1, 0, l), (1, 0, u), (0, 1, v), (0, 1, w)]
        lines.extend((a, b, rhs) for a, b, _, rhs in constraints)
        points = []
        for (a, b, r), (c, d, s) in combinations(lines, 2):
            det = a * d - b * c
            if det:
                points.append((F(d * r - b * s, det), F(a * s - c * r, det)))
    for x, y in points:
        if l <= x <= u and v <= y <= w:
            if all(compare[op](a * x + b * y, rhs) for a, b, op, rhs in constraints):
                yield x, y


class Enumeration(unittest.TestCase):
    def compare(self, kind):
        rng = Random(317)
        domains = [(kind, F(-7, 3), F(11, 4)), (kind, F(-7, 4), F(11, 5))]
        for i in range(48):
            # Choose an anchor so every generated problem has a nonempty feasible set.
            x, y = (rng.randint(-1, 1) for _ in range(2))
            cost = [F(rng.randint(-7, 7), rng.randint(1, 6)) for _ in range(2)]
            rows = []
            for j in range(5):
                a, b = (F(rng.randint(-5, 5), rng.randint(1, 4)) for _ in range(2))
                op = 'eq' if i % 4 == 0 and j == 0 else rng.choice(('le', 'ge'))
                slack = F(rng.randint(0, 5), rng.randint(1, 6))
                rows.append((a, b, op, a * x + b * y + {'eq': 0, 'le': slack, 'ge': -slack}[op]))
            feasible = list(candidates(domains, rows))
            self.assertTrue(feasible)
            for sense in ('min', 'max'):
                with self.subTest(kind=kind, case=i, sense=sense):
                    model = problem(sense, cost, domains, rows)
                    choose = min if sense == 'min' else max
                    goal, optimal = choose((cost[0] * p + cost[1] * q, (p, q)) for p, q in feasible)
                    witness = json.loads(json.dumps(track.solve(model)))
                    self.assertIsNotNone(witness)
                    relaxed = witness['point'] is None
                    if relaxed:
                        self.assertEqual(kind, 'integer')
                        with self.assertRaises(ValueError):
                            track.verify(model, witness)
                        witness['point'] = list(map(str, optimal))
                    with patch.object(track, 'solve', side_effect=AssertionError('re-solved')):
                        result = track.verify(model, witness)
                    self.assertEqual(result['objective'], str(goal))
                    bound = F(result['bound'])
                    self.assertEqual(choose(bound, goal), bound)
                    if not relaxed:
                        self.assertEqual(bound, goal)
                    if kind == 'integer':
                        # Rounding must preserve *every* feasible integer point.
                        for (a, b), rhs in track.linear_data(model)[-1]:
                            self.assertTrue(all(a * p + b * q <= rhs for p, q in feasible))

    def test_rational_vertices(self):
        self.compare('continuous')

    def test_integer_lattice(self):
        self.compare('integer')


class Certificates(unittest.TestCase):
    def exact(self, model, value):
        self.assertEqual(track.verify(model, track.solve(model)), dict(objective=value, bound=value))

    def test_signed_rational_cuts_and_mixed_rows(self):
        integer = [('integer', -3, 3)] * 2
        for sense, op, sign in [('max', 'le', 1), ('min', 'ge', -1)]:
            row = (F(2, 3), F(2, 3), op, F(sign * 5, 3))
            self.exact(problem(sense, [1, 1], integer, [row]), str(sign * 2))
            self.exact(problem(sense, [1, 1], [('continuous', -3, 3)] * 2, [row]), str(F(sign * 5, 2)))
        mixed = [('integer', 0, 3), ('continuous', 0, F(1, 2))]
        self.exact(problem('max', [1, 1], mixed, [(2, 1, 'le', F(5, 2))]), '3/2')
        self.exact(problem('max', [1, 1], mixed, [(2, 0, 'le', 3)]), '3/2')

    def test_bounds_and_empty_domains(self):
        box = [('integer', F(-7, 3), F(-1, 3)), ('binary', F(1, 3), 1), ('continuous', '1/2', '1/2')]
        self.exact(problem('min', [-2, 3, 1], box, []), '11/2')
        self.exact(problem('max', [-2, 3, 1], box, []), '15/2')
        self.assertIsNone(track.solve(problem('min', [1], [('integer', '1/3', '2/3')], [])))
        for row in [(2, 0, 'eq', 1), (0, 0, 'ge', 1)]:
            model = problem('min', [1, 1], [('integer', 0, 1)] * 2, [row])
            proof = track.solve(model)
            self.assertTrue(track.verify(model, proof)['infeasible'])
            with self.assertRaises(ValueError):
                track.verify(model, dict(farkas=['0'] * len(proof['farkas'])))
        with self.assertRaises(ValueError):
            track.solve(problem('max', [1], [('continuous', 2, -1)], []))

    def test_fractional_optimum_needs_a_separate_integer_incumbent(self):
        rows = [(2, 1, 'le', 2), (1, 2, 'le', 2)]
        for sense, sign in [('min', -1), ('max', 1)]:
            model = problem(sense, [sign, sign], [('binary', 0, 1)] * 2, rows)
            proof = track.solve(model)
            self.assertIsNone(proof['point'])
            for point in (None, ['2/3', '2/3'], ['1/2', '0'], ['1', '1']):
                with self.assertRaises(ValueError):
                    track.verify(model, dict(proof, point=point))
            result = track.verify(model, dict(proof, point=['1', '0']))
            self.assertEqual(result, dict(objective=str(sign), bound=str(F(4 * sign, 3))))

    def test_tampering_and_weaker_valid_dual(self):
        model = problem('min', [1, -1], [('continuous', 0, 2)] * 2, [(1, 1, 'eq', 1)])
        self.exact(model, '-1')
        proof = dict(point=['0', '1'], dual=['0', '0'])
        self.assertEqual(track.verify(model, proof), dict(objective='-1', bound='-2'))
        for bad in (None, 1, ['point', 'dual'], {}, dict(point=['0', '1'])):
            with self.subTest(evidence=bad), self.assertRaises(ValueError):
                track.verify(model, bad)
        for change in (dict(bound='-1'), dict(objective='9'), dict(dual=['0']), dict(dual=['-1', '0']),
                       dict(dual=['1/0', '0']), dict(dual=[0, '1']), dict(point=[0.0, '1']),
                       dict(point=['0']), dict(point=['-1', '2']), dict(point=['1', '1'])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                track.verify(model, dict(proof, **change))


if __name__ == '__main__':
    unittest.main()
