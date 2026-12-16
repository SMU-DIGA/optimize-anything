"""Small exact row contradictions. Replay derives every tightening from the original bounds."""
from fractions import Fraction as F
from math import ceil, floor, gcd, lcm
from time import monotonic

from milp.verify import require

RULE = {'kind': 'integer_rows'}


def _empty(a, b):
    return a is not None and b is not None and a > b


def _inconsistent(p, end=None):
    lo, hi = p['lower'].copy(), p['upper'].copy()
    for j, discrete in enumerate(p['integer']):
        if discrete:
            if lo[j] is not None:
                lo[j] = F(ceil(lo[j]))
            if hi[j] is not None:
                hi[j] = F(floor(hi[j]))
        if _empty(lo[j], hi[j]):
            return True

    budget = 50000
    for _ in range(6):
        changed = False
        for lhs, row, rhs in p['rows']:
            budget -= len(row)+1
            if budget < 0 or (end is not None and monotonic() >= end):
                return False
            # If every variable is integral, the left side is a multiple
            # of the rational gcd, even when not all domains are bounded.
            if lhs is not None and rhs is not None and all(p['integer'][j] for j in row):
                a, b = 0, 1
                for v in row.values():
                    a, b = gcd(a, v.numerator), lcm(b, v.denominator)
                    if b.bit_length() > 4096:
                        return False
                if a:
                    unit = F(a, b)
                    lhs, rhs = ceil(lhs / unit)*unit, floor(rhs / unit)*unit
                    if lhs > rhs:
                        return True
            for side, sign in ((rhs, 1), (lhs, -1)):
                if side is None:
                    continue
                # For sum(a_j*x_j) <= side, subtract the minimum contribution
                # of all *other* columns. At most one term can lack a minimum.
                base, unbounded = F(0), 0
                terms = []
                for j, v in row.items():
                    if not v:
                        continue
                    a = F(v)*sign
                    x = lo[j] if a > 0 else hi[j]
                    if x is None:
                        unbounded += 1
                        if unbounded > 1:
                            break
                        terms.append((j, a, None))
                    else:
                        term = a*x
                        base += term
                        terms.append((j, a, term))
                if unbounded > 1:
                    continue
                slack = sign*side - base
                if not unbounded and slack < 0:
                    return True
                for j, a, term in terms:
                    if unbounded and term is not None:
                        continue
                    value = (slack + (term or 0)) / a
                    if p['integer'][j]:
                        value = F(floor(value) if a > 0 else ceil(value))
                    if max(value.numerator.bit_length(), value.denominator.bit_length()) > 4096:
                        return False
                    if a > 0 and (hi[j] is None or value < hi[j]):
                        hi[j] = value
                        changed = True
                    elif a < 0 and (lo[j] is None or value > lo[j]):
                        lo[j] = value
                        changed = True
                    if _empty(lo[j], hi[j]):
                        return True
        if not changed:
            break
    return False


def propose(p, end):
    if monotonic() < end and _inconsistent(p, end):
        return RULE.copy()


def verify(p, evidence):
    if type(evidence) is dict and evidence.get('kind') == 'branch_cut':
        from advance import tree43
        require(tree43.verify(p, evidence) is None, 'Tree has a surviving branch')
        return True
    if type(evidence) is dict and evidence.get('kind') == 'equality_support':
        from advance import rowproof40
        return rowproof40.verify(p, evidence)
    if evidence == RULE:
        require(_inconsistent(p), 'No row contradiction')
        return True
    from advance import contradiction
    return contradiction.verify(p, evidence)
