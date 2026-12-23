"""Independent checker of tours and 1-tree bounds for TSPLIB95 instances.

A solution lists the 1-based city numbers in visiting order. The evidence of a
bound is `{"scale": S, "special": v, "pi": [...]}` with integer prices in input
order. With w(i,j) = S*d(i,j) + pi_i + pi_j, a minimum 1-tree (a minimum
spanning tree without v plus the two cheapest edges at v) weighs at most
S*length + 2*sum(pi) for every tour. The checker builds that tree itself on the
complete graph. This takes quadratic time, so evidence for more than
`BOUND_LIMIT` cities is ignored and no bound is reported.
"""
from fractions import Fraction
from math import acos, ceil, cos, sqrt, trunc

BOUND_LIMIT = 2500


def read(raw):
    """(number of cities, distance function on 0-based cities, set of fixed edges)."""
    head, sections, name = {}, {}, None
    for line in raw.decode('utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        if line == 'EOF':
            break
        if line[0].isalpha():
            if ':' in line:
                key, value = line.split(':', 1)
                head[key.strip()], name = value.strip(), None
            else:
                name = line.split()[0]
                sections[name] = []
        elif name is None:
            raise ValueError('Data outside a section')
        else:
            sections[name] += line.split()
    n, kind = int(head['DIMENSION']), head['EDGE_WEIGHT_TYPE']
    if not head['TYPE'].startswith('TSP') or n < 1:
        raise ValueError('Not a symmetric TSP instance')
    fixed = set()
    ends = [int(t) for t in sections.get('FIXED_EDGES_SECTION', [])]
    if -1 in ends:
        ends = ends[:ends.index(-1)]
    if len(ends) % 2 or any(not 1 <= e <= n for e in ends):
        raise ValueError('Invalid fixed edges')
    for a, b in zip(ends[::2], ends[1::2]):
        fixed.add((min(a, b) - 1, max(a, b) - 1))
    if kind == 'EXPLICIT':
        return n, _matrix(n, head['EDGE_WEIGHT_FORMAT'], [int(t) for t in sections['EDGE_WEIGHT_SECTION']]), fixed
    data = sections['NODE_COORD_SECTION']
    if len(data) != 3*n:
        raise ValueError('Wrong number of coordinates')
    points = dict(zip((int(t) for t in data[::3]), zip(map(float, data[1::3]), map(float, data[2::3]))))
    if points.keys() != set(range(1, n + 1)):
        raise ValueError('Wrong city numbers')
    xs, ys = zip(*(points[i] for i in range(1, n + 1)))
    if kind == 'EUC_2D':
        return n, lambda i, j: int(sqrt((xs[i] - xs[j])**2 + (ys[i] - ys[j])**2) + 0.5), fixed
    if kind == 'CEIL_2D':
        return n, lambda i, j: ceil(sqrt((xs[i] - xs[j])**2 + (ys[i] - ys[j])**2)), fixed
    if kind == 'ATT':
        def att(i, j):
            r = sqrt(((xs[i] - xs[j])**2 + (ys[i] - ys[j])**2)/10.0)
            t = int(r + 0.5)
            return t + 1 if t < r else t
        return n, att, fixed
    if kind == 'GEO':
        def radian(v):
            return 3.141592*(trunc(v) + 5.0*(v - trunc(v))/3.0)/180.0
        lat, lon = [radian(v) for v in xs], [radian(v) for v in ys]

        def geo(i, j):
            if i == j:
                return 0
            q1, q2, q3 = cos(lon[i] - lon[j]), cos(lat[i] - lat[j]), cos(lat[i] + lat[j])
            return int(6378.388*acos(0.5*((1.0 + q1)*q2 - (1.0 - q1)*q3)) + 1.0)
        return n, geo, fixed
    raise ValueError('Unsupported edge weight type ' + kind)


def _matrix(n, form, w):
    if form == 'FULL_MATRIX':
        cells = [(i, j) for i in range(n) for j in range(n)]
    elif form in ('UPPER_ROW', 'LOWER_COL'):
        cells = [(i, j) for i in range(n) for j in range(i + 1, n)]
    elif form in ('UPPER_DIAG_ROW', 'LOWER_DIAG_COL'):
        cells = [(i, j) for i in range(n) for j in range(i, n)]
    elif form in ('LOWER_ROW', 'UPPER_COL'):
        cells = [(i, j) for i in range(n) for j in range(i)]
    elif form in ('LOWER_DIAG_ROW', 'UPPER_DIAG_COL'):
        cells = [(i, j) for i in range(n) for j in range(i + 1)]
    else:
        raise ValueError('Unsupported edge weight format ' + form)
    if len(cells) != len(w):
        raise ValueError('Wrong number of edge weights')
    m = [[0]*n for _ in range(n)]
    for (i, j), v in zip(cells, w):
        m[i][j] = v
        if form != 'FULL_MATRIX':
            m[j][i] = v
    if any(m[i][j] != m[j][i] for i in range(n) for j in range(i)):
        raise ValueError('The matrix is not symmetric')
    return lambda i, j: m[i][j]


def integer(v):
    if type(v) is not int:
        raise ValueError('Expected an integer')
    return v


def one_tree_bound(n, d, evidence, fixed=frozenset()):
    """Exact lower bound. Fixed edges get a discount that every feasible tour collects in full."""
    scale, special, pi = integer(evidence['scale']), integer(evidence['special']) - 1, evidence['pi']
    if scale < 1 or not 0 <= special < n or not isinstance(pi, list) or len(pi) != n:
        raise ValueError('Malformed bound evidence')
    pi = [integer(v) for v in pi]
    discount = 4*(max(map(abs, pi)) + scale*(1 + sum(abs(d(a, b)) for a, b in fixed))) if fixed else 0
    partners = {}
    for a, b in fixed:
        partners.setdefault(a, []).append(b)
        partners.setdefault(b, []).append(a)

    def row(i, others):
        base = pi[i]
        out = [scale*d(i, j) + base + pi[j] for j in others]
        for b in partners.get(i, ()):
            if b in others:
                out[others.index(b)] -= discount
        return out
    others = [i for i in range(n) if i != special]
    total = sum(sorted(row(special, others))[:2]) - 2*sum(pi) + discount*len(fixed)
    last = others.pop()
    key = row(last, others)
    while others:
        best = min(key)
        at = key.index(best)
        total += best
        last = others[at]
        others[at], key[at] = others[-1], key[-1]
        others.pop()
        key.pop()
        key = list(map(min, key, row(last, others)))
    return ceil(Fraction(total, scale))


def check(raw, result):
    n, d, fixed = read(raw)
    tour = result.get('solution')
    objective = None
    if tour is not None:
        if not isinstance(tour, list) or len(tour) != n or sorted(integer(c) for c in tour) != list(range(1, n + 1)):
            raise ValueError('The tour does not visit every city once')
        edges = [(tour[i - 1] - 1, tour[i] - 1) for i in range(n)]
        if fixed - {(min(e), max(e)) for e in edges}:
            raise ValueError('The tour misses a fixed edge')
        objective = sum(d(a, b) for a, b in edges) if n > 1 else 0
    evidence, bound = result.get('evidence'), None
    if evidence and 3 <= n <= BOUND_LIMIT:
        bound = one_tree_bound(n, d, evidence, fixed)
        if objective is not None and bound > objective:
            raise ValueError('The bound exceeds the length of the tour')
    return dict(objective=objective, bound=bound, bound_kind=None if bound is None else 'held-karp-1-tree')
