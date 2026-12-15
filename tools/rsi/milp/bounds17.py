"""Propose stronger bounds using parity, row prices and integer disjunctions.

Only continuous simplex solves are used to choose disjunctions and prices.
The separate checker establishes the bound before it can change an endpoint.
"""
from fractions import Fraction as F
from math import floor, inf, isfinite
from time import monotonic

from milp.dual import _basis_prices, _rationalize, _rescale, solve_lp
from milp.verify import bound


def _parity(p, end):
    """Carry the XOR of contributing row IDs through elimination modulo two."""
    pivots = {}
    for i, (rhs, row, upper) in enumerate(p['rows']):
        if monotonic() >= end:
            return None, None
        if rhs is None or rhs != upper or rhs.denominator != 1:
            continue
        if any(not p['integer'][j] or a.denominator != 1 for j, a in row.items()):
            continue
        bits = sum(1 << j for j, a in row.items() if a % 2)
        mask, value = 1 << i, int(rhs) & 1
        while bits:
            j = bits.bit_length()-1
            if j not in pivots:
                pivots[j] = bits, mask, value
                break
            other, rows, parity = pivots[j]
            bits, mask, value = bits ^ other, mask ^ rows, value ^ parity

    lo, hi = p['lower'].copy(), p['upper'].copy()
    masks = []
    for j in sorted(pivots):
        if monotonic() >= end:
            return None, None
        bits, mask, value = pivots[j]
        rest = bits ^ (1 << j)
        while rest:
            k = rest.bit_length()-1
            if k not in pivots:
                break
            other, rows, parity = pivots[k]
            rest, mask, value = rest ^ other, mask ^ rows, value ^ parity
        if not rest and lo[j] == 0 and hi[j] == 1 and p['cost'][j]:
            lo[j] = hi[j] = value
            masks.append(mask)
    if masks:
        return bound(dict(p, lower=lo, upper=hi), [0]*len(p['rows'])), dict(parity=masks)
    return None, None


def _uniform(p):
    """Uniform negative prices on upper rows of a regular unit packing."""
    if not all(c == -1 for c in p['cost']):
        return None, None
    degree = [0]*len(p['cost'])
    for _, row, hi in p['rows']:
        if hi != 1 or any(a != 1 for a in row.values()):
            return None, None
        for j in row:
            degree[j] += 1
    if min(degree) == 0:
        return None, None
    price = F(-1, min(degree))
    return bound(p, [price]*len(p['rows'])), dict(prices=[str(price)]*len(p['rows']))


def _recover(p, model, end):
    solution = model.getSolution()
    if not solution.dual_valid or not all(map(isfinite, solution.row_dual)):
        return None, None
    prices = _rationalize(p['rows'], solution.row_dual)
    value = bound(p, prices)
    if (value is None or value < model.getObjectiveValue()-1e-7) and monotonic() < end:
        exact = _basis_prices(p, model.getBasis(), end)
        if exact is not None:
            candidate = bound(p, exact)
            if candidate is not None and (value is None or candidate > value):
                prices, value = exact, candidate
    if value is None and monotonic() < end:
        scaled = _rescale(p, prices)
        if scaled is not None:
            prices, value = scaled, bound(p, scaled)
    if value is None:
        return None, None
    tokens = list(map(str, prices))
    if any(len(token) > 2048 for token in tokens):
        return None, None
    return value, tokens


def _splits(p, model, end, threshold, limit):
    """Score both children, then reconstruct only the best few pairs."""
    import highspy

    basis = model.getBasis()
    values = model.getSolution().col_value
    candidates = []
    for j, (x, discrete) in enumerate(zip(values, p['integer'])):
        if not discrete or not isfinite(x) or abs(x-round(x)) < 1e-6:
            continue
        lo, hi = p['lower'][j], p['upper'][j]
        k = floor(x)
        if k.bit_length() > 256 or (lo is not None and lo > k) or (hi is not None and hi < k+1):
            continue
        candidates.append((abs(x-round(x)), j, k))

    def child(j, k, left):
        lo = p['lower'][j] if left else k+1
        hi = k if left else p['upper'][j]
        if (monotonic() >= end or model.changeColBounds(
                j, -inf if lo is None else float(lo),
                inf if hi is None else float(hi)) != highspy.HighsStatus.kOk):
            return False
        model.setBasis(basis)
        remaining = end-monotonic()
        if remaining <= 0 or model.setOptionValue('time_limit', remaining) != highspy.HighsStatus.kOk:
            return False
        return (model.run() != highspy.HighsStatus.kError
                and model.getModelStatus() == highspy.HighsModelStatus.kOptimal
                and isfinite(model.getObjectiveValue()))

    def restore(j):
        lo, hi = p['lower'][j], p['upper'][j]
        return model.changeColBounds(j, -inf if lo is None else float(lo),
                                     inf if hi is None else float(hi)) == highspy.HighsStatus.kOk

    scores = []
    for _, j, k in sorted(candidates, reverse=True)[:limit]:
        if monotonic() >= end-0.12:
            break
        if child(j, k, True):
            a = model.getObjectiveValue()
            if a > threshold and child(j, k, False):
                score = min(a, model.getObjectiveValue())
                if score > threshold:
                    scores.append((score, j, k))
        if not restore(j):
            return

    for _, j, k in sorted(scores, reverse=True)[:2]:
        pair = []
        for left in (True, False):
            if not child(j, k, left):
                break
            side = 'upper' if left else 'lower'
            ends = p[side].copy()
            ends[j] = k if left else k+1
            value, prices = _recover(dict(p, **{side: ends}), model, end)
            if value is None or value <= threshold:
                break
            pair.append(prices)
        if len(pair) == 2:
            return dict(column=j, floor=k, left=pair[0], right=pair[1])
        if not restore(j):
            return


def propose(p, lower, end):
    """Return one proof for the caller to check against the unmodified input."""
    if monotonic() >= end-0.05:
        return None
    n, m = len(p['cost']), len(p['rows'])
    nnz = sum(len(row) for _, row, _ in p['rows'])
    if not n or not m or nnz > 65_000:
        return None
    threshold = -inf if lower is None else lower + max(1, abs(lower))*F(1, 10**8)
    # Leave room for the independent, exact evaluation of both children.
    end -= min(0.45, 0.04 + nnz*0.000009 + (m+n)*0.00001)
    if monotonic() >= end:
        return None
    if n*m <= 2_000_000 and all(p['integer']):
        value, proof = _parity(p, end)
        if value is not None and value > threshold:
            return proof
    value, proof = _uniform(p)
    if value is not None and value > threshold:
        return proof
    if nnz > 35_000:
        return None  # avoid expensive LP reconstruction on dense relaxations
    model = solve_lp(p, end)
    if model is None or monotonic() >= end:
        return None
    best = None
    if model.getObjectiveValue() > threshold:
        value, prices = _recover(p, model, end)
        if value is not None and value > threshold:
            best, threshold = dict(prices=prices), value
    limit = min(64 if n+m <= 1000 else 18, max(4, 125_000//max(nnz, 1)))
    return _splits(p, model, end, threshold, limit) or best
