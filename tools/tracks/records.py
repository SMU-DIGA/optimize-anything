"""Search for plans below the published costs of a folder of routing instances, and keep them.

    nice python3 -m tools.tracks.records pdptw --families PDPTW --time 300 --jobs 40 --output artifacts/tracks/records/pdptw

One cold single-thread process per input and seed. A plan counts only with the cost that the checker of
the scenario recomputes from the input. The published cost is read after the run and never reaches the
solver. The best plan of every input is kept as a `.sol` file in the format of the published ones, next to
`runs.jsonl`, which has all runs with the hash of the program. A second start skips runs that are done.

This is a search for good plans on public inputs. It is not a comparison of solvers.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from fractions import Fraction as F
import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess
import time

from .routing_duel import INPUTS, published
from .run import BINARY, GRACE, ROOT, SINGLE, command


def text(solution, cost):
    """A plan in the format of the published `.sol` files, which count nodes from zero. `Route #k` is vehicle k where vehicles differ."""
    rows = [r if r and isinstance(r[-1], list) else [k, r] for k, r in enumerate((r for r in solution if r), 1)]
    lines = [f'Route #{k}: {" ".join(str(v - 1) for v in r)}' for k, r in rows if r]
    return '\n'.join([*lines, f'Cost {cost}', ''])


def one(scenario, name, path, method, seconds, seed, binary, output):
    record = dict(name=name, method=method, seconds=seconds, seed=seed)
    start = time.monotonic()
    try:
        done = subprocess.run(command(scenario, f'native:{method}', path, seconds, seed, binary), cwd=ROOT,
                              capture_output=True, timeout=seconds + 6*GRACE, env=os.environ | SINGLE)
        record['elapsed'] = round(time.monotonic() - start, 2)
        result = json.loads(done.stdout)
        checker = importlib.import_module(f'tools.tracks.check.{scenario}')
        # The bound is not needed here and its check can take long.
        cost = checker.check(path.read_bytes(), result | dict(evidence=None))['objective']
    except Exception as exc:
        return record | dict(status='failed', message=f'{type(exc).__name__}: {exc}'[:200])
    if cost is None:
        return record | dict(status='none')
    reference = published(checker, path)
    target = output/f'{name}.s{seed}.sol'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text(result['solution'], cost))
    return record | dict(status='ok', cost=str(cost), published=None if reference is None else str(reference))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('scenario')
    parser.add_argument('--families', required=True, help='Comma separated folders below the root')
    parser.add_argument('--skip', default='', help='Comma separated folders left out')
    parser.add_argument('--root', type=Path, default=INPUTS)
    parser.add_argument('--method', default='sisr')
    parser.add_argument('--time', type=float, default=300)
    parser.add_argument('--seeds', default='1')
    parser.add_argument('--jobs', type=int, default=8)
    parser.add_argument('--binary', type=Path, default=BINARY)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    log, digest = args.output/'runs.jsonl', hashlib.sha256(args.binary.read_bytes()).hexdigest()
    rows = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    seen = {(r['name'], r['method'], r['seconds'], r['seed'], r['binary']) for r in rows if r['status'] == 'ok'}
    files = [f for family in args.families.split(',') for f in (args.root/family).rglob('*.vrp')
             if not any(f.is_relative_to(args.root/s) for s in args.skip.split(',') if s)]
    # The largest first, so that no long file is left for the end.
    files.sort(key=lambda f: (-f.stat().st_size, f))
    with ProcessPoolExecutor(args.jobs) as pool, log.open('a') as out:
        jobs = []
        for seed in map(int, args.seeds.split(',')):
            for f in files:
                name = f.relative_to(args.root).with_suffix('').as_posix()
                if (name, args.method, args.time, seed, digest) not in seen:
                    jobs.append(pool.submit(one, args.scenario, name, f, args.method, args.time, seed, args.binary.resolve(), args.output))
        for job in as_completed(jobs):
            r = job.result() | dict(binary=digest)
            out.write(json.dumps(r) + '\n')
            out.flush()
            rows.append(r)
    best = {}
    for r in rows:
        if r['status'] == 'ok' and r['published'] is not None:
            best[r['name']] = min(best.get(r['name'], (F(r['cost']), F(r['published']))), (F(r['cost']), F(r['published'])))
    print(f'{len(best)} inputs, below the published cost {sum(c < p for c, p in best.values())}, '
          f'equal {sum(c == p for c, p in best.values())}, above {sum(c > p for c, p in best.values())}, '
          f'failed runs {sum(r["status"] != "ok" for r in rows)}')


if __name__ == '__main__':
    main()
