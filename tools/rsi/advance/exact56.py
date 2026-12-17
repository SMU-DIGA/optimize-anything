"""Exact sparse point and price replay with bounded common denominators.

Use Python integers for the inner products. A large common denominator only
disables the shortcut. The reference verifier still decides the claim.
"""
from fractions import Fraction
from itertools import chain
from math import lcm

from milp import verify


_MAX_BITS = 512


def _dot(items, x):
    """Accumulate scale * sum(a[j] * x[j]), rescaling only when necessary."""
    total, scale = 0, 1
    for j, a in items:
        v = x[j]
        if not v:
            continue
        den = a.denominator * v.denominator
        if den != 1 and scale % den:
            new = lcm(scale, den)
            if new.bit_length() > _MAX_BITS:
                return None
            total *= new // scale
            scale = new
        total += a.numerator * v.numerator * (scale // den)
    return Fraction(total, scale)


def objective(p, x):
    """Return the exact cost of a feasible point or reject the witness."""
    verify.vector(x, len(p['cost']))
    for j, value in enumerate(x):
        verify.require(verify.inside(value, p['lower'][j], p['upper'][j]), 'Outside domain')
        verify.require(not p['integer'][j] or value.denominator == 1, 'Fractional integer')
    for lo, row, hi in p['rows']:
        value = _dot(row.items(), x)
        if value is None:
            return verify.objective(p, x)
        verify.require(verify.inside(value, lo, hi), 'Row violation')
    cost = _dot(enumerate(p['cost']), x)
    if cost is None:
        return verify.objective(p, x)
    return p['offset'] + cost


def _scale(values, scale=1):
    if scale.bit_length() > _MAX_BITS:
        return None
    for v in values:
        if v is None:
            continue
        den = v.denominator
        if den != 1 and scale % den:
            scale = lcm(scale, den)
            if scale.bit_length() > _MAX_BITS:
                return None
    return scale


def bound(p, prices):
    """Replay signed row prices and the residual box bound, then round on the cost lattice."""
    verify.vector(prices, len(p['rows']))
    scale = _scale(p['cost'])
    if scale is None:
        return verify.bound(p, prices)
    active = []
    for y, (lo, row, hi) in zip(prices, p['rows'], strict=True):
        if not y:
            continue
        end = lo if y > 0 else hi
        if end is None:
            return None
        row_scale = _scale(row.values(), end.denominator)
        if row_scale is None:
            return verify.bound(p, prices)
        den = row_scale * y.denominator
        scale = lcm(scale, den)
        if scale.bit_length() > _MAX_BITS:
            return verify.bound(p, prices)
        active.append((row, end, y, row_scale))

    # Both the reduced costs and row contributions are now in units of
    # 1/scale. Only retain references to active rows, never a second matrix.
    reduced = [c.numerator * (scale // c.denominator) for c in p['cost']]
    total = 0
    for row, end, y, row_scale in active:
        weight = y.numerator * (scale // y.denominator)
        total += end.numerator * (weight // end.denominator)
        if row_scale == 1:
            for j, a in row.items():
                reduced[j] -= a.numerator * weight
        else:
            for j, a in row.items():
                reduced[j] -= a.numerator * (weight // a.denominator)

    # Box endpoints multiply the residuals, so their scale is a separate
    # factor. Rescale the row sum by the same factor before combining them.
    lower, upper = p['lower'], p['upper']
    box = _scale(chain(lower, upper))
    if box is None:
        return verify.bound(p, prices)
    total *= box
    for j, r in enumerate(reduced):
        if r:
            end = lower[j] if r > 0 else upper[j]
            if end is None:
                return None
            if end:
                total += r * end.numerator * (box // end.denominator)
    return verify.lattice(p, p['offset'] + Fraction(total, scale * box))
