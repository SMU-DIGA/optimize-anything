"""Look for a first incumbent by deciding related integer columns together.

This bounded dive is a proposal generator. No infeasibility, bound or
optimality claim leaves it. Numerical failures may end a dive early.
"""
from fractions import Fraction as F
from time import monotonic

from advance.support40 import System
from milp.dual import solve_lp
from milp.primal import _recover
from milp.verify import objective


def eligible(p):
    """Avoid diverting time from LPs, the incumbent path or unrelated models."""
    return any(lo is not None and lo == hi and len(row) > 1
               and all(p['integer'][j] for j in row)
               and any(p['lower'][j] == 0 and p['upper'][j] == 1 for j in row)
               for lo, row, hi in p['rows'])


def recover(p, model, end):
    values = model.getSolution().col_value
    point = [round(x) if flag else F(float(x)).limit_denominator(10**6)
             for flag, x in zip(p['integer'], values, strict=True)]
    try:
        objective(p, point)
        return point
    except ValueError:
        if all(p['integer']) or monotonic() >= end:
            return
    point = _recover(p, model, end)
    if point is not None:
        try:
            objective(p, point)
            return point
        except ValueError:
            return


def _intersect(lower, upper, bounds, fixed):
    # An integer LP column with e.g. [-0.2, 1.2] has two integer values.
    # The LP may have split it before the row filter fixes it as a bit.
    for j, (lo, hi) in bounds.items():
        if j in fixed:
            if not lo <= fixed[j] <= hi:
                return False
        else:
            lower[j], upper[j] = lo, hi
    return True


def first(p, end, *, level='full', max_lp=1200, stats=None, system=None):
    """Only change LP bounds. The 'off' control shares the same branching rule."""
    if monotonic() >= end or max_lp < 1:
        return
    import highspy as h
    import numpy as np

    if system is None:
        system = System(p, end)
    root = {}
    if stats is None:
        stats = {}
    stats.update(scans=0, implied=0, conflicts=0, solves=0)
    if (not system.rows or not system.close(root, None, end, level, stats)
            or monotonic() >= end):
        return
    model = solve_lp(p, end, root)
    stats['solves'] += 1
    if model is None:
        return
    lp = model.getLp()
    lo0, hi0 = np.asarray(lp.col_lower_), np.asarray(lp.col_upper_)
    integer = np.asarray(p['integer'])
    binary = integer & (lo0 == 0) & (hi0 == 1)
    priority = np.asarray(system.priority)
    cost = np.asarray(lp.col_cost_)
    n = len(cost)
    idx = np.arange(n, dtype=np.int32)
    rng = np.random.default_rng(2026)
    ok = h.HighsStatus.kOk

    def solve(fixed, bounds):
        if stats['solves'] >= max_lp or monotonic() >= end:
            return
        lower, upper = lo0.copy(), hi0.copy()
        if fixed:
            cols = np.fromiter(fixed, dtype=np.int32)
            lower[cols] = upper[cols] = np.fromiter(fixed.values(), dtype=float)
        if not _intersect(lower, upper, bounds, fixed):
            return
        if model.changeColsBounds(n, idx, lower, upper) != ok:
            return
        left = end - monotonic()
        if left <= 0 or model.setOptionValue('time_limit', model.getRunTime() + left) != ok:
            return
        stats['solves'] += 1
        if (model.run() != h.HighsStatus.kError and
                model.getModelStatus() == h.HighsModelStatus.kOptimal):
            return lower, upper

    # Stack entries refer to immutable parent states. Propagate only when
    # popping a child, never on its sibling's state.
    for attempt in range(12):
        if monotonic() >= end or (attempt and stats['solves'] >= max_lp):
            return
        if attempt == 1:
            # Drop the previous basis once. A feasibility LP can start in a
            # different part of the relaxation from a cost-optimal vertex.
            model = solve_lp(dict(p, cost=[F(0)] * n), end, root)
            stats['solves'] += 1
            if model is None:
                return
        elif attempt:
            prices = (np.zeros(n) if attempt % 3 == 1 else
                      (rng.random(n)-0.5)*binary if attempt % 3 == 2 else cost)
            if model.changeColsCost(n, idx, prices) != ok:
                return
        stack = [(root, {}, ())]
        for step in range(165):
            reuse = not step and attempt <= 1
            if not stack or monotonic() >= end or (not reuse and stats['solves'] >= max_lp):
                break
            parent, bounds, choices = stack.pop()
            fixed = parent.copy()
            if choices:
                fixed.update(choices)
                if not system.close(fixed, (j for j, _ in choices), end, level, stats):
                    continue
            if reuse:
                lower, upper = lo0, hi0
            else:
                box = solve(fixed, bounds)
                if box is None:
                    continue
                lower, upper = box
            x = np.asarray(model.getSolution().col_value)
            if not np.isfinite(x).all():
                continue
            free = np.flatnonzero(integer & (abs(x - np.rint(x)) > 1e-7) & (lower < upper))
            if not len(free):
                if attempt:
                    # Any auxiliary objective is discarded before reporting a point.
                    if model.changeColsCost(n, idx, cost) != ok:
                        return
                    values = np.rint(x)
                    trial = {j: (values[j], values[j]) for j in np.flatnonzero(integer)}
                    if solve({}, trial) is None:
                        break
                point = recover(p, model, end)
                if point is not None:
                    return point
                break

            # Prefer high LP mass on columns occurring in several short
            # equations or in one-of-many choices. Noise diversifies restarts.
            weight = 0.9*priority[free] + 2*np.minimum(x[free], 1) + 2*binary[free]
            weight += rng.random(len(free)) * (0.7 if attempt else 0.08)
            order = free[np.argsort(-weight, kind='stable')]
            j = int(order[0])
            if binary[j]:
                stack.append((fixed, bounds, ((j, 0),)))
                stack.append((fixed, bounds, ((j, 1),)))
            else:
                # Split, never misinterpret general integers as bits.
                left, right = bounds.copy(), bounds.copy()
                left[j] = lower[j], np.floor(x[j])
                right[j] = np.ceil(x[j]), upper[j]
                if np.rint(x[j]) < x[j]:
                    left, right = right, left
                stack.extend(((fixed, left, ()), (fixed, right, ())))
                continue
            # Speculate on a batch above the two individual alternatives.
            # The two children stay available if that batch is inconsistent.
            if len(order) > 32:
                picks = [(j, 1)]
                for k in order[1:min(len(order)//10, 96)]:
                    if binary[k] and x[k] > 0.35:
                        picks.append((int(k), 1))
                if len(picks) > 1:
                    stack.append((fixed, bounds, picks))
