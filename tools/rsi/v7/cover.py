"""Primal heuristic for unit-cost 0/1 covering with optional continuous columns.

Four continuous columns whose supports XOR to zero can be set to one half
while keeping every row activity integral. That leaves an integer multicover.
Try fixed-cardinality swaps on each residual problem. Failure says nothing
about a lower bound. The caller must independently check any returned point.
"""
from fractions import Fraction
from itertools import combinations
from math import ceil
from random import Random


def _halves(masks, continuous):
    """Find distinct pairs of pairs with the same XOR, using bounded memory."""
    yield ()
    seen = {}
    emitted = set()
    for a, b in combinations(continuous, 2):
        key = masks[a] ^ masks[b]
        matches = seen.setdefault(key, [])
        for i, j in matches:
            support = tuple(sorted((i, j, a, b)))
            if len(set(support)) == 4 and support not in emitted:
                yield support
                emitted.add(support)
                if len(emitted) == 16:
                    return
        if len(matches) < 4:
            matches.append((a, b))


def _repair(masks, columns, rhs, free, k, steps):
    """Find k columns covering rhs by minimizing sum of positive deficits."""
    if not 0 <= k <= len(free) or max(rhs) > k:
        return None
    if sum(max(0, r) for r in rhs) > sum(sorted(
            (masks[j].bit_count() for j in free), reverse=True)[:k]):
        return None
    rng = Random(0)
    chosen = set(rng.sample(free, k))
    spare = set(free) - chosen
    tabu = [-1] * len(columns)
    tenure = min(3, k-1, len(spare)-1)
    slack = [sum(columns[j][i] for j in chosen)-b for i, b in enumerate(rhs)]
    for step in range(steps+1):
        need = sum(1 << i for i, s in enumerate(slack) if s < 0)
        if not need:
            return chosen
        if step == steps or not chosen or not spare:
            break
        tight = need | sum(1 << i for i, s in enumerate(slack) if s == 0)
        adds = [(j, (masks[j] & need).bit_count()) for j in spare if tabu[j] < step]
        best, moves = -len(rhs)-1, []
        for i in chosen:
            if tabu[i] >= step:
                continue
            # A removal damages tight or deficient rows unless the new
            # column replaces it. Count simultaneous changes exactly.
            risk = masks[i] & tight
            for j, gain in adds:
                score = gain - (risk & ~masks[j]).bit_count()
                if score > best:
                    best, moves = score, [(i, j)]
                elif score == best:
                    moves.append((i, j))
        if not moves:
            break
        i, j = rng.choice(moves)
        tabu[i] = tabu[j] = step+tenure
        chosen.remove(i)
        chosen.add(j)
        spare.remove(j)
        spare.add(i)
        slack = [s+x-y for s, x, y in zip(slack, columns[j], columns[i], strict=True)]
    return None


def improve(problem, incumbent):
    """Propose a strictly cheaper point or, without an incumbent, any cover."""
    cost, rows = problem['cost'], problem['rows']
    n = len(cost)
    if not (0 < n <= 256 and 0 < len(rows) <= 512 and cost[0] > 0
            and all(c == cost[0] for c in cost)
            and all(u == 1 for u in problem['upper'])
            and all(s == 'G' and b.denominator == 1 and all(x in (0, 1) for x in a)
                    for s, a, b in rows)):
        return None

    columns = list(zip(*[list(map(int, a)) for _, a, _ in rows], strict=True))
    masks = [sum(x << i for i, x in enumerate(col)) for col in columns]
    demand = [int(b) for _, _, b in rows]
    continuous = [j for j, integer in enumerate(problem['integer']) if not integer]
    best, result = n+1, None
    if incumbent is not None:
        best = sum(map(Fraction, incumbent))
    else:
        # Favor columns covering the most under-satisfied rows.
        need = demand[:]
        keep = set()
        while max(need) > 0:
            weights = [max(0, r)**2 for r in need]
            gains = [sum(w for w, x in zip(weights, col) if x)
                     if j not in keep else 0 for j, col in enumerate(columns)]
            j = gains.index(max(gains))
            if not gains[j]:
                return None
            keep.add(j)
            need = [r-a for r, a in zip(need, columns[j])]
        result = [str(int(j in keep)) for j in range(n)]
        best = len(keep)

    # Each neighborhood scores at most n²/4 swaps per step.
    budget = min(4096, 4_000_000 // (n*n))
    for halves in _halves(masks, continuous):
        if best <= max(demand) or budget <= 0:
            break
        free = [j for j in range(n) if j not in halves]
        rhs = [b-sum(columns[j][i] for j in halves)//2 for i, b in enumerate(demand)]
        while budget > 0:
            k = ceil(best)-1-len(halves)//2
            steps = min(256, budget)
            budget -= steps
            found = _repair(masks, columns, rhs, free, k, steps)
            if found is None:
                break
            result = ['1/2' if j in halves else str(int(j in found)) for j in range(n)]
            best = k + len(halves)//2
    return result
