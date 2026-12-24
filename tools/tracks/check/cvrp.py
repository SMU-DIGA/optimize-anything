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
collects. `listing.py` shows this for a larger class of routes: those that return
to a customer only after one whose neighbours do not include it. Any neighbours are valid, more of them give a smaller class.
Each entry `[customers, memory, price]` of `triples` charges a route for second visits
to three customers. A plan does that once at most.

Evidence of kind `listed-routes` adds `upper` and `pool`. The checker lists all routes
that a plan cheaper than `upper` can have. The steps of the pool show that no choice
among them costs less than the bound.

Evidence of kind `branches` is a tree. A split names a customer set and a number k of
routes. A plan crosses the border of the set at most 2k times or at least 2k + 2
times. Each leaf has evidence of one of the two kinds above, where `branches` lists
prices for the splits on its path as `[place on the path, price]`.
"""
from fractions import Fraction
from math import ceil, gcd, sqrt

from tools.tracks.check.listing import Pricing, pool_bound

BOUND_LIMIT = 1501
ROUTE_LIMIT = 1001
ROUTE_KINDS = {'ng-routes': 'route-prices', 'listed-routes': 'listed-routes', 'branches': 'branches'}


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


def route_bound(capacity, depot, points, demand, evidence, path=()):
    """`path` lists (customers, crossings, sign): with sign 1 routes cross the border at least so often, with -1 at most."""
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
    real = [[distance(points[a], points[b]) for b in customers] for a in customers]
    back = [distance(points[depot], points[v]) for v in customers]
    edge, out = [[scale*d for d in row] for row in real], [scale*d for d in back]
    total = sum(price.values())

    def members(listed):
        chosen = {place[integer(v)] for v in listed}
        if not chosen or len(chosen) != len(listed):
            raise ValueError('Malformed cut')
        return chosen

    def need(chosen):
        return -(-sum(demand[customers[i]] for i in chosen)//capacity)
    priced = []
    for listed, y in evidence['cuts']:
        chosen = members(listed)
        if integer(y) < 0:
            raise ValueError('Malformed cut')
        priced.append((chosen, 2*need(chosen), y))
    for i, y in evidence.get('branches', []):
        if integer(i) < 0 or integer(y) < 0:
            raise ValueError('Malformed price of a branch')
        listed, crossings, sign = path[i]
        priced.append((members(listed), crossings, sign*y))
    for chosen, crossings, y in priced:
        total += y*crossings
        fine = [y if i not in chosen else 0 for i in range(n)]
        other = [y - v for v in fine]
        for i in range(n):
            edge[i] = [e - v for e, v in zip(edge[i], fine if i in chosen else other)]
        for i in chosen:
            out[i] -= y
    member, keep, charge = [0]*n, [0]*n, []
    for listed, memory, y in evidence.get('triples', []):
        chosen, minds = members(listed), members(memory)
        if len(chosen) != 3 or integer(y) < 0 or not chosen <= minds:
            raise ValueError('Malformed triple')
        for i in chosen:
            member[i] |= 1 << len(charge)
        for i in minds:
            keep[i] |= 1 << len(charge)
        charge.append(y)
        total -= y
    unit = gcd(*(demand[v] for v in customers))
    masks = [sum(1 << i for i in near[v]) for v in customers]
    pricing = Pricing(capacity//unit, [demand[v]//unit for v in customers], out, edge, [price[v] for v in customers], masks, member, keep, charge)
    if pricing.least() < 0:
        raise ValueError('A route costs less than its prices')
    bound = ceil(Fraction(total, scale))
    if evidence['kind'] == 'listed-routes':
        upper, pool = integer(evidence['upper']), evidence['pool']
        found = pricing.listed((upper - 1)*scale - total, real, back)
        local = dict(pool, cuts=[[[place[integer(v)] for v in c[0]], *c[1:]] for c in pool['cuts']], steps=[
            dict(s, **({'pi': [[place[integer(v)], x] for v, x in s['pi']]} if 'pi' in s else {}),
                 **({'pair': [place[integer(v)] for v in s['pair']]} if 'pair' in s else {})) for s in pool['steps']])
        bound = max(bound, pool_bound(found, n, need, upper, local))
    return bound


def branch_bound(capacity, depot, points, demand, evidence):
    """Least bound of the leaves. The routes of a plan cross the border of a set an even number of times."""
    steps, todo, used, bounds = evidence['steps'], [(0, ())], set(), []
    while todo:
        number, path = todo.pop()
        if number in used or not 0 <= integer(number) < len(steps):
            raise ValueError('The steps are no tree')
        used.add(number)
        step = steps[number]
        if 'next' not in step:
            if step['kind'] not in ('ng-routes', 'listed-routes'):
                raise ValueError('A leaf needs prices')
            bounds.append(route_bound(capacity, depot, points, demand, step, path))
            continue
        low, high = step['next']
        members, k = step['set'], integer(step['routes'])
        todo += [(low, (*path, (members, 2*k, -1))), (high, (*path, (members, 2*k + 2, 1)))]
    return min(bounds)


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
        routes_priced = evidence.get('kind') in ROUTE_KINDS
        if routes_priced and len(points) > ROUTE_LIMIT:
            raise ValueError('Too many customers for route prices')
        bound = (lagrangian_bound if not routes_priced else branch_bound if evidence['kind'] == 'branches' else route_bound)(capacity, depot, points, demand, evidence)
        if objective is not None and bound > objective:
            raise ValueError('The bound exceeds the cost of the routes')
    return dict(objective=objective, bound=bound, bound_kind=None if bound is None else ROUTE_KINDS[evidence['kind']] if routes_priced else 'capacity-cut-lagrangian')
