"""Independent exact feasibility and cost replay for the CVRPLIB X conventions.

File node 1 is the depot. In a route, customer j refers to node j+1.
The fleet size is free. A matching route cost alone cannot prove optimality.
"""
from math import isqrt
import re


def _require(test, message):
    if not test:
        raise ValueError(message)


def _lines(raw):
    _require(type(raw) is bytes, 'Expected ASCII bytes')
    return [s.strip() for s in raw.decode('ascii').splitlines() if s.strip()]


def _integer(token):
    _require(re.fullmatch(r'-?[0-9]+', token), 'Expected an integer')
    return int(token)


def _table(lines, n, width):
    _require(len(lines) == n, 'Missing or extra node records')
    table = [None]*n
    for line in lines:
        fields = line.split()
        _require(len(fields) == width, 'Wrong node record width')
        node, *values = map(_integer, fields)
        _require(1 <= node <= n and table[node-1] is None, 'Invalid or repeated node')
        table[node-1] = values
    return table


def _parse(raw):
    lines = _lines(raw)
    coord = lines.index('NODE_COORD_SECTION')
    demand = lines.index('DEMAND_SECTION')
    depot = lines.index('DEPOT_SECTION')
    _require(coord < demand < depot and lines[depot+1:] == ['1', '-1', 'EOF'],
             'Expected one depot at file node 1 and end of file')
    header = {}
    required = {'NAME', 'TYPE', 'DIMENSION', 'EDGE_WEIGHT_TYPE', 'CAPACITY'}
    for line in lines[:coord]:
        key, _, value = map(str.strip, line.partition(':'))
        _require(key in required | {'COMMENT'} and key not in header and value,
                 'Unknown, missing or duplicate header field')
        header[key] = value
    _require(required <= header.keys() and header['TYPE'] == 'CVRP'
             and header['EDGE_WEIGHT_TYPE'] == 'EUC_2D', 'Expected an EUC_2D CVRP')
    n = _integer(header['DIMENSION'])
    capacity = _integer(header['CAPACITY'])
    _require(n > 1 and capacity > 0, 'Invalid dimension or capacity')
    points = _table(lines[coord+1:demand], n, 3)
    loads = [qty for qty, in _table(lines[demand+1:depot], n, 2)]
    _require(loads[0] == 0 and all(0 < qty <= capacity for qty in loads[1:]),
             'Expected zero depot demand and positive customer demands within capacity')
    return points, loads, capacity


def _distance(a, b):
    # For integer squared lengths, sqrt(s) is never an exact half-integer.
    # floor(2*sqrt(s)) retains the bit needed to round each edge separately.
    s = (a[0]-b[0])**2 + (a[1]-b[1])**2
    return (isqrt(4*s)+1)//2


def check(raw: bytes, routes: list[list[int]], cost: int) -> dict:
    """Verify every visit, each route's load and the total round-trip cost."""
    _require(type(cost) is int and cost >= 0, 'Expected a nonnegative integer cost')
    _require(type(routes) is list and routes, 'Expected a nonempty route list')
    points, loads, capacity = _parse(raw)
    seen = set()
    total = peak = 0
    for route in routes:
        _require(type(route) is list and route, 'Expected a nonempty customer list')
        load = prev = 0
        for customer in route:
            _require(type(customer) is int and 1 <= customer < len(points),
                     'Invalid customer label')
            _require(customer not in seen, 'Duplicate customer')
            seen.add(customer)
            load += loads[customer]
            _require(load <= capacity, 'Vehicle capacity exceeded')
            total += _distance(points[prev], points[customer])
            prev = customer
        total += _distance(points[prev], points[0])
        peak = max(peak, load)
    _require(len(seen) == len(points)-1, 'Missing customer')
    _require(total == cost, 'Incorrect total distance')
    return dict(customers=len(seen), capacity=capacity, vehicles=len(routes), peak_load=peak)


def check_solution(raw: bytes, solution: bytes, cost: int) -> dict:
    """Check both the supplied reference cost and a CVRPLIB .sol witness."""
    lines = _lines(solution)
    _require(len(lines) >= 2, 'Missing solution data')
    # Some X references use an integral decimal such as 72383.000000.
    declared = re.fullmatch(r'Cost\s+([0-9]+)(?:\.0+)?', lines[-1])
    _require(declared and int(declared[1]) == cost, 'Reference cost mismatch')
    routes = []
    for i, line in enumerate(lines[:-1], 1):
        prefix, _, values = line.partition(':')
        _require(prefix == f'Route #{i}' and values.strip(), 'Invalid route record')
        routes.append([_integer(v) for v in values.split()])
    return check(raw, routes, cost)
