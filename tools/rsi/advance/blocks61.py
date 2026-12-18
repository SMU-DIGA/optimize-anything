"""Search repeated blocks of gated continuous variables with shared budgets.

Only a point and ordinary row prices can leave this heuristic. Patterns
are proposals, and all claims are checked on the original rows.
"""
from itertools import combinations, product
from time import monotonic

from advance.exact56 import bound, objective

_MAX_GROUPS = 48
_MAX_BLOCKS = 96
_MAX_PATTERNS = 12_000


def _structure(p, end):
    """Remove shared budget rows and find blocks by column connectivity."""
    n = len(p['cost'])
    if (not 0 < n <= 2*_MAX_GROUPS*_MAX_BLOCKS or len(p['rows']) > 24_000
            or sum(p['integer'])*2 != n or any(v != 0 for v in p['lower'])
            or any(c != (0 if bit else -1) or bit and hi != 1
                   for c, bit, hi in zip(p['cost'], p['integer'], p['upper']))):
        return
    gate, local, total = {}, [], None
    for i, (lo, row, hi) in enumerate(p['rows']):
        if (lo is not None or hi is None or not row or len(row) > _MAX_BLOCKS
                or monotonic() >= end):
            return
        if hi:
            local.append((i, row, hi))
            continue
        if len(row) != 2:
            return
        b, j = sorted(row, key=row.get)
        if (not p['integer'][b] or p['integer'][j] or row[j] != 1
                or not 1 <= -row[b] <= 64 or row[b].denominator != 1
                or total is not None and total != -row[b]):
            return
        total = int(-row[b])
        gate[j] = b
    if len(gate)*2 != n or len(set(gate.values())) != len(gate):
        return

    groups, links, parent = {}, [], list(range(n))

    def root(j):
        while parent[j] != j:
            parent[j] = parent[parent[j]]
            j = parent[j]
        return j

    for j, b in gate.items():
        parent[b] = j
    cap = None
    for i, row, hi in local:
        if monotonic() >= end:
            return
        if all(j in gate for j in row):
            if not all(a == 1 for a in row.values()):
                return
            if hi == total:
                groups[i] = row
                continue
            if (not 1 <= hi <= 6 or hi >= total or hi.denominator != 1
                    or cap is not None and cap != hi):
                return
            cap = int(hi)
        anchor = root(next(iter(row)))
        for j in row:
            parent[root(j)] = anchor
        links.append((i, row, hi))
    if cap is None or not 1 <= len(groups) <= _MAX_GROUPS:
        return
    width = len(next(iter(groups.values())))
    if width < 2 or any(len(row) != width for row in groups.values()):
        return
    membership = {j: i for i, row in groups.items() for j in row}
    if len(membership) != len(groups)*width or len(membership) != len(gate):
        return
    membership.update({b: membership[j] for j, b in gate.items()})
    blocks = {root(j): {} for j in gate}
    if len(blocks) != width:
        return
    for j in gate:
        blocks[root(j)][membership[j]] = j
    if any(len(block) != len(groups) for block in blocks.values()):
        return

    # Type 0 is a continuous capacity, 1 its conditional version.
    # Type k+1 limits the number of opened gates to k.
    rows = {key: {} for key in blocks}
    for i, row, hi in links:
        if monotonic() >= end:
            return
        bits = [j for j in row if j not in gate]
        switch = None
        if len(bits) == len(row):
            if hi.denominator != 1 or not 1 <= hi <= len(row):
                return
            kind = 1 + int(hi)
        elif bits:
            if len(bits) != 1 or hi < cap or row[bits[0]] != hi - cap:
                return
            kind, switch = 1, bits[0]
        else:
            kind = 0
        if any(a != 1 for j, a in row.items() if j != switch):
            return
        support = frozenset(membership[j] for j in row if j != switch)
        rows[root(next(iter(row)))][kind, support, membership.get(switch)] = i
    template = next(iter(rows.values()))
    if len(template) > 256 or any(t.keys() != template.keys() for t in rows.values()):
        return
    # Order the groups by incident row types, independent of column labels.
    signatures = {i: [] for i in groups}
    for kind, support, switch in template:
        for i in support:
            signatures[i].append((False, kind, len(support)))
        if switch is not None:
            signatures[switch].append((True, kind, len(support)))
    order = sorted(groups, key=lambda i: sorted(signatures[i]))
    return gate, blocks, rows, order, total, cap


def _patterns(count, cap, tight, cells, conflicts, conditional, end):
    """Enumerate small supports. A tight capacity must fill on every block."""
    patterns = []
    for k in range(1, 5):
        for group in combinations(range(count), k):
            if monotonic() >= end:
                return
            mask = sum(1 << i for i in group)
            equal = {mask & s for s in tight}
            if (0 in equal or any(s.bit_count() > cap for s in equal)
                    or any((mask & s).bit_count() > v for s, v in conflicts)):
                continue
            limits = {mask & s for s in cells}
            limits.update(mask & s for bit, s in conditional if bit & mask)
            # All active amounts are positive, so no strict superset of a
            # tight intersection can share the same upper limit.
            if any((s & t) == s and s != t for s in equal for t in limits):
                continue
            sizes = [min(cap + 1 - s.bit_count() for s in limits if s >> i & 1)
                     for i in group]
            for amounts in product(*(range(1, v+1) for v in sizes)):
                if monotonic() >= end:
                    return

                def load(s):
                    return sum(a for i, a in zip(group, amounts) if s >> i & 1)
                if any(load(s) != cap for s in equal) or any(load(s) > cap for s in limits):
                    continue
                patterns.append(dict(zip(group, amounts)))
                if len(patterns) > _MAX_PATTERNS:
                    return
    return patterns


def _assign(patterns, target, width, end):
    """Repeatedly pick one pattern from a continuous residual LP, with rollback."""
    import highspy as h
    import numpy as np

    m, n = len(patterns), len(target)
    a = np.zeros((m, n), dtype=np.int32)
    for k, pat in enumerate(patterns):
        for j, amount in pat.items():
            a[k, j] = amount
    model = h.Highs()
    for name, value in [('output_flag', False), ('threads', 1), ('parallel', 'off'),
                        ('solver', 'simplex'), ('presolve', 'off')]:
        if model.setOptionValue(name, value) != h.HighsStatus.kOk:
            return
    idx, zero = np.arange(m, dtype=np.int32), np.zeros(m)
    model.addVars(m, zero, np.full(m, float(width)))
    model.changeColsCost(m, idx, np.ones(m))
    for j, demand in enumerate(target):
        cols = idx[a[:, j] > 0]
        model.addRow(demand, demand, len(cols), cols, a[cols, j].astype(float))

    def solve():
        left = end - monotonic()
        if left <= 0 or model.setOptionValue('time_limit', left + model.getRunTime()) != h.HighsStatus.kOk:
            return False
        return model.run() != h.HighsStatus.kError and model.getModelStatus() == h.HighsModelStatus.kOptimal

    if not solve():
        return
    for seed in range(8):
        if monotonic() >= end:
            return
        model.changeColsCost(m, idx, np.random.default_rng(seed).random(m))
        used, allowed, rem = [], np.ones(m, dtype=bool), np.array(target, dtype=np.int32)
        for _ in range(width + 18):
            if monotonic() >= end:
                return
            fit = (a <= rem).all(axis=1) & allowed
            model.changeColsBounds(m, idx, zero, np.where(fit, float(width), 0.))
            for j, demand in enumerate(rem):
                model.changeRowBounds(j, float(demand), float(demand))
            if not solve():
                if not used:
                    break
                t = used.pop()
                rem += a[t]
                allowed[t] = False
                continue
            t = int(np.argmax(model.getSolution().col_value))
            if not fit[t]:
                break
            used.append(t)
            rem -= a[t]
            if not rem.any():
                return [patterns[k] for k in used]
            if len(used) >= width:
                break


def propose(p, end):
    """Return exact original-coordinate vectors only when their gap closes."""
    end = min(end, monotonic() + 1.8)
    data = _structure(p, end)
    if not data or monotonic() >= end:
        return
    gate, blocks, rows, order, total, cap = data
    index = {i: j for j, i in enumerate(order)}
    cells, conflicts, conditional = {}, [], []
    for kind, support, switch in next(iter(rows.values())):
        mask = sum(1 << index[i] for i in support)
        if kind == 0:
            cells[mask] = (kind, support, switch)
        elif kind == 1:
            conditional.append((1 << index[switch], mask))
        else:
            conflicts.append((mask, kind-1))
    if not cells or any(not any(s >> j & 1 for s in cells) for j in range(len(order))):
        return

    # Price each shared budget at -1. If a local capacity is stronger,
    # replace the budgets it covers by all copies of that capacity. Try to
    # absorb the entire deficit on one group common to overloaded rows.
    width = len(blocks)
    limit = cap * width
    largest = max(cells, key=int.bit_count)
    deficit = total * largest.bit_count() - limit
    target, prices = [total]*len(order), [0]*len(p['rows'])
    for i in order:
        prices[i] = -1
    if deficit > 0:
        common = largest
        for s in cells:
            if total * s.bit_count() > limit:
                common &= s
        if not common or deficit > total:
            return
        target[(common & -common).bit_length()-1] -= deficit
        for i in cells[largest][1]:
            prices[i] = 0
        for block in rows.values():
            prices[block[cells[largest]]] = -1
    tight = [s for s in cells if sum(t for j, t in enumerate(target) if s >> j & 1) == limit]
    if not tight or monotonic() >= end:
        return
    patterns = _patterns(len(order), cap, tight, cells, conflicts, conditional, end)
    if not patterns or monotonic() >= end:
        return
    assignment = _assign(patterns, target, width, end)
    if not assignment or monotonic() >= end:
        return
    point = [0]*len(p['cost'])
    for block, pat in zip(blocks.values(), assignment):
        for j, amount in pat.items():
            x = block[order[j]]
            point[x], point[gate[x]] = amount, 1
    try:
        if objective(p, point) == bound(p, prices) and monotonic() < end:
            return point, prices
    except ValueError:
        return
