"""Replay v8 optimality with a bounded integer enumeration, independent of the search."""
from bisect import bisect_right
from fractions import Fraction
from itertools import accumulate

from v7.verify import verify as verify_v7


class WorkLimit(ValueError):
    """Replay did not finish. The claim must not receive optimality credit."""


def supported(p):
    """Small nonnegative integer packings, with finite nonnegative integral boxes."""
    def natural(v, maximum):
        return type(v) in (int, Fraction) and v.denominator == 1 and 0 <= v <= maximum

    n = len(p['names'])
    return (0 < n <= 40 and 0 < len(p['rows']) <= 24
            and len(p['integer']) == len(p['cost']) == len(p['upper']) == n
            and all(b is True for b in p['integer'])
            and all(natural(u, 8) for u in p['upper'])
            and all(type(c) in (int, Fraction) and natural(-c, 1000) for c in p['cost'])
            and all(k == 'L' and len(a) == n and natural(b, 2**31-1)
                    and all(natural(v, 10000) for v in a) for k, a, b in p['rows']))


def _threshold(coefficients, domains):
    """Bit i represents the same suffix assignment in every row, including the cost."""
    sums = [0]
    for coefficient, domain in zip(coefficients, domains, strict=True):
        sums = [s + coefficient * k for k in domain for s in sums]
    masks = {}
    for index, s in enumerate(sums):
        masks[s] = masks.get(s, 0) | (1 << index)
    levels = sorted(masks)
    cumulative = [0, *accumulate((masks[v] for v in levels), int.__or__)]
    return lambda limit: cumulative[bisect_right(levels, limit)]


def _exclude(p, objective, prices):
    # Solve the feasibility question Ax <= b, c.x <= objective - 1.
    # All coefficients, prices and arithmetic here are integral. The positive
    # multiplier of the cost row is arbitrary and need not be a dual optimum.
    scale = 1 << 20
    multipliers = [scale] + [round(-Fraction(y) * scale) for y in prices]
    target = [int(objective)-1] + [int(b) for _, _, b in p['rows']]
    matrix = [p['cost']] + [a for _, a, _ in p['rows']]
    columns = [tuple(map(int, col)) for col in zip(*matrix, strict=True)]
    weighted = [sum(a*b for a, b in zip(col, multipliers)) for col in columns]
    box = list(map(int, p['upper']))
    order = sorted(range(len(box)), key=lambda j: -abs(weighted[j]))
    # At each prefix the unassigned variables can contribute at least
    # sum(min(0, weighted[j]*upper[j])). A negative budget is a contradiction.
    budget = sum(w*b for w, b in zip(multipliers, target))
    budget -= sum(min(0, a*u) for a, u in zip(weighted, box))
    split, count = len(order), 1
    while split and count * (box[order[split-1]] + 1) <= 4096:
        split -= 1
        count *= box[order[split]] + 1
    tail = order[split:]
    domains = [range(box[j] + 1) for j in tail]
    indices = [_threshold([int(row[j]) for j in tail], domains) for row in matrix]
    remaining = 200_000

    def check(i, room, slack):
        nonlocal remaining
        remaining -= 1
        if remaining < 0:
            raise WorkLimit('Packing replay node limit')
        if i == split:
            mask = indices[0](room[0])
            for k in range(1, len(room)):
                if not mask:
                    return
                mask &= indices[k](room[k])
            if mask:
                raise ValueError('Strictly better packing exists')
            return
        j = order[i]
        for value in range(box[j]+1):
            delta = weighted[j]*value - min(0, weighted[j]*box[j])
            if delta <= slack:
                child = [b-a*value for b, a in zip(room, columns[j])]
                if min(child[1:]) >= 0:
                    check(i+1, child, slack-delta)

    check(0, target, budget)


def verify(p, proof):
    """Return exact cost and a lower bound, never promote an incomplete search."""
    if type(proof) is not dict or proof.get('rule') != 'packing':
        return verify_v7(p, proof)
    if not supported(p):
        raise ValueError('Outside the bounded integer packing rule')
    objective, _ = verify_v7(p, dict(proof, rule='lp'))
    _exclude(p, objective, proof['dual'])
    return objective, objective
