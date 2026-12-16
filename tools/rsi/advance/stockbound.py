"""Exact lower bounds for fixed-charge inventory networks, independent of LP search."""
from bisect import bisect_left, bisect_right
from fractions import Fraction as F
from math import lcm
from time import monotonic

from milp.verify import require


def _check(ok):
    require(ok, 'Unsupported stock certificate or work limit exceeded')


def _network(p):
    n = len(p['cost'])
    bits = {j for j, flag in enumerate(p['integer']) if flag}
    _check(
        0 < len(bits) < n <= 1600
        and len(p['rows']) <= 2000
        and sum(len(row) for _, row, _ in p['rows']) <= 15000
    )
    _check(all(p['lower'][j] == 0 and p['upper'][j] == 1 for j in bits))
    cost = p['cost'].copy()
    private, shared, balances, quotas = {}, {}, [], []
    for lo, row, hi in p['rows']:
        if lo == hi:
            _check(lo is not None)
            free = [j for j in row if p['lower'][j] is None]
            if free:
                # Subtract a multiple of a zero equality from the objective.
                _check(len(free) == 1 and lo == 0 and row[free[0]] == 1)
                w = cost[free[0]]
                for j, a in row.items():
                    cost[j] -= a * w
            else:
                balances.append((lo, row))
        elif lo is None and hi == 0:
            gates = bits.intersection(row)
            _check(len(gates) == 1)
            g = gates.pop()
            _check(row[g] < 0)
            # Each such row implies x_j = 0 for every linked j when g = 0.
            for j in row:
                if j == g:
                    continue
                _check(row[j] > 0 and p['lower'][j] == 0)
                target = private if j not in private else shared
                _check(j not in target)
                target[j] = g
        elif lo is None and hi is not None:
            quotas.append((hi, row))
        else:
            _check(False)
    _check(all(a >= 0 and (not a or p['lower'][j] == 0) for j, a in enumerate(cost)))
    _check(
        0 < len(private) == len(balances) == len(set(private.values())) <= 512
        and set(private.values()).isdisjoint(shared.values())
    )

    demands, arcs, edges = {}, {}, {}
    for rhs, row in balances:
        sources = private.keys() & row.keys()
        _check(len(sources) == 1)
        j = sources.pop()
        _check(j not in demands and abs(row[j]) == 1)
        demands[j] = rhs * row[j]
        _check(demands[j] > 0)
        for k, a in row.items():
            if k != j:
                _check(k not in bits and p['lower'][k] == 0)
                arcs.setdefault(k, []).append((a * row[j], j))
    for k, pair in arcs.items():
        _check(len(pair) == 2)
        (a, i), (b, j) = sorted(pair)
        _check(a == -1 and b == 1 and (i, j) not in edges)
        edges[i, j] = k
    # Use a common unit for quantities and prices. Fixed charges use its square.
    scale = 1
    for value in (*cost, *demands.values(), *(hi for hi, _ in quotas)):
        scale = lcm(scale, value.denominator)
        _check(scale <= 10**6 and abs(value) <= 10**10)
    prices = [int(c * scale) * (scale if j in bits else 1) for j, c in enumerate(cost)]
    quantities = {j: int(v * scale) for j, v in demands.items()}
    return scale, prices, quantities, private, shared, edges, quotas


def _cycle(path, qty, cap, cost, private, shared, spend):
    """Return costs indexed by the subset of suppliers available on this cycle."""
    gates = sorted({shared[j] for j in path})
    n = len(path)
    _check(n <= 90 and len(gates) <= 7)
    demand = [0]
    for j in path:
        demand.append(demand[-1] + qty[j])
    total = demand[-1]
    # Removing the minimum stock from every period preserves all retained
    # balances. Starting at an empty period shows that no replenished stock
    # can then exceed the whole cycle's demand.
    cap = min(cap, total)
    # Let y_t be initial stock plus deliveries before t. For fixed setup
    # bits the relaxed polytope has y_{t+1} >= y_t (equal when closed),
    # D_{t+1} <= y_{t+1} <= D_t+cap and y_n = y_0 + total. At a vertex
    # each plateau touches a bound, including a plateau across the seam:
    # otherwise one can translate that plateau in both directions. Thus
    # all levels are endpoints up to a shift by one cycle's total.
    residues = {x % total for x in demand} | {(x + cap) % total for x in demand}
    levels = sorted(residues) + [x + total for x in sorted(residues)]
    starts = bisect_right(levels, cap - qty[path[-1]])
    steps = []
    for t, j in enumerate(path):
        a = bisect_left(levels, demand[t + 1])
        b = bisect_right(levels, demand[t] + cap)
        steps.append((1 << gates.index(shared[j]), cost[j], cost[private[j]], a, b))
    options = [None] * (1 << len(gates))
    spend(sum(b - a + 1 for _, _, _, a, b in steps) * len(options) * starts)
    for mask in range(1, len(options)):
        spend(0)
        # Collapse periods with disabled suppliers. The cumulative quantity
        # remains fixed, so the neighboring bounds intersect on that run.
        windows = []
        first = 0
        for gate, price, fee, a, b in steps:
            if mask & gate:
                windows.append([a, b, price, fee])
            elif windows:
                windows[-1][0] = a
            else:
                first = a
        if not windows or any(a >= b for a, b, _, _ in windows):
            continue
        for start in range(first, min(starts, windows[-1][1] - len(residues))):
            left = start
            dp = [0]
            for a, b, price, fee in windows:
                # y increases from k to l at price*(y_l-y_k)+fee.
                # A prefix minimum handles all k <= l at once.
                a = max(a, left)
                if a >= b:
                    dp = []
                    break
                stop = left + len(dp)
                base = dp[0] - price * levels[left]
                for k in range(left + 1, min(a, stop)):
                    v = dp[k - left] - price * levels[k]
                    if v < base:
                        base = v
                after = []
                for k in range(a, b):
                    charge = price * levels[k]
                    if k < stop:
                        prev = dp[k - left]
                        if prev - charge < base:
                            base = prev - charge
                        after.append(min(prev, base + fee + charge))
                    else:
                        after.append(base + fee + charge)
                dp, left = after, a
            target = start + len(residues) - left
            value = dp[target] if 0 <= target < len(dp) else None
            if value is not None and (options[mask] is None or value < options[mask]):
                options[mask] = value
    return gates, options


def _cycles(net, spend):
    scale, cost, qty, private, shared, edges, quotas = net
    gates = sorted(set(shared.values()))
    _check(len(gates) <= 15 and shared.keys() == qty.keys())
    nxt = dict(edges.keys())
    _check(len(edges) == len(qty) and nxt.keys() == qty.keys() and set(nxt.values()) == qty.keys())
    _check(all(cost[k] == 0 for k in edges.values()))
    # Keep only explicit stock + production capacities. Additional conflicts
    # and shared delivery limits may be dropped when proving a lower bound.
    needs = {frozenset((j, k)) for (_, j), k in edges.items()}
    limits = {
        frozenset(row): int(hi * scale)
        for hi, row in quotas
        if len(row) == 2 and all(a == 1 for a in row.values())
    }
    _check(needs <= limits.keys() and len({limits[k] for k in needs}) == 1)
    cap = limits[next(iter(needs))]
    _check(max(qty.values()) <= cap)
    unseen, totals = set(qty), {
        i: sum(cost[g] for k, g in enumerate(gates) if i & (1 << k)) for i in range(1, 1 << len(gates))
    }
    while unseen:
        j = min(unseen)
        path = []
        while j in unseen:
            unseen.remove(j)
            path.append(j)
            j = nxt[j]
        local, values = _cycle(path, qty, cap, cost, private, shared, spend)
        spend(len(totals) * len(local))
        bits = [gates.index(g) for g in local]
        updated = {}
        for mask, total in totals.items():
            cost_here = values[sum(((mask >> k) & 1) << i for i, k in enumerate(bits))]
            if cost_here is not None:
                updated[mask] = total + cost_here
        totals = updated
    _check(bool(totals))
    return min(totals.values())


def _paths(net, spend):
    _, cost, qty, private, shared, edges, quotas = net
    _check(not shared)
    bins = {}
    for i, (hi, row) in enumerate(quotas):
        _check(hi == 1 and all(v == 1 and k not in bins for k, v in row.items()))
        bins.update(dict.fromkeys(row, i))
    _check(bins.keys() == set(private.values()))
    adjacent = {j: set() for j in qty}
    for i, j in edges:
        _check((j, i) in edges)
        adjacent[i].add(j)
    unseen = set(qty)
    routes = []
    while unseen:
        j = next((i for i in sorted(unseen) if len(adjacent[i]) == 1), None)
        _check(j is not None)
        path = []
        while j is not None:
            unseen.remove(j)
            path.append(j)
            options = adjacent[j] & unseen
            _check(len(options) <= 1)
            j = next(iter(options), None)
        _check(len(path) <= 100)
        # Ignore production and inventory caps. Each demand can now use
        # the cheapest open source. Costs along a line are Monge: for two
        # sources i < j the cost difference i minus j never decreases as the
        # destination moves right. Break ties left, so each used source
        # serves a contiguous interval and pays one setup fee.
        routes.append([])
        for i, j in enumerate(path):
            delivery = [cost[j]] * len(path)
            for t in range(i + 1, len(path)):
                delivery[t] = delivery[t - 1] + cost[edges[path[t - 1], path[t]]]
            for t in range(i - 1, -1, -1):
                delivery[t] = delivery[t + 1] + cost[edges[path[t + 1], path[t]]]
            routes[-1].append(
                (private[j], cost[private[j]], [delivery[k] * qty[q] for k, q in enumerate(path)])
            )

    def relaxation(blocked):
        total, picks = 0, []
        for route in routes:
            spend(len(route) ** 2)
            # Extend a block or start a new one at the current demand.
            prev, best = {}, (0, 0)
            for t in range(len(route)):
                now = {}
                for j, fee, prices in route:
                    if j not in blocked:
                        new = (best[0] + fee, best[1] | (1 << j))
                        v, mask = min(new, prev.get(j, new))
                        now[j] = (v + prices[t], mask)
                if not now:
                    return None, []
                best = min(now.values())
                prev = now
            total += best[0]
            picks.extend(j for j, _, _ in route if best[1] & (1 << j))
        return total, picks

    return bins, relaxation


def _branch(net, spend):
    from heapq import heappush, heappop

    bins, evaluate = _paths(net, spend)
    value, picks = evaluate(set())
    tree = []
    queue = [(value, 0, picks, frozenset(), tree)]
    serial = 0
    while queue:
        value, _, picks, blocked, node = heappop(queue)
        occupied = {}
        for a in picks:
            b = occupied.get(bins[a])
            if b is not None:
                break
            occupied[bins[a]] = a
        else:
            return tree
        _check(len(blocked) < 36 and serial < 1000)
        node.extend((str(a), str(b), [], []))
        for j, child in zip((a, b), node[2:]):
            bans = blocked | {j}
            v, x = evaluate(bans)
            serial += 1
            if v is not None:
                heappush(queue, (v, serial, x, bans, child))
    _check(False)  # No finite leaf. This rule does not claim infeasibility.


def _replay(net, tree, spend):
    bins, evaluate = _paths(net, spend)
    stack = [(tree, set())]
    values = []
    visits = 0
    while stack:
        node, bans = stack.pop()
        visits += 1
        _check(visits <= 1001 and type(node) is list and len(node) in (0, 4))
        if not node:
            value, _ = evaluate(bans)
            if value is not None:
                values.append(value)
        else:
            _check(
                all(
                    type(j) is str and len(j) <= 4 and j.isascii() and j.isdigit() and str(int(j)) == j
                    for j in node[:2]
                )
            )
            a, b = map(int, node[:2])
            _check(
                a != b
                and a in bins
                and b in bins
                and bins[a] == bins[b]
                and not bans.intersection((a, b))
                and len(bans) < 36
            )
            # At least one setup is closed by the checked quota row.
            stack.extend([(node[2], bans | {a}), (node[3], bans | {b})])
    _check(bool(values))
    return min(values)


def _budget(end=None):
    work = 6000000

    def spend(n):
        nonlocal work
        work -= n
        _check(work >= 0 and (end is None or monotonic() < end))

    return spend


def propose(p, end):
    if monotonic() >= end:
        return
    try:
        net = _network(p)
        _check(monotonic() < end)
        if net[4]:
            _cycles(net, _budget(end))
            return dict(kind='stock', rule='cyclic')
        tree = _branch(net, _budget(end))
        return dict(kind='stock', rule='intervals', tree=tree)
    except ValueError:
        return


def verify(p, evidence):
    _check(type(evidence) is dict and evidence.get('kind') == 'stock')
    net = _network(p)
    if evidence == dict(kind='stock', rule='cyclic'):
        value = _cycles(net, _budget())
    else:
        _check(set(evidence) == {'kind', 'rule', 'tree'} and evidence['rule'] == 'intervals')
        value = _replay(net, evidence['tree'], _budget())
    return p['offset'] + F(value, net[0] ** 2)
