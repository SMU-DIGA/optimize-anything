"""Verify prices for integer packing demands by exhausting each distinct bin.

A closed bin has zero load. In every open bin the total price of its load
must be at most one. Summing over disjoint bins gives the price of the
original demands, so its ceiling bounds the integer number of open bins.
No pattern list or relaxation result is trusted.
"""
from itertools import product
from math import ceil, prod

from milp.verify import decode, require


def verify(p, cert):
    require(type(cert) is dict and set(cert) == {'kind', 'weights'}
            and cert['kind'] == 'pattern_prices', 'Invalid packing certificate')
    n = len(p['cost'])
    require(0 < n <= 32768 and 0 < len(p['rows']) <= 8192 and all(p['integer'])
            and all(x == 0 for x in p['lower']), 'Expected nonnegative integer packing')
    demands = [(lo, row) for lo, row, hi in p['rows'] if lo == hi]
    require(1 <= len(demands) <= 8, 'Unsupported packing dimension')
    prices = decode(cert['weights'], len(demands))
    require(all(max(abs(w.numerator), w.denominator) <= 10**9 for w in prices),
            'Excessive packing precision')
    price = {}
    total = 0
    for (rhs, row), w in zip(demands, prices, strict=True):
        require(rhs is not None and rhs >= 0 and rhs.denominator == 1 and row,
                'Expected integer demand')
        total += rhs * w
        for j, a in row.items():
            require(a == 1 and j not in price and p['cost'][j] == 0, 'Invalid demand column')
            price[j] = w

    covered, checked = set(), set()
    work = 250_000
    for lo, row, hi in p['rows']:
        if lo == hi:
            continue
        require(lo is None and hi == 0 and 2 <= len(row) <= 9
                and covered.isdisjoint(row), 'Expected disjoint capacity rows')
        covered.update(row)
        gates = [j for j, a in row.items() if a < 0]
        require(len(gates) == 1, 'Missing or ambiguous bin')
        gate = gates[0]
        require(p['upper'][gate] == 1 and p['cost'][gate] == 1, 'Expected unit cost bin')
        cap = -row[gate]
        items = []
        for j, a in row.items():
            if j == gate:
                continue
            require(j in price and a > 0, 'Invalid packing item')
            limit = cap // a
            if p['upper'][j] is not None:
                limit = min(limit, int(p['upper'][j]))
            items.append((a, limit, price[j]))
        shape = (cap, tuple(sorted(items)))
        if shape in checked:
            continue
        checked.add(shape)
        work -= len(items) * prod(k + 1 for _, k, _ in items)
        require(work >= 0, 'Packing enumeration limit')
        for counts in product(*(range(k + 1) for _, k, _ in items)):
            if sum(v * a for v, (a, _, _) in zip(counts, items)) <= cap:
                require(sum(v * w for v, (_, _, w) in zip(counts, items)) <= 1,
                        'Overpriced packing pattern')
    require(len(covered) == n, 'Unassigned packing column')
    return p['offset'] + ceil(total)
