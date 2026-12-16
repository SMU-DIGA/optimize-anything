"""Propose packing prices by separating sampled assignments of the tail.

The samples, floating comparisons and LP solutions are search hints only.
Any nonnegative price vector is admissible. The exact traversal independently
recomputes every bound with the rounded integer prices.
"""
from time import monotonic

from advance import core54
from milp import dual


def _sample(np, rng, reduced, gaps, depth, end):
    """Branch in decreasing root penalty, thinning survivors at each level."""
    assignments = np.empty((1, 0))
    residual = gaps[None, :]
    for row in reduced.T[:depth]:
        if monotonic() >= end:
            return None
        # Each price charges for disagreement with its own preferred bit.
        residual = np.vstack((residual-np.maximum(row, 0), residual+np.minimum(row, 0)))
        keep = np.flatnonzero(residual.min(axis=1) >= -1e-7)
        if not len(keep):
            return None
        if len(keep) > 384:
            keep = rng.choice(keep, size=384, replace=False)
        residual = residual[keep]
        parent = len(assignments)
        assignments = np.column_stack((assignments[keep % parent], keep >= parent))
    return assignments


def propose(p, weights, end, *, limit=128, target=None, width=17, stats=None):
    """Cover surviving tail samples by reoptimizing continuous restrictions.

    Prices are scaled by core54.SCALE. The optional target is the first
    improving *profit*, independent of the model offset. If absent, sample
    against the root ceiling. Failure to find a price proves nothing.
    """
    end = min(end, monotonic()+0.33)
    n = len(p['cost'])
    if (monotonic() >= end or not core54.eligible(p) or len(weights) != len(p['rows'])
            or any(type(t) is not int or not 0 <= t <= core54.MAX_DATA for t in weights)
            or type(width) is not int or not 0 < width < n or type(limit) is not int or limit <= 0
            or (target is not None and (type(target) is not int or target < 0))):
        return []
    ceiling, order, *_ = core54.partition(p, weights, n)
    if target is None:
        target = ceiling//core54.SCALE
    if target*core54.SCALE > ceiling:
        return []
    import highspy
    import numpy as np

    if stats is None:
        stats = {}
    if monotonic() >= end:
        return []
    stats['lp_calls'] = stats.get('lp_calls', 0)+1
    model = dual.solve_lp(p, end)
    if model is None:
        return []
    model.setOptionValue('presolve', 'off')
    order.reverse()
    columns = np.array(order, np.int32)
    profit = np.array([-p['cost'][j] for j in order], float)
    load = np.array([[a.get(j, 0) for j in order] for _, a, _ in p['rows']], float)
    capacity = np.array([b for _, _, b in p['rows']], float)
    rng = np.random.default_rng(55)
    result = []
    # Repeated passes near the core look for violations missed by earlier
    # prices. Increasing depth preserves all previous LP fixings' indices.
    for step in range(1, 9):
        quota = limit*step//8
        if quota <= len(result):
            continue
        depth = max(1, n-width-(8-step)//2)
        prices = np.array([weights, *result], float)/core54.SCALE
        reduced = profit-prices@load
        gaps = prices@capacity-target+np.maximum(reduced, 0).sum(axis=1)
        points = _sample(np, rng, reduced, gaps, depth, end)
        if points is None:
            break
        pool = []
        seen = {tuple(weights), *map(tuple, result)}
        # At most 1 + 8*29 continuous LP attempts, including the root.
        for i in rng.choice(len(points), size=min(29, len(points)), replace=False):
            if monotonic() >= end:
                return result
            point = points[i]
            if model.changeColsBounds(depth, columns[:depth], point, point) == highspy.HighsStatus.kError:
                continue
            stats['lp_calls'] += 1
            if (model.run() == highspy.HighsStatus.kError
                    or model.getModelStatus() != highspy.HighsModelStatus.kOptimal):
                continue
            y = tuple(min(core54.MAX_DATA, max(0, round(-v*core54.SCALE)))
                      for v in model.getSolution().row_dual)
            if y not in seen:
                pool.append(y)
                seen.add(y)
        if not pool:
            continue
        # Evaluate each proposal on the whole batch. Greedily retain prices
        # that cut the largest number of as yet uncovered assignments.
        prices = np.array(pool, float)/core54.SCALE
        reduced = profit-prices@load
        free = prices@capacity-target+np.maximum(reduced[:, depth:], 0).sum(axis=1)
        cuts = free[:, None]+reduced[:, :depth]@points.T < -1e-7
        while len(result) < quota:
            scores = cuts.sum(axis=1)
            best = scores.argmax()
            if not scores[best]:
                break
            result.append(list(pool[best]))
            cuts[:, cuts[best]] = False
    return result
