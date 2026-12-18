"""Single-threaded simplex proposals with exact primal and dual recovery."""
from fractions import Fraction as F
from heapq import heapify, heappop, heappush
from math import gcd, lcm
from time import monotonic

from lp16 import recover
from milp.dual import solve_lp

_MAX_BITS = 14_000


def _too_large(value):
    return max(value.numerator.bit_length(), value.denominator.bit_length()) > _MAX_BITS


def _fits(proof, limit):
    if proof is None:
        return False
    total = 0
    for vector in proof.values():
        for token in vector:
            total += len(token) + 4
            if len(token) > limit or total > 24 * 2**20 - 320:
                return False
            if any(len(part.lstrip('-')) > 4096 for part in token.split('/')):
                return False
    return True


def _refine(model, end):
    import highspy
    basis = model.getBasis()
    left = end - monotonic()
    if left <= 0:
        return basis
    for key, value in [('dual_feasibility_tolerance', 1e-10),
                       ('primal_feasibility_tolerance', 1e-10), ('time_limit', min(left, 4.0))]:
        if model.setOptionValue(key, value) != highspy.HighsStatus.kOk:
            return basis
    if (model.run() != highspy.HighsStatus.kError and
            model.getModelStatus() == highspy.HighsModelStatus.kOptimal):
        return model.getBasis()
    return basis


def _first(p, model, end):
    """v24 runs the frozen v15 fit and v16 sparse rational reconstruction."""
    if model is None or monotonic() >= end:
        return None, None, False
    proof = recover.approximate(p, model)
    if _fits(proof, 2048):
        return proof, None, False
    basis = _refine(model, end)
    pair = recover.reconstruct(p, basis, end)
    proof = recover.certified(p, pair)
    return (proof if _fits(proof, 2048) else None), basis, pair is not None and proof is None


def _integral(row, value):
    """Clear denominators exactly. Cap the LCM before allocating a dense big-int row."""
    scale = value.denominator
    for a in row.values():
        scale = lcm(scale, a.denominator)
        if scale.bit_length() > _MAX_BITS:
            raise OverflowError('row denominator limit')
    for k, a in row.items():
        row[k] = a.numerator * (scale // a.denominator)
    return value.numerator * (scale // value.denominator), scale


def _factor(matrix, rhs, costs, end, work=850_000):
    """Sparse integer row reduction with reversible row scales.

    For pivot d and multiplier a replace R by (u R - v P)/g, where
    v/u = a/d and g removes the common factor of the new row and RHS.
    The reverse pass scales each multiplier by u/g before solving for the
    pivot price. This recovers both witnesses without a second factorization.
    """
    if len(matrix) != len(costs):
        return None
    columns = {j: set() for j in costs}
    scales = {}
    for i, row in matrix.items():
        if monotonic() >= end:
            return None
        rhs[i], scales[i] = _integral(row, rhs[i])
        for j in row:
            columns[j].add(i)
    queue = [(len(row), i) for i, row in matrix.items()]
    heapify(queue)
    pivots = []
    while matrix:
        if monotonic() >= end:
            return None
        size, i = heappop(queue)
        if i not in matrix or len(matrix[i]) != size:
            continue
        if not size:
            return None
        row = matrix.pop(i)
        j = min(row, key=lambda k: (len(columns[k]), abs(row[k]).bit_length(), k))
        d = row.pop(j)
        value = rhs.pop(i)
        affected = columns.pop(j)
        affected.remove(i)
        price = costs.pop(j)
        work -= (1 + len(affected)) * size
        if work < 0 or max(d.bit_length(), value.bit_length()) > _MAX_BITS:
            return None
        for k, b in row.items():
            columns[k].remove(i)
            if price:
                costs[k] -= price * F(b, d)
                if _too_large(costs[k]):
                    return None
        factors = []
        for r in sorted(affected):
            other = matrix[r]
            a = other.pop(j)
            h = gcd(a, d)
            u, v = d // h, a // h
            work -= len(other)
            if work < 0 or monotonic() >= end:
                return None
            if u != 1:
                for k in other:
                    other[k] *= u
            for k, b in row.items():
                if k not in other:
                    columns[k].add(r)
                t = other.get(k, 0) - v*b
                if t:
                    other[k] = t
                else:
                    del other[k]
                    columns[k].remove(r)
            rhs[r] = u*rhs[r] - v*value
            g = gcd(rhs[r], *other.values()) or 1
            if g != 1:
                for k in other:
                    other[k] //= g
                rhs[r] //= g
            if rhs[r].bit_length() > _MAX_BITS or any(b.bit_length() > _MAX_BITS for b in other.values()):
                return None
            factors.append((r, a, u, g))
            heappush(queue, (len(other), r))
        pivots.append((i, j, row, value, factors, d, price))

    x, y = {}, {}
    for i, j, row, value, factors, d, price in reversed(pivots):
        x[j] = (F(value) - sum(a*x[k] for k, a in row.items())) / d
        for r, a, u, g in factors:
            if u != g:
                y[r] = y[r] * u / g
                if _too_large(y[r]):
                    return None
            price -= a*y[r]
        y[i] = price / d
        if monotonic() >= end or _too_large(x[j]) or _too_large(y[i]):
            return None
    return x, {i: price * scales[i] for i, price in y.items()}


def _second(p, basis, end, *, fast=False):
    """Remove nonbasic columns and slack columns before integer elimination."""
    from highspy import HighsBasisStatus as State
    if not basis.valid or monotonic() >= end:
        return None
    costs, matrix, rhs = {}, {}, {}
    x = [F(0)] * len(p['cost'])
    for j, status in enumerate(basis.col_status):
        if status == State.kBasic:
            costs[j] = p['cost'][j]
        elif status == State.kLower:
            x[j] = p['lower'][j]
        elif status == State.kUpper:
            x[j] = p['upper'][j]
    if None in x:
        return None
    for i, status in enumerate(basis.row_status):
        if status == State.kBasic:
            continue
        lo, row, hi = p['rows'][i]
        target = lo if status == State.kLower else hi if status == State.kUpper else F(0)
        if target is None:
            return None
        matrix[i] = {j: a for j, a in row.items() if j in costs}
        rhs[i] = target - sum(a*x[j] for j, a in row.items() if x[j])
    pair = _factor(matrix, rhs, costs, end)
    if pair is None:
        return None
    basic, prices = pair
    for j, v in basic.items():
        x[j] = v
    y = [prices.get(i, F(0)) for i in range(len(p['rows']))]
    if fast:
        from advance import exact56
        if exact56.objective(p, x) == exact56.bound(p, y):
            return dict(point=list(map(str, x)), prices=list(map(str, y)))
        return None
    return recover.certified(p, (x, y))


def basis_proof(p, model, end, stage, checkpoint=None):
    """Try both exact factorizations on one simplex solve."""
    try:
        proof, basis, rejected = _first(p, model, end)
    except (ArithmeticError, ValueError):
        proof, basis, rejected = None, None, False
    if monotonic() >= end:
        proof = None
    if checkpoint is not None:
        checkpoint(24, proof)
    if proof is None and stage >= 25 and basis is not None and monotonic() < end:
        try:
            candidate = _second(p, basis, end)
            if _fits(candidate, 8192) and monotonic() < end:
                proof = candidate
        except (ArithmeticError, ValueError):
            pass
    return proof, rejected


def _large_basis(p, model, end):
    """Try integer elimination before spending time fitting individual fractions."""
    from advance import basis60, clock
    try:
        basis = _refine(model, end)
        stop = min(end, monotonic() + 1.1 / clock.SCALE)
        candidate = _second(p, basis, stop, fast=True)
        if _fits(candidate, 8192) and monotonic() < end:
            return candidate
    except (ArithmeticError, ValueError, RuntimeError):
        pass
    # Replaying a multi-megabyte proof in the worker can itself take seconds.
    left = clock.real(end - monotonic())
    if left >= 18:
        return basis60.proof(p, model, monotonic() + 9 / clock.SCALE)


def solve(p, end, stage, checkpoint=None):
    """Preserve the original checkpoints when the large basis shortcut fails."""
    model = None
    continuous = not any(p['integer'])
    if continuous and monotonic() < end:
        try:
            model = solve_lp(p, min(monotonic() + 4.0, end))
        except (ArithmeticError, ValueError):
            pass
    if (stage >= 60 and model is not None and monotonic() < end
            and (len(p['rows']) >= 256 or len(p['cost']) >= 4096)):
        proof = _large_basis(p, model, end)
        if proof is not None:
            if checkpoint is not None:
                checkpoint(60, proof)
            return proof
    # Leave time for a point and a bound when basis fill-in is expensive.
    reserve = max(0, end - monotonic()) * 0.4 if stage >= 59 else 0
    proof, rejected = basis_proof(p, model, end - reserve, stage, checkpoint)
    if stage >= 59 and checkpoint is not None:
        checkpoint(25, proof)
    if proof is not None or stage < 59 or not continuous or monotonic() >= end:
        return proof
    from advance import lp59
    proof = lp59.fallback(p, model, rejected, end, tighten=stage >= 60)
    if checkpoint is not None:
        checkpoint(60 if stage >= 60 else 59, proof)
    return proof
