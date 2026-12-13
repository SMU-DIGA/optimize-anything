#!/usr/bin/env python3
"""Pair two oa binaries on the fixed LP workload and replay both with one oa-check-all."""
import argparse
import csv
from fractions import Fraction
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

from bench import digest, encode, measure
from expanded_cases import cases

SEED = 713
REPLAY_SECONDS = 10
FIELDS = ('order repeat solver family size seed n m expected outcome elapsed_ms cpu_ms rss_mib '
          'exit status reason algorithm pivots claim objective global_bound absolute_gap replay_ms '
          'input_sha256 bundle_sha256 bundle_bytes bundle_path').split()


def schedule(count, repeats):
    """Shuffle each pass and alternate which side goes first for each input."""
    rng = random.Random(SEED)
    offsets = [rng.randrange(2) for _ in range(count)]
    for r in range(repeats):
        order = list(range(count))
        rng.shuffle(order)
        for i in order:
            sides = ('baseline', 'candidate')
            for side in sides[::-1] if (r + offsets[i]) % 2 else sides:
                yield r + 1, i, side


def solve(command, timeout):
    """Same wait4 accounting as bench.measure, retaining non-JSON refusals and crashes."""
    def interrupt(*_):
        raise TimeoutError

    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = time.monotonic()
        proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                start_new_session=True)
        expired = False
        previous = signal.signal(signal.SIGALRM, interrupt)
        try:
            signal.setitimer(signal.ITIMER_REAL, max(1e-6, timeout - (time.monotonic() - start)))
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
            signal.signal(signal.SIGALRM, previous)
        elapsed = time.monotonic() - start
        proc.returncode = os.waitstatus_to_exitcode(status)
        metrics = dict(elapsed_ms=round(elapsed * 1000, 3), exit=proc.returncode,
                       cpu_ms=round((usage.ru_utime + usage.ru_stime) * 1000, 3),
                       rss_mib=round(usage.ru_maxrss / (1048576 if sys.platform == 'darwin' else 1024), 3))
        if expired or elapsed > timeout:
            return metrics, None, ''
        out.seek(0)
        err.seek(0)
        return metrics, out.read(), err.read(2048).decode(errors='replace').strip()


def refusal(row, stderr):
    """Only accept documented size diagnostics that agree with this input."""
    if row['exit'] != 1:
        return False
    return ((row['n'] > 64 and stderr == '错误：当前后端支持 1–64 个连续、整数或二元变量。')
            or (row['m'] > 128 and stderr == '错误：当前后端最多支持 128 条显式约束。')
            or any(row['n'] > n and stderr == f'错误：仅支持 1–{n} 个变量。' for n in (64, 1024))
            or any(row['m'] > m and stderr == f'错误：仅支持最多 {m} 条原始线性约束。' for m in (128, 2048)))


def classify(reply, verified, expected):
    result = reply['result']
    claim = verified['claim']
    if (verified['accepted'] is not True or reply['verification']['accepted'] is not True
            or reply['verification']['claim'] != claim):
        raise ValueError('rejected or inconsistent verification')
    for key in ('solution', 'objective', 'global_bound', 'absolute_gap'):
        if verified.get(key) != result.get(key):
            raise ValueError(f'inconsistent {key}')
    if expected == 'infeasible':
        if (claim != 'exact_infeasible' or result['status'] not in ('infeasible', 'infeasible_candidate')
                or any(verified.get(k) is not None for k in ('solution', 'objective', 'global_bound', 'absolute_gap'))):
            raise ValueError('expected a checked infeasibility proof')
        return 'infeasible'
    if (claim != 'exact_optimal' or result['status'] not in ('optimal', 'optimal_candidate')
            or not verified.get('solution') or Fraction(verified['absolute_gap']) != 0
            or Fraction(verified['objective']) != Fraction(verified['global_bound'])):
        raise ValueError('expected a checked optimum')
    if expected is not None and Fraction(verified['objective']) != Fraction(expected):
        raise ValueError('wrong objective')
    return 'exact'


def run(row, data, path, binary, checker, output, timeout):
    path.write_bytes(data)
    stats, raw, stderr = solve([binary, 'solve', path, '--json'], timeout)
    row.update(stats)
    if raw is None:
        row.update(outcome='timeout', reason='wall_limit')
        return
    if not raw and refusal(row, stderr):
        row.update(outcome='unsupported', reason='input_limit')
        return
    if not raw or stats['exit'] not in (0, 1):
        raise ValueError(f"unexpected solver exit/output ({stats['exit']})")
    reply = json.loads(raw)
    result = reply['result']
    status = result['status']
    row.update(status=status, algorithm=result.get('algorithm'), pivots=result.get('iterations'))
    if not reply.get('bundle'):
        if (stats['exit'] != 1 or (reply.get('verification') or {}).get('accepted')
                or status not in ('iteration_limit', 'arithmetic_limit', 'unsupported', 'unknown')):
            raise ValueError('missing evidence or inconsistent exit')
        row.update(outcome='unsupported' if status == 'unsupported' else 'unproven', reason=status)
        return
    bundle = reply['bundle']
    if stats['exit'] or digest(encode(bundle['model'])) != row['input_sha256']:
        raise ValueError('failed solve or changed model')
    evidence = encode(bundle)
    path.write_bytes(evidence)
    check, verified = measure([checker, path], REPLAY_SECONDS)
    row['replay_ms'] = check['elapsed_ms']
    if check['exit'] or verified is None:
        raise ValueError('checker rejected evidence or timed out')
    outcome = classify(reply, verified, row['expected'])
    sha = digest(evidence)
    archive = f'bundles/{sha}.json'
    (output / archive).write_bytes(evidence)
    row.update(outcome=outcome, bundle_sha256=sha, bundle_bytes=len(evidence), bundle_path=archive)
    for k in ('claim', 'objective', 'global_bound', 'absolute_gap'):
        row[k] = verified.get(k)


def benchmark(binaries, output, repeats, timeout, case_seed=0):
    inputs = []
    for family, size, seed, problem, expected in cases(case_seed):
        data = encode(problem)
        inputs.append((dict(family=family, size=size, seed=seed, expected=expected,
                            n=len(problem['variables']), m=len(problem['constraints']),
                            input_sha256=digest(data)), data))
    paths = dict(binaries, runner=Path(__file__), cases=Path(__file__).with_name('expanded_cases.py'),
                 packing=Path(__file__).with_name('cases.py'), bench=Path(__file__).with_name('bench.py'))
    hashes = {k + '_sha256': digest(p.read_bytes()) for k, p in paths.items()}
    total = len(inputs) * 2 * repeats
    metadata = dict(**hashes, platform=platform.platform(), python=platform.python_version(),
                    cases=len(inputs), repeats=repeats, total=total, shuffle_seed=SEED, case_seed=case_seed,
                    timeout_seconds=timeout, replay_seconds=REPLAY_SECONDS,
                    command='oa solve MODEL --json', replay='oa-check-all BUNDLE',
                    manifest_sha256=digest(encode([row for row, _ in inputs])))
    output.mkdir(parents=True, exist_ok=True)
    (output / 'bundles').mkdir()
    previous = {}
    objectives = {}
    errors = 0
    with tempfile.TemporaryDirectory() as directory, (output / 'runs.csv').open('x', newline='') as stream:
        path = Path(directory) / 'case.json'
        with (output / 'meta.json').open('x') as meta:
            json.dump(metadata, meta, indent=2)
            meta.write('\n')
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator='\n')
        writer.writeheader()
        for order, (rep, i, side) in enumerate(schedule(len(inputs), repeats), 1):
            case, data = inputs[i]
            row = dict(case, order=order, repeat=rep, solver=side)
            try:
                run(row, data, path, binaries[side], binaries['checker'], output, timeout)
                if row['outcome'] != 'timeout':
                    key = tuple(row.get(k) for k in ('outcome', 'status', 'algorithm', 'pivots', 'bundle_sha256'))
                    if previous.setdefault((i, side), key) != key:
                        raise ValueError('nondeterministic result')
                if row['outcome'] == 'exact':
                    value = Fraction(row['objective'])
                    if objectives.setdefault(i, value) != value:
                        raise ValueError('different optima across solvers')
            except (ValueError, RuntimeError, KeyError, TypeError, AttributeError, ZeroDivisionError, OSError) as exc:
                row.update(outcome='error', reason=str(exc)[:240])
                errors += 1
            writer.writerow(row)
            stream.flush()
            if order % 50 == 0 or order == total:
                print(f'{order}/{total}', flush=True)
    if any(digest(p.read_bytes()) != hashes[k + '_sha256'] for k, p in paths.items()):
        raise RuntimeError('benchmark inputs or binaries changed during run')
    if errors:
        raise RuntimeError(f'{errors} errors recorded in runs.csv')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('baseline', 'candidate', 'checker', 'output'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--timeout', type=float, default=2)
    parser.add_argument('--seed', type=int, default=0, help='model seed, independent of paired run order')
    args = parser.parse_args()
    if args.repeats < 1 or not 0 < args.timeout <= 3600:
        parser.error('invalid repeats or timeout')
    benchmark({name: getattr(args, name).resolve() for name in ('baseline', 'candidate', 'checker')},
              args.output, args.repeats, args.timeout, args.seed)
