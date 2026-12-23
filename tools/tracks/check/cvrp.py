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
"""
from fractions import Fraction
from math import ceil, sqrt

BOUND_LIMIT = 1501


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
        bound = lagrangian_bound(capacity, depot, points, demand, evidence)
        if objective is not None and bound > objective:
            raise ValueError('The bound exceeds the cost of the routes')
    return dict(objective=objective, bound=bound, bound_kind=None if bound is None else 'capacity-cut-lagrangian')
