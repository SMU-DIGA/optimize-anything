"""Independent checker of vehicle routing solutions with exact integer arithmetic.

The TYPE of the input fixes the units of distances, times and costs:

    VRPTW, CVRPTW, PCVRPTW      floor(10*d),   times and prizes times 10
    MDVRPTW, SDVRPTW, HFVRP     round(1000*d), times and fixed costs times 1000
    VRPB                        round(d)

The travel time of an arc equals its rounded distance. The objective counts these
units: distance times the unit distance cost of the vehicle, fixed costs of used
vehicles, and prizes of clients that are left out.

A solution is a list of `[vehicle, [node, ...]]` with vehicle and node numbers of
the input. A vehicle drives at most one route, from its depot and back. Without a
VEHICLES line there is one vehicle per client. Waiting is free, the start time is
free within the depot's window, and the time from start to return is at most the
maximum duration. Clients with a positive prize are optional. In VRPB no linehaul
client follows a backhaul client, a route does not begin with a backhaul client,
and the linehaul and the backhaul load each respect the capacity.

A bound has evidence of kind `route-prices`, see `pricing.py`. Its `fleet` lists `[vehicle, price,
width]` with one vehicle of every group of equal ones.
"""
from decimal import Decimal
from fractions import Fraction
from math import isqrt
from types import SimpleNamespace

from .pricing import integer, no_cheap_route, terms

CLIENT_LIMIT = 1000
SCALE = {'VRPTW': (10, False), 'CVRPTW': (10, False), 'PCVRPTW': (10, False), 'MDVRPTW': (1000, True),
         'SDVRPTW': (1000, True), 'HFVRP': (1000, True), 'VRPB': (1, True)}
HEAD = {'NAME', 'COMMENT', 'TYPE', 'DIMENSION', 'VEHICLES', 'CAPACITY', 'SERVICE_TIME', 'EDGE_WEIGHT_TYPE', 'VEHICLES_MAX_DURATION'}
WIDTH = {'NODE_COORD_SECTION': 3, 'DEMAND_SECTION': 2, 'BACKHAUL_SECTION': 2, 'SERVICE_TIME_SECTION': 2, 'TIME_WINDOW_SECTION': 3,
         'PRIZE_SECTION': 2, 'CAPACITY_SECTION': 2, 'VEHICLES_DEPOT_SECTION': 2, 'VEHICLES_FIXED_COST_SECTION': 2,
         'VEHICLES_UNIT_DISTANCE_COST_SECTION': 2, 'VEHICLES_ALLOWED_CLIENTS_SECTION': None, 'DEPOT_SECTION': None}


def whole(v):
    if v != int(v):
        raise ValueError('Expected a whole number after scaling')
    return int(v)


def read(raw):
    head, sections, name = {}, {}, None
    for line in raw.decode('utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        if line == 'EOF':
            break
        if line[0].isalpha():
            if ':' in line:
                key, value = (t.strip() for t in line.split(':', 1))
                if key not in HEAD or key in head:
                    raise ValueError(f'Unsupported field {key}')
                head[key], name = value, None
            else:
                name = line
                if name not in WIDTH or name in sections:
                    raise ValueError(f'Unsupported section {name}')
                sections[name] = []
        elif name is None:
            raise ValueError('Data outside a section')
        else:
            row = [Decimal(t) for t in line.split()]
            if WIDTH[name] not in (None, len(row)):
                raise ValueError(f'Malformed {name}')
            sections[name].append(row)
    if head.get('TYPE') not in SCALE or head.get('EDGE_WEIGHT_TYPE') != 'EUC_2D':
        raise ValueError('Unsupported TYPE or EDGE_WEIGHT_TYPE')
    scale, nearest = SCALE[head['TYPE']]
    n = int(head['DIMENSION'])

    def table(key, count, default=None):
        """Column by number 1..count, from a section, or the same value for all."""
        if key not in sections:
            return dict.fromkeys(range(1, count + 1), default)
        rows = {whole(r[0]): r[1] if len(r) == 2 else r[1:] for r in sections[key]}
        if len(sections[key]) != count or rows.keys() != set(range(1, count + 1)):
            raise ValueError(f'{key} does not match its dimension')
        return rows
    depots = [whole(v) for r in sections.get('DEPOT_SECTION', [[1]]) for v in r]
    depots = depots[:depots.index(-1)] if -1 in depots else depots
    if not depots or len(set(depots)) != len(depots) or not set(depots) <= set(range(1, n + 1)):
        raise ValueError('Invalid depots')
    clients = [v for v in range(1, n + 1) if v not in depots]
    fleet = int(head['VEHICLES']) if 'VEHICLES' in head else len(clients)
    points = table('NODE_COORD_SECTION', n)
    digits = max(0, max(-c.as_tuple().exponent for p in points.values() for c in p))
    service = {v: whole(scale*(Decimal(0) if v in depots and 'SERVICE_TIME_SECTION' not in sections else t))
               for v, t in table('SERVICE_TIME_SECTION', n, Decimal(head.get('SERVICE_TIME', 0))).items()}
    windows = {v: None if w is None else (whole(scale*w[0]), whole(scale*w[1])) for v, w in table('TIME_WINDOW_SECTION', n).items()}
    if ('CAPACITY' in head) == ('CAPACITY_SECTION' in sections):
        raise ValueError('Expected one kind of capacity')
    limit = head.get('VEHICLES_MAX_DURATION')
    allowed = {}
    for r in sections.get('VEHICLES_ALLOWED_CLIENTS_SECTION', []):
        allowed[whole(r[0])] = {whole(v) for v in r[1:]}
    if 'VEHICLES_ALLOWED_CLIENTS_SECTION' in sections and allowed.keys() != set(range(1, fleet + 1)):
        raise ValueError('Allowed clients do not match the vehicles')
    return SimpleNamespace(
        type=head['TYPE'], scale=scale, nearest=nearest, clients=clients, depots=depots, fleet=fleet,
        points={v: tuple(int(c.scaleb(digits)) for c in p) for v, p in points.items()}, digits=digits,
        demand={v: whole(q) for v, q in table('DEMAND_SECTION', n).items()},
        backhaul={v: whole(q) for v, q in table('BACKHAUL_SECTION', n, 0).items()},
        prize={v: whole(scale*q) for v, q in table('PRIZE_SECTION', n, 0).items()},
        service=service, windows=windows, duration=None if limit is None else whole(scale*Decimal(limit)),
        capacity={k: whole(q) for k, q in table('CAPACITY_SECTION', fleet, Decimal(head.get('CAPACITY', 0))).items()},
        depot={k: whole(v) for k, v in table('VEHICLES_DEPOT_SECTION', fleet, depots[0]).items()},
        fixed={k: whole(scale*v) for k, v in table('VEHICLES_FIXED_COST_SECTION', fleet, 0).items()},
        unit={k: whole(v) for k, v in table('VEHICLES_UNIT_DISTANCE_COST_SECTION', fleet, 1).items()}, allowed=allowed or None)


def distance(p, a, b):
    """The square root of a fraction, scaled and rounded with integers only."""
    square = p.scale**2*sum((x - y)**2 for x, y in zip(p.points[a], p.points[b]))
    below = 10**(2*p.digits)
    return (isqrt(4*square//below) + 1)//2 if p.nearest else isqrt(square//below)


def duration(p, path):
    """Least time from start to return, or None when a window is missed.

    The earliest arrival at the end is found forwards, then the latest start that
    keeps it backwards. A later start than that delays the return by as much.
    """
    now = p.windows[path[0]][0] if p.windows[path[0]] else 0
    for a, b in zip(path, path[1:]):
        now += p.service[a] + distance(p, a, b)
        if p.windows[b]:
            now = max(now, p.windows[b][0])
            if now > p.windows[b][1]:
                return None
    end = start = now
    for a, b in zip(path[-2::-1], path[:0:-1]):
        start -= p.service[a] + distance(p, a, b)
        if p.windows[a]:
            start = min(start, p.windows[a][1])
    return end - start


def cost(p, routes):
    """Objective of a feasible solution. Raises `ValueError` for any other."""
    if not isinstance(routes, list) or any(
            not isinstance(r, list) or len(r) != 2 or type(r[0]) is not int or not isinstance(r[1], list)
            or not r[1] or any(type(v) is not int for v in r[1]) for r in routes):
        raise ValueError('Expected a list of [vehicle, [node, ...]] without empty routes')
    vehicles = [k for k, _ in routes]
    if len(set(vehicles)) != len(vehicles) or any(not 1 <= k <= p.fleet for k in vehicles):
        raise ValueError('A vehicle is unknown or used twice')
    visits = [v for _, r in routes for v in r]
    known, seen = set(p.clients), set(visits)
    if len(seen) != len(visits) or not seen <= known:
        raise ValueError('A node is no client or visited twice')
    if any(p.prize[v] <= 0 for v in known - seen):
        raise ValueError('A client that must be visited is missing')
    total = sum(p.prize[v] for v in known - seen)
    for k, r in routes:
        if p.allowed is not None and not set(r) <= p.allowed[k]:
            raise ValueError('A vehicle visits a client that it may not visit')
        if max(sum(p.demand[v] for v in r), sum(p.backhaul[v] for v in r)) > p.capacity[k]:
            raise ValueError('A route exceeds the capacity')
        if p.type == 'VRPB':
            kinds = [p.backhaul[v] > 0 for v in r]
            if kinds[0] or kinds != sorted(kinds):
                raise ValueError('Backhaul before linehaul')
        path = [p.depot[k], *r, p.depot[k]]
        if p.windows[path[0]] or p.duration is not None:
            time = duration(p, path)
            if time is None:
                raise ValueError('A route misses a time window')
            if p.duration is not None and time > p.duration:
                raise ValueError('A route exceeds the maximum duration')
        total += p.fixed[k] + p.unit[k]*sum(distance(p, a, b) for a, b in zip(path, path[1:]))
    return total


def published(text):
    """(routes in the form of this checker for one depot node 1..D before the clients, cost line) of a `.sol` file.

    The files count nodes from zero, and line `Route #k` belongs to vehicle k.
    """
    routes, value = [], None
    for line in text.splitlines():
        words = line.replace(':', ' ').replace('#', ' ').split()
        if words and words[0].lower() == 'route' and len(words) > 2:
            routes.append([int(words[1]), [int(v) + 1 for v in words[2:]]])
        elif words and words[0].lower() == 'cost':
            value = Fraction(words[1])
    return routes, value


def reference(raw, text):
    """Cost of a `.sol` file in the units of `check`, up to the digits printed there.

    VRPTW files print distances, not tenths. HFVRP files print either the units
    used here or, with a decimal point, the costs before scaling by 100 and 1000.
    """
    value, kind = published(text)[1], next(line.split(':')[1].strip() for line in raw.decode().splitlines() if line.startswith('TYPE'))
    if kind in ('VRPTW', 'CVRPTW'):
        return 10*value
    if kind == 'HFVRP' and any('.' in line for line in text.splitlines() if line.startswith('Cost')):
        return 100_000*value
    return value


def groups(p):
    """Vehicles that differ in nothing, by their common properties."""
    out = {}
    for k in range(1, p.fleet + 1):
        key = p.capacity[k], p.depot[k], p.fixed[k], p.unit[k], None if p.allowed is None else frozenset(p.allowed[k])
        out.setdefault(key, []).append(k)
    return out


def network(p, group, scale, pi, crossing):
    """Arguments of `no_cheap_route` for one group: everything about its routes but neighbours and triples.

    The position is the time when there are windows or a maximum duration. With windows the
    duration is ignored, without them it ends the day. Otherwise the position is the load, and a
    vehicle that has begun to collect counts as full of linehaul, which keeps it from delivering.
    """
    capacity, depot, fixed, unit, allowed = group
    v, n = p.clients, len(p.clients)
    free = all(w is None for w in p.windows.values())
    timed = not free or p.duration is not None
    ok = [allowed is None or c in allowed for c in v]
    collects = [p.backhaul[c] > 0 for c in v]
    if timed:
        if any(p.backhaul.values()):
            raise ValueError('No bound for backhaul with time windows')
        windows = {c: (0, p.duration) if free else p.windows[c] for c in p.windows}
        early, late, load = [windows[c][0] for c in v], [windows[c][1] for c in v], [p.demand[c] for c in v]
        begin, end = windows[depot]
        if min(early, default=0) < 0 or begin < 0 or min(p.service.values()) < 0 or min(load, default=0) < 0:
            raise ValueError('Negative times or demands')
        service, limit = [p.service[c] for c in v], capacity
    else:
        size = [p.demand[c] + p.backhaul[c] for c in v]
        if any((p.demand[c] > 0) == (p.backhaul[c] > 0) or min(p.demand[c], p.backhaul[c]) < 0 for c in v):
            raise ValueError('Every client needs one kind of demand')
        early = [q + capacity*b for q, b in zip(size, collects)]
        late = [capacity*(1 + b) for b in collects]
        load, limit, end = [0]*n, 0, 2*capacity
    reach = [[distance(p, a, b) for b in v] for a in v]
    out, home = [distance(p, depot, b) for b in v], [distance(p, a, depot) for a in v]
    first, arcs, back = [], [], []
    for i in range(n):
        links = []
        if ok[i]:
            at = max(begin + p.service[depot] + out[i], early[i]) if timed else early[i]
            if at <= late[i] and load[i] <= limit and not (collects[i] and not timed):
                first.append((i, at, scale*unit*out[i] - crossing[n][i] - pi[i]))
            for k in range(n):
                if k != i and ok[k] and load[i] + load[k] <= limit:
                    grows = service[i] + reach[i][k] if timed else size[k]
                    if early[i] + grows <= late[k]:
                        links.append((k, grows, scale*unit*reach[i][k] - crossing[i][k] - pi[k]))
        arcs.append(links)
        back.append((service[i] + home[i] if timed else 0, scale*unit*home[i] - crossing[i][n]))
    return dict(base=scale*fixed, first=first, arcs=arcs, back=back, early=early, late=late, end=end, load=load, capacity=limit)


def route_bound(p, evidence):
    kinds = groups(p)
    largest = max(p.capacity.values(), default=0)

    def need(members):
        if largest < 1 or any(p.prize[v] > 0 or p.demand[v] < 0 or p.backhaul[v] < 0 for v in members):
            raise ValueError('A cut has a client that is optional or without demand')
        return max(-(-sum(q[v] for v in members)//largest) for q in (p.demand, p.backhaul))
    scale, pi, crossing, member, triple, near, total = terms(evidence, p.clients, need)
    if any(p.prize[v] > 0 and x > scale*p.prize[v] for v, x in zip(p.clients, pi)):
        raise ValueError('A client is priced above its prize')
    fleet = {integer(k): (integer(y), integer(w)) for k, y, w in evidence['fleet']}
    work = 0
    for group, vehicles in kinds.items():
        price, width = next((fleet[k] for k in vehicles if k in fleet), (None, None))
        if price is None or price < 0:
            raise ValueError('A kind of vehicle has no price')
        total -= price*len(vehicles)
        graph = network(p, group, scale, pi, crossing)
        graph['base'] += price
        if evidence.get('loads') is False:
            graph['load'] = [0]*len(p.clients)
        work = no_cheap_route(**graph, near=near, width=width, member=member, triple=triple, work=work)
    return -(-total//scale)


def check(raw, result):
    p, routes, evidence = read(raw), result.get('solution'), result.get('evidence')
    objective = None if routes is None else cost(p, routes)
    if not evidence:
        return dict(objective=objective, bound=None, bound_kind=None)
    if evidence.get('kind') != 'route-prices' or len(p.clients) > CLIENT_LIMIT:
        raise ValueError('Unknown evidence, or too many clients')
    bound = route_bound(p, evidence)
    if objective is not None and bound > objective:
        raise ValueError('The bound exceeds the cost of the routes')
    return dict(objective=objective, bound=bound, bound_kind='route-prices')
