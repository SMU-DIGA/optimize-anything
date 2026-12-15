"""Objective-weighted feasibility pump using continuous LP projections only."""
from math import inf
from time import monotonic

from milp.dual import solve_lp
from milp.primal import _recover


def _distance(model, n, columns):
    """Encode |x - target| by nonnegative deviations and a fixed target column."""
    import highspy
    import numpy as np

    k = len(columns)
    centers = np.arange(n, n + k, dtype=np.int32)
    if k:
        costs = np.r_[np.zeros(k), np.ones(2 * k)]
        if (
            model.addCols(3 * k, costs, np.zeros(3 * k), np.full(3 * k, inf), 0, [], [], [])
            != highspy.HighsStatus.kOk
        ):
            return None
        indices = np.column_stack((columns, centers, centers + k, centers + 2 * k)).ravel()
        if (
            model.addRows(
                k,
                np.zeros(k),
                np.zeros(k),
                4 * k,
                np.arange(0, 4 * k, 4),
                indices,
                np.tile([1.0, -1.0, 1.0, -1.0], k),
            )
            != highspy.HighsStatus.kOk
        ):
            return None
    return centers


def _optimize(model, end):
    import highspy

    remaining = end - monotonic()
    if remaining <= 0 or model.setOptionValue('time_limit', remaining) != highspy.HighsStatus.kOk:
        return False
    return (
        model.run() != highspy.HighsStatus.kError
        and model.getModelStatus() == highspy.HighsModelStatus.kOptimal
    )


def improve(p, point, end, offer):
    """Seek integral points by alternating rounding with L1 projections."""
    if monotonic() >= end or not any(p['integer']):
        return
    import highspy
    import numpy as np

    # Repeated projections on dense rows leave little time for point recovery.
    nz = sum(len(row) for _, row, _ in p['rows'])
    if nz > 120000 or (point is not None and nz > 50000):
        return
    idx = np.flatnonzero(p['integer']).astype(np.int32)
    model = solve_lp(p, end)
    if model is None:
        return
    lp = model.getLp()
    n = len(p['cost'])
    lo = np.ceil(np.asarray(lp.col_lower_)[idx])
    hi = np.floor(np.asarray(lp.col_upper_)[idx])
    seed = np.asarray(model.getSolution().col_value)[idx]
    if (lo > hi).any() or not np.isfinite(seed).all():
        return
    try:
        best = (
            inf
            if point is None
            else float(p['offset'] + sum(c * v for c, v in zip(p['cost'], point)))
        )
    except OverflowError:
        return
    if model.getObjectiveValue() >= best - 1e-8:
        return
    binary = (lo == 0) & (hi == 1)
    centers = _distance(model, n, idx[~binary])
    if centers is None:
        return
    columns = np.arange(n, dtype=np.int32)
    cost = np.asarray(lp.col_cost_)
    norm = np.linalg.norm(cost)
    if not np.isfinite(norm):
        return
    if norm > 0:
        cost = cost * (len(idx) ** 0.5 / norm)
    # Try equal penalties first, then restart with randomized binary weights.
    rng = np.random.default_rng(18)
    x = seed
    seen = set()
    repair = None
    basis = model.getBasis()
    budget = min(104, 200000 // n)
    for step in range(budget):
        if step == budget // 2:
            rng = np.random.default_rng(18)
            x = seed
            seen.clear()
            model.setBasis(basis)
        weighted = step >= budget // 2
        i = step - budget // 2 if weighted else step
        if monotonic() >= end:
            return
        target = np.clip(np.rint(x), lo, hi)
        key = target.tobytes()
        distance = abs(target - x)
        if key in seen:
            pick = np.flatnonzero(distance > 1e-7)
            if not len(pick):
                x = seed
                continue
            size = max(1, int(rng.uniform(0.1, 0.65) * len(pick)))
            selected = rng.choice(pick, size, replace=False)
            target[selected] += np.sign(x[selected] - target[selected])
            target = np.clip(target, lo, hi)
        # Escape cycles by flipping fractional coordinates, with occasional
        # additional diversification even before the first repeated target.
        if weighted and i % 10 == 9 and distance.sum() > 1e-7:
            mask = np.flatnonzero(distance > 1e-7)
            pick = rng.choice(mask, size=min(len(mask), 16), replace=False)
            target[pick] = np.clip(
                np.floor(x[pick]) + np.ceil(x[pick]) - np.rint(x[pick]), lo[pick], hi[pick]
            )
        seen.add(target.tobytes())
        # Decay the objective bias to zero. For a binary target t, the
        # variable term of |x - t| on [0,1] is (1 - 2t)x.
        alpha = 0.4 * 0.7 ** (i % 20) if i % 20 < 8 else 0
        objective = alpha * cost
        weights = rng.uniform(0.25, 2, binary.sum()) if weighted else 1.0
        objective[idx[binary]] += (1 - 2 * target[binary]) * weights
        if model.changeColsCost(n, columns, objective) != highspy.HighsStatus.kOk:
            return
        if len(centers):
            values = target[~binary]
            if (
                model.changeColsBounds(len(centers), centers, values, values)
                != highspy.HighsStatus.kOk
            ):
                return
        if not _optimize(model, end):
            return
        x = np.asarray(model.getSolution().col_value)[idx]
        if not np.isfinite(x).all():
            return
        if (abs(x - np.rint(x)) < 1e-7).all():
            # Recover continuous coordinates in the original LP with the
            # original cost. Never submit auxiliary distance variables.
            if repair is None:
                repair = solve_lp(p, end, dict(zip(idx, np.rint(x))))
                if repair is None:
                    return
            else:
                fixed = np.rint(x)
                if repair.changeColsBounds(len(idx), idx, fixed, fixed) != highspy.HighsStatus.kOk:
                    return
                if not _optimize(repair, end):
                    return
            if repair.getObjectiveValue() < best - 1e-8:
                trial = _recover(p, repair, end)
                if trial is not None and offer(trial):
                    best = repair.getObjectiveValue()
            x = seed
