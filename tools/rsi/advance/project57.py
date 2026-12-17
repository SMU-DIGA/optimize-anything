"""Project binary equalities, then complete and check the original model.

A matching or cover solves only the chosen rows. All numerical LPs below
are continuous. No bound, exclusion or infeasibility leaves this module.
"""
from collections import Counter, defaultdict
from contextlib import suppress
from fractions import Fraction as F
from heapq import heappop, heappush
from math import ceil, floor, isfinite
from pathlib import Path
import json
import subprocess
from time import monotonic

from advance import batch55, clock
from milp import dual, primal


def structure(p):
    """Keep every binary alternative except singleton-forced zeros.
    Restrict at-most-one rows to the projection by nonnegativity.
    """
    groups, limits = [], []
    forbidden = set()
    for lo, row, hi in p['rows']:
        if len(row) == 1:
            j, a = next(iter(row.items()))
            if (lo is not None and a < lo) or (hi is not None and a > hi):
                forbidden.add(j)
        if hi != 1 or not row or not all(p['integer'][j] and p['lower'][j] == 0
                                        and p['upper'][j] == 1 and a == 1 for j, a in row.items()):
            continue
        (groups if lo == 1 else limits).append(row)
    if not groups:
        return
    columns = sorted({j for row in groups for j in row} - forbidden)
    index = {j: i for i, j in enumerate(columns)}
    conflicts = [[index[j] for j in row if j in index] for row in limits]
    request = dict(rows=[[index[j] for j in row if j not in forbidden] for row in groups],
                   conflicts=[r for r in conflicts if len(r) >= 2])
    if not all(request['rows']):
        return
    return columns, groups, request


def supported(p, end, stats):
    """Find a supported matching and split original column costs across rows.

    For each edge j in two rows, charge half of c[j] to each endpoint.
    Each vertex has to buy one incident edge, hence its minimum charge is
    a valid price even with side constraints. The ordinary checker replays
    the point and the prices independently on the full original matrix.
    """
    from advance import check, support57
    n = len(p['cost'])
    if n > support57.MAX_COLUMNS or not all(p['integer']) or monotonic() >= end:
        return
    # Retain forced zeros here. An implication with no supports deletes
    # its source from the full domain during arc propagation.
    groups = [row for lo, row, hi in p['rows'] if lo == hi == 1 and row
              and all(a == 1 for a in row.values())]
    if not groups or len(groups) == len(p['rows']) or sum(map(len, groups)) != 2*n:
        return
    columns = range(n)
    log = {}
    point = support57.propose(p, groups, columns, min(end, monotonic()+1.6), log)
    if point is None or monotonic() >= end:
        return
    charges = {id(row): str(F(min(p['cost'][j] for j in row), 2)) for row in groups}
    proof = dict(point=list(map(str, point)),
                 prices=[charges.get(id(row), '0') for _, row, _ in p['rows']])
    checked = check.report(p, proof)
    log.update(accepted=True, method='support', groups=len(groups), columns=len(columns))
    stats.update(ran=True, method='supported_matching', projection=log)
    return proof, checked


def _project(request, costs, end, stats):
    path = batch55.EXECUTABLE
    if not path or not Path(path).is_absolute():
        return
    left = min(0.35, end - monotonic())
    if left < 0.015:
        return
    message = dict(request, costs=costs, millis=int(clock.real(left) * 1000))
    proc = subprocess.run([path, '__oa_project57'], input=json.dumps(message).encode(),
                          capture_output=True, timeout=clock.real(left) + 0.12)
    if proc.returncode:
        return
    reply = json.loads(proc.stdout)
    stats.update(method=reply['method'], nodes=stats.get('nodes', 0) + reply['nodes'])
    chosen = reply['point']
    if (isinstance(chosen, list) and all(type(i) is int and 0 <= i < len(costs) for i in chosen)
            and len(set(chosen)) == len(chosen)):
        return set(chosen)


def _corner(p):
    """Tighten the box by singleton rows and pick an attainable endpoint."""
    lower, upper = p['lower'].copy(), p['upper'].copy()
    for lo, row, hi in p['rows']:
        if len(row) != 1:
            continue
        j, a = next(iter(row.items()))
        if a < 0:
            lo, hi = hi, lo
        if lo is not None:
            v = F(lo, a)
            lower[j] = v if lower[j] is None else max(lower[j], v)
        if hi is not None:
            v = F(hi, a)
            upper[j] = v if upper[j] is None else min(upper[j], v)
    # For bounded continuous time windows, spread early and late starts
    # apart to leave room for precedence constraints.
    bounded = [j for j, bit in enumerate(p['integer'])
               if not bit and lower[j] is not None and upper[j] is not None]
    if bounded:
        middle = (min(lower[j] for j in bounded) + max(lower[j] for j in bounded)) / 2
        for j in bounded:
            if lower[j] > middle:
                lower[j] = upper[j]
    return [(ceil(l) if bit else l) if l is not None else
            (floor(u) if bit else u) if u is not None else 0
            for l, u, bit in zip(lower, upper, p['integer'], strict=True)]


def _scores(p, columns, groups, x, end):
    """Marginal side-row violations from switching a column on at x.

    For a side row touching only mutually exclusive columns the change is
    additive. For other rows it is a ranking signal, never a certificate.
    """
    skip = {id(row) for row in groups}
    counts = dict.fromkeys(columns, 0)
    for i, (lo, row, hi) in enumerate(p['rows']):
        if i % 128 == 0 and monotonic() >= end:
            return
        if id(row) in skip or counts.keys().isdisjoint(row):
            continue
        total = sum(a*x[j] for j, a in row.items() if x[j])
        bad = (lo is not None and total < lo) or (hi is not None and total > hi)
        for j, a in row.items():
            if j in counts:
                after = total + a
                counts[j] += ((lo is not None and after < lo) or
                              (hi is not None and after > hi)) - bad
    peak = max(1, max(abs(p['cost'][j]) for j in columns))
    # Dominate any cost change on a cover, including negative costs.
    weight = 2 * len(groups) * 10**6 + 1
    return [counts[j] * weight + round(10**6 * float(p['cost'][j] / peak)) for j in columns]


def _pack(p, groups, columns, x, end):
    """Best fit on disjoint alternatives with a single capacity per option.

    Shared alternatives are temporarily fixed to zero. A binary capacity
    switch outside the projection may be opened when placing an item.
    """
    degree = Counter(j for row in groups for j in row)
    allowed = set(columns)
    options = [[j for j in row if degree[j] == 1 and j in allowed] for row in groups]
    if not all(options):
        return
    bins, place = {}, {}
    for i, (lo, row, hi) in enumerate(p['rows']):
        if hi is None or lo is not None:
            continue
        gates = [j for j, a in row.items() if a < 0]
        if (len(gates) > 1 or any(j in degree or not p['integer'][j] or p['lower'][j] != 0
                                  or p['upper'][j] != 1 for j in gates)
                or any(j not in degree for j, a in row.items() if a > 0)):
            continue
        gate = gates[0] if gates else None
        bins[i] = (hi - row.get(gate, 0), gate)
        for j, a in row.items():
            if a > 0 and degree[j] == 1:
                if j in place:
                    return
                place[j] = a, i
    if not bins or not all(j in place for row in options for j in row):
        return
    point = x.copy()
    used = set()
    for row in sorted(options, key=lambda r: -min(place[j][0] for j in r)):
        if monotonic() >= end:
            return
        choices = []
        for j in row:
            w, i = place[j]
            cap, gate = bins[i]
            if cap >= w:
                choices.append((i not in used, cap-w, p['cost'][j], i, j))
        if not choices:
            return
        _, remaining, _, i, j = min(choices)
        gate = bins[i][1]
        bins[i] = remaining, gate
        used.add(i)
        point[j] = 1
        if gate is not None:
            point[gate] = 1
    return point


def _flow(p, end):
    """Single-source network with binary arc switches and unit incidence.

    Project flow conservation onto a shortest-path tree. Arc lengths
    charge activation plus transport of the child's own demand. Backward
    accumulation supplies intermediate nodes. Capacities, omitted rows
    and the actual cost still need full replay.
    """
    demand, gate = {}, {}
    ends, arcs = defaultdict(list), defaultdict(list)
    for i, (lo, row, hi) in enumerate(p['rows']):
        if i % 128 == 0 and monotonic() >= end:
            return
        if (lo is not None and lo == hi and row and
                all(not p['integer'][j] and abs(a) == 1 for j, a in row.items())):
            demand[i] = lo
            for j, a in row.items():
                ends[j].append((a, i))
        elif len(row) == 2 and hi == 0:
            (z, a), (j, b) = sorted(row.items(), key=lambda item: item[1])
            if (p['integer'][z] and not p['integer'][j] and a < 0 < b
                    and p['lower'][z] == 0 and p['upper'][z] == 1):
                gate[j] = z
    sources = [i for i, v in demand.items() if v < 0]
    if len(sources) != 1 or sum(demand.values()) or not gate:
        return
    for j, pair in ends.items():
        if len(pair) != 2 or j not in gate:
            continue
        (a, i), (b, k) = sorted(pair)
        if a == -1 and b == 1:
            price = p['cost'][gate[j]] + max(1, demand[k]) * p['cost'][j]
            if price < 0:
                return
            arcs[i].append((price, k, j))
    root = sources[0]
    queue, tree = [(0, root, -1, -1)], {}
    while queue:
        d, i, parent, j = heappop(queue)
        if i in tree:
            continue
        if monotonic() >= end:
            return
        tree[i] = parent, j
        for price, k, arc in arcs[i]:
            if k not in tree:
                heappush(queue, (d+price, k, i, arc))
    if any(v > 0 and i not in tree for i, v in demand.items()):
        return
    point = [0] * len(p['cost'])
    for i, (parent, j) in reversed(tree.items()):
        if i != root and demand[i] > 0:
            point[j] = demand[i]
            point[gate[j]] = 1
            demand[parent] += demand[i]
    return point


def _fill(p, x, fixed, end):
    """Raise nonprojected coordinates to repair violated sides, exactly."""
    point = x.copy()
    for _ in range(3):
        changed = False
        for i, (lo, row, hi) in enumerate(p['rows']):
            if i % 128 == 0 and monotonic() >= end:
                return
            value = sum(a*point[j] for j, a in row.items() if point[j])
            if lo is not None and value < lo:
                gap, sign = lo-value, 1
            elif hi is not None and value > hi:
                gap, sign = value-hi, -1
            else:
                continue
            options = [j for j, a in row.items() if j not in fixed and sign*a > 0]
            for j in sorted(options, key=point.__getitem__):
                rate = sign*row[j]
                delta = F(gap, rate)
                if p['integer'][j]:
                    delta = ceil(delta)
                limit = p['upper'][j]
                if limit is not None:
                    delta = min(delta, limit-point[j])
                if delta > 0:
                    point[j] += delta
                    if max(point[j].numerator.bit_length(), point[j].denominator.bit_length()) > 2048:
                        return
                    gap -= delta*rate
                    changed = True
                    if gap <= 0:
                        break
            if gap > 0:
                return
        if not changed:
            break
    return point


def _complete(p, fixed, end, stats, offer):
    """Refit remaining variables without ever pricing the original model."""
    from advance import sparse56
    if monotonic() >= end:
        return False
    stats['refits'] = stats.get('refits', 0) + 1
    model = dual.solve_lp(p, end, fixed)
    if model is None or monotonic() >= end:
        return False
    values = model.getSolution().col_value
    if not all(map(isfinite, values)):
        return False
    if offer(sparse56._round(p, values)):
        return True
    free = [j for j, bit in enumerate(p['integer']) if bit and j not in fixed]
    if any(abs(values[j] - round(values[j])) > 1e-7 for j in free):
        # The local dive must not unfix the projected columns on rollback.
        found = False
        def accept(point):
            nonlocal found
            found = offer(point) or found
            return found
        sparse56._dive(p, model, end, dict(lp_calls=0), accept, True, free)
        return found
    return not all(p['integer']) and offer(primal._recover(p, model, end))


def propose(p, end, stats, offer, seed=None):
    """The caller accepts only points feasible on every original row."""
    if monotonic() >= end:
        return
    data = structure(p)
    if not data:
        return
    columns, groups, request = data
    stats['ran'] = True
    log = stats['projection'] = dict(groups=len(groups), columns=len(columns), accepted=False)
    if not all(p['integer']):
        tree = _flow(p, end)
        if tree is not None and offer(tree):
            log.update(accepted=True, method='flow_tree')
            return
    x = _corner(p)
    for j in columns:
        x[j] = 0
    if monotonic() < end:
        packed = _pack(p, groups, columns, x, end)
        if packed is not None and offer(packed):
            log.update(accepted=True, method='capacity')
            return
    # Try a side-constraint projection and an LP-guided projection.
    scores = _scores(p, columns, groups, x, end)
    seen = set()
    for mode in ('side', 'lp'):
        if mode == 'lp':
            if seed is None:
                break
            scores = [round(10**6 * (1 - 2 * seed[j])) for j in columns]
        if scores is None or monotonic() >= end:
            return
        chosen = _project(request, scores, end, log)
        if chosen is None or frozenset(chosen) in seen:
            continue
        seen.add(frozenset(chosen))
        fixed = {j: int(i in chosen) for i, j in enumerate(columns)}
        for j, value in fixed.items():
            x[j] = value
        if offer(x):
            log.update(accepted=True, score=mode, completion='corner')
            return
        if len(fixed) == len(x):
            continue
        filled = _fill(p, x, fixed, end)
        if filled is not None and offer(filled):
            log.update(accepted=True, score=mode, completion='repair')
            return
        if monotonic() < end and _complete(p, fixed, min(end, monotonic()+0.65), log, offer):
            log.update(accepted=True, score=mode, completion='lp')
            return


def attempt(p, end, stats, offer, seed=None):
    # A failed heuristic must leave the existing solver and its bounds intact.
    with suppress(ValueError, ArithmeticError, RuntimeError, OSError, subprocess.TimeoutExpired):
        propose(p, end, stats, offer, seed)
