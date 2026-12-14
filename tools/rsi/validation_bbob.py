#!/usr/bin/env python3
"""Fresh, matched COCO trials of frozen black-box proposals.

The development panel's adapter validates only its original 16 cases. Use the
same proposal generators, objective adapter and point checks on a separate
fixed grid. Every saved point is evaluated again on a fresh problem. Use
--check to replay all trajectories, --verify-points for the final witnesses
alone, or --audit for a dependency-free audit of the table, identities,
comparison labels and summaries (no objective calls).
"""
import argparse
from collections import Counter
import csv
from hashlib import sha256
from importlib.metadata import version
from io import StringIO
from itertools import product
import json
from math import isfinite
from pathlib import Path
from random import Random

import track_blackbox as bb


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'docs/rsi-validation'
SOURCE_SHA = 'c5c22f1397f19ff9dfa0591ecdee1c44cebcabcdf0ce054f2b8d520d6b722fe5'
COCO = '2.8.2'
DIMENSIONS = (2, 3, 5, 10, 20)
FUNCTIONS = tuple(range(1, 25))
INSTANCES = (2, 3, 4, 5, 6)
SEEDS = (101, 211, 307)
METHODS = ('random', 'de', 'cma')
PAIRS = ('de_vs_random', 'cma_vs_random', 'cma_vs_de')
KEYS = ('dimension', 'function', 'instance', 'seed')
FIELDS = (*KEYS, 'budget', *METHODS, *PAIRS, *(m + '_point' for m in METHODS))
RESAMPLES = 10000
BOOT_SEED = 41078


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def grid():
    return product(DIMENSIONS, FUNCTIONS, INSTANCES, SEEDS)


def compare(row, key):
    a, b = key.split('_vs_')
    first, second = float(row[a]), float(row[b])
    require(isfinite(first) and isfinite(second), 'Nonfinite result')
    return 'win' if first < second else 'loss' if first > second else 'tie'


def search(model, method):
    proposals = bb._METHODS[method](model['dimension'], Random(model['seed']))
    with bb._objective(model) as problem:
        value, best = None, float('inf')
        for _ in range(model['budget']):
            point = [model['lower'] + (model['upper'] - model['lower']) * v
                     for v in proposals.send(value)]
            value = bb._evaluate(problem, model, point)
            if value < best:
                best, incumbent = value, point
        require(problem.evaluations == model['budget'], 'Native call count mismatch')
    return repr(best), json.dumps(incumbent, allow_nan=False, separators=(',', ':'))


def validate(row, key, native=False):
    require(set(row) == set(FIELDS), 'Malformed columns')
    require(tuple(row[k] for k in KEYS) == tuple(map(str, key)), 'Missing, duplicate or reordered trial')
    d, f, instance, seed = key
    require(row['budget'] == str(100*d), 'Invalid budget')
    for method in METHODS:
        point = json.loads(row[method + '_point'])
        require(isinstance(point, list) and len(point) == d and
                all(type(x) in (int, float) and -5 <= x <= 5 for x in point), 'Invalid point')
        if native:
            model = bb._case('bbob', f, d, instance, seed, 'validation')['model']
            with bb._objective(model) as problem:
                value = bb._evaluate(problem, model, point)
                require(problem.evaluations == 1 and repr(value) == row[method], 'Failed fresh evaluation')
    for pair in PAIRS:
        require(compare(row, pair) == row[pair], 'Invalid comparison')


def run():
    rows = []
    for key in grid():
        d, f, instance, seed = key
        if f == 1 and instance == INSTANCES[0] and seed == SEEDS[0]:
            print(f'BBOB dimension {d}', flush=True)
        model = bb._case('bbob', f, d, instance, seed, 'validation')['model']
        row = dict(zip(KEYS, map(str, key)), budget=str(model['budget']))
        for method in METHODS:
            row[method], row[method + '_point'] = search(model, method)
        row.update({pair: compare(row, pair) for pair in PAIRS})
        validate(row, key, native=True)
        rows.append(row)
    return rows


def table(rows):
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=FIELDS, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def parse(data, native=False):
    reader = csv.DictReader(StringIO(data.decode()))
    require(reader.fieldnames == list(FIELDS), 'Unexpected BBOB header')
    rows = list(reader)
    for row, key in zip(rows, grid(), strict=True):
        validate(row, key, native=native)
    return rows


def counts(rows, pair):
    c = Counter(row[pair] for row in rows)
    return dict(wins=c['win'], ties=c['tie'], losses=c['loss'])


def score(rows, pair, draws):
    """Resample entire functions, retaining all instances, dimensions and seeds."""
    stats = counts(rows, pair)
    by_func = [counts([r for r in rows if int(r['function']) == f], pair) for f in FUNCTIONS]
    w = [s['wins'] for s in by_func]
    sample = sorted(sum(w[i] for i in draw) for draw in draws)
    stats['win_rate_ci95'] = [round(sample[i]/len(rows), 6)
                              for i in (RESAMPLES//40, RESAMPLES - RESAMPLES//40 - 1)]
    stats['losing_functions'] = [f for f, s in zip(FUNCTIONS, by_func) if s['losses'] > s['wins']]
    return stats


def summary(data, native=False):
    rows = parse(data, native=native)
    rng = Random(BOOT_SEED)
    draws = [rng.choices(range(len(FUNCTIONS)), k=len(FUNCTIONS)) for _ in range(RESAMPLES)]

    def summarize(group):
        return dict(problems=len(group)//len(SEEDS), trials=len(group),
                    **{pair: score(group, pair, draws) for pair in PAIRS})

    report = dict(
        suite='bbob', coco_experiment=COCO, track_blackbox_sha256=SOURCE_SHA,
        csv_sha256=sha256(data).hexdigest(), functions=FUNCTIONS, instances=INSTANCES,
        seeds=SEEDS, box=[-5, 5], calls_per_dimension=100, methods=METHODS,
        search_calls_per_method=sum(int(r['budget']) for r in rows),
        fresh_point_checks=len(rows)*len(METHODS),
        win_rule='Strictly lower final objective on the same function, instance, dimension and seed',
        interval=dict(metric='wins/trials', cluster='function', resamples=RESAMPLES,
                      seed=BOOT_SEED, quantiles=[0.025, 0.975]),
        overall=summarize(rows),
        dimensions=[dict(dimension=d, budget=100*d,
                         **summarize([r for r in rows if int(r['dimension']) == d])) for d in DIMENSIONS],
        by_function=[dict(function=f, **{pair: counts([r for r in rows if int(r['function']) == f], pair)
                                       for pair in PAIRS}) for f in FUNCTIONS])
    return (json.dumps(report, indent=2, allow_nan=False) + '\n').encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--write', action='store_true', help='run and write the panel')
    mode.add_argument('--check', action='store_true', help='rerun and compare all results byte for byte')
    mode.add_argument('--verify-points', action='store_true', help='re-evaluate saved points with COCO')
    mode.add_argument('--audit', action='store_true', help='check published tables offline without COCO')
    parser.add_argument('--output', type=Path, default=OUT)
    args = parser.parse_args()
    require(sha256(Path(bb.__file__).read_bytes()).hexdigest() == SOURCE_SHA, 'Frozen source changed')
    if not args.audit:
        require(version('coco-experiment') == COCO, 'Install coco-experiment==' + COCO)
    path, report = args.output/'bbob.csv', args.output/'bbob-summary.json'
    data = path.read_bytes() if args.audit or args.verify_points else table(run())
    stats = summary(data, native=args.verify_points)
    if args.write:
        args.output.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        report.write_bytes(stats)
    else:
        require(path.read_bytes() == data and report.read_bytes() == stats, 'Published panel differs')
    print(json.loads(stats)['overall'])


if __name__ == '__main__':
    main()
