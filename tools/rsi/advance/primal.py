"""Primal search around small residuals and sparse continuous bases."""
from itertools import combinations_with_replacement
from time import monotonic

from milp.dual import solve_lp
from milp.primal import _recover
from milp.repair18 import _optimize


def residual(p, point, end, offer):
    """Meet in the middle on binary equalities with private unit slacks.

    Pack each nonnegative column in a carry-free radix. Matching the two
    subset sums then requires one integer lookup per left subset and target.
    An omitted target or an interrupted search never proves a lower bound.
    """
    bits = [j for j, discrete in enumerate(p['integer']) if discrete]
    n, m = len(bits), len(p['rows'])
    if not (1 <= n <= 34 and 1 <= m <= 10 and n + m == len(p['cost'])):
        return
    if any(lo != 0 for lo in p['lower']) or any(p['upper'][j] != 1 or p['cost'][j] for j in bits):
        return
    binary = set(bits)
    slacks, rhs, vectors = [], [], []
    for lo, row, hi in p['rows']:
        if lo is None or lo != hi or lo < 0 or lo.denominator != 1:
            return
        if any(a < 0 or a.denominator != 1 for a in row.values()):
            return
        extra = row.keys() - binary
        if len(extra) != 1:
            return
        j, = extra
        if j in slacks or row[j] != 1 or p['cost'][j] != 1:
            return
        slacks.append(j)
        rhs.append(int(lo))
        vectors.append([int(row.get(i, 0)) for i in bits])
    width = max(max(rhs), max(map(sum, vectors))).bit_length()
    if width > 64:
        return

    def pack(values):
        return sum(v << (i * width) for i, v in enumerate(values))

    columns = list(map(pack, zip(*vectors)))

    def subsets(group):
        sums = {0: 0}
        for j in group:
            if monotonic() >= end:
                break
            sums.update({v + columns[j]: mask | (1 << j) for v, mask in sums.items()})
        return sums

    left, right = subsets(range(n // 2)), subsets(range(n // 2, n))
    for cost in range(3):
        if point is not None and cost >= sum(point[j] for j in slacks):
            return
        for indices in combinations_with_replacement(range(m), cost):
            slack = [indices.count(i) for i in range(m)]
            if any(s > b or (p['upper'][j] is not None and s > p['upper'][j])
                   for s, b, j in zip(slack, rhs, slacks)):
                continue
            target = pack(rhs) - pack(slack)
            for k, (value, mask) in enumerate(left.items()):
                if k % 1024 == 0 and monotonic() >= end:
                    return
                other = right.get(target - value)
                if other is None:
                    continue
                x = [0] * (n + m)
                for i, j in enumerate(bits):
                    x[j] = ((mask | other) >> i) & 1
                for j, value in zip(slacks, slack):
                    x[j] = value
                offer(x)
                return


def branch(p, point, end, offer):
    """Try cost-first and large-value branching from a warm continuous basis.

    Only one column bound changes per edge. An explicit undo stack avoids
    copying a vector for every open node. The floating cutoff can miss
    improvements, so the tree is strictly a source of primal proposals.
    """
    import highspy
    import numpy as np

    idx = np.flatnonzero(p['integer']).astype(np.int32)
    if not len(idx) or not any(p['cost'][j] for j in idx):
        return
    model = solve_lp(p, end)
    if model is None:
        return
    lp = model.getLp()
    lower = np.ceil(np.asarray(lp.col_lower_)[idx])
    upper = np.floor(np.asarray(lp.col_upper_)[idx])
    weights = np.abs(np.asarray(lp.col_cost_)[idx])
    if (lower > upper).any():
        return
    best = (float('inf') if point is None else
            float(p['offset'] + sum(c * v for c, v in zip(p['cost'], point))))
    basis = model.getBasis()
    ok = highspy.HighsStatus.kOk
    for by_cost in ([True, False] if len(idx) <= 128 else [True]):
        if monotonic() >= end or model.setBasis(basis) != ok:
            return
        lo, hi = lower.copy(), upper.copy()
        if model.changeColsBounds(len(idx), idx, lo, hi) != ok:
            return
        stack = []
        for _ in range(4096):
            if monotonic() >= end:
                return
            # HiGHS counts time spent in previous runs of this instance.
            if _optimize(model, end + model.getRunTime()) and model.getObjectiveValue() < best - 1e-7:
                x = np.asarray(model.getSolution().col_value)[idx]
                if not np.isfinite(x).all():
                    return
                free = np.flatnonzero((abs(x - np.rint(x)) > 1e-7) & (x > lo) & (x < hi))
                if len(free):
                    j = free[np.argmax((weights if by_cost else x)[free])]
                    down, up = (lo[j], np.floor(x[j])), (np.ceil(x[j]), hi[j])
                    if x[j] - down[1] > 0.5:
                        down, up = up, down
                    stack.append((j, lo[j], hi[j], up))
                    lo[j], hi[j] = down
                    if model.changeColBounds(int(idx[j]), lo[j], hi[j]) != ok:
                        return
                    continue
                trial = _recover(p, model, end)
                if trial is not None and offer(trial):
                    best = model.getObjectiveValue()

            # Unwind completed subtrees, stopping at the first untried sibling.
            while stack:
                j, old_lo, old_hi, sibling = stack.pop()
                if sibling is None:
                    lo[j], hi[j] = old_lo, old_hi
                else:
                    stack.append((j, old_lo, old_hi, None))
                    lo[j], hi[j] = sibling
                if model.changeColBounds(int(idx[j]), lo[j], hi[j]) != ok:
                    return
                if sibling is not None:
                    break
            else:
                break
