"""Deterministic feasible models for the public oa CLI. No reference to RSI splits."""
import random

LINEAR = (4, 8, 12, 16, 24, 32, 40, 48, 56, 64)
DISCRETE = (4, 6, 8, 10, 12, 16, 20, 24, 32, 48, 64)
GRIDS = {
    'pairs': LINEAR, 'sparse': LINEAR, 'dense': LINEAR,
    'rows': (4, 8, 16, 32, 48, 64, 96, 128),
    'binary': DISCRETE, 'mixed': DISCRETE, 'knapsack': DISCRETE,
    'assignment': tuple(range(2, 9)), 'tsp': tuple(range(2, 8)),
    'qp': tuple(range(1, 9)), 'quartic': tuple(range(1, 9)),
    'parity': tuple(range(4, 13)),
}


def dimensions(family, size):
    """Decision variables and explicit constraints after template expansion."""
    n = size
    if family == 'assignment':
        return n*n, 2*n
    if family == 'tsp':
        return n*n-1, 2*n + (n-1)*(n-2)
    if family == 'rows':
        return 32, size
    return n, {'pairs': 2*n, 'sparse': 2*n, 'dense': 2*n, 'binary': 3, 'mixed': 3,
               'parity': 1, 'knapsack': 1, 'qp': 1, 'quartic': 0}[family]


def model(family, size, seed):
    n, m = dimensions(family, size)
    # Identical coefficients across binary/mixed pairs; only the domain changes.
    group = {'binary': 'packing', 'mixed': 'packing', 'rows': 'dense'}.get(family, family)
    rng = random.Random(f'oa-scaling-v1/{group}/{n}/{seed}')
    name = f'{family}-{size}-{seed}'
    if family in ('knapsack', 'assignment', 'tsp'):
        data = {'name': name, 'type': family}
        if family == 'knapsack':
            items = [dict(name=f'p{i}', weight=str(rng.randint(1, 50)),
                          value=str(rng.randint(1, 100))) for i in range(n)]
            data.update(items=items, capacity=str(sum(int(it['weight']) for it in items)//2))
        elif family == 'assignment':
            data.update(workers=[f'w{i}' for i in range(size)], jobs=[f'j{i}' for i in range(size)],
                        costs=[[str(rng.randint(1, 100)) for _ in range(size)] for _ in range(size)])
        else:
            data.update(type='traveling_salesperson', cities=[f'c{i}' for i in range(size)],
                        distances=[['0' if i == j else str(rng.randint(1, 100))
                                    for j in range(size)] for i in range(size)])
        return {'kind': 'combinatorial', 'model': data}

    variables = [dict(name=f'x{i}', kind='continuous', lower='0', upper='1') for i in range(n)]
    rows = []
    problem = dict(name=name, sense='max', variables=variables, objective=[], constraints=rows)

    def add(coefficients, rhs):
        rows.append(dict(name=f'r{len(rows)}', coefficients=list(map(str, coefficients)),
                         relation='le', rhs=str(rhs)))

    if family == 'quartic':
        # Independent double wells, known optimum = -sum(weights)/(10*n), at |x_i|=1.
        problem['sense'] = 'min'
        for i, var in enumerate(variables):
            var.update(lower='-2', upper='2')
            w = rng.randint(5, 10)
            for power, factor in [(4, w), (2, -2*w)]:
                powers = [0]*n
                powers[i] = power
                problem['objective'].append(dict(coefficient=f'{factor}/{10*n}', powers=powers))
        return dict(kind='polynomial', model=problem)
    if family == 'qp':
        # Project a nonuniform target onto a tight budget with box bounds.
        problem.update(sense='min', objective=[str(-rng.randint(1, 12)) for _ in range(n)])
        add([1]*n, f'{n}/3')
        q = [['8' if i == j else '0' for j in range(n)] for i in range(n)]
        return dict(kind='quadratic', model=dict(linear=problem, quadratic=q))

    if family in ('binary', 'mixed', 'parity'):
        for i, variable in enumerate(variables):
            if family != 'mixed' or i % 2 == 0:
                variable['kind'] = 'binary'
    if family == 'parity':
        problem['objective'] = ['1']*n
        add([2]*n, 2*(n//2)+1)
        return problem

    problem['objective'] = [str(rng.randint(1, 100)) for _ in range(n)]
    for i in range(m):
        if family == 'pairs':
            coeff = [0]*n
            coeff[i % n] = coeff[(i + rng.randrange(1, n)) % n] = 1
            add(coeff, 1)
            continue
        if family == 'sparse':
            columns = [i % n] + rng.sample([j for j in range(n) if j != i % n], 3)
        else:
            columns = range(n)
        coeff = [0]*n
        for j in columns:
            coeff[j] = rng.randint(1, 9)
        add(coeff, sum(coeff)//2)
    return problem
