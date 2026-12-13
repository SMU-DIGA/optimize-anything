"""Exact reader for the small, whitespace-separated Netlib / MIPLIB MPS subset.

Only minimization, a single objective and single named RHS/bound vectors are
supported. Preserve empty rows, fixed columns and the original order of both.
"""
from fractions import Fraction
import re


def _number(token):
    if not re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)', token):
        raise ValueError(f'unsupported MPS number {token!r}')
    return Fraction(token)


def _complete_bounds(rows, matrix, rhs, lower, upper):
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
            raise ValueError(f'cannot derive finite upper bounds for {sorted(lower.keys() - upper.keys())}')


def load_mps(data: bytes, name: str, *, expanded_lp=False) -> dict:
    """Convert decompressed MPS bytes to an oa model, rejecting unsupported data."""
    transitions = {'': ('NAME',), 'NAME': ('ROWS',), 'ROWS': ('COLUMNS',),
                   'COLUMNS': ('RHS', 'BOUNDS', 'ENDATA'), 'RHS': ('BOUNDS', 'ENDATA'),
                   'BOUNDS': ('ENDATA',), 'ENDATA': ()}
    section, objective, integer = '', None, False
    rows, matrix, columns, rhs, lower, upper, vectors = {}, {}, {}, {}, {}, {}, {}
    for line_no, line in enumerate(data.decode('ascii').splitlines(), 1):
        if not line.strip() or line.startswith('*'):
            continue
        fields = line.split()
        key = fields[0]
        error = f'unsupported or ambiguous MPS record at line {line_no}'
        if not line[0].isspace():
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
            if len(fields) != 4 or key not in ('LO', 'UP', 'FX'):
                raise ValueError(error)
            _, vector, x, token = fields
            if x not in columns or vectors.setdefault(section, vector) != vector:
                raise ValueError(error)
            for side, bounds in [('LO', lower), ('UP', upper)]:
                if key in (side, 'FX'):
                    if x in bounds:
                        raise ValueError(error)
                    bounds[x] = _number(token)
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
            # Integer marker defaults differ across readers. Only use explicit bounds.
            if x not in upper:
                raise ValueError(f'missing explicit integer upper bound for {x}')
            kinds[x] = 'binary' if (lower[x], upper[x]) == (0, 1) else 'integer'
    _complete_bounds(rows, matrix, rhs, lower, upper)

    def coefficients(row):
        return [str(matrix[row].get(x, 0)) for x in columns]

    return {'name': name, 'sense': 'min',
            'variables': [{'name': x, 'kind': kinds[x], 'lower': str(lower[x]), 'upper': str(upper[x])}
                          for x in columns],
            'objective': coefficients(objective),
            'constraints': [{'name': row, 'relation': {'L': 'le', 'G': 'ge', 'E': 'eq'}[relation],
                             'coefficients': coefficients(row), 'rhs': str(rhs.get(row, 0))}
                            for row, relation in rows.items()]}
