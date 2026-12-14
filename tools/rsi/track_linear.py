"""Exact dual-simplex relaxation with integer row cuts, plus a box-bound verifier."""
from fractions import Fraction as F
from math import ceil, floor, gcd, lcm

from protocol import family
from registry import model_scope, rational, require
from track_sources import ROOT


def cases(cache):
    from corpus import corpus
    from public_benchmarks import mps_cases
    panel = []
    for split, rows in corpus(ROOT).items():
        for name, model in rows:
            if name not in ('production', 'transport', 'projects', 'facility', split + '-fractional'):
                continue
            panel.append(dict(name=name, family=family(model), model=model, split=split,
                              source='tools/rsi/corpus.py', sense=model['sense']))
        n = 9 if split == 'train' else 17
        # An integer row with gcd 2 and an odd RHS. Rounding it closes the LP gap.
        model = dict(name=f'odd-capacity-{n}', sense='max',
                     variables=[dict(name=f'b{j}', lower='0', upper='1', kind='binary') for j in range(n)],
                     objective=['1'] * n, constraints=[
                         dict(name='capacity', coefficients=['2'] * n, relation='le', rhs=str(n))])
        panel.append(dict(name=model['name'], family='integer-cut', split=split, model=model, sense='max',
                          source='tools/rsi/track_linear.py', reference=str(n // 2)))
    for split, name, model, ref in mps_cases(cache):
        panel.append(dict(name=name, split=split, family=family(model), model=model, sense=model['sense'],
                          source=ref['source'], source_sha256=ref['source_sha256'],
                          reference=ref['minimum'], tolerance=ref['tolerance']))
    return panel


def algorithm(model):
    return 'Dual simplex + integer row cuts' if family(model) == 'mixed_integer_linear' else 'Dual simplex'


def dot(a, b):
    return sum((x * y for x, y in zip(a, b, strict=True) if x and y), F(0))


def linear_data(model):
    sign = 1 if model['sense'] == 'min' else -1
    costs = [sign * F(c) for c in model['objective']]
    box = []
    integers = set()
    for j, v in enumerate(model['variables']):
        l, u = F(v['lower']), F(v['upper'])
        if v.get('kind', 'continuous') != 'continuous':
            integers.add(j)
            l, u = F(ceil(l)), F(floor(u))
        box.append((l, u))
    rows = []
    for r in model['constraints']:
        for s in {'le': [1], 'ge': [-1], 'eq': [1, -1]}[r['relation']]:
            a, b = [s * F(x) for x in r['coefficients']], s * F(r['rhs'])
            if integers and all(not x or j in integers for j, x in enumerate(a)) and any(a):
                # After clearing denominators, the LHS is an integer multiple of g.
                d = lcm(*(x.denominator for x in a))
                g = gcd(*(int(d * x) for x in a))
                b = F(g, d) * floor(b * d / g)
            rows.append((a, b))
    return sign, costs, box, integers, rows


def _update(row, pivot, factor):
    for j, value in pivot.items():
        entry = row.get(j, 0) - factor * value
        if entry:
            row[j] = entry
        else:
            row.pop(j, None)


def solve(model):
    """Use the objective-favoured box corner so all initial reduced costs are nonnegative."""
    require('kind' not in model, 'expected linear input')
    model_scope(model)
    _, cost, box, integers, rows = linear_data(model)
    if any(l > u for l, u in box):
        return None
    n, m = len(box), len(rows)
    origin = [l if c >= 0 else u for (l, u), c in zip(box, cost)]
    direction = [1 if c >= 0 else -1 for c in cost]
    reduced = {j: abs(c) for j, c in enumerate(cost) if c}
    tableau, rhs = [], []
    for a, b in rows:
        # Presolve tautologies by the maximum activity over the original box.
        if sum(x * (u if x >= 0 else l) for x, (l, u) in zip(a, box)) <= b:
            tableau.append({})
            rhs.append(F(0))
        else:
            tableau.append({j: direction[j] * x for j, x in enumerate(a) if x})
            rhs.append(b - dot(a, origin))
    for j, (l, u) in enumerate(box):
        tableau.append({j: F(1)})
        rhs.append(u - l)
    basic = list(range(n, n + len(rhs)))
    for i, row in enumerate(tableau):
        row[basic[i]] = F(1)
    for _ in range(2048):
        i = min((k for k, b in enumerate(rhs) if b < 0), key=basic.__getitem__, default=None)
        if i is None:
            z = dict(zip(basic, rhs))
            x = [v + direction[j] * z.get(j, 0) for j, v in enumerate(origin)]
            # For a fractional relaxation the caller may supply a separately
            # verified MIP incumbent. The bound itself never implies feasibility.
            point = None if any(x[j].denominator != 1 for j in integers) else list(map(str, x))
            return dict(point=point, dual=[str(reduced.get(n + k, 0)) for k in range(m)])
        row = tableau[i]
        _, j = min(((reduced.get(j, 0) / -a, j) for j, a in row.items() if a < 0),
                   default=(None, None))
        if j is None:
            # A negative basic value with a nonnegative row separates the
            # tightened box from the rows. Slack columns give the weights.
            return dict(farkas=[str(row.get(n + k, 0)) for k in range(m)])
        pivot = row[j]
        row = tableau[i] = {col: v / pivot for col, v in row.items()}
        rhs[i] /= pivot
        basic[i] = j
        for k, other in enumerate(tableau):
            if k != i and j in other:
                factor = other[j]
                rhs[k] -= factor * rhs[i]
                _update(other, row, factor)
        if j in reduced:
            _update(reduced, row, reduced[j])
    return None


def check_point(model, point):
    require(isinstance(point, list) and len(point) == len(model['variables']), 'wrong dimension')
    x = [F(rational(t)) for t in point]
    for v, t in zip(model['variables'], x):
        require(F(v['lower']) <= t <= F(v['upper']), 'box violation')
        require(v.get('kind', 'continuous') == 'continuous' or t.denominator == 1, 'fractional integer')
    for row in model['constraints']:
        a, b = dot(map(F, row['coefficients']), x), F(row['rhs'])
        require({'le': a <= b, 'ge': a >= b, 'eq': a == b}[row['relation']], 'row violation')
    return x


def verify(model, evidence):
    """For min c·x, min_box (c·x + y·(Ax−b)) is a lower bound for every y >= 0."""
    model_scope(model)
    require('kind' not in model and isinstance(evidence, dict), 'wrong evidence')
    sign, cost, box, _, rows = linear_data(model)
    require(all(l <= u for l, u in box), 'empty integer domain')
    infeasible = set(evidence) == {'farkas'}
    if infeasible:
        cost = [F(0)] * len(cost)
        weights = evidence['farkas']
    else:
        require(set(evidence) == {'point', 'dual'}, 'wrong evidence fields')
        value = dot(cost, check_point(model, evidence['point']))
        weights = evidence['dual']
    require(isinstance(weights, list) and len(weights) == len(rows), 'wrong dual size')
    constant = F(0)
    for token, (a, b) in zip(weights, rows):
        y = F(rational(token))
        require(y >= 0, 'negative multiplier')
        constant -= y * b
        cost = [c + y * t for c, t in zip(cost, a)]
    bound = constant + sum(min(c * l, c * u) for c, (l, u) in zip(cost, box))
    if infeasible:
        require(bound > 0, 'no strict separation')
        return dict(objective=None, bound=None, infeasible=True)
    require(bound <= value, 'contradictory bound')
    return dict(objective=str(sign * value), bound=str(sign * bound))

