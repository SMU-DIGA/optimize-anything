"""Exact replay of a finite branch-and-cut certificate on the original model.

Only globally valid cuts are shared. A split changes one integer bound on
each side. An open leaf needs a local or inherited price witness, even if
search was interrupted. A ray can eliminate only the box where it checks.
"""
from math import lcm

from advance import cover42, cuts
from milp.verify import bound, decode, require


def extend(p, specs):
    """Reconstruct every global inequality before applying any local bounds."""
    require(len(p['cost']) <= 1024 and len(p['rows']) <= 2048
            and sum(len(row) for _, row, _ in p['rows']) <= 24000, 'Tree model limit')
    require(type(specs) is list and len(specs) <= 256, 'Invalid global cut list')
    rows = p['rows'].copy()
    if specs:
        basis = cover42.Basis(p)
        work = 0
        for spec in specs:
            if type(spec) is list and len(spec) == 5:
                require(type(spec[0]) is list and len(spec[0]) <= 8, 'Too many cut sources')
                for i in cover42._ids(spec[0], len(p['rows']), signed=True):
                    work += len(p['rows'][abs(i)-1][1])
                require(work <= 32000, 'Tree cut aggregation limit')
            rows.append(basis.derive(spec))
    return dict(p, rows=rows)


def _integer(s):
    require(type(s) is str and 1 <= len(s) <= 79 and str(int(s)) == s,
            'Invalid tree integer')
    return int(s)


class _Replay:
    def __init__(self):
        self.nodes = 255
        self.terms = 48000
        self.nonzeros = 350000

    def priced(self, p, sparse, ray):
        rows = p['rows']
        require(type(sparse) is list and len(sparse) <= min(len(rows), self.terms),
                'Invalid or excessive price count')
        self.terms -= len(sparse)
        active, tokens = [], []
        last = -1
        for pair in sparse:
            require(type(pair) is list and len(pair) == 2, 'Invalid price entry')
            i = _integer(pair[0])
            require(last < i < len(rows), 'Repeated, unordered or missing row')
            last = i
            self.nonzeros -= len(rows[i][1])
            require(self.nonzeros >= 0, 'Tree nonzero limit')
            require(type(pair[1]) is str and len(pair[1]) <= 96 and pair[1] != '0',
                    'Expected a nonzero price')
            active.append(rows[i])
            tokens.append(pair[1])
        prices = decode(tokens, len(active))
        # Unrelated prime denominators can otherwise multiply the bit work
        # of every term in a sparse dot product.
        scale = 1
        for v in prices:
            scale = lcm(scale, v.denominator)
            require(scale.bit_length() <= 4096, 'Price denominator limit')
        model = dict(p, rows=active)
        if ray:
            # A strictly positive certified lower bound for the identically
            # zero objective contradicts feasibility. No lattice rounding
            # applies because the entire cost vector is zero.
            model.update(cost=[0]*len(p['cost']), offset=0)
        value = bound(model, prices)
        require(value is not None and (not ray or value > 0), 'Nonfinite bound or invalid ray')
        return value

    def visit(self, p, node, inherited, depth):
        self.nodes -= 1
        require(depth <= 24 and self.nodes >= 0 and type(node) is dict, 'Invalid or excessive tree')
        if 'ray' in node:
            require(set(node) == {'ray'}, 'A refutation must be a leaf')
            self.priced(p, node['ray'], True)
            return None
        require(node.keys() <= {'price', 'split'}, 'Unexpected tree fields')
        best = inherited
        if 'price' in node:
            value = self.priced(p, node['price'], False)
            best = value if best is None else max(best, value)
        if 'split' not in node:
            require(best is not None, 'Uncovered tree leaf')
            return best
        split = node['split']
        require(type(split) is list and len(split) == 4, 'Expected both sides of a split')
        j, k, left, right = split
        a, b = cuts.children(p, _integer(j), _integer(k))
        x = self.visit(a, left, best, depth+1)
        y = self.visit(b, right, best, depth+1)
        # Integer coverage makes the weaker finite child bound global.
        # Refuting both children refutes the parent, even if it had a price.
        if x is None or y is None:
            return y if x is None else x
        return min(x, y)


def priced(p, sparse, ray=False):
    """Price a single box. A valid ray returns its strict contradiction margin."""
    return _Replay().priced(p, sparse, ray)


def verify(p, cert):
    """Return an exact lower bound, or None iff all leaves proved infeasible.

    Incomplete, malformed and over-budget certificates raise ValueError.
    """
    require(type(cert) is dict and cert.get('kind') == 'branch_cut'
            and set(cert) == {'kind', 'rows', 'root'}, 'Invalid tree certificate')
    return _Replay().visit(extend(p, cert['rows']), cert['root'], None, 0)
