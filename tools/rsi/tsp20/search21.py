"""Symmetric TSP branch-and-cut proposals. HiGHS solves continuous LPs only.

LP values guide the search. Integer multipliers, subtour and parity cuts and
binary edge splits can be replayed without an LP solver.
"""
from heapq import heappop, heappush
from itertools import combinations
from math import inf

SCALE = 1_000_000
MAX_NODES = 127
MAX_DEPTH = 32
EPS = 1e-7


def _separate(n, support):
    """Find violated subtour inequalities by contraction and minimum cuts."""
    graph = {i: {} for i in range(n)}
    for i, j, x in support:
        graph[i][j] = graph[j][i] = x
    groups = {i: {i} for i in graph}
    full = set(graph)
    found = set()

    def check(side):
        if 1 < len(side) < n-1:
            if 2*len(side) > n or (2*len(side) == n and 0 not in side):
                side = full - side
            found.add(tuple(sorted(side)))

    unseen = full.copy()
    while unseen:
        stack = [min(unseen)]
        component = set()
        while stack:
            i = stack.pop()
            if i in unseen:
                unseen.remove(i)
                component.add(i)
                stack.extend(graph[i])
        check(component)
    if found:
        return sorted(found)

    def merge(a, b):
        groups[a].update(groups.pop(b))
        graph[a].pop(b, None)
        for j, weight in graph.pop(b).items():
            if j != a:
                del graph[j][b]
                graph[j][a] = graph[a][j] = graph[a].get(j, 0.) + weight

    # Unit edges in the degree-two LP form paths. Contract these first to
    # leave a small fractional graph. A supernode can itself violate a cut.
    heavy = [(i, j) for i, j, x in support if x >= 1-EPS]
    while heavy and len(graph) > 2:
        i, j = heavy.pop()
        if i in graph and j in graph:
            merge(i, j)
            if sum(graph[i].values()) < 2-EPS:
                check(groups[i])
            heavy.extend((i, k) for k, x in graph[i].items() if x >= 1-EPS)
    if found:
        return sorted(found)

    # Stoer-Wagner maximum-adjacency phases. Return all violated phase cuts.
    while len(graph) > 2:
        weights = dict.fromkeys(graph, 0.)
        previous = None
        while len(weights) > 1:
            i = max(weights, key=weights.get)
            del weights[i]
            for j, value in graph[i].items():
                if j in weights:
                    weights[j] += value
            previous = i
        last, value = weights.popitem()
        if value < 2-EPS:
            check(groups[last])
        merge(previous, last)
    return sorted(found)


def _odd_sets(n, support):
    """Join highly fractional edges and test parity across the resulting cuts."""
    owner = list(range(n))
    groups = [{i} for i in owner]
    full = set(owner)
    sides = set()
    for a, b, x in sorted(support, key=lambda e: abs(e[2]-.5)):
        if x >= 1-EPS:
            break
        a, b = owner[a], owner[b]
        if a != b:
            groups[a].update(groups[b])
            for j in groups[b]:
                owner[j] = a
            side = groups[a]
            if 2*len(side) > n or (2*len(side) == n and 0 not in side):
                side = full - side
            if len(side) >= 3:
                sides.add(tuple(sorted(side)))

    # Every tour crosses a cut an even number of times, so its Hamming
    # distance to an odd set F of crossing edges is at least one. Start with
    # the nearest binary vector and flip its least certain edge if necessary.
    for side in sorted(sides):
        inside = set(side)
        delta = [(i, j, x) for i, j, x in support if (i in inside) != (j in inside)]
        special = {(i, j) for i, j, x in delta if x > .5}
        loss = sum(min(x, 1-x) for _, _, x in delta)
        if delta and len(special) % 2 == 0:
            i, j, x = min(delta, key=lambda e: abs(e[2]-.5))
            special ^= {(i, j)}
            loss += abs(2*x-1)
        if len(special) >= 3 and loss < 1-EPS:
            yield side, tuple(sorted(special))


def _length(cost, tour):
    return sum(cost[tour[i-1]][j] for i, j in enumerate(tour))


def _round(cost, support):
    """Join paths in LP support order, then connect the cheapest free ends."""
    n = len(cost)
    adj = [[] for _ in cost]
    mate = list(range(n))

    def join(i, j):
        if len(adj[i]) == 2 or len(adj[j]) == 2 or mate[i] == j:
            return
        a, b = mate[i], mate[j]
        mate[a], mate[b] = b, a
        adj[i].append(j)
        adj[j].append(i)

    for i, j, _ in sorted(support, key=lambda e: (-e[2], cost[e[0]][e[1]])):
        join(i, j)
    ends = [i for i in range(n) if len(adj[i]) < 2]
    for _, i, j in sorted((cost[i][j], i, j) for i, j in combinations(ends, 2)):
        join(i, j)
    a, b = (i for i in range(n) if len(adj[i]) == 1)
    adj[a].append(b)
    adj[b].append(a)
    route = [0, adj[0][0]]
    while len(route) < n:
        a, b = adj[route[-1]]
        route.append(b if a == route[-2] else a)
    return route


def _certificate(n, dual, sets):
    # Sparse rows use x(E(S)) <= |S|-1 for subtours, and
    # x(E(S)) + x(F) <= |S| + (|F|-1)/2 for parity. Substitute
    # 2*x(E(S)) = sum_{i in S} degree(i) - x(delta(S)) to export cut prices.
    prices = [round(x*SCALE) for x in dual[:n]]
    cuts, blossoms = [], []
    for (side, special), v in zip(sets, dual[n:], strict=True):
        amount = round(-v*SCALE/2)
        if amount > 0:
            if special:
                blossoms.append([list(side), [list(e) for e in special], amount])
            else:
                cuts.append([list(side), amount])
            for i in side:
                prices[i] -= amount
    return dict(scale=SCALE, prices=prices, cuts=cuts, blossoms=blossoms, split=None)


class _Search:
    def __init__(self, cost, tour):
        import highspy
        import numpy as np

        self.n = n = len(cost)
        self.cost = cost
        self.tour = tour
        self.upper = _length(cost, tour)
        self.cuts = {}
        self.edges = list(combinations(range(n), 2))
        self.index = {e: k for k, e in enumerate(self.edges)}
        self.fixed = {}
        m = len(self.edges)
        self.remaining = min(192, 1_700_000 // m)
        self.model = h = highspy.Highs()
        for key, value in [('output_flag', False), ('threads', 1), ('parallel', 'off'),
                           ('solver', 'simplex'), ('presolve', 'off')]:
            if h.setOptionValue(key, value) != highspy.HighsStatus.kOk:
                raise ValueError('Unsupported HiGHS option')
        lp = highspy.HighsLp()
        lp.num_col_, lp.num_row_ = m, n
        lp.col_cost_ = [cost[i][j] for i, j in self.edges]
        lp.col_lower_, lp.col_upper_ = np.zeros(m), np.ones(m)
        lp.row_lower_, lp.row_upper_ = [2.]*n, [2.]*n
        lp.a_matrix_.format_ = highspy.MatrixFormat.kColwise
        lp.a_matrix_.start_ = np.arange(0, 2*m+1, 2)
        lp.a_matrix_.index_ = np.array(self.edges, dtype=np.int32).ravel()
        lp.a_matrix_.value_ = np.ones(2*m)
        if h.passModel(lp) != highspy.HighsStatus.kOk:
            raise ValueError('Invalid TSP relaxation')

    def _add(self, sides):
        """Cuts are globally valid and retained for later nodes."""
        import highspy
        import numpy as np

        count = 0
        for side, special in sides:
            if (side, special) not in self.cuts and len(self.cuts) < 3*self.n:
                ids = [self.index[e] for e in combinations(side, 2)]
                ids.extend(self.index[e] for e in special)
                upper = len(side) + (len(special)-1)//2 if special else len(side)-1
                status = self.model.addRow(-inf, upper, len(ids), ids, np.ones(len(ids)))
                if status != highspy.HighsStatus.kOk:
                    raise ValueError('Failed to insert cut')
                self.cuts[side, special] = None
                count += 1
        return count

    def solve(self, fixed):
        import highspy

        h = self.model
        for k in sorted(self.fixed.keys() | fixed.keys()):
            if fixed.get(k) != self.fixed.get(k):
                if h.changeColBounds(k, fixed.get(k, 0), fixed.get(k, 1)) != highspy.HighsStatus.kOk:
                    raise ValueError('Invalid branch')
        self.fixed = fixed
        while self.remaining:
            self.remaining -= 1
            if h.run() == highspy.HighsStatus.kError or h.getModelStatus() != highspy.HighsModelStatus.kOptimal:
                return None
            sol = h.getSolution()
            value = h.getObjectiveValue()
            edge = None
            # A cheaper integral tour costs at most upper-1. Independent
            # replay will compute the actual bound even at a truncated leaf.
            if value <= self.upper-1+EPS:
                support = [(*self.edges[k], x) for k, x in enumerate(sol.col_value) if x > EPS]
                if self.remaining:
                    if self._add((side, ()) for side in _separate(self.n, support)):
                        continue
                    if self._add(_odd_sets(self.n, support)):
                        continue
                candidate = _round(self.cost, support)
                length = _length(self.cost, candidate)
                if length < self.upper:
                    self.tour, self.upper = candidate, length
                branchable = [(abs(x-.5), self.index[i, j]) for i, j, x in support
                              if x < 1-EPS and self.index[i, j] not in fixed]
                if branchable:
                    edge = min(branchable)[1]
            return value, edge, _certificate(self.n, sol.row_dual, self.cuts)
        return None

    def tree(self):
        frontier = []
        nodes = 0

        def push(result, fixed):
            nonlocal nodes
            nodes += 1
            value, edge, node = result
            if edge is not None and len(fixed) < MAX_DEPTH:
                heappush(frontier, (value, nodes, node, edge, fixed))

        root = self.solve({})
        if root is None:
            return None
        push(root, {})
        while frontier and nodes+2 <= MAX_NODES and self.remaining >= 2:
            value, _, node, edge, fixed = heappop(frontier)
            if value > self.upper-1+EPS:
                break
            children = []
            for v in (0, 1):
                child = dict(fixed)
                child[edge] = v
                result = self.solve(child)
                if result is None:
                    break
                children.append((result, child))
            # Retain the parent's dual if the search could not price both sides.
            if len(children) == 2:
                node['split'] = [*self.edges[edge], *(r[2] for r, _ in children)]
                for result, child in children:
                    push(result, child)
        return root[2]


def improve(cost, tour, lower):
    """Continue from a verified incumbent, returning evidence for independent replay."""
    n = len(cost)
    if (n < 3 or any(len(row) != n for row in cost)
            or any(type(w) is not int or w != cost[j][i]
                   for i, row in enumerate(cost) for j, w in enumerate(row))
            or any(type(i) is not int for i in tour) or sorted(tour) != list(range(n))):
        raise ValueError('Expected a symmetric integer matrix and a tour')
    if lower == _length(cost, tour):
        return dict(tour=tour, proof=None)
    search = _Search(cost, tour)
    proof = search.tree()
    return dict(tour=search.tour, proof=proof)
