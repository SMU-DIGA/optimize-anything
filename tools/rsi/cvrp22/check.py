"""Recompute the v23 bound from the original instance and integer prices.

Orient each edge from smaller to larger index. A traversal in that direction
carries flow 2A-Q, where A is the demand served so far on that trip. Negate
the flow for reverse traversal. At each customer net outflow equals twice
its demand. No conservation equation or degree constraint is used at node 0.
"""
from tools.benchmarks.cvrp.verify import _distance, _parse


def check(raw: bytes, witness: dict) -> int:
    """Derive a lower bound in distance units, independently of the LP solver."""
    points, q, cap = _parse(raw)
    n = len(q)
    scale = 1_000_000
    if type(witness) is not dict or set(witness) != {'degree', 'load', 'cuts'}:
        raise ValueError('Expected degree prices, load prices and capacity cuts')
    degree, load, cuts = witness['degree'], witness['load'], witness['cuts']
    for values in (degree, load):
        if (type(values) is not list or len(values) != n or values[0] != 0
                or any(type(x) is not int for x in values)):
            raise ValueError('Invalid integer prices or nonzero depot price')
    if type(cuts) is not list:
        raise ValueError('Expected a list of capacity cuts')

    # Work in units of 1/(scale*cap). On a feasible plan the degree and
    # load equalities contribute exactly the following constant.
    value = 2 * sum(cap * degree[i] + q[i] * load[i] for i in range(1, n))
    inside = [{} for _ in q]
    seen = set()
    for item in cuts:
        if type(item) is not list or len(item) != 2:
            raise ValueError('Expected a customer subset and its multiplier')
        side, mu = item
        if type(mu) is not int or mu <= 0:
            raise ValueError('Expected a positive integer multiplier')
        if (type(side) is not list or not side or len(side) >= n
                or any(type(i) is not int or not 1 <= i < n for i in side)
                or any(i >= j for i, j in zip(side, side[1:]))):
            raise ValueError('Expected increasing customer indices')
        key = tuple(side)
        if key in seen:
            raise ValueError('Duplicate capacity cut')
        seen.add(key)
        # Each trip that visits S contributes at most one fewer internal
        # edge than visits. At least ceil(q(S)/cap) trips are needed.
        trips = (sum(q[i] for i in side) + cap - 1) // cap
        value -= mu * cap * (len(side) - trips)
        for k, i in enumerate(side):
            row = inside[i]
            for j in side[k + 1:]:
                row[j] = row.get(j, 0) + mu

    # Both directions give the same interval [2q_i-Q, Q-2q_j].
    # Charge all possible edges, including those omitted from the LP.
    for i in range(n - 1):
        for j in range(i + 1, n):
            if q[i] + q[j] > cap:
                continue
            diff = load[i] - load[j]
            flow = cap - 2 * q[j] if diff >= 0 else 2 * q[i] - cap
            distance = _distance(points[i], points[j])
            price = degree[i] + degree[j] - inside[i].get(j, 0)
            reduced = cap * (scale * distance - price) - diff * flow
            if reduced < 0:
                # A singleton trip uses the edge to the depot twice.
                value += reduced * (2 if i == 0 else 1)
    return -(-value // (cap * scale))
