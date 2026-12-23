"""Independent checker of routes for pickup and delivery with time windows, VRPLIB files of type PDPTW.

A solution is a list of routes. Each route lists the node numbers of the input
file in visiting order, without the depot. At most `VEHICLES` routes may have a
customer. A `.sol` file counts customers from one after the depot, so its
number v is node v + 1 here.

A row of `PICKUP_AND_DELIVERY_SECTION` is `node demand earliest latest service
pickup delivery`. A pickup has a positive demand and names its delivery, a
delivery has the opposite demand and names its pickup, and 0 stands for none.

Distances are 1000 times the Euclidean ones, rounded to the nearest integer, and
the times of the file count 1000 each. Travel time equals distance. A vehicle
leaves the depot at its earliest time, may wait for a window to open, must start
the service within the window and return by the latest time of the depot. The
objective is the total distance. Everything is computed in integers.
"""
from math import isqrt

SCALE = 1000


def read(raw):
    """(vehicles, capacity, depot, points, rows) with rows node: (demand, earliest, latest, service, partner), times scaled."""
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
            sections[name].append([int(t) for t in line.split()])
    known = {'NAME', 'COMMENT', 'TYPE', 'DIMENSION', 'VEHICLES', 'CAPACITY', 'EDGE_WEIGHT_TYPE'}
    if head['TYPE'] != 'PDPTW' or head['EDGE_WEIGHT_TYPE'] != 'EUC_2D' or head.keys() - known:
        raise ValueError('Not a plain PDPTW instance with EUC_2D distances')
    if sections.keys() != {'NODE_COORD_SECTION', 'PICKUP_AND_DELIVERY_SECTION', 'DEPOT_SECTION'}:
        raise ValueError('Unexpected sections')
    nodes = set(range(1, int(head['DIMENSION']) + 1))
    points = {v: (x, y) for v, x, y in sections['NODE_COORD_SECTION']}
    table = {r[0]: r[1:] for r in sections['PICKUP_AND_DELIVERY_SECTION']}
    if points.keys() != nodes or table.keys() != nodes or any(len(sections[s]) != len(nodes) for s in sections if s != 'DEPOT_SECTION'):
        raise ValueError('Sections do not match the dimension')
    if len(sections['DEPOT_SECTION']) != 2 or sections['DEPOT_SECTION'][1] != [-1] or len(sections['DEPOT_SECTION'][0]) != 1:
        raise ValueError('Expected one depot')
    depot, rows = sections['DEPOT_SECTION'][0][0], {}
    for v, (q, early, late, service, pickup, delivery) in table.items():
        if service < 0:
            raise ValueError('Negative service time')
        rows[v] = (q, SCALE*early, SCALE*late, SCALE*service, pickup or delivery)
        if v == depot:
            if q or pickup or delivery or service:
                raise ValueError('The depot has a request or a service time')
            continue
        other = pickup or delivery
        if bool(pickup) == bool(delivery) or other not in nodes - {depot, v}:
            raise ValueError(f'Node {v} is neither a pickup nor a delivery')
        back = table[other]
        if back[4:] != ([0, v] if pickup else [v, 0]) or q != -back[0] or (q > 0) != bool(delivery):
            raise ValueError(f'The request of node {v} is inconsistent')
    if depot not in nodes:
        raise ValueError('Unknown depot')
    return int(head['VEHICLES']), int(head['CAPACITY']), depot, points, rows


def distance(p, q):
    # floor(2000*d + 1)//2 is 1000*d to the nearest integer. A half cannot occur, as 2000*d would be odd and
    # its square not divisible by four.
    return (isqrt(4*SCALE**2*((p[0] - q[0])**2 + (p[1] - q[1])**2)) + 1)//2


def check(raw, result):
    routes = result.get('solution')
    if routes is None:
        return dict(objective=None, bound=None, bound_kind=None)
    vehicles, capacity, depot, points, rows = read(raw)
    if not isinstance(routes, list) or any(not isinstance(r, list) for r in routes):
        raise ValueError('Expected a list of routes')
    visits = [v for r in routes for v in r]
    if any(type(v) is not int for v in visits) or sorted(visits) != sorted(points.keys() - {depot}):
        raise ValueError('The routes do not visit every customer once')
    if sum(map(bool, routes)) > vehicles:
        raise ValueError('More routes than vehicles')
    objective = 0
    for route in filter(None, routes):
        last, load, time, open_ = depot, 0, rows[depot][1], set()
        for v in route:
            q, early, late, service, other = rows[v]
            leg = distance(points[last], points[v])
            objective += leg
            time = max(time + leg, early)
            if time > late:
                raise ValueError(f'Node {v} is reached after its window')
            time += service
            load += q
            if load > capacity:
                raise ValueError(f'The load after node {v} exceeds the capacity')
            if q > 0:
                open_.add(v)
            elif other in open_:
                open_.remove(other)
            else:
                raise ValueError(f'Node {v} is served before its pickup or by another vehicle')
            last = v
        if open_:
            raise ValueError('A pickup without its delivery on the same route')
        leg = distance(points[last], points[depot])
        objective += leg
        if time + leg > rows[depot][2]:
            raise ValueError('A route returns after the depot closes')
    return dict(objective=objective, bound=None, bound_kind=None)
