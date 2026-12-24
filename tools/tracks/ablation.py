"""Where a lead over HGS-CVRP comes from: the language, or the algorithm.

    nice python3 -m tools.tracks.ablation --root FOLDER --binary PATH --time 60 --jobs 8 --output runs.jsonl

All arms get the same instances, one thread, the same limit and no time for a bound.

    cpp-hgs   HGS-CVRP of its author, C++, g++ -O3
    rust-hgs  our implementation of the same published algorithm
    sisr      another published algorithm in the same Rust program
    mix       the two combined

`rust-hgs` against `cpp-hgs` has the same algorithm in two languages, so it shows language and coding together.
`sisr` and `mix` against `rust-hgs` have the same language, so they show the algorithm. The generations per
second of the first two arms show the speed of the code by itself. These are development figures.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import random
import re
from statistics import fmean, median, stdev
import subprocess
import tempfile

from .check.cvrp import check
from .run import ROOT, SINGLE
from .unseen import sign

HGS = ROOT/'artifacts/tracks/ext/hgs-cvrp'
ARMS = {'cpp-hgs': None, 'rust-hgs': 'hgs', 'sisr': 'sisr', 'mix': 'mix'}


def one(path, arm, seconds, seed, binary):
    if ARMS[arm]:
        done = subprocess.run([binary, 'cvrp', path, '--time', str(seconds), '--seed', str(seed), '--method', ARMS[arm], '--bound', 'no'],
                              capture_output=True, check=True, env=os.environ | SINGLE)
        result = json.loads(done.stdout)
        solution, rounds = result['solution'], result['stats']['iterations']
    else:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)/'out.sol'
            done = subprocess.run([HGS, path, target, '-t', str(seconds), '-seed', str(seed)], capture_output=True, text=True, check=True)
            lines = target.read_text().splitlines()
        solution = [[int(v) + 1 for v in line.split(':')[1].split()] for line in lines if line.startswith('Route')]
        # Ours counts the random first individuals, HGS-CVRP makes 4 times 25 of them before it begins to count.
        rounds = 100 + int(re.search(r'FINISHED AFTER (\d+) ITERATIONS', done.stdout)[1])
    cost = check(path.read_bytes(), dict(solution=solution, evidence=None))['objective']
    return dict(name=path.stem, arm=arm, seconds=seconds, seed=seed, cost=int(cost), iterations=rounds)


def report(rows):
    cost = {(r['name'], r['arm']): r for r in rows}
    names = sorted({r['name'] for r in rows})
    size = {n: int(n.rsplit('-n', 1)[1]) - 1 for n in names}
    for a, b, what in (('rust-hgs', 'cpp-hgs', 'same algorithm, other language'), ('sisr', 'rust-hgs', 'same language, other algorithm'),
                       ('mix', 'rust-hgs', 'same language, other algorithm'), ('mix', 'sisr', 'combined against single'), ('mix', 'cpp-hgs', 'both')):
        for low, high in ((0, 400), (400, 10**9), (0, 10**9)):
            d = [100*(cost[n, a]['cost']/cost[n, b]['cost'] - 1) for n in names if low < size[n] <= high and (n, a) in cost and (n, b) in cost]
            if len(d) > 1:
                wins, losses = sum(x < 0 for x in d), sum(x > 0 for x in d)
                print(f'{a:9} vs {b:9} {f"n {low}-{high}" if high < 10**9 else f"n > {low}":10} better {wins:3} same {len(d) - wins - losses:3} worse {losses:3} '
                      f'mean {fmean(d):+.3f} % +- {stdev(d)/len(d)**.5:.3f} p {sign(wins, losses):.2g}  ({what})')
    pace = [cost[n, 'rust-hgs']['iterations']/cost[n, 'cpp-hgs']['iterations'] for n in names if (n, 'rust-hgs') in cost and (n, 'cpp-hgs') in cost]
    if pace:
        print(f'Generations of rust-hgs per generation of cpp-hgs in the same time: median {median(pace):.2f}, {min(pace):.2f} to {max(pace):.2f}')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--arms', default=','.join(ARMS))
    parser.add_argument('--time', type=float, default=60)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--jobs', type=int, default=8)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    work = [(f.resolve(), arm) for f in sorted(args.root.glob('*.vrp')) for arm in args.arms.split(',')]
    random.Random(0).shuffle(work)
    with ProcessPoolExecutor(args.jobs) as pool, args.output.open('w') as out:
        rows = []
        for job in [pool.submit(one, f, arm, args.time, args.seed, args.binary.resolve()) for f, arm in work]:
            rows.append(job.result())
            out.write(json.dumps(rows[-1]) + '\n')
            out.flush()
    report(rows)


if __name__ == '__main__':
    main()
