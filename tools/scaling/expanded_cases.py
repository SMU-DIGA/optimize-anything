"""Fixed LP workload for the 2 s comparison. Yield every case, without probing a solver.

The final field is a mathematical answer, independent of a binary's input limits.
None means a random packing instance for a numerical reference, not a missing run.
"""
from fractions import Fraction
from math import isqrt
import random

if __package__:
    from .cases import model as packing
else:
    from cases import model as packing


def _model(family, size, seed, sense='max', lower='0', upper='1'):
    variables = [dict(name=f'x{i}', kind='continuous', lower=lower, upper=upper)
                 for i in range(size)]
    return dict(name=f'{family}-{size}-{seed}', sense=sense, variables=variables,
                objective=['0'] * size, constraints=[])


def _row(lp, terms, relation, rhs):
    values = ['0'] * len(lp['variables'])
    for i, value in terms:
        values[i] = str(value)
    rows = lp['constraints']
    rows.append(dict(name=f'r{len(rows)}', coefficients=values, relation=relation, rhs=str(rhs)))


def _path(n, seed):
    rng = random.Random(f'expanded/path/{n}/{seed}')
    lp = _model('path', n, seed)
    # The edge matrix of a bipartite graph is totally unimodular. With integral
    # bounds the LP optimum equals the maximum weight independent set on a path.
    prev = best = 0
    for i in range(n):
        weight = rng.randint(1, 100)
        lp['objective'][i] = str(weight)
        if i:
            _row(lp, [(i - 1, 1), (i, 1)], 'le', 1)
        prev, best = best, max(best, prev + weight)
    return lp, str(best)


def _blocks(n, seed):
    rng = random.Random(f'expanded/blocks/{n}/{seed}')
    lp = _model('blocks', n, seed, lower='-1')
    columns = list(range(n))
    rng.shuffle(columns)
    costs = [0] * n
    value = Fraction(0)
    # Each shuffled 8-column component has a strictly diagonally dominant
    # matrix. Pick an interior point and make all rows tight there. The signed
    # sum of the inequalities bounds the objective from above at that point.
    for start in range(0, n, 8):
        block = columns[start:start + 8]
        point = {j: Fraction(rng.randint(-4, 4), 5) for j in block}
        for i, j in enumerate(block):
            terms = [(j, 4), (block[i - 1], rng.choice((-1, 1))),
                     (block[(i + 1) % 8], rng.choice((-1, 1)))]
            rhs = sum(a * point[k] for k, a in terms)
            multiplier = rng.randint(1, 5) * (-1 if i % 2 else 1)
            _row(lp, terms, 'ge' if multiplier < 0 else 'le', rhs)
            for k, a in terms:
                costs[k] += a * multiplier
            value += rhs * multiplier
    lp['objective'] = list(map(str, costs))
    return lp, str(value)


def _transport(n, seed, unbalanced):
    # Same costs and capacities for the paired cases. Each destination gets
    # two units, one from each of two consecutive sources in a shuffled cycle.
    rng = random.Random(f'expanded/transport/{n}/{seed}')
    family = 'unbalanced' if unbalanced else 'transport'
    lp = _model(family, n, seed, sense='min', upper='2')
    m = isqrt(n)
    while n % m:
        m -= 1
    k = n // m
    supply = 2 * k // m
    sources = list(range(m))
    destinations = list(range(k))
    rng.shuffle(sources)
    rng.shuffle(destinations)
    used = {(sources[(j + d) % m], dest)
            for j, dest in enumerate(destinations) for d in (0, 1)}
    # Costs dominate the sum of source and destination potentials, with
    # equality on the shipment above. Summing all equalities detects imbalance.
    u = [rng.randint(1, 20) for _ in sources]
    v = [rng.randint(1, 20) for _ in destinations]
    for i in range(m):
        _row(lp, ((i * k + j, 1) for j in range(k)), 'eq', supply)
        for j in range(k):
            penalty = 0 if (i, j) in used else rng.randint(1, 30)
            lp['objective'][i * k + j] = str(u[i] + v[j] + penalty)
    for j in range(k):
        _row(lp, ((i * k + j, 1) for i in range(m)), 'eq', 2 + int(unbalanced and j == k - 1))
    return lp, 'infeasible' if unbalanced else str(supply * sum(u) + 2 * sum(v))


def _boundary(n, rows, seed):
    rng = random.Random(f'expanded/boundary/{n}/{rows}/{seed}')
    lp = _model('boundary', n, seed)
    lp['objective'] = ['1'] * n
    # x = 1/2 meets every row. The first row is a matching objective bound.
    for i in range(rows):
        weights = [rng.randint(1, 9) for _ in range(n)] if i else [1] * n
        _row(lp, enumerate(weights), 'le', Fraction(sum(weights), 2))
    return lp, str(Fraction(n, 2))


def cases(seed=0):
    """Yield (family, variables, seed, model, expected) in a fixed order."""
    for n in (16, 64, 128, 256, 512, 1024):
        yield 'path', n, seed, *_path(n, seed)
        yield 'blocks', n, seed, *_blocks(n, seed)
        yield 'transport', n, seed, *_transport(n, seed, False)
        yield 'unbalanced', n, seed, *_transport(n, seed, True)
    # Reuse the original generator and seed, including its difficult cases.
    for n in (16, 32, 64, 128, 256, 512):
        for family in ('sparse', 'dense'):
            yield family, n, seed, packing(family, n, seed), None
    for n, rows in ((64, 129), (1025, 1), (16, 2049)):
        yield 'boundary', n, seed, *_boundary(n, rows, seed)
