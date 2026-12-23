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


class Tree:
    """Bound from a tree of splits. Its leaves cover the box because the boxes are derived here.

    A leaf is proved by the interval of one row or by prices: the objective minus the priced rows
    is a function of the box. A product in it with coefficient q > 0 lies above
    `t*(l_j x_i + l_i x_j - l_i l_j) + (1 - t)*(u_j x_i + u_i x_j - u_i u_j)` and with q < 0 below
    `t*(l_j x_i + u_i x_j - u_i l_j) + (1 - t)*(u_j x_i + l_i x_j - l_i u_j)` for every share t in
    [0, 1] (McCormick). The rest separates into one parabola for each variable. All numbers are
    integers over powers of ten, so nothing is rounded except the least value of a parabola, downwards.
    """

    def __init__(self, model, evidence):
        self.model = model
        n, m = model.n, model.m
        sign = 1 if model.sense == 'min' else -1
        nodes, duals, factors = (evidence.get(k) for k in ('nodes', 'duals', 'factors'))
        if not all(isinstance(v, list) for v in (nodes, duals, factors)):
            raise ValueError('Malformed evidence')
        self.low = [None if v is None else F(math.ceil(v)) if whole else v for v, whole in zip(model.lb, model.integer)]
        self.high = [None if v is None else F(math.floor(v)) if whole else v for v, whole in zip(model.ub, model.integer)]
        rows = [({}, {}) for _ in range(m + 1)]

        def add(terms, key, value):
            terms[key] = terms.get(key, 0) + value

        for j, v in enumerate(model.c):
            if v[0]:
                add(rows[m][0], j, sign*fraction(v))
        for i, j, v in model.objective_quad:
            add(rows[m][1], (min(i, j), max(i, j)), sign*fraction(v)/2)
        for r, j, v in model.row_linear:
            add(rows[r][0], j, fraction(v))
        for r, i, j, v in model.row_quad:
            add(rows[r][1], (min(i, j), max(i, j)), fraction(v)/2)
        cost = (*rows.pop(), None, None, sign*fraction(model.constant))
        rows = [(*row, lo, hi, F(0)) for row, lo, hi in zip(rows, model.lo, model.hi)]
        for factor in factors:
            r, a, j, b = (self.index(v, k) for v, k in zip(self.items(factor, 4), (m, 2, n, 2)))
            linear, quad, lo, hi, _ = rows[r]
            side, bound = (lo, hi)[a], (self.low, self.high)[b][j]
            if any(quad.values()) or side is None or bound is None:
                raise ValueError('A bound factor needs a linear row and finite sides')
            # (row - side)*(x_j - bound), whose sign is known.
            first, second = {i: -bound*v for i, v in linear.items()}, {}
            add(first, j, -side)
            for i, v in linear.items():
                add(second, (min(i, j), max(i, j)), v)
            rows.append((first, second, *((F(0), F(0)) if lo == hi else (F(0), None) if a == b else (None, F(0))), side*bound))
        self.count = m
        self.nodes = nodes
        prices = [[(self.index(r, len(rows)), decimal(text(v))) for r, v in map(lambda e: self.items(e, 2), self.field(d, 'rows'))] for d in duals]
        shares = [[(self.index(i, n), self.index(j, n), decimal(text(v))) for i, j, v in map(lambda e: self.items(e, 3), self.field(d, 'shares'))] for d in duals]
        self.weight = [d.get('cost') for d in duals]
        if any(isinstance(w, bool) or w not in (0, 1) for w in self.weight):
            raise ValueError('The weight of the objective is 0 or 1')
        cuts = [decimal(text(self.items(e, 3)[2])) for e in nodes if isinstance(e, list) and e and e[0] == 's']
        unit = lambda values: 10**max([0, *(-v[1] for v in values)])
        self.X = max(self.common(v for v in self.low + self.high if v is not None), unit(cuts))
        self.Y = unit(v for p in prices for _, v in p)
        self.T = unit(v for p in shares for *_, v in p)
        self.A = self.common(v for row in [*rows, cost] for v in (*row[0].values(), *row[1].values(), *(s for s in row[2:] if s is not None)))
        # The least value of a parabola is rounded down to a whole number, so one unit has to be small.
        self.T *= max(1, 10**15//(self.A*self.Y*self.T*self.X*self.X))
        self.low, self.high = ([self.scaled(v, self.X) for v in part] for part in (self.low, self.high))
        self.rows = [self.whole(row) for row in rows]
        self.cost = self.whole(cost)
        self.prices = [[(r, self.scaled(fraction(v), self.Y)) for r, v in p] for p in prices]
        self.shares = []
        for p in shares:
            known = {(min(i, j), max(i, j)): self.scaled(fraction(v), self.T) for i, j, v in p}
            if any(not 0 <= v <= self.T for v in known.values()):
                raise ValueError('A share lies in [0, 1]')
            self.shares.append(known)
        self.known = {}

    @staticmethod
    def items(value, count):
        if not isinstance(value, list) or len(value) != count:
            raise ValueError('Malformed evidence')
        return value

    @staticmethod
    def field(value, name):
        if not isinstance(value, dict) or not isinstance(value.get(name), list):
            raise ValueError('Malformed evidence')
        return value[name]

    @staticmethod
    def index(value, end):
        if type(value) is not int or not 0 <= value < end:
            raise ValueError('Index out of range')
        return value

    @staticmethod
    def common(values):
        """Power of ten that makes all these decimals whole."""
        lcm = math.lcm(*{v.denominator for v in values}, 1)
        unit = 1
        while unit % lcm:
            unit *= 10
        return unit

    @staticmethod
    def scaled(value, unit):
        return None if value is None else int(value*unit)

    def whole(self, row):
        linear, quad, *rest = row
        return ([(j, int(v*self.A)) for j, v in linear.items() if v], [(k, int(v*self.A)) for k, v in quad.items() if v],
                *(self.scaled(v, self.A) for v in rest))

    @staticmethod
    def times(v, corners):
        """Range of v times something between two corners, None is infinite."""
        a, b = corners if v > 0 else corners[::-1]
        return None if a is None else v*a, None if b is None else v*b

    def product(self, i, j):
        """Range of x_i*x_j, over X*X."""
        a, b, c, d = self.low[i], self.high[i], self.low[j], self.high[j]
        if i == j:
            ends = [v*v for v in (a, b) if v is not None]
            inside = (a is None or a <= 0) and (b is None or b >= 0)
            return 0 if inside else min(ends), max(ends) if len(ends) == 2 else None
        if None not in (a, b, c, d):
            ends = a*c, a*d, b*c, b*d
            return min(ends), max(ends)
        low, high = [], []
        for x, sx in ((a, -1), (b, 1)):
            for y, sy in ((c, -1), (d, 1)):
                if x is not None and y is not None:
                    low.append(x*y)
                    high.append(x*y)
                    continue
                # The sign of an infinite corner, 0 for zero times infinity.
                s = (sx if x is None else (x > 0) - (x < 0))*(sy if y is None else (y > 0) - (y < 0))
                low.append(None if s < 0 else 0 if s == 0 else math.inf)
                high.append(None if s > 0 else 0 if s == 0 else -math.inf)
        return None if None in low else min(low), None if None in high else max(high)

    def range(self, row):
        """Range of a row over the box, over A*X*X."""
        linear, quad, _, _, constant = row
        low = high = constant*self.X*self.X
        for j, v in linear:
            a, b = self.times(v*self.X, (self.low[j], self.high[j]))
            low = None if low is None or a is None else low + a
            high = None if high is None or b is None else high + b
        for (i, j), v in quad:
            a, b = self.times(v, self.product(i, j))
            low = None if low is None or a is None else low + a
            high = None if high is None or b is None else high + b
        return low, high

    def priced(self, k):
        """Objective minus priced rows as constant, linear and quadratic part, over A*Y."""
        if k not in self.known:
            linear, quad = {}, {}
            constant = 0
            parts = [(self.cost, -self.Y*self.weight[k])] + [(self.rows[r], y) for r, y in self.prices[k]]
            for (first, second, lo, hi, shift), y in parts:
                if not y:
                    continue
                for j, v in first:
                    linear[j] = linear.get(j, 0) - y*v
                for e, v in second:
                    quad[e] = quad.get(e, 0) - y*v
                if first is self.cost[0]:
                    constant -= y*shift
                    continue
                side = lo if y > 0 else hi
                if side is None:
                    raise ValueError('A price acts on an open side')
                constant += y*(side - shift)
            if len(self.known) > 200:
                self.known.clear()
            self.known[k] = constant, linear, [(*e, v) for e, v in quad.items() if v]
        return self.known[k]

    def least(self, k):
        """Lower bound of the priced function over the box, over A*Y*T*X*X. None is minus infinity."""
        constant, linear, quad = self.priced(k)
        X, T, low, high, shares = self.X, self.T, self.low, self.high, self.shares[k]
        total = constant*T*X*X
        slope = {j: v*T*X for j, v in linear.items()}
        square = {}
        for i, j, q in quad:
            if i == j:
                square[i] = q*T
                slope.setdefault(i, 0)
                continue
            t = shares.get((i, j), T)
            for part, upper in ((t, False), (T - t, True)):
                if not part:
                    continue
                a, b = (high if upper == (q > 0) else low)[i], (high if upper else low)[j]
                if a is None or b is None:
                    return None
                v = q*part
                slope[i] = slope.get(i, 0) + v*b
                slope[j] = slope.get(j, 0) + v*a
                total -= v*a*b
        for j, c in slope.items():
            q = square.get(j, 0)
            if not c and not q:
                continue
            l, u = low[j], high[j]
            if q > 0:
                if self.model.integer[j]:
                    at = -c//(2*q*X)
                    ends = [x for x in (at*X, at*X + X) if (l is None or x >= l) and (u is None or x <= u)]
                    inside = [c*x + q*x*x for x in ends]
                else:
                    # Compared without division: l < -c/(2q) < u.
                    fits = (l is None or 2*q*l < -c) and (u is None or -c < 2*q*u)
                    inside = [-c*c//(4*q)] if fits else []
                total += min(inside + [c*x + q*x*x for x in (l, u) if x is not None])
                continue
            if l is None and (c > 0 or q < 0) or u is None and (c < 0 or q < 0):
                return None
            total += min(c*x + q*x*x for x in (l, u) if x is not None)
        return total

    def bound(self):
        """The bound in the sense of the input, None if every leaf is empty."""
        unit = self.Y*self.T
        best = None
        nodes = iter(self.nodes)
        # Actions, last first: None visits the next node, a triple sets one end of a variable.
        stack = [None]
        while stack:
            action = stack.pop()
            if action is not None:
                ends, j, v = action
                ends[j] = v
                continue
            node = next(nodes, None)
            if not isinstance(node, list) or not node:
                raise ValueError('The tree misses a leaf')
            if node[0] == 's':
                _, j, v = self.items(node, 3)
                self.index(j, self.model.n)
                v = fraction(decimal(text(v)))
                if self.model.integer[j] and v.denominator != 1:
                    raise ValueError('A split of an integer leaves a gap')
                v = int(v*self.X)
                w = v + self.X if self.model.integer[j] else v
                l, u = self.low[j], self.high[j]
                if l is not None and v < l or u is not None and w > u:
                    raise ValueError('A split lies outside the box')
                stack += [(self.low, j, l), None, (self.low, j, w), (self.high, j, u), None, (self.high, j, v)]
                continue
            _, k = self.items(node, 2)
            if node[0] == 'r' and k == -1 and type(k) is int:
                value = self.range(self.cost)[0]
                if value is not None:
                    value *= unit
            elif node[0] == 'r':
                row = self.rows[self.index(k, self.count)]
                low, high = self.range(row)
                square = self.X*self.X
                if not (low is not None and row[3] is not None and low > row[3]*square or high is not None and row[2] is not None and high < row[2]*square):
                    raise ValueError(f'Row {k + 1} does not empty its leaf')
                continue
            elif node[0] == 'd':
                value = self.least(self.index(k, len(self.prices)))
                if not self.weight[k]:
                    if value is None or value <= 0:
                        raise ValueError('The prices of a leaf do not empty it')
                    continue
            else:
                raise ValueError('Unknown kind of leaf')
            if value is None:
                raise ValueError('A leaf has no bound')
            if best is None or value < best:
                best = value
        if next(nodes, None) is not None:
            raise ValueError('The tree has too many nodes')
        if best is None:
            return None
        return (1 if self.model.sense == 'min' else -1)*F(best, self.A*unit*self.X*self.X)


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
    evidence = result.get('evidence') or {}
    if evidence.get('kind') in ('interval', 'tree'):
        kind = evidence['kind']
        bound = interval(model) if kind == 'interval' else Tree(model, evidence).bound()
        kind = None if bound is None else kind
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
