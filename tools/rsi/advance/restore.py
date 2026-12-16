"""Structural first points for sparse disjunctions and periodic constraints."""
from collections import Counter, defaultdict
from fractions import Fraction as F
from math import ceil, floor, inf
from random import Random
from time import monotonic

from milp.dual import solve_lp
from milp.primal import _recover
from milp.verify import objective


def _score(p, x):
    if x is not None:
        try:
            return objective(p, x)
        except ValueError:
            pass
    return inf


def _directions(p, end):
    """Choose one separating direction per pair, maintaining earliest positions."""
    bits = {j for j, d in enumerate(p['integer']) if d and p['lower'][j] == 0
            and p['upper'][j] == 1}
    if not bits:
        return
    groups, links, required = set(), {}, []
    for lo, row, hi in p['rows']:
        if monotonic() >= end:
            return
        if lo == 1 and row.keys() <= bits and all(v == 1 for v in row.values()):
            groups.add(tuple(sorted(row)))
        if len(row) not in (2, 3) or (lo is None) == (hi is None):
            continue
        signs = {a if hi is None else -a: j for j, a in row.items() if j not in bits}
        if set(signs) != {-1, 1}:
            continue
        start, finish = signs[-1], signs[1]
        gap = lo if hi is None else -hi
        flags = bits.intersection(row)
        if len(flags) == 1:
            j, = flags
            active = gap - (row[j] if hi is None else -row[j])
            if active > 0 and gap < 0:
                links[j] = start, finish, ceil(active)
        elif not flags and len(row) == 2 and gap >= 0:
            required.append((start, finish, ceil(gap)))
    if not groups or set(links) != bits or sum(map(len, groups)) != len(bits):
        return
    if set().union(*groups) != bits or len(groups) > 1000:
        return
    nodes = {k for i, j, _ in links.values() for k in (i, j)}
    if len(nodes) > 400 or any(p['lower'][k] is None for k in nodes):
        return
    initial = {k: ceil(p['lower'][k]) for k in nodes}
    cap = {k: inf if p['upper'][k] is None else floor(p['upper'][k]) for k in nodes}
    weights = {k: float(p['cost'][k]) for k in nodes}
    order = sorted(groups)
    rng = Random(32)
    best, result = inf, None
    for attempt in range(128):
        if monotonic() >= end:
            break
        values, after = initial.copy(), defaultdict(list)

        def extend(i, j, size):
            """Simulate an arc by propagating lower bounds through its descendants."""
            proposal = values.copy()
            stack = [(j, values[i] + size)]
            work = len(nodes)**2
            while stack:
                k, v = stack.pop()
                if v <= proposal[k]:
                    continue
                if k == i or v > cap[k] or work <= 0 or monotonic() >= end:
                    return
                proposal[k] = v
                stack.extend((t, v + d) for t, d in after[k])
                work -= 1
            return proposal

        for i, j, d in required:
            if i in nodes and j in nodes:
                values = extend(i, j, d)
                if values is None:
                    return result
                after[i].append((j, d))
        choice = {}
        if attempt:
            rng.shuffle(order)
        for group in order:
            if monotonic() >= end:
                return result
            winner = None
            for bit in group:
                trial = extend(*links[bit])
                if trial is None:
                    continue
                cost = sum((v - values[k]) * (1 + weights[k]) for k, v in trial.items())
                priority = cost * (1 + rng.random() * (attempt % 4))
                if winner is None or priority < winner[0]:
                    winner = priority, bit, trial
                if cost == 0:
                    break
            if winner is None:
                break
            _, bit, values = winner
            i, j, d = links[bit]
            after[i].append((j, d))
            choice.update({k: int(k == bit) for k in group})
        else:
            for fixed in (choice, choice | {j: values[j] for j in nodes if p['integer'][j]}):
                model = solve_lp(p, end, fixed)
                if model is None:
                    continue
                x = _recover(p, model, end)
                value = _score(p, x)
                if value < best:
                    best, result = value, x
                if value != inf:
                    break
    return result


def _differences(p, rows, limits, shifts, end):
    """Propagate allowed time differences with one bit per integral time."""
    nodes = sorted(set().union(*rows))
    if len(nodes) > 400:
        return
    domains = {j: (1 << (floor(p['upper'][j]) + 1)) - 1 for j in nodes}
    width = max(v.bit_length() for v in domains.values())
    graph = defaultdict(list)
    edges = []
    for row, (lo, hi, period, cap), k in zip(rows, limits, shifts):
        if monotonic() >= end:
            return
        i, j = sorted(row, key=row.get, reverse=True)
        edges.append((i, j, k, hi, period))
        # d = x_i - x_j is allowed if lo <= d - period * z <= hi
        # for some integer 0 <= z <= cap.
        allowed = [d for d in range(1 - width, width)
                   if max(0, -((hi - d) // period)) <= min(cap, (d - lo) // period)]
        if not allowed:
            return
        graph[i].append((j, sum(1 << (width - d) for d in allowed)))
        graph[j].append((i, sum(1 << (width + d) for d in allowed)))

    def propagate(trial, first):
        todo = [first]
        while todo:
            i = todo.pop()
            if monotonic() >= end:
                return False
            for j, mask in graph[i]:
                old = trial[j]
                source, support = trial[i], 0
                while source and old & support != old:
                    bit = source & -source
                    support |= mask >> (width + 1 - bit.bit_length())
                    source ^= bit
                if not old & support:
                    return False
                if old & support != old:
                    trial[j] = old & support
                    todo.append(j)
        return True

    rng = Random(32)
    best, result = inf, None
    for _ in range(64):
        stack = [domains]
        for _ in range(800):
            if monotonic() >= end:
                return result
            if not stack:
                break
            current = stack.pop()
            free = [(v.bit_count(), -len(graph[j]), j) for j, v in current.items() if v & (v-1)]
            if free:
                j = min(free)[-1]
                bits = current[j]
                bit = rng.choice([1 << t for t in range(width) if bits >> t & 1])
                for mask in (bits ^ bit, bit):
                    child = current.copy()
                    child[j] = mask
                    if propagate(child, j):
                        stack.append(child)
                continue
            x = [0] * len(p['cost'])
            for j, bits in current.items():
                x[j] = bits.bit_length() - 1
            for i, j, k, hi, period in edges:
                x[k] = max(0, -((hi - x[i] + x[j]) // period))
            value = _score(p, x)
            if value < best:
                best, result = value, list(map(F, x))
            break
    return result


def _periodic(p, end):
    """Project private integer shifts and optional private positive slacks.

    Merge paired bounds and put every row in the form
    lo <= sum(+/- t) - period * shift <= hi. Integral trial times are only
    heuristic. After a match, fix the shifts and refit all continuous times
    on the full rational model, including any original decimal right sides.
    """
    if any(lo != 0 for lo in p['lower']) or any(
        u is None or u > 180 for u in p['upper']
    ):
        return
    merged = {}
    for lo, row, hi in p['rows']:
        if len(row) > 24 or monotonic() >= end:
            return
        key = tuple(sorted(row.items()))
        left, right = merged.get(key, (-inf, inf))
        merged[key] = (left if lo is None else max(left, lo),
                       right if hi is None else min(right, hi))
    degree = Counter(j for terms in merged for j, a in terms)
    shifts, rows, limits = [], [], []
    differences = True
    for terms, (lo, hi) in merged.items():
        periods = [(j, a) for j, a in terms if p['integer'][j]]
        if len(periods) != 1 or max(abs(lo), abs(hi)) > 10000:
            return
        k, a = periods[0]
        if degree[k] != 1 or a.denominator != 1 or not 2 <= abs(a) <= 10000:
            return
        sign = 1 if a < 0 else -1
        if sign < 0:
            lo, hi = -hi, -lo
        row = {j: v * sign for j, v in terms if j != k}
        if any(abs(v) != 1 for v in row.values()):
            return
        pair = len(row) == 2 and set(row.values()) == {-1, 1}
        differences = differences and pair
        slack = [j for j, v in row.items() if degree[j] == 1 and v == 1]
        if slack and not pair:
            j = max(slack, key=lambda j: p['upper'][j])
            lo -= p['upper'][j]
            del row[j]
        if not row or ceil(lo) > floor(hi):
            return
        rows.append(row)
        shifts.append(k)
        limits.append((ceil(lo), floor(hi), int(abs(a)), floor(p['upper'][k])))
    if not rows or len(rows) > 1000 or len(shifts) != sum(p['integer']):
        return

    if differences:
        return _differences(p, rows, limits, shifts, end)

    import numpy as np

    cols = sorted(set().union(*rows))
    if len(cols) * len(rows) > 500000 or monotonic() >= end:
        return
    upper = np.array([floor(p['upper'][j]) for j in cols])
    matrix = np.array([[int(row.get(j, 0)) for j in cols] for row in rows])
    lower, higher, period, cap = np.asarray(limits).T
    # Lookup costs for every attainable signed time sum. Use the shift
    # closest to the interval's center, clamped to its declared domain.
    radius = int(max(abs(matrix) @ upper))
    if not radius or len(rows) * radius > 500000:
        return
    axis = np.arange(-radius, radius + 1)
    mid = (lower + higher) / 2
    turns = np.clip(np.rint((axis - mid[:, None]) / period[:, None]), 0, cap[:, None])
    delta = axis - turns * period[:, None]
    penalty = np.maximum(0, np.maximum(lower[:, None] - delta, delta - higher[:, None])) ** 0.65
    incident = [np.flatnonzero(col) for col in matrix.T]
    adjacent = [np.flatnonzero(row) for row in matrix]
    indices = np.arange(len(rows))
    best, result = inf, None
    rng = np.random.default_rng(32)
    for restart in range(60):
        if monotonic() >= end:
            break
        x = rng.integers(0, upper + 1) if restart else np.zeros(len(cols), dtype=int)
        activity = matrix @ x + radius
        tabu = np.zeros(len(cols))
        weight = np.ones(len(rows))
        for step in range(500):
            if monotonic() >= end:
                return result
            losses = penalty[indices, activity]
            conflicts = np.flatnonzero(losses)
            if not len(conflicts):
                fixed = dict(zip(shifts, turns[indices, activity]))
                model = solve_lp(p, end, fixed)
                if model is not None:
                    trial = _recover(p, model, end)
                    score = _score(p, trial)
                    if score < best:
                        best, result = score, trial
                break
            # Break repeated conflicts by raising their weight and briefly
            # forbidding a second move on a recently changed time.
            weight[conflicts] += 0.04
            winner = None
            for j in adjacent[rng.choice(conflicts)]:
                if not upper[j]:
                    continue
                active = incident[j]
                moves = np.arange(upper[j] + 1) - x[j]
                updated = activity[active, None] + matrix[active, j, None] * moves
                diff = penalty[active[:, None], updated] - losses[active, None]
                scores = (weight[active, None] * diff).sum(0) + 0.01 * rng.random(len(moves))
                scores[x[j]] = inf
                k = scores.argmin()
                score = scores[k] + (1000 if tabu[j] > step else 0)
                if winner is None or score < winner[0]:
                    winner = score, j, moves[k]
            if winner is None:
                break
            _, j, d = winner
            x[j] += d
            activity += matrix[:, j] * d
            tabu[j] = step + rng.integers(2, 6)
    return result


def restore(p, end):
    """Return a checked feasible point, or None if no structural repair works."""
    # Leave room for a final exact evaluation and the caller's witness encoding.
    end = min(end, monotonic() + 2.25) - 0.04
    for search in (_directions, _periodic):
        if monotonic() >= end:
            break
        try:
            candidate = search(p, end)
        except (ArithmeticError, ValueError):
            continue
        if candidate is not None:
            return candidate
    return None
