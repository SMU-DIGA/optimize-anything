"""Recover exact sparse linear-program witnesses from a continuous simplex basis."""
from fractions import Fraction as F
from heapq import heapify, heappop, heappush
from math import isfinite
from time import monotonic

from milp.verify import bound, objective

ZERO = F(0)


def certified(p, pair):
    if pair is None:
        return None
    x, y = pair
    try:
        value = objective(p, x)
    except ValueError:
        return None
    if value == bound(p, y):
        return dict(point=list(map(str, x)), prices=list(map(str, y)))


def approximate(p, model):
    """v15: fit small denominators, retaining nonbasic endpoints exactly."""
    from highspy import HighsBasisStatus as State
    s, basis = model.getSolution(), model.getBasis()
    if not (s.value_valid and s.dual_valid and all(map(isfinite, s.col_value + s.row_dual))):
        return None
    for limit in (10**5, 10**8):
        x = [p['lower'][j] if st == State.kLower else p['upper'][j] if st == State.kUpper
             else F(v).limit_denominator(limit)
             for j, (st, v) in enumerate(zip(basis.col_status, s.col_value, strict=True))]
        if None in x:
            return None
        y = [F(v).limit_denominator(limit) for v in s.row_dual]
        proof = certified(p, (x, y))
        if proof is not None:
            return proof


def small(value):
    return max(value.numerator.bit_length(), value.denominator.bit_length()) <= 3000


def factor(matrix, rhs, costs, end, work=850_000):
    """Solve A x = b and A^T y = c using a single sparse elimination.

    Pivot on a shortest row and a low-degree column. After normalization
    each pivot expresses x[j] in terms of the remaining free columns.
    Subtracting its price times that equation eliminates x[j] from the
    objective. Reverse the row operations to recover original dual prices.
    """
    columns = {j: set() for j in costs}
    for i, row in matrix.items():
        for j in row:
            columns[j].add(i)
    if len(matrix) != len(costs):
        return None
    queue = [(len(row), i) for i, row in matrix.items()]
    heapify(queue)
    pivots = []
    while matrix:
        if work <= 0 or monotonic() >= end:
            return None
        size, i = heappop(queue)
        if i not in matrix or len(matrix[i]) != size:
            continue
        if not size:
            return None
        row = matrix.pop(i)
        j = min(row, key=lambda k: (len(columns[k]), k))
        divisor = row.pop(j)
        if not small(divisor):
            return None
        affected = columns.pop(j)
        affected.remove(i)
        work -= (len(affected)+1)*size
        if work < 0:
            return None
        value = rhs.pop(i) / divisor
        price = costs.pop(j)
        for k in row:
            columns[k].remove(i)
            row[k] /= divisor
            costs[k] -= price * row[k]
        factors = {}
        for r in sorted(affected):
            other = matrix[r]
            a = factors[r] = other.pop(j)
            rhs[r] -= a*value
            for k, v in row.items():
                if k not in other:
                    columns[k].add(r)
                other[k] = other.get(k, ZERO) - a*v
                if not other[k]:
                    del other[k]
                    columns[k].remove(r)
            heappush(queue, (len(other), r))
        pivots.append((i, j, row, value, factors, divisor, price))

    x, y = {}, {}
    for i, j, row, value, factors, divisor, price in reversed(pivots):
        x[j] = value - sum(a*x[k] for k, a in row.items())
        y[i] = (price - sum(a*y[k] for k, a in factors.items())) / divisor
        if not small(x[j]) or not small(y[i]) or monotonic() >= end:
            return None
    return x, y


def reconstruct(p, basis, end):
    """v16: discard basic row slacks and fix the nonbasic columns."""
    from highspy import HighsBasisStatus as State
    if not basis.valid or monotonic() >= end:
        return None
    costs, matrix, rhs = {}, {}, {}
    x = [ZERO] * len(p['cost'])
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
        target = lo if status == State.kLower else hi if status == State.kUpper else ZERO
        if target is None:
            return None
        matrix[i] = {j:a for j,a in row.items() if j in costs}
        rhs[i] = target - sum(a*x[j] for j,a in row.items() if x[j])
    result = factor(matrix, rhs, costs, end)
    if result is None:
        return None
    basic, prices = result
    for j, value in basic.items():
        x[j] = value
    y = [prices.get(i, ZERO) for i in range(len(p['rows']))]
    return x, y
