#!/usr/bin/env python3
"""Cross-check scaling objectives independently of the Rust solver and verifier.

Only HiGHS comparisons use an absolute tolerance (1e-6 objective units).
All other optima, reported bounds and gap identities use exact arithmetic.
"""
import argparse
from collections import Counter
import csv
from fractions import Fraction
import hashlib
from itertools import permutations
import json
from pathlib import Path

import scipy
from scipy.optimize import Bounds, LinearConstraint, linprog, milp

from cases import model

HIGHS_TOL = 1e-6
DEFAULT_DIR = Path(__file__).resolve().parents[2] / 'docs/scaling'


def packing(problem):
    """All linear packing fixtures maximize profit under upper capacity limits."""
    costs = [-int(v) for v in problem['objective']]
    rows = problem['constraints']
    matrix = [list(map(int, row['coefficients'])) for row in rows]
    limits = [int(row['rhs']) for row in rows]
    integer = [int(v['kind'] == 'binary') for v in problem['variables']]
    if any(integer):
        result = milp(costs, integrality=integer, bounds=Bounds(0, 1),
                      constraints=LinearConstraint(matrix, -float('inf'), limits),
                      options={'mip_rel_gap': 0.0})
    else:
        result = linprog(costs, A_ub=matrix, b_ub=limits, bounds=(0, 1), method='highs')
    if not result.success:
        raise ValueError(f'HiGHS failed: {result.message}')
    if any(integer) and abs(result.mip_dual_bound - result.fun) > HIGHS_TOL:
        raise ValueError(f'HiGHS integer optimality gap too large: {result.mip_gap}')
    return -float(result.fun)


def projection(qp):
    """Q = 8I. Interpolate the budget crossing between consecutive clipping points."""
    linear = qp['linear']
    costs = list(map(Fraction, linear['objective']))
    budget = Fraction(linear['constraints'][0]['rhs'])
    targets = [-c / 8 for c in costs]

    def clipped(shift):
        return [max(0, min(1, t - shift)) for t in targets]

    left = 0
    x = clipped(left)
    if sum(x) > budget:
        for right in sorted({v for t in targets for v in (t - 1, t) if v > 0}):
            y = clipped(right)
            if sum(y) <= budget:
                shift = left + (right - left) * (sum(x) - budget) / (sum(x) - sum(y))
                x = clipped(shift)
                break
            left, x = right, y
    return sum(4 * v * v + c * v for v, c in zip(x, costs))


def optimum(family, problem):
    if family == 'parity':
        return int(problem['constraints'][0]['rhs']) // 2
    if 'model' not in problem:
        return packing(problem)
    data = problem['model']
    if family == 'qp':
        return projection(data)
    if family == 'quartic':
        # Each positive multiple of x^4 - 2x^2 attains its minimum at |x| = 1.
        return -sum(Fraction(t['coefficient']) for t in data['objective'] if 4 in t['powers'])
    if family == 'knapsack':
        capacity = int(data['capacity'])
        dp = [0] * (capacity + 1)
        for item in data['items']:
            weight, value = int(item['weight']), int(item['value'])
            for j in range(capacity, weight - 1, -1):
                dp[j] = max(dp[j], dp[j - weight] + value)
        return dp[capacity]
    if family == 'assignment':
        costs = [list(map(int, row)) for row in data['costs']]
        return min(sum(row[j] for row, j in zip(costs, jobs))
                   for jobs in permutations(range(len(costs))))
    if family == 'tsp':
        distances = [list(map(int, row)) for row in data['distances']]
        return min(sum(distances[i][j] for i, j in zip((0, *tour), (*tour, 0)))
                   for tour in permutations(range(1, len(distances))))
    raise ValueError(f'unknown family {family}')


def check(row, reference):
    tol = HIGHS_TOL if isinstance(reference, float) else 0
    direction = -1 if row['family'] in ('assignment', 'tsp', 'qp', 'quartic') else 1
    objective = Fraction(row['objective'])
    loss = direction * (reference - objective)
    if row['outcome'] == 'feasible':
        if loss < -tol:
            raise ValueError(f'feasible objective {objective} beats optimum {reference}')
        return 0 if abs(loss) <= tol else loss
    bound, gap = Fraction(row['global_bound']), Fraction(row['absolute_gap'])
    limit = {'exact': 0, 'bounded': Fraction(1, 1000)}[row['outcome']]
    if not 0 <= gap <= limit or direction * (bound - objective) != gap:
        raise ValueError(f'inconsistent objective {objective}, bound {bound}, gap {gap}')
    if not -tol <= loss <= gap + tol:
        raise ValueError(f'optimum {reference} outside objective {objective} and bound {bound}')
    return 0 if abs(loss) <= tol else loss


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', nargs='?', type=Path, default=DEFAULT_DIR)
    parser.add_argument('--details', action='store_true',
                        help='also write objectives.csv with per-case reference values and losses')
    args = parser.parse_args()
    counts = Counter()
    matches = 0
    rows = []
    with (args.directory / 'runs.csv').open(newline='') as stream:
        for i, row in enumerate(csv.DictReader(stream), 2):
            key = row['family'], int(row['size']), int(row['seed'])
            problem = model(*key)
            encoded = json.dumps(problem, sort_keys=True, separators=(',', ':')).encode()
            if hashlib.sha256(encoded).hexdigest() != row['input_sha256']:
                raise SystemExit(f'runs.csv:{i} {key}: input digest mismatch')
            outcome = row['outcome']
            counts[outcome] += 1
            if outcome in ('timeout', 'unproven'):
                rows.append((*key, outcome, '', '', ''))
                continue
            try:
                reference = optimum(row['family'], problem)
                loss = check(row, reference)
                matches += outcome == 'feasible' and loss == 0
                relative = round(100 * float(loss / abs(reference)), 6) if reference else ''
                rows.append((*key, outcome, row['objective'], reference, relative))
            except (ValueError, KeyError, ZeroDivisionError) as error:
                raise SystemExit(f'runs.csv:{i} {key}: {error}') from error
    checked = {k: counts[k] for k in ('exact', 'bounded', 'feasible')}
    skipped = {k: counts[k] for k in ('timeout', 'unproven')}
    if args.details:
        with (args.directory/'objectives.csv').open('w', newline='') as stream:
            writer = csv.writer(stream, lineterminator='\n')
            writer.writerow(('family','size','seed','outcome','objective','reference','loss_pct'))
            writer.writerows(rows)
    print(json.dumps(dict(checked=sum(checked.values()), outcomes=checked, skipped=skipped,
                          feasible_matching_optimum=matches, scipy=scipy.__version__,
                          highs_absolute_tolerance=HIGHS_TOL)))


if __name__ == '__main__':
    main()
