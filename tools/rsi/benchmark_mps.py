"""Exact reader for the small, whitespace-separated Netlib / MIPLIB MPS subset.

Only minimization, a single objective and a single RHS/bound vector are
supported. Preserve empty rows, fixed columns and the original order of both.
"""
from fractions import Fraction
from math import floor
import re


def _number(token):
    if not re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)', token):
        raise ValueError(f'unsupported MPS number {token!r}')
    return Fraction(token)


def _aggregate_bounds(rows, matrix, rhs, lower, upper):
    """Try one exact nonnegative row combination when single rows stall."""
    # Sum inequalities in <= form. If a column has nonpositive total,
    # add enough copies of its strongest row to make it positive. Check
    # *all* totals afterwards since another column may have deteriorated.
    signed = [(row, 1 if relation == 'L' else -1)
              for row, relation in rows.items() if relation != 'E']
    total = dict.fromkeys(lower, Fraction(0))
    bound = Fraction(0)
    for row, sign in signed:
        bound += sign * rhs.get(row, 0)
        for x, a in matrix[row].items():
            total[x] += sign * a
    missing = [x for x in lower if x not in upper]
    weakest = min(missing, key=total.get)
    if total[weakest] <= 0:
        best, row, sign = max(((s * matrix[r].get(weakest, 0), r, s)
                               for r, s in signed), default=(0, None, 0))
        if best <= 0:
            return
        extra = floor(-total[weakest] / best) + 1
        bound += extra * sign * rhs.get(row, 0)
        for x, a in matrix[row].items():
            total[x] += extra * sign * a
    if any(total[x] <= 0 for x in missing):
        return
    slack = bound - sum(a * (lower[x] if a >= 0 else upper[x]) for x, a in total.items())
    for x in missing:
        upper[x] = lower[x] + slack / total[x]


def _complete_bounds(rows, matrix, rhs, lower, upper, *, aggregate=False):
    """Fill only missing uppers. Each propagation is implied by a source row."""
    while True:
        previous = len(upper)
        for row, relation in rows.items():
            for sign in {'L': (1,), 'G': (-1,), 'E': (1, -1)}[relation]:
                # In a.x <= b, minimize every other term on its known interval.
                terms = matrix[row].items()
                if any(sign * a < 0 and x not in upper for x, a in terms):
                    continue
                slack = sign * rhs.get(row, 0) - sum(
                    sign * a * (upper[x] if sign * a < 0 else lower[x]) for x, a in terms)
                for x, a in terms:
                    if sign * a > 0 and x not in upper:
                        upper[x] = lower[x] + slack / (sign * a)
        if len(upper) == len(lower):
            return
        if len(upper) == previous:
            if aggregate:
                _aggregate_bounds(rows, matrix, rhs, lower, upper)
            return


def _repair_positive_cost(rows, matrix, rhs, columns, lower, upper, cost):
    """Try to prove a finite objective cutoff for a positive-cost integer model."""
    if (not all(columns.values()) or any(relation != 'L' for relation in rows.values())
            or any(cost.get(x, 0) <= 0 or lower[x].denominator != 1 for x in columns)
            or any(hi < lower[x] for x, hi in upper.items())):
        return None

    point = lower.copy()
    terms = {x: [] for x in columns}
    for row in rows:
        for x, a in matrix[row].items():
            if a:
                terms[x].append((row, a))

    def residual(row):
        return sum(a * point[x] for x, a in matrix[row].items()) - rhs.get(row, 0)

    # Each move must strictly reduce the sum of positive raw residuals.
    # Prefer the largest reduction per unit cost, breaking ties in MPS order.
    excess = {row: residual(row) for row in rows}
    for _ in range(128):
        if all(v <= 0 for v in excess.values()):
            break
        best, score = None, 0
        for x in columns:
            if x in upper and point[x] + 1 > upper[x]:
                continue
            gain = sum(max(0, excess[r]) - max(0, excess[r] + a) for r, a in terms[x])
            if gain > score * cost[x]:
                best, score = x, gain / cost[x]
        if best is None:
            return None
        point[best] += 1
        for row, a in terms[best]:
            excess[row] += a
    if any(v > 0 for v in excess.values()):
        return None

    # Undo costly increments first. At most 128 increments can be undone.
    for x in sorted(columns, key=cost.get, reverse=True):
        for _ in range(int(point[x] - lower[x])):
            if any(excess[r] > a for r, a in terms[x]):
                break
            point[x] -= 1
            for row, a in terms[x]:
                excess[row] -= a

    # Recompute from the input, independently of the incremental residuals.
    if (any(v.denominator != 1 or v < lower[x] or (x in upper and v > upper[x])
            for x, v in point.items()) or any(residual(row) > 0 for row in rows)):
        return None
    return point


def load_mps(data: bytes, name: str, *, expanded_lp=False, positive_cost_box=False) -> dict:
    """Convert decompressed MPS bytes to an oa model, rejecting unsupported data.

    The optional positive-cost cutoff preserves all minimizers but may exclude
    feasible points more expensive than a verified integer point.
    """
    transitions = {'': ('NAME',), 'NAME': ('ROWS',), 'ROWS': ('COLUMNS',),
                   'COLUMNS': ('RHS', 'BOUNDS', 'ENDATA'), 'RHS': ('BOUNDS', 'ENDATA'),
                   'BOUNDS': ('ENDATA',), 'ENDATA': ()}
    section, objective, integer = '', None, False
    rows, matrix, columns, rhs, lower, upper, vectors = {}, {}, {}, {}, {}, {}, {}
    integer_bounds = set()
    for line_no, line in enumerate(data.decode('ascii').splitlines(), 1):
        if not line.strip() or line.startswith('*'):
            continue
        fields = line.split()
        key = fields[0]
        error = f'unsupported or ambiguous MPS record at line {line_no}'
        if not line[0].isspace():
            # Some Netlib NAME lines include a parenthesized description.
            if key == 'NAME' and len(fields) > 2:
                description = ' '.join(fields[2:])
                if (not re.fullmatch(r'[^()]*\([^()]+\)\.?', description)
                        or re.search(r'\b(?:MAX\w*|OBJSENSE|OBJNAME|FREE|FIXED)\b', description, re.I)):
                    raise ValueError(error)
                fields = fields[:2]
            if (integer or key not in transitions[section]
                    or len(fields) > (2 if key == 'NAME' else 1)):
                raise ValueError(error)
            section = key
        elif section == 'ROWS':
            if len(fields) != 2 or key not in ('N', 'L', 'G', 'E') or fields[1] in matrix:
                raise ValueError(error)
            row = fields[1]
            matrix[row] = {}
            if key == 'N':
                if objective is not None:
                    raise ValueError(error)
                objective = row
            else:
                rows[row] = key
        elif section in ('COLUMNS', 'RHS'):
            # In fixed-field MPS the RHS vector name may be blank (row
            # name starts in column 15). Never mix blank and named vectors.
            if section == 'RHS' and len(fields) in (2, 4) and line.startswith(' ' * 14):
                fields.insert(0, '')
                key = ''
            if len(fields) not in (3, 5):
                raise ValueError(error)
            if section == 'COLUMNS':
                if fields[1] == "'MARKER'":
                    if fields[2:] != (["'INTEND'"] if integer else ["'INTORG'"]):
                        raise ValueError(error)
                    integer = not integer
                    continue
                if columns.setdefault(key, integer) != integer:
                    raise ValueError(error)
            elif vectors.setdefault(section, key) != key:
                raise ValueError(error)
            for row, token in zip(fields[1::2], fields[2::2]):
                if row not in matrix:
                    raise ValueError(error)
                if section == 'COLUMNS':
                    # Multiple contributions to a matrix entry must all count.
                    matrix[row][key] = matrix[row].get(key, 0) + _number(token)
                elif row == objective or row in rhs:
                    raise ValueError(error)
                else:
                    rhs[row] = _number(token)
        elif section == 'BOUNDS':
            if len(fields) != 4 or key not in ('LO', 'UP', 'FX', 'LI', 'UI'):
                raise ValueError(error)
            _, vector, x, token = fields
            if x not in columns or vectors.setdefault(section, vector) != vector:
                raise ValueError(error)
            value = _number(token)
            if key in ('LI', 'UI'):
                if value.denominator != 1:
                    raise ValueError(error)
                columns[x] = True
                integer_bounds.add(x)
                key = 'LO' if key == 'LI' else 'UP'
            for side, bounds in [('LO', lower), ('UP', upper)]:
                if key in (side, 'FX'):
                    if x in bounds:
                        raise ValueError(error)
                    bounds[x] = value
        else:
            raise ValueError(error)

    if section != 'ENDATA' or objective is None or not columns:
        raise ValueError('incomplete MPS file')
    # Keep the historical public suite frozen. Only an explicitly requested
    # continuous LP can use the expanded dimensions.
    width, height = (1024, 2048) if expanded_lp and not any(columns.values()) else (64, 128)
    if len(columns) > width or len(rows) > height:
        raise ValueError('MPS dimensions exceed oa limits')
    kinds = {}
    for x, is_integer in columns.items():
        if x not in lower and upper.get(x, 0) < 0:
            raise ValueError(f'implicit negative infinite lower bound for {x}')
        lower.setdefault(x, Fraction(0))
        kinds[x] = 'continuous'
        if is_integer:
            # A bare marker has ambiguous defaults. An explicit LI declares
            # a general integer, whose upper bound must still be justified.
            if x not in upper and x not in integer_bounds:
                raise ValueError(f'missing explicit integer upper bound for {x}')
            kinds[x] = 'binary' if (lower[x], upper.get(x)) == (0, 1) else 'integer'
    inferred = integer_bounds - upper.keys()
    can_repair = positive_cost_box and all(hi.denominator == 1 for hi in upper.values())
    _complete_bounds(rows, matrix, rhs, lower, upper, aggregate=bool(inferred))
    missing = columns.keys() - upper.keys()
    if missing:
        cost = matrix[objective]
        point = (_repair_positive_cost(rows, matrix, rhs, columns, lower, upper, cost)
                 if can_repair else None)
        if point is None:
            raise ValueError(f'cannot derive finite upper bounds for {sorted(missing)}')
        # For every y no more expensive than point, positivity implies
        # c[x] * (y[x] - lower[x]) <= c . (point - lower). Keep known bounds.
        budget = sum(cost[x] * (point[x] - lower[x]) for x in columns)
        for x in missing:
            upper[x] = lower[x] + floor(budget / cost[x])
    for x in inferred:
        upper[x] = floor(upper[x])
    for x in integer_bounds:
        if lower[x] > upper[x] or lower[x].denominator != 1 or upper[x].denominator != 1:
            raise ValueError(f'unsupported integer bounds for {x}')

    def coefficients(row):
        return [str(matrix[row].get(x, 0)) for x in columns]

    return {'name': name, 'sense': 'min',
            'variables': [{'name': x, 'kind': kinds[x], 'lower': str(lower[x]), 'upper': str(upper[x])}
                          for x in columns],
            'objective': coefficients(objective),
            'constraints': [{'name': row, 'relation': {'L': 'le', 'G': 'ge', 'E': 'eq'}[relation],
                             'coefficients': coefficients(row), 'rhs': str(rhs.get(row, 0))}
                            for row, relation in rows.items()]}
