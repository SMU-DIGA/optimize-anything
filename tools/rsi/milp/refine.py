"""v14 incumbent search with warm continuous simplex reoptimization.

Dive from the relaxation with several fixing orders. Then try unit moves and
exchanges, reoptimizing all continuous coordinates after each move. Floating
objectives only screen proposals. The caller checks recovered points against
the original rational model and keeps the best verified incumbent.
"""
from math import inf
from random import Random
from time import monotonic

from milp.dual import solve_lp
from milp.primal import _recover


def _moves(values, seed, lo, hi, rng):
    """Move toward the root LP first, then try compensating pairs."""
    import numpy as np

    order = np.argsort(-np.abs(seed - values))
    for j in order:
        sign = 1 if values[j] <= seed[j] else -1
        yield {j: sign}
        yield {j: -sign}
    ups = [i for i in order if values[i] < hi[i]]
    downs = [i for i in order if values[i] > lo[i]]
    if ups and downs:
        for _ in range(800):
            a, b = rng.choice(ups), rng.choice(downs)
            if a != b:
                yield {a: 1, b: -1}


def _fixings(values, mode, rng):
    """Order fractional columns by confidence, ambiguity or a fixed shuffle."""
    import numpy as np

    target = np.rint(values)
    diff = abs(values - target)
    frac = np.flatnonzero(diff > 1e-7)
    if mode == 0:
        order = frac[np.argsort(diff[frac])]
    elif mode == 1:
        order = frac[np.argsort(-diff[frac])]
    elif mode in (2, 3):
        target = np.ceil(values) if mode == 2 else np.floor(values)
        order = frac[np.argsort(abs(values[frac] - target[frac]))]
    else:
        order = frac
        rng.shuffle(order)
    return order, target


def improve(p, point, end, offer):
    """Submit rational candidates to offer, which returns True on improvement."""
    if monotonic() >= end or not any(p['integer']) or (point is not None and all(p['integer'])):
        return
    import highspy
    import numpy as np

    idx = np.flatnonzero(p['integer']).astype(np.int32)
    model = solve_lp(p, end)
    if model is None:
        return
    # Reduce false positives on near-tight decimal inequalities. Exact
    # acceptance still happens outside the search, with no tolerance.
    model.setOptionValue('primal_feasibility_tolerance', 1e-10)
    lp = model.getLp()
    lo = np.ceil(np.asarray(lp.col_lower_)[idx])
    hi = np.floor(np.asarray(lp.col_upper_)[idx])
    seed = np.asarray(model.getSolution().col_value)[idx]
    if (lo > hi).any() or not np.isfinite(seed).all():
        return
    basis = model.getBasis()
    best = inf if point is None else float(p['offset'] + sum(a*b for a, b in zip(p['cost'], point)))
    rng = Random(0)
    budget = 600

    def solve(lower, upper):
        nonlocal budget
        if budget <= 0 or monotonic() >= end:
            return None
        budget -= 1
        if model.changeColsBounds(len(idx), idx, lower, upper) != highspy.HighsStatus.kOk:
            return None
        left = end - monotonic()
        if left <= 0 or model.setOptionValue('time_limit', left) != highspy.HighsStatus.kOk:
            return None
        if (model.run() == highspy.HighsStatus.kError or
                model.getModelStatus() != highspy.HighsModelStatus.kOptimal):
            return None
        values = np.asarray(model.getSolution().col_value)[idx]
        return values if np.isfinite(values).all() else None

    def take():
        nonlocal best, point
        value = model.getObjectiveValue()
        if value >= best - 1e-8:
            return
        x = _recover(p, model, end)
        if x is not None and offer(x):
            best, point = value, x

    for mode in range(8):
        if budget <= 0 or monotonic() >= end:
            break
        model.setBasis(basis)
        lower, upper = lo.copy(), hi.copy()
        values = seed
        while budget > 0 and monotonic() < end:
            order, target = _fixings(values, mode, rng)
            if not len(order):
                # The seed belongs to the root basis, not the previous dive.
                if values is not seed or solve(lo, hi) is not None:
                    take()
                break
            size = max(1, len(order) // (30 if mode == 1 else 12))
            trial = None
            while budget > 0 and monotonic() < end:
                pick = order[:size or 1]
                old_lo, old_hi = lower[pick], upper[pick]
                if not size:
                    # The preferred singleton failed. Try its other neighbor.
                    target[pick] = np.floor(values[pick]) + np.ceil(values[pick]) - target[pick]
                if (target[pick] >= old_lo).all() and (target[pick] <= old_hi).all():
                    lower[pick] = upper[pick] = target[pick]
                    trial = solve(lower, upper)
                    if trial is not None:
                        break
                    lower[pick], upper[pick] = old_lo, old_hi
                if not size:
                    break
                size //= 2
            if trial is None or model.getObjectiveValue() >= best - 1e-8:
                break
            values = trial

    if point is None or monotonic() >= end:
        return
    values = np.asarray(point, dtype=float)[idx]
    budget = 560
    if solve(values, values) is None:
        return
    cost = model.getObjectiveValue()
    for move in _moves(values, seed, lo, hi, rng):
        if budget <= 1 or monotonic() >= end:
            break
        if any(not lo[j] <= values[j]+d <= hi[j] for j, d in move.items()):
            continue
        for j, d in move.items():
            values[j] += d
        if solve(values, values) is not None and model.getObjectiveValue() < cost - 1e-8:
            cost = model.getObjectiveValue()
        else:
            for j, d in move.items():
                values[j] -= d
    # The last warm solve may have been a rejected move.
    if cost < best - 1e-8 and solve(values, values) is not None:
        take()
