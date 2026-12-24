"""Exact proofs about all routes of a CVRP under given prices, and about plans made of listed routes.

The reduced cost of a route is its length less the prices of its customers, less y for every crossing
of a priced customer set, plus z for every second visit to a priced triple. The count of a triple
starts again when the route leaves the memory of the triple, so it never exceeds half the visits,
and a plan pays z at most once. With no route below zero, the prices bound every plan.

`Pricing.least` finds the least reduced cost over a class of routes that contains all real ones.
`Pricing.listed` finds all real routes up to a reduced cost. A plan that costs less than `upper` has
no route beyond the gap between `upper` and the bound, because all of its reduced costs add up to
less than that. For every set of customers the shortest route is enough. Orders of the same length
can differ in reduced cost when a branch has a price, so a partial route is only dropped for one
that is shorter, or as long and no worse in its cost and open triples.

A route is split at the customer that takes its load past half the capacity. Distances are
symmetric, so the rest is a partial route from the depot as well.
"""
from bisect import insort
from operator import add

INF = float('inf')
# Looks at pairs of partial routes and steps. More would take many minutes.
WORK_LIMIT = 1_200_000_000
LABEL_LIMIT = 2_500_000
CLASSES = 24


def bits(mask):
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


class Pricing:
    """Customers are 0..n-1. `edge` is symmetric and `out` leads to the depot, both without `price`.

    `near`, `member` and `keep` are bit masks by customer: its neighbours, its triples, and the
    triples whose memory holds it. `charge` lists the prices of the triples.
    """

    def __init__(self, capacity, load, out, edge, price, near, member, keep, charge):
        self.capacity, self.load, self.out, self.edge, self.price = capacity, load, out, edge, price
        self.near, self.member, self.keep, self.charge = near, member, keep, charge
        self.n, self.work = len(load), 0
        self.step = [[e - p for e, p in zip(row, price)] for row in edge]
        self.home = self.ways_home()
        self.fees = {0: 0}

    def spend(self, amount):
        self.work += amount
        if self.work > WORK_LIMIT:
            raise ValueError('The evidence takes too long to check')

    def fee(self, state):
        """Price of a set of triples."""
        if state not in self.fees:
            self.fees[state] = sum(self.charge[t] for t in bits(state))
        return self.fees[state]

    def ways_home(self):
        """home[r][j]: least cost of an end after j that loads at most r more.

        It turns straight back to a customer only from one without it as a neighbour, as ng-routes do.
        """
        n, load, home, other, after = self.n, self.load, [], [], []
        for r in range(self.capacity + 1):
            if r:
                best, second, first = home[r - 1][:], other[r - 1][:], after[r - 1][:]
            else:
                best, second, first = list(self.out), [INF]*n, [None]*n
            fits = [k for k in range(n) if load[k] <= r]
            if fits:
                tail, back = [INF]*n, {}
                for k in fits:
                    tail[k] = home[r - load[k]][k]
                    back.setdefault(after[r - load[k]][k], []).append(k)
                for j in range(n):
                    cost = list(map(add, self.step[j], tail))
                    for k in back.get(j, ()):
                        if self.near[k] >> j & 1:
                            cost[k] = self.step[j][k] + other[r - load[k]][k]
                    cost[j] = INF
                    k = cost.index(min(cost))
                    a, cost[k] = cost[k], INF
                    b = min(cost)
                    for value, k in ((a, k), (b, cost.index(b) if b < INF else None)):
                        if value < best[j]:
                            if first[j] != k:
                                second[j] = best[j]
                            best[j], first[j] = value, k
                        elif value < second[j] and k != first[j]:
                            second[j] = value
            home.append(best)
            other.append(second)
            after.append(first)
        self.work += self.capacity*n*n//20
        return home

    def steps(self, j, rest, gap):
        """Next customers with the cost up to which a step to them can still end at `gap`, best first."""
        row, load, home = self.step[j], self.load, self.home
        return sorted(((gap - row[k] - home[rest - load[k]][k], k) for k in range(self.n) if load[k] <= rest and k != j), reverse=True)

    def grow(self, reach, gap):
        """Partial routes (cost, memory, state) by load and last customer. They go on from loads up to `reach`.

        One is dropped when no end brings it down to `gap`, or when another one to the same customer costs
        no more even after paying for all triples that only it has open, loads no more and remembers no
        customer that it forgot.
        """
        load, near, member, keep, fee = self.load, self.near, self.member, self.keep, self.fee
        waiting = [[] for _ in range(self.capacity + 1)]
        for j in range(self.n):
            waiting[load[j]].append((self.out[j] - self.price[j], j, 1 << j, member[j]))
        # By customer and memory: the least cost, the least cost with all open triples paid, and the labels
        # that still matter for others. `below` lists the memories so far that are part of a memory.
        known, below, out, seen = [{} for _ in range(self.n)], [{} for _ in range(self.n)], [], 0
        for q, group in enumerate(waiting):
            group.sort()
            kept, table = [], {}
            for label in group:
                cost, j, memory, state = label
                mine = known[j]
                if memory in below[j]:
                    parts = below[j][memory]
                else:
                    parts = below[j][memory] = [b for m, b in mine.items() if not m & ~memory]
                dropped, looks = False, len(parts)
                for bucket in parts:
                    if bucket[1] <= cost:
                        dropped = True
                        break
                else:
                    for low, _, labels in parts:
                        if low > cost:
                            continue
                        for value, odd in labels:
                            if value > cost:
                                break
                            looks += 1
                            more = odd & ~state
                            if not more or value + fee(more) <= cost:
                                dropped = True
                                break
                        if dropped:
                            break
                self.work += looks
                if dropped:
                    continue
                bucket = mine.get(memory)
                if bucket is None:
                    bucket = mine[memory] = [INF, INF, []]
                    for m, l in below[j].items():
                        if not memory & ~m:
                            l.append(bucket)
                labels = bucket[2]
                if labels and labels[-1][0] >= cost:
                    # Later partial routes load at least as much, so this one makes some of the others needless.
                    labels[:] = [l for l in labels if l[0] < cost or cost + fee(state & ~l[1]) > l[0]]
                insort(labels, (cost, state))
                bucket[0], bucket[1] = min(bucket[0], cost), min(bucket[1], cost + fee(state))
                kept.append(label)
                if q > reach:
                    continue
                if j not in table:
                    table[j] = self.steps(j, self.capacity - q, gap)
                row = self.step[j]
                for limit, k in table[j]:
                    if cost > limit:
                        break
                    if memory >> k & 1:
                        continue
                    then, still = cost + row[k], state & keep[k]
                    both = still & member[k]
                    if both:
                        then += fee(both)
                        if then > limit + row[k]:
                            continue
                    waiting[q + load[k]].append((then, k, memory & near[k] | 1 << k, still ^ member[k]))
            seen += len(kept)
            self.spend(len(group))
            if seen > LABEL_LIMIT:
                raise ValueError('The evidence takes too long to check')
            out.append(kept)
            waiting[q] = []
        return out

    def join(self, first, half, gap):
        """Pairs (i, j, cost of both without triples, first, second) up to `gap`.

        `first` yields (load, i, partial routes), `half[q]` partial routes up to half the capacity as
        (cost, j, ...). The second ones wait by customer in lists for some limits of the load.
        """
        middle = len(half) - 1
        limits = sorted({middle*(c + 1)//CLASSES for c in range(CLASSES)} | {middle})
        table = [[[] for _ in range(self.n)] for _ in limits]
        for q, labels in enumerate(half):
            for c, limit in enumerate(limits):
                if q <= limit:
                    for l in labels:
                        table[c][l[1]].append((l[0], q, *l[2:]))
        for lists in table:
            for l in lists:
                l.sort()
        least = [[l[0][0] if l else INF for l in lists] for lists in table]
        for q, i, labels in first:
            rest = self.capacity - q
            c = next(c for c, limit in enumerate(limits) if limit >= min(rest, middle))
            row = [e + v for e, v in zip(self.edge[i], least[c])]
            row[i] = INF
            order = sorted((v, j) for j, v in enumerate(row) if v < INF)
            for l in labels:
                looks = 0
                for v, j in order:
                    if l[0] + v > gap:
                        break
                    base = l[0] + self.edge[i][j]
                    for other in table[c][j]:
                        looks += 1
                        if base + other[0] > gap:
                            break
                        if other[1] <= rest:
                            yield i, j, base + other[0], l, other
                self.work += looks
            self.spend(len(labels))

    def least(self):
        """The least reduced cost of any route, or zero if none is below."""
        middle = self.capacity//2
        labels = self.grow(middle, -1)
        best = min((l[0] + self.out[l[1]] for group in labels for l in group), default=0)
        first = ((q, l[1], [l]) for q, group in enumerate(labels) if q > middle for l in group)
        for _, _, cost, a, b in self.join(first, labels[:middle + 1], -1):
            if cost < best and not a[2] & b[2]:
                best = min(best, cost + self.fee(a[3] & b[3]))
        return min(best, 0)

    def routes_home(self, gap):
        """Sharper `home` for routes up to `gap`: ends are partial routes of `grow`, not walks."""
        least = [INF]*self.n
        for r, group in enumerate(self.grow(self.capacity, gap)):
            for l in group:
                least[l[1]] = min(least[l[1]], l[0])
            for j in range(self.n):
                row = list(map(add, self.edge[j], least))
                row[j] = self.out[j]
                self.home[r][j] = max(self.home[r][j], min(row))

    def listed(self, gap, real, back):
        """{customers: length} of all routes with a reduced cost up to `gap`, as bit masks.

        `real` and `back` are the lengths between customers and to the depot.
        """
        self.routes_home(gap)
        load, member, keep, fee, middle = self.load, self.member, self.keep, self.fee, self.capacity//2
        waiting = [{} for _ in range(self.capacity + 1)]

        def offer(q, j, visited, length, cost, state):
            old = waiting[q].get((j, visited))
            if old is None or length < old[0][0]:
                waiting[q][j, visited] = [(length, cost, state)]
            elif length == old[0][0] and all(c + fee(s & ~state) > cost for _, c, s in old):
                old[:] = [l for l in old if cost + fee(state & ~l[2]) > l[1]] + [(length, cost, state)]
        for j in range(self.n):
            if self.out[j] - self.price[j] + self.home[self.capacity - load[j]][j] <= gap:
                offer(load[j], j, 1 << j, back[j], self.out[j] - self.price[j], member[j])
        found, half, late, seen = {}, [], [], 0
        for q in range(self.capacity + 1):
            group, table, waiting[q] = [(key, l) for key, labels in waiting[q].items() for l in labels], {}, None
            seen += len(group)
            if seen > LABEL_LIMIT:
                raise ValueError('The evidence takes too long to check')
            self.spend(len(group))
            kept = {}
            for (j, visited), (length, cost, state) in group:
                if cost + self.out[j] <= gap and length + back[j] < found.get(visited, INF):
                    found[visited] = length + back[j]
                kept.setdefault(j, []).append((cost, j, visited, state, length))
                if q > middle:
                    continue
                if j not in table:
                    table[j] = self.steps(j, self.capacity - q, gap)
                row, way = self.step[j], real[j]
                for limit, k in table[j]:
                    if cost > limit:
                        break
                    if visited >> k & 1:
                        continue
                    still = state & keep[k]
                    both = still & member[k]
                    more = fee(both) if both else 0
                    if cost + more <= limit:
                        offer(q + load[k], k, visited | 1 << k, length + way[k], cost + more + row[k], still ^ member[k])
            if q <= middle:
                half.append([l for labels in kept.values() for l in labels])
            else:
                late += [(q, j, labels) for j, labels in kept.items()]
        for i, j, cost, a, b in self.join(late, half, gap):
            if not a[2] & b[2]:
                both = a[3] & b[3]
                if not both or cost + fee(both) <= gap:
                    visited, length = a[2] | b[2], a[4] + real[i][j] + b[4]
                    if length < found.get(visited, INF):
                        found[visited] = length
        return found


def integer(v):
    if type(v) is not int:
        raise ValueError('Expected an integer')
    return v


def pool_bound(found, n, need, upper, evidence):
    """Least cost of a plan of listed routes, or `upper` if that is less.

    `found` is {customers: length}, `need(members)` the least number of routes for a set. The steps
    form a tree. Prices of a step bound all plans with its routes, provided that none costs less than
    its price, and routes beyond the gap to `upper` go. A pair of customers splits the plans into those
    with both in one route and the others. A cut is a set that enough routes touch, or customers with
    numerators and a denominator: the rounded sums of all routes add up to no more than the rounded
    total, as every customer has one route.
    """
    scale = integer(evidence['scale'])
    if scale < 1:
        raise ValueError('Malformed evidence')
    cuts = []
    for c in evidence['cuts']:
        members = [integer(v) for v in c[0]]
        if len(set(members)) != len(members) or not members or min(members) < 0 or max(members) >= n or len(c) not in (1, 3):
            raise ValueError('Malformed cut')
        if len(c) == 1:
            cuts.append((sum(1 << v for v in members), need(members), None))
            continue
        weights, whole = [integer(v) for v in c[1]], integer(c[2])
        if len(weights) != len(members) or min(weights) < 0 or whole < 1 or len(members) > 12:
            raise ValueError('Malformed cut')
        units = {0: 0}
        for v, a in zip(members, weights):
            units |= {m | 1 << v: s + a for m, s in units.items()}
        cuts.append((sum(1 << v for v in members), sum(weights)//whole, {m: s//whole for m, s in units.items() if s >= whole}))
    goal = (upper - 1)*scale
    steps = evidence['steps']
    routes = [(length*scale, visited, tuple(bits(visited))) for visited, length in found.items()]
    todo, used, low = [(0, routes, -INF)], set(), INF
    while todo:
        number, routes, value = todo.pop()
        if number in used or not 0 <= integer(number) < len(steps):
            raise ValueError('The steps are no tree')
        used.add(number)
        step = steps[number]
        if 'pi' in step:
            price = dict((integer(v), integer(x)) for v, x in step['pi'])
            if price.keys() != set(range(n)) or len(step['pi']) != n:
                raise ValueError('Malformed prices')
            touch, rank, total = [], [], sum(price.values())
            for i, y in step['cuts']:
                if integer(i) < 0 or integer(y) < 0:
                    raise ValueError('Malformed price of a cut')
                mask, size, units = cuts[i]
                if units is None:
                    touch.append((mask, y))
                    total += y*size
                else:
                    rank.append((mask, y, units))
                    total -= y*size
            gap, kept, get = goal - total, [], price.__getitem__
            for route in routes:
                cost, visited, members = route
                cost -= sum(map(get, members))
                for mask, y in touch:
                    if visited & mask:
                        cost -= y
                if cost < 0 or cost <= gap:
                    # The other cuts only add to the cost.
                    for mask, y, units in rank:
                        both = visited & mask
                        if both in units:
                            cost += y*units[both]
                    if cost < 0:
                        raise ValueError('A route costs less than its prices')
                    if cost <= gap:
                        kept.append(route)
            routes, value = kept, max(value, total)
        follow = step.get('next', [])
        if 'pair' in step:
            a, b = (integer(v) for v in step['pair'])
            if len(follow) != 2 or a == b or not (0 <= a < n and 0 <= b < n):
                raise ValueError('Malformed split')
            todo.append((follow[0], [r for r in routes if r[1] >> a & 1 == r[1] >> b & 1], value))
            todo.append((follow[1], [r for r in routes if not (r[1] >> a & 1 and r[1] >> b & 1)], value))
        elif follow:
            if len(follow) != 1:
                raise ValueError('Malformed step')
            todo.append((follow[0], routes, value))
        elif routes:
            low = min(low, value)
    return upper if low > goal else -(-low//scale)
