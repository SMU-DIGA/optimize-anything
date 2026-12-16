"""Exact upper bound on binary packing profit, from a short replay recipe.

For nonnegative y and profit c, write r = scale*c - A^T y. The baseline
takes exactly the positive r's. Every feasible deviation loses its |r|
plus a nonnegative price on slack. The bit masks test *all* completions of
a tail, including those with additional loss in the core.
"""
from bisect import bisect_right

from milp.verify import require

SCALE = 1_000_000
MAX_DATA = 10**9
MAX_VISITS = 180_000


def _natural(s, maximum):
    require(type(s) is str and 1 <= len(s) <= 16 and s.isascii() and s.isdecimal()
            and s == str(int(s)) and int(s) <= maximum, 'Invalid binary core integer')
    return int(s)


def eligible(p):
    n, m = len(p['cost']), len(p['rows'])
    return (1 <= n <= 256 and 1 <= m <= 24 and all(p['integer'])
            and all(lo == 0 for lo in p['lower']) and all(hi == 1 for hi in p['upper'])
            and all(c.denominator == 1 and -MAX_DATA <= c <= 0 for c in p['cost'])
            and all(lo is None and hi is not None and hi.denominator == 1 and 0 <= hi <= MAX_DATA
                    and all(a.denominator == 1 and 0 <= a <= MAX_DATA for a in row.values())
                    for lo,row,hi in p['rows']))


def partition(p, y, width):
    """Split by cost of disagreement. All quantities here are exact integers."""
    profit = [-int(c) for c in p['cost']]
    capacity = tuple(int(hi) for _,_,hi in p['rows'])
    columns = [tuple(int(a.get(j,0)) for _,a,_ in p['rows']) for j in range(len(profit))]
    reduced = [SCALE*c - sum(t*a for t,a in zip(y,col)) for c,col in zip(profit,columns)]
    ceiling = sum(t*b for t,b in zip(y,capacity)) + sum(max(0,r) for r in reduced)
    order = sorted(range(len(profit)), key=lambda j: abs(reduced[j]))
    core, tail = order[:width], order[width:]
    selected = [j for j in tail if reduced[j] > 0]
    remaining = tuple(b-sum(columns[j][i] for j in selected) for i,b in enumerate(capacity))
    changes = []
    for j in tail:
        sign = -1 if reduced[j] > 0 else 1
        changes.append((abs(reduced[j]), sign*profit[j], tuple(sign*a for a in columns[j]), j))
    return (ceiling, core, [profit[j] for j in core], [columns[j] for j in core],
            selected, sum(profit[j] for j in selected), remaining, changes)


def _sums(values):
    totals = [0]
    for x in values:
        totals.extend([s+x for s in totals])
    return totals


class Masks:
    """Each bit denotes one core assignment, in order of descending profit."""
    def __init__(self, profits, columns):
        totals = _sums(profits)
        self.order = sorted(range(len(totals)), key=totals.__getitem__, reverse=True)
        self.cost = [-totals[k] for k in self.order]
        self.limits = []
        for coefficients in zip(*columns):
            weights = _sums(coefficients)
            limits, masks = [], [0]
            bits = 0
            for weight, rank in sorted((weights[k],i) for i,k in enumerate(self.order)):
                bits |= 1 << rank
                if limits and limits[-1] == weight:
                    masks[-1] = bits
                else:
                    limits.append(weight)
                    masks.append(bits)
            self.limits.append((limits,masks))

    def best(self, slack, required):
        # With descending profit the eligible ranks are a prefix.
        count = bisect_right(self.cost, -required)
        if not count:
            return None
        bits = (1 << count)-1
        for (limits,masks), available in zip(self.limits, slack):
            bits &= masks[bisect_right(limits,available)]
            if not bits:
                return None
        rank = (bits & -bits).bit_length()-1
        return -self.cost[rank], self.order[rank]


def verify(p, cert):
    """Exclude profit >= target. Exceeding a work limit rejects the proof."""
    require(type(cert) is dict and set(cert) == {'kind','weights','width','target'}
            and cert['kind'] == 'binary_core' and eligible(p), 'Invalid binary core instance')
    m = len(p['rows'])
    require(type(cert['weights']) is list and len(cert['weights']) == m, 'Expected one weight per row')
    y = [_natural(s, 10**15) for s in cert['weights']]
    width = _natural(cert['width'], min(13, len(p['cost'])))
    target = _natural(cert['target'], 256*MAX_DATA+1)
    require(width >= 1 and target >= 1 and m*(1 << (2*width)) <= 10*(1 << 26),
            'Binary core mask or target limit')
    ceiling, _, profits, columns, _, base, free, changes = partition(p, y, width)
    budget = ceiling - SCALE*target
    if budget >= 0:
        masks = Masks(profits,columns)
        visits = 0

        def refute(first, left, needed, slack):
            nonlocal visits
            visits += 1
            require(visits <= MAX_VISITS, 'Binary core traversal limit')
            require(masks.best(slack,needed) is None, 'Profitable completion exists')
            # One check for this subset. Append each possible next flipped
            # index once. When the price is too high all later ones are too.
            for i in range(first,len(changes)):
                loss, gain, loads, _ = changes[i]
                if loss > left:
                    break
                refute(i+1, left-loss, needed-gain, tuple(b-a for b,a in zip(slack,loads)))

        refute(0,budget,target-base,free)
    return p['offset'] - (target-1)
