"""Complement block optimization with LP refits when responses are coupled.

Only continuous LP models reach HiGHS. All floating rankings, pruning and
limits affect discovery only. No bound, proof or negative claim is exported.
"""
from math import ceil, floor
from time import monotonic

from advance.search40 import recover
from milp.dual import solve_lp
from milp.verify import objective


def improve(p, point, end, *, limit=1600, stats=None):
    if monotonic() >= end or point is None or all(p['integer']) or not any(p['integer']) or limit < 1:
        return
    import highspy as h
    import numpy as np

    best = objective(p, point)
    model = solve_lp(p, end)
    if stats is None:
        stats = {}
    stats['solves'] = 1
    if model is None or model.getObjectiveValue() >= float(best)-1e-8:
        return
    idx = np.flatnonzero(p['integer']).astype(np.int32)
    n = len(idx)
    lp = model.getLp()
    lb = np.ceil(np.asarray(lp.col_lower_)[idx])
    ub = np.floor(np.asarray(lp.col_upper_)[idx])
    root = np.asarray(model.getSolution().col_value)[idx]
    if (lb > ub).any() or not np.isfinite(root).all():
        return
    # Include continuous costs implicitly, through the relaxation's response
    # to changes in the integer pattern. The incumbent remains available.
    center = np.rint(np.asarray(point, dtype=float)[idx])
    if not np.isfinite(center).all():
        return
    rng = np.random.default_rng(41)
    answer = None
    ok = h.HighsStatus.kOk
    for k in range(32):
        if stats['solves'] >= limit or monotonic() >= end:
            break
        disagreement = np.minimum(1, abs(root-center))
        active = np.flatnonzero(disagreement > 1e-7)
        if k == 0:
            # The first subproblem keeps every root / incumbent disagreement.
            free = active
        else:
            # Include agreement columns too. They may be needed to compensate
            # for moving a switch whose LP value differs from its integer value.
            width = (16, 32, 64, 128)[k % 4]
            score = rng.random(n) * (disagreement + (0.15 if k % 3 else 0.75))
            free = np.argsort(-score)[:width]
        lower, upper = center.copy(), center.copy()
        lower[free], upper[free] = lb[free], ub[free]
        stack = [(lower, upper)]
        for _ in range(400 if not k else 96):
            if not stack or monotonic() >= end or stats['solves'] >= limit:
                break
            lo, hi = stack.pop()
            if model.changeColsBounds(n, idx, lo, hi) != ok:
                continue
            left = end-monotonic()
            if left <= 0 or model.setOptionValue('time_limit', model.getRunTime()+left) != ok:
                break
            stats['solves'] += 1
            if (model.run() == h.HighsStatus.kError or
                    model.getModelStatus() != h.HighsModelStatus.kOptimal or
                    model.getObjectiveValue() >= float(best)-1e-8):
                continue
            x = np.asarray(model.getSolution().col_value)[idx]
            if not np.isfinite(x).all():
                continue
            frac = np.flatnonzero((abs(x-np.rint(x)) > 1e-7) & (lo < x) & (x < hi))
            if not len(frac):
                proposal = recover(p, model, end)
                if proposal is not None:
                    value = objective(p, proposal)
                    if value < best:
                        best, answer = value, proposal
                        center = np.rint(np.asarray(proposal, dtype=float)[idx])
                continue
            # Prefer changing a switch before rerouting its dependent columns.
            priority = abs(x[frac]-np.rint(x[frac])) + 0.3 * disagreement[frac]
            j = frac[np.argmax(priority + (rng.random(len(frac))*0.2 if k else 0))]
            below, above = hi.copy(), lo.copy()
            below[j], above[j] = floor(x[j]), ceil(x[j])
            children = [(lo, below), (above, hi)]
            if (center[j] >= above[j] if k % 2 else x[j]-below[j] < 0.5):
                children.reverse()
            stack.extend(children)
        if not stack and len(free) == n:
            break
    return answer
