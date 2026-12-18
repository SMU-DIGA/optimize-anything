"""Sparse MILP proposals. Return only vectors in the original coordinates."""
from collections import defaultdict
from fractions import Fraction
from time import monotonic


def single_price(p, end):
    """Cancel the only unbounded cost term with an incident row if possible."""
    def missing(j, c):
        return (c > 0 and p['lower'][j] is None) or (c < 0 and p['upper'][j] is None)

    cost = p['cost']
    bad = None
    for j, c in enumerate(cost):
        if missing(j, c):
            if bad is not None:
                return
            bad = j
    if bad is None:
        return
    for i, (lo, row, hi) in enumerate(p['rows']):
        if monotonic() >= end:
            return
        if bad not in row:
            continue
        w = Fraction(cost[bad], row[bad])
        if (lo if w > 0 else hi) is not None and all(
                not missing(j, cost[j] - w*a) for j, a in row.items()):
            prices = [0] * len(p['rows'])
            prices[i] = w
            return prices


def close_choices(p, end):
    """Start at the favorable box endpoints and propagate implications.

    On bits, sum(x) >= k*y with k equal to the number of summands forces
    every x when y is selected. Fill empty exact-one rows in input order.
    A collision can only spoil a proposal, never exclude any other point.
    """
    if (len(p['cost']) > 100_000 or len(p['rows']) > 65_536 or not all(p['integer'])
            or not any(lo == hi == 1 for lo, _, hi in p['rows'])
            or not all(lo in (0, 1) and hi in (0, 1)
                       for lo, hi in zip(p['lower'], p['upper']))):
        return
    groups, edges = [], defaultdict(list)
    for lo, row, hi in p['rows']:
        if monotonic() >= end:
            return
        if lo == hi == 1 and row and all(a == 1 for a in row.values()):
            groups.append(row)
        elif lo == 0 and len(row) >= 2:
            gate = next((j for j, a in row.items() if a == 1 - len(row)), None)
            if gate is not None and all(j == gate or a == 1 for j, a in row.items()):
                edges[gate].extend(j for j in row if j != gate)
    if not groups or not edges:
        return
    x = [int(lo == 1 or (c < 0 and hi == 1))
         for c, lo, hi in zip(p['cost'], p['lower'], p['upper'])]
    stack = [j for j, v in enumerate(x) if v]

    def propagate():
        while stack:
            for j in edges.get(stack.pop(), ()):
                if not x[j]:
                    x[j] = 1
                    stack.append(j)

    for row in groups:
        if monotonic() >= end:
            return
        propagate()
        if not any(x[j] for j in row):
            choice = next((j for j in row if p['upper'][j]), None)
            if choice is None:
                return
            x[choice] = 1
            stack.append(choice)
    propagate()
    return x


def differences(p, end):
    """Greedily meet a weighted switch quota, then relax time differences.

    Try switches pointing forward in column order first. A bounded number
    of sweeps may miss a solution. The quota row itself proposes the price.
    """
    c = p['cost']
    if (len(c) > 32768 or len(p['rows']) > 100_000 or all(p['integer'])
            or None in p['lower'] or monotonic() >= end):
        return
    bits = {j for j, a in enumerate(c) if a}
    if not bits or not all(c[j] > 0 and p['integer'][j] and p['lower'][j] == 0
                           and p['upper'][j] == 1 for j in bits):
        return
    target, arcs, back = None, defaultdict(list), set()
    for i, (lo, row, hi) in enumerate(p['rows']):
        if lo is None or monotonic() >= end:
            return
        if target is None and row.keys() == bits and all(a == c[j] for j, a in row.items()):
            target, quota = i, lo
            continue
        if not 2 <= len(row) <= 3:
            return
        u = v = gate = None
        for j, a in row.items():
            if j in bits:
                gate = j
            elif a == -1:
                u = j
            elif a == 1:
                v = j
        if u is None or v is None or len(row) != 2 + int(gate is not None):
            return
        arcs[v].append((u, lo, gate, row.get(gate, 0)))
        if gate is not None and v <= u:
            back.add(gate)
    if target is None:
        return
    x = p['lower'].copy()
    for j in sorted(bits, key=lambda j: (j in back, -c[j], j)):
        if c[j] <= quota:
            x[j] = 1
            quota -= c[j]
    if quota:
        return
    order = sorted(arcs)
    for _ in range(6):
        changed = False
        for v in order:
            if monotonic() >= end:
                return
            for u, rhs, gate, a in arcs[v]:
                t = x[u] + rhs - (a if gate is not None and x[gate] else 0)
                if t > x[v]:
                    x[v] = t
                    changed = True
        if not changed:
            y = [0] * len(p['rows'])
            y[target] = 1
            return x, y
