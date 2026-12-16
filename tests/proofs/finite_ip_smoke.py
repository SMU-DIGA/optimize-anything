#!/usr/bin/env python3
"""Exercise the decoded Lean implementation against an independent Cartesian product."""
import itertools
import json
from pathlib import Path
import random
import subprocess

PROOFS = Path(__file__).resolve().parents[2] / 'proofs'
COMMAND = ['lake', 'env', 'lean', '--run', 'RunFiniteIP.lean']


def models():
    yield {'domains': [], 'objective': [], 'rows': []}
    yield {'domains': [], 'objective': [], 'rows': [{'coeff': [], 'rhs': -1}]}
    yield {'domains': [[1], []], 'objective': [0, 1], 'rows': [], 'hint': [1, 0]}
    yield {'domains': [[0, 1]] * 2, 'objective': [-3, -5],
           'rows': [{'coeff': [1, 1], 'rhs': 1}], 'hint': [1, 1]}
    yield {'domains': [[-10**30, 0, 10**30]], 'objective': [10**30], 'rows': [],
           'hint': [-10**40]}
    yield {'domains': [[1, 1, 2], [-2, -1]], 'objective': [0, 0], 'rows': [], 'hint': [2, -1]}
    rng = random.Random(1483)
    for _ in range(250):
        n = rng.randrange(7)
        domains = [rng.choices(range(-4, 5), k=rng.randrange(1, 5)) for _ in range(n)]
        objective = rng.choices(range(-6, 7), k=n)
        rows = [{'coeff': rng.choices(range(-5, 6), k=n), 'rhs': rng.randrange(-15, 16)}
                for _ in range(rng.randrange(7))]
        hint = rng.choice([None, [], [rng.choice(d) for d in domains], [99] * n])
        yield dict(domains=domains, objective=objective, rows=rows, hint=hint)


def check(model, output):
    def dot(a, x):
        return sum(v * w for v, w in zip(a, x))

    values = {x: dot(model['objective'], x) for x in itertools.product(*model['domains'])
              if all(dot(row['coeff'], x) <= row['rhs'] for row in model['rows'])}
    if values:
        assert output['status'] == 'optimal', (model, output)
        assert values[tuple(output['x'])] == output['value'] == min(values.values()), (model, output)
    else:
        assert output == {'status': 'infeasible'}, (model, output)


def main():
    cases = list(models())
    lines = ''.join(json.dumps(m) + '\n' for m in cases)
    result = subprocess.run(COMMAND, cwd=PROOFS, check=True, input=lines, text=True,
                            stdout=subprocess.PIPE, timeout=90)
    outputs = result.stdout.splitlines()
    assert len(outputs) == len(cases)
    for model, line in zip(cases, outputs):
        check(model, json.loads(line))
    for extra in ({'objective': [2]}, {'rows': [{'coeff': [], 'rhs': 0}]}, {'sense': 'max'}):
        bad = dict(cases[3], **extra)
        result = subprocess.run(COMMAND, cwd=PROOFS, input=json.dumps(bad) + '\n',
                                text=True, capture_output=True, timeout=30)
        assert result.returncode != 0 and not result.stdout and result.stderr, (bad, result)
    print(f'PASS: {len(cases)} finite models agree with enumeration, 3 malformed inputs rejected')


if __name__ == '__main__':
    main()
