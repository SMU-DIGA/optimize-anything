"""Bounded depth-first LP search around a verified incumbent.

Floating objectives and branch decisions guide point construction only. This
search never certifies a bound or infeasibility.
"""
from math import inf
from time import monotonic

from milp.dual import solve_lp
from milp.primal import _recover
from milp.repair18 import _optimize


def improve(p, point, end, offer):
    """Free subsets of integers and branch on the fractional coordinates."""
    if monotonic() >= end or not any(p['integer']):
        return
    import highspy
    import numpy as np

    n = len(p['cost'])
    nz = sum(len(row) for _, row, _ in p['rows'])
    if nz > 120000 or (point is not None and nz > 50000):
        return
    index = np.flatnonzero(p['integer']).astype(np.int32)
    model = solve_lp(p, end)
    if model is None:
        return
    model.setOptionValue('primal_feasibility_tolerance', 1e-10)
    lp = model.getLp()
    lo = np.ceil(np.asarray(lp.col_lower_)[index])
    hi = np.floor(np.asarray(lp.col_upper_)[index])
    seed = np.asarray(model.getSolution().col_value)[index]
    if (lo > hi).any() or not np.isfinite(seed).all():
        return
    try:
        incumbent = None if point is None else np.asarray(point, dtype=float)[index]
        best = (
            inf
            if point is None
            else float(p['offset'] + sum(a * b for a, b in zip(p['cost'], point)))
        )
    except OverflowError:
        return
    if model.getObjectiveValue() >= best - 1e-8:
        return

    rng = np.random.default_rng(19)
    budget = min(800, 650000 // n)
    size = min(len(index), max(14, round(1.1 * len(index) ** 0.5)))
    for cycle in range(30):
        if budget <= 0 or monotonic() >= end:
            return
        # Without a starting point, search the full domain. Otherwise
        # alternate between LP disagreement and random free sets.
        if incumbent is None:
            lower, upper = lo.copy(), hi.copy()
        else:
            distance = abs(seed - incumbent)
            k = min(len(index), size * (cycle % 4 + 1))
            if cycle % 3 == 0:
                pick = np.argsort(-distance)[:k]
            else:
                weight = rng.random(len(index)) * (0.1 + distance if cycle % 3 == 1 else 1)
                pick = np.argsort(-weight)[:k]
            lower, upper = incumbent.copy(), incumbent.copy()
            lower[pick], upper[pick] = lo[pick], hi[pick]

        stack = [(lower, upper)]
        for _ in range(50 if incumbent is not None else 250):
            if not stack or budget <= 0 or monotonic() >= end:
                break
            budget -= 1
            lower, upper = stack.pop()
            if model.changeColsBounds(len(index), index, lower, upper) != highspy.HighsStatus.kOk:
                return
            if not _optimize(model, end) or model.getObjectiveValue() >= best - 1e-8:
                continue
            values = np.asarray(model.getSolution().col_value)[index]
            if not np.isfinite(values).all():
                return
            fractional = abs(values - np.rint(values))
            free = np.flatnonzero((fractional > 1e-7) & (values > lower) & (values < upper))
            if not len(free):
                trial = _recover(p, model, end)
                if trial is not None and offer(trial):
                    incumbent = np.asarray(trial, dtype=float)[index]
                    best = model.getObjectiveValue()
                continue
            # Split integer domains at the neighboring floor and ceiling.
            # Push the nearest child last for depth-first exploration.
            if cycle % 3 == 0:
                j = free[np.argmax(fractional[free])]
            elif cycle % 3 == 1:
                j = free[np.argmin(fractional[free])]
            else:
                j = rng.choice(free)
            down, up = upper.copy(), lower.copy()
            down[j] = np.floor(values[j])
            up[j] = np.ceil(values[j])
            pair = [(lower, down), (up, upper)]
            if values[j] - down[j] < 0.5:
                pair.reverse()
            stack.extend(pair)
