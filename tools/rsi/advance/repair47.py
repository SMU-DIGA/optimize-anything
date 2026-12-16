"""Repair dual prices on sparse components of a numerical LP basis.

Only proposals are generated here. Every output must satisfy the original
tree43 price check. A deadline or a singular system never establishes a bound.
"""
from fractions import Fraction as F
from heapq import heapify, heappop, heappush
from math import gcd, lcm
from time import monotonic

from advance import tree43


def _integers(row, rhs):
    # Positive row scaling leaves all dual equalities unchanged.
    d = rhs.denominator
    for v in row.values():
        d = lcm(d, v.denominator)
        if d.bit_length() > 512:
            return None
    return ({i: v.numerator*(d//v.denominator) for i, v in row.items()},
            rhs.numerator*(d//rhs.denominator))


def _solve(equations, costs, seed, end, budget=100_000):
    """Eliminate integer rows, leaving unpivoted prices exactly at their seed.

    A shortest equation and then a low-incidence price keep fill small. If
    the system has excess columns, prefer pivoting a nonzero price to avoid
    moving a zero across its sign boundary. Price signs are checked later.
    """
    rows, rhs, incident = {}, {}, {}
    for j, items in equations.items():
        budget -= 1 + len(items)
        if budget < 0 or monotonic() >= end:
            return
        encoded = _integers(items, costs[j])
        if encoded is None:
            return
        rows[j], rhs[j] = encoded
        for i in items:
            incident.setdefault(i, set()).add(j)
    queue = [(len(row), j) for j, row in rows.items()]
    heapify(queue)
    pivots = []
    while queue:
        length, j = heappop(queue)
        if j not in rows or len(rows[j]) != length:
            continue
        if budget < 0 or monotonic() >= end:
            return
        row, b = rows.pop(j), rhs.pop(j)
        if not row:
            if b:
                return
            continue
        i = min(row, key=lambda i: (not seed.get(i), len(incident[i]), abs(row[i]).bit_length(), i))
        a = row.pop(i)
        pivots.append((i, row, b, a))
        for k in row:
            incident[k].remove(j)
        for t in incident.pop(i) - {j}:
            target = rows[t]
            budget -= 2*len(row)+len(target)+2
            if budget < 0:
                return
            v = target.pop(i)
            div = gcd(a, v)
            left, right = a//div, v//div
            # Remove shared factors immediately to control bit growth.
            if left != 1:
                for k in target:
                    target[k] *= left
            for k, w in row.items():
                if k not in target:
                    incident[k].add(t)
                z = target.get(k, 0) - right*w
                if z:
                    target[k] = z
                else:
                    del target[k]
                    incident[k].remove(t)
            r = left*rhs[t] - right*b
            common = gcd(r, *target.values())
            if common > 1:
                r //= common
                for k in target:
                    target[k] //= common
            if r.bit_length() > 1024 or any(w.bit_length() > 1024 for w in target.values()):
                return
            rhs[t] = r
            heappush(queue, (len(target), t))

    result = seed.copy()
    for i, row, b, a in reversed(pivots):
        if monotonic() >= end:
            return
        v = F(b - sum(w*result[k] for k, w in row.items() if result.get(k)), a)
        if max(v.numerator.bit_length(), v.denominator.bit_length()) > 384:
            return
        result[i] = v
    return result


def _components(columns, source, prices, costs):
    """Keep exactly the connected components with nonzero basic residuals."""
    terms = {j: {} for j in columns}
    links = {}
    for i, row in source.items():
        for j, v in row.items():
            if j in terms and v:
                terms[j][i] = v
                links.setdefault(i, []).append(j)
    todo = [j for j, row in terms.items() if
            sum(v*prices[i] for i, v in row.items() if prices.get(i)) != costs[j]]
    touched = {}
    while todo:
        j = todo.pop()
        if j not in touched:
            touched[j] = terms[j]
            for i in terms[j]:
                todo.extend(links.pop(i, ()))
    return touched


def _correct(p, basic, nonbasic, sparse, lower, end):
    if monotonic() >= end or not basic or len(nonbasic) != len(basic):
        return
    seed = {int(i): F(v) for i, v in sparse if int(i) in nonbasic}
    source = {i: p['rows'][i][1] for i in nonbasic}
    # The price of a basic slack is zero. A feasible dual has zero reduced
    # cost on basic structural columns. These conditions are only hints.
    # If fill or bit growth stops the full solve, try only the equations
    # whose residuals could otherwise require an infinite endpoint.
    frames = [basic]
    exposed = {j for j in basic if p['lower'][j] is None or p['upper'][j] is None}
    if exposed and exposed != basic:
        frames.append(exposed)
    for columns in frames:
        if monotonic() >= end or not columns:
            break
        system = _components(columns, source, seed, p['cost'])
        if not system:
            break
        values = _solve(system, p['cost'], seed, end)
        if values is not None and monotonic() < end:
            proposal = [[str(i), str(y)] for i, y in sorted(values.items()) if y]
            try:
                value = tree43.priced(p, proposal)
            except ValueError:
                pass
            else:
                if (lower is None or value > lower) and monotonic() < end:
                    return proposal
                return


def propose(p, model, sparse, lower, end):
    """Use the active LP basis only to propose a strictly better checked price."""
    if monotonic() >= end:
        return
    from highspy import HighsBasisStatus
    basis = model.getBasis()
    if not basis.valid or len(basis.row_status) != len(p['rows']) or len(basis.col_status) != len(p['cost']):
        return
    state = HighsBasisStatus.kBasic
    basic = {j for j, s in enumerate(basis.col_status) if s == state}
    active = {i for i, s in enumerate(basis.row_status) if s != state}
    return _correct(p, basic, active, sparse, lower, end)
