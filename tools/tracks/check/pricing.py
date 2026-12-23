"""Exact proof that no route costs less than the prices it collects. Shared by the routing checkers.

Prices give a lower bound on every plan. A plan pays for its routes, and

    cost of the plan >= sum of the prices of all customers + 2*need*y for every customer set
                        - vehicles*price for every kind of vehicle - z for every triple

if every route costs at least the prices of its customers, plus y for each crossing of a set, less
the price of its vehicle and z for every two visits to a triple. That is because a plan visits every
customer once, crosses a set at least 2*need times, uses at most the vehicles there are, and has at
most one route with two or three customers of a triple.

`no_cheap_route` proves the condition for a larger class of routes. They may return to a customer
after one whose neighbours do not include it, but never straight from the next customer. Any
neighbours are valid. The position on a route is the time or the load. It must grow by at least
`width` with every step, so that partial routes are complete once their cell of that width is
reached. Shorter steps are stretched to the width. A route leaves a customer once and gains no more
than what the shortest steps of all customers lack together, so with all limits moved by that much
every real route stays among those examined. Evidence with `loads` false leaves out the load of the
vehicles, which allows more routes as well.
"""
WORK_LIMIT = 250_000_000
INF = float('inf')


def integer(v):
    if type(v) is not int:
        raise ValueError('Expected an integer')
    return v


def no_cheap_route(base, first, arcs, back, early, late, end, load, capacity, near, width, member, triple, partner=None, step=None, work=0):
    """Raises ValueError if a route has a negative cost. Returns the work so far.

    Customers are 0..n-1. `first` lists (customer, position, cost), `arcs[i]` lists (customer,
    growth, cost), `back[i]` is (growth, cost) or None. All costs are reduced ones except for the
    triples: `member[i]` has a bit for every triple of the customer, `triple` the prices by bit.
    With `partner`, even customers are pickups of the delivery after them, and `step[i][k]` is the
    growth from any customer to any other.
    """
    n = len(early)
    if width < 1:
        raise ValueError('The width of a cell must be positive')
    slack = sum(max(0, width - min(g for _, g, _ in l)) for l in arcs if l)
    if slack:
        arcs = [[(k, max(g, width), r) for k, g, r in l] for l in arcs]
        late, end = [v + slack for v in late], end + slack
    cells = max(late, default=0)//width + 1
    if cells*n > 20_000_000:
        raise ValueError('The evidence takes too long to check')
    # Least cost of an end from a position in the cell or later, the next customer there, and the least with another next one.
    home = [None]*cells
    for c in range(cells - 1, -1, -1):
        low, later = c*width, home[c + 1] if c + 1 < cells else None
        row = []
        for j in range(n):
            if later and low + width <= early[j]:
                row.append(later[j])
                continue
            at = max(low, early[j])
            if at > late[j]:
                row.append((INF, INF, None))
                continue
            best, second, after = INF, INF, None
            if back[j] and at + back[j][0] <= end:
                best = back[j][1]
            work += len(arcs[j])
            for k, g, r in arcs[j]:
                then = at + g
                if then > late[k]:
                    continue
                if then < early[k]:
                    then = early[k]
                a, b, turn = home[then//width][k]
                r += b if turn == j else a
                if r < best:
                    best, second, after = r, best, k
                elif r < second:
                    second = r
            row.append((best, second, after))
        home[c] = row
        if work > WORK_LIMIT:
            raise ValueError('The evidence takes too long to check')
    waiting = [[] for _ in range(cells)]
    for k, at, cost in first:
        if partner is None or k % 2 == 0:
            waiting[at//width].append((at, base + cost, load[k], 1 << k, member[k], 0 if partner is None else 1 << k, k))
    known = [{} for _ in range(n)]
    detour = n + 1
    for c in range(cells):
        group, waiting[c] = sorted(waiting[c]), None
        for at, cost, q, memory, bits, aboard, j in group:
            # Drop it when an earlier one costs no more even if it pays for more triples, loads no more,
            # has the same requests on board and remembers no customer that this one forgot.
            same = known[j].setdefault(aboard, [])
            dropped = False
            for value, amount, mind, odd in same:
                work += 1
                if value <= cost and amount <= q and not mind & ~memory:
                    more = odd & ~bits
                    while more and value <= cost:
                        value += triple[(more & -more).bit_length() - 1]
                        more &= more - 1
                    if value <= cost:
                        dropped = True
                        break
            if dropped:
                continue
            same.append((cost, q, memory, bits))
            if not aboard and back[j] and at + back[j][0] <= end and cost + back[j][1] < 0:
                raise ValueError('A route costs less than its prices')
            work += len(arcs[j])
            if work > WORK_LIMIT:
                raise ValueError('The evidence takes too long to check')
            for k, g, r in arcs[j]:
                then = at + g
                if then > late[k] or q + load[k] > capacity or memory >> k & 1:
                    continue
                if then < early[k]:
                    then = early[k]
                r += cost
                both = bits & member[k]
                while both:
                    r += triple[(both & -both).bit_length() - 1]
                    both &= both - 1
                cell = then//width
                if r + home[cell][k][0] >= 0:
                    continue
                now = aboard
                if partner is not None:
                    if k % 2 == 0:
                        if now >> k & 1:
                            continue
                        now |= 1 << k
                    elif not now >> k - 1 & 1:
                        continue
                    else:
                        now ^= 1 << k - 1
                    # Rounded distances break the triangle inequality by one unit per stop at most.
                    rest, lost = now, False
                    while rest and not lost:
                        d = (rest & -rest).bit_length()
                        lost = then + step[k][d] > late[d] + detour
                        rest &= rest - 1
                    if lost:
                        continue
                waiting[cell].append((then, r, q + load[k], memory & (near[k] | 1 << j) | 1 << k, bits ^ member[k], now, k))
    return work


def terms(evidence, customers, need):
    """Prices of the evidence by place in `customers`, checked for form.

    Returns (scale, pi, crossing, member, triple, near, total): `crossing[i][k]` is what an arc
    earns from sets, with the depot as the last place, and `total` leaves out the vehicles.
    `need(members)` is the least number of vehicles for a set.
    """
    place, n = {v: i for i, v in enumerate(customers)}, len(customers)
    scale = integer(evidence['scale'])
    prices = {integer(v): integer(x) for v, x in evidence['pi']}
    near = {integer(v): {place[integer(u)] for u in us} for v, us in evidence['near']}
    if scale < 1 or len(evidence['pi']) != n or prices.keys() != place.keys() or near.keys() != place.keys():
        raise ValueError('Malformed bound evidence')
    total, crossing = sum(prices.values()), [[0]*(n + 1) for _ in range(n + 1)]

    def members(listed, y):
        chosen = {place[integer(v)] for v in listed}
        if integer(y) < 0 or not chosen or len(chosen) != len(listed):
            raise ValueError('Malformed cut')
        return chosen
    for listed, y in evidence['cuts']:
        chosen = members(listed, y)
        total += 2*y*need([customers[i] for i in chosen])
        inside = [y if i in chosen else 0 for i in range(n + 1)]
        outside = [y - v for v in inside]
        for i in range(n + 1):
            crossing[i] = [a + b for a, b in zip(crossing[i], outside if i in chosen else inside)]
    member, triple = [0]*n, []
    for listed, y in evidence['triples']:
        chosen = members(listed, y)
        if len(chosen) != 3:
            raise ValueError('A triple needs three customers')
        for i in chosen:
            member[i] |= 1 << len(triple)
        triple.append(y)
        total -= y
    masks = [sum(1 << i for i in near[v]) for v in customers]
    return scale, [prices[v] for v in customers], crossing, member, triple, masks, total
