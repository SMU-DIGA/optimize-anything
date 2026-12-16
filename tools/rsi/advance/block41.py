"""Optimize an integer block together with independent bounded response columns.

A neighborhood freezes all other columns. Its partial decisions are equivalent
if they induce identical activities in every unfinished row. Costs include the
optimal responses that can already be evaluated. Failure or truncation supplies
no certificate. The caller checks the complete point on the original model.
"""
from fractions import Fraction as F
from itertools import combinations
from math import ceil, floor, gcd, lcm, prod
from random import Random
from time import monotonic

from milp.verify import objective


def endpoint(lo, hi, integral, cost, restrictions):
    """Minimize cost*y over a bounded interval intersected with a*y in [l,u]."""
    for a, left, right in restrictions:
        if a == 0:
            if (left is not None and left > 0) or (right is not None and right < 0):
                return
            continue
        if a < 0:
            left, right = right, left
        if left is not None:
            lo = max(lo, F(left, a))
        if right is not None:
            hi = min(hi, F(right, a))
    if integral:
        lo, hi = ceil(lo), floor(hi)
    if lo <= hi:
        return lo if cost >= 0 else hi


def _paths(steps, lower, upper, end, stats, merge):
    """Yield (cost, path, activities) for complete prefixes inside the outer box."""
    dims = len(lower)
    size = prod(v+1 for v in upper)
    if (merge and 0 < dims <= 3 and size <= 180000 and size*len(steps) <= 6000000
            and sum(max(abs(c) for c, _ in step) for step in steps) < 2**59):
        import numpy as np

        # Origin-shifted nonnegative activities. Use exact signed int64
        # only when even a sum of absolute maxima fits below the sentinel.
        shape = tuple(v+1 for v in upper)
        inf = 2**61
        dp = np.full(shape, inf, dtype=np.int64)
        dp[(0,)*dims] = 0
        path = []
        for step in steps:
            if monotonic() >= end:
                return
            new = np.full(shape, inf, dtype=np.int64)
            which = np.zeros(shape, dtype=np.uint16)
            for t, (cost, shift) in enumerate(step):
                if any(x > u for x, u in zip(shift, upper)):
                    continue
                src = tuple(slice(0, n-x) for n, x in zip(shape, shift))
                dst = tuple(slice(x, n) for n, x in zip(shape, shift))
                trial = dp[src] + cost
                take = (dp[src] != inf) & (trial < new[dst])
                np.copyto(new[dst], trial, where=take)
                np.copyto(which[dst], t, where=take)
            path.append(which)
            dp = new
            stats['layers'] += 1
        for raw in np.argwhere(dp[tuple(slice(v, None) for v in lower)] != inf):
            if monotonic() >= end:
                return
            target = state = tuple(int(v)+l for v, l in zip(raw, lower))
            trace = []
            for step, layer in zip(reversed(steps), reversed(path)):
                t = int(layer[state])
                trace.append(t)
                state = tuple(s-a for s, a in zip(state, step[t][1]))
            yield int(dp[target]), trace[::-1], target
        return

    # Small high-dimensional blocks use sparse states. With merging off
    # retain distinct histories even at an identical activity signature.
    if len(steps) > 80:
        return
    states = [(0, (), (0,)*dims)]
    remaining = 90000
    for step in steps:
        if monotonic() >= end:
            return
        seen, expanded = {}, []
        for c, path, state in states:
            remaining -= len(step)
            if remaining < 0 or monotonic() >= end:
                return
            for t, (cost, shift) in enumerate(step):
                nxt = tuple(a+b for a, b in zip(state, shift))
                if any(a > b for a, b in zip(nxt, upper)):
                    continue
                item = (c+cost, path+(t,), nxt)
                if not merge:
                    expanded.append(item)
                elif nxt not in seen or item[0] < seen[nxt][0]:
                    seen[nxt] = item
        states = seen.values() if merge else expanded
        stats['layers'] += 1
        if len(states) > 16000:
            return
    for item in states:
        if all(a >= b for a, b in zip(item[2], lower)):
            yield item


class Graph:
    def __init__(self, p):
        self.p = p
        self.incident = [set() for _ in p['cost']]
        self.groups = []
        self.assignments = []
        self.eligible = set()
        self.protected = set()
        for j, (a, b) in enumerate(zip(p['lower'], p['upper'])):
            if a is not None and b is not None and a < b:
                self.eligible.add(j)
        for i, (lo, row, hi) in enumerate(p['rows']):
            for j in row:
                self.incident[j].add(i)
            if lo is None or lo != hi:
                continue
            core = tuple(j for j in row if p['integer'][j] and j in self.eligible)
            if not 2 <= len(core) <= 64:
                continue
            if len(core) == len(row):
                self.protected.update(core)
                if all(row[j] == lo and p['lower'][j] == 0 and p['upper'][j] == 1 for j in core):
                    self.assignments.append(core)
                    continue
            self.groups.append(core)

    def block(self, x, units, end, stats, *, responses=True, merge=True):
        """Each unit enumerates mutually exclusive assignments on disjoint columns."""
        p = self.p
        stage = {j: k for k, unit in enumerate(units) for j in unit[0]}
        if (len(stage) > 128 or len(stage) != sum(len(unit[0]) for unit in units)
                or monotonic() >= end):
            return
        touched = {i for j in stage for i in self.incident[j]}
        if len(touched) > 240 or sum(len(p['rows'][i][1]) for i in touched) > 12000:
            return
        # Select response variables sharing no row with one another. Untouched
        # rows containing a response still constrain its domain.
        neighbors = {j for i in touched for j in p['rows'][i][1]} if responses else set()
        neighbors = (neighbors & self.eligible) - self.protected - stage.keys()
        owners = {}
        for j in sorted(neighbors, key=lambda j: (p['integer'][j], len(self.incident[j]), j)):
            if len(self.incident[j]) <= 24 and self.incident[j].isdisjoint(owners):
                owners.update(dict.fromkeys(self.incident[j], j))
        relevant = touched | owners.keys()
        if len(relevant) > 400 or sum(len(p['rows'][i][1]) for i in relevant) > 16000:
            return
        # Factor rows by response. Each factor lives on a single step (pay
        # immediately) or on several steps (retain its row activities).
        factors = {}
        residual = {}
        for i in sorted(relevant):
            lo, row, hi = p['rows'][i]
            y = owners.get(i)
            frozen = sum(a*x[j] for j, a in row.items() if j not in stage and j != y)
            residual[i] = (None if lo is None else lo-frozen,
                           None if hi is None else hi-frozen)
            factors.setdefault((y, i if y is None else None), []).append(i)

        def pay(factor, activity, changes):
            (y, _), rows = factor
            constraints = []
            for i in rows:
                l, u = residual[i]
                v = activity[i]
                if y is None:
                    if (l is not None and v < l) or (u is not None and v > u):
                        return
                else:
                    constraints.append((p['rows'][i][1][y], None if l is None else l-v,
                                        None if u is None else u-v))
            if y is None:
                return 0
            value = endpoint(p['lower'][y], p['upper'][y], p['integer'][y],
                             p['cost'][y], constraints)
            if value is not None:
                changes[y] = value
                return value*p['cost'][y]

        local = [[] for _ in units]
        shared, axes = [], []
        for key, rows in factors.items():
            deps = {stage[j] for i in rows for j in p['rows'][i][1] if j in stage}
            if len(deps) == 1:
                local[deps.pop()].append((key, rows))
            else:
                shared.append((key, rows))
                axes.extend(i for i in rows if i in touched)
        if len(axes) > 48:
            return
        steps, moves, price_scale = [], [], 1
        for unit, private in zip(units, local):
            if monotonic() >= end:
                return
            options, completions = [], []
            for change in unit:
                if monotonic() >= end:
                    return
                delta = {}
                for j, value in change.items():
                    for i in self.incident[j]:
                        delta[i] = delta.get(i, 0) + p['rows'][i][1][j]*value
                cost = sum(p['cost'][j]*v for j, v in change.items())
                response = {}
                for factor in private:
                    activity = {i: delta.get(i, 0) for i in factor[1]}
                    extra = pay(factor, activity, response)
                    if extra is None:
                        break
                    cost += extra
                else:
                    price_scale = lcm(price_scale, cost.denominator)
                    if price_scale.bit_length() > 160:
                        return
                    completions.append(change | response)
                    options.append((cost, [delta.get(i, 0) for i in axes]))
            if not options:
                return
            steps.append(options)
            moves.append(completions)
        # Normalize each retained row independently. Origin shifts ensure
        # all transitions are nonnegative, including signed coefficients.
        lower, upper, bases, strides = [], [], [], []
        for k, i in enumerate(axes):
            if monotonic() >= end:
                return
            den = 1
            for step in steps:
                for _, a in step:
                    den = lcm(den, a[k].denominator)
                    if den.bit_length() > 160:
                        return
            base = width = divisor = 0
            for step in steps:
                start = min(v[k] for _, v in step)
                base += start
                for _, v in step:
                    v[k] = int((v[k]-start)*den)
                    divisor = gcd(divisor, v[k])
                width += max(v[k] for _, v in step)
            divisor = divisor or 1
            for step in steps:
                for _, v in step:
                    v[k] //= divisor
            stride = F(divisor, den)
            lo, hi = residual[i]
            if i in owners:
                j = owners[i]
                a = p['rows'][i][1][j]
                b, c = sorted((a*p['lower'][j], a*p['upper'][j]))
                lo = None if lo is None else lo-c
                hi = None if hi is None else hi-b
            left = 0 if lo is None else max(0, ceil((lo-base)/stride))
            right = width//divisor if hi is None else min(width//divisor, floor((hi-base)/stride))
            if left > right:
                return
            lower.append(left)
            upper.append(right)
            bases.append(base)
            strides.append(stride)

        layers = [[(int(c*price_scale), tuple(a)) for c, a in step] for step in steps]
        best, saved = None, None
        for cost, path, signature in _paths(layers, lower, upper, end, stats, merge):
            if monotonic() >= end:
                break
            activity = dict.fromkeys(relevant, 0)
            for i, base, stride, d in zip(axes, bases, strides, signature):
                activity[i] = base + stride*d
            total = F(cost, price_scale)
            response = {}
            for factor in shared:
                extra = pay(factor, activity, response)
                if extra is None:
                    break
                total += extra
            else:
                if best is None or total < best:
                    best = total
                    saved = (path, response)
        if saved is not None:
            path, response = saved
            for options, t in zip(moves, path):
                response.update(options[t])
            return response


def _unit(p, j):
    a, b = ceil(p['lower'][j]), floor(p['upper'][j])
    if 0 <= b-a <= 24:
        return [{j: v} for v in range(a, b+1)]


def _one(group):
    return [{j: int(j == k) for j in group} for k in group]


def exchanges(graph, x, rng, end):
    """Regroup decisions by the two capacity rows they can exchange load between.

    Each currently selected option in either row may move to the other.
    Retaining the whole assignment equation in the model enforces that a
    move is exclusive. Rows need not have equal rates or capacities.
    """
    owners = {}
    for group in graph.assignments:
        for j in group:
            owners[j] = group
    pools = {}
    for i, (lo, row, hi) in enumerate(graph.p['rows']):
        if monotonic() >= end:
            return
        if lo == hi:
            continue
        slots = {owners[j]: j for j in row if j in owners}
        if 2 <= len(slots) <= 240:
            pools[i] = slots
    if not 2 <= len(pools) <= 64:
        return
    pairs = list(combinations(pools, 2))
    rng.shuffle(pairs)
    for i, k in pairs:
        if monotonic() >= end:
            return
        a, b = pools[i], pools[k]
        units = []
        for group in a:
            if group not in b or a[group] == b[group]:
                continue
            j, t = a[group], b[group]
            if x[j]+x[t] == 1:
                units.append(_one((j, t)))
        if len(units) >= 2:
            rng.shuffle(units)
            yield units[:10]


def improve(p, point, end, *, responses=True, merge=True, attempts=240, stats=None):
    if monotonic() >= end or all(p['integer']) or not any(p['integer']):
        return
    graph = Graph(p)
    if stats is None:
        stats = {}
    stats.update(blocks=0, layers=0, changes=0)
    groups = list(dict.fromkeys(graph.groups))
    assignments = graph.assignments
    # Inequality-only decisions can change even without an assignment row.
    independent = sorted(j for j in graph.eligible - graph.protected
                         if p['integer'][j] and graph.incident[j])
    rng = Random(41)
    best = None if point is None else objective(p, point)
    answer = None

    def run(x, units, repair):
        if not all(units) or stats['blocks'] >= attempts or monotonic() >= end:
            return
        stats['blocks'] += 1
        changes = graph.block(x, units, end, stats, responses=responses, merge=merge)
        if changes is None:
            return
        delta = sum((v-x[j])*p['cost'][j] for j, v in changes.items())
        if repair or delta < 0:
            for j, v in changes.items():
                x[j] = v
            stats['changes'] += 1

    for sweep in range(4):
        if monotonic() >= end or stats['blocks'] >= attempts:
            break
        repair = point is None and answer is None
        if repair:
            x = [a if not flag or a is None else ceil(a) for a, flag in zip(p['lower'], p['integer'])]
            if None in x:
                break
        else:
            x = list(point if answer is None else answer)
        if sweep:
            rng.shuffle(groups)
            rng.shuffle(assignments)
            rng.shuffle(independent)
        for group in groups:
            if monotonic() >= end or stats['blocks'] >= attempts:
                break
            run(x, [_unit(p, j) for j in group], repair)
        if not repair and assignments:
            for units in exchanges(graph, x, rng, end):
                run(x, units, False)
                if stats['blocks'] >= attempts or monotonic() >= end:
                    break
        for k, group in enumerate(assignments):
            if monotonic() >= end or stats['blocks'] >= attempts:
                break
            units = [_one(group)]
            if sweep and len(assignments) > 1:
                units.append(_one(assignments[(k+1) % len(assignments)]))
            run(x, units, repair)
        if not groups and not assignments:
            for k in range(0, len(independent), 3):
                if monotonic() >= end or stats['blocks'] >= attempts:
                    break
                run(x, [_unit(p, j) for j in independent[k:k+3]], repair)
        try:
            value = objective(p, x)
        except ValueError:
            continue
        if best is None or value < best:
            answer, best = x, value
    return answer
