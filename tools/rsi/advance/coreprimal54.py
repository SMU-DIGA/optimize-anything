"""Heuristic two-block search for binary packing. No bound is inferred.

Rank deviations from a dual-guided plan by the sum of their absolute
reduced costs. Keep a bounded list per side, then intersect capacity masks
to find profitable partners without materializing the Cartesian product.
"""
from time import monotonic

from advance import core54
from milp.verify import objective


def _labels(np, losses, delta, limit, end):
    """Bounded subset sums in order of disagreement with the dual plan."""
    cost = np.zeros(1)
    bits = np.zeros(1, np.uint64)
    for i, loss in enumerate(losses):
        if monotonic() >= end:
            return None
        if len(cost) < limit:
            size = len(cost)
        else:
            # Losses are nonnegative and nondecreasing. No further item
            # can enter this bounded list once its own penalty is too high.
            if loss >= cost[-1]:
                break
            size = np.searchsorted(cost, cost[-1]-loss, side='right')
        weights = np.concatenate((cost, cost[:size]+loss))
        masks = np.concatenate((bits, bits[:size] | np.uint64(1 << i)))
        selected = np.argsort(weights, kind='stable')[:limit]
        cost, bits = weights[selected], masks[selected]
    # Evaluate a byte of toggles at once. The eligibility limits keep every
    # partial resource sum and profit inside signed 64-bit arithmetic.
    totals = np.zeros((len(bits), delta.shape[1]), np.int64)
    for k in range(0, len(delta), 8):
        group = delta[k:k+8]
        patterns = (np.arange(256)[:, None] >> np.arange(len(group))) & 1
        totals += (patterns @ group)[(bits >> k) & 255]
    return bits, totals


def _join(np, left, right, free, best, end):
    """Right labels arrive sorted by increasing profit. Return an improving pair."""
    # A 32-label bucket can add false positives at its upper edge. Refining
    # them against all original integer capacities saves most index memory.
    n = len(right)
    capacities = free-left[:, 1:]
    ranks, tables = [], []
    for j in range(capacities.shape[1]):
        if monotonic() >= end:
            return None
        q = np.argsort(right[:, j+1], kind='stable')
        rank = np.searchsorted(right[q, j+1], capacities[:, j], side='right')
        ranks.append((rank+31)//32)
        packed = np.zeros(((n+31)//32, (n+7)//8), np.uint8)
        np.bitwise_or.at(packed, (np.arange(n)//32, q >> 3), 1 << (q & 7))
        masks = [int.from_bytes(row, 'little') for row in np.bitwise_or.accumulate(packed, axis=0)]
        tables.append([0, *masks])
    choices = np.stack(ranks, axis=1).tolist()
    profits = right[:, 0].tolist()
    winner = None
    for i, (gain, limits) in enumerate(zip(left[:, 0].tolist(), choices)):
        if i % 16 == 0 and monotonic() >= end:
            break
        mask = tables[0][limits[0]]
        for j in range(1, len(tables)):
            mask &= tables[j][limits[j]]
            if not mask:
                break
        while mask:
            k = mask.bit_length()-1
            if gain+profits[k] <= best:
                break
            if (right[k, 1:] <= capacities[i]).all():
                best = gain+profits[k]
                winner = i, k, best
                break
            mask ^= 1 << k
    return winner


def _greedy(p, changes):
    """Take profitable items by price-weighted load per unit of profit."""
    slack = [int(hi) for _, _, hi in p['rows']]
    point = [0]*len(changes)
    # For a nonzero signed profit change d, loss/d equals scaled load
    # per unit of profit minus SCALE. Take free items first.
    items = [t for t in changes if t[1]]
    for _, _, loads, j in sorted(items, key=lambda t: (t[0]/t[1], -abs(t[1]))):
        if all(abs(a) <= b for a, b in zip(loads, slack)):
            slack = [b-abs(a) for a, b in zip(loads, slack)]
            point[j] = 1
    return point


def propose(p, end, prices, stats):
    """Return a verified binary plan or None. Prices refer to upper rows."""
    if (monotonic() >= end or not core54.eligible(p) or len(prices) != len(p['rows'])
            or any(t < 0 for t in prices)):
        return None
    import numpy as np
    weights = [min(10**15, round(t*core54.SCALE)) for t in prices]
    _, _, _, _, base, profit, remaining, changes = core54.partition(p, weights, 0)
    point = _greedy(p, changes)
    best = int(p['offset']-objective(p, point))-profit
    # At most 64 decisions on each side. Other columns keep their base
    # values. A bounded neighborhood is useful even without a full proof.
    changes = changes[:128]
    losses = np.array([float(t[0]) for t in changes])
    delta = np.array([[t[1], *t[2]] for t in changes], np.int64)
    free = np.array(remaining, np.int64)
    y = np.array(weights, float)
    rows = len(prices)
    limit = 24576 if rows <= 6 else 65536 if rows <= 12 else 32768
    stats.update(labels=[], joins=0, queries=0)
    blocks = [list(range(k, len(changes), 2)) for k in (0, 1)]
    result = []
    for cols in blocks:
        labels = _labels(np, losses[cols], delta[cols], limit, end)
        if labels is None:
            return point
        result.append(labels)
        stats['labels'].append(len(labels[0]))
    (x, left), (z, right) = result
    winner = None
    # Establish an incumbent on a small central neighborhood, then group
    # right labels by profit. No left partner needs an entire group when
    # even its best profit is too low, or the cheapest weighted load is
    # already too high for the residual budget. Floating prices only guide
    # search. Actual feasibility and comparisons use integer quantities.
    order = np.argsort(right[:, 0], kind='stable')
    load = right[:, 1:] @ y
    available = (free-left[:, 1:]) @ y
    groups = [np.argsort(right[:4096, 0], kind='stable')]
    if max(len(left), len(right)) > 4096:
        groups.extend(order[i:i+2048] for i in range(0, len(order), 2048))
    for step, idx in enumerate(groups):
        if monotonic() >= end:
            break
        if step == 0:
            active = np.arange(min(len(left), 4096))
        else:
            active = np.flatnonzero((left[:, 0]+right[idx[-1], 0] > best)
                                    & (available >= load[idx].min()))
        if not len(active):
            continue
        stats['joins'] += 1
        stats['queries'] += len(active)
        pair = _join(np, left[active], right[idx], free, best, end)
        if pair is not None:
            i, j, best = pair
            winner = int(x[active[i]]), int(z[idx[j]])
    if winner is not None:
        point = [0]*len(p['cost'])
        for j in base:
            point[j] = 1
        for cols, mask in zip(blocks, winner):
            for i, k in enumerate(cols):
                point[changes[k][3]] ^= (mask >> i) & 1
    objective(p, point)
    return point
