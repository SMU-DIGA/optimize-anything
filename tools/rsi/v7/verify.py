"""Replay integer-program bounds using only the original problem and a certificate.

The caller supplies the parsed, nonnegative minimization model in MPS order.
No inferred bounds, search state, reference values or floating tolerances enter
the check. Both values returned by verify are exact rationals.
"""
from fractions import Fraction
from itertools import combinations_with_replacement
from math import ceil, comb, gcd, lcm
import re


def _require(condition, message):
    if not condition:
        raise ValueError(message)


_RATIONAL = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+|[0-9]+/[1-9][0-9]*)')


def _vector(values, size):
    _require(type(values) is list and len(values) == size, 'Wrong witness dimensions')
    _require(all(type(s) is str and len(s) <= 4096 and _RATIONAL.fullmatch(s) for s in values),
             'Expected bounded rational strings')
    return list(map(Fraction, values))


def _round_lower(lower, costs, integer):
    """If all active costs are integral-variable costs, they generate a lattice."""
    if any(c and not integral for c, integral in zip(costs, integer, strict=True)):
        return lower
    # Each cost is an integer multiple of g/d, including negative costs.
    g = gcd(*(c.numerator for c in costs))
    if not g:
        return Fraction(0)
    d = lcm(*(c.denominator for c in costs))
    step = Fraction(g, d)
    return ceil(lower / step) * step


def _subset_sums(weights):
    sums = {0}
    for weight in weights:
        sums |= {s + weight for s in sums}
    return sums


def _exclude_better(problem, objective):
    """Prove a lower bound for nonnegative residual minimization by exhaustion.

    Each continuous variable is a distinct unit slack. In an equality with
    integral data and binary decisions it must also be integral. A cheaper
    solution therefore has a nonnegative integer slack vector of smaller sum.
    """
    rows = problem['rows']
    bits = [j for j, b in enumerate(problem['integer']) if b]
    slacks = [j for j, b in enumerate(problem['integer']) if not b]
    m, n = len(rows), len(bits)
    _require(1 <= m <= 8 and 1 <= n <= 36 and len(slacks) == m, 'Residual dimensions')
    _require(all(problem['upper'][j] == 1 and problem['cost'][j] == 0 for j in bits)
             and all(problem['upper'][j] is None and problem['cost'][j] == 1 for j in slacks),
             'Expected binary choices and unit-cost slacks')
    _require(objective.denominator == 1 and 0 <= objective <= 4, 'Residual objective limit')
    limit = int(objective)
    if limit:
        targets = comb(m + limit - 1, m)
        _require(targets * (1 << ((n + 1) // 2)) <= 2**22, 'Residual work limit')

    # Encode row sums as mixed-radix integers. Every full sum of items
    # plus any cheaper slack vector fits each digit, so carries cannot
    # create spurious matches or hide solutions.
    weights = [0] * n
    places = []
    target, place = 0, 1
    used = set()
    for kind, a, rhs in rows:
        _require(kind == 'E' and rhs.denominator == 1 and 0 <= rhs < 2**63
                 and all(t.denominator == 1 and 0 <= t < 2**63 for t in a),
                 'Expected nonnegative integral equalities')
        active = [j for j in slacks if a[j]]
        _require(len(active) == 1 and a[active[0]] == 1 and active[0] not in used,
                 'Each row requires its own unit slack')
        used.add(active[0])
        for k, j in enumerate(bits):
            weights[k] += place * int(a[j])
        target += place * int(rhs)
        places.append(place)
        place *= 1 + max(int(rhs), sum(int(a[j]) for j in bits) + limit)

    if not limit:
        return
    left = _subset_sums(weights[:n//2])
    right = _subset_sums(weights[n//2:])
    for total in range(limit):
        for slack in combinations_with_replacement(places, total):
            rest = target - sum(slack)
            _require(all(rest - x not in right for x in left), 'Cheaper residual solution exists')


def verify(problem, proof):
    """Return (feasible objective, certified lower bound) or reject the witness."""
    _require(type(proof) is dict and proof.keys() == {'point', 'dual', 'rule'}
             and proof['rule'] in ('lp', 'residual'), 'Unknown certificate format')
    names, rows = problem['names'], problem['rows']
    integer, upper, costs = problem['integer'], problem['upper'], problem['cost']
    x, y = _vector(proof['point'], len(names)), _vector(proof['dual'], len(rows))
    objective = Fraction(0)
    for v, integral, u, c in zip(x, integer, upper, costs, strict=True):
        _require(type(integral) is bool and type(c) in (int, Fraction)
                 and (u is None or type(u) in (int, Fraction)), 'Invalid column data')
        _require(v >= 0 and (u is None or v <= u), 'Variable outside original bounds')
        _require(not integral or v.denominator == 1, 'Fractional integer variable')
        objective += v * c

    lower = Fraction(0)
    reduced = list(costs)
    for (kind, a, rhs), price in zip(rows, y, strict=True):
        _require(kind in ('L', 'G', 'E') and type(rhs) in (int, Fraction)
                 and all(type(t) in (int, Fraction) for t in a), 'Invalid row data')
        _require((kind != 'L' or price <= 0) and (kind != 'G' or price >= 0),
                 'Incorrect row price sign')
        activity = Fraction(0)
        for j, (t, v) in enumerate(zip(a, x, strict=True)):
            activity += t * v
            reduced[j] -= t * price
        _require(activity == rhs or (kind == 'L' and activity < rhs)
                 or (kind == 'G' and activity > rhs), 'Infeasible row')
        lower += price * rhs

    # For every feasible z, cᵀz >= yᵀb + (c - Aᵀy)ᵀz. Minimize the last
    # term over the original box, including implicit infinite upper bounds.
    for r, u in zip(reduced, upper, strict=True):
        if r < 0:
            _require(u is not None, 'Negative reduced cost without finite upper bound')
            lower += r * u
    lower = _round_lower(lower, costs, integer)
    _require(lower <= objective, 'Inconsistent bound')
    if proof['rule'] == 'residual':
        _exclude_better(problem, objective)
        lower = objective
    return objective, lower
