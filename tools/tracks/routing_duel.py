"""Development duel of two methods on routing instances with published costs.

    nice python3 -m tools.tracks.routing_duel vrp --methods native:auto,base:pyvrp --families VRPTW --split dev --time 10

Every run is one cold single-thread process, and only the cost that the checker
of the scenario recomputes from the input counts. The published cost of the
`.sol` file next to an input is read after the runs and never reaches a solver.
A checker module may define `reference(raw, text)`, which returns the cost of a
`.sol` text in the units of its objective. Without it the `Cost` line counts as is.

The split is fixed by the path below the root without extension: the first hex
digit of sha256("dev/" + path) is below 8 for development, else held out.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction as F
import hashlib
import importlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

from .run import BINARY, GRACE, ROOT, SINGLE, command

INPUTS = ROOT/'artifacts/tracks/inputs/vrplib'


def development(name):
    return int(hashlib.sha256(f'dev/{name}'.encode()).hexdigest()[0], 16) < 8


def published(checker, path):
    """Cost of the `.sol` file next to the input in the units of the checker, or None."""
    solution = path.with_suffix('.sol')
    if not solution.exists():
        return None
    text = solution.read_text()
    if hasattr(checker, 'reference'):
        return F(checker.reference(path.read_bytes(), text))
    costs = [line.split()[-1] for line in text.splitlines() if line.strip().lower().startswith('cost')]
    return F(costs[-1]) if costs else None


def one(scenario, name, path, method, seconds, seed, binary, extra=()):
    record = dict(scenario=scenario, name=name, method=method, seconds=seconds, seed=seed)
    start = time.monotonic()
    try:
        done = subprocess.run([*command(scenario, method, path, seconds, seed, binary), *extra], cwd=ROOT,
                              capture_output=True, timeout=seconds + GRACE, env=os.environ | SINGLE)
    except subprocess.TimeoutExpired:
        return record | dict(status='timeout', elapsed=time.monotonic() - start)
    record['elapsed'] = round(time.monotonic() - start, 3)
    if done.returncode:
        return record | dict(status='error', message=done.stderr.decode('utf-8', 'replace').strip()[-300:])
    checker = importlib.import_module(f'tools.tracks.check.{scenario}')
    try:
        result = json.loads(done.stdout)
        began = time.monotonic()
        checked = checker.check(path.read_bytes(), result)
        record['check_seconds'] = round(time.monotonic() - began, 3)
        value, bound = checked['objective'], checked['bound']
    except Exception as exc:  # A proposal that cannot be checked is a rejected proposal.
        return record | dict(status='rejected', message=f'{type(exc).__name__}: {exc}'[:300])
    # The checked bound and what it leaves open below the cost of the same run, in percent of that cost.
    record['bound'] = None if bound is None else str(bound)
    if value is None:
        return record | dict(status='none', stats=result.get('stats'))
    record['open'] = float(100*(F(value) - bound)/abs(F(value))) if bound is not None and value else None
    reference = published(checker, path)
    gap = None if not reference else float(100*(F(value) - reference)/abs(reference))
    return record | dict(status='ok', objective=str(value), reference=None if reference is None else str(reference),
                         gap=gap, stats=result.get('stats'))


def summary(rows, first, second):
    """Text for pairs of records. A run without a checked solution loses against one with a solution."""
    better = worse = same = 0
    for a, b in rows:
        x, y = (F(r['objective']) if r['status'] == 'ok' else None for r in (a, b))
        if x == y:
            same += 1
        elif y is None or x is not None and x < y:
            better += 1
        else:
            worse += 1
    parts = [f'{first} better {better} worse {worse} same {same}']
    for k, method in enumerate((first, second)):
        gaps = [r[k]['gap'] for r in rows if r[k].get('gap') is not None]
        left = [r[k]['open'] for r in rows if r[k].get('open') is not None]
        failed = sum(r[k]['status'] != 'ok' for r in rows)
        parts.append(f'{method} median gap ' + (f'{statistics.median(gaps):+.3f}% mean {statistics.fmean(gaps):+.3f}%' if gaps else 'none')
                     + (f' bounds {len(left)} median open {statistics.median(left):.3f}% closed {sum(x == 0 for x in left)}' if left else '')
                     + (f' failed {failed}' if failed else ''))
    return ' | '.join(parts)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('scenario')
    parser.add_argument('files', nargs='*', type=Path, help='Default: all .vrp files of --families')
    parser.add_argument('--methods', required=True, help='Two methods, native:NAME or base:NAME')
    parser.add_argument('--root', type=Path, default=INPUTS)
    parser.add_argument('--families', help='Comma separated folders below the root')
    parser.add_argument('--split', choices=('dev', 'holdout', 'all'), default='dev')
    parser.add_argument('--count', type=int, help='At most this many files per folder, spread over the names')
    parser.add_argument('--time', type=float, default=10)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--jobs', type=int, default=4)
    parser.add_argument('--binary', type=Path, default=BINARY)
    parser.add_argument('--output', type=Path, help='JSON lines, one per run, appended as the runs end')
    args = parser.parse_args(argv)
    methods = args.methods.split(',')
    if len(methods) != 2:
        parser.error('--methods takes two methods')
    root = args.root.resolve()
    files = [f.resolve() for f in args.files]
    for family in args.families.split(',') if args.families else []:
        files += sorted((root/family).rglob('*.vrp'))
    groups = {}
    for f in dict.fromkeys(files):
        name = f.relative_to(root).with_suffix('').as_posix() if f.is_relative_to(root) else f.stem
        if args.split == 'all' or development(name) == (args.split == 'dev'):
            groups.setdefault(name.rpartition('/')[0], []).append((name, f))
    if not groups:
        parser.error('No files')
    if args.count:
        for key, rows in groups.items():
            if len(rows) > args.count:
                step = (len(rows) - 1)/max(1, args.count - 1)
                groups[key] = [rows[round(i*step)] for i in range(args.count)]
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
    everything = []
    with ProcessPoolExecutor(args.jobs) as pool:
        jobs = {key: [(name, [pool.submit(one, args.scenario, name, f, m, args.time, args.seed, args.binary) for m in methods])
                      for name, f in rows] for key, rows in groups.items()}
        for key, rows in jobs.items():
            pairs = []
            for name, pair in rows:
                pairs.append([job.result() for job in pair])
                if args.output:
                    with args.output.open('a') as out:
                        out.writelines(json.dumps(r) + '\n' for r in pairs[-1])
                cells = [f"{r['objective']} ({r['gap']:+.3f}%)" if r.get('gap') is not None else r.get('objective') or
                         f"{r['status']} {r.get('message', '')[-120:]}" for r in pairs[-1]]
                print(f'{name:32.32} ' + '  '.join(f'{c:26}' for c in cells), flush=True)
            print(f'== {key or "."} ({len(pairs)}): {summary(pairs, *methods)}', flush=True)
            everything += pairs
    if len(jobs) > 1:
        print(f'== all ({len(everything)}): {summary(everything, *methods)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
