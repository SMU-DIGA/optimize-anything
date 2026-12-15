"""Deterministic iterated 3-opt and integer Held–Karp 1-tree ascent."""
from random import Random


SCALE = 1 << 16
ROOT = 0


def _length(cost, tour):
    return sum(cost[tour[i-1]][v] for i, v in enumerate(tour))


def _one_tree(scaled, root, pi):
    """Dense Prim with one excluded vertex, then its two cheapest edges."""
    n = len(pi)
    rest = [i for i in range(n) if i != root]
    incident = sorted(rest, key=lambda i: scaled[root][i] + pi[i])[:2]
    value = sum(scaled[root][i] + pi[i] + pi[root] for i in incident) - 2*sum(pi)
    degree = [0]*n
    degree[root] = 2
    for v in incident:
        degree[v] += 1
    u = rest.pop()
    parent = [u]*n
    parent[root] = root
    # best[v] omits the common pi[v] when comparing parents of v.
    best = [w + pi[u] for w in scaled[u]]
    while rest:
        chosen = rest[0]
        edge = best[chosen] + pi[chosen]
        row, penalty = scaled[u], pi[u]
        for v in rest:
            w = row[v] + penalty
            if w < best[v]:
                best[v], parent[v] = w, u
            w = best[v] + pi[v]
            if w < edge:
                edge, chosen = w, v
        value += edge
        rest.remove(chosen)
        degree[chosen] += 1
        degree[parent[chosen]] += 1
        u = chosen
    return value, degree, parent, incident


def _cycle(parent, root, incident):
    """All degrees equal two, so removing the root leaves a single path."""
    adjacent = [[] for _ in parent]
    for v, u in enumerate(parent):
        if u != v:
            adjacent[v].append(u)
            adjacent[u].append(v)
    path = [root, incident[0]]
    while len(path) < len(parent):
        path.append(next(v for v in adjacent[path[-1]] if v != path[-2]))
    return path


def _ascent(cost, upper):
    n = len(cost)
    scaled = [[v*SCALE for v in row] for row in cost]
    pi = prev = [0]*n
    best, witness, cycle = None, None, None
    rate, stale = 2048, 0
    for _ in range(600):
        bound, degree, parent, incident = _one_tree(scaled, ROOT, pi)
        if best is None or bound > best:
            stale = 0
            best = bound
            witness = dict(root=ROOT, scale=SCALE, penalties=pi)
        grad = [d-2 for d in degree]
        norm = sum(g*g for g in grad)
        if not norm:
            cycle = _cycle(parent, ROOT, incident)
            break
        if bound > (upper-1)*SCALE:
            break
        stale += 1
        if stale >= 24:
            rate //= 2
            if rate == 0:
                break
            stale = 0
            pi = witness['penalties']
            prev = [0]*n
            continue
        # Step toward degree two with a deflected subgradient. An integral
        # grid keeps all modified edge comparisons and saved prices exact.
        step = max(1, rate*(upper*SCALE-bound)//(1024*norm))
        pi = [p + (step*(7*g+3*h) + 5)//10 for p, g, h in zip(pi, grad, prev)]
        prev = grad
    return -(-best//SCALE), witness, cycle


def _two_opt(cost, tour):
    """Scan cut edges for up to eight passes, accepting improving reversals."""
    n = len(tour)
    for _ in range(8):
        changed = False
        for i in range(n-2):
            a, b = tour[i], tour[i+1]
            ca, cb = cost[a], cost[b]
            best = ca[b]
            at = None
            for j in range(i+2, n):
                c, d = tour[j], tour[(j+1) % n]
                new = ca[c] + cb[d] - cost[c][d]
                if new < best:
                    best, at = new, j
            if at is not None:
                tour[i+1:at+1] = reversed(tour[i+1:at+1])
                changed = True
        if not changed:
            break


def _three_opt(cost, tour, near):
    """Try two orientations of A|B..C|D..E|F at every cyclic offset."""
    n = len(tour)
    route = tour + tour
    pos = [0]*n
    for i, v in enumerate(tour):
        pos[v] = i
    for i in range(n):
        a, b = route[i:i+2]
        ab = cost[a][b]
        for x in near[a]:
            j = pos[x]
            if j <= i:
                j += n
            if j <= i+1 or j >= i+n-1:
                continue
            left, right = route[j-1], route[j+1]
            # x is C for reversing both blocks, D for swapping the blocks.
            first = cost[a][x] - ab
            reverse = first - cost[x][right]
            swap = first - cost[left][x]
            for e in near[b]:
                k = pos[e]
                if k <= i:
                    k += n
                if k < j or k >= i+n:
                    continue
                f = route[k+1]
                shared = cost[b][e] - cost[e][f]
                if k > j and reverse + shared + cost[right][f] < 0:
                    return (route[i:i+1] + route[i+1:j+1][::-1] +
                            route[j+1:k+1][::-1] + route[k+1:i+n])
                if swap + shared + cost[left][f] < 0:
                    return route[i:i+1] + route[j:k+1] + route[i+1:j] + route[k+1:i+n]
    return None


def _descend(cost, tour, near):
    for _ in range(20):
        _two_opt(cost, tour)
        move = _three_opt(cost, tour, near)
        if move is None:
            break
        tour = move
    return tour


def _kick(tour, rng):
    """Double bridge, keeping the four segment orientations unchanged."""
    i, j, k, m = sorted(rng.sample(range(len(tour)), 4))
    return tour[:i] + tour[k:m] + tour[j:k] + tour[i:j] + tour[m:]


def _candidates(cost, pi):
    """Order candidate edges by their extra cost in a minimum 1-tree."""
    n = len(cost)
    scaled = [[c*SCALE for c in row] for row in cost]
    _, _, parent, incident = _one_tree(scaled, ROOT, pi)
    adjusted = [[c + pi[i] + pi[j] for j, c in enumerate(row)]
                for i, row in enumerate(scaled)]
    adj = [[] for _ in cost]
    for i, j in enumerate(parent):
        if i != j:
            adj[i].append(j)
            adj[j].append(i)
    # For each forced edge between nonroot vertices, remove the most
    # expensive edge from the cycle it creates in the tree.
    near = []
    for i, row in enumerate(adjusted):
        replace = [adjusted[ROOT][incident[-1]]]*n
        if i != ROOT:
            stack = [(v, i, row[v]) for v in adj[i]]
            while stack:
                v, prev, largest = stack.pop()
                replace[v] = largest
                for j in adj[v]:
                    if j != prev:
                        stack.append((j, v, max(largest, adjusted[v][j])))
        order = sorted((j for j in range(n) if j != i),
                       key=lambda j: (max(0, row[j] - replace[j]), row[j]))
        near.append(order[:10])
    return near, adjusted


def _exchange(route, near, adjusted):
    """Extend a path by reversing a suffix and changing its free endpoint.

    A path starts by removing one tour edge. Each extension consumes an edge
    to a nearby vertex and releases the next path edge. A positive gain on
    closing the path is also a gain at original costs, as each price occurs
    twice on both cycles.
    """
    for i, start in enumerate(route):
        end = route[i-1]
        stack = [(route[i:] + route[:i], adjusted[start][end], {start, end})]
        for _ in range(20):
            if not stack:
                break
            path, gain, used = stack.pop()
            end = path[-1]
            for v in reversed(near[end][:6]):
                remaining = gain - adjusted[end][v]
                if remaining <= 0 or v in used:
                    continue
                j = path.index(v)
                other = path[j+1]
                if other in used:
                    continue
                delta = remaining + adjusted[v][other]
                if delta > adjusted[start][other]:
                    return path[:j+1] + path[:j:-1]
                if len(used) < 12:
                    stack.append((path[:j+1]+path[:j:-1], delta, used | {v, other}))
    return None


def _intensify(cost, best, near, adjusted):
    for _ in range(12):
        move = _exchange(best, near, adjusted) or _exchange(best[::-1], near, adjusted)
        if move is None:
            break
        best = _descend(cost, move, near)
    return best


def improve(cost, tour, lower):
    """Improve a checked symmetric integral TSP tour and its assignment bound."""
    n = len(cost)
    if (n < 3 or any(len(row) != n for row in cost)
            or any(type(w) is not int or w != cost[j][i]
                   for i, row in enumerate(cost) for j, w in enumerate(row))
            or len(tour) != n or any(type(i) is not int for i in tour)
            or sorted(tour) != list(range(n))):
        raise ValueError('Expected a symmetric integer matrix and a tour')
    best, upper = list(tour), _length(cost, tour)
    if type(lower) is not int or lower > upper:
        raise ValueError('Invalid assignment bound')
    if lower == upper:
        return dict(tour=best, tree=None)
    # First use the inherited tour to give ascent a tighter step target.
    near = [sorted((j for j in range(n) if j != i), key=row.__getitem__)[:10]
            for i, row in enumerate(cost)]
    best = _descend(cost, best, near)
    upper = _length(cost, best)
    bound, proof, cycle = _ascent(cost, upper)
    if cycle is not None:
        best, upper = cycle, _length(cost, cycle)
    if upper > max(bound, lower) and n >= 4:
        near, adjusted = _candidates(cost, proof['penalties'])
        best = _intensify(cost, best, near, adjusted)
        upper = _length(cost, best)
        rng = Random(20)
        for round_ in range(48):
            if upper == max(lower, bound):
                break
            trial = _descend(cost, _kick(best, rng), near)
            value = _length(cost, trial)
            if value < upper or round_ % 6 == 0:
                trial = _intensify(cost, trial, near, adjusted)
                value = _length(cost, trial)
            if value <= upper:
                best, upper = trial, value
    return dict(tour=best, tree=proof if bound > lower else None)
