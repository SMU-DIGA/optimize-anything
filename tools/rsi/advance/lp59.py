"""Recover continuous LP witnesses when an optimal simplex basis does not replay.

Only original rational data enter the acceptance tests. All modified LPs
and their floating-point statuses serve solely to propose candidates.
"""
from contextlib import suppress
from fractions import Fraction as F
from heapq import heapify, heappop, heappush
from math import isfinite
from time import monotonic

from advance import exact56, lp, uniform59
from lp16 import recover

_GRID = 10**12
_FAILURES = (ArithmeticError, ValueError, RuntimeError)


def _run(model, end):
    """HiGHS counts time across successive runs on the same model."""
    import highspy as h
    remaining = end - monotonic()
    return (remaining > 0
            and model.setOptionValue('time_limit', model.getRunTime() + remaining) == h.HighsStatus.kOk
            and model.run() != h.HighsStatus.kError and monotonic() < end)


def _rescale(p, model, end):
    """Magnify small primal violations while preserving the candidate basis indices."""
    import highspy as h
    import numpy as np
    trial = h.Highs()
    for key, value in [('output_flag', False), ('threads', 1), ('parallel', 'off'),
                       ('solver', 'simplex'), ('primal_feasibility_tolerance', 1e-10),
                       ('dual_feasibility_tolerance', 1e-10)]:
        if trial.setOptionValue(key, value) != h.HighsStatus.kOk:
            return None
    data = model.getLp()
    for field in ('row_lower_', 'row_upper_', 'col_lower_', 'col_upper_'):
        setattr(data, field, np.asarray(getattr(data, field)) * 256)
    if (trial.passModel(data) == h.HighsStatus.kError
            or trial.setBasis(model.getBasis()) != h.HighsStatus.kOk
            or not _run(trial, end) or trial.getModelStatus() != h.HighsModelStatus.kOptimal):
        return None
    pair = recover.reconstruct(p, trial.getBasis(), end)
    proof = recover.certified(p, pair)
    return proof if lp._fits(proof, 8192) and monotonic() < end else None


def _prices(p, model, end, *, margin=1e-9, grid=_GRID):
    """Ask for slack in one-sided reduced costs before rounding the prices.

    A tiny negative residual on a lower-only column can destroy the entire
    bound. Decreasing its proposal cost gives room for rounding. Skip zero
    cost columns that can increase forever without meeting any row limit.
    """
    import highspy as h
    import numpy as np
    n = len(p['cost'])
    norm, limited = [1.0] * n, [False] * n
    for lo, row, hi in p['rows']:
        if monotonic() >= end:
            return None
        for j, a in row.items():
            norm[j] += abs(float(a))
            if (hi if a > 0 else lo) is not None:
                limited[j] = True
    costs = np.array(p['cost'], dtype=float)
    for j, (lo, hi) in enumerate(zip(p['lower'], p['upper'], strict=True)):
        if lo is not None and hi is None and (limited[j] or costs[j]):
            costs[j] -= margin * norm[j]
    if (model.changeColsCost(n, np.arange(n, dtype=np.int32), costs) != h.HighsStatus.kOk
            or not _run(model, end)):
        return None
    return [0 if (lo if v > 0 else hi) is None else F(round(v * grid), grid)
            for v, (lo, _, hi) in zip(model.getSolution().row_dual, p['rows'], strict=True)]


def _correct(rows, rhs, x, end, work=500_000):
    """Sparse elimination for rectangular A dx = b - A x. Free corrections stay zero."""
    columns = {}
    for i, row in rows.items():
        for j in row:
            columns.setdefault(j, set()).add(i)
    queue = [(len(row), i) for i, row in rows.items()]
    heapify(queue)
    pivots = []
    while rows:
        if monotonic() >= end:
            return None
        size, i = heappop(queue)
        if i not in rows or size != len(rows[i]):
            continue
        row, b = rows.pop(i), rhs.pop(i)
        if not row:
            if b:
                return None
            continue
        # Prefer sparse pivots, but avoid dividing by a tiny coefficient.
        largest = max(map(abs, row.values()))
        j = min((j for j in row if 10 * abs(row[j]) >= largest),
                key=lambda j: (len(columns[j]), -abs(row[j]), j))
        a = row.pop(j)
        affected = columns.pop(j)
        work -= size * len(affected)
        if work < 0:
            return None
        for k in row:
            columns[k].remove(i)
        for r in sorted(affected - {i}):
            if monotonic() >= end:
                return None
            other = rows[r]
            z = F(other.pop(j), a)
            rhs[r] -= z * b
            if not recover.small(rhs[r]):
                return None
            for k, v in row.items():
                w = other.get(k, 0) - z * v
                if not recover.small(w):
                    return None
                if w:
                    columns[k].add(r)
                    other[k] = w
                else:
                    columns[k].remove(r)
                    del other[k]
            heappush(queue, (len(other), r))
        pivots.append((j, a, b, row))
    delta = [F(0)] * len(x)
    for j, a, b, row in reversed(pivots):
        if monotonic() >= end:
            return None
        delta[j] = F(b - sum(v * delta[k] for k, v in row.items()), a)
        if not recover.small(delta[j]):
            return None
    return [v + d for v, d in zip(x, delta, strict=True)]


def project(p, values, end, *, seed=None, grid=_GRID, snap=1e-8):
    """Snap nearby box endpoints, repair tight rows, then check every original row."""
    if (monotonic() >= end or len(values) != len(p['cost'])
            or any(p['integer']) or not all(map(isfinite, values))):
        return None

    def endpoint(v, lo, hi):
        if lo is not None and v <= float(lo) + snap:
            return lo
        if hi is not None and v >= float(hi) - snap:
            return hi

    free, x = set(), []
    for j, v in enumerate(values):
        bound = endpoint(v, p['lower'][j], p['upper'][j])
        if bound is None:
            free.add(j)
            bound = F(round((v if seed is None else seed[j]) * grid), grid)
        x.append(bound)
    rows, rhs = {}, {}
    for i, (lo, row, hi) in enumerate(p['rows']):
        if monotonic() >= end:
            return None
        target = endpoint(sum(float(a) * values[j] for j, a in row.items()), lo, hi)
        if target is not None:
            activity = exact56._dot(row.items(), x)
            if activity is None:
                return None
            rhs[i] = target - activity
            rows[i] = {j: a for j, a in row.items() if j in free}
    point = _correct(rows, rhs, x, end)
    if point is not None and monotonic() < end:
        with suppress(ValueError):
            exact56.objective(p, point)
            return point if monotonic() < end else None


def _interior(p, model, target, end, *, aim=None):
    """Find an interior point in a narrow objective slice, without crossover."""
    import highspy as h
    import numpy as np
    n = len(p['cost'])
    indices = np.arange(n, dtype=np.int32)
    cap = target + (1e-5 if aim is None else 1e-7) * max(1, abs(target)) - float(p['offset'])
    if (not isfinite(cap)
            or model.addRow(-np.inf, cap, n, indices, np.array(p['cost'], dtype=float)) == h.HighsStatus.kError
            or model.changeColsCost(n, indices, np.zeros(n)) != h.HighsStatus.kOk):
        return None
    for key, value in [('solver', 'ipm'), ('run_crossover', 'off'), ('presolve', 'off')]:
        if model.setOptionValue(key, value) != h.HighsStatus.kOk:
            return None
    now = monotonic()
    if _run(model, now + (end - now) * 0.65):
        center = model.getSolution().col_value
        if aim is None:
            return project(p, center, end)
        return _polish(p, center, aim, end)


def _polish(p, center, aim, end):
    """Keep the interior active set while approaching the cheaper simplex point."""
    if len(aim) != len(center) or not all(map(isfinite, aim)):
        return None
    # Inactive constraints may be very close to tight at the vertex. Back
    # away if rational correction crosses any original row or column limit.
    for share in (1e-5, 1e-3, 1):
        if monotonic() >= end:
            break
        seed = [v + share * (u - v) for u, v in zip(center, aim)] if share < 1 else None
        point = project(p, center, end, seed=seed, grid=10**15, snap=1e-10)
        if point is not None:
            return point


def _tight_point(p, model, target, aim, end):
    """Work on a copy so failure cannot leave an extra row in the fallback."""
    import highspy as h
    trial = h.Highs()
    for key, value in [('output_flag', False), ('threads', 1), ('parallel', 'off'),
                       ('primal_feasibility_tolerance', 1e-10), ('dual_feasibility_tolerance', 1e-10)]:
        if trial.setOptionValue(key, value) != h.HighsStatus.kOk:
            return None
    if trial.passModel(model.getLp()) != h.HighsStatus.kError:
        return _interior(p, trial, target, end, aim=aim)


def fallback(p, model, rejected, end, *, tighten=False):
    """Keep either endpoint independently, including a finite box bound on timeout."""
    if any(p['integer']) or monotonic() >= end:
        return None
    if model is not None and rejected:
        with suppress(*_FAILURES):
            proof = _rescale(p, model, min(end, monotonic() + 1.5))
            if proof is not None:
                return proof
    prices = [0] * len(p['rows'])
    lower = exact56.bound(p, prices)
    point = None
    if model is not None and monotonic() < end:
        target = model.getObjectiveValue()
        aim = model.getSolution().col_value if tighten else None
        settings = [(1e-13, 10**15), (1e-9, _GRID)] if tighten else [(1e-9, _GRID)]
        for margin, grid in settings:
            with suppress(*_FAILURES):
                proposed = _prices(p, model, min(end, monotonic() + 1.0), margin=margin, grid=grid)
                if proposed is not None:
                    value = exact56.bound(p, proposed)
                    if value is not None and (lower is None or value > lower):
                        lower, prices = value, proposed
                        break
        if tighten and monotonic() < end:
            with suppress(*_FAILURES):
                point = _tight_point(p, model, target, aim, monotonic() + 0.65 * (end - monotonic()))
        if point is None and monotonic() < end:
            with suppress(*_FAILURES):
                point = _interior(p, model, target, end)
    if point is None:
        point = uniform59.point(p, end)
    evidence = dict(prices=list(map(str, prices)) if lower is not None else None, point=None)
    if point is not None:
        attempt = dict(point=list(map(str, point)), prices=evidence['prices'] or [])
        if lp._fits(attempt, 8192):
            evidence['point'] = attempt['point']
    return evidence if lower is not None or evidence['point'] is not None else None
