"""Large sparse integer models. Reuse continuous simplex bases between batches of fixes."""
from contextlib import suppress
from fractions import Fraction as F
from math import isfinite
from time import monotonic

from milp import dual, primal, repair18
from milp.verify import bound, objective


def _fit(p, model, end, offer):
    values = model.getSolution().col_value
    if not all(map(isfinite, values)):
        return False
    fitted = [round(x) if d else F(x).limit_denominator(10**6)
              for d, x in zip(p['integer'], values)]
    if offer(fitted):
        return True
    if not all(p['integer']) and monotonic() < end:
        return offer(primal._recover(p, model, end))
    return False


def _batch(p, model, end, offer):
    """Commit only feasible LP batches. Roll back and try smaller groups or the other side."""
    import highspy as h
    import numpy as np

    idx = np.flatnonzero(p['integer']).astype(np.int32)
    lp = model.getLp()
    lo = np.ceil(np.asarray(lp.col_lower_)[idx])
    hi = np.floor(np.asarray(lp.col_upper_)[idx])
    if (lo > hi).any():
        return
    basis = model.getBasis()
    seed = np.array(model.getSolution().col_value)[idx]
    if not basis.valid or not np.isfinite(seed).all():
        return
    ok = h.HighsStatus.kOk
    # A systematic rounding direction helps binary covering and packing rows.
    for rounding in (np.rint, np.ceil, np.floor):
        if monotonic() >= end or model.changeColsBounds(len(idx), idx, lo, hi) != ok:
            return
        if model.setBasis(basis) != ok:
            return
        values = seed
        fixed = np.zeros(len(idx), dtype=bool)
        for _ in range(100):
            if monotonic() >= end:
                return
            target = np.clip(rounding(values), lo, hi)
            free = np.flatnonzero(~fixed & (abs(values-np.rint(values)) > 1e-7))
            if not len(free):
                return
            order = free[np.argsort(abs(values[free]-target[free]), kind='stable')]
            size = len(order)
            accepted = False
            while size >= 0 and monotonic() < end:
                pick = order[:max(1, size)]
                goal = target[pick]
                if size == 0:
                    goal = np.floor(values[pick]) + np.ceil(values[pick]) - goal
                    if (goal < lo[pick]).any() or (goal > hi[pick]).any():
                        break
                if model.changeColsBounds(len(pick), idx[pick], goal, goal) != ok:
                    return
                # The solver's time limit is cumulative across reoptimizations.
                if repair18._optimize(model, end + model.getRunTime()):
                    fixed[pick] = True
                    values = np.asarray(model.getSolution().col_value)[idx]
                    if not np.isfinite(values).all():
                        return
                    if (abs(values-np.rint(values)) <= 1e-7).all():
                        if _fit(p, model, end, offer):
                            return
                        break
                    accepted = True
                    break
                if model.changeColsBounds(len(pick), idx[pick], lo[pick], hi[pick]) != ok:
                    return
                size = size//2 if size else -1
            if not accepted:
                break


def solve(p, end):
    """Keep verified box prices even if the relaxation or the primal dives fail."""
    now = monotonic()
    prices = [0]*len(p['rows'])
    lower = bound(p, prices)
    result = dict(point=None, prices=None if lower is None else ['0']*len(prices))
    point = cost = None

    def offer(x):
        nonlocal cost, point
        if x is None or monotonic() >= end:
            return False
        try:
            value = objective(p, x)
            if cost is not None and cost <= value:
                return False
            tokens = list(map(str, x))
            if max(map(len, tokens)) > 2048:
                return False
            point, cost = x, value
            result['point'] = tokens
            return True
        except ValueError:
            return False

    def price(y):
        nonlocal lower
        value = bound(p, y)
        if value is not None and (lower is None or value > lower):
            tokens = list(map(str, y))
            if max(map(len, tokens)) <= 2048:
                lower = value
                result['prices'] = tokens
        return value

    # Start with common box corners. Every row is still checked exactly.
    offer([0]*len(p['cost']))
    for endpoints in (p['lower'], p['upper']):
        if None not in endpoints and any(endpoints):
            offer(endpoints)
    model = dual.solve_lp(p, min(end, now+2.1))
    if model is not None:
        sol = model.getSolution()
        if sol.dual_valid and all(map(isfinite, sol.row_dual)) and monotonic() < end:
            with suppress(ValueError, ArithmeticError):
                y = dual._rationalize(p['rows'], sol.row_dual)
                if price(y) is None and monotonic() < end:
                    scaled = dual._rescale(p, y)
                    if scaled is not None:
                        price(scaled)
    elif monotonic() < end:
        model = dual.solve_lp(dict(p, cost=[F(0)]*len(p['cost'])), min(end, monotonic()+1.0))
    if model is not None and monotonic() < end:
        with suppress(ValueError, ArithmeticError):
            _fit(p, model, end, offer)
            if cost is None or cost != lower:
                _batch(p, model, min(end, monotonic()+2.1), offer)
    if monotonic() < end and (point is None or cost != lower):
        with suppress(ValueError, ArithmeticError):
            repair18.improve(p, point, end, offer)
    return result if point is not None or lower is not None else None
