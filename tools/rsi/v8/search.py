"""Incumbent search for bounded multidimensional integer packing."""
from fractions import Fraction
from time import monotonic


def _suffix_bounds(items, weights, depth=9):
    """Best profit on a suffix ignoring all but one resource. Include zero-weight items."""
    tables = {len(items): [0]}
    for i in range(len(items)-1, max(-1, len(items)-1-depth), -1):
        j, profit, upper, _ = items[i]
        weight = weights[j]
        dp = tables[i+1].copy()
        for _ in range(upper):
            dp.extend([dp[-1]]*weight)
            for b in range(len(dp)-1, weight-1, -1):
                dp[b] = max(dp[b], dp[b-weight]+profit)
        tables[i] = dp
    return tables


def search(p, proof, *, deadline=float('inf'), limit=160_000):
    """Return a feasible selection and whether the branch search completed.

    Traverse the most expensive deviations from the root relaxation first.
    For a fixed prefix the priced remaining capacity plus all positive
    reduced profits bounds every possible completion, including ties.
    """
    n = len(p['names'])
    profits = [-int(c) for c in p['cost']]
    capacity = [int(b) for _, _, b in p['rows']]
    a = [list(map(int, row)) for _, row, _ in p['rows']]
    upper = list(map(int, p['upper']))
    incumbent = [int(Fraction(v)) for v in proof['point']]
    best = sum(v*c for v, c in zip(incumbent, profits))
    scale = 10**6
    y = [round(-scale*Fraction(v)) for v in proof['dual']]
    items = []
    for j in range(n):
        reduced = profits[j]*scale - sum(price*row[j] for price, row in zip(y, a))
        items.append((j, profits[j], upper[j], reduced))
    items.sort(key=lambda item: (-abs(item[-1]), -item[1]))
    bound = sum(price*b for price, b in zip(y, capacity)) + sum(u*max(0, r) for _, _, u, r in items)
    # Relaxing to any single resource gives a valid upper bound on every completion.
    tight = sorted(range(len(a)), key=lambda i: -y[i])[:4]
    tables = [(i, _suffix_bounds(items, a[i])) for i in tight
              if sum(a[i][j]*u for j, _, u, _ in items[-9:]) <= 5000]
    x = [0]*n

    def branch(i, room, value, estimate):
        nonlocal limit, incumbent, best
        if estimate < (best+1)*scale:
            return
        limit -= 1
        if limit < 0 or (limit % 1024 == 0 and monotonic() >= deadline):
            raise TimeoutError
        if i == n:
            if value > best:
                incumbent, best = x.copy(), value
            return
        if n-i <= 9:
            for k, lookup in tables:
                dp = lookup[i]
                if value + dp[min(room[k], len(dp)-1)] <= best:
                    return
        j, profit, u, r = items[i]
        for distance in range(u+1):
            next_bound = estimate - distance*abs(r)
            if next_bound < (best+1)*scale:
                break
            count = u-distance if r >= 0 else distance
            child = [b-count*row[j] for row, b in zip(a, room)] if count else room
            if min(child) >= 0:
                x[j] = count
                branch(i+1, child, value + count*profit, next_bound)

    try:
        branch(0, capacity, 0, bound)
    except TimeoutError:
        return incumbent, False
    return incumbent, True
