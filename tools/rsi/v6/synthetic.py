"""Fresh scaling inputs. Each LP has n rows, n variables and an exact optimum.

All rows before sign flips have nonnegative coefficients. Every column occurs
in a slack L row, so finite upper bounds follow from the input inequalities.
Half the columns are positive at optimum. On this support the binding rows
form a strictly diagonally dominant square matrix after row/column permutation.
Nonzero prices force all binding rows tight, and positive reduced costs force
all other columns to zero. Together these conditions give a unique optimum.
"""
from fractions import Fraction
from random import Random


SIZES = (16, 32, 64, 128, 256)
SEEDS = range(2401, 2407)
FAMILIES = ('sparse', 'dense')


def _entry(column, row, quarters):
    # Exact fixed-width decimal data, including right-hand sides and costs.
    value = str(quarters // 4) if quarters % 4 == 0 else str(quarters / 4)
    return f'    {column:<8}  {row:<8}  {value:>12}'


def _instance(family, n, seed):
    rng = Random(f'{family}-{n}-{seed}')
    width = 4 if family == 'sparse' else n // 2
    half = n // 2
    order = rng.sample(range(n), n)
    support = order[:half]
    x = [0] * n
    for j in support:
        x[j] = rng.randint(1, 31)
    # x, y, c and b are represented in quarter units. A is integral.
    cost = [0 if xj else rng.randint(1, 29) for xj in x]
    rows = []
    cover = rng.sample(range(n), n)
    for i in range(n):
        binding = i < half
        sign = 1 if i % 2 == 0 else -1
        if binding:
            pivot = support[i]
            forced = [pivot]
        else:
            # Every other slack row stays L. Those rows cover every column.
            start = 2 * (i - half)
            forced = cover[start:start+4] if sign == 1 else [rng.choice(support)]
        available = [j for j in range(n) if j not in forced]
        chosen = forced + rng.sample(available, width - len(forced))
        a = {j: sign * rng.randint(1, 4) for j in chosen}
        if binding:
            a[pivot] = sign * 8 * width
        slack = 0 if binding else rng.randint(1, 37)
        b = sum(v * x[j] for j, v in a.items()) + sign * slack
        price = -sign * rng.randint(1, 17) if binding else 0
        for j, v in a.items():
            cost[j] += v * price
        rows.append(('L' if sign == 1 else 'G', a, b, price))
    rng.shuffle(rows)
    lines = ['NAME          TEST', 'ROWS', ' N  COST']
    columns = [[_entry(f'X{j}', 'COST', cost[j])] for j in range(n)]
    rhs, dual = [], {}
    for i, (kind, a, b, price) in enumerate(rows):
        row = f'R{i}'
        lines.append(f' {kind}  {row}')
        for j, v in a.items():
            columns[j].append(_entry(f'X{j}', row, 4 * v))
        rhs.append(_entry('B', row, b))
        dual[row] = str(Fraction(price, 4))
    lines.append('COLUMNS')
    for column in columns:
        lines.extend(column)
    lines.extend(['RHS', *rhs, 'ENDATA', ''])
    objective = Fraction(sum(c * q for c, q in zip(cost, x)), 16)
    point = {f'X{j}': str(Fraction(v, 4)) for j, v in enumerate(x)}
    return '\n'.join(lines).encode('ascii'), dict(point=point, dual=dual, objective=str(objective))


def cases():
    """Yield (name, dimension, MPS bytes, optimum). Keep witnesses out of the MPS."""
    for family in FAMILIES:
        for n in SIZES:
            for seed in SEEDS:
                raw, proof = _instance(family, n, seed)
                yield f'{family}-{n}-{seed}', n, raw, Fraction(proof['objective'])
