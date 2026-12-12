#!/usr/bin/env python3
"""Measure a fresh oa process per case on macOS/Linux. Run alone, in the foreground."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import signal
import subprocess
import sys
import tempfile
import time
from fractions import Fraction

from cases import GRIDS, dimensions, model

ROOT = Path(__file__).resolve().parents[2]
EXACT = {'exact_optimal', 'exact_integer_optimal', 'exact_convex_quadratic_optimal'}
FIELDS = ('family size seed n m outcome elapsed_ms cpu_ms rss_mib exit status reason algorithm '
          'claim objective global_bound absolute_gap pivots nodes active_sets arithmetic_steps '
          'bundle_bytes replay_ms input_sha256 bundle_sha256').split()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def measure(command, timeout):
    """wait4 returns per-child CPU and peak RSS. File redirection avoids pipe backpressure."""
    def interrupt(*_):
        raise TimeoutError

    previous = signal.signal(signal.SIGALRM, interrupt)
    try:
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            started = time.monotonic()
            proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                    start_new_session=True)
            expired = False
            try:
                signal.setitimer(signal.ITIMER_REAL, max(0.000001, timeout-(time.monotonic()-started)))
                _, status, usage = os.wait4(proc.pid, 0)
            except TimeoutError:
                expired = True
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                _, status, usage = os.wait4(proc.pid, 0)
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
            elapsed = time.monotonic()-started
            proc.returncode = os.waitstatus_to_exitcode(status)
            out.seek(0)
            err.seek(0)
            metrics = dict(elapsed_ms=round(elapsed*1000, 3), exit=proc.returncode,
                           cpu_ms=round((usage.ru_utime+usage.ru_stime)*1000, 3),
                           rss_mib=round(usage.ru_maxrss/(1048576 if sys.platform == 'darwin' else 1024), 3))
            if expired or elapsed > timeout:
                return metrics, None
            try:
                return metrics, json.load(out)
            except (ValueError, UnicodeError):
                raise RuntimeError(f'Bad CLI output for {command}: {err.read(500)!r}')
    finally:
        signal.signal(signal.SIGALRM, previous)


def classify(problem, reply, verified):
    bundle = reply['bundle']
    result = reply['result']
    if bundle.get('problem', bundle.get('model')) != problem:
        raise ValueError('bundle does not match input')
    if reply['verification']['accepted'] is not True or verified['accepted'] is not True:
        raise ValueError('verification rejected')
    claim = verified['claim']
    if reply['verification']['claim'] != claim:
        raise ValueError('inconsistent claim')
    for key in ('solution', 'objective', 'global_bound', 'absolute_gap'):
        if verified.get(key) != result.get(key):
            raise ValueError(f'inconsistent {key}')
    if claim in EXACT and Fraction(verified['absolute_gap']) == 0:
        return 'exact'
    if claim == 'certified_global_gap' and 0 <= Fraction(verified['absolute_gap']) <= Fraction(1, 1000):
        return 'bounded'
    if claim == 'exact_feasible':
        return 'feasible'
    raise ValueError('unexpected claim on a known feasible model: ' + claim)


def run(binary, path, key, timeout):
    family, size, seed = key
    n, m = dimensions(family, size)
    problem = model(*key)
    data = encode(problem)
    path.write_bytes(data)
    stats, reply = measure([binary, 'solve', path, '--json'], timeout)
    row = dict(family=family, size=size, seed=seed, n=n, m=m,
               input_sha256=digest(data), **stats)
    if reply is None:
        return dict(row, outcome='timeout', reason='wall_limit')
    result = reply['result']
    work = result.get('stats', {})
    row.update(status=result['status'], algorithm=result['algorithm'],
               reason=result.get('termination_reason') or result.get('termination') or result['status'],
               pivots=result.get('lp_iterations', result.get('iterations')),
               nodes=result.get('nodes_explored', work.get('nodes_created')),
               active_sets=result.get('active_sets_checked'), arithmetic_steps=work.get('arithmetic_steps'))
    if not reply.get('bundle'):
        if stats['exit'] != 1 or (reply.get('verification') or {}).get('accepted'):
            raise RuntimeError(f'inconsistent no-certificate result: {key}')
        return dict(row, outcome='unproven')
    if stats['exit'] != 0:
        raise RuntimeError(f'failed solve with bundle: {key}')
    evidence = encode(reply['bundle'])
    path.write_bytes(evidence)
    check, verified = measure([binary, 'verify', path, '--json'], 10)
    if verified is None or check['exit'] != 0:
        raise RuntimeError(f'failed replay: {key}')
    row.update(outcome=classify(problem, reply, verified), bundle_bytes=len(evidence),
               bundle_sha256=digest(evidence), replay_ms=check['elapsed_ms'])
    for field in ('claim', 'objective', 'global_bound', 'absolute_gap'):
        row[field] = verified.get(field)
    return row


def schedule(count):
    cases = [(family, size, i) for family, grid in GRIDS.items()
             for size in grid for i in range(count)]
    random.Random(713).shuffle(cases)
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, default=ROOT/'target/release/oa')
    parser.add_argument('--output', type=Path, default=ROOT/'artifacts/scaling')
    parser.add_argument('--seeds', type=int, default=10)
    parser.add_argument('--timeout', type=float, default=2)
    parser.add_argument('--retry-timeouts', type=Path, metavar='DIR',
                        help='run only wall-clock timeouts from DIR, writing to a new output directory')
    args = parser.parse_args()
    if args.seeds < 1 or not 0 < args.timeout <= 3600:
        parser.error('invalid seeds or timeout')
    binary = args.binary.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    cases = schedule(args.seeds)
    metadata = dict(binary_sha256=digest(binary.read_bytes()),
                    cases_sha256=digest(Path(__file__).with_name('cases.py').read_bytes()),
                    platform=platform.platform(), python=platform.python_version(),
                    seeds=args.seeds, timeout_seconds=args.timeout, total=len(cases),
                    shuffle_seed=713, command='oa solve MODEL --json', replay='oa verify BUNDLE --json')
    if args.retry_timeouts:
        source = args.retry_timeouts
        original = json.loads((source/'meta.json').read_text())
        if any(original[k] != metadata[k] for k in ('binary_sha256', 'cases_sha256', 'seeds')):
            parser.error('use the original binary, generator, and seed count')
        with (source/'runs.csv').open() as stream:
            runs = list(csv.DictReader(stream))
        if [(r['family'], int(r['size']), int(r['seed'])) for r in runs] != cases:
            parser.error('original run is incomplete or not in scheduled order')
        cases = [key for key, row in zip(cases, runs) if row['outcome'] == 'timeout']
        metadata.update(total=len(cases), parent_sha256=digest((source/'runs.csv').read_bytes()))
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)/'case.json'
        for _ in range(3):
            run(binary, path, ('sparse', 8, 999), args.timeout)
        with (args.output/'runs.csv').open('x', newline='') as stream:
            (args.output/'meta.json').write_text(json.dumps(metadata, indent=2)+'\n')
            writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator='\n')
            writer.writeheader()
            for index, key in enumerate(cases, 1):
                try:
                    writer.writerow(run(binary, path, key, args.timeout))
                except Exception:
                    print(f'Failed on {key}', file=sys.stderr)
                    raise
                stream.flush()
                if index % 50 == 0 or index == len(cases):
                    print(f'{index}/{len(cases)}', flush=True)
    if digest(binary.read_bytes()) != metadata['binary_sha256']:
        raise RuntimeError('binary changed during benchmark')


if __name__ == '__main__':
    main()
