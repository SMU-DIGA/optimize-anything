"""Incumbent polishing for packing, fixed-charge and assignment structures.

Only the caller's original-coordinate checker may accept a proposed point.
Local optima and failures of these heuristics provide no evidence about bounds.
"""
from fractions import Fraction as F
from itertools import combinations, islice
from math import ceil, floor
from random import Random
from time import monotonic


def _packing(p, end):
    """Minimize conflicts in unit-capacity packing using bitset neighborhoods."""
    n = len(p['cost'])
    neighbors = [1 << j for j in range(n)]
    for lo, row, hi in p['rows']:
        if lo is not None or hi != 1 or any(a != 1 for a in row.values()) or monotonic() >= end:
            return None
        mask = sum(1 << j for j in row)
        for j in row:
            neighbors[j] |= mask

    rng = Random(17)
    best = []
    for _ in range(32):
        available = (1 << n) - 1
        chosen = []
        while available and monotonic() < end:
            sample, pool = [], available
            while pool and len(sample) < 64:
                sample.append((pool & -pool).bit_length() - 1)
                pool &= pool - 1
            rng.shuffle(sample)
            j = min(sample, key=lambda j: (available & neighbors[j]).bit_count())
            chosen.append(j)
            available &= ~neighbors[j]
        if len(chosen) > len(best):
            best = chosen
    x = [F(0)] * n
    for j in best:
        x[j] = F(1)
    return x


def _coordinate(p, point, end):
    """Move each variable toward its cheapest endpoint, holding the rest fixed."""
    x = list(point)
    columns = {
        j: []
        for j, c in enumerate(p['cost'])
        if (c > 0 and x[j] != p['lower'][j] or c < 0 and x[j] != p['upper'][j])
    }
    if not columns:
        return None
    values = []
    for i, (_, row, _) in enumerate(p['rows']):
        if monotonic() >= end:
            return None
        values.append(sum(a * x[j] for j, a in row.items() if x[j]))
        for j in row.keys() & columns.keys():
            columns[j].append((i, row[j]))
    changed = False
    for j in sorted(columns, key=lambda j: -abs(p['cost'][j])):
        if monotonic() >= end:
            break
        down = p['cost'][j] > 0
        target = p['lower' if down else 'upper'][j]
        for i, a in columns[j]:
            lo, _, hi = p['rows'][i]
            rhs = lo if (a > 0) == down else hi
            if rhs is not None:
                candidate = x[j] + F(rhs - values[i]) / a
                if target is None or (target < candidate if down else target > candidate):
                    target = candidate
                if target == x[j]:
                    break
        if target is None:
            continue
        if p['integer'][j]:
            target = F(ceil(target) if down else floor(target))
        if target != x[j]:
            changed = True
            for i, a in columns[j]:
                values[i] += a * (target - x[j])
            x[j] = target
    return x if changed else None


def _moves(groups, bits, chosen):
    """Reassign a job, exchange two jobs' slots, or exchange a selected item."""
    if not groups:
        yield from ((i, j) for i in bits if chosen[i] for j in bits if not chosen[j])
        return
    active = [next(i for i, j in enumerate(g) if chosen[j]) for g in groups]
    for g, i in zip(groups, active):
        for j in g:
            if j != g[i]:
                yield g[i], j
    for (g, i), (h, j) in combinations(zip(groups, active), 2):
        if i != j and j < len(g) and i < len(h):
            yield g[i], g[j], h[j], h[i]


def _exchange(p, x, bits, end):
    """Score binary exchanges by projecting independent continuous slacks.

    Each side of a row is either a hard constraint, or requires increasing
    one nonnegative slack. The largest such requirement fixes that slack.
    Score moves in batches of floats, then reconstruct the winner exactly.
    """
    import numpy as np

    n = len(x)
    groups, sides, assigned = [], [], set()
    # Each term is (slack index or sentinel, rhs, row, scale).
    for lo, row, hi in p['rows']:
        extra = row.keys() - bits
        if (
            not extra
            and lo == hi == 1
            and assigned.isdisjoint(row)
            and all(a == 1 for a in row.values())
        ):
            assigned.update(row)
            groups.append(list(row))
        for sign, rhs in ((1, lo), (-1, hi)):
            if rhs is None:
                continue
            helpers = [j for j in extra if sign * row[j] > 0]
            if len(helpers) > 1:
                return None
            k = helpers[0] if helpers else n
            sides.append((k, rhs, row, F(1) / row[k] if helpers else F(sign)))
    if len(sides) > 256 or monotonic() >= end:
        return None
    slots = sorted(set(range(n)) - bits)
    if len(slots) > 256 or any(p['lower'][j] != 0 or p['cost'][j] < 0 for j in slots):
        return None
    # A negative contribution by a different slack is safe to ignore only
    # for a private +/- pair in a single equality.
    for lo, row, hi in p['rows']:
        for j in row.keys() - bits:
            if lo is not None and row[j] < 0 or hi is not None and row[j] > 0:
                if lo != hi or sum(j in r for _, r, _ in p['rows']) != 1:
                    return None
    index = {j: i for i, j in enumerate(slots + [n])}
    limits = np.array(
        [np.inf if p['upper'][j] is None else float(p['upper'][j]) for j in slots] + [0.0]
    )
    cost = np.array(list(map(float, p['cost'])) + [0.0])
    columns = np.zeros((n + 1, len(sides)))
    need = np.zeros(len(sides))
    for i, (_, rhs, row, scale) in enumerate(sides):
        need[i] = float(rhs * scale)
        for j in row.keys() & bits:
            columns[j, i] = float(row[j] * scale)
    chosen = [bool(v) for v in x]
    need -= columns[[j for j in bits if chosen[j]]].sum(axis=0)
    best = sum(float(c * v) for c, v in zip(p['cost'], x))
    fixed = sum(cost[j] for j in bits if chosen[j])
    winner_bits = None
    skip = np.zeros(n + 1, dtype=int)
    # Forbid re-adding removed items for four steps unless this beats the best.
    for iteration in range(100):
        if monotonic() >= end:
            break
        moves = list(islice(_moves(groups, bits, chosen), 4096))
        if not moves:
            break
        a, b, c, d = np.array([m if len(m) == 4 else (*m, n, n) for m in moves]).T
        trial = need + columns[a] - columns[b] + columns[c] - columns[d]
        values = np.zeros((len(index), len(moves)))
        for i, (j, _, _, _) in enumerate(sides):
            line = values[index[j]]
            np.maximum(line, trial[:, i], out=line)
        discrete = fixed - cost[a] + cost[b] - cost[c] + cost[d]
        scores = discrete + (cost[slots + [n], None] * values).sum(axis=0)
        scores[(values > limits[:, None] + 1e-9).any(axis=0)] = np.inf
        tabu = np.maximum(skip[b], skip[d]) > iteration
        scores[tabu & (scores >= best - 1e-9)] = np.inf
        winner = int(scores.argmin())
        if not np.isfinite(scores[winner]):
            break
        skip[a[winner]] = skip[c[winner]] = iteration + 5
        skip[n] = 0
        fixed = discrete[winner]
        need = trial[winner].copy()
        for j in moves[winner]:
            chosen[j] = not chosen[j]
        if scores[winner] < best - 1e-9:
            best = scores[winner]
            winner_bits = chosen.copy()
    if winner_bits is None:
        return None
    chosen = winner_bits
    result = [F(int(j in bits and chosen[j])) for j in range(n)]
    for j, rhs, row, scale in sides:
        if j != n:
            result[j] = max(
                result[j], scale * (rhs - sum(row[k] for k in row.keys() & bits if chosen[k]))
            )
    return result


def improve(p, point, end, offer):
    if monotonic() >= end:
        return
    bits = {j for j, flag in enumerate(p['integer']) if flag}
    if not bits or len(p['cost']) > 2048 or len(p['rows']) > 4096:
        return
    binary = all(p['lower'][j] == 0 and p['upper'][j] == 1 for j in bits)
    if binary and len(bits) == len(p['cost']) and len(set(p['cost'])) == 1 and p['cost'][0] < 0:
        x = _packing(p, end)
    elif point is not None:
        x = _coordinate(p, point, end)
        if x is None and binary and len(p['rows']) <= 256 and monotonic() < end:
            try:
                x = _exchange(p, point, bits, end)
            except OverflowError:
                return  # A rational does not fit the floating move predictor.
    else:
        return
    if x is not None and monotonic() < end:
        offer(x)
