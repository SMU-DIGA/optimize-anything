"""Structural lower bounds. Replay uses exact arithmetic on the original rows."""
from collections import Counter, defaultdict
from fractions import Fraction as F
from itertools import combinations
from math import lcm
from time import monotonic

from milp.verify import decode, require


def _steps(p):
    """Separate common integer loads from private binary/overflow choices.

    Rows are A_i x_i + B_i y - D_i z_i - sum(t) <= h_i. The continuous
    resources t have individual upper bounds. Overflow z costs exactly D_i,
    so summing the rows also prices a unit of each common integer load.
    """
    require(all(v == 0 for v in p['lower']), 'Expected nonnegative domains')
    cost = p['cost']
    cont = {j for j, flag in enumerate(p['integer']) if not flag}
    rows, caps = [], {}
    for _, row, hi in p['rows']:
        if len(row) == 1:
            j, a = next(iter(row.items()))
            if j in cont and a == 1 and hi is not None and hi >= 0 and hi.denominator == 1:
                caps[j] = int(hi)
        elif row:
            rows.append((row, hi))
    m = len(rows)
    require(2 <= m <= 200 and set(caps) == cont and cont and sum(caps.values()) <= 1000
            and all(cost[j] >= m for j in cont), 'Expected bounded common resources')
    degree = Counter(j for row, _ in rows for j in row)
    common = {j for j, n in degree.items() if n > 1 and j not in cont}
    reduced = {j: cost[j] for j in common}
    private, base = [], F(0)
    for row, hi in rows:
        require(hi is not None and hi.denominator == 1 and all(row.get(j) == -1 for j in cont),
                'Expected common supply and integral thresholds')
        local = [j for j in row if degree[j] == 1]
        require(len(local) == 2, 'Expected two private columns')
        z, x = sorted(local, key=row.get)
        d, a = -row[z], row[x]
        require(p['integer'][z] and p['integer'][x] and d == cost[z] and d > 0
                and a > 0 and p['upper'][x] == 1
                and d.denominator == a.denominator == 1, 'Invalid private pair')
        base += min(0, a + cost[x]) - hi
        for j in row.keys() & common:
            reduced[j] += row[j]
        private.append((x, z, int(a), int(d), int(hi)))
    require(len(degree) == len(cost) and common and min(reduced.values()) >= 0,
            'Unpriced column or negative common reduced cost')
    # If any common integer is positive the aggregated price applies.
    nonzero = base + min(reduced.values())
    # Otherwise all breakpoints are integral, so round total supply down
    # and buy the cheapest units first. Private overflow caps may be ignored.
    units = [j for j in sorted(cont, key=cost.__getitem__) for _ in range(caps[j])]
    best, paid = None, F(0)
    require(len(units) * m <= 50000, 'Step table too large')
    for t in range(len(units) + 1):
        value = paid
        for x, z, a, d, h in private:
            value += min(d * max(0, -((h+t)//d)), cost[x] + d * max(0, -((h+t-a)//d)))
        if best is None or value < best:
            best = value
        if t < len(units):
            paid += cost[units[t]]
    return p['offset'] + min(nonzero, best)


def _links(p):
    """If x is positive, x <= M*y forces its paid integer y to be at least one."""
    require(all(v == 0 for v in p['lower']) and all(c >= 0 for c in p['cost']),
            'Expected nonnegative columns and costs')
    links = {}
    for _, row, hi in p['rows']:
        if hi == 0 and len(row) == 2:
            y, x = sorted(row, key=row.get)
            if row[y] < 0 < row[x] and p['integer'][y] and p['cost'][y]:
                links[x] = y
    require(links, 'Missing positive flow indicators')
    return links


def _cuts(p, groups):
    """Re-sum original equalities and charge disjoint indicators once."""
    links = _links(p)
    require(type(groups) is list and 1 <= len(groups) <= len(links), 'Invalid cut count')
    used, work = set(), 0
    lower = p['offset']
    for group in groups:
        require(type(group) is list and 1 <= len(group) <= len(p['rows']), 'Empty or large cut')
        balance, terms, last = F(0), defaultdict(int), -1
        for token in group:
            require(type(token) is str and 0 < len(token) <= 6 and token.isdecimal()
                    and token == str(int(token)) and last < int(token) < len(p['rows']), 'Bad row ID')
            last = int(token)
            lo, row, hi = p['rows'][last]
            work += 1 + len(row)
            require(work <= 100000 and lo is not None and lo == hi, 'Invalid cut sum')
            balance += lo
            for j, a in row.items():
                terms[j] += a
        # Since the domain is nonnegative, at least one column with the
        # same sign as the residual balance must have positive value.
        active = {j for j, a in terms.items() if a * balance > 0}
        require(active and active <= links.keys(), 'No forced paid flow')
        supports = {links[j] for j in active}
        require(used.isdisjoint(supports), 'Indicator counted twice')
        used.update(supports)
        lower += min(p['cost'][j] for j in supports)
    return lower


def _grow(p, end):
    """Grow a cut backwards over all indicators consumed by earlier cuts."""
    links = _links(p)
    balance, arcs = {}, defaultdict(list)
    for i, (lo, row, hi) in enumerate(p['rows']):
        if lo is not None and lo == hi:
            require(row.keys() <= links.keys(), 'Unlinked balance row')
            balance[i] = lo
            for j, a in row.items():
                arcs[j].append((i, a))
    graph = {1: defaultdict(dict), -1: defaultdict(dict)}
    for j, entries in arcs.items():
        require(len(entries) == 2, 'Expected directed arcs')
        (u, a), (v, b) = sorted(entries, key=lambda pair: pair[1])
        require(a < 0 and a == -b, 'Unbalanced arc')
        graph[1][v][j] = u
        graph[-1][u][j] = v
    starts = [(i, 1 if v > 0 else -1) for i, v in balance.items() if v]
    used, groups = set(), []
    while monotonic() < end:
        best = None
        for i, sign in starts:
            if monotonic() >= end:
                return groups
            adj = graph[sign]
            todo, group = [i], {i}
            while todo:
                for j, other in adj[todo.pop()].items():
                    if links[j] in used and other not in group:
                        group.add(other)
                        todo.append(other)
            if sign * sum(balance[k] for k in group) <= 0:
                continue
            support = {links[j] for k in group for j, v in adj[k].items() if v not in group}
            if support and (best is None or len(support) < len(best[0])):
                best = support, group
        if best is None:
            break
        used.update(best[0])
        groups.append(list(map(str, sorted(best[1]))))
    return groups


def _bins(p):
    """Derive a partition of binary alternatives and priced overflow rows."""
    require(all(v == 0 for v in p['lower']), 'Expected nonnegative domains')
    bits = {j for j, flag in enumerate(p['integer']) if flag}
    require(bits and all(p['upper'][j] == 1 and not p['cost'][j] for j in bits),
            'Expected zero-cost binary assignments')
    item, bins, resources, used = {}, [], defaultdict(list), set()
    for lo, row, hi in p['rows']:
        if lo == 1 and row.keys() <= bits and all(a == 1 for a in row.values()):
            if hi == 1:
                require(item.keys().isdisjoint(row), 'Overlapping items')
                i = len(set(item.values()))
                item.update(dict.fromkeys(row, i))
            elif hi is None:
                bins.append(frozenset(row))
        elif hi is not None:
            aux = row.keys() - bits
            require(len(aux) == 1, 'Expected a private overflow column')
            j, = aux
            require(j not in used and row[j] == -1 and p['cost'][j] == 1
                    and all(a > 0 for k, a in row.items() if k != j), 'Bad overflow row')
            used.add(j)
            resources[frozenset(row.keys() & bits)].append((hi, row))
    n = len(set(item.values()))
    require(2 <= n <= 64 and 1 <= len(bins) <= 64 and set(item) == bits
            and len(used) + len(bits) == len(p['cost']) and len(bits) == n * len(bins)
            and set().union(*bins) == bits, 'Incomplete assignment')
    types = Counter()
    for group in bins:
        require(len(group) == len({item[j] for j in group}) == n
                and len(resources[group]) == 2, 'Expected two resources per bin')
        order = sorted(group, key=item.get)
        types[tuple((rhs, tuple(row[j] for j in order)) for rhs, row in resources[group])] += 1
    require(len(types) * n * n <= 30000, 'Pattern table too large')
    return n, types


def _patterns(n, types, tokens):
    """Each nonempty bin owes its bin price plus the assigned item prices.

    Once any two items exceed the first capacity, removing another item
    saves at least its first weight. A minimum reduced-cost pattern thus
    needs only the exceptional high-price items and at most two others.
    """
    prices = decode(tokens, n + len(types))
    require(all(len(t) <= 48 for t in tokens), 'Oversized pattern price')
    scale = 1
    for value in prices + [v for ty in types for h, w in ty for v in (h, *w)]:
        scale = lcm(scale, value.denominator)
        require(scale.bit_length() <= 128, 'Pattern denominator too large')
    q = [int(v * scale) for v in prices]
    bound = sum(q[:n])
    work = 0
    for b, (ty, count) in enumerate(types.items()):
        (u, a), (v, c) = [(int(h * scale), [int(x * scale) for x in w]) for h, w in ty]
        require(sum(sorted(a)[:2]) >= u, 'A pair can undershoot the first resource')
        heavy = [i for i in range(n) if q[i] > a[i]]
        light = [i for i in range(n) if q[i] <= a[i]]
        work += (1 << len(heavy)) * (1 + len(light)**2)
        require(work <= 500000 and len(heavy) <= 15, 'Too many exceptional patterns')
        subsets = [(0, 0, 0)]
        for i in heavy:
            subsets += [(x+a[i], y+c[i], s+q[i]) for x, y, s in subsets]
        for k in range(3):
            for group in combinations(light, k):
                x = sum(a[i] for i in group) - u
                y = sum(c[i] for i in group) - v
                z = sum(q[i] for i in group) + q[n+b]
                for dx, dy, ds in subsets[0 if group else 1:]:
                    require(max(0, x+dx) + max(0, y+dy) >= z+ds, 'Underpriced pattern')
        bound += count * q[n+b]
    return F(bound, scale)


def verify(p, evidence):
    require(type(evidence) is dict and evidence.get('kind') == 'sharpen', 'Invalid evidence')
    if evidence == dict(kind='sharpen', rule='steps'):
        return _steps(p)
    if set(evidence) == {'kind', 'rule', 'groups'} and evidence['rule'] == 'cuts':
        return _cuts(p, evidence['groups'])
    require(set(evidence) == {'kind', 'rule', 'prices'} and evidence['rule'] == 'patterns',
            'Invalid pattern evidence')
    return p['offset'] + _patterns(*_bins(p), evidence['prices'])


def _prices(n, types, end):
    from milp.dual import solve_lp
    rows = []
    for b, ty in enumerate(types):
        for k in (1, 2):
            for group in combinations(range(n), k):
                value = sum(max(0, sum(w[i] for i in group)-h) for h, w in ty)
                rows.append((None, dict.fromkeys((*group, n+b), 1), value))
    costs = [-1] * n + [-count for count in types.values()]
    model = solve_lp(dict(cost=costs, offset=0, lower=[None]*len(costs),
                          upper=[None]*len(costs), rows=rows), end)
    if model is not None:
        return [str(F(x).limit_denominator(10**6)) for x in model.getSolution().col_value]


def propose(p, point, end):
    """Try only matching structures. No property of the incumbent is assumed."""
    for rule in ('steps', 'cuts', 'patterns'):
        if monotonic() >= end:
            return
        cert = dict(kind='sharpen', rule=rule)
        try:
            if rule == 'cuts':
                cert['groups'] = _grow(p, end)
            if rule == 'patterns':
                cert['prices'] = _prices(*_bins(p), end)
            verify(p, cert)
            if monotonic() < end:
                return cert
        except (ValueError, ArithmeticError):
            continue
