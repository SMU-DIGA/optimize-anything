"""Incidence-guided neighborhood search with warm continuous LP solves.

The root relaxation and the incidence graph choose the next subproblem. This
never certifies bounds. Every returned point passes the original rational rows.
"""

from math import inf
from time import monotonic

from milp.dual import solve_lp
from milp.primal import _recover
from milp.verify import objective


def _links(p, idx):
    """Walk from an integer through a row or shared continuous columns."""
    incident = [[] for _ in p['cost']]
    for i, (_, row, _) in enumerate(p['rows']):
        for j in row:
            incident[j].append(i)
    positions = dict(zip(idx.tolist(), range(len(idx))))
    # Construct neighborhoods on demand, avoiding full graph construction.
    cache = {}

    def neighbors(t):
        if t not in cache:
            frontier = {k for i in incident[idx[t]] for k in p['rows'][i][1]}
            for j in tuple(frontier):
                if j not in positions and len(incident[j]) <= 32:
                    for i in incident[j]:
                        if len(p['rows'][i][1]) <= 128:
                            frontier.update(p['rows'][i][1])
            # A fixed-charge flow may need another hop through the balance
            # equation to reach the activation flags on adjacent arcs.
            if sum(j in positions for j in frontier) <= 1:
                for j in tuple(frontier):
                    if j not in positions and len(incident[j]) <= 32:
                        for i in incident[j]:
                            row = p['rows'][i][1]
                            if len(row) <= 8:
                                frontier.update(row)
            cache[t] = sorted(positions[j] for j in frontier if j in positions)
        return cache[t]

    return neighbors


def improve(p, point, end):
    """Find a first feasible assignment or improve an exact incumbent."""
    if monotonic() >= end or not any(p['integer']):
        return None
    import highspy
    import numpy as np

    idx = np.flatnonzero(p['integer']).astype(np.int32)
    n = len(idx)
    model = solve_lp(p, end)
    if model is None:
        return None
    lp = model.getLp()
    cost = np.asarray(lp.col_cost_)
    columns = np.arange(len(cost), dtype=np.int32)
    lo = np.ceil(np.asarray(lp.col_lower_)[idx])
    hi = np.floor(np.asarray(lp.col_upper_)[idx])
    seed = np.asarray(model.getSolution().col_value)[idx]
    if (lo > hi).any() or not np.isfinite(seed).all():
        return None
    try:
        best = inf if point is None else objective(p, point)
        center = None if point is None else np.asarray(point, dtype=float)[idx]
        ceiling = float(best)
    except (ArithmeticError, ValueError):
        return None
    root = model.getObjectiveValue()
    if root >= ceiling - 1e-8:
        return None
    model.setOptionValue('primal_feasibility_tolerance', 1e-10)
    rng = np.random.default_rng(39)
    neighbors = _links(p, idx)
    result = None
    budget = 3000

    def solve(lower, upper):
        nonlocal budget
        if budget <= 0 or monotonic() >= end:
            return None
        budget -= 1
        if model.changeColsBounds(n, idx, lower, upper) != highspy.HighsStatus.kOk:
            return None
        left = end - monotonic()
        # HiGHS accumulates run time across warm reoptimizations.
        limit = model.getRunTime() + left
        if left <= 0 or model.setOptionValue('time_limit', limit) != highspy.HighsStatus.kOk:
            return None
        if (
            model.run() == highspy.HighsStatus.kError
            or model.getModelStatus() != highspy.HighsModelStatus.kOptimal
            or model.getObjectiveValue() >= ceiling - 1e-8
        ):
            return None
        v = np.asarray(model.getSolution().col_value)[idx]
        return v if np.isfinite(v).all() else None

    def accept(x):
        nonlocal result, best, center, ceiling
        if center is None:
            # Restore the true objective and refit the continuous coordinates.
            fixed = np.rint(x)
            if model.changeColsCost(len(cost), columns, cost) != highspy.HighsStatus.kOk:
                return
            if solve(fixed, fixed) is None:
                return
        candidate = _recover(p, model, end)
        if candidate is None:
            return
        try:
            value = objective(p, candidate)
            if value < best:
                ceiling = float(value)
                center = np.asarray(candidate, dtype=float)[idx]
                result, best = candidate, value
        except (ValueError, ArithmeticError):
            return

    for cycle in range(480):
        if budget <= 0 or monotonic() >= end or root >= ceiling - 1e-8:
            break
        if center is None:
            lower, upper = lo.copy(), hi.copy()
            full = cycle % 3 == 0
            # Alternate the true objective with random linear objectives on
            # bounded integer domains, seeking different relaxation vertices.
            if cycle % 3 != 0:
                c = np.zeros_like(cost)
                c[idx] = np.where(np.isfinite(lo) & np.isfinite(hi), rng.normal(size=n), 0)
            else:
                c = cost
            if model.changeColsCost(len(cost), columns, c) != highspy.HighsStatus.kOk:
                break
            limit = 112
        else:
            # Destroy a connected cluster of decisions. Favor disagreements
            # with the LP, including integral differences beyond the LP basis.
            distance = np.minimum(abs(seed - center), 1.0)
            width = (8, 16, 32, 12, 24, 48)[cycle % 6]
            weight = rng.random(n) * (0.15 + distance)
            start = int(weight.argmax())
            pick = {start}
            todo = [start]
            while todo and len(pick) < width and monotonic() < end:
                j = todo.pop()
                candidates = [k for k in neighbors(j) if k not in pick]
                rng.shuffle(candidates)
                take = candidates[: min(8, width - len(pick))]
                pick.update(take)
                todo.extend(take)
            if len(pick) < width:
                pick.update(np.argsort(-weight)[: width - len(pick)])
            free = sorted(pick)
            full = len(free) == n
            lower, upper = center.copy(), center.copy()
            lower[free], upper[free] = lo[free], hi[free]
            limit = 26

        stack = [(lower, upper)]
        for _ in range(limit):
            if not stack or monotonic() >= end or budget <= 0:
                break
            lower, upper = stack.pop()
            x = solve(lower, upper)
            if x is None:
                continue
            gap = abs(x - np.rint(x))
            frac = np.flatnonzero((gap > 1e-7) & (x > lower) & (x < upper))
            if not len(frac):
                accept(x)
                break
            # Reoptimize after a batch of confident fixings. Keep a split
            # at its first variable on the stack to recover after a dead end.
            direction = np.rint(x)
            if center is None:
                noise = rng.random(len(frac))
                score = gap[frac] + noise * (0.02, 0.25, 0.8)[cycle % 3]
                if cycle % 4 == 3:
                    score = -gap[frac] + noise * 0.05
                elif cycle % 4 == 1:
                    direction = np.ceil(x)
                    score = direction[frac] - x[frac] + 0.2 * noise
                elif cycle % 4 == 2:
                    direction = np.floor(x)
                    score = x[frac] - direction[frac] + 0.2 * noise
            else:
                score = -gap[frac] + 0.15 * rng.random(len(frac))
                if cycle % 3 == 0:
                    direction = np.where(x > center, np.ceil(x), np.floor(x))
            order = frac[np.argsort(score)]
            j = order[0]
            down, up = upper.copy(), lower.copy()
            down[j] = np.floor(x[j])
            up[j] = np.ceil(x[j])
            children = [(lower, down), (up, upper)]
            if direction[j] < x[j]:
                children.reverse()
            stack.extend(children)
            if len(order) >= 12:
                pick = order[: len(order) // 6]
                a, b = lower.copy(), upper.copy()
                a[pick] = b[pick] = direction[pick]
                stack.append((a, b))
        # Stop after exhausting a full-domain search. A local dead end can
        # still be escaped by changing the set of free columns.
        if not stack and full:
            break
    return result
