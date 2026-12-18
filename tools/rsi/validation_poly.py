#!/usr/bin/env python3
"""Paired out-of-sample checks on small continuous nonconvex problems.

Four constructions, seven dimensions and six seeds, with a separate exact
oracle for every problem. The oracle is never passed to a search process.
"""
import argparse
from collections import defaultdict
import csv
from fractions import Fraction as F
from itertools import product
import io
import json
import os
from math import prod
from pathlib import Path
from random import Random

from registry import model_scope, require
import run
import track_control
import track_nonconvex
from track_policy import compare
import tracks

FAMILIES = ('multiaffine', 'shifted-wells', 'coupled-wells', 'ellipsoid')
PUBLISHED = tracks.ROOT / 'docs/rsi-validation'
PANEL = '09a5f8047f5c1ec071afb5810ac76d5b75eb8cd899fe4266622dac3c5d413c18'
# Reviewed changes since the original panel: the agent scorecard CLI in
# run.py and the published inventory check in tracks.audit. Same trial code.
FROZEN = 'ec1f22b417edd135c6899008f2b8a7275fe3fe062199d7d0a05ea0c05a19c036'
PUBLISHED_EVIDENCE = '44f8eae5375216d718db66649e64a425ca108a8009ee9c117c8129c807985a74'
FIELDS = ('name', 'family', 'dimension', 'seed', 'sense', 'reference')
METRICS = ('status', 'objective', 'bound')


def generate(family, n, seed):
    """Return the expanded model and a known optimum from its construction."""
    require(family in FAMILIES and 2 <= n <= 8, 'unknown panel cell')
    rng = Random(seed)
    zero = (0,) * n
    variables = [dict(name=f'x{i}', lower='-2', upper='2', kind='continuous') for i in range(n)]
    objective, constraint = defaultdict(F), defaultdict(F)
    rows = []

    def times(left, right):
        terms = defaultdict(F)
        for p, a in left.items():
            for q, b in right.items():
                terms[tuple(i+j for i, j in zip(p, q))] += a*b
        return terms

    def add(target, weight, polynomial):
        for p, c in polynomial.items():
            target[p] += weight*c

    def square(p):
        return times(p, p)

    # Constants here are part of the generated models. No hidden shift is
    # used when interpreting a checked objective or comparing it to a bound.
    def terms(p):
        return [dict(coefficient=str(c), powers=list(k)) for k, c in sorted(p.items()) if c]

    def value(p, x):
        return sum(c*prod(t**k for t, k in zip(x, powers)) for powers, c in p.items())

    x = [{zero[:i] + (1,) + zero[i+1:]: 1} for i in range(n)]
    sense = 'min'
    if family == 'multiaffine':
        # Holding the remaining variables fixed gives an affine function.
        # Moving each coordinate to a no-worse endpoint reaches a vertex.
        for i in range(n):
            add(objective, rng.randint(-4, 4), x[i])
            for j in range(i):
                add(objective, rng.choice((-1, 1))*rng.randint(1, 9), times(x[i], x[j]))
        reference, witness = min((value(objective, v), v) for v in product((-2, 2), repeat=n))
    else:
        centers = [F(rng.choice((-3, -2, -1, 1, 2, 3)), 4) for _ in x]
        z = [dict(v) for v in x]
        for v, c in zip(z, centers):
            v[zero] = -c
        witness = [c+1 for c in centers]
        if family == 'ellipsoid':
            # 2 z_i z_j <= z_i^2 + z_j^2. The budget is tight at z_i = 1.
            sense = 'max'
            reference = 0
            for i in range(1, n):
                w = rng.randint(1, 9)
                add(objective, w, times(z[i-1], z[i]))
                add(constraint, w, square(z[i-1]))
                add(constraint, w, square(z[i]))
                reference += w
            rows.append(dict(name='resource', polynomial=terms(constraint),
                             relation='le', rhs=str(2*reference)))
            require(value(constraint, witness) == 2*reference, 'incorrect ellipsoid')
        else:
            # Sum of positive-weighted squares, all zero at z_i = 1.
            # At the center the quartics have negative curvature.
            reference = 0
            for i in range(n):
                residual = square(z[i])
                residual[zero] -= 1
                add(objective, rng.randint(1, 9), square(residual))
                if i and family == 'coupled-wells':
                    residual = times(z[i-1], z[i])
                    residual[zero] -= 1
                    add(objective, rng.randint(1, 9), square(residual))
    require(all(-2 <= a <= 2 for a in witness) and value(objective, witness) == reference,
            'oracle witness is wrong')
    body = dict(name='anonymous', variables=variables, objective=terms(objective),
                constraints=rows, sense=sense)
    model = dict(kind='polynomial', model=body)
    return dict(name=f'{family}-{n}-{seed}', family=family, dimension=n, seed=seed,
                sense=sense, reference=str(reference), route='nonconvex', track='nonconvex',
                model=model, model_sha256=run.manifest_digest(model))


def panel():
    cases = [generate(f, n, 800000 + 10000*i + 100*n + s)
             for n in range(2, 9) for i, f in enumerate(FAMILIES) for s in range(6)]
    hashes = {model_scope(c['model'])[1] for c in cases}
    require(len(hashes) == len(cases) == 168, 'missing or duplicate test model')
    previous = [item['model'] for item in track_nonconvex.cases() + list(tracks.track_sources.nonlinear_cases())]
    previous.extend(m for group in run.corpus(tracks.ROOT).values()
                    for _, m in group if m.get('kind') == 'polynomial')
    require(len(previous) == 29 and hashes.isdisjoint(model_scope(m)[1] for m in previous),
            'overlap with prior five-track panel')
    require(run.manifest_digest(cases) == PANEL, 'changed nonconvex validation panel')
    return cases


def frozen():
    names = ('track_nonconvex', 'sos_propose', 'track_policy', 'tracks', 'registry',
             'run', 'track_control')
    files = {f'tools/rsi/{name}.py': run.digest(Path(__file__).with_name(f'{name}.py'))
             for name in names}
    require(run.manifest_digest(files) == FROZEN and tracks.TIMEOUT == 10,
            'changed search, checker or comparison policy')


def measure(cases, build):
    """Use the frozen pair with a common cold-start deadline, not a speed score."""
    _, _, protected = track_control._build(build)
    records = []
    for i, case in enumerate(cases):
        row = dict(name=case['name'])
        for method in (('v4', 'specialist') if i % 2 == 0 else ('specialist', 'v4')):
            result, _, proof = tracks.trial(case, method, build)
            row[method] = result
            if method == 'specialist':
                row['proof'] = proof
        records.append(row)
        if (i+1) % 12 == 0:
            print(f'Checked {i+1}/{len(cases)} model pairs', flush=True)
    run.assert_unchanged(protected)
    return records


def derive(case, record):
    """Regenerate claims from the specialist witness and compare to the oracle."""
    require(set(record) == {'name', 'v4', 'specialist', 'proof'} and case['name'] == record['name'],
            'mismatched model or missing result')
    base, candidate = record['v4'], record['specialist']
    for result in (base, candidate):
        require(set(result) == set(METRICS) and result['status'] in
                ('point', 'bounded', 'exact', 'no_point', 'timeout'), 'invalid result')
    if record['proof'] is None:
        require(candidate['status'] in ('no_point', 'timeout'), 'missing witness')
    else:
        checked = track_nonconvex.verify(case['model'], record['proof'])
        require(tracks.outcome(**checked) == candidate, 'witness and claim differ')
    # Existing comparison policy checks both primal and bound against the
    # reference exactly, rejects any proof or primal regression, and retains
    # timeouts and misses. Equal objectives alone do not prove optimality.
    comparison = compare(dict(case, baseline=base, candidate=candidate))
    return [*(case[k] for k in FIELDS), *(r[k] for r in (base, candidate) for k in METRICS),
            comparison, case['model_sha256']]


def table(cases, records):
    require(len(cases) == len(records) == 168, 'missing or extra observation')
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator='\n')
    columns = [f'{side}_{key}' for side in ('baseline', 'candidate') for key in METRICS]
    writer.writerow([*FIELDS, *columns, 'comparison', 'model_sha256'])
    writer.writerows(derive(c, r) for c, r in zip(cases, records))
    return stream.getvalue()


def publish(directory, cases, records):
    data = table(cases, records)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / 'poly-evidence.json').open('x') as file:
        json.dump(records, file, separators=(',', ':'), sort_keys=True)
        file.write('\n')
    with (directory / 'poly.csv').open('x', newline='') as file:
        file.write(data)


def check(directory, cases, build=None):
    evidence = directory / 'poly-evidence.json'
    if directory.resolve() == PUBLISHED.resolve():
        require(run.digest(evidence) == PUBLISHED_EVIDENCE, 'changed published outcomes')
    records = run.decode_json(evidence.read_bytes())
    require((directory / 'poly.csv').read_bytes() == table(cases, records).encode(),
            'poly.csv differs from replay')
    if build:
        # Unlike the Python proof, Rust certificates are regenerated on
        # demand by the frozen binary and checked with oa-check-all.
        _, _, protected = track_control._build(build)
        for case, row in zip(cases, records):
            baseline, _, _ = tracks.trial(case, 'v4', build)
            require(baseline == row['v4'], f"v4 replay failed for {case['name']}")
        run.assert_unchanged(protected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, help='v4 --with-defaults directory')
    parser.add_argument('--check', action='store_true',
                        help='replay published specialist evidence; add --build to replay v4 too')
    parser.add_argument('--output', type=Path, help='directory to check or write')
    args = parser.parse_args()
    frozen()
    cases = panel()
    build = args.build.resolve() if args.build else None
    if args.check:
        check(args.output or PUBLISHED, cases, build)
        print('Checked specialist evidence and table' + (' plus v4 replay' if build else ''))
    else:
        if not build or not args.output:
            parser.error('measurement requires --build and --output')
        for key in ('VECLIB_MAXIMUM_THREADS', 'OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
            os.environ[key] = '1'
        records = measure(cases, build)
        frozen()
        publish(args.output, cases, records)


if __name__ == '__main__':
    main()
