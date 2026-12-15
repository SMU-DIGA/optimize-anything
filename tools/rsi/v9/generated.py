"""Explicitly bounded LPs. The parent alone builds and scores the instances."""
from fractions import Fraction
from random import Random

FAMILIES = ('sparse', 'dense')
SIZES = (16, 32, 64, 128, 256)
SEEDS = range(4901, 4907)


def _entry(col, row, value):
    return f'    {col:<8}  {row:<8}  {value:>12}'


def generate(family, n, seed):
    """A prescribed primal point, row prices and reduced costs define a known optimum.

    Half the variables are interior and determined by binding rows with a strictly
    diagonally dominant submatrix. The remainder are fixed or at active bounds.
    """
    rng = Random(f'{family}/{n}/{seed}')
    order = rng.sample(range(n), n)
    x, cost = [0] * n, [0] * n
    bounds = []
    for i, j in enumerate(order):
        col = f'X{j}'
        x[j] = rng.randint(-9, 15)
        lo, hi = x[j] - rng.randint(1, 9), x[j] + rng.randint(1, 12)
        if i < n//2:
            if family == 'dense' and i % 4 == 2:
                bounds.append(' FR BND       ' + col)
                continue
        elif i % 4 == 0:
            bounds.append(' FX ' + _entry('BND', col, x[j])[4:])
            cost[j] = rng.randint(-13, 17)
            continue
        elif i % 4 == 1:
            lo, cost[j] = x[j], rng.randint(1, 13)
        else:
            hi, cost[j] = x[j], -rng.randint(1, 17)
        bounds += [' LO ' + _entry('BND', col, lo)[4:], ' UP ' + _entry('BND', col, hi)[4:]]

    width = 4 if family == 'sparse' else n//2
    rows = []
    for i in range(n):
        active = i < n//2
        pivot = order[i]
        a = {j: rng.choice((-3, -2, -1, 1, 2, 3))
             for j in rng.sample([k for k in range(n) if k != pivot], width - 1)}
        a[pivot] = 4 * width
        sign = rng.choice((-1, 1))
        b = sum(v * x[j] for j, v in a.items())
        price = sign * rng.randint(1, 9) if active else 0
        for j, v in a.items():
            cost[j] += price * v
        rows.append(('G' if sign > 0 else 'L', a, b if active else b - sign * rng.randint(1, 19)))
    rng.shuffle(rows)
    lines = ['NAME          TEST', 'ROWS', ' N  COST']
    rhs, ranges = [], []
    columns = [[_entry(f'X{j}', 'COST', c)] for j, c in enumerate(cost)]
    for i, (sense, a, b) in enumerate(rows):
        row = f'R{i}'
        lines.append(f' {sense}  {row}')
        rhs.append(_entry('B', row, b))
        if family == 'dense' and i % 3 == 0:
            ranges.append(_entry('S', row, rng.randint(20, 40)))
        for j, value in a.items():
            columns[j].append(_entry(f'X{j}', row, value))
    lines.append('COLUMNS')
    for column in columns:
        lines.extend(column)
    lines += ['RHS', *rhs] + (['RANGES', *ranges] if ranges else []) + ['BOUNDS', *bounds, 'ENDATA', '']
    return '\n'.join(lines).encode('ascii'), Fraction(sum(xj * c for xj, c in zip(x, cost)))


def cases():
    for family in FAMILIES:
        for n in SIZES:
            for seed in SEEDS:
                raw, target = generate(family, n, seed)
                yield f'box-{family}-{n}-{seed}', family, n, raw, target
