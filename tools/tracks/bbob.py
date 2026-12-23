"""Development comparison on the noiseless COCO BBOB functions by ask and tell.

Every method is a process that prints one point per line and reads its value. It
learns the dimension and the budget, never the function, the instance or a
target. This script evaluates the points with cocoex, enforces the budget and
counts which of the targets f_opt + 10^{1, 0, -1, -2, -4, -6, -8} were reached.
f_opt serves the score only. Like `run.py` this is no final protocol: instances
1-5 and 71-80 are kept for that and refused here.

    artifacts/tracks/env/bin/python -m tools.tracks.bbob --methods native:hybrid,base:cma
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

from .run import BINARY, PYTHON, ROOT, SINGLE

TARGETS = [1e1, 1e0, 1e-1, 1e-2, 1e-4, 1e-6, 1e-8]
GROUPS = {'separable 1-5': range(1, 6), 'moderate 6-9': range(6, 10), 'ill-cond. 10-14': range(10, 15),
          'multimodal 15-19': range(15, 20), 'weak str. 20-24': range(20, 25)}
FINAL = {*range(1, 6), *range(71, 81)}
LOW, HIGH = -5.0, 5.0


def command(method, dimension, budget, seconds, seed, binary=BINARY):
    kind, _, name = method.partition(':')
    options = ['--dimension', str(dimension), '--budget', str(budget), '--time', str(seconds), '--seed', str(seed)]
    if kind == 'native':
        return [str(binary), 'blackbox', *options, *(['--method', name] if name else [])]
    if kind == 'base':
        return [str(PYTHON), '-m', 'tools.tracks.baselines.blackbox', name, *options]
    raise ValueError('Methods are native:NAME or base:NAME')


def serve(objective, argv, dimension, budget, seconds):
    """Best value and number of evaluations of one process. Points outside the box are an error."""
    best, used = math.inf, 0
    with tempfile.TemporaryFile('w+') as errors:
        process = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors,
                                   text=True, env=os.environ | SINGLE)
        timer = threading.Timer(seconds, process.kill)
        timer.start()
        try:
            for line in process.stdout:
                x = [float(v) for v in line.split()]
                if len(x) != dimension or not all(LOW <= v <= HIGH for v in x):
                    raise ValueError(f'Bad point after {used} evaluations: {line[:80]!r}')
                if used == budget:
                    process.stdin.write('\n')
                    process.stdin.flush()
                    break
                value = float(objective(x))
                used += 1
                best = min(best, value)
                process.stdin.write(f'{value!r}\n')
                process.stdin.flush()
        except BrokenPipeError:
            pass
        finally:
            for stream in (process.stdin, process.stdout):
                try:
                    stream.close()
                except BrokenPipeError:
                    pass
            try:
                code = process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
                code = process.wait()
            timer.cancel()
        errors.seek(0)
        note = errors.read().strip()[-300:]
    return best, used, note if code and used < budget else ''


def optimum(cocoex, name):
    """f_opt from a separate problem object, confirmed by COCO's own target flag."""
    import numpy as np
    problem = problem_of(cocoex, name)
    # COCO writes the point into a file of the working directory.
    problem._best_parameter('print')
    x = np.loadtxt('._bbob_problem_best_parameter.txt', ndmin=1)
    value = float(problem(x))
    if not problem.final_target_hit:
        raise ValueError('No optimum for ' + problem.id)
    problem.free()
    return value


def problem_of(cocoex, name):
    f, i, d = name
    suite = cocoex.Suite('bbob', f'instances: {i}', f'dimensions: {d} function_indices: {f}')
    if len(suite) != 1:
        raise ValueError('No such problem')
    return suite.get_problem(0)


def numbers(text):
    out = []
    for part in text.split(','):
        a, _, b = part.partition('-')
        out += range(int(a), int(b or a) + 1)
    return out


def table(records, methods, key, columns):
    """Share of the targets reached in percent."""
    width = max(map(len, methods)) + 2
    print(' '*width + ''.join(f'{c:>18}' for c in columns) + f'{"all":>8}')
    for m in methods:
        mine = [r for r in records if r['method'] == m]

        def share(rows):
            return f'{100*sum(r["hits"] for r in rows)/len(rows)/len(TARGETS):.1f}' if rows else '-'
        print(f'{m:{width}}' + ''.join(f'{share([r for r in mine if key(r, c)]):>18}' for c in columns)
              + f'{share(mine):>8}')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--methods', required=True)
    parser.add_argument('--functions', default='1-24')
    parser.add_argument('--dimensions', default='2,5,10')
    parser.add_argument('--instances', default='101')
    parser.add_argument('--factor', type=int, default=100, help='Evaluations per dimension')
    parser.add_argument('--time', type=float, default=300)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--jobs', type=int, default=4)
    parser.add_argument('--binary', type=Path, default=BINARY)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    args.binary = args.binary.resolve()
    output = args.output and args.output.resolve()
    if FINAL & set(numbers(args.instances)):
        parser.error('Instances 1-5 and 71-80 belong to the final evaluation')
    import cocoex
    cocoex.log_level('warning')
    names = [(f, i, d) for d in numbers(args.dimensions) for f in numbers(args.functions)
             for i in numbers(args.instances)]
    with tempfile.TemporaryDirectory() as folder:
        back = os.getcwd()
        os.chdir(folder)
        try:
            best = {name: optimum(cocoex, name) for name in names}
        finally:
            os.chdir(back)
    methods = args.methods.split(',')
    lock = threading.Lock()

    def one(name, method):
        f, i, d = name
        budget = args.factor*d
        with lock:
            problem = problem_of(cocoex, name)
        start = time.monotonic()
        seed = args.seed*1_000_003 + 1009*f + i  # Not the instance itself, and the solver sees only this sum.
        record = dict(function=f, instance=i, dimension=d, method=method, budget=budget)
        try:
            value, used, note = serve(problem, command(method, d, budget, args.time, seed, args.binary), d, budget,
                                      args.time + 10)
        except ValueError as exc:
            return record | dict(status='rejected', message=str(exc), hits=0, elapsed=time.monotonic() - start)
        finally:
            with lock:
                problem.free()
        error = value - best[name]
        return record | dict(status='error' if note else 'ok', message=note, evaluations=used, error=error,
                             hits=sum(error <= t for t in TARGETS), elapsed=time.monotonic() - start)

    with ThreadPoolExecutor(args.jobs) as pool:
        # Large problems first keep the workers busy until the end.
        jobs = [pool.submit(one, n, m) for n in sorted(names, key=lambda n: -n[2]) for m in methods]
        records = [j.result() for j in jobs]
    for r in records:
        if r['status'] != 'ok':
            print(r)
    print('Targets reached in percent, by function group')
    table(records, methods, lambda r, c: r['function'] in GROUPS[c], list(GROUPS))
    print('and by dimension')
    table(records, methods, lambda r, c: r['dimension'] == c, sorted({n[2] for n in names}))
    for m in methods:
        mine = [r for r in records if r['method'] == m]
        print(f'{m}: slowest {max(r["elapsed"] for r in mine):.1f}s, failures {sum(r["status"] != "ok" for r in mine)}')
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(''.join(json.dumps(r) + '\n' for r in records))
    return 0


if __name__ == '__main__':
    sys.exit(main())
