"""A checkable lower bound for CVRP with integer, rounded edge lengths.

Rounding can violate the triangle inequality. Use shortest-path labels as a
witness, then check *every* edge inequality without trusting shortest paths.
"""
from .verify import _parse, _distance


def propose(raw):
    points, _, _ = _parse(raw)
    n = len(points)
    potential = [_distance(points[0], p) for p in points]
    remaining = set(range(1, n))
    while remaining:
        i = min(remaining, key=potential.__getitem__)
        remaining.remove(i)
        for j in remaining:
            candidate = potential[i] + _distance(points[i], points[j])
            if candidate < potential[j]:
                potential[j] = candidate
    return potential


def check(raw, potential):
    """Derive two independent lower bounds, using exact integer arithmetic."""
    points, loads, cap = _parse(raw)
    n = len(points)
    if (type(potential) is not list or len(potential)!=n or potential[0]!=0
            or not all(type(x) is int and x>=0 for x in potential)):
        raise ValueError('Invalid depot potentials')
    depot = [_distance(points[0], p) for p in points]
    # Each customer has two incident edges. The edge to the depot can be
    # used twice for a singleton trip. Other customers occur at most once.
    first, second = depot.copy(), depot.copy()
    for i in range(1, n):
        if potential[i] > depot[i]:
            raise ValueError('Bad depot inequality')
        for j in range(1, i):
            d = _distance(points[i], points[j])
            if abs(potential[i]-potential[j]) > d:
                raise ValueError('Bad customer edge inequality')
            for k in (i,j):
                if d < first[k]:
                    second[k], first[k] = first[k], d
                elif d < second[k]:
                    second[k] = d
    # At least ceil(total demand / capacity) trips, each with two depot
    # edges. A given customer can supply at most two such edges.
    trips = (sum(loads)+cap-1)//cap
    depot_cost = 2*sum(sorted(depot[1:])[:trips])
    degree = (sum(first)+sum(second)+depot_cost+1)//2
    # Every trip costs at least twice its largest potential. The sum of
    # demand times potential on that trip is at most capacity times its max.
    weighted = sum(q*p for q,p in zip(loads,potential,strict=True))
    radial = (2*weighted+cap-1)//cap
    return dict(min_trips=trips, degree=degree, radial=radial, lower=max(degree,radial))
