#!/usr/bin/env python3
"""Compare two real oa executables using one frozen checker and the original input panels."""
import argparse
from collections import Counter
import csv
from fractions import Fraction
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import direct
import run
import v5_panel


def panel(args):
    splits, manifest = run.select_cases(args)
    controls = splits['train'] + splits['holdout']
    if len(controls) != 45 or run.manifest_digest(manifest) != direct.CORPUS:
        raise ValueError('Combined corpus changed')
    v5_panel.frozen()
    yield 'controls', controls, 6
    yield 'knapsack', [
        dict(name=f'{group}-{n}-{seed}', model=model, optimum=v5_panel.oracle(model))
        for (group, n, seed), model in v5_panel.models().items()
    ], 1


def compare(args, directory):
    checker = args.checker.resolve()
    solvers = [args.before.resolve(), args.after.resolve()]
    protected = {str(p): run.digest(p) for p in [checker, *solvers]}
    for label, cases, pairs in panel(args):
        files = {}
        run.freeze_split(directory / label, cases, files)
        counts = [Counter(), Counter()]
        totals = [0., 0.]
        for i, case in enumerate(cases):
            rows = {}
            samples = [[], []]
            path = str(case['path'])
            for pair in range(pairs):
                for index in ((0, 1) if (i + pair) % 2 == 0 else (1, 0)):
                    solver = dict(command=[str(solvers[index])], files={})
                    outcome = run.evaluate(solver, [case], checker, {**protected, path: files[path]},
                                           directory, args)
                    if not outcome['eligible']:
                        raise ValueError((label, index, outcome['rejection']))
                    row, = outcome['cases']
                    if index in rows and any(row.get(k) != rows[index].get(k) for k in
                                             ('claim', 'checked_objective', 'absolute_gap', 'reference_error')):
                        raise ValueError(f"Inconsistent results on {case['name']}")
                    rows[index] = row
                    samples[index].append(row['median_seconds'])
            if not run.no_weaker(rows[0], rows[1]):
                raise ValueError(f"Regression on {case['name']}: {rows}")
            result = dict(panel=label, name=case['name'], optimum=case.get('optimum'))
            for index, version in enumerate(('before', 'after')):
                row = rows[index]
                if 'optimum' in case:
                    value = row['checked_objective']
                    if (row['claim'] not in ('exact_integer_optimal', 'exact_feasible', 'no_claim', run.GAP)
                            or (value is not None and Fraction(value) > case['optimum'])
                            or (row['claim'] == run.GAP
                                and Fraction(value) + Fraction(row['absolute_gap']) < case['optimum'])
                            or (row['claim'] == 'exact_integer_optimal' and Fraction(value) != case['optimum'])):
                        raise ValueError(f"Disagreement with independent DP on {case['name']}")
                counts[index][row['claim']] += 1
                elapsed = median(samples[index])
                totals[index] += elapsed
                for key in ('claim', 'checked_objective', 'absolute_gap', 'reference_error'):
                    result[f'{version}_{key}'] = row.get(key)
                result[f'{version}_seconds'] = elapsed
            yield result
        print(label, counts, 'sum of per-model median seconds', totals, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('before', 'after', 'checker', 'output'):
        parser.add_argument('--' + arg, type=Path, required=True)
    parser.add_argument('--benchmark-cache', type=Path, default=run.CACHE)
    parser.set_defaults(corpus='combined', cases_per_split=None, repeats=1, timeout=30)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp, args.output.open('x', newline='') as out:
        writer = None
        for row in compare(args, Path(tmp)):
            if writer is None:
                writer = csv.DictWriter(out, fieldnames=list(row), lineterminator='\n')
                writer.writeheader()
            writer.writerow(row)
