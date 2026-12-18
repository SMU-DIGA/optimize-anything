"""Independent discrete lower bound rules and the optional search that proposes them."""
from fractions import Fraction as F
from time import monotonic

from milp import check17
from milp.verify import require


def residual(p):
    """Prove sum of slacks >= 1 by ruling out the all-zero residual."""
    bits = [j for j, flag in enumerate(p['integer']) if flag]
    other = {j for j, flag in enumerate(p['integer']) if not flag}
    require(0 < len(bits) <= 34 and 0 < len(other) == len(p['rows']) <= 10
            and all(lo == 0 for lo in p['lower'])
            and all(p['upper'][j] == 1 and p['cost'][j] == 0 for j in bits),
            'Expected binary choices with zero-based slacks')
    rhs, vectors = [], []
    for lo, row, hi in p['rows']:
        require(lo is not None and lo == hi and lo.denominator == 1
                and all(a.denominator == 1 and abs(a) <= 10**9 for a in row.values()),
                'Expected small integral equations')
        aux = [j for j in row if not p['integer'][j]]
        require(len(aux) == 1 and aux[0] in other and row[aux[0]] == 1
                and p['cost'][aux[0]] == 1, 'Expected distinct private unit slacks')
        other.remove(aux[0])
        rhs.append(int(lo))
        vectors.append([int(row.get(j, 0)) for j in bits])
    columns = list(zip(*vectors))
    def sums(group):
        seen = {(0,) * len(rhs)}
        for col in group:
            seen |= {tuple(a+b for a,b in zip(old, col)) for old in seen}
        return seen
    left = sums(columns[:len(bits)//2])
    for values in sums(columns[len(bits)//2:]):
        require(tuple(b-v for b,v in zip(rhs, values)) not in left, 'Zero residual is possible')
    return p['offset'] + 1


def children(p, j, k):
    require(type(j) is int and 0 <= j < len(p['cost']) and p['integer'][j] and
            type(k) is int and k.bit_length() <= 256, 'Bad split')
    lo, hi = p['lower'].copy(), p['upper'].copy()
    require((lo[j] is None or lo[j] <= k) and (hi[j] is None or k + 1 <= hi[j]),
            'Split outside the domain')
    lo[j], hi[j] = k + 1, k
    return dict(p, upper=hi), dict(p, lower=lo)


def replay(p, cert):
    require(type(cert) is dict, 'Expected cut certificate')
    if cert.get('kind') == 'pattern_prices':
        from advance import pattern61
        return pattern61.verify(p, cert)
    if cert.get('kind') == 'batch_core':
        from advance import batch55
        return batch55.verify(p, cert)
    if cert.get('kind') == 'binary_core':
        from advance import core54
        return core54.verify(p, cert)
    if cert.get('kind') == 'branch_cut':
        from advance import tree43
        value = tree43.verify(p, cert)
        require(value is not None, 'A refutation is not a finite bound')
        return value
    if cert.get('kind') == 'residual_cover':
        from advance.cover42 import verify
        return verify(p, cert)
    if cert.get('kind') == 'stock':
        from advance.stockbound import verify
        return verify(p, cert)
    if cert.get('kind') == 'sharpen':
        from advance.sharpen import verify
        return verify(p, cert)
    if cert.get('kind') == 'binary_distance':
        from advance.distance import verify
        return verify(p, cert)
    if cert == {'kind':'positive_residual'}:
        return residual(p)
    require(set(cert) == {'column','floor','left','right'}, 'Unknown disjunction')
    a, b = children(p, cert['column'], cert['floor'])
    return min(check17.verify(a, cert['left']), check17.verify(b, cert['right']))


def improve(p, proof, end):
    if not proof:
        return
    from advance.check import canonical
    from milp import bounds17
    upper, lower = canonical(p, proof)
    if lower == upper or monotonic() >= end:
        return proof
    if len(p['cost']) <= 44 and len(p['rows']) <= 10:
        try:
            v = residual(p)
            if lower is None or v > lower:
                return dict(proof, cuts={'kind':'positive_residual'})
        except ValueError:
            pass
    parent = proof.get('bound17') or {}
    if 'column' not in parent or monotonic() >= end:
        return proof
    out = dict(parent)
    for side, sub in zip(('left','right'), children(p, parent['column'], parent['floor'])):
        prev = dict(prices=parent[side])
        if check17.verify(sub, prev) > lower:
            out[side] = prev
        else:
            stronger = bounds17.propose(sub, lower, end)
            if stronger is None or check17.verify(sub, stronger) <= lower:
                return proof
            out[side] = stronger
    if monotonic() < end and replay(p, out) > lower:
        return dict(proof, cuts=out)
    return proof
