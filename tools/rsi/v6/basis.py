"""Experimental simplex for min cᵀx, x ≥ 0, with L/G/E rows.

Floating point chooses only a set of column indices. Reconstruct both
solutions from the original rational entries before returning a witness.
"""
from fractions import Fraction

import numpy as np


MAX_PIVOTS = 20_000
EPS = 1e-9


class _NoBasis(Exception):
    """The search stopped without a certifiable basis."""


def _search(rows, cost):
    """Two-phase primal simplex. Artificial columns can only leave the basis."""
    n, m = len(cost), len(rows)
    width = n + m
    tab = np.zeros((m + 2, width + 1))
    basic = np.empty(m, dtype=int)
    # A signed slack has index n+i. An artificial unit column has
    # index width+i, recorded in the basis without storing its column.
    for i, (_, kind, coefficients, rhs) in enumerate(rows):
        sign = -1 if rhs < 0 or (rhs == 0 and kind == 'G') else 1
        for j, a in coefficients.items():
            tab[i, j] = sign * float(a)
        tab[i, -1] = abs(float(rhs))
        slack = sign * {'L': 1, 'G': -1, 'E': 0}[kind]
        tab[i, n+i] = slack
        if slack == 1:
            basic[i] = n+i
        else:
            basic[i] = width+i
            tab[m] -= tab[i]  # Phase I minimizes the sum of artificial variables.
    tab[m+1, :n] = cost
    if not np.isfinite(tab).all():
        raise _NoBasis
    iterations = 0

    def pivot(i, j):
        nonlocal iterations
        if iterations >= MAX_PIVOTS:
            raise _NoBasis
        iterations += 1
        tab[i] /= tab[i, j]
        col = tab[:, j].copy()
        col[i] = 0
        active = np.flatnonzero(col)
        tab[active] -= col[active, None] * tab[i]
        tab[:, j] = 0
        tab[i, j] = 1
        basic[i] = j

    def optimize(reduced):
        # Large pivot elements help on long runs of degenerate vertices.
        # Switch to Bland only after detecting a cycle or filling the cache.
        stalled = set()
        bland = False
        while True:
            eligible = np.flatnonzero(reduced < -EPS)
            if not len(eligible):
                return
            j = eligible[0] if bland else reduced.argmin()
            column = tab[:m, j]
            choices = np.flatnonzero(column > EPS)
            if not len(choices):
                raise _NoBasis
            ratios = np.maximum(tab[choices, -1], 0) / column[choices]
            step = ratios.min()
            tied = choices[ratios <= step + EPS]
            i = tied[basic[tied].argmin()] if bland else tied[column[tied].argmax()]
            pivot(i, j)
            if step > EPS:
                stalled.clear()
            elif not bland:
                state = basic.tobytes()
                bland = state in stalled or len(stalled) >= 256
                stalled.add(state)

    optimize(tab[m, :-1])
    # Exchange any zero artificial basics for real columns. A redundant
    # equality may keep a zero artificial with zero cost and dual price.
    for i in np.flatnonzero(basic >= width):
        if abs(tab[i, -1]) > EPS * 100:
            raise _NoBasis
        tab[i, -1] = 0
        j = np.abs(tab[i, :-1]).argmax()
        if abs(tab[i, j]) > EPS:
            pivot(i, j)
    optimize(tab[m+1, :-1])
    return basic.tolist(), iterations


def _subtract(dest, source, multiplier):
    for j, value in source.items():
        updated = dest.get(j, 0) - multiplier * value
        if updated:
            dest[j] = updated
        else:
            dest.pop(j, None)


def _reconstruct(rows, cost, basic):
    """Solve Bx=b and Bᵀy=c on the same sparse rational factorization."""
    n, m = len(cost), len(rows)
    columns = {j for j in basic if j < n}
    # Basic slack or artificial unit columns force the corresponding y
    # entries to zero. Eliminate their rows before factoring the basis.
    omitted = {(j-n) % m for j in basic if j >= n}
    a = {i: {j: Fraction(v) for j, v in row.items() if j in columns and v}
         for i, (_, _, row, _) in enumerate(rows) if i not in omitted}
    if len(a) != len(columns):
        raise _NoBasis
    b = [Fraction(rhs) for _, _, _, rhs in rows]
    c = {j: Fraction(cost[j]) for j in columns}
    x, y = [Fraction(0)] * n, [Fraction(0)] * m
    factors = []
    while a:
        # A short pivot row limits fill-in in the remaining equations.
        i = min(a, key=lambda k: len(a[k]))
        row = a.pop(i)
        if not row:
            raise _NoBasis
        j = next(iter(row))
        y[i] = c.get(j, 0) / row[j]
        _subtract(c, row, y[i])
        below = {}
        for k, other in a.items():
            if j in other:
                below[k] = other[j] / row[j]
                _subtract(other, row, below[k])
                b[k] -= below[k] * b[i]
        factors.append((i, j, row, below))

    for i, j, row, below in reversed(factors):
        x[j] = (b[i] - sum(v*x[k] for k, v in row.items() if k != j)) / row[j]
        # Undo each elementary row operation on the dual multipliers.
        y[i] -= sum(v*y[k] for k, v in below.items())
    return x, y


def _objective(rows, cost, x, y):
    """No floating tolerances participate in the primal or dual checks."""
    if any(t < 0 for t in x):
        raise _NoBasis
    reduced = list(cost)
    lower = Fraction(0)
    for (_, kind, a, rhs), price in zip(rows, y, strict=True):
        residual = sum(v*x[j] for j, v in a.items()) - rhs
        if ((kind == 'L' and (residual > 0 or price > 0)) or
                (kind == 'G' and (residual < 0 or price < 0)) or
                (kind == 'E' and residual != 0)):
            raise _NoBasis
        lower += price * rhs
        for j, v in a.items():
            reduced[j] -= v*price
    if any(v < 0 for v in reduced) or sum(c*t for c, t in zip(cost, x, strict=True)) != lower:
        raise _NoBasis
    return lower


def _encode(value):
    # Respect the independent checker's rational field bound even when
    # intermediate determinants exceed Python's decimal conversion limit.
    try:
        text = str(value)
    except ValueError as error:
        raise _NoBasis from error
    if len(text) > 4096:
        raise _NoBasis
    return text


def solve(model):
    """Return a rational optimum witness or None. Input follows model.parse."""
    rows, cost, names = model['rows'], model['cost'], model['names']
    try:
        with np.errstate(over='raise', invalid='raise', divide='raise'):
            basic, iterations = _search(rows, cost)
        x, y = _reconstruct(rows, cost, basic)
        value = _objective(rows, cost, x, y)
        return dict(point=dict(zip(names, map(_encode, x), strict=True)),
                    dual={row[0]: _encode(v) for row, v in zip(rows, y, strict=True)},
                    objective=_encode(value), iterations=iterations)
    except (_NoBasis, ArithmeticError):
        return None
