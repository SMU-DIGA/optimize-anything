"""Separation heuristic. Only cover42 can authorize the exported bound."""
from collections import defaultdict
from math import floor, isfinite
from time import monotonic

from advance import cover42
from milp import bounds17, dual


def _sources(p, x, aggregate, end):
    """Try both sides and cancel intermediate flows in connected balances."""
    eq = {}
    incidence = defaultdict(list)
    for i, (lo, row, hi) in enumerate(p['rows'], 1):
        if monotonic() >= end:
            return
        if not 1 <= len(row) <= 90:
            continue
        if lo is not None and lo != 0:
            yield (i,)
        if hi is not None and hi != 0:
            yield (-i,)
        if aggregate and lo is not None and lo == hi:
            eq[i] = row
            for j, a in row.items():
                if not p['integer'][j]:
                    incidence[j, a].append(i)
    # Grow around the largest active boundary column. Only original
    # equalities are used here and every sum is reconstructed during replay.
    for i, terms in eq.items():
        if monotonic() >= end:
            return
        if not p['rows'][i-1][0]:
            continue
        group = {i}
        frontier = defaultdict(int, terms)
        for _ in range(7):
            if monotonic() >= end:
                return
            choices = [(abs(x[j]*float(a)), k) for j, a in frontier.items()
                       if a for k in incidence.get((j, -a), ()) if k not in group]
            if not choices:
                break
            _, k = max(choices)
            group.add(k)
            for j, a in eq[k].items():
                frontier[j] += a
            yield tuple(sorted(group))
            yield tuple(sorted(-t for t in group))


def _plans(basis, row, x):
    # With a large unused capacity, keeping x as slack can be better than
    # paying for the whole gate. Vary which such flows remain in the row.
    empty = frozenset()
    linked = row.keys() & basis.link.keys()
    pos = {j for j in linked if row[j] > 0}
    used = {j for j in linked if x[j] > 1e-7}
    close = {j for j in linked if x[j]+1e-7 >=
             0.75*float(basis.link[j][0])*x[basis.link[j][1]]}
    upper = {j for j in row if j in basis.cap and not basis.p['integer'][j]
             and x[j] >= 0.8*float(basis.cap[j])}
    seen = set()
    for gates, caps in ((pos, empty), (linked, empty), (close & pos, empty),
                        (used, empty), (linked - upper, upper), (empty, empty)):
        key = frozenset(gates), frozenset(caps)
        if key not in seen:
            seen.add(key)
            yield key


def _best(basis, row, demand, gates, caps, x):
    terms, d, slack, offset = basis.project(row, demand, gates, caps)
    if not terms:
        return
    s = float(offset) + sum(float(a)*x[j] for j, a in slack.items())
    if not any(abs(x[j]-round(x[j])) > 1e-7 for j in terms):
        return
    values = sorted({abs(a) for a in terms.values() if a})
    scales = values[::max(1, (len(values)+9)//10)] + [values[-1]*2+abs(d)]
    flip = {j for j in terms if j in basis.cap and x[j] > float(basis.cap[j])/2}
    best, score = None, 1e-7
    for reflected in ([set(), flip] if flip else [set()]):
        b = float(d - sum(terms[j]*basis.cap[j] for j in reflected))
        items = [(-float(a), float(basis.cap[j])-x[j]) if j in reflected else (float(a), x[j])
                 for j, a in terms.items()]
        for scale in scales:
            delta = float(scale)
            if not 1e-10 < delta < 1e12:
                continue
            k = floor(b/delta)
            r = b-k*delta
            if min(r, delta-r) < 1e-8*delta:
                continue
            value = (k+1)*r - s
            for a, y in items:
                q = floor(a/delta)
                value -= (q*r+min(r, a-q*delta))*y
            violation = value/r
            if violation > score:
                best, score = (reflected, scale), violation
    if best:
        return score, *best


def _ids(items):
    return list(map(str, sorted(items)))


def separate(basis, x, end, *, aggregate=True):
    """Rank by violation relative to one residual unit. Recheck selected rows."""
    for j, (m, y) in basis.link.items():
        if x[j] > float(m)*x[y]+1e-7:
            yield 2.0, [str(j)]
    seen = set()
    for ids in _sources(basis.p, x, aggregate, end):
        if monotonic() >= end:
            break
        if ids in seen:
            continue
        seen.add(ids)
        row, d = basis.aggregate(ids)
        if not row or not d or len(row) > 100:
            continue
        for gates, caps in _plans(basis, row, x):
            choice = _best(basis, row, d, gates, caps, x)
            if choice:
                strength, flip, scale = choice
                yield strength, [_ids(ids), _ids(gates), _ids(caps), _ids(flip), str(scale)]


def _certificate(p, solution, specs):
    if not solution.dual_valid or not all(map(isfinite, solution.row_dual)):
        return
    n = len(p['rows'])
    prices = dual._rationalize(p['rows'] + [(0, {}, None)]*len(specs), solution.row_dual)
    active = [(s, v) for s, v in zip(specs, prices[n:], strict=True) if v > 0]
    if not active or len(active) > 512:
        return
    return dict(kind='residual_cover', rows=[s for s,_ in active],
                prices=list(map(str, prices[:n]+[v for _,v in active])))


def _branch(p, rows, model, specs, score, end):
    """Price a common set of cuts separately on both sides of one split."""
    split = bounds17._splits(dict(p, rows=rows), model, end, score, 24)
    if not split:
        return
    n = len(p['rows'])
    keep = [i for i in range(len(specs))
            if split['left'][n+i] != '0' or split['right'][n+i] != '0']
    if not keep:
        return
    for side in ('left', 'right'):
        split[side] = split[side][:n] + [split[side][n+i] for i in keep]
    return dict(kind='residual_cover', rows=[specs[i] for i in keep], **split)


def propose(p, end, *, aggregate=True, passes=6, branch=True, pass_seconds=0.20):
    """Repeatedly price the exact cuts. Stop at the last certified improvement."""
    if monotonic() >= end:
        return
    basis = cover42.Basis(p)
    if not basis.link:
        return
    model = dual.solve_lp(p, end)
    if model is None:
        return
    solution = model.getSolution()
    seen, specs, rows = set(), [], p['rows'].copy()
    best = score = None
    for _ in range(passes):
        if monotonic()+0.025 >= end or not solution.value_valid:
            break
        x = solution.col_value
        if not all(map(isfinite, x)):
            break
        stop = min(end-0.025, monotonic()+pass_seconds)
        candidates = list(separate(basis, x, stop, aggregate=aggregate))
        added = 0
        for _, spec in sorted(candidates, key=lambda t: -t[0]):
            if added >= 144 or monotonic()+0.025 >= end:
                break
            try:
                lo, row, _ = basis.derive(spec)
            except ValueError:
                continue
            key = lo, tuple(sorted(row.items()))
            if key in seen or not row or float(lo)-sum(float(a)*x[j] for j,a in row.items()) <= 1e-7:
                continue
            seen.add(key)
            rows.append((lo, row, None))
            specs.append(spec)
            added += 1
        if not added:
            break
        model = dual.solve_lp(dict(p, rows=rows), end)
        if model is None:
            break
        solution = model.getSolution()
        cert = _certificate(p, solution, specs)
        if cert is None:
            continue
        try:
            value = cover42.verify(p, cert)
        except ValueError:
            continue
        if score is None or value > score:
            best, score = cert, value
    if branch and best and model is not None and monotonic()+0.15 < end:
        try:
            pair = _branch(p, rows, model, specs, score, end)
            if pair and cover42.verify(p, pair) > score:
                return pair
        except (ValueError, ArithmeticError, RuntimeError):
            pass
    return best
