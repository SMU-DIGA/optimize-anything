"""Exact two-variable models for the SFU test functions of Surjanovic and Bingham.

The models use the original objectives and the usual boxes from each function's
page in the Virtual Library of Simulation Experiments.
"""
from collections import defaultdict
from math import comb


def _goldstein_price():
    """Expand the product of two quartics in u = x + y and v = 2x - 3y."""
    def expand(a, b, coefficients):
        return {(i, n-i): c * comb(n, i) * a**i * b**(n-i)
                for n, c in enumerate(coefficients) for i in range(n+1)}

    left = expand(1, 1, [20, 24, -6, -8, 3])
    right = expand(2, -3, [30, 0, 18, -16, 3])
    product = defaultdict(int)
    for (i, j), a in left.items():
        for (k, m), b in right.items():
            product[i+k, j+m] += a*b
    return product


def functions():
    """Return {name: (oa problem, exact minimum as a string, SFU source URL)}."""
    source = 'https://www.sfu.ca/~ssurjano/'
    cases = {}

    def box(name, lo, hi):
        return dict(name=name, sense='min', constraints=[], variables=[
            dict(name=v, kind='continuous', lower=str(lo), upper=str(hi)) for v in ('x', 'y')])

    def polynomial(name, page, lo, hi, terms, optimum='0'):
        model = box(name, lo, hi)
        model['objective'] = [dict(coefficient=str(c), powers=list(p))
                              for p, c in sorted(terms.items()) if c]
        cases[name] = (dict(kind='polynomial', model=model), optimum, source + page)

    # Matyas has no constant term, and oa uses the convention x'Qx / 2.
    linear = box('sfu-matyas', -10, 10)
    linear['objective'] = ['0', '0']
    matrix = [['13/25', '-12/25'], ['-12/25', '13/25']]
    cases[linear['name']] = (dict(kind='quadratic', model=dict(linear=linear, quadratic=matrix)),
                             '0', source + 'matya.html')

    polynomial('sfu-rosenbrock-2d', 'rosen.html', -5, 10, {
        (4, 0): 100, (2, 1): -200, (0, 2): 100, (2, 0): 1, (1, 0): -2, (0, 0): 1})
    polynomial('sfu-beale', 'beale.html', '-9/2', '9/2', {
        (0, 0): '909/64', (1, 0): '-51/4', (1, 1): 3, (1, 2): '9/2', (1, 3): '21/4',
        (2, 0): 3, (2, 1): -2, (2, 2): -1, (2, 3): -2, (2, 4): 1, (2, 6): 1})
    # The polynomial schema preserves Booth's constant offset of 74.
    polynomial('sfu-booth', 'booth.html', -10, 10, {
        (2, 0): 5, (1, 1): 8, (0, 2): 5, (1, 0): -34, (0, 1): -38, (0, 0): 74})
    polynomial('sfu-three-hump-camel', 'camel3.html', -5, 5, {
        (2, 0): 2, (4, 0): '-21/20', (6, 0): '1/6', (1, 1): 1, (0, 2): 1})
    polynomial('sfu-goldstein-price', 'goldpr.html', -2, 2, _goldstein_price(), '3')
    return cases
