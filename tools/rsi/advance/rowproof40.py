"""Replay an integer equality contradiction from the original rational rows.

The trail contains no transformed coefficients or solver state. For each
claimed binary fixing, the cited equality must rule out the other value given
only the earlier fixings. Finally an equality must have no remaining solution.
"""
from math import ceil, floor, gcd, lcm

from milp.verify import require


def _index(s, limit):
    require(type(s) is str and 0 < len(s) <= 5 and s.isascii() and s.isdecimal()
            and str(int(s)) == s and int(s) < limit, 'Invalid equality support index')
    return int(s)


def _small(q):
    return (q is not None and q.numerator.bit_length() <= 256
            and q.denominator.bit_length() <= 256)


def _exclude(p, i, fixed, work):
    """Require an unreachable sum. Exhausting any budget invalidates the proof."""
    lhs, row, rhs = p['rows'][i]
    require(_small(lhs) and lhs == rhs and 0 < len(row) <= 4096, 'Expected a bounded-size equality')
    work -= 1 + len(row)
    require(work >= 0, 'Equality support work limit')
    scale = lhs.denominator
    for j, a in row.items():
        require(p['integer'][j] and a and _small(a) and _small(p['lower'][j])
                and _small(p['upper'][j]), 'Expected bounded integer terms')
        scale = lcm(scale, a.denominator)
        require(scale.bit_length() <= 256, 'Integer scaling limit')

    # Shift each integer to its least contribution. A negative coefficient
    # starts at the upper endpoint. Independent integral steps fill its domain.
    demand = lhs.numerator * (scale // lhs.denominator)
    capacity = 0
    terms = []
    for j, a in row.items():
        lo, hi = ceil(p['lower'][j]), floor(p['upper'][j])
        require(lo <= hi and max(lo.bit_length(), hi.bit_length()) <= 128, 'Integer bounds limit')
        if j in fixed:
            require(lo <= fixed[j] <= hi, 'Fixing outside domain')
            lo = hi = fixed[j]
        c = a.numerator * (scale // a.denominator)
        demand -= min(c * lo, c * hi)
        if lo != hi:
            terms.append((abs(c), hi - lo))
            capacity += abs(c) * (hi - lo)

    # Reversing every displacement preserves reachability at the mirror sum.
    target = min(demand, capacity - demand)
    if target < 0:
        return work
    require(target != 0, 'Equality endpoint is feasible')
    usable = [(w, u) for w, u in terms if w <= target]
    divisor = gcd(*(w for w, _ in usable))
    if not divisor or target % divisor or sum(w*u for w, u in usable) < target:
        return work

    # Unlike search, decompose each original term's multiplicity into binary
    # groups. Each group is at most one plus the sum of all previous groups
    # for that term, so every count through the truncated maximum is covered.
    target //= divisor
    require(target <= 4096, 'Equality support target limit')
    mask = (1 << (target + 1)) - 1
    reachable = 1
    for w, u in usable:
        unit = w // divisor
        left = min(u, target // unit)
        size = 1
        while left:
            work -= 1
            require(work >= 0, 'Equality support work limit')
            batch = min(size, left)
            reachable = (reachable | reachable << (unit * batch)) & mask
            require(not (reachable >> target), 'Equality still has support')
            left -= batch
            size *= 2
    return work


def verify(p, evidence):
    require(type(evidence) is dict and set(evidence) == {'kind', 'trail', 'row'}
            and evidence['kind'] == 'equality_support', 'Expected an equality support proof')
    trail = evidence['trail']
    require(type(trail) is list and len(trail) <= 512, 'Invalid equality support trail')
    fixed = {}
    work = 160_000
    for step in trail:
        require(type(step) is list and len(step) == 3, 'Invalid equality support step')
        i = _index(step[0], len(p['rows']))
        j = _index(step[1], len(p['integer']))
        v = _index(step[2], 2)
        require(j not in fixed and j in p['rows'][i][1] and p['integer'][j]
                and _small(p['lower'][j]) and _small(p['upper'][j])
                and ceil(p['lower'][j]) == 0 and floor(p['upper'][j]) == 1,
                'Expected a fresh binary term in the cited row')
        fixed[j] = 1 - v
        work = _exclude(p, i, fixed, work)
        fixed[j] = v
    _exclude(p, _index(evidence['row'], len(p['rows'])), fixed, work)
    return True
