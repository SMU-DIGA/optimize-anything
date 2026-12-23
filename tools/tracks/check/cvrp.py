"""Independent checker of routes and of cut-price bounds for CVRPLIB instances with rounded EUC_2D.

A solution is a list of routes. Each route lists the node numbers of the input
file in visiting order, without the depot. Any number of routes is allowed.

The evidence of a bound is `{"scale": S, "pi": [[v, price], ...], "cuts":
[[customers, price], ...]}` with integer prices, at least zero for cuts. A
solution is a connected multigraph on n + 1 nodes with at least n + k edges,
where k is the total demand over the capacity, rounded up. Every customer has
degree two, and at least 2*ceil(demand(C)/capacity) edges leave a customer set
C. Hence S*cost is at least the constant 2*sum(pi) + sum(price*2*ceil(...)) plus
the least reduced cost of such a multigraph: a minimum spanning tree, the k
cheapest further edges, and all others of negative reduced cost. Depot edges
come in two copies because of routes with one customer.

Evidence with `"kind": "ng-routes"` has the same prices, except that `pi` is now
the price of a visit, and `"near": [[v, [neighbours]],
...]`. Every plan costs at least the prices of all customers and of the edges that
must leave each customer set, provided that no route costs less than the prices it
collects. `no_cheap_route` shows this for a larger class of routes: those that return
to a customer only after one whose neighbours do not include it, and never straight
from the next customer. Any neighbours are valid, more of them give a smaller class.
"""
from fractions import Fraction
from math import ceil, gcd, sqrt
from operator import add

BOUND_LIMIT = 1501
ROUTE_LIMIT = 1001
# Partial routes that the pricing may look at. More would take minutes.
LABEL_LIMIT = 4_000_000


def read(raw):
    """(capacity, depot, coordinates and demands by node number)."""
    head, sections, name = {}, {}, None
    for line in raw.decode('utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        if line == 'EOF':
            break
        if line[0].isalpha():
            if ':' in line:
                key, value = line.split(':', 1)
                head[key.strip()], name = value.strip(), None
            else:
                name = line.split()[0]
                sections[name] = []
        elif name is None:
            raise ValueError('Data outside a section')
        else:
            sections[name] += line.split()
    if head['TYPE'] != 'CVRP' or head['EDGE_WEIGHT_TYPE'] != 'EUC_2D' or {'DISTANCE', 'SERVICE_TIME', 'VEHICLES'} & head.keys():
        raise ValueError('Not a plain CVRP instance with EUC_2D distances')
    n = int(head['DIMENSION'])
    c, q, depot = sections['NODE_COORD_SECTION'], sections['DEMAND_SECTION'], sections['DEPOT_SECTION']
    points = dict(zip(map(int, c[::3]), zip(map(float, c[1::3]), map(float, c[2::3]))))
    demand = dict(zip(map(int, q[::2]), map(int, q[1::2])))
    nodes = set(range(1, n + 1))
    if len(c) != 3*n or len(q) != 2*n or points.keys() != nodes or demand.keys() != nodes:
        raise ValueError('Sections do not match the dimension')
    if len(depot) != 2 or depot[1] != '-1' or int(depot[0]) not in nodes or demand[int(depot[0])]:
        raise ValueError('Expected one depot without demand')
    return int(head['CAPACITY']), int(depot[0]), points, demand


def distance(p, q):
    return int(sqrt((p[0] - q[0])**2 + (p[1] - q[1])**2) + 0.5)


def integer(v):
    if type(v) is not int:
        raise ValueError('Expected an integer')
    return v


def no_cheap_route(capacity, load, home_edge, edge, near):
    """Raises ValueError unless every route costs at least zero.

    Customers are 0..n-1. `edge[i][j]` includes the price of j, `home_edge[j]` is
    the edge to the depot without a price, and the first edge of a route costs
    `home_edge[j]` plus the price part of j in `edge[None]`.
    """
    n, inf = len(load), float('inf')
    start = edge[None]
    # home[r][j]: least cost of an end after j that loads at most r more and never turns straight back.
    # best and other are the least costs for two different next customers, `after` is the first of them.
    home, other, after = [], [], []
    customers = range(n)
    for r in range(capacity + 1):
        if r:
            best, second, first = home[r - 1][:], other[r - 1][:], after[r - 1][:]
        else:
            best, second, first = list(home_edge), [inf]*n, [None]*n
        fits = [k for k in customers if load[k] <= r]
        if fits:
            tail = [inf]*n
            back = {}
            for k in fits:
                tail[k] = home[r - load[k]][k]
                back.setdefault(after[r - load[k]][k], []).append(k)
            for j in customers:
                cost = list(map(add, edge[j], tail))
                for k in back.get(j, ()):
                    cost[k] = edge[j][k] + other[r - load[k]][k]
                cost[j] = inf
                k = cost.index(min(cost))
                a, cost[k] = cost[k], inf
                b = min(cost)
                l = cost.index(b) if b < inf else None
                for value, k in ((a, k), (b, l)):
                    if value < best[j]:
                        if first[j] != k:
                            second[j] = best[j]
                        best[j], first[j] = value, k
                    elif value < second[j] and k != first[j]:
                        second[j] = value
        home.append(best)
        other.append(second)
        after.append(first)
    # Partial routes by load. One is dropped when no end can make it negative, or when another one
    # to the same customer costs no more, loads no more and remembers no customer that it forgot.
    waiting = [[] for _ in range(capacity + 1)]
    for j in customers:
        waiting[load[j]].append((start[j], 1 << j, j))
    low = [{} for _ in customers]
    seen = 0
    for q, labels in enumerate(waiting):
        labels.sort()
        rest = capacity - q
        steps = {}
        for cost, memory, j in labels:
            known, s = low[j], memory
            while s:
                if known.get(s, inf) <= cost:
                    break
                s = (s - 1) & memory
            if s:
                continue
            if cost + home_edge[j] < 0:
                raise ValueError('A route costs less than its prices')
            known[memory] = cost
            seen += 1
            if j not in steps:
                # The next customers with the cost below which a step to them can still end negative.
                row = edge[j]
                steps[j] = sorted(((-(row[k] + home[rest - load[k]][k]), k) for k in customers if load[k] <= rest and k != j), reverse=True)
            for limit, k in steps[j]:
                if cost >= limit:
                    break
                if not memory >> k & 1:
                    waiting[q + load[k]].append((cost + edge[j][k], memory & (near[k] | 1 << j) | 1 << k, k))
        if seen > LABEL_LIMIT:
            raise ValueError('The evidence takes too long to check')
        waiting[q] = None


def route_bound(capacity, depot, points, demand, evidence):
    scale = integer(evidence['scale'])
    customers = sorted(points.keys() - {depot})
    place = {v: i for i, v in enumerate(customers)}
    price = {integer(v): integer(x) for v, x in evidence['pi']}
    near = {integer(v): {place[integer(u)] for u in us} for v, us in evidence['near']}
    if scale < 1 or capacity < 1 or len(evidence['pi']) != len(customers) or price.keys() != place.keys():
        raise ValueError('Malformed bound evidence')
    if near.keys() != place.keys() or min(demand[v] for v in customers) < 1:
        raise ValueError('Malformed neighbours, or a customer without demand')
    n = len(customers)
    edge = [[scale*distance(points[a], points[b]) - price[b] for b in customers] for a in customers]
    out = [scale*distance(points[depot], points[v]) for v in customers]
    total = sum(price.values())
    for members, y in evidence['cuts']:
        chosen = {place[integer(v)] for v in members}
        if integer(y) < 0 or not chosen or len(chosen) != len(members):
            raise ValueError('Malformed cut')
        total += y*2*-(-sum(demand[customers[i]] for i in chosen)//capacity)
        fine = [y if i not in chosen else 0 for i in range(n)]
        other = [y - v for v in fine]
        for i in range(n):
            edge[i] = [e - v for e, v in zip(edge[i], fine if i in chosen else other)]
        for i in chosen:
            out[i] -= y
    unit = gcd(*(demand[v] for v in customers))
    masks = [sum(1 << i for i in near[v]) for v in customers]
    table = dict(enumerate(edge))
    table[None] = [o - price[v] for o, v in zip(out, customers)]
    no_cheap_route(capacity//unit, [demand[v]//unit for v in customers], out, table, masks)
    return ceil(Fraction(total, scale))


def lagrangian_bound(capacity, depot, points, demand, evidence):
    scale = integer(evidence['scale'])
    customers = sorted(points.keys() - {depot})
    price = {integer(v): integer(x) for v, x in evidence['pi']}
    if scale < 1 or capacity < 1 or len(evidence['pi']) != len(customers) or price.keys() != set(customers):
        raise ValueError('Malformed bound evidence')
    constant, masks, prices = 2*sum(price.values()), dict.fromkeys(customers, 0), []
    for members, y in evidence['cuts']:
        chosen = {integer(v) for v in members}
        if integer(y) < 0 or not chosen or len(chosen) != len(members) or not chosen <= masks.keys():
            raise ValueError('Malformed cut')
        constant += y*2*-(-sum(demand[v] for v in chosen)//capacity)
        for v in chosen:
            price[v] += y
            masks[v] |= 1 << len(prices)
        prices.append(y)
    # An edge leaves a set once for every end inside, less twice when both are.
    # Few different combinations of common sets occur, so their prices are kept.
    common = {0: 0}
    edges = [(scale*distance(points[depot], points[v]) - price[v], depot, v) for v in customers]
    for i, a in enumerate(customers):
        mask, (x, y), base = masks[a], points[a], price[a]
        for b in customers[i + 1:]:
            both = mask & masks[b]
            if both not in common:
                common[both] = 2*sum(p for j, p in enumerate(prices) if both >> j & 1)
            p = points[b]
            d = int(sqrt((x - p[0])**2 + (y - p[1])**2) + 0.5)
            edges.append((scale*d - base - price[b] + common[both], a, b))
    edges.sort()
    root = {v: v for v in points}

    def find(v):
        while root[v] != v:
            root[v] = root[root[v]]
            v = root[v]
        return v
    missing, extra, total = len(customers), -(-sum(demand.values())//capacity), constant
    for w, a, b in edges:
        if not missing and not extra and w >= 0:
            break
        copies = 2 if a == depot else 1
        if missing:
            x, y = find(a), find(b)
            if x != y:
                root[x] = y
                missing -= 1
                copies -= 1
                total += w
        for _ in range(copies):
            if extra > 0 or w < 0:
                extra = max(0, extra - 1)
                total += w
    if missing or extra:
        raise ValueError('The relaxation has no solution')
    return ceil(Fraction(total, scale))


def check(raw, result):
    capacity, depot, points, demand = read(raw)
    routes, objective = result.get('solution'), None
    if routes is not None:
        if not isinstance(routes, list) or any(not isinstance(r, list) for r in routes):
            raise ValueError('Expected a list of routes')
        visits = [v for r in routes for v in r]
        if any(type(v) is not int for v in visits) or sorted(visits) != sorted(points.keys() - {depot}):
            raise ValueError('The routes do not visit every customer once')
        if any(sum(demand[v] for v in r) > capacity for r in routes):
            raise ValueError('A route exceeds the capacity')
        objective = 0
        for r in routes:
            path = [depot, *r, depot]
            objective += sum(distance(points[a], points[b]) for a, b in zip(path, path[1:]))
    evidence, bound = result.get('evidence'), None
    if evidence and 1 < len(points) <= BOUND_LIMIT:
        routes_priced = evidence.get('kind') == 'ng-routes'
        if routes_priced and len(points) > ROUTE_LIMIT:
            raise ValueError('Too many customers for route prices')
        bound = (route_bound if routes_priced else lagrangian_bound)(capacity, depot, points, demand, evidence)
        if objective is not None and bound > objective:
            raise ValueError('The bound exceeds the cost of the routes')
    return dict(objective=objective, bound=bound, bound_kind=None if bound is None else 'route-prices' if routes_priced else 'capacity-cut-lagrangian')
