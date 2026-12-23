"""Development comparison of native methods and external baselines on one track.

Every run is one cold single-thread process. Its output is a proposal, scored
only from what the track's checker recomputes from the original input. This is
a development tool on a shared host. Its figures are not results of a final
protocol and are never published as such.

    python3 -m tools.tracks.run tsp --methods native:or-opt,base:ortools --names berlin52 --time 5
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction as F
import gc
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from .data import SCENARIO, cases

ROOT = Path(__file__).resolve().parents[2]
BINARY = ROOT/'target/release/oa-tracks'
PYTHON = ROOT/'artifacts/tracks/env/bin/python'
GRACE = 10
SINGLE = {k: '1' for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'RAYON_NUM_THREADS')}


def command(scenario, method, path, seconds, seed, binary=BINARY):
    kind, _, name = method.partition(':')
    options = ['--time', str(seconds), '--seed', str(seed)]
    if kind == 'native':
        return [str(binary), scenario, str(path), *options, *(['--method', name] if name else [])]
    if kind == 'base':
        return [str(PYTHON), '-m', f'tools.tracks.baselines.{scenario}', name, str(path), *options]
    raise ValueError('Methods are native:NAME or base:NAME')


def one(track, row, method, seconds, seed, binary=BINARY):
    scenario = SCENARIO[track]
    record = dict(track=track, name=row['name'], method=method, seconds=seconds, seed=seed,
                  reference=row['reference'], reference_kind=row['reference_kind'], sense=row['sense'])
    # A collection over the exact model of the last check can take ten seconds and would count as run time.
    gc.disable()
    start = time.monotonic()
    try:
        done = subprocess.run(command(scenario, method, row['path'], seconds, seed, binary), cwd=ROOT,
                              capture_output=True, timeout=seconds + GRACE, env=os.environ | SINGLE)
    except subprocess.TimeoutExpired:
        return record | dict(status='timeout', elapsed=time.monotonic() - start)
    finally:
        gc.enable()
    record['elapsed'] = time.monotonic() - start
    if done.returncode:
        return record | dict(status='error', message=done.stderr.decode('utf-8', 'replace').strip()[-300:])
    try:
        result = json.loads(done.stdout)
        verdict = importlib.import_module(f'tools.tracks.check.{scenario}').check(Path(row['path']).read_bytes(), result)
    except Exception as exc:  # A proposal that cannot be checked is a rejected proposal.
        return record | dict(status='rejected', message=f'{type(exc).__name__}: {exc}'[:300])
    return record | dict(status='ok', trace=result.get('trace', [])[-1:], stats=result.get('stats'),
                         **{k: None if v is None else str(v) for k, v in verdict.items()})


def gap(record):
    """Distance to the catalog reference in percent, positive when worse."""
    if record.get('objective') is None or not record['reference']:
        return None
    value, ref = F(record['objective']), F(record['reference'])
    away = value - ref if record['sense'] == 'min' else ref - value
    return float(100*away/max(1, abs(ref)))


def short(value):
    return 'none' if value is None else f'{float(F(value)):.10g}'


def beyond(records):
    """Cases whose objective is better than a proven bound of the same instance.

    The checkers forgive small violations, and on an ill-conditioned instance
    these can buy a large objective. Such a value must not win a comparison.
    """
    best = {}
    for r in records:
        if r.get('bound') is not None:
            pick = max if r['sense'] == 'min' else min
            best[r['name']] = pick(best.get(r['name'], F(r['bound'])), F(r['bound']))
    out = []
    for k, r in enumerate(records):
        if r.get('objective') is not None and r['name'] in best:
            value, bound = F(r['objective']), best[r['name']]
            if (bound - value if r['sense'] == 'min' else value - bound) > F(1, 10**6)*max(1, abs(bound)):
                out.append(k)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('track', choices=sorted(SCENARIO))
    parser.add_argument('--methods', required=True)
    parser.add_argument('--names', help='Comma separated. Default: --count cases spread over the size range')
    parser.add_argument('--count', type=int, default=8)
    parser.add_argument('--time', type=float, default=5)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--jobs', type=int, default=4)
    parser.add_argument('--binary', type=Path, default=BINARY)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    rows = cases(args.track, args.names.split(',') if args.names else None)
    if not args.names and args.count < len(rows):
        step = (len(rows) - 1)/max(1, args.count - 1)
        rows = [rows[round(i*step)] for i in range(args.count)]
    methods = args.methods.split(',')
    # Processes, since an exact check in a thread would hold the lock and delay the timers of the others.
    with ProcessPoolExecutor(args.jobs) as pool:
        jobs = [(row, m, pool.submit(one, args.track, row, m, args.time, args.seed, args.binary))
                for row in rows for m in methods]
        records = []
        for row, method, job in jobs:
            r = job.result()
            records.append(r)
            g = gap(r)
            text = (f"obj {short(r.get('objective'))} bound {short(r.get('bound'))} ref {r['reference']}"
                    + ('' if g is None else f' gap {g:+.3f}%')) if r['status'] == 'ok' else r.get('message', '')
            print(f"{row['name']:24.24} {method:24.24} {r['status']:8} {r['elapsed']:6.1f}s {text}", flush=True)
    for k in beyond(records):
        records[k]['status'] = 'beyond'
        print(f"{records[k]['name']} {records[k]['method']}: objective beats a proven bound within the tolerance, not counted")
    for m in methods:
        mine = [r for r in records if r['method'] == m]
        gaps = [g for g in (gap(r) for r in mine if r['status'] == 'ok') if g is not None]
        print(f"{m}: ok {sum(r['status'] == 'ok' for r in mine)}/{len(mine)}, with objective {len(gaps)}, "
              + (f'mean gap {sum(gaps)/len(gaps):.3f}%' if gaps else 'no gap'))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(''.join(json.dumps(r) + '\n' for r in records))
    return 0


if __name__ == '__main__':
    sys.exit(main())
