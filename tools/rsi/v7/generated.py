"""V7 integer scaling panel. Only anonymous MPS bytes go to workers."""
from random import Random

FAMILIES = ('packing', 'cover', 'residual')
SIZES = (12, 16, 20, 24, 28)
SEEDS = range(3101, 3105)


def _entry(column, row, value):
    return f'    {column:<8}  {row:<8}  {value:>12}'


def _instance(family, n, seed):
    rng = Random(f'{family}-{n}-{seed}')
    rows = []
    if family == 'packing':
        cost = [-rng.randint(1, 99) for _ in range(n)]
        for _ in range(n//2):
            a = [rng.randint(1, 99) for _ in range(n)]
            rows.append(('L', a, 3 * sum(a) * rng.randint(25, 45) // 100))
    elif family == 'cover':
        cost = [1] * n
        for _ in range(n):
            selected = rng.sample(range(n), rng.randint(3, n//2+1))
            a = [int(j in selected) for j in range(n)]
            rows.append(('G', a, rng.randint(1, min(3, len(selected)-1))))
    elif family == 'residual':
        # Feasibility witness only. A cheaper selection may exist.
        cost = [0] * n + [1] * 4
        selected = rng.sample(range(n), n//2)
        slack = [0] * 4
        for _ in range(1 + (seed-SEEDS.start) % 2):
            slack[rng.randrange(4)] += 1
        for i in range(4):
            a = [rng.randint(1, 99) for _ in range(n)] + [int(i == k) for k in range(4)]
            rows.append(('E', a, sum(a[j] for j in selected) + slack[i]))
    else:
        raise ValueError('Unknown family')

    lines = ['NAME          TEST', 'ROWS', ' N  COST']
    lines.extend(f' {kind}  R{i}' for i, (kind, _, _) in enumerate(rows))
    lines.extend(['COLUMNS', "    MARK0000  'MARKER'                 'INTORG'"])
    for j, c in enumerate(cost):
        if j == n:
            lines.append("    MARK0001  'MARKER'                 'INTEND'")
        if c:
            lines.append(_entry(f'X{j}', 'COST', c))
        for i, (_, a, _) in enumerate(rows):
            if a[j]:
                lines.append(_entry(f'X{j}', f'R{i}', a[j]))
    if len(cost) == n:
        lines.append("    MARK0001  'MARKER'                 'INTEND'")
    lines.append('RHS')
    lines.extend(_entry('B', f'R{i}', b) for i, (_, _, b) in enumerate(rows))
    lines.append('BOUNDS')
    hi = 3 if family == 'packing' else 1
    lines.extend(' UP ' + _entry('BND', f'X{j}', hi)[4:] for j in range(n))
    return ('\n'.join([*lines, 'ENDATA', ''])).encode('ascii')


def cases():
    for family in FAMILIES:
        for n in SIZES:
            for seed in SEEDS:
                yield f'{family}-{n}-{seed}', _instance(family, n, seed)
