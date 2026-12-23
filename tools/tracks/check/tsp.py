"""Independent checker of tours and lower bounds for TSPLIB95 instances.

A solution lists the 1-based city numbers in visiting order. A bound comes with
one of two kinds of evidence. Cities are 1-based and prices are integers.

Prices of cuts: `{"scale": S, "sets": [[city, ...], ...], "cuts": [[k, ...], ...],
"nodes": [...]}`. A cut names one set (a subtour inequality, `x(delta(A)) >= 2`)
or a handle and then `t` teeth (a comb, `x(delta(H)) + sum x(delta(T)) >= 3t+1`).
Teeth are disjoint, `t` is odd, and each meets the handle and its complement.
Every tour satisfies these. A node is a branch or a leaf, and node 0 is the root.
A branch `[k, i, j]` says that a tour crosses the border of set `k` twice (node
`i`) or at least four times (node `j`). Both come later in the list. A leaf is
`{"pi": [...], "cuts": [[cut, price], ...], "branch": [...]}` with a price per
city of any sign, prices of cuts of at least zero and one price for each branch
above it from the root on, at least zero on the side of four. An edge is used at
most once, so within a leaf S*length is at least the right-hand sides times their
prices plus the sum of all negative reduced costs, where a fixed edge always
counts. The bound is the least one of all leaves.

1-tree: `{"scale": S, "special": v, "pi": [...]}` with prices in input order.
With w(i,j) = S*d(i,j) + pi_i + pi_j, a minimum 1-tree (a minimum spanning tree
without v plus the two cheapest edges at v) weighs at most S*length + 2*sum(pi)
for every tour. The checker builds that tree itself on the complete graph.

Both take quadratic time, so evidence for more than `BOUND_LIMIT` cities is
ignored and no bound is reported.
"""
from bisect import bisect_left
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


def cut_bound(n, d, evidence, fixed=frozenset()):
    """Exact lower bound, the least one over the leaves of the branching tree."""
    scale, nodes = integer(evidence['scale']), evidence['nodes']
    sets = [frozenset(integer(c) - 1 for c in s) for s in evidence['sets']]
    if scale < 1 or n < 3 or any(not s or len(s) != len(t) or len(s) >= n or min(s) < 0 or max(s) >= n
                                 for s, t in zip(sets, evidence['sets'])):
        raise ValueError('Malformed bound evidence')

    def chosen(k, items):
        if not 0 <= integer(k) < len(items):
            raise ValueError('Unknown number in the evidence')
        return items[k]
    cuts = []
    for cut in evidence['cuts']:
        parts = [chosen(k, sets) for k in cut]
        if len(parts) != 1:
            handle, teeth = parts[0], parts[1:]
            if len(teeth) % 2 == 0 or sum(map(len, teeth)) != len(frozenset().union(*teeth)):
                raise ValueError('The teeth of a comb must be disjoint and odd in number')
            if any(not t & handle or not t - handle for t in teeth):
                raise ValueError('A tooth must meet the handle and its complement')
        cuts.append((parts, 3*len(parts) - 2 if len(parts) > 1 else 2))
    # Row i has the later cities by distance, so that a leaf reads only the short edges.
    rows = [sorted((d(i, j), j) for j in range(i + 1, n)) for i in range(n)]
    bounds, stack, seen = [], [(0, [])], set()
    while stack:
        at, path = stack.pop()
        node = chosen(at, nodes)
        if at in seen:
            raise ValueError('A node has two parents')
        seen.add(at)
        if isinstance(node, list):
            k, two, four = node
            if min(integer(two), integer(four)) <= at:
                raise ValueError('A branch must come before its parts')
            stack += [(two, path + [(chosen(k, sets), False)]), (four, path + [(sets[k], True)])]
            continue
        pi, own = [integer(v) for v in node['pi']], node['branch']
        if len(pi) != n or len(own) != len(path):
            raise ValueError('Wrong number of prices')
        total, priced = 2*sum(pi), []
        for (s, four), y in zip(path, own):
            if four and integer(y) < 0:
                raise ValueError('Negative price')
            total += integer(y)*(4 if four else 2)
            priced.append((s, y))
        for k, y in node['cuts']:
            parts, right = chosen(k, cuts)
            if integer(y) < 0:
                raise ValueError('Negative price')
            total += y*right
            priced += [(s, y) for s in parts]
        bounds.append(ceil(Fraction(total + _reduced(n, d, scale, rows, pi, priced, fixed), scale)))
    return min(bounds)


def _reduced(n, d, scale, rows, pi, priced, fixed):
    """Sum of min(0, S*d - pi_i - pi_j - prices of the sets the edge leaves), in full for fixed edges."""
    up, masks = pi[:], [0]*n
    for k, (s, y) in enumerate(priced):
        for c in s:
            masks[c] |= 1 << k
            if y > 0:
                up[c] += y
    # An edge with both ends in a set does not leave it. Few combinations of sets occur, so they are kept.
    good = sum(1 << k for k, (_, y) in enumerate(priced) if y > 0)
    bad = sum(1 << k for k, (_, y) in enumerate(priced) if y < 0)
    known = {0: 0}

    def price(mask):
        if mask not in known:
            total, rest = 0, mask
            while rest:
                low = rest & -rest
                total += priced[low.bit_length() - 1][1]
                rest ^= low
            known[mask] = total
        return known[mask]

    def cost(i, j, length):
        a, b = masks[i], masks[j]
        return scale*length - up[i] - up[j] + 2*price(a & b & good) - price((a ^ b) & bad)
    most, total = max(up), 0
    for i, row in enumerate(rows):
        base = up[i]
        # Without the two corrections above, which only add, the cost must be negative.
        end = bisect_left(row, (-(-(base + most)//scale),))
        for length, j in row[:end]:
            if scale*length < base + up[j]:
                c = cost(i, j, length)
                if c < 0 and not (fixed and (i, j) in fixed):
                    total += c
    return total + sum(cost(i, j, d(i, j)) for i, j in fixed)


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
    evidence, bound, kind = result.get('evidence'), None, None
    if evidence and 3 <= n <= BOUND_LIMIT:
        kind = 'cutting-planes' if 'nodes' in evidence else 'held-karp-1-tree'
        bound = (cut_bound if 'nodes' in evidence else one_tree_bound)(n, d, evidence, fixed)
        if objective is not None and bound > objective:
            raise ValueError('The bound exceeds the length of the tour')
    return dict(objective=objective, bound=bound, bound_kind=kind)
