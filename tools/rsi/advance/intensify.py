"""Search fixed-charge networks by decomposing private inventory trajectories."""
from fractions import Fraction
from heapq import heappop, heappush
from time import monotonic

from milp.dual import solve_lp
from milp.verify import objective


def _network(p):
    """Find fixed-charge supply arcs, balance equations, and shared activation gates."""
    bits = {j for j, flag in enumerate(p['integer']) if flag}
    if not bits or any(p['lower'][j] != 0 or p['upper'][j] != 1 for j in bits):
        return
    cost = p['cost'].copy()
    private, shared, balances, quotas = {}, {}, [], []
    for lo, row, hi in p['rows']:
        if lo == hi:
            proxies = [j for j in row if cost[j] and p['lower'][j] is None]
            if len(proxies) == 1 and not lo:
                j = proxies[0]
                for k, v in row.items():
                    if j != k:
                        cost[k] -= cost[j] * v / row[j]
            else:
                balances.append((lo, row))
        elif hi == 0 and lo is None:
            gates = bits.intersection(row)
            if len(gates) != 1:
                return
            g = gates.pop()
            if row[g] >= 0:
                return
            for j in row:
                if j != g:
                    if row[j] != 1:
                        return
                    if j not in private:
                        private[j] = g
                    elif j not in shared:
                        shared[j] = g
                    else:
                        return
        elif lo is None and hi is not None:
            quotas.append((hi, row))
        else:
            return
    if not private or len(private) != len(balances) or len(set(private.values())) != len(private):
        return
    nodes = {}
    arcs = {}
    for b, row in balances:
        sources = private.keys() & row.keys()
        if len(sources) != 1:
            return
        j = sources.pop()
        if row[j] not in (1, -1) or j in nodes:
            return
        nodes[j] = b / row[j]
        for k, value in row.items():
            if k != j:
                arcs.setdefault(k, []).append((j, value / row[j]))
    edges = {}
    for k, pair in arcs.items():
        if len(pair) == 1 and pair[0][1] == -1:
            continue  # terminal stock
        if len(pair) != 2 or sorted(v for _, v in pair) != [-1, 1]:
            return
        a, b = sorted(pair, key=lambda t: t[1])
        edges[a[0], b[0]] = k
    if set(nodes) == set(private) and all(v >= 0 for v in nodes.values()):
        return nodes, edges, private, shared, quotas, cost


def _cyclic(net, end):
    """Enumerate local replenishment sets, then combine their supplier masks."""
    import numpy as np

    nodes, edges, private, shared, quotas, cost = net
    gates = sorted(set(shared.values()))
    if not (0 < len(gates) <= 16 and shared.keys() == private.keys()):
        return
    nxt = dict(edges.keys())
    if set(nxt) != set(nodes) or set(nxt.values()) != set(nodes):
        return
    limits = {}
    for hi, row in quotas:
        if any(v != 1 for v in row.values()):
            return
        jset = nodes.keys() & row.keys()
        if len(row) == 2 and len(jset) == 1:
            limits[jset.pop()] = float(hi)

    if limits.keys() != nodes.keys() or len(nodes) * 2 ** len(gates) > 10_000_000:
        return
    masks = np.arange(1 << len(gates))
    total = sum(float(cost[g]) * ((masks >> i) & 1) for i, g in enumerate(gates))
    remaining = set(nodes)
    tables = []
    while remaining:
        path = [min(remaining)]
        while nxt[path[-1]] != path[0]:
            path.append(nxt[path[-1]])
        if len(path) > 90 or monotonic() >= end:
            return
        remaining.difference_update(path)
        times = np.cumsum([0.0] + [float(nodes[j]) for j in path])
        n = len(path)
        table = sorted({shared[j] for j in path})
        if times[-1] <= 0 or len(table) > 7:
            return
        local = np.arange(1 << len(table))
        allowed = (local[:, None] >> np.array([table.index(shared[j]) for j in path])) & 1
        periods = np.r_[times, times[-1] + times[1:]]
        # Each arc i->j proposes serving demands i, ..., j-1 at i. Optimize
        # all subsets of local suppliers simultaneously, then refit quantities.
        best = np.full(len(local), np.inf)
        pattern = [None] * len(local)
        for start in range(n):
            if monotonic() >= end:
                return
            if start and times[start] > max(limits[j] for j in path):
                break
            dp = np.full((n + 1, len(local)), np.inf)
            pred = np.zeros(dp.shape, dtype=int)
            dp[0] = 0
            for i in range(n):
                k = (i + start) % n
                j = path[k]
                stop = min(
                    n + 1, np.searchsorted(periods, periods[i + start] + limits[j], 'right') - start
                )
                if stop <= i + 1:
                    continue
                fixed = np.where(allowed[:, k], dp[i] + float(cost[private[j]]), np.inf)
                charges = (periods[i + start + 1 : stop + start] - periods[i + start]) * float(
                    cost[j]
                )
                current = dp[i + 1 : stop]
                arc = fixed[None, :] + charges[:, None]
                pred[i + 1 : stop][arc < current] = i
                np.minimum(current, arc, out=current)
            for m in np.flatnonzero(dp[n] < best):
                best[m] = dp[n, m]
                pos = n
                chosen = set()
                while pos:
                    pos = pred[pos, m]
                    chosen.add(private[path[(pos + start) % n]])
                pattern[m] = chosen
        select = sum(((masks >> gates.index(g)) & 1) << i for i, g in enumerate(table))
        total += best[select]
        tables.append((select, pattern))
    for mask in np.argsort(total)[:24]:
        if not np.isfinite(total[mask]) or monotonic() >= end:
            return
        chosen = {g for i, g in enumerate(gates) if mask & (1 << i)}
        for select, pattern in tables:
            chosen.update(pattern[select[mask]])
        yield chosen


def _paths(net, end):
    """Solve independent lot-sizing paths and branch on shared setup conflicts."""
    nodes, edges, private, _, quotas, cost = net
    bins = {}
    for i, (hi, row) in enumerate(quotas):
        if hi != 1 or any(v != 1 or k in bins for k, v in row.items()):
            return
        bins.update(dict.fromkeys(row, i))
    if set(private.values()) != bins.keys() or len(bins) > 800:
        return
    adjacent = {j: set() for j in nodes}
    for j, k in edges:
        if (k, j) not in edges:
            return
        adjacent[j].add(k)
    paths = []
    unseen = set(nodes)
    while unseen:
        start = next((j for j in sorted(unseen) if len(adjacent[j]) == 1), None)
        if start is None:
            return
        path = []
        while start is not None:
            unseen.remove(start)
            path.append(start)
            available = adjacent[start] & unseen
            if len(available) > 1:
                return
            start = next(iter(available), None)
        n = len(path)
        if n > 100 or monotonic() >= end:
            return
        # Cost of meeting each demand from each possible production period.
        amounts = [float(nodes[j]) for j in path]
        serve = []
        for i, j in enumerate(path):
            row = [float(cost[j])] * n
            for t in range(i + 1, n):
                row[t] = row[t - 1] + float(cost[edges[path[t - 1], path[t]]])
            for t in range(i - 1, -1, -1):
                row[t] = row[t + 1] + float(cost[edges[path[t + 1], path[t]]])
            serve.append([x * q for x, q in zip(row, amounts)])
        arcs = []
        for i, j in enumerate(path):
            prev = [sum(min(serve[k][t], serve[i][t]) for t in range(k, i)) for k in range(i)]
            arcs.append(
                (private[j], float(cost[private[j]]), sum(serve[i][:i]), prev, sum(serve[i][i:]))
            )
        paths.append(arcs)

    def plan(arcs, blocked):
        dp, route = [], []
        for j, fee, first, prev, _ in arcs:
            v, chosen = first, ()
            for k, step in enumerate(prev):
                if dp[k] + step < v:
                    v, chosen = dp[k] + step, route[k]
            dp.append(float('inf') if j in blocked else v + fee)
            route.append(chosen + (j,))
        return min((dp[i] + arc[-1], route[i]) for i, arc in enumerate(arcs))

    initial = [plan(arcs, set()) for arcs in paths]
    queue = [(sum(v for v, _ in initial), 0, frozenset(), initial)]
    visited = set()
    while queue and len(visited) < 8000 and monotonic() < end:
        value, _, blocked, plans = heappop(queue)
        used = {}
        for i, (_, route) in enumerate(plans):
            for j in route:
                b = bins[j]
                if b in used:
                    conflict = [(i, j), used[b]]
                    break
                used[b] = i, j
            else:
                continue
            break
        else:
            yield {j for i, j in used.values()}
            return
        for i, j in conflict:
            bans = blocked | {j}
            if bans in visited:
                continue
            visited.add(bans)
            updated = plans.copy()
            updated[i] = plan(paths[i], bans)
            score = value - plans[i][0] + updated[i][0]
            if score < float('inf'):
                heappush(queue, (score, len(visited), bans, updated))


def _capacity(net, end):
    """Alternate lot-sizing shortest paths against the remaining capacity."""
    import numpy as np

    nodes, edges, private, _, quotas, cost = net
    n = len(quotas)
    if not 2 <= n <= 64 or len(nodes) % n or len(nodes) > 900:
        return
    nxt = dict(edges.keys())
    paths = []
    for start in sorted(nodes.keys() - set(nxt.values())):
        path = [start]
        while path[-1] in nxt and len(path) <= n:
            path.append(nxt[path[-1]])
        if len(path) != n:
            return
        paths.append(path)
    m = len(paths)
    if n * m != len(nodes):
        return
    limits = np.array([float(hi) for hi, _ in quotas])
    charges, usage = np.full((m, n, n + 1), np.inf), np.zeros((m, n, n + 1))
    for r, path in enumerate(paths):
        for i, j in enumerate(path):
            row = quotas[i][1]
            if j not in row or private[j] not in row:
                return
            fee = float(cost[private[j]])
            unit = float(cost[j])
            load = float(row[private[j]])
            for k in range(i, n):
                q = float(nodes[path[k]])
                fee += unit * q
                load += q * float(row[j])
                charges[r, i, k + 1], usage[r, i, k + 1] = fee, load
                if k + 1 < n:
                    unit += float(cost[edges[path[k], path[k + 1]]])
    rng = np.random.default_rng(0)
    trials = 96
    left = np.tile(limits, (trials, 1))
    plans = np.zeros((m, trials, n))
    price = np.zeros((m, trials))
    picks = np.zeros((m, trials, n), dtype=bool)
    ids = np.arange(trials)
    for step in range(12):
        penalty = (1, 3, 8, 20)[step % 4]
        for r in rng.permutation(m):
            if monotonic() >= end:
                return
            left += plans[r]
            dp = np.zeros((n + 1, trials))
            pred = np.zeros((n, trials), dtype=int)
            for i in reversed(range(n)):
                options = slice(i + 1, min(i + 10, n + 1))
                extra = np.maximum(0.0, usage[r, i, options, None] - left[:, i])
                v = charges[r, i, options, None] + dp[options] + penalty * extra
                if step % 4 == 0:
                    v += rng.random(v.shape) * 200
                k = v.argmin(axis=0)
                pred[i] = k + i + 1
                dp[i] = v[k, ids]
            plans[r].fill(0)
            picks[r].fill(False)
            price[r].fill(0)
            pos = np.zeros(trials, dtype=int)
            while (pos < n).any():
                active = ids[pos < n]
                i = pos[active]
                k = pred[i, active]
                plans[r, active, i] = usage[r, i, k]
                picks[r, active, i] = True
                price[r, active] += charges[r, i, k]
                pos[active] = k
            left -= plans[r]
        score = price.sum(axis=0) + 10 * np.maximum(-left, 0.0).sum(axis=1)
        if step % 4 == 3:
            for k in np.argsort(score)[:4]:
                yield {
                    private[path[i]]
                    for r, path in enumerate(paths)
                    for i in np.flatnonzero(picks[r, k])
                }


def improve(p, point, end):
    """Reoptimize continuous quantities and check all original rational rows."""
    if point is None or monotonic() >= end or len(p['cost']) > 2500:
        return
    end -= 0.05
    net = _network(p)
    if not net:
        return
    try:
        if net[3]:
            candidates = _cyclic(net, end)
        elif any((k, j) not in net[1] for j, k in net[1]):
            candidates = _capacity(net, end)
        else:
            candidates = _paths(net, end)
        best, value = None, objective(p, point)
        for chosen in candidates:
            if monotonic() >= end:
                break
            fixed = {j: int(j in chosen) for j, flag in enumerate(p['integer']) if flag}
            model = solve_lp(p, end, fixed)
            if model is None:
                continue
            trial = [Fraction(v).limit_denominator(10**6) for v in model.getSolution().col_value]
            try:
                score = objective(p, trial)
                if score < value:
                    value, best = score, trial
                    if net[3]:
                        break
            except ValueError:
                pass
        return best
    except (ArithmeticError, ValueError):
        return
