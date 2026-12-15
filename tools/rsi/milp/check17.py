"""Lower certificates for v17. Only exact arithmetic on the original MPS model."""
from milp.verify import bound, decode, require


def _priced(p, tokens):
    value = bound(p, decode(tokens, len(p['rows'])))
    require(value is not None, 'Nonfinite price certificate')
    return value


def _parity(p, masks):
    """XORs of integral equalities must isolate individual binary variables."""
    m, n = len(p['rows']), len(p['cost'])
    require(type(masks) is list and 0 < len(masks) <= n and m*n <= 2_000_000,
            'Invalid parity workload')
    # Bits 1..n are variable coefficients, bit 0 is the right-hand side.
    equations = {}
    lo, hi = p['lower'].copy(), p['upper'].copy()
    for mask in masks:
        require(type(mask) is int and mask > 0 and mask.bit_length() <= m,
                'Invalid equation mask')
        combined = 0
        while mask:
            i = (mask & -mask).bit_length()-1
            mask &= mask-1
            if i not in equations:
                rhs, row, upper = p['rows'][i]
                require(rhs is not None and rhs == upper and rhs.denominator == 1,
                        'Expected integral equality')
                require(all(p['integer'][j] and a.denominator == 1 for j, a in row.items()),
                        'Nonintegral term in parity row')
                equations[i] = (int(rhs) & 1) | sum(1 << (j+1) for j, a in row.items() if a % 2)
            combined ^= equations[i]
        require((combined >> 1).bit_count() == 1, 'Parity does not isolate a variable')
        j = combined.bit_length()-2
        require(lo[j] == 0 and hi[j] == 1, 'Expected distinct binary variables')
        lo[j] = hi[j] = combined & 1
    value = bound(dict(p, lower=lo, upper=hi), [0]*m)
    require(value is not None, 'Infinite parity box')
    return value


def verify(p, proof):
    """Return the certified lower endpoint, raising ValueError on invalid evidence."""
    require(type(proof) is dict, 'Expected bound certificate')
    if set(proof) == {'prices'}:
        return _priced(p, proof['prices'])
    if set(proof) == {'parity'}:
        return _parity(p, proof['parity'])
    require(set(proof) == {'column', 'floor', 'left', 'right'}, 'Unknown certificate')
    j, k = proof['column'], proof['floor']
    require(type(j) is int and 0 <= j < len(p['cost']) and p['integer'][j]
            and type(k) is int and k.bit_length() <= 256, 'Invalid integer split')
    lo, hi = p['lower'].copy(), p['upper'].copy()
    require((lo[j] is None or lo[j] <= k) and (hi[j] is None or k+1 <= hi[j]),
            'Split outside original bounds')
    # Every feasible point lies in at least one child. Each child keeps the
    # objective, all original rows, and the other side of the variable domain.
    hi[j], lo[j] = k, k+1
    return min(_priced(dict(p, upper=hi), proof['left']),
               _priced(dict(p, lower=lo), proof['right']))
