"""Evidence quality and family rules shared by internal RSI gates.

This classifies protocol inputs and compares independently checked guarantees;
it does not replace the separate Rust certificate checker.
"""
from fractions import Fraction

EXACT = {'exact_optimal', 'exact_integer_optimal', 'exact_infeasible', 'exact_integer_infeasible',
         'exact_convex_quadratic_optimal'}
GAP = 'certified_global_gap'
OBJECTIVE_CLAIMS = (EXACT - {'exact_infeasible', 'exact_integer_infeasible'}) | {GAP, 'exact_feasible'}


def objective_sense(problem):
    """Read the original objective, including the fixed combinatorial reductions."""
    kind = problem.get('kind')
    if kind == 'combinatorial':
        sense = {'knapsack': 'max', 'assignment': 'min', 'traveling_salesperson': 'min'}.get(
            problem['model']['type'])
    elif kind == 'quadratic':
        sense = problem['model']['linear']['sense']
    elif kind in (None, 'polynomial'):
        sense = (problem if kind is None else problem['model'])['sense']
    else:
        raise ValueError('unsupported problem family')
    if sense not in ('min', 'max'):
        raise ValueError('invalid objective direction')
    return sense


def family(problem):
    if not isinstance(problem, dict):
        raise ValueError('problem must be an object')
    kind = problem.get('kind')
    if kind is None:
        return ('mixed_integer_linear' if any(variable.get('kind', 'continuous') != 'continuous'
                                             for variable in problem['variables']) else 'linear_program')
    if kind == 'combinatorial':
        return 'combinatorial'
    if kind == 'polynomial':
        return 'bounded_polynomial'
    if kind != 'quadratic':
        raise ValueError('unsupported problem family')
    model = problem['model']
    linear = model['linear']
    if any(variable.get('kind', 'continuous') != 'continuous' for variable in linear['variables']):
        return 'bounded_polynomial'
    n = len(linear['variables'])
    sign = 1 if linear['sense'] == 'min' else -1
    matrix = [[sign * Fraction(value) for value in row] for row in model['quadratic']]
    if len(matrix) != n or any(len(row) != n for row in matrix):
        raise ValueError('invalid quadratic dimensions')
    if any(matrix[i][j] != matrix[j][i] for i in range(n) for j in range(n)):
        raise ValueError('quadratic matrix is not symmetric')
    # Exact Schur-complement PSD classification. Certificate acceptance still
    # comes exclusively from the frozen checker, including its PSD witness.
    for i in range(n):
        pivot = matrix[i][i]
        if pivot < 0 or (pivot == 0 and any(matrix[i][j] != 0 for j in range(i + 1, n))):
            return 'bounded_polynomial'
        if pivot:
            for j in range(i + 1, n):
                for k in range(j, n):
                    matrix[j][k] -= matrix[j][i] * matrix[i][k] / pivot
                    matrix[k][j] = matrix[j][k]
    return 'convex_quadratic'


def original_problem(bundle):
    if not isinstance(bundle, dict):
        return None
    return bundle.get('problem') if bundle.get('schema_version') == 3 else bundle.get('model')


def rank(claim):
    return 3 if claim in EXACT else 2 if claim == GAP else 1 if claim == 'exact_feasible' else 0


def no_weaker(before, after):
    old, new = before['claim'], after['claim']
    # Compare the actual incumbent, even when there is no published optimum.
    # Historical rows without objectives retain their original evidence checks.
    if before.get('checked_objective') is not None:
        sense = before.get('sense')
        if sense not in ('min', 'max') or after.get('sense') != sense or new not in OBJECTIVE_CLAIMS:
            return False
        try:
            x, y = before['checked_objective'], after['checked_objective']
            if not isinstance(x, str) or not isinstance(y, str):
                return False
            a, b = Fraction(x), Fraction(y)
            if (a != b and old in EXACT) or (b > a if sense == 'min' else b < a):
                return False
        except (KeyError, ValueError, ZeroDivisionError):
            return False
    if before.get('reference_error') is not None:
        try:
            if not 0 <= Fraction(after['reference_error']) <= Fraction(before['reference_error']):
                return False
        except (ValueError, TypeError, KeyError, ZeroDivisionError):
            return False
    if old in EXACT:
        return old == new or {old, new} <= {'exact_optimal', 'exact_convex_quadratic_optimal'}
    if old == GAP:
        if new in {'exact_optimal', 'exact_integer_optimal', 'exact_convex_quadratic_optimal'}:
            return True
        if new != GAP:
            return False
        try:
            old_gap, new_gap = Fraction(before['absolute_gap']), Fraction(after['absolute_gap'])
            return 0 < new_gap <= old_gap
        except (ValueError, TypeError, KeyError, ZeroDivisionError):
            return False
    if old == 'exact_feasible':
        return new in {'exact_feasible', GAP, 'exact_optimal', 'exact_integer_optimal', 'exact_convex_quadratic_optimal'}
    return old == 'no_claim' and new in EXACT | {GAP, 'exact_feasible', 'no_claim'}


def better_guarantee(before, after):
    if not no_weaker(before, after):
        return False
    if rank(after['claim']) >= 2 and rank(after['claim']) > rank(before['claim']):
        return True
    return (before['claim'] == after['claim'] == GAP and
            Fraction(after['absolute_gap']) < Fraction(before['absolute_gap']))


def validate_advanced(envelope, problem, verified):
    """Use frozen-checker numeric details, never the candidate's own report."""
    result, claim = envelope['result'], verified['claim']
    status = result.get('status')
    expected = ({'infeasible', 'infeasible_candidate'} if 'infeasible' in claim else
                {'optimal', 'optimal_candidate'} if claim in EXACT else
                {'proven_gap'} if claim == GAP else
                {'feasible', 'cancelled', 'unknown', 'iteration_limit', 'node_limit', 'depth_limit',
                 'arithmetic_limit', 'active_set_limit', 'arithmetic_work_limit', 'unsupported'})
    if status not in expected:
        raise ValueError('result status disagrees with checked certificate')
    if 'infeasible' in claim:
        if any(result.get(field) is not None for field in ('solution', 'objective', 'global_bound', 'absolute_gap')):
            raise ValueError('infeasibility result contains a claimed solution or bound')
        return None
    point = verified.get('solution')
    if (not isinstance(point, list) or not isinstance(result.get('solution'), list)
            or len(point) != len(result['solution'])):
        raise ValueError('advanced verifier must return an independently checked solution')

    def exact(value):
        if not isinstance(value, str) or len(value) > 256:
            raise ValueError('exact values must be bounded rational strings')
        return Fraction(value)

    try:
        if list(map(exact, result['solution'])) != list(map(exact, point)):
            raise ValueError('result solution differs from checked evidence')
        if exact(result['objective']) != exact(verified['objective']):
            raise ValueError('result objective differs from checked original problem')
        for field in ('global_bound', 'absolute_gap'):
            if result.get(field) is not None:
                if verified.get(field) is None or exact(result[field]) != exact(verified[field]):
                    raise ValueError(f'result {field} differs from independent checker')
        if claim != GAP:
            return None
        gap, bound, objective = (exact(verified[field]) for field in ('absolute_gap', 'global_bound', 'objective'))
        if result.get('absolute_gap') is None or result.get('global_bound') is None or gap <= 0:
            raise ValueError('global-gap claim requires a positive independently checked gap and bound')
        sense = objective_sense(problem)
        if gap != (bound - objective if sense == 'max' else objective - bound):
            raise ValueError('checked gap does not match original objective direction')
        return str(gap)
    except (TypeError, KeyError, ZeroDivisionError, OverflowError, RecursionError) as error:
        raise ValueError('missing or invalid independent numeric evidence') from error
