"""Propose a rational LP bound and improve a pure integer incumbent.

The v6 relaxation solves the original rows plus one inequality per explicit
finite upper bound. Only original row prices are exported. The checker can
price the remaining reduced costs directly on the original variable box.
"""
from fractions import Fraction
from math import floor
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v6.basis import solve


def _relax(problem):
    rows = [(str(i), kind, {j: a for j, a in enumerate(coefs) if a}, rhs)
            for i, (kind, coefs, rhs) in enumerate(problem['rows'])]
    rows.extend((f'u{j}', 'L', {j: Fraction(1)}, u)
                for j, u in enumerate(problem['upper']) if u is not None)
    return solve(dict(names=problem['names'], cost=problem['cost'], rows=rows))


def _value(problem, x):
    """Accept only exactly feasible candidates, irrespective of search tolerances."""
    for v, integer, upper in zip(x, problem['integer'], problem['upper'], strict=True):
        if v < 0 or (integer and v.denominator != 1) or (upper is not None and v > upper):
            return None
    for kind, a, b in problem['rows']:
        r = sum(t * v for t, v in zip(a, x) if t and v) - b
        if (kind == 'E' and r) or (kind == 'L' and r > 0) or (kind == 'G' and r < 0):
            return None
    return sum(c * v for c, v in zip(problem['cost'], x))


def _walk(problem, x_lp, prices, incumbent, max_penalty):
    """Batched tabu search. Only the final proposed point enters exact arithmetic."""
    n, m = len(x_lp), len(prices)
    if not n or not m or not all(problem['integer']):
        return None
    if all(u is not None and u <= 1 for u in problem['upper']):
        return None  # Leave binary-only search to the discrete solver.
    if any(v >= 2**50 for v in x_lp):
        return None

    # Unify G and L as upper inequalities. Split equalities in both directions.
    matrix, rhs, weights = [], [], []
    for (kind, a, b), y in zip(problem['rows'], prices, strict=True):
        for sign in ((1, -1) if kind == 'E' else (1,) if kind == 'L' else (-1,)):
            matrix.append([sign*float(v) for v in a])
            rhs.append(sign*float(b))
            weights.append(abs(float(y)))
    a = np.asarray(matrix)
    c = np.asarray(problem['cost'], float)
    upper = np.array([floor(u) if u is not None else np.inf for u in problem['upper']], float)
    # Keep rows with zero LP price active in the repair score.
    w = np.asarray(weights)
    w += .5 * w.mean() or 1.
    rng = np.random.default_rng(42)
    batch = min(64, max(1, 100000 // (2*n*len(w))))
    x = np.floor(np.asarray(x_lp, float) + rng.random((batch, n)))
    if incumbent is not None and all(v < 2**50 for v in incumbent):
        x[0] = incumbent
    np.minimum(x, upper, out=x)
    moves = np.vstack((a.T, -a.T))
    delta = np.concatenate((c, -c))
    tabu = np.zeros((batch, 2*n), int)
    ix = np.arange(batch)
    best, value = None, np.inf
    for step in range(192):
        residual = x @ a.T - rhs
        costs = x @ c
        better = np.all(residual <= 1e-8, axis=1) & (costs < value)
        if better.any():
            i = ix[better][costs[better].argmin()]
            best, value = x[i].copy(), costs[i]
        # Vary the trade-off between cost descent and feasibility repair.
        penalty = np.maximum(residual[:, None, :] + moves, 0.) @ w
        scores = delta + penalty * rng.uniform(1.5, max_penalty, (batch, 1))
        scores[tabu > step] = np.inf
        scores[:, :n][x >= upper] = np.inf
        scores[:, n:][x < 1] = np.inf
        move = scores.argmin(axis=1)
        ok = np.isfinite(scores[ix, move])
        k, d = ix[ok], move[ok]
        tabu[k, (d+n) % (2*n)] = step + rng.integers(2, 10, len(k))
        x[k, d % n] += np.where(d < n, 1, -1)
    return list(map(int, best)) if best is not None else None


def propose(problem, incumbent):
    """Return original LP prices and the best exact feasible point found, if any."""
    proof = _relax(problem)
    if not proof:
        return None
    dual = [proof['dual'][str(i)] for i in range(len(problem['rows']))]
    x_lp = [Fraction(proof['point'][k]) for k in problem['names']]
    best = [Fraction(v) for v in incumbent] if incumbent is not None else None
    value = _value(problem, best) if best is not None else None
    if value is None:
        best = None
    if _value(problem, x_lp) is not None:
        best = x_lp
    else:
        # Run the same starts with two penalty ranges to vary repair pressure.
        for limit in (4., 8.):
            try:
                with np.errstate(over='raise', invalid='raise', divide='raise'):
                    point = _walk(problem, x_lp, list(map(Fraction, dual)), best, limit)
            except ArithmeticError:
                point = None
            score = _value(problem, point) if point is not None else None
            if score is not None and (value is None or score < value):
                best, value = point, score
    return dict(dual=dual, point=list(map(str, best)) if best is not None else None)
