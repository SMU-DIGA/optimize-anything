"""Recover large rational simplex witnesses by refining a fixed numerical basis.

Each solve proposes signed base-2**24 digits. Recompute the residual from
the original coefficients after every step, then reconstruct a shared
denominator by continued fractions. Only exact primal and dual checks on the
original LP authorize the resulting witness.
"""
from fractions import Fraction as F
from math import lcm
from time import monotonic

from advance import lp
from lp16 import recover

_BITS = 24
_STEPS = 1152  # Twice the 4,096-decimal-digit limit, plus guard bits.
_MAX_ROWS = 4096
_MAX_NNZ = 120_000


def _system(p, basis, basic):
    """Use HiGHS' basis order, including its +I slack columns."""
    from highspy import HighsBasisStatus as State
    positions = {j: k for k, j in enumerate(basic)}
    if len(positions) != len(p['rows']):
        return None
    x = [p['lower'][j] if s == State.kLower else p['upper'][j] if s == State.kUpper else F(0)
         for j, s in enumerate(basis.col_status)]
    if None in x:
        return None
    rows, rhs = [], []
    for i, ((lo, row, hi), s) in enumerate(zip(p['rows'], basis.row_status, strict=True)):
        target = lo if s == State.kLower else hi if s == State.kUpper else F(0)
        if target is None:
            return None
        active = {positions[j]: a for j, a in row.items() if j in positions}
        if -i-1 in positions:
            active[positions[-i-1]] = F(1)
        rows.append(active)
        rhs.append(target - sum(a*x[j] for j, a in row.items() if x[j]))
    costs = [p['cost'][j] if j >= 0 else F(0) for j in basic]
    return rows, rhs, costs, x


def _fold(digits):
    total = 0
    for digit in digits:
        total = (total << _BITS) + int(digit)
    return total


def _reconstruct(digits, end):
    """Guess the common denominator from three fixed integer projections.

    Factors can cancel in a projection. The resulting coordinates are only
    proposals, so a missed factor can cost a proof but cannot certify one.
    """
    import numpy as np
    bits = _BITS * (len(digits) - 1)
    scale = 1 << bits
    denominator = 1
    for i in range(3):
        if monotonic() >= end:
            return None
        weights = (np.arange(digits.shape[1]) * (103*i + 77) + 91 + i) % 257 - 128
        total = _fold(digits @ weights)
        guess = F(total, scale).limit_denominator(1 << (bits//2 - 40))
        if abs(total * guess.denominator - guess.numerator * scale) > guess.denominator << 34:
            return None
        denominator = lcm(denominator, guess.denominator)
        if denominator.bit_length() > lp._MAX_BITS:
            return None
    # Recover each numerator by rounding. Once we know a denominator we
    # need only the leading half of the digits, plus a margin for error.
    count = (denominator.bit_length() + 80) // _BITS
    shift = count * _BITS
    half = 1 << (shift - 1)
    values = []
    for column in digits[:count+1].T:
        if monotonic() >= end:
            return None
        numerator = (_fold(column) * denominator + half) >> shift
        values.append(F(numerator, denominator))
    return values


def _solve(rows, rhs, solve, end):
    """Solve Bx=b with scaled integer residuals and a numerical inverse."""
    import highspy as h
    import numpy as np
    starts, columns, values, scales, residual = [], [], [], [], []
    for row, target in zip(rows, rhs, strict=True):
        if not row or monotonic() >= end:
            return None
        scale = target.denominator
        for a in row.values():
            scale = lcm(scale, a.denominator)
            if scale.bit_length() > 60:
                return None
        starts.append(len(columns))
        columns.extend(row)
        values.extend(int(a*scale) for a in row.values())
        scales.append(scale)
        residual.append(int(target*scale))
    indices = np.asarray(columns, dtype=np.int32)
    coefficients = np.asarray(values, dtype=np.int64)
    starts = np.asarray(starts, dtype=np.int64)
    scales = np.asarray(scales, dtype=float)
    r = np.asarray(residual, dtype=np.int64)
    digits = np.empty((_STEPS + 1, len(rhs)), dtype=np.int64)
    for i in range(_STEPS + 1):
        if monotonic() >= end:
            return None
        base = 1 << _BITS if i else 1
        status, correction = solve(r / scales)
        if status != h.HighsStatus.kOk:
            return None
        candidate = correction * base
        # The three projections sum at most 4096 terms of magnitude
        # 128 * 2**42, within a signed 64-bit accumulator.
        if not np.max(np.abs(candidate)) < 2**42:
            return None
        digits[i] = np.rint(candidate)
        # Signed int64 operations give the low word of base*r - DB*digit.
        # Large terms cancel before the next solve. If the final residual
        # itself overflows, the candidate must still pass exact replay.
        r = base*r - np.add.reduceat(coefficients * digits[i, indices], starts)
    return _reconstruct(digits, end)


def proof(p, model, end):
    """Return a certified continuous LP optimum, or leave the old fallback intact."""
    if (model is None or monotonic() >= end or any(p['integer'])
            or not 0 < len(p['rows']) <= _MAX_ROWS
            or sum(len(r) for _, r, _ in p['rows']) > _MAX_NNZ):
        return None
    import highspy as h
    try:
        basis = model.getBasis()
        if not basis.valid:
            return None
        status, order = model.getBasicVariables()
        if status != h.HighsStatus.kOk:
            return None
        basic = order.tolist()
        system = _system(p, basis, basic)
        if system is None:
            return None
        rows, rhs, costs, point = system
        values = _solve(rows, rhs, model.getBasisSolve, end)
        if values is None:
            return None
        for j, value in zip(basic, values, strict=True):
            if j >= 0:
                point[j] = value
        transpose = [{} for _ in rows]
        for i, row in enumerate(rows):
            for j, a in row.items():
                transpose[j][i] = a
        prices = _solve(transpose, costs, model.getBasisTransposeSolve, end)
        if prices is None or monotonic() >= end:
            return None
        # A sum can need more digits than any individual coordinate.
        value = p['offset'] + sum(c*v for c, v in zip(p['cost'], point, strict=True) if c and v)
        if not lp._fits(dict(objective=[str(value)]), 8192):
            return None
        result = recover.certified(p, (point, prices))
        return result if lp._fits(result, 8192) and monotonic() < end else None
    except (ArithmeticError, RuntimeError, ValueError):
        return None
