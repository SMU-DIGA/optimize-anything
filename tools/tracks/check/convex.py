"""Exact check of convex quadratic and linear programs in QPS and MPS form.

Rows, bounds and the objective are recomputed in integers from the decimal
text. The bound is weak duality with row prices y at some point x', which is
the solution unless the evidence names another `point`:

    f(x) >= f(x') + g'(x - x') + 1/2 sum d_j (x_j - x'_j)^2,   g = Qx' + c

for every x if Q - diag(d) is positive semidefinite. The right side minus
y'(Ax - side) is separable and is minimised exactly over the column box. Any
y gives a valid bound, so prices on the wrong side of a row are set to 0 and
the rest is rounded. A reduced cost that meets an infinite bound would make
the result minus infinity. The rows often imply a finite bound for that
column, which holds for every feasible point and is used instead. Where they
do not, a small exact change of y and x' makes these reduced costs 0.

Convexity is proved for a diagonally dominant Q and by exact elimination for
a small one. Otherwise `bound_kind` says that it is taken from the dataset.
"""
from decimal import Decimal
from fractions import Fraction as F
from functools import lru_cache
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'tools/rsi'))
from milp.model import parse, _number  # noqa: E402

TOLERANCE = F(1, 10**6)
# Above these sizes the exact bound is skipped, since it would take minutes.
MOST_TERMS = 6_000_000
MOST_ELIMINATED = 120
MOST_REPAIRED = 2000
MOST_WORK = 200_000
ROUNDS = 12


def plain(raw, fixed=False):
    """No comments and problem name. In fixed columns blanks in names are filled."""
    lines = [s.rstrip() for s in raw.split(b'\n') if s.strip() and s[:1] != b'*']
    if lines and lines[0].split()[0] == b'NAME':
        lines[0] = b'NAME'
    if fixed:
        fill = next(c for c in (b'~', b'^', b'|', b'`', b'!') if not any(c in s for s in lines))
        for k, line in enumerate(lines):
            if line[:1] == b' ':
                parts = (line[a:b].strip() for a, b in ((1, 3), (4, 12), (14, 22), (24, 36), (39, 47), (49, 61)))
                lines[k] = b' ' + b' '.join(p.replace(b' ', fill) for p in parts if p)
    return b'\n'.join(lines) + b'\n'


def _read(raw):
    head, mark, tail = raw.partition(b'\nQUADOBJ')
    model = parse(head + b'\nENDATA\n' if mark else raw)
    column = {n: j for j, n in enumerate(model['names'])}
    number, entries = lru_cache(1 << 16)(_number), {}
    for line in tail.decode('ascii').split('\n')[1:]:
        fields = line.split()
        if not fields or line[0] == '*':
            continue
        if fields[0] == 'ENDATA':
            break
        a, b, value = fields
        i, j = column[a], column[b]
        key = (i, j) if i <= j else (j, i)
        if key in entries:
            raise ValueError('Repeated quadratic entry')
        entries[key] = number(value)
    else:
        if mark:
            raise ValueError('Incomplete QPS')
    if any(model['integer']):
        raise ValueError('Integer columns are not supported')
    return model | dict(quadratic={k: v for k, v in entries.items() if v})


@lru_cache(2)
def load(raw):
    """Problem data as integers over one power of ten."""
    try:
        m = _read(plain(raw))
    except (ValueError, KeyError):
        m = _read(plain(raw, True))
    sides = [v for lo, _, hi in m['rows'] for v in (lo, hi)] + m['lower'] + m['upper']
    denominators = {v.denominator for v in sides if v is not None} | {v.denominator for v in m['cost']}
    denominators |= {v.denominator for _, row, _ in m['rows'] for v in row.values()}
    denominators |= {v.denominator for v in m['quadratic'].values()} | {m['offset'].denominator}
    digits = 0
    while any(10**digits % d for d in denominators):
        digits += 1
    scale = 10**digits

    def whole(v):
        return None if v is None else v.numerator*(scale//v.denominator)
    return dict(scale=scale, n=len(m['names']), cost=[whole(v) for v in m['cost']], offset=whole(m['offset']),
                lower=[whole(v) for v in m['lower']], upper=[whole(v) for v in m['upper']],
                rows=[(whole(lo), [(j, whole(v)) for j, v in row.items()], whole(hi)) for lo, row, hi in m['rows']],
                quadratic=[(i, j, whole(v)) for (i, j), v in m['quadratic'].items()])


def _vector(values, length, what):
    if type(values) is not list or len(values) != length:
        raise ValueError(f'{what} needs {length} numbers')
    pairs = []
    for v in values:
        if type(v) not in (int, float) or v != v or v in (float('inf'), float('-inf')):
            raise ValueError(f'{what} holds a value that is not finite')
        pairs.append(v.as_integer_ratio())
    return pairs


def _shift(pairs):
    """Integers over a common power of two."""
    bits = max((d.bit_length() - 1 for _, d in pairs), default=0)
    return [a << bits - d.bit_length() + 1 for a, d in pairs], bits


def rounded(value, up, digits=40):
    """Decimal with the given significant digits, never on the wrong side."""
    if not value:
        return Decimal(0)
    size = len(str(abs(value.numerator) >> max(0, value.denominator.bit_length() - 1))) if abs(value) >= 1 else 0
    places = max(0, digits - size)
    scaled = value*10**places
    whole = -(-scaled.numerator//scaled.denominator) if up else scaled.numerator//scaled.denominator
    return Decimal(f'{whole}e-{places}')


def semidefinite(n, entries):
    """Exact elimination without fractions (Bareiss) on the rows that Q uses."""
    used = sorted({i for i, _, _ in entries} | {j for _, j, _ in entries})
    at = {j: k for k, j in enumerate(used)}
    m = [[0]*len(used) for _ in used]
    for i, j, v in entries:
        m[at[i]][at[j]] = m[at[j]][at[i]] = v
    last = 1
    for k in range(len(used)):
        pivot, row = m[k][k], m[k]
        if pivot < 0 or (pivot == 0 and any(row[k+1:])):
            return False
        if pivot == 0:
            continue
        for i in range(k+1, len(used)):
            f, target = m[i][k], m[i]
            for j in range(i, len(used)):
                target[j] = m[j][i] = (target[j]*pivot - f*row[j])//last
        last = pivot
    return True


def curvature(p):
    """Diagonal d with Q - diag(d) positive semidefinite, and how that is known."""
    n, entries = p['n'], p['quadratic']
    diagonal, off = [0]*n, [0]*n
    for i, j, v in entries:
        if i == j:
            diagonal[i] = v
        else:
            off[i] += abs(v)
            off[j] += abs(v)
    if all(a >= b for a, b in zip(diagonal, off)):
        kind = 'linear objective' if not entries else 'convexity proved by diagonal dominance'
        return [a - b for a, b in zip(diagonal, off)], kind
    if any(a < 0 for a in diagonal):
        raise ValueError('Q is not positive semidefinite')
    rest = [e for e in entries if off[e[0]]]
    kind = 'convexity taken from the dataset'
    if len({i for i, _, _ in rest} | {j for _, j, _ in rest}) <= MOST_ELIMINATED:
        if not semidefinite(n, rest):
            raise ValueError('Q is not positive semidefinite')
        kind = 'convexity proved by exact elimination'
    return [0 if b else a for a, b in zip(diagonal, off)], kind


def implied(p, wanted):
    """Finite bounds that the rows imply for infinite ends, rounded outwards."""
    scale, lower, upper = p['scale'], list(p['lower']), list(p['upper'])
    wanted = set(wanted)
    active = [r for r in p['rows'] if any(lower[j] is None or upper[j] is None for j, _ in r[1])]
    for _ in range(ROUNDS):
        changed, later = False, []
        for row in active:
            lo, terms, hi = row
            # Least and largest activity: finite part and the columns without one.
            least = most = 0
            open_least, open_most = [], []
            for j, a in terms:
                small, large = (lower[j], upper[j]) if a > 0 else (upper[j], lower[j])
                if small is None:
                    open_least.append((j, a))
                else:
                    least += a*small
                if large is None:
                    open_most.append((j, a))
                else:
                    most += a*large
            for side, total, opened, own, other in ((hi, least, open_least, 1, open_most), (lo, most, open_most, -1, open_least)):
                if side is None or len(opened) > 1:
                    continue
                # With an open column only that one can be bounded, else all of them.
                for j, a in opened or other:
                    top = side*scale - total
                    if not opened:
                        top += a*(lower[j] if (a > 0) == (own > 0) else upper[j])
                    if (a > 0) == (own > 0):
                        if upper[j] is None:
                            upper[j] = -(-top//a) if a > 0 else -(top//-a)
                            changed = True
                            wanted.discard((j, 1))
                    elif lower[j] is None:
                        lower[j] = top//a if a > 0 else (-top)//(-a)
                        changed = True
                        wanted.discard((j, 0))
            if any(lower[j] is None or upper[j] is None for j, _ in terms):
                later.append(row)
        if not changed or not wanted:
            break
        active = later
    return lower, upper


def solve_exactly(equations, allowed, rank):
    """One rational solution of sparse equations `sum c_u v_u = b`, or None.

    Unknowns outside `allowed` stay 0. Work beyond `MOST_WORK` terms is refused.
    """
    pivots, order, work = {}, [], 0
    for terms, b in sorted(equations, key=lambda e: len(e[0])):
        terms = {u: c for u, c in terms.items() if allowed(u)}
        while True:
            u = min((u for u in terms if u in pivots), key=lambda u: pivots[u][2], default=None)
            if u is None:
                break
            row, rest, _ = pivots[u]
            c = terms.pop(u)
            b -= c*rest
            work += (len(row) + 1)*(1 + (c.numerator.bit_length() + b.denominator.bit_length())//500)
            if work > MOST_WORK:
                return None
            for v, a in row.items():
                t = terms.get(v, 0) - c*a
                if t:
                    terms[v] = t
                else:
                    terms.pop(v, None)
        if not terms:
            if b:
                return None
            continue
        largest = max(map(abs, terms.values()))
        u = min((u for u, c in terms.items() if 8*abs(c) >= largest), key=lambda u: (rank(u), u))
        c = terms.pop(u)
        pivots[u] = ({v: a/c for v, a in terms.items()}, b/c, len(order))
        order.append(u)
    values = {}
    for u in reversed(order):
        row, b, _ = pivots[u]
        values[u] = b - sum((a*values[v] for v, a in row.items() if v in values), F(0))
    return {u: v for u, v in values.items() if v}


def repair(p, d, y, r, gradient, bad, box):
    """Change of the bound after a tiny exact change of prices and point that sets
    the reduced costs in `bad` to exactly 0, or None if that fails.

    `y`, `r` and `gradient` (Qx') are functions that return fractions.
    """
    scale, rows = p['scale'], p['rows']
    if len(bad) > MOST_REPAIRED:
        return None
    columns, curves = {}, {}
    for i, (_, terms, _) in enumerate(rows):
        for j, a in terms:
            columns.setdefault(j, []).append((i, a))
    for i, j, v in p['quadratic']:
        curves.setdefault(i, []).append((j, v))
        if i != j:
            curves.setdefault(j, []).append((i, v))

    def allowed(u):
        kind, k = u
        if kind == 'x':
            return not d[k]
        return rows[k][0] == rows[k][2] or y(k) != 0

    def rank(u):
        # A tiny price of an inequality may leave its sign, so it comes last.
        kind, k = u
        if kind == 'x':
            return False, len(curves[k])
        return rows[k][0] != rows[k][2] and abs(y(k)) < F(1, 10**9), len(rows[k][1])

    def least(j, value):
        """Least value of the term of column j, None for minus infinity."""
        if d[j]:
            own, (lo, hi) = box(j, True)
            best = own - value*scale/d[j]
            best = best if lo is None else max(best, lo)
            best = best if hi is None else min(best, hi)
            return value*best + F(d[j], 2*scale)*(best - own)**2
        end = box(j, False)[0 if value > 0 else 1] if value else 0
        return None if end is None else value*end
    bad = set(bad)
    for _ in range(8):
        equations = [({('y', i): F(-a, scale) for i, a in columns.get(j, ())}
                      | {('x', k): F(v, scale) for k, v in curves.get(j, ())}, -r(j)) for j in sorted(bad)]
        change = solve_exactly(equations, allowed, rank)
        if change is None:
            return None
        moved, total = {}, F(0)
        for (kind, k), v in change.items():
            if kind == 'y':
                for j, a in rows[k][1]:
                    moved[j] = moved.get(j, 0) - v*a
                before, after = y(k), y(k) + v
                for t, sign in ((before, -1), (after, 1)):
                    side = rows[k][0 if t > 0 else 2]
                    if t and side is None:
                        return None
                    total += sign*t*F(side or 0, scale)
            else:
                total -= v*gradient(k)
                for j, a in curves[k]:
                    moved[j] = moved.get(j, 0) + v*a
                    total -= v*a*change.get(('x', j), 0)/(2*scale)
        more = set()
        for j, v in moved.items():
            before, after = least(j, r(j)), least(j, r(j) + v/scale)
            if after is None:
                more.add(j)
            else:
                total += after - (before or 0)
        if not more:
            return total
        if more <= bad or len(bad | more) > MOST_REPAIRED:
            return None
        bad |= more
    return None


def dual(p, x, bits, prices):
    """Exact lower bound, and the usual measures that forgive small errors."""
    scale, n = p['scale'], p['n']
    d, kind = curvature(p)
    # Prices matter to about 1e-30, so longer fractions only cost time.
    y = [round(F(a, b)*2**110) for a, b in prices]
    wide = max(bits, 110)
    g = [v << bits for v in p['cost']]
    bend = 0
    for i, j, v in p['quadratic']:
        g[i] += v*x[j]
        bend += v*x[i]*x[j]*(1 if i == j else 2)
        if i != j:
            g[j] += v*x[i]
    r = [v << wide - bits for v in g]
    shift = wide - 110
    sides, loose = 0, 0
    for i, (lo, terms, hi) in enumerate(p['rows']):
        t = y[i]
        side = lo if t > 0 else hi
        if t and side is None:
            loose = max(loose, abs(F(t, 2**110)))
            t = y[i] = 0
        if t:
            sides += t*side
            t <<= shift
            for j, a in terms:
                r[j] -= a*t
    # Units: r over scale 2^wide, box over scale, x over 2^bits.
    base = F(p['offset'], scale) - F(bend, 2*scale << 2*bits) + F(sides, scale << 110)
    unit = scale << wide
    open_ends = [(j, 0 if r[j] > 0 else 1) for j in range(n)
                 if r[j] and not d[j] and (p['lower'] if r[j] > 0 else p['upper'])[j] is None]
    # Common practice: such a reduced cost counts as residual, at the point itself.
    skipped = {j for j, _ in open_ends}
    residual = max([loose, *(abs(F(r[j], unit)) for j in skipped)])
    lower, upper = implied(p, open_ends) if open_ends else (p['lower'], p['upper'])
    flat, soft, saved, missing = 0, F(0), 0, []
    curved = F(0)
    for j in range(n):
        if not r[j]:
            continue
        end = (lower if r[j] > 0 else upper)[j]
        if d[j]:
            own = F(x[j], 1 << bits)
            best = own - F(r[j], d[j] << wide)
            lo, hi = p['lower'][j], p['upper'][j]
            best = best if lo is None else max(best, F(lo, scale))
            best = best if hi is None else min(best, F(hi, scale))
            curved += F(r[j], unit)*best + F(d[j], 2*scale)*(best - own)**2
            continue
        if j in skipped:
            soft += F(r[j]*x[j], unit << bits)
            if end is None:
                missing.append(j)
            else:
                saved += r[j]*end
        else:
            flat += r[j]*end
    strict = base + curved + F(flat, unit*scale)
    soft += strict
    result = dict(soft=soft, missing=0, kind=kind)

    def repaired(bad, low, high):
        def box(j, curved):
            if curved:
                return F(x[j], 1 << bits), [None if v is None else F(v, scale) for v in (p['lower'][j], p['upper'][j])]
            return [None if v is None else F(v, scale) for v in (low[j], high[j])]
        return repair(p, d, lambda i: F(y[i], 2**110), lambda j: F(r[j], unit), bad=bad, box=box,
                      gradient=lambda j: F(g[j], scale << bits) - F(p['cost'][j], scale))
    if skipped:
        # Implied bounds can be so wide that a repair without them is better.
        bounds = [(strict + F(saved, unit*scale), kind)] if not missing else []
        if missing:
            change = repaired(missing, lower, upper)
            bounds += [(strict + F(saved, unit*scale) + change, kind + ', prices repaired')] if change is not None else []
        if len(missing) < len(skipped) and (not bounds or soft - bounds[0][0] > F(1, 10**8)*(1 + abs(soft))):
            change = repaired(sorted(skipped), p['lower'], p['upper'])
            bounds += [(strict + change, kind + ', prices repaired')] if change is not None else []
        strict, result['kind'] = max(bounds, default=(None, kind), key=lambda b: b[0])
        result['missing'] = 0 if bounds else len(missing)
    norm = 1 + max((abs(F(v, scale)) for v in p['cost']), default=0)
    return result | dict(strict=strict, residual=residual/norm)


def check(raw, result):
    if result.get('solution') is None:
        return dict(objective=None, bound=None, bound_kind=None)
    p = load(raw)
    scale, n = p['scale'], p['n']
    x, bits = _shift(_vector(result.get('solution'), n, 'solution'))
    absolute = relative = F(0)

    def side(value, low, high, unit):
        """`value` over `unit * scale`, sides over `scale`."""
        nonlocal absolute, relative
        for end, away in ((low, -1), (high, 1)):
            if end is not None and (value - end*unit)*away > 0:
                out = F((value - end*unit)*away, unit*scale)
                absolute, relative = max(absolute, out), max(relative, out/max(1, abs(F(end, scale))))
    one = 1 << bits
    for j in range(n):
        side(x[j]*scale, p['lower'][j], p['upper'][j], one)
    for lo, terms, hi in p['rows']:
        value = 0
        for j, a in terms:
            value += a*x[j]
        side(value, lo, hi, one)
    if relative > TOLERANCE:
        raise ValueError(f'Violation {float(relative):.3g} exceeds the tolerance')
    square = sum(v*x[i]*x[j]*(1 if i == j else 2) for i, j, v in p['quadratic'])
    linear = sum(c*v for c, v in zip(p['cost'], x))
    objective = F(p['offset'], scale) + F(linear, scale << bits) + F(square, 2*scale << 2*bits)
    out = dict(objective=rounded(objective, True), exact_feasible=absolute == 0, violation=float(absolute),
               relative_violation=float(relative), bound=None, bound_kind='no row prices given')
    evidence = result.get('evidence') or {}
    prices = evidence.get('row_prices')
    if prices is None:
        return out
    prices = _vector(prices, len(p['rows']), 'row_prices')
    if len(p['quadratic']) + sum(len(t) for _, t, _ in p['rows']) > MOST_TERMS:
        return out | dict(bound_kind=f'skipped: more than {MOST_TERMS} entries')
    if evidence.get('point') is not None:
        x, bits = _shift(_vector(evidence['point'], n, 'point'))
    d = dual(p, x, bits, prices)
    out |= dict(dual_residual=float(d['residual']), duality_gap=float(abs(objective - d['soft'])/(1 + abs(objective))),
                bound_kind='weak duality, ' + d['kind'])
    if d['strict'] is None:
        return out | dict(bound_kind=f'minus infinity: {d["missing"]} reduced costs meet an infinite bound')
    return out | dict(bound=rounded(d['strict'], False))
