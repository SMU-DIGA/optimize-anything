"""Out-of-sample signed equalities with a known exhaustive optimum."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory

if __package__:
    from .rsi_search_candidate import evaluate, row, variable
else:
    from rsi_search_candidate import evaluate, row, variable


def examples():
    rng = random.Random(170043)
    for i in range(36):
        n = 4 + i % 4
        m = 1 + (i // 4) % 3
        objective_sign = 1 if i % 2 == 0 else -1
        # Even coefficients force integral residuals of known parity.
        a = [[2 * rng.randint(-5, 7) for _ in range(n)] for _ in range(m)]
        witness = [rng.randrange(2) for _ in range(n)]
        b = [sum(c * x for c, x in zip(r, witness)) + (i // 12 if j == 0 else 0)
             for j, r in enumerate(a)]
        limit = 0 if i >= 24 else 100
        variables = [variable(j, 0, 1, 'binary') for j in range(n)]
        variables += [variable(n+j, 0, limit if j else min(limit, 2)) for j in range(m)]
        rows = []
        for j, r in enumerate(a):
            orientation = rng.choice([-1, 1])
            coeff = r + [int(k == j) for k in range(m)]
            rows.append(row(j, [orientation*c for c in coeff], 'eq', orientation*b[j]))
        model = dict(name=f'signed-{i}', sense='min' if objective_sign == 1 else 'max',
                     objective=['0']*n + [str(objective_sign)]*m,
                     variables=variables, constraints=rows)
        costs = []
        for point in product(range(2), repeat=n):
            residual = [rhs - sum(c*x for c, x in zip(r, point)) for r, rhs in zip(a, b)]
            if all(0 <= x <= int(variables[n+j]['upper']) for j, x in enumerate(residual)):
                costs.append(sum(residual))
        yield model, objective_sign * min(costs) if costs else None


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without -O to enable certificate checks')
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('baseline', 'candidate', 'checker'):
        parser.add_argument('--' + key, type=Path, required=True)
    args = parser.parse_args()
    counts = Counter()
    with TemporaryDirectory() as tmp:
        for model, optimum in examples():
            path = Path(tmp) / 'model.json'
            path.write_text(json.dumps(model))
            for binary in (args.baseline, args.candidate):
                evaluate(binary, 'bland', path, args.checker, model, optimum)
            counts['infeasible' if optimum is None else 'optimal'] += 1
    print('Exhaustive comparison and replay passed for both builds', dict(counts))
