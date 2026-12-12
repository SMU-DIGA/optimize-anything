#!/usr/bin/env python3
"""Compare the SFU benchmarks with independent expressions in exact arithmetic."""
from fractions import Fraction
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/rsi'))
from benchmark_functions import functions


def goldstein_price(x, y):
    # Completing the squares exhibits the lower bounds 1 and 3 on the factors.
    u, v = x + y, 2*x - 3*y
    return ((1 + (u+1)**2 * ((3*u-7)**2 + 8) / 3)
            * (3 + (v-3)**2 * ((3*v+1)**2 + 8) / 3))


# SFU page, box endpoints, global minimizer, minimum, factored objective.
REFERENCES = {
    'sfu-matyas': ('matya', -10, 10, (0, 0), '0',
                   lambda x, y: (x+y)**2 / 100 + (x-y)**2 / 4),
    'sfu-rosenbrock-2d': ('rosen', -5, 10, (1, 1), '0',
                          lambda x, y: 100*(y-x**2)**2 + (1-x)**2),
    'sfu-beale': ('beale', Fraction('-4.5'), Fraction('4.5'), (3, Fraction('0.5')), '0',
                  lambda x, y: sum((Fraction(c) - x*(1-y**k))**2
                                   for k, c in enumerate(('1.5', '2.25', '2.625'), 1))),
    'sfu-booth': ('booth', -10, 10, (1, 3), '0',
                  lambda x, y: (x+2*y-7)**2 + (2*x+y-5)**2),
    'sfu-three-hump-camel': ('camel3', -5, 5, (0, 0), '0',
                             lambda x, y: (y+x/2)**2 + x**2 *
                             ((x**2-Fraction('3.15'))**2 / 6 + Fraction(77, 800))),
    'sfu-goldstein-price': ('goldpr', -2, 2, (0, -1), '3', goldstein_price),
}


def evaluate(problem, x, y):
    model = problem['model']
    if problem['kind'] == 'quadratic':
        point = (x, y)
        linear = sum(Fraction(c)*v for c, v in zip(model['linear']['objective'], point))
        return linear + sum(Fraction(model['quadratic'][i][j])*point[i]*point[j]
                            for i, j in product(range(2), repeat=2)) / 2
    return sum(Fraction(t['coefficient']) * x**t['powers'][0] * y**t['powers'][1]
               for t in model['objective'])


class FunctionTests(unittest.TestCase):
    def test_domains_and_minima(self):
        cases = functions()
        self.assertEqual(cases.keys(), REFERENCES.keys())
        for name, (problem, optimum, url) in cases.items():
            with self.subTest(name=name):
                page, lo, hi, point, expected, _ = REFERENCES[name]
                self.assertEqual(url, f'https://www.sfu.ca/~ssurjano/{page}.html')
                quadratic = name == 'sfu-matyas'
                self.assertEqual(problem['kind'], 'quadratic' if quadratic else 'polynomial')
                model = problem['model']['linear'] if quadratic else problem['model']
                self.assertEqual((model['name'], model['sense'], model['constraints']),
                                 (name, 'min', []))
                self.assertEqual(model['variables'], [
                    dict(name=v, kind='continuous', lower=str(lo), upper=str(hi)) for v in 'xy'])
                self.assertTrue(all(lo <= v <= hi for v in point))
                self.assertEqual(optimum, expected)
                self.assertEqual(evaluate(problem, *map(Fraction, point)), Fraction(expected))

    def test_polynomial_identities(self):
        for name, (problem, _, _) in functions().items():
            with self.subTest(name=name):
                if problem['kind'] == 'polynomial':
                    terms = problem['model']['objective']
                    self.assertLessEqual(len(terms), 128)
                    for term in terms:
                        i, j = term['powers']
                        self.assertTrue(i >= 0 and j >= 0 and i+j <= 8)
                _, lo, hi, _, _, formula = REFERENCES[name]
                # Nine distinct inputs per axis determine a degree-at-most-eight polynomial.
                grid = [lo + Fraction(k, 8)*(hi-lo) for k in range(9)]
                for x, y in product(grid, repeat=2):
                    self.assertEqual(evaluate(problem, x, y), formula(x, y), (x, y))


if __name__ == '__main__':
    unittest.main()
