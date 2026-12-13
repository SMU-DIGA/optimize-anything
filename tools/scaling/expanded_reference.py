#!/usr/bin/env python3
"""Numerical HiGHS reference on all expanded LPs, independent of oa results.

There is no time limit or speed comparison. Infeasibility here is a numerical
status, not a certificate. All tolerances are absolute in original model units.
"""
import argparse
from collections import Counter
import csv
from fractions import Fraction
from functools import lru_cache
import json
from math import fsum, isfinite
from pathlib import Path

import scipy
from scipy.optimize import linprog
from scipy.sparse import csr_matrix

from bench import digest, encode
from expanded_cases import cases

SEEDS = (0, 41, 73)
TOL = 1e-6
FIELDS = ('family size seed n m sense expected status scipy_status objective max_violation '
          'objective_error expected_error tolerance scipy_version highs_version input_sha256 message').split()


def highs_version():
    # Read the library linked into SciPy, not a separately installed highspy.
    try:
        from scipy.optimize._highspy import _core as lib
    except ImportError:
        from scipy.optimize._highs import _highs_constants as lib
    return f'{lib.HIGHS_VERSION_MAJOR}.{lib.HIGHS_VERSION_MINOR}.{lib.HIGHS_VERSION_PATCH}'


@lru_cache(maxsize=2048)
def number(text):
    return float(Fraction(text))


def matrix(lp, equality):
    """Build just one sparse constraint class, negating >= for linprog."""
    n = len(lp['variables'])
    data, indices, starts, rhs = [], [], [0], []
    for row in lp['constraints']:
        relation = row['relation']
        if (relation == 'eq') != equality:
            continue
        sign = {'le': 1, 'ge': -1, 'eq': 1}[relation]
        if len(row['coefficients']) != n:
            raise ValueError('wrong constraint dimensions')
        for i, value in enumerate(row['coefficients']):
            if value != '0':
                data.append(sign * number(value))
                indices.append(i)
        starts.append(len(indices))
        rhs.append(sign * number(row['rhs']))
    if not rhs:
        return None, None
    return csr_matrix((data, indices, starts), shape=(len(rhs), n)), rhs


def residuals(lp, x):
    """Re-evaluate original rows, including >=, equalities and finite bounds."""
    if len(x) != len(lp['variables']) or not all(map(isfinite, x)):
        raise ValueError('invalid primal point')

    def dot(values):
        return fsum(number(a) * x[i] for i, a in enumerate(values) if a != '0')

    violation = 0.0
    for var, value in zip(lp['variables'], x):
        violation = max(violation, number(var['lower']) - value, value - number(var['upper']))
    for row in lp['constraints']:
        delta = dot(row['coefficients']) - number(row['rhs'])
        violation = max(violation, {'le': delta, 'ge': -delta, 'eq': abs(delta)}[row['relation']])
    return dot(lp['objective']), float(violation)


def reference(family, size, seed, lp, expected):
    row = dict(family=family, size=size, seed=seed, n=len(lp['variables']), m=len(lp['constraints']),
               sense=lp['sense'], expected=expected, tolerance=TOL, scipy_version=scipy.__version__,
               highs_version=highs_version(), input_sha256=digest(encode(lp)))
    try:
        if any(v['kind'] != 'continuous' for v in lp['variables']):
            raise ValueError('expected a continuous LP')
        sign = {'min': 1, 'max': -1}[lp['sense']]
        costs = [sign * number(c) for c in lp['objective']]
        bounds = [(number(v['lower']), number(v['upper'])) for v in lp['variables']]
        ub, b_ub = matrix(lp, False)
        eq, b_eq = matrix(lp, True)
        result = linprog(costs, A_ub=ub, b_ub=b_ub, A_eq=eq, b_eq=b_eq, bounds=bounds, method='highs')
        row['scipy_status'] = result.status
        if result.status == 2 and expected == 'infeasible':
            return dict(row, status='infeasible')
        if not result.success or result.status != 0:
            raise ValueError(result.message)
        if expected == 'infeasible':
            raise ValueError('expected infeasibility')
        objective, violation = residuals(lp, result.x)
        error = abs(objective - sign * result.fun)
        row.update(objective=objective, max_violation=violation, objective_error=error)
        if expected is not None:
            row['expected_error'] = abs(objective - number(expected))
        if not all(isfinite(v) and v <= TOL for v in (violation, error, row.get('expected_error', 0))):
            raise ValueError('residual or objective mismatch')
        return dict(row, status='optimal')
    except (ArithmeticError, KeyError, RuntimeError, ValueError) as exc:
        return dict(row, status='error', message=str(exc))


def write_reference(path):
    counts = Counter()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator='\n')
        writer.writeheader()
        for seed in SEEDS:
            for case in cases(seed):
                row = reference(*case)
                writer.writerow(row)
                counts[row['status']] += 1
            stream.flush()
    return counts


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    counts = write_reference(parser.parse_args().output)
    print(json.dumps(counts, sort_keys=True))
    if counts['error'] or sum(counts.values()) != 39 * len(SEEDS):
        raise SystemExit('incomplete reference or numerical errors, review CSV')
