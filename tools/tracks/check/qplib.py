"""Exact check of QPLIB proposals against the original text.

Every decimal of the input and of the solution is read as an integer times a
power of ten, so row activities and the objective are exact. A row may miss a
side by at most 1e-6*max(1, |side|). Bounds and integrality allow nothing.
`exact_feasible` tells whether the rows hold without the tolerance as well.
"""
from fractions import Fraction as F
from io import BytesIO
import math

TOLERANCE = F(1, 10**6)
DIGITS = 4000


def decimal(text):
    """(integer, exponent) with value integer*10**exponent. Rejects everything that is not a finite decimal."""
    mantissa, _, power = text.replace('D', 'E').replace('d', 'E').replace('e', 'E').partition('E')
    whole, _, part = mantissa.partition('.')
    if part.strip('0'):
        part = part.rstrip('0')
        digits, exponent = whole + part, -len(part)
    else:
        digits, exponent = whole, 0
    if not digits.lstrip('+-').isascii() or not digits.lstrip('+-').isdigit() or '_' in text:
        raise ValueError(f'Not a decimal number: {text[:40]}')
    exponent += int(power) if power else 0
    if abs(exponent) > DIGITS or len(digits) > DIGITS:
        raise ValueError('Number out of range')
    value = int(digits)
    return (value, exponent) if value else (0, 0)


def fraction(pair):
    value, exponent = pair
    return F(value*10**exponent) if exponent >= 0 else F(value, 10**-exponent)


class Model:
    """Terms are kept as decimals. Quadratic entries still carry the factor 1/2 of the format.

    An entry `i j v` adds `v/2*x_i*x_j` once, on and off the diagonal. The matrix is
    not mirrored: only this reading reproduces the published objective values.
    """

    def __init__(self, raw):
        self.lines = BytesIO(raw)
        self.lines.readline()
        self.code = self.line()[0].upper()
        if len(self.code) != 3 or self.code[0] not in 'LDCQ' or self.code[1] not in 'CBMIG' or self.code[2] not in 'NBLDCQ':
            raise ValueError('Unknown problem type')
        sense = self.line()[0].lower()
        if sense not in ('minimize', 'maximize'):
            raise ValueError('Unknown sense')
        self.sense = sense[:3]
        self.n = n = int(self.line()[0])
        self.m = m = 0 if self.code[2] in 'NB' else int(self.line()[0])
        self.objective_quad = self.entries(2) if self.code[0] != 'L' else []
        self.c = self.section(n)
        self.constant = decimal(self.line()[0])
        self.row_quad = self.entries(3) if m and self.code[2] in 'DCQ' else []
        self.row_linear = self.entries(2) if m else []
        infinity = fraction(decimal(self.line()[0]))
        self.lo, self.hi = (self.sides(m, infinity), self.sides(m, infinity)) if m else ([], [])
        if self.code[1] == 'B':
            self.lb, self.ub = [F(0)]*n, [F(1)]*n
        else:
            self.lb, self.ub = self.sides(n, infinity), self.sides(n, infinity)
        self.integer = [self.code[1] != 'C']*n
        if self.code[1] in 'MG':
            kinds = [fraction(v) for v in self.section(n)]
            self.integer = [k != 0 for k in kinds]
            for j, k in enumerate(kinds):
                if k == 2:
                    self.lb[j] = F(0) if self.lb[j] is None else max(self.lb[j], F(0))
                    self.ub[j] = F(1) if self.ub[j] is None else min(self.ub[j], F(1))

    def line(self):
        for text in self.lines:
            words = text.split(b'#', 1)[0].split()
            if words:
                return [w.decode('ascii') for w in words]
        raise ValueError('Unexpected end of the file')

    def entries(self, indices):
        out = []
        limits = {2: (self.n, self.n), 3: (self.m, self.n, self.n)}[indices]
        for _ in range(int(self.line()[0])):
            words = self.line()
            key = tuple(int(w) - 1 for w in words[:indices])
            if len(words) != indices + 1 or min(key) < 0:
                raise ValueError('Malformed entry')
            out.append((*key, decimal(words[indices])))
        # Linear rows are (row, column). Their first index is checked by the caller's list.
        if indices == 3 and any(e[0] >= limits[0] or e[1] >= self.n or e[2] >= self.n for e in out):
            raise ValueError('Index out of range')
        return out

    def section(self, n):
        words = self.line()
        out = [decimal(words[0])]*n
        for _ in range(int(self.line()[0])):
            i, value = self.line()
            if not 1 <= int(i) <= n:
                raise ValueError('Index out of range')
            out[int(i) - 1] = decimal(value)
        return out

    def sides(self, n, infinity):
        """None stands for infinity. The sign does not matter because a side is only open outwards."""
        known = {}
        out = []
        for v in self.section(n):
            if v not in known:
                f = fraction(v)
                known[v] = None if abs(f) >= infinity else f
            out.append(known[v])
        return out


def exact(model, point):
    """Objective and row activities of a list of decimals, all exact."""
    used = [v[1] for v in point] + [0]
    finest = min(used)
    exponents = [0, model.constant[1]] + [v[1] for v in model.c]
    exponents += [e[-1][1] for part in (model.objective_quad, model.row_quad, model.row_linear) for e in part]
    # Two factors of the point at most, so this exponent divides every term.
    low = min(exponents) + 2*finest
    power = {}

    def scale(value, exponent):
        shift = exponent - low
        if shift not in power:
            power[shift] = 10**shift
        return value*power[shift]

    # Everything is doubled, which removes the factor 1/2.
    total = 2*scale(*model.constant)
    for (c, ce), (x, xe) in zip(model.c, point):
        if c and x:
            total += 2*scale(c*x, ce + xe)
    for i, j, (v, ve) in model.objective_quad:
        x, y = point[i], point[j]
        if x[0] and y[0]:
            total += scale(v*x[0]*y[0], ve + x[1] + y[1])
    rows = [0]*model.m
    for r, j, (v, ve) in model.row_linear:
        x, xe = point[j]
        if x:
            rows[r] += 2*scale(v*x, ve + xe)
    for r, i, j, (v, ve) in model.row_quad:
        x, y = point[i], point[j]
        if x[0] and y[0]:
            rows[r] += scale(v*x[0]*y[0], ve + x[1] + y[1])
    unit = 2*10**-low
    return F(total, unit), rows, unit


def interval(model):
    """Valid bound of the objective over the box: every variable takes its share of the product terms.

    With `q x y` split into halves, `sum x_j*(c_j + q_jj x_j/2 + share_j)` is
    bounded for each variable alone. Needs a finite box wherever a term occurs.
    """
    sign = 1 if model.sense == 'min' else -1
    low, high = [F(0)]*model.n, [F(0)]*model.n
    square = {}
    corner = {}
    for i, j, v in model.objective_quad:
        v = sign*fraction(v)/2
        if i == j:
            square[i] = square.get(i, 0) + v
            continue
        for a, b in ((i, j), (j, i)):
            if model.lb[b] is None or model.ub[b] is None:
                return None
            key = (v, model.lb[b], model.ub[b])
            if key not in corner:
                ends = v/2*key[1], v/2*key[2]
                corner[key] = min(ends), max(ends)
            low[a] += corner[key][0]
            high[a] += corner[key][1]
    total = sign*fraction(model.constant)
    for j in range(model.n):
        c, d = sign*fraction(model.c[j]), square.get(j, 0)
        a, b = low[j] + c, high[j] + c
        if not a and not b and not d:
            continue
        l, u = model.lb[j], model.ub[j]
        if l is None or u is None:
            return None
        points = [l, u]
        if d > 0 and not model.integer[j]:
            points += [p for p in (-a/(2*d), -b/(2*d), F(0)) if l < p < u]
        elif d and model.integer[j] and u - l > 1:
            # A concave or convex parabola on the integers is not needed here.
            points += [p for p in (-a/(2*d), -b/(2*d), F(0)) if l < p < u]
        elif l < 0 < u:
            points.append(F(0))
        total += min(d*p*p + min(a*p, b*p) for p in points)
    return sign*total


def text(value):
    if isinstance(value, bool):
        raise ValueError('Not a number')
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError('Not a finite number')
        return repr(value)
    if isinstance(value, (int, str)):
        return str(value)
    raise ValueError('Not a number')


def check(raw, result):
    model = Model(raw)
    if any(r >= model.m or j >= model.n for r, j, _ in model.row_linear):
        raise ValueError('Index out of range')
    if any(i >= model.n or j >= model.n for i, j, _ in model.objective_quad):
        raise ValueError('Index out of range')
    bound = kind = None
    if (result.get('evidence') or {}).get('kind') == 'interval':
        bound = interval(model)
        kind = None if bound is None else 'interval'
        claim = result.get('bound')
        if claim is not None and bound is not None:
            away = F(claim) - bound if model.sense == 'min' else bound - F(claim)
            if away > max(1, abs(bound))*TOLERANCE:
                raise ValueError('Claimed bound is stronger than its evidence')
    out = dict(objective=None, bound=bound, bound_kind=kind, exact_feasible=None, violation=None)
    solution = result.get('solution')
    if solution is None:
        return out
    if not isinstance(solution, list) or len(solution) != model.n:
        raise ValueError('The solution needs one number for every variable')
    point = [decimal(text(v)) for v in solution]
    for j, v in enumerate(point):
        l, u = model.lb[j], model.ub[j]
        f = fraction(v)
        if l is not None and f < l or u is not None and f > u:
            raise ValueError(f'Variable {j + 1} is outside its bounds')
        if model.integer[j] and f.denominator != 1:
            raise ValueError(f'Variable {j + 1} is not an integer')
    objective, rows, unit = exact(model, point)
    worst = F(0)
    holds = True
    for r, (value, lo, hi) in enumerate(zip(rows, model.lo, model.hi)):
        for side, sign in ((lo, 1), (hi, -1)):
            if side is None:
                continue
            miss = sign*(side.numerator*unit - value*side.denominator)
            if miss > 0:
                holds = False
                relative = F(miss, unit*side.denominator)/max(1, abs(side))
                if relative > TOLERANCE:
                    raise ValueError(f'Row {r + 1} is violated by {float(relative):.3g}')
                worst = max(worst, relative)
    return out | dict(objective=objective, exact_feasible=holds, violation=float(worst))
