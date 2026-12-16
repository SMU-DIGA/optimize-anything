"""Replay residual cover cuts on nonnegative mixed models, using only rationals.

The certificate describes operations on original rows. It supplies neither cut
coefficients nor a claimed objective. Numerical separation lives in separate42.
"""
from collections import defaultdict
from fractions import Fraction as F

from milp import check17
from milp.verify import decode, require


def mir(terms, demand, delta):
    """Round sum(a[j]*y[j]) + s >= demand, y nonnegative integral, s >= 0."""
    require(delta > 0, 'Nonpositive divisor')
    k, r = divmod(F(demand), delta)
    require(r > 0, 'Exact multiple has no residual')
    rounded = {}
    for j, a in terms.items():
        q, t = divmod(F(a), delta)
        value = q*r + min(t, r)
        if value:
            rounded[j] = value
    return rounded, (k+1)*r


def _ids(tokens, size, *, signed=False):
    require(type(tokens) is list and len(tokens) <= size, 'Invalid index list')
    values = []
    for t in tokens:
        require(type(t) is str and 1 <= len(t) <= 6 and t == str(int(t)), 'Invalid index')
        j = int(t)
        require(0 < abs(j) <= size if signed else 0 <= j < size, 'Out of range')
        values.append(j)
    require(values == sorted(set(values)), 'Repeated or unordered index')
    return values


class Basis:
    """For each x derive a fixed cap and one variable bound x <= M*y.

    A nonnegative sum bounded by B supplies individual upper bounds. A sum
    bounded by M*y gives each summand a gate. If y is positive and integral
    then y >= 1, so a fixed cap can tighten M even when y has a wide domain.
    """
    def __init__(self, p):
        self.p = p
        self.n = len(p['cost'])
        require(self.n <= 1024 and len(p['rows']) <= 2048 and
                all(v is not None and v >= 0 for v in p['lower']) and
                sum(len(row) for _, row, _ in p['rows']) <= 24000, 'Cover model limit')
        cap = p['upper'].copy()
        links = {}
        for lo, row, hi in p['rows']:
            for sign, rhs in ((1, hi), (-1, lo)):
                if rhs is None or sign*rhs < 0:
                    continue
                neg = [j for j, a in row.items() if sign*a < 0]
                if not neg:
                    for j, a in row.items():
                        v = F(rhs, a)
                        if cap[j] is None or cap[j] > v:
                            cap[j] = v
                elif len(neg) == 1 and rhs == 0 and p['integer'][neg[0]]:
                    y = neg[0]
                    for j, a in row.items():
                        if j != y:
                            candidate = (F(-row[y], a), y)
                            if j not in links or candidate < links[j]:
                                links[j] = candidate
        self.cap = {}
        for j, v in enumerate(cap):
            if v is not None:
                require(v >= 0, 'Negative upper bound')
                self.cap[j] = F(v // 1) if p['integer'][j] else F(v)
        self.link = {j: (min(m, self.cap.get(j, m)), y) for j, (m, y) in links.items()}

    def aggregate(self, ids):
        row, d = defaultdict(int), 0
        for i in ids:
            lo, terms, hi = self.p['rows'][abs(i)-1]
            sign, rhs = (1, lo) if i > 0 else (-1, hi)
            require(rhs is not None, 'Missing source side')
            d += sign*rhs
            for j, a in terms.items():
                row[j] += sign*a
        return {j:a for j,a in row.items() if a}, d

    def project(self, row, d, linked, fixed):
        """Return integer terms, residual demand, linear slack and slack offset."""
        terms, slack, offset = defaultdict(int), defaultdict(int), 0
        for j, a in row.items():
            if j in linked:
                m, y = self.link[j]
                terms[y] += a*m
                if a < 0:
                    # a*x = a*M*y + (-a)*(M*y-x).
                    slack[y] -= a*m
                    slack[j] += a
            elif j in fixed:
                amount = a*self.cap[j]
                d -= amount
                if a < 0:
                    slack[j] += a
                    offset -= amount
            elif self.p['integer'][j]:
                terms[j] += a
            elif a > 0:
                slack[j] += a
            # A negative unassigned continuous term can be dropped.
        return {j:a for j,a in terms.items() if a}, d, dict(slack), offset

    def derive(self, spec):
        require(type(spec) is list and len(spec) in (1, 5), 'Malformed cover cut')
        if len(spec) == 1:
            j, = _ids(spec, self.n)
            require(j in self.link, 'Missing gate')
            m, y = self.link[j]
            return F(0), {j: F(-1), y: m}, None
        ids, links, caps, flips, divisor = spec
        require(type(ids) is list and 1 <= len(ids) <= 8, 'Invalid aggregation')
        row, d = self.aggregate(_ids(ids, len(self.p['rows']), signed=True))
        linked, fixed, reflected = (set(_ids(lst, self.n)) for lst in (links, caps, flips))
        require(linked <= row.keys() and fixed <= row.keys() and linked.isdisjoint(fixed)
                and linked <= self.link.keys() and fixed <= self.cap.keys(), 'Invalid projection')
        terms, d, slack, offset = self.project(row, d, linked, fixed)
        require(reflected <= terms.keys() and reflected <= self.cap.keys(), 'Unbounded complement')
        for j in reflected:
            d -= terms[j]*self.cap[j]
            terms[j] = -terms[j]
        require(type(divisor) is str and len(divisor) <= 64, 'Oversized divisor')
        delta, = decode([divisor], 1)
        rounded, rhs = mir(terms, d, delta)
        rhs -= offset
        for j, a in rounded.items():
            if j in reflected:
                rhs -= a*self.cap[j]
                a = -a
            slack[j] = slack.get(j, 0) + a
        return rhs, {j:a for j,a in slack.items() if a}, None


def verify(p, cert):
    split = {'column', 'floor', 'left', 'right'}
    require(type(cert) is dict and cert.get('kind') == 'residual_cover' and 'rows' in cert and
            set(cert) - {'kind', 'rows'} in ({'prices'}, split), 'Invalid cover fields')
    specs = cert['rows']
    require(type(specs) is list and 0 < len(specs) <= 512, 'Invalid cover size')
    basis = Basis(p)
    rows = p['rows'].copy()
    work = 0
    for spec in specs:
        if type(spec) is list and len(spec) == 5:
            require(type(spec[0]) is list and len(spec[0]) <= 8, 'Too many sources')
            for i in _ids(spec[0], len(p['rows']), signed=True):
                work += len(p['rows'][abs(i)-1][1])
            require(work <= 32000, 'Aggregation work limit')
        rows.append(basis.derive(spec))
    prices = {k:v for k,v in cert.items() if k not in ('kind', 'rows')}
    for key in (('prices',) if 'prices' in prices else ('left', 'right')):
        tokens = prices[key]
        require(type(tokens) is list and len(tokens) == len(rows)
                and all(type(t) is str and len(t) <= 96 for t in tokens), 'Invalid price vector')
    # check17 checks both children on the same extended model. Every
    # additional row has no upper side, so negative prices are rejected.
    return check17.verify(dict(p, rows=rows), prices)
