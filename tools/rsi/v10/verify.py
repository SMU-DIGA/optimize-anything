"""Exact replay of an integer split tree. No search code or NumPy required."""
from fractions import Fraction
from math import lcm

from v7.mps import require
from v7.verify import verify as root_verify, _round_lower


def verify(p, proof):
    """Check the point, the root prices and every leaf against the original MPS.

    Preorder records: [column, floor] has two children, [denominator, signed
    price numerators] is a leaf. An empty record keeps just the root bound.
    Every node represents the entire incoming box intersected with the model.
    """
    require(type(proof) is dict and proof.keys() == {'point', 'dual', 'rule', 'tree'}
            and proof['rule'] == 'tree', 'Bad tree proof')
    obj, root = root_verify(p, dict(rule='lp', point=proof['point'], dual=proof['dual']))
    n, m = len(p['names']), len(p['rows'])
    tree = proof['tree']
    require(type(tree) is list and 1 <= len(tree) <= 4095 and n*m*len(tree) <= 8_000_000,
            'Tree work limit')

    # One common denominator for all MPS data. Branch endpoints are integers.
    rows, cost, upper = p['rows'], p['cost'], p['upper']
    require(all(u is None or u.denominator == 1 for u in upper), 'Expected integral box endpoints')
    unit = lcm(*(v.denominator for v in cost),
               *(v.denominator for _, a, b in rows for v in (*a, b)))
    coeff = [int(c*unit) for c in cost]
    priced = [(kind, [(j, int(v*unit)) for j, v in enumerate(a) if v], int(b*unit))
              for kind, a, b in rows]
    stack = [([0]*n, [None if u is None else int(u) for u in upper])]
    bound = None
    for record in tree:
        require(stack and type(record) is list and len(record) in (0, 2), 'Malformed tree')
        lo, hi = stack.pop()
        if not record:
            value = root
        elif type(record[1]) is int:
            j, k = record
            require(type(j) is int and 0 <= j < n and p['integer'][j]
                    and lo[j] <= k < 2**53 and (hi[j] is None or k < hi[j]), 'Invalid split')
            right, left = lo.copy(), hi.copy()
            right[j], left[j] = k+1, k
            stack.extend(((right, hi), (lo, left)))
            continue
        else:
            d, weights = record
            require(type(d) is int and 0 < d <= 2**60 and type(weights) is list
                    and len(weights) == m and all(type(w) is int and abs(w) <= 2**90
                                                  for w in weights), 'Invalid prices')
            reduced = [d*c for c in coeff]
            total = 0
            for (sense, a, b), w in zip(priced, weights, strict=True):
                if not w:
                    continue
                require((sense != 'G' or w > 0) and (sense != 'L' or w < 0), 'Wrong price sign')
                total += w*b
                for j, v in a:
                    reduced[j] -= w*v
            for j, r in enumerate(reduced):
                end = lo[j] if r >= 0 else hi[j]
                require(end is not None, 'Missing finite support')
                total += r*end
            value = Fraction(total, unit*d)
        bound = value if bound is None else min(value, bound)
    require(not stack, 'Missing branch')
    lower = max(root, _round_lower(bound, cost, p['integer']))
    require(lower <= obj, 'Inconsistent certified interval')
    return obj, lower
