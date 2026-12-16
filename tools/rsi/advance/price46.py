"""Search-only exact prices for a fixed objective and append-only global rows.

Each row has its own integral encoding; a node pays the LCM cost only on
its active rows. Bounds always come from the current branch. Exported
witnesses still have to pass tree43 on the original model.
"""
from fractions import Fraction as F
from math import gcd, lcm

from advance import tree43
from milp.verify import decode, require


def _scale(values):
    d = 1
    for v in values:
        if v is not None:
            d = lcm(d, v.denominator)
            if d.bit_length() > 512:
                return None
    return d


def _integer(v, d):
    return v.numerator * (d // v.denominator) if v is not None else None


def _encode(source):
    lo, row, hi = source
    d = _scale((lo, hi, *row.values()))
    if d is None:
        return None
    return (d, _integer(lo, d), [(j, _integer(a, d)) for j, a in row.items()], _integer(hi, d))


def _step(p):
    # gcd of reduced numerators and LCM of denominators, as in verify.lattice.
    num, den = 0, 1
    for c, flag in zip(p['cost'], p['integer'], strict=True):
        if c:
            if not flag:
                return None
            num, den = gcd(num, c.numerator), lcm(den, c.denominator)
    return F(num, den) if num else None


class Pricer:
    """One per search. Only bounds may change and global rows may be appended."""

    def __init__(self, p):
        self.rows = p['rows']
        self.cost = p['cost']
        self.offset = p['offset']
        self.flags = p['integer']
        self.step = _step(p)
        self.scale = _scale(self.cost)
        self.obj = [_integer(c, self.scale) for c in self.cost] if self.scale else None
        self.encoded = {}
        self.prices = {}

    def priced(self, box, sparse, ray=False):
        if (box['rows'] is not self.rows or box['cost'] is not self.cost or
                box['integer'] is not self.flags or box['offset'] != self.offset or
                not self.scale):
            return tree43.priced(box, sparse, ray)
        require(type(sparse) is list and len(sparse) <= min(len(self.rows), 48000),
                'Invalid or excessive price count')
        d = 1 if ray else self.scale
        last, work, den = -1, 0, 1
        active = []
        for pair in sparse:
            require(type(pair) is list and len(pair) == 2, 'Invalid price entry')
            i, token = tree43._integer(pair[0]), pair[1]
            require(last < i < len(self.rows), 'Repeated, unordered or missing row')
            last = i
            require(type(token) is str and len(token) <= 96 and token != '0',
                    'Expected a nonzero price')
            y = self.prices.get(token)
            if y is None:
                y = decode([token], 1)[0]
                if len(self.prices) < 4096:
                    self.prices[token] = y
            den = lcm(den, y.denominator)
            require(den.bit_length() <= 4096, 'Price denominator limit')
            if i not in self.encoded:
                self.encoded[i] = _encode(self.rows[i])
            entry = self.encoded[i]
            if entry is None:
                return tree43.priced(box, sparse, ray)
            scale, lo, row, hi = entry
            work += len(row)
            require(work <= 350000, 'Tree nonzero limit')
            rhs = lo if y.numerator > 0 else hi
            require(rhs is not None, 'Missing active row endpoint')
            weight = scale * y.denominator
            d = lcm(d, weight)
            if d.bit_length() > 1024:
                return tree43.priced(box, sparse, ray)
            active.append((row, rhs, y.numerator, weight))

        if ray:
            reduced = [0]*len(self.cost)
        else:
            factor = d // self.scale
            reduced = self.obj.copy() if factor == 1 else [factor*c for c in self.obj]
        total = 0
        for row, rhs, num, weight in active:
            # d*y*A = (d/(row_scale*price_den))*price_num*(row_scale*A).
            value = (d // weight)*num
            total += value*rhs
            for j, a in row:
                reduced[j] -= a*value

        lower, upper = box['lower'], box['upper']
        for j, r in enumerate(reduced):
            if r:
                v = lower[j] if r > 0 else upper[j]
                require(v is not None, 'Nonfinite bound')
                if v:
                    total += r*v.numerator if v.denominator == 1 else r*v
        if ray:
            require(total > 0, 'Invalid ray')
            return F(total, d)
        if self.step:
            # Cost lives on offset + step*Z. Round the residual before
            # adding the offset. This also works for negative objectives.
            k = -((-total*self.step.denominator) // (d*self.step.numerator))
            return self.offset + k*self.step
        return self.offset + F(total, d)
