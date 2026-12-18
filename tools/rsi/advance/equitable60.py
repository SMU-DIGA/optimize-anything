"""Exact lifting for continuous equality LPs with interchangeable groups.

Refine the two sides of the coefficient graph until every row in a class
has the same coefficient sum into each column class and vice versa. The
multisets used here are a sufficient, possibly stricter, criterion.
"""
from collections import Counter
from fractions import Fraction
from time import monotonic

from advance import exact56, lp
from milp.dual import _relaxation


def _ids(keys):
    seen = {}
    return [seen.setdefault(key, len(seen)) for key in keys]


def _refine(edges, old, neighbors, end):
    groups, result = {}, []
    for i, incident in enumerate(edges):
        if monotonic() >= end:
            return None
        key = old[i], tuple(sorted((neighbors[j], label) for j, label in incident))
        result.append(groups.setdefault(key, len(groups)))
    return result


def reduce(p, end):
    """Return one equality per row class, with summed costs per column class."""
    rows, costs = p['rows'], p['cost']
    if (monotonic() >= end or not rows or not costs or any(p['integer'])
            or any(lo != 0 for lo in p['lower']) or any(hi is not None for hi in p['upper'])
            or any(lo is None or lo != hi for lo, _, hi in rows)
            or sum(len(r) for _, r, _ in rows) > 250_000):
        return None
    rid, cid = _ids(lo for lo, _, _ in rows), _ids(costs)
    labels, horizontal, vertical = {}, [], [[] for _ in costs]
    for i, (_, row, _) in enumerate(rows):
        if monotonic() >= end:
            return None
        horizontal.append([])
        for j, a in row.items():
            label = labels.setdefault(a, len(labels))
            horizontal[i].append((j, label))
            vertical[j].append((i, label))

    for _ in range(12):
        r = _refine(horizontal, rid, cid, end)
        if r is None or max(r) + 1 == len(rows):
            return None
        c = _refine(vertical, cid, r, end)
        if c is None or max(c) + 1 == len(costs):
            return None
        if r == rid and c == cid:
            break
        rid, cid = r, c
    else:
        return None  # Never use an unfinished partition.

    reduced = []
    for i, (rhs, row, _) in enumerate(rows):
        if rid[i] != len(reduced):
            continue  # Class numbers follow first occurrence.
        sums = {}
        for j, a in row.items():
            k = cid[j]
            sums[k] = sums.get(k, 0) + a
        reduced.append((rhs, {k: v for k, v in sums.items() if v}, rhs))
    n = max(cid) + 1
    cost = [Fraction(0)] * n
    for j, k in enumerate(cid):
        cost[k] += costs[j]
    return (dict(cost=cost, integer=[False]*n, offset=p['offset'], rows=reduced,
                 lower=[Fraction(0)]*n, upper=[None]*n), rid, cid)


def solve(p, end):
    """Use crossover to find a sparse basis, then verify in the original coordinates."""
    partition = reduce(p, end)
    if partition is None or monotonic() >= end:
        return None
    import highspy as h
    small, rid, cid = partition
    model = h.Highs()
    for key, value in [('output_flag', False), ('threads', 1), ('parallel', 'off'),
                       ('solver', 'ipm'), ('run_crossover', 'on')]:
        if model.setOptionValue(key, value) != h.HighsStatus.kOk:
            return None
    if model.passModel(_relaxation(small, None)) == h.HighsStatus.kError:
        return None
    left = end - monotonic()
    if (left <= 0 or model.setOptionValue('time_limit', left * 0.65) != h.HighsStatus.kOk
            or model.run() == h.HighsStatus.kError or monotonic() >= end
            or model.getModelStatus() != h.HighsModelStatus.kOptimal):
        return None
    result = lp._second(small, model.getBasis(), end)
    if result is None or monotonic() >= end:
        return None

    # Each column in class J sees the same sum from row class I. Distributing
    # its price evenly gives 1/|J| of the reduced column's dual activity,
    # matching the same fraction of the summed objective coefficient.
    counts = Counter(rid)
    prices = [Fraction(v) / counts[k] for k, v in enumerate(result['prices'])]
    values = list(map(Fraction, result['point']))
    x, y = [values[k] for k in cid], [prices[k] for k in rid]
    if exact56.objective(p, x) != exact56.bound(p, y) or monotonic() >= end:
        return None
    evidence = dict(point=list(map(str, x)), prices=list(map(str, y)))
    return evidence if lp._fits(evidence, 8192) and monotonic() < end else None
