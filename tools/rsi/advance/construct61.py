"""Propose integer points for grouped demands with gated capacity rows."""
from fractions import Fraction
from itertools import product
from math import floor, lcm, prod
from random import Random
from time import monotonic

from advance.exact56 import objective
from milp.dual import solve_lp


def _pack(p, demands, bins, end, stats):
    """Round down counts from a continuous pattern LP, then fill residual bins."""
    if len(demands) > 8 or any(hi != d for d, _, hi in demands):
        return
    remaining = [int(d) for d, _, _ in demands]
    group = {j: k for k, (_, row, _) in enumerate(demands) for j in row}
    columns = {}
    shape = None
    for y, row in bins.items():
        if len(row) != len(demands) + 1 or monotonic() >= end:
            return
        items = sorted((j for j in row if j != y), key=lambda j: group.get(j, -1))
        if [group.get(j) for j in items] != list(range(len(demands))):
            return
        sizes = tuple(Fraction(row[j], -row[y]) for j in items)
        limits = tuple(min(1 // a, floor(p['upper'][j])) if p['upper'][j] is not None
                       else 1 // a for j, a in zip(items, sizes))
        if shape is not None and shape != (sizes, limits):
            return
        shape = sizes, limits
        columns[y] = items
    if min(limits) < 1 or prod(v + 1 for v in limits) > 4096:
        return
    loads = {}
    for counts in product(*(range(k + 1) for k in limits)):
        if monotonic() >= end:
            return
        load = sum(v*a for v, a in zip(counts, sizes))
        if 0 < load <= 1:
            loads[counts] = load
    n = len(loads)
    rows = [(d, {i: pat[k] for i, pat in enumerate(loads) if pat[k]}, d)
            for k, d in enumerate(remaining)]
    lp = dict(cost=[1]*n, lower=[0]*n, upper=[None]*n, offset=0, rows=rows)
    model = solve_lp(lp, end)
    if model is None:
        return
    sol = model.getSolution()
    if stats is not None:
        stats['pattern_prices'] = [str(Fraction(v).limit_denominator(10000))
                                   for v in sol.row_dual]
    used = []
    for pat, value in zip(loads, sol.col_value, strict=True):
        count = max(0, floor(value))
        if count > len(bins) - len(used):
            return
        used.extend([pat]*count)
        remaining = [d - count*a for d, a in zip(remaining, pat)]
    order = sorted(loads, key=loads.get, reverse=True)
    while any(remaining):
        if len(used) >= len(bins) or monotonic() >= end:
            return
        pat = next((t for t in order if all(a <= d for a, d in zip(t, remaining))), None)
        if pat is None:
            return
        used.append(pat)
        remaining = [d - a for d, a in zip(remaining, pat)]
    x = [0]*len(p['cost'])
    for (y, items), pat in zip(columns.items(), used):
        x[y] = 1
        for j, a in zip(items, pat):
            x[j] = a
    return x


def _place(choices, dest, load, spare, cost, rng, mode, end):
    """Assign the most constrained customer first, varying how urgency is ranked."""
    assigned = []
    while choices:
        if monotonic() >= end:
            return
        best = None
        for k, row in enumerate(choices):
            opts = [j for j in row if load[j] <= spare[dest[j]]]
            if not opts:
                return
            j = opts[0]
            regret = cost[opts[1]] - cost[j] if len(opts) > 1 else float('inf')
            key = ((regret, load[j], -len(opts)), (-len(opts), load[j], regret),
                   (load[j], regret, -len(opts)))[mode]
            candidate = (key, rng.random(), k, j)
            if best is None or candidate > best:
                best = candidate
        _, _, k, j = best
        choices.pop(k)
        spare[dest[j]] -= load[j]
        assigned.append(j)
    return assigned


def _assign(p, demands, bins, budget, end):
    """Open facilities by marginal service savings, then respect exact loads."""
    if (not 1 <= budget <= len(bins) or len(bins)*len(demands) > 40000
            or any(d != 1 for d, _, _ in demands)):
        return
    cost = list(map(float, p['cost']))
    clients = [sorted(row, key=cost.__getitem__) for _, row, _ in demands]
    dest, weights, scale = {}, {}, 1
    for y, row in bins.items():
        for j, a in row.items():
            if j == y:
                continue
            if j in dest:
                return
            dest[j] = y
            weights[j] = Fraction(a, -row[y])
            scale = lcm(scale, weights[j].denominator)
            if scale.bit_length() > 64:
                return
    load = {j: int(scale*w) for j, w in weights.items()}
    penalty = (1 + max(map(abs, cost))) * (1 + len(clients))
    prices = {y: [penalty]*len(clients) for y in bins}
    for k, row in enumerate(clients):
        for j in row:
            if j not in dest:
                return
            prices[dest[j]][k] = min(prices[dest[j]][k], cost[j])
    rng, best, result = Random(61), None, None
    for trial in range(12):
        chosen, nearest = set(), [penalty]*len(clients)
        for _ in range(budget):
            if monotonic() >= end:
                return result
            scores = []
            for y, offers in prices.items():
                if y not in chosen:
                    gain = sum(max(0, a-b) for a, b in zip(nearest, offers))
                    scores.append((gain*(1 + rng.random()*(0.7 if trial else 0)), y))
            _, y = max(scores)
            chosen.add(y)
            nearest = list(map(min, nearest, prices[y]))
        for mode in range(3):
            if monotonic() >= end:
                return result
            choices = [[j for j in row if dest[j] in chosen] for row in clients]
            selected = _place(choices, dest, load, dict.fromkeys(chosen, scale),
                              cost, rng, mode, end)
            if selected is None:
                continue
            active = chosen.union(selected)
            value = sum(p['cost'][j] for j in active)
            if best is None or value < best:
                best = value
                result = [int(j in active) for j in range(len(cost))]
    return result


def point(p, end, stats=None):
    """Return a point only after replay on all rows, including short gate links."""
    if (monotonic() >= end or not 0 < len(p['cost']) <= 32768 or not all(p['integer'])
            or any(v != 0 for v in p['lower']) or len(p['rows']) > 32768):
        return
    bins, groups, work = {}, [], 200_000
    for lo, row, hi in p['rows']:
        work -= len(row)
        if work < 0 or not row or monotonic() >= end:
            return
        if lo is None and hi == 0:
            gates = [j for j, a in row.items() if a < 0]
            if len(gates) != 1 or len(row) < 2 or not all(row.values()):
                return
            y = gates[0]
            if y not in bins or len(row) > len(bins[y]):
                bins[y] = row
        elif (lo is not None and lo > 0 and lo.denominator == 1
              and all(a == 1 for a in row.values())):
            groups.append((lo, row, hi))
        else:
            return
    budget, demands, seen = None, [], set(bins)
    for lo, row, hi in groups:
        if lo == hi and row.keys() == bins.keys() and budget is None:
            budget = int(lo)
        elif seen.isdisjoint(row):
            seen.update(row)
            demands.append((lo, row, hi))
        else:
            return
    if not bins or not demands:
        return
    try:
        if budget is None:
            x = _pack(p, demands, bins, end, stats)
        else:
            x = _assign(p, demands, bins, budget, end - 0.04)
        if x is not None and monotonic() < end:
            objective(p, x)
            return x if monotonic() < end else None
    except (ValueError, ArithmeticError, RuntimeError, ImportError):
        return
