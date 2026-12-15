"""milp-1. Check sparse witnesses on the original rational model, without an LP solver."""
from fractions import Fraction
from hashlib import sha256
from math import ceil, gcd, lcm


def require(ok, why):
    if not ok:
        raise ValueError(why)


def vector(values, n):
    require(len(values) == n and all(type(v) in (Fraction, int) for v in values),
            'Expected exact vector of model dimension')


def inside(value, lo, hi):
    return (lo is None or lo <= value) and (hi is None or value <= hi)


def objective(p, x):
    """Exact upper endpoint. Never round an incumbent or allow a tolerance."""
    vector(x, len(p['cost']))
    for j, value in enumerate(x):
        require(inside(value, p['lower'][j], p['upper'][j]), 'Outside domain')
        require(not p['integer'][j] or value.denominator == 1, 'Fractional integer')
    for lo, row, hi in p['rows']:
        require(inside(sum(a*x[j] for j, a in row.items()), lo, hi), 'Row violation')
    return p['offset'] + sum(c*v for c, v in zip(p['cost'], x, strict=True))


def lattice(p, lower):
    """The attainable costs lie in offset + gcd(c) Z for an integer objective."""
    numerator, denominator = 0, 1
    for c, integer in zip(p['cost'], p['integer'], strict=True):
        if c:
            if not integer:
                return lower
            numerator = gcd(numerator, c.numerator)
            denominator = lcm(denominator, c.denominator)
    if not numerator:
        return lower
    step = Fraction(numerator, denominator)
    return p['offset'] + step * ceil((lower - p['offset']) / step)


def bound(p, prices):
    """Lower bound for any multipliers. An infinite active endpoint gives no claim."""
    vector(prices, len(p['rows']))
    reduced = p['cost'].copy()
    lower = p['offset']
    for y, (lo, row, hi) in zip(prices, p['rows'], strict=True):
        if not y:
            continue
        end = lo if y > 0 else hi
        if end is None:
            return None
        lower += y * end
        for j, a in row.items():
            reduced[j] -= y * a
    for j, r in enumerate(reduced):
        if r:
            end = p['lower'][j] if r > 0 else p['upper'][j]
            if end is None:
                return None
            lower += r * end
    return lattice(p, lower)


def decode(values, n):
    require(type(values) is list and len(values) == n, 'Wrong vector length')
    result = []
    for token in values:
        require(type(token) is str and 0 < len(token) <= 2048 and
                all(c in '-0123456789/' for c in token), 'Invalid rational')
        try:
            v = Fraction(token)
        except ZeroDivisionError as exc:
            raise ValueError('Invalid denominator') from exc
        require(str(v) == token, 'Noncanonical rational')
        result.append(v)
    return result


def replay(raw, proof):
    from milp.model import parse
    require(type(proof) is dict and set(proof) == {'model', 'prices', 'point'} and
            proof['model'] == sha256(raw).hexdigest(), 'Wrong model or witness fields')
    p = parse(raw)
    box = bound(p, [0] * len(p['rows']))
    upper = lower = None
    if proof['prices'] is not None:
        lower = bound(p, decode(proof['prices'], len(p['rows'])))
        require(lower is not None, 'No finite bound')
    if proof['point'] is not None:
        upper = objective(p, decode(proof['point'], len(p['cost'])))
    require(upper is not None or lower is not None, 'Empty proof')
    require(lower is None or upper is None or lower <= upper, 'Inconsistent interval')
    return upper, lower, box
