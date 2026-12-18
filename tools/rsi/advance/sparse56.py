"""Continuous LP proposals and exact optimization along sparse price rays.

The optimizer receives no model identity or reference answer. Only the original
row prices and/or a primal vector leave this module for independent replay.
"""
from contextlib import suppress
from fractions import Fraction as F
from math import ceil, floor, isfinite, lcm
from time import monotonic

from advance import clock
from advance.exact56 import bound, objective
from milp import dual, primal

MAX_LP_CALLS = 128


def _denominator(p, weights, end):
    """Scale active rational data to integers, limiting the size of products."""
    d = 1
    for field in ('cost', 'lower', 'upper'):
        for value in p[field]:
            if value is not None:
                d = lcm(d, value.denominator)
                if d.bit_length() > 128:
                    return None
    for w, (lo, row, hi) in zip(weights, p['rows'], strict=True):
        if not w:
            continue
        endpoint = lo if w > 0 else hi
        if endpoint is None or monotonic() >= end:
            return None
        d = lcm(d, endpoint.denominator)
        if d.bit_length() > 128:
            return None
        for a in row.values():
            d = lcm(d, a.denominator)
            if d.bit_length() > 128:
                return None
    return d


def best_scale(p, weights, end):
    """Maximize the raw box bound for prices t * weights, t >= 0.

    For v = A^T weights, column j contributes min (c_j - t v_j) x_j.
    Finite boxes produce a concave hinge with derivative drop
    |v_j| (upper_j - lower_j) at c_j / v_j. Infinite endpoints instead
    restrict the feasible interval for t. Scan the sorted positive hinges
    for the first nonpositive right derivative and project onto that interval.
    All slopes use the same integer scale d^2. No objective offset or integer
    rounding is needed here since both preserve the order of bounds.

    Return None if no finite bound is found within the work limits.
    """
    if monotonic() >= end or not all(type(w) is int for w in weights):
        return None
    d = _denominator(p, weights, end)
    if d is None:
        return None

    def scaled(x):
        return x.numerator * (d // x.denominator)

    slope = 0
    v = [0] * len(p['cost'])
    for w, (lo, row, hi) in zip(weights, p['rows'], strict=True):
        if not w:
            continue
        if monotonic() >= end:
            return None
        slope += d * w * scaled(lo if w > 0 else hi)
        for j, a in row.items():
            v[j] += w * scaled(a)

    low, high = F(0), None
    drops = {}
    for j, a in enumerate(v):
        if j % 2048 == 0 and monotonic() >= end:
            return None
        c = scaled(p['cost'][j])
        lo, hi = p['lower'][j], p['upper'][j]
        if lo is None or hi is None:
            if not a:
                if (lo is None and c > 0) or (hi is None and c < 0):
                    return None
                continue
            t = F(c, a)
            if (lo is None and a > 0) or (hi is None and a < 0):
                low = max(low, t)
            if (lo is None and a < 0) or (hi is None and a > 0):
                high = t if high is None else min(high, t)
            if high is not None and high < low:
                return None
            # A free column has zero reduced cost on the entire feasible set.
            if lo is not None or hi is not None:
                slope -= a * scaled(lo if lo is not None else hi)
        elif a:
            slope -= a * scaled(lo if c > 0 or (not c and a < 0) else hi)
            if c * a > 0 and lo != hi:
                t = F(c, a)
                drops[t] = drops.get(t, 0) + abs(a) * (scaled(hi) - scaled(lo))
    if slope <= 0 or low == high:
        return low
    # Cap exact sorting work on dense distinct-cost objectives. Discarding
    # a proposal here leaves the zero-price fallback intact.
    if monotonic() + len(drops) * 0.000008 >= end:
        return None
    for t in sorted(drops):
        if monotonic() >= end:
            return None
        if high is not None and t >= high:
            return high
        slope -= drops[t]
        if slope <= 0:
            return max(low, t)
    # A strictly increasing unbounded ray would imply infeasibility. Emit
    # a finite price only, never an infeasibility claim.
    return high if high is not None else max(low, F(1))


def _prices(p, values, end):
    if len(values) != len(p['rows']) or not all(map(isfinite, values)):
        return None
    # One grid preserves exact cancellations for many repeating LP prices.
    # The line search absorbs the arbitrary scale of this integer direction.
    grid = 10**8 * 9 * 7 * 11 * 13
    weights = [0 if (y > 0 and lo is None) or (y < 0 and hi is None)
               else round(y * grid)
               for y, (lo, _, hi) in zip(values, p['rows'], strict=True)]
    if not any(weights):
        return None
    scale = best_scale(p, weights, end)
    if not scale or monotonic() >= end:
        return None
    return [w * scale if w else 0 for w in weights]


def _relax(p, end, stats):
    """Keep intermediate simplex directions, even if the LP timed out."""
    if monotonic() >= end:
        return None
    import highspy as h

    model = h.Highs()
    for name, value in [('output_flag', False), ('threads', 1), ('parallel', 'off'),
                        ('solver', 'simplex'), ('presolve', 'off')]:
        if model.setOptionValue(name, value) != h.HighsStatus.kOk:
            return None
    # No integer columns or MIP search. Leaving presolve off keeps the
    # intermediate dual vectors in the original row space.
    lp = dual._relaxation(p, None)
    if monotonic() >= end or model.passModel(lp) == h.HighsStatus.kError:
        return None
    remaining = end - monotonic()
    if remaining <= 0 or model.setOptionValue('time_limit', remaining) != h.HighsStatus.kOk:
        return None
    stats['lp_calls'] = stats.get('lp_calls', 0) + 1
    if model.run() == h.HighsStatus.kError:
        return None
    return model


def _round(p, values):
    """Snap integer coordinates and restore active continuous endpoints."""
    x = []
    for j, v in enumerate(values):
        lo, hi = p['lower'][j], p['upper'][j]
        if p['integer'][j]:
            x.append(round(v))
        elif lo is not None and v == float(lo):
            x.append(lo)
        elif hi is not None and v == float(hi):
            x.append(hi)
        else:
            x.append(F(v).limit_denominator(10**6))
    return x


def _prefix(p, values, end):
    """Find the cheapest feasible prefix in descending LP order on binary boxes.

    Row activity changes only when a column in that row enters the prefix.
    Record changes to the number of violated rows at those positions. A single
    scan then evaluates all n + 1 prefixes, even for signed or ranged rows.
    """
    n = len(values)
    order = sorted(range(n), key=values.__getitem__, reverse=True)
    position = [0] * n
    for k, j in enumerate(order, 1):
        position[j] = k
    changes = [0] * (n + 1)
    for lo, row, hi in p['rows']:
        if monotonic() >= end:
            return None
        d = 1
        for a in row.values():
            d = lcm(d, a.denominator)
            if d.bit_length() > 128:
                return None
        left = None if lo is None else ceil(lo * d)
        right = None if hi is None else floor(hi * d)
        bad = (left is not None and left > 0) or (right is not None and right < 0)
        changes[0] += bad
        total = 0
        for j in sorted(row, key=position.__getitem__):
            a = row[j]
            total += a.numerator * (d // a.denominator)
            new = (left is not None and total < left) or (right is not None and total > right)
            changes[position[j]] += new - bad
            bad = new
    best = None
    violations = cost = 0
    for k, delta in enumerate(changes):
        if k % 2048 == 0 and monotonic() >= end:
            return None
        violations += delta
        if k:
            cost += p['cost'][order[k - 1]]
        if not violations and (best is None or cost < best):
            best, size = cost, k
    return None if best is None else [int(i <= size) for i in position]


def _dive(p, model, end, stats, offer, recover, free=None, restarts=False, root=None, incumbent=None):
    """Fix the most confident fractional variables, shrinking failed batches.

    Only a continuous relaxation is reoptimized. Neither duals nor a failure
    of a restricted LP can be used to draw conclusions on the original model.

    With restarts, keep diving from the root until the deadline. Each restart
    rounds every fractional value up with a probability equal to its fraction,
    and a cost row admits only points cheaper than the incumbent.
    """
    import highspy as h
    import numpy as np

    def random_modes():
        rng = np.random.default_rng(58)
        while True:
            stats['restarts'] = stats.get('restarts', 0) + 1
            yield lambda x: np.floor(x) + (rng.random(len(x)) < x - np.floor(x))

    limit = float('inf') if restarts else clock.work(MAX_LP_CALLS)

    idx = (np.flatnonzero(p['integer']).astype(np.int32) if free is None
           else np.asarray(free, dtype=np.int32))
    lo = np.array([-np.inf if p['lower'][j] is None else float(p['lower'][j]) for j in idx])
    hi = np.array([np.inf if p['upper'][j] is None else float(p['upper'][j]) for j in idx])
    if (np.ceil(lo) > np.floor(hi)).any():
        return
    seed, basis = root or (model.getSolution().col_value, model.getBasis())
    if not basis.valid:
        return
    cut = None
    if restarts:
        # Append the cost row at the root, so the stored basis keeps its shape.
        priced = np.flatnonzero([bool(c) for c in p['cost']]).astype(np.int32)
        if (model.changeColsBounds(len(idx), idx, lo, hi) != h.HighsStatus.kOk
                or model.setBasis(basis) != h.HighsStatus.kOk):
            return
        if len(priced) and incumbent is not None:
            weights = np.array([float(p['cost'][j]) for j in priced])
            remaining = end - monotonic()
            if (remaining <= 0 or model.addRow(-h.kHighsInf, h.kHighsInf, len(priced), priced, weights)
                    != h.HighsStatus.kOk or model.setOptionValue(
                        'time_limit', remaining + model.getRunTime()) != h.HighsStatus.kOk):
                return
            stats['lp_calls'] += 1
            if (model.run() == h.HighsStatus.kError
                    or model.getModelStatus() != h.HighsModelStatus.kOptimal):
                return
            seed, basis, cut = model.getSolution().col_value, model.getBasis(), model.getNumRow() - 1
            if not basis.valid or not all(map(isfinite, seed)):
                return
    for mode in random_modes() if restarts else (np.rint, np.ceil, np.floor):
        if monotonic() >= end or stats['lp_calls'] >= limit:
            return
        if (model.changeColsBounds(len(idx), idx, lo, hi) != h.HighsStatus.kOk
                or model.setBasis(basis) != h.HighsStatus.kOk):
            return
        if cut is not None and (value := incumbent()) is not None:
            # Ask for a relative gain of at least 1e-4. Exact acceptance decides.
            value = float(value - p['offset'])
            if model.changeRowBounds(cut, -h.kHighsInf, value - 1e-4 * max(1.0, abs(value))) != h.HighsStatus.kOk:
                return
        fixed = np.zeros(len(idx), dtype=bool)
        values = seed
        while monotonic() < end:
            x = np.asarray(values)[idx]
            fractional = np.flatnonzero(~fixed & (abs(x - np.rint(x)) > 1e-7))
            if not len(fractional):
                found = offer(_round(p, values))
                if not found and recover and monotonic() < end:
                    found = offer(primal._recover(p, model, end))
                if not restarts:
                    return
                stats['restart_points'] = stats.get('restart_points', 0) + bool(found)
                break
            target = np.clip(mode(x), np.ceil(lo), np.floor(hi))
            order = fractional[np.argsort(abs(x[fractional] - target[fractional]), kind='stable')]
            size = len(order)
            while size >= 0 and monotonic() < end:
                if stats['lp_calls'] >= limit:
                    return
                batch = order[:max(1, size)]
                goal = target[batch]
                if size == 0:
                    goal = np.floor(x[batch]) + np.ceil(x[batch]) - goal
                    if (goal < lo[batch]).any() or (goal > hi[batch]).any():
                        size = -1
                        break
                if model.changeColsBounds(len(batch), idx[batch], goal, goal) != h.HighsStatus.kOk:
                    return
                # HiGHS measures elapsed time cumulatively across runs.
                remaining = end - monotonic()
                if remaining <= 0 or model.setOptionValue(
                        'time_limit', remaining + model.getRunTime()) != h.HighsStatus.kOk:
                    return
                stats['lp_calls'] += 1
                if model.run() == h.HighsStatus.kError:
                    return
                if model.getModelStatus() == h.HighsModelStatus.kOptimal:
                    fixed[batch] = True
                    values = model.getSolution().col_value
                    if not all(map(isfinite, values)):
                        return
                    break
                if model.changeColsBounds(len(batch), idx[batch], lo[batch], hi[batch]) != h.HighsStatus.kOk:
                    return
                size = size // 2 if size else -1
            if size < 0:
                break


def restart(p, end, stats, offer, value=None):
    """v58. Random rounding dives from the root relaxation until the deadline."""
    import highspy as h

    best = [value]

    def accept(x):
        if not offer(x):
            return False
        best[0] = objective(p, x)
        return True

    stats.update(ran=True, lp_calls=0)
    model = _relax(p, end, stats)
    if model is None or monotonic() >= end or model.getModelStatus() != h.HighsModelStatus.kOptimal:
        return
    values = model.getSolution().col_value
    n = len(p['cost'])
    if len(values) != n or not all(map(isfinite, values)):
        return
    nz = sum(len(row) for _, row, _ in p['rows'])
    recover = nz <= 120000 and 0 < n - sum(p['integer']) <= 1024
    _dive(p, model, end, stats, accept, recover, restarts=True, incumbent=lambda: best[0])


def solve(p, end, stats, *, seed=None):
    """Recover exact witnesses under an absolute deadline, reserving replay time."""
    if monotonic() >= end:
        return None
    stats.update(ran=True, ray=False)
    n, m = len(p['cost']), len(p['rows'])
    nz = sum(len(row) for _, row, _ in p['rows'])
    end -= min(1.5, 0.08 + 0.0000005 * nz + 0.000005 * (m + n))
    lower = bound(p, [0] * m)
    result = dict(point=None, prices=None if lower is None else ['0'] * m)
    cost = None

    def offer(x):
        nonlocal cost
        if x is None or monotonic() >= end:
            return False
        try:
            value = objective(p, x)
        except ValueError:
            return False
        if cost is not None and value >= cost:
            return False
        tokens = list(map(str, x))
        if max(map(len, tokens)) > 128:
            return False
        cost, result['point'] = value, tokens
        return True

    if any(p['integer']) and monotonic() < end:
        from advance import start61
        if offer(seed):
            stats['construction'] = 'capacity'
        if lower is None:
            with suppress(ValueError, ArithmeticError):
                prices = start61.single_price(p, min(end, monotonic()+0.45))
                if prices is not None:
                    tokens = list(map(str, prices))
                    if max(map(len, tokens)) <= 128:
                        value = bound(p, prices)
                        if value is not None:
                            lower, result['prices'] = value, tokens
                            stats['single_price'] = True
        if (cost is None or cost != lower) and monotonic() < end:
            if offer(start61.close_choices(p, min(end, monotonic()+0.4))):
                stats['construction'] = 'implications'

    for corner in (p['lower'], p['upper']):
        if monotonic() >= end or cost is not None and cost == lower:
            break
        if None not in corner:
            offer(corner)
    if cost is None and monotonic() < end and (None in p['lower'] or any(p['lower'])):
        offer([0] * n)
    model = None
    if cost is None or cost != lower:
        with suppress(ValueError, ArithmeticError, RuntimeError):
            reserve = 0.35 + 0.0000008 * nz + 0.000005 * (m + n)
            model = _relax(p, min(monotonic() + 4.0, end - reserve), stats)
            if model is not None and monotonic() < end:
                sol = model.getSolution()
                root = (sol.col_value, model.getBasis()) if clock.SCALE > 1 else None
                prices = _prices(p, sol.row_dual, end)
                if prices is not None and monotonic() < end:
                    value = bound(p, prices)
                    if value is not None and (lower is None or value > lower):
                        tokens = list(map(str, prices))
                        if max(map(len, tokens)) <= 128:
                            lower, result['prices'] = value, tokens
                            stats['ray'] = True
                if (monotonic() < end and len(sol.col_value) == n
                        and all(map(isfinite, sol.col_value))):
                    offer(_round(p, sol.col_value))
                    if cost is None and any(p['integer']) and monotonic() + 0.08 < end:
                        from advance import project57
                        project57.attempt(p, min(end, monotonic() + 1.6), stats, offer,
                                          sol.col_value if sol.value_valid else None)
                    if sol.value_valid and (cost is None or cost != lower):
                        recover = nz <= 120000 and 0 < n - sum(p['integer']) <= 1024
                        _dive(p, model, min(end, monotonic() + 2.4), stats, offer, recover)
                    if ((cost is None or cost != lower)
                            and monotonic() + 0.0000006 * nz + 0.000003 * n < end
                            and all(p['integer']) and all(v == 0 for v in p['lower'])
                            and all(v == 1 for v in p['upper'])):
                        if offer(_prefix(p, sol.col_value, end)):
                            stats['prefix'] = True
                    # v58. A longer limit keeps searching from the same root.
                    if (clock.SCALE > 1 and sol.value_valid and any(p['integer'])
                            and (cost is None or cost != lower) and monotonic() + 0.05 < end):
                        recover = nz <= 120000 and 0 < n - sum(p['integer']) <= 1024
                        _dive(p, model, end, stats, offer, recover, restarts=True, root=root,
                              incumbent=lambda: cost)
    if not any(p['integer']) and (cost is None or cost != lower) and monotonic() < end:
        # Keep partial witnesses if we cannot certify the large simplex basis.
        from advance import lp, uniform59
        if model is not None and nz <= 500_000:
            import highspy
            if model.getModelStatus() == highspy.HighsModelStatus.kOptimal:
                proof, _ = lp.basis_proof(p, model, end, 25)
                if proof is not None:
                    stats['recovery'] = 'basis'
                    return proof
        if cost is None and offer(uniform59.point(p, end)):
            stats['recovery'] = 'equal_shares'
    return result if cost is not None or lower is not None else None
