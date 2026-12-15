"""Deterministic LP diving and exact incumbent recovery for sparse MILPs.

All LPs are continuous. Each dive fixes some integer coordinates, backing
off on infeasible batches. Failure of a dive never establishes infeasibility.
Only a point accepted on the original rational model leaves this module.
"""
from fractions import Fraction as F
from math import ceil, floor, isfinite
from time import monotonic

from milp.dual import solve_lp
from milp.verify import objective


def _parity(p):
    """Solve binary equalities modulo two, then fill private even slacks."""
    if not all(p['integer']):
        return None
    bits = {j for j, (lo, hi) in enumerate(zip(p['lower'], p['upper']))
            if lo == 0 and hi == 1}
    pivots, slacks = {}, {}
    for lo, row, hi in p['rows']:
        if lo is None or lo != hi or lo.denominator != 1:
            continue
        if any(a.denominator != 1 for a in row.values()):
            continue
        extra = row.keys() - bits
        if extra:
            if len(extra) != 1:
                continue
            j, = extra
            if not row[j] or row[j] % 2 or j in slacks:
                continue
            slacks[j] = row, lo
        mask = sum(1 << j for j, a in row.items() if a % 2)
        rhs = int(lo) & 1
        while mask:
            j = mask.bit_length() - 1
            if j not in pivots:
                pivots[j] = mask, rhs
                break
            other, parity = pivots[j]
            mask ^= other
            rhs ^= parity
        if not mask and rhs:
            return None
    if not pivots:
        return None
    chosen = 0
    for j in sorted(pivots):
        mask, rhs = pivots[j]
        if (mask & chosen).bit_count() % 2 != rhs:
            chosen |= 1 << j
    x = [F((chosen >> j) & 1) for j in range(len(p['cost']))]
    for j, (row, rhs) in slacks.items():
        x[j] = (rhs - sum(a*x[k] for k, a in row.items() if k != j)) / row[j]
    return x


def _recover(p, model, end):
    """Reconstruct basic continuous coordinates using the LP's active rows."""
    from highspy import HighsBasisStatus as Status

    basis = model.getBasis()
    solution = model.getSolution()
    if not basis.valid or not solution.value_valid or monotonic() >= end:
        return None
    values = solution.col_value
    if not all(map(isfinite, values)):
        return None
    x, unknown = [], set()
    for j, (status, v) in enumerate(zip(basis.col_status, values, strict=True)):
        if p['integer'][j]:
            x.append(F(round(v)))
        elif status == Status.kBasic:
            unknown.add(j)
            x.append(F(0))
        elif status == Status.kLower:
            x.append(p['lower'][j])
        elif status == Status.kUpper:
            x.append(p['upper'][j])
        else:
            x.append(F(0))
    if None in x:
        return None
    if not unknown:
        return x

    # Bound fill-in and coefficient growth. Large or singular systems may
    # fail reconstruction. This only discards a proposed incumbent.
    work = 60_000
    pivots = {}
    for status, (lo, row, hi) in zip(basis.row_status, p['rows'], strict=True):
        rhs = lo if status == Status.kLower else hi if status == Status.kUpper else None
        if rhs is None or unknown.isdisjoint(row):
            continue
        if monotonic() >= end:
            return None
        rhs -= sum(a*x[j] for j, a in row.items() if j not in unknown and x[j])
        terms = {j: a for j, a in row.items() if j in unknown and a}
        while terms:
            j = max(terms)
            factor = terms.pop(j)
            if max(factor.numerator.bit_length(), factor.denominator.bit_length()) > 2048:
                return None
            if j not in pivots:
                pivots[j] = {k: a/factor for k, a in terms.items()}, rhs/factor
                break
            other, value = pivots[j]
            work -= len(other) + 1
            if work < 0 or monotonic() >= end:
                return None
            rhs -= factor*value
            for k, a in other.items():
                terms[k] = terms.get(k, 0) - factor*a
                if not terms[k]:
                    del terms[k]
    if pivots.keys() != unknown:
        return None
    for j in sorted(pivots):
        terms, rhs = pivots[j]
        x[j] = rhs - sum(a*x[k] for k, a in terms.items())
        if max(x[j].numerator.bit_length(), x[j].denominator.bit_length()) > 2048:
            return None
    return x


def _dive(p, seed, integers, mode, budget, end):
    """Fix the most confident third of fractional columns and reoptimize."""
    fixed = {}
    values = seed
    while budget > 0 and monotonic() < end:
        fractional = [j for j in integers if j not in fixed and
                      abs(values[j] - round(values[j])) > 1e-7]
        if not fractional:
            return None
        fractional.sort(key=lambda j: abs(mode(values[j]) - values[j]))
        size = max(1, len(fractional) // 3)
        while budget > 0 and monotonic() < end:
            if size:
                trial = {j: mode(values[j]) for j in fractional[:size]}
            else:
                # The preferred singleton failed. Try its other neighbor once.
                j = fractional[0]
                v = values[j]
                trial = {j: ceil(v) if mode(v) < v else floor(v)}
            model = solve_lp(p, end, fixed | trial)
            budget -= 1
            if model is not None:
                fixed.update(trial)
                values = model.getSolution().col_value
                if not all(map(isfinite, values)):
                    return None
                if all(abs(values[j] - round(values[j])) <= 1e-7 for j in integers):
                    return _recover(p, model, end)
                break
            if not size:
                return None
            size //= 2
    return None


def propose(p, seed, end):
    """Return an original-coordinate feasible point or None by the deadline."""
    if monotonic() >= end:
        return None
    integers = [j for j, discrete in enumerate(p['integer']) if discrete]
    bounds = {}
    for j in integers:
        lo, hi = p['lower'][j], p['upper'][j]
        lo = ceil(lo) if lo is not None else None
        hi = floor(hi) if hi is not None else None
        if lo is not None and hi is not None and lo > hi:
            return None
        bounds[j] = lo, hi

    best = cost = None

    def offer(x):
        nonlocal best, cost
        if x is None or monotonic() >= end:
            return
        try:
            value = objective(p, x)
        except ValueError:
            return
        if cost is None or value < cost:
            best, cost = list(map(F, x)), value

    offer(_parity(p))
    if seed is None or not all(map(isfinite, seed)):
        # A feasible relaxation can exist even if its objective is unbounded.
        seed = [0.] * len(p['cost'])
        if best is None:
            model = solve_lp(dict(p, cost=[F(0)] * len(seed)), end)
            if model is not None:
                values = model.getSolution().col_value
                if all(map(isfinite, values)):
                    seed = values
    nearest = [F(round(v)) if j in bounds else F(v).limit_denominator(10**6)
               for j, v in enumerate(seed)]
    offer(nearest)
    if best is not None and all(abs(seed[j] - round(seed[j])) <= 1e-7 for j in integers):
        return best

    seen = set()
    for rounding in (round, floor, ceil, lambda _: 0):
        if monotonic() >= end:
            return best
        fixed = {}
        for j, (lo, hi) in bounds.items():
            v = rounding(seed[j])
            if lo is not None and v < lo:
                v = lo
            if hi is not None and v > hi:
                v = hi
            fixed[j] = v
        key = tuple(fixed.values())
        if key in seen:
            continue
        seen.add(key)
        if len(integers) == len(seed):
            offer(list(map(F, key)))
        else:
            model = solve_lp(p, end, fixed)
            if model is not None:
                offer(_recover(p, model, end))

    # Stable work cap per direction, reduced on larger sparse inputs.
    size = len(seed) + sum(1 + len(row) for _, row, _ in p['rows'])
    budget = min(64, 160_000 // max(1, size))
    for mode in (round, ceil, floor):
        offer(_dive(p, seed, integers, mode, budget, end))
    return best
