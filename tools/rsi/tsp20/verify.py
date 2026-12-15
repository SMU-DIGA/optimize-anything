"""Independent integer TSP checker. No solver, LP library or reference table."""
from itertools import combinations


def need(ok, message='Malformed witness'):
    if not ok:
        raise ValueError(message)


def scalar(x):
    need(type(x) is int and x.bit_length() <= 128)
    return x


def vector(values, n):
    need(type(values) is list and len(values) == n)
    return [scalar(x) for x in values]


def tour_cost(c, tour):
    n = len(c)
    need(sorted(vector(tour, n)) == list(range(n)), 'Not a Hamiltonian cycle')
    return sum(c[tour[i-1]][j] for i, j in enumerate(tour))


def assignment(c, witness):
    n = len(c)
    u, v = vector(witness['row_dual'], n), vector(witness['col_dual'], n)
    need(all(u[i]+v[j] <= w for i, row in enumerate(c)
             for j, w in enumerate(row) if i != j), 'Invalid assignment dual')
    return sum(u) + sum(v)


def one_tree(c, witness):
    """Minimize over rooted 1-trees via Kruskal, independent of the proposal's Prim."""
    n = len(c)
    need(type(witness) is dict and set(witness) == {'root', 'penalties', 'scale'})
    root, scale = scalar(witness['root']), scalar(witness['scale'])
    need(0 <= root < n and scale > 0)
    p = vector(witness['penalties'], n)
    rest = [v for v in range(n) if v != root]

    def weight(i, j):
        return scale*c[i][j] + p[i] + p[j]

    value = sum(sorted(weight(root, v) for v in rest)[:2]) - 2*sum(p)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    count = 0
    for w, i, j in sorted((weight(i, j), i, j) for i, j in combinations(rest, 2)):
        a, b = find(i), find(j)
        if a != b:
            parent[b] = a
            value += w
            count += 1
            if count == n-2:
                break
    need(count == n-2, 'Disconnected graph')
    return -(-value // scale)


def branching(c, proof):
    """Recompute a lower bound from each subdomain, even on unfinished trees."""
    n = len(c)
    count = 0

    def visit(node, fixed):
        nonlocal count
        count += 1
        need(count <= 127 and len(fixed) <= 32, 'Branch tree too large')
        need(type(node) is dict and set(node) == {'scale', 'prices', 'cuts', 'blossoms', 'split'})
        scale = scalar(node['scale'])
        need(scale > 0)
        prices = vector(node['prices'], n)
        cuts, odd = node['cuts'], node['blossoms']
        need(type(cuts) is list and type(odd) is list and len(cuts)+len(odd) <= 3*n)
        value = 2*sum(prices)
        # For a cut of weight w, subtract w on crossing edges. Subtract
        # at all endpoints in S and restore twice w on edges wholly in S.
        restore = [[0]*n for _ in range(n)]
        for k, item in enumerate(cuts + odd):
            blossom = k >= len(cuts)
            need(type(item) is list and len(item) == (3 if blossom else 2))
            side, w = item[0], item[-1]
            need(type(side) is list and 0 < len(side) < n and scalar(w) >= 0)
            need(all(0 <= scalar(i) < n for i in side) and side == sorted(set(side)))
            if blossom:
                # A tour crosses every cut evenly. Flipping the bits of an odd
                # subset F gives at least one 1, hence x(delta)-2x(F) >= 1-|F|.
                special = item[1]
                need(type(special) is list and len(special) % 2 and len(special) <= n*n//4)
                members = set(side)
                prev = (-1, -1)
                for edge in special:
                    i, j = vector(edge, 2)
                    need(0 <= i < j < n and (i,j) > prev and ((i in members) != (j in members)))
                    prev = i, j
                    restore[i][j] += 2*w
                value += (1-len(special))*w
            else:
                need(2 <= len(side) <= n-2)
                value += 2*w
            if 2*len(side) > n:
                side = sorted(set(range(n)).difference(side))
            for i in side:
                prices[i] += w
            for i, j in combinations(side, 2):
                restore[i][j] += 2*w
        for i in range(n-1):
            for j in range(i+1, n):
                reduced = scale*c[i][j] - prices[i] - prices[j] + restore[i][j]
                choice = fixed.get((i, j))
                if choice == 1 or (choice is None and reduced < 0):
                    value += reduced
        lower = -(-value // scale)
        split = node['split']
        if split is None:
            return lower
        need(type(split) is list and len(split) == 4)
        i, j, left, right = split
        need(0 <= scalar(i) < scalar(j) < n and (i, j) not in fixed, 'Invalid edge split')
        a = visit(left, {**fixed, (i,j):0})
        b = visit(right, {**fixed, (i,j):1})
        return max(lower, min(a, b))

    return visit(proof, {})


def check(c, stage, witness, prior=None):
    """Return a feasible cost and the best certified lower endpoint."""
    need(type(witness) is dict and ((stage == 'base') == (prior is None)))
    cost = tour_cost(c, witness['tour'])
    if stage == 'base':
        need(set(witness) == {'tour', 'row_dual', 'col_dual'})
        lower = assignment(c, witness)
    else:
        need(stage in ('v20', 'v21'))
        key, checker = ('tree', one_tree) if stage == 'v20' else ('proof', branching)
        need(set(witness) == {'tour', key})
        lower = prior[1]
        if witness[key] is not None:
            lower = max(lower, checker(c, witness[key]))
    need(lower <= cost, 'Lower bound exceeds feasible cost')
    return cost, lower
