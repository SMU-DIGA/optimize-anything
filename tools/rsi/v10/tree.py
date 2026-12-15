"""Best-bound integer search with warm-started dual simplex.

The floating tableau proposes splits, feasible points and row prices only.
Every result has to survive exact replay, including boxes still on the queue.
"""
from fractions import Fraction
from heapq import heappush, heappop
from math import floor, lcm
from time import monotonic

import numpy as np

from v6.basis import _search, _NoBasis
from v7.root import _value

EPS = 1e-8


def _root(p):
    n = len(p['names'])
    rows = [(i, k, {j: v for j, v in enumerate(a) if v}, b)
            for i, (k, a, b) in enumerate(p['rows'])]
    rows += [(None, 'L', {j: 1}, u) for j, u in enumerate(p['upper']) if u is not None]
    # Leave room for rationalizing prices when a column has no upper bound.
    cost = [float(c) - (1e-5 if u is None else 0)
            for c, u in zip(p['cost'], p['upper'], strict=True)]
    basis, _ = _search(rows, cost)
    m = len(rows)
    mat = np.zeros((m, n+m+1))
    for i, (_, kind, a, rhs) in enumerate(rows):
        for j, v in a.items():
            mat[i, j] = v
        mat[i, n+i] = -1 if kind == 'G' else 1
        mat[i, -1] = rhs
    tab = np.zeros((m+1, n+m+1))
    tab[:-1] = np.linalg.solve(mat[:, basis], mat)
    tab[-1, :n] = cost
    tab[-1] -= tab[-1, basis] @ tab[:-1]
    return tab, basis


def _child(state, j, k, sign):
    """Insert xⱼ ≤ k or −xⱼ ≤ −(k+1), then restore primal feasibility."""
    parent, basic = state
    h, w = parent.shape
    tab = np.zeros((h+1, w+1))
    tab[:h, :w-1], tab[:h, -1] = parent[:, :-1], parent[:, -1]
    tab[-1] = tab[-2]
    tab[-2] = -sign * tab[basic.index(j)]
    tab[-2, j], tab[-2, -2] = 0, 1
    tab[-2, -1] += k if sign > 0 else -k-1
    basis = basic + [w-1]
    for _ in range(256):
        i = tab[:-1, -1].argmin()
        if tab[i, -1] >= -EPS:
            return tab, basis
        eligible = np.flatnonzero(tab[i, :-1] < -EPS)
        if not len(eligible):
            # A negative RHS with nonnegative tableau coefficients is a
            # candidate separating row. The final lower bound uses prices only.
            tab[-1] += 1e5 * tab[i]
            return tab, None
        ratios = np.maximum(0, tab[-1, eligible]) / -tab[i, eligible]
        enter = eligible[ratios.argmin()]
        tab[i] /= tab[i, enter]
        col = tab[:, enter].copy()
        col[i] = 0
        tab -= col[:, None]*tab[i]
        tab[:, enter] = 0
        tab[i, enter] = 1
        basis[i] = int(enter)
    raise _NoBasis


def _prices(values, finite):
    # Small common denominators preserve equality at fractional optima.
    if finite:
        fracs = [Fraction(float(v)).limit_denominator(10000) for v in values]
        scale = lcm(*(v.denominator for v in fracs))
        if scale <= 2**50:
            return [scale, [int(v*scale) for v in fracs]]
    scale = 10**12
    return [scale, [round(float(v)*scale) for v in values]]


def _polish(p, prior, centers, deadline):
    """Use node relaxations as diverse starts for the v7 integer repair walk."""
    n = len(p['cost'])
    price = np.abs(np.array(list(map(Fraction, prior['dual'])), float))
    weight = price + max(.5*price.mean(), .01)
    a = np.array([v for _, v, _ in p['rows']], float)
    b = np.array([b for _, _, b in p['rows']], float)
    cost = np.array(p['cost'], float)
    upper = np.array([float(t) if t is not None else np.inf for t in p['upper']])
    incumbent = np.array(list(map(Fraction, prior['point'])), float)
    rng = np.random.default_rng(811)
    moves = np.vstack((a.T, -a.T))
    delta = np.concatenate((cost, -cost))
    best, winner = incumbent @ cost, None
    batch = 48
    picks = np.array(centers)[rng.integers(0, len(centers), batch)]
    x = np.floor(picks + rng.random((batch, n)))
    x[:4] = incumbent
    tabu = np.zeros((batch, n*2), int)
    ii = np.arange(batch)
    steps = min(12000, 600_000_000//(batch*n*len(b)))
    for step in range(steps):
        if step % 32 == 0 and monotonic() >= deadline:
            break
        slack = x @ a.T - b
        objectives = np.where((slack <= EPS).all(1), x @ cost, np.inf)
        if objectives.min() < best-EPS:
            best = objectives.min()
            winner = x[objectives.argmin()].copy()
        penalty = np.maximum(0, slack[:, None, :] + moves) @ weight
        scores = delta + penalty*rng.uniform(1.1, 7, (batch, 1))
        scores[tabu > step] = np.inf
        scores[:, n:][x < 1] = np.inf
        scores[:, :n][x >= upper] = np.inf
        move = scores.argmin(1)
        ok = np.isfinite(scores[ii, move])
        i, j = ii[ok], move[ok]
        tabu[i, (j+n) % (2*n)] = step+rng.integers(2, 10, len(i))
        x[i, j % n] += np.where(j < n, 1, -1)
    return list(map(int, winner)) if winner is not None else None


def search(p, prior, deadline):
    """Return a possibly incomplete proof tree and the best exact point found."""
    n, m = len(p['names']), len(p['rows'])
    if not (1 <= n <= 96 and 1 <= m <= 128
            and all(k in ('L', 'G') for k, _, _ in p['rows'])
            and all(u is None or u.denominator == 1 for u in p['upper'])):
        return None
    sign = np.array([1 if k == 'G' else -1 for k, _, _ in p['rows']])
    finite = None not in p['upper']
    integer = np.asarray(p['integer'])
    point = prior['point']
    best = _value(p, list(map(Fraction, point)))
    polish = all(integer) and not finite and all(k == 'L' for k, _, _ in p['rows'])
    tree, queue, centers = [], [], []
    number = 0

    def consider(state, node, depth):
        nonlocal best, point, number
        tab, basis = state
        if not np.isfinite(tab).all():
            raise _NoBasis
        y = sign * np.maximum(0, tab[-1, n:n+m])
        node[:] = _prices(y, finite)
        value = -tab[-1, -1]
        if basis is None or value >= float(best)-EPS:
            return
        x = np.zeros(tab.shape[1]-1)
        x[basis] = tab[:-1, -1]
        x = x[:n]
        dist = abs(x - np.rint(x))*integer
        if polish:
            centers.append(x.copy())
        j = int(dist.argmax())
        if dist[j] <= EPS:
            exact = [Fraction(float(t)).limit_denominator(1000000) for t in x]
            score = _value(p, exact)
            if score is not None and score < best:
                point, best = list(map(str, exact)), score
        elif depth < 80 and 0 <= x[j] < 2**53:
            number += 1
            heappush(queue, (value, number, state, j, floor(x[j]), node, depth))

    # A queued node already carries its own exact-replay witness. Only
    # replace it once both children are ready. Unvisited boxes never vanish.
    limit = min(768, 3_800_000//(n*m), 16_000_000//(2*n+m+48)**2)
    try:
        with np.errstate(over='raise', invalid='raise', divide='raise'):
            consider(_root(p), tree, 0)
            for _ in range(limit):
                if not queue or monotonic() >= deadline:
                    break
                value, _, state, j, k, node, depth = heappop(queue)
                if value >= float(best)-EPS:
                    break
                left, right = [], []
                consider(_child(state, j, k, 1), left, depth+1)
                consider(_child(state, j, k, -1), right, depth+1)
                node[:] = [j, k, left, right]
            if centers:
                candidate = _polish(p, prior, centers, deadline)
                value = _value(p, candidate) if candidate is not None else None
                if value is not None and value < best:
                    point = list(map(str, candidate))
    except (_NoBasis, ArithmeticError, np.linalg.LinAlgError):
        pass

    def preorder(node):
        yield node[:2]
        for child in node[2:]:
            yield from preorder(child)

    return dict(rule='tree', point=point, dual=prior['dual'], tree=list(preorder(tree)))
