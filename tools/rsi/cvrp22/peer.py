"""Timed PyVRP comparison, without access to references or candidate routes."""
import argparse
import csv
import gzip
from importlib.metadata import version
from io import StringIO
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

from tools.benchmarks.cvrp import catalog as x, verify
from tools.benchmarks.cvrp.experiment import decode, digest, encode, require
from . import panel

WORKER = Path(__file__).with_name('peer_worker.py').resolve()
BUDGET = 0.5
WALL = 5
SEEDS = [22, 122, 222]
TRIALS = 'peer-trials.jsonl.gz'
VERSIONS = {'pyvrp': '0.11.3', 'vrplib': '1.5.1', 'numpy': '2.2.6'}
FIELDS = 'name checked cost gap_pct median_ms solve_ms'.split()


def rules():
    return dict(solver='PyVRP', version=VERSIONS['pyvrp'], dependencies=VERSIONS, seeds=SEEDS,
                budget_s=BUDGET, limit_s=WALL, threads=1,
                models=len(rows()), trials=len(rows()) * len(SEEDS),
                task='Free fleet. Integer EUC_2D edges, one depot, no vehicle cost.',
                timing='Serial cold processes. MaxRuntime starts on its first poll and can overrun. '
                       'solve_ms measures solve(), median_ms includes process startup through exit. '
                       'Input preparation and external verification excluded.',
                scoring='Worst cost of three checked routes, median time per model. '
                        'A missing or invalid route counts as failure. No equal-time claim.',
                source={p.name: digest(p.read_bytes()) for p in
                        (Path(__file__), WORKER, Path(panel.__file__), Path(verify.__file__),
                         Path(x.__file__), x.INDEX, panel.INDEX)})


def rows():
    return x.catalog() + panel.catalog()


def schedule():
    for seed in SEEDS:
        for row in sorted(rows(), key=lambda r: digest(encode([seed, r['sha256']]))):
            yield row['name'], seed


def inputs():
    paths = {**x.originals(), **panel.originals()}
    return {name: path.read_bytes() for name, path in paths.items()}


def attempt(raw, seed):
    data = panel.search_input(raw)
    env = os.environ.copy()
    for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
                'VECLIB_MAXIMUM_THREADS', 'NUMEXPR_NUM_THREADS'):
        env[key] = '1'
    cmd = [sys.executable, '-I', WORKER, str(seed), str(BUDGET)]
    with TemporaryDirectory() as tmp:
        start = monotonic_ns()
        try:
            run = subprocess.run(cmd, cwd=tmp, input=data, capture_output=True, timeout=WALL, env=env)
        except subprocess.TimeoutExpired:
            return dict(status='timeout', elapsed_ns=monotonic_ns() - start)
        elapsed = monotonic_ns() - start
    if elapsed > WALL * 10**9:
        return dict(status='timeout', elapsed_ns=elapsed)
    if run.returncode != 0:
        return dict(status='error', elapsed_ns=elapsed, returncode=run.returncode)
    result = decode(run.stdout)
    if 'routes' not in result:
        return dict(status='missing', elapsed_ns=elapsed, **result)
    verify.check(raw, result['routes'], result['cost'])
    return dict(status='checked', elapsed_ns=elapsed, **result)


def table(directory, full):
    raw = inputs() if full else {}
    grouped = {r['name']: [] for r in rows()}
    with gzip.open(directory / TRIALS, 'rb') as stream:
        for (name, seed), line in zip(schedule(), stream, strict=True):
            record = decode(line)
            require((record['name'], record['seed']) == (name, seed), 'Unexpected PyVRP trial')
            status = record['status']
            elapsed = record['elapsed_ns']
            require(type(elapsed) is int and elapsed > 0 and
                    status in ('checked', 'timeout', 'error', 'missing'), 'Bad PyVRP result')
            if status in ('checked', 'missing'):
                require(type(record['solve_ns']) is int and BUDGET * 1e9 <= record['solve_ns']
                        <= elapsed <= WALL * 1e9, 'Bad PyVRP solve time')
            if status == 'checked':
                require(type(record['cost']) is int and record['cost'] > 0, 'Bad route cost')
                if full:
                    verify.check(raw[name], record['routes'], record['cost'])
            else:
                require('cost' not in record and 'routes' not in record, 'Failed trial with route')
            grouped[name].append(record)
    out = StringIO()
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(FIELDS)
    for row in rows():
        name = row['name']
        group = grouped[name]
        passed = all(r['status'] == 'checked' for r in group)
        cost = max(r['cost'] for r in group) if passed else ''
        ref = int(row['reference'])
        if passed and row['optimal'] == 'yes':
            require(min(r['cost'] for r in group) >= ref, 'Review XML100/X optimality label')
        gap = f'{100 * (cost - ref) / ref:.6f}' if passed else ''
        elapsed = median(r['elapsed_ns'] for r in group) / 1e6
        solve = median(r['solve_ns'] for r in group) / 1e6 if passed else None
        writer.writerow([name, int(passed), cost, gap, f'{elapsed:.6f}',
                         f'{solve:.6f}' if passed else ''])
    return out.getvalue().encode('ascii')


def hashes(directory):
    return {name: digest((directory / name).read_bytes()) for name in (TRIALS, 'peers.csv')}


def check(directory, full):
    info = decode((directory / 'peer.json').read_bytes())
    require(all(info[k] == v for k, v in rules().items()), 'Changed PyVRP protocol')
    require(hashes(directory) == info['sha256'], 'Changed PyVRP archive')
    require(table(directory, full) == (directory / 'peers.csv').read_bytes(), 'Bad PyVRP scores')


def run(directory):
    require({k: version(k) for k in VERSIONS} == VERSIONS, 'Install exact PyVRP dependencies')
    data, protocol = inputs(), rules()
    directory.mkdir(parents=True, exist_ok=False)
    with gzip.GzipFile(str(directory / TRIALS), mode='xb', mtime=0) as stream:
        for i, (name, seed) in enumerate(schedule(), 1):
            result = attempt(data[name], seed)
            stream.write(encode(dict(name=name, seed=seed, **result)) + b'\n')
            if i % 50 == 0:
                print(i, 'of', protocol['trials'], 'PyVRP attempts', flush=True)
    require(protocol == rules(), 'PyVRP protocol changed during run')
    (directory / 'peers.csv').write_bytes(table(directory, full=True))
    info = dict(**protocol, sha256=hashes(directory), platform=platform.platform(),
                python=platform.python_version())
    (directory / 'peer.json').write_text(json.dumps(info, indent=2) + '\n', encoding='utf-8')
    check(directory, full=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--run', type=Path, help='A fresh output directory')
    parser.add_argument('--directory', type=Path, default=panel.INDEX.parent)
    parser.add_argument('--full', action='store_true', help='Recompute all loads and route costs')
    args = parser.parse_args()
    if args.run:
        run(args.run)
    else:
        check(args.directory, args.full)
    print('Checked', rules()['trials'], 'PyVRP trials')
