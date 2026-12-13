#!/usr/bin/env python3
"""Serial, matched tests of two OA CLIs, COPT and HiGHS on pinned MPS files."""
import argparse
from fractions import Fraction
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from matched_check import check_point
from miplib_screen import CASES, benchmark_mps, encode
from netlib_check import MODELS

ENGINES = ('product', 'copt', 'v3', 'highs')
WALL = 10.0
RESERVE = 0.25
WORKER = Path(__file__).resolve().with_name('matched_worker.py')
THREADS = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
           'VECLIB_MAXIMUM_THREADS', 'RAYON_NUM_THREADS', 'TOKIO_WORKER_THREADS')


def schedule(names):
    for repetition in range(4):
        for i, name in enumerate(names):
            for slot in range(4):
                yield name, repetition + 1, slot + 1, ENGINES[(i + repetition + slot) % 4]


def fixtures(mips, netlib):
    for name, n, m, _, _, ref, sha in CASES:
        yield name, mips / (name + '.mps.gz'), n, m, ref, 1e-6, sha
    for name, n, m, ref, precision, sha in MODELS:
        yield 'netlib-' + name, netlib / (name + '.mps.gz'), n, m, ref, max(1e-6, float(precision)), sha


def inputs(mips, netlib):
    data, models = {}, {}
    for name, path, n, m, ref, tol, expected in fixtures(mips, netlib):
        compressed = path.read_bytes()
        if sha256(compressed).hexdigest() != expected:
            raise ValueError(f'Wrong input for {name}')
        raw = gzip.decompress(compressed)
        data[name] = raw
        models[name] = dict(cols=n, rows=m, reference=ref, reference_tolerance=tol,
                            source_sha256=expected, mps_sha256=sha256(raw).hexdigest())
    return data, models


def attempt(path, engine, binaries):
    env = dict(os.environ, **{k: '1' for k in THREADS})
    start = monotonic()
    command = [sys.executable, WORKER, engine, path, str(start + WALL - RESERVE),
               binaries.get(engine, '-')]
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, cwd=path.parent, env=env, start_new_session=True) as p:
        try:
            _, err = p.communicate(timeout=max(0, start + WALL - monotonic()))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.communicate()
            return dict(status='wall_limit', elapsed_s=monotonic() - start)
        elapsed = monotonic() - start
        if elapsed > WALL:
            return dict(status='wall_limit', elapsed_s=elapsed)
        if p.returncode:
            # Infrastructure and adapter failures invalidate the run, never drop a case.
            raise RuntimeError(f'{engine} on {path.stem}: {err[-500:]!r}')
    return dict(json.loads((path.parent / 'result.json').read_text()), elapsed_s=elapsed)


def verify(record, model, path, checker):
    if any(record.get(key, model[key]) != model[key] for key in ('rows', 'cols')):
        raise ValueError('Model dimensions changed')
    if path.with_name('input.json').exists():
        record['converted_sha256'] = sha256(path.with_name('input.json').read_bytes()).hexdigest()
    if 'bundle' in record:
        proof = path.parent / 'bundle.json'
        proof.write_bytes(encode(record.pop('bundle')))
        result = json.loads(subprocess.check_output([checker, proof], timeout=10))
        if (not result['accepted'] or result['claim'] != record['claim']
                or Fraction(result['objective']) != Fraction(record['objective'])):
            raise ValueError('Certificate replay disagrees with OA')
        record['proof_sha256'] = sha256(proof.read_bytes()).hexdigest()
    if 'point' not in record:
        if record['status'] == 'optimal' or 'objective' in record:
            raise ValueError('Missing primal solution')
        return
    try:
        check = check_point(path, record['point'], record['objective'], model['reference'])
    except ValueError as error:
        record.update(rejected=str(error), reference_hit=False)
        return
    # Netlib publishes some minima with fewer than six decimal places.
    if model['reference_tolerance'] > 1e-6:
        check['reference_hit'] = abs(check['checked_objective'] - float(model['reference'])) <= model['reference_tolerance']
    record.update(check)


def run(args):
    build = args.build.resolve()
    manifest = json.loads((build / 'manifest.json').read_text())
    binaries = {k: build / (k + '-oa') for k in ('product', 'v3')}
    binaries['checker'] = build / 'oa-check-all'
    files = {**binaries, 'worker': WORKER, 'runner': Path(__file__), 'importer': Path(benchmark_mps.__file__),
             'point_check': WORKER.with_name('matched_check.py')}

    def hashes():
        return {k: sha256(p.read_bytes()).hexdigest() for k, p in files.items()}

    frozen = hashes()
    expected = {**manifest['defaults'], **manifest['binaries']}
    if manifest['version'] != 'v3' or any(frozen[k] != expected[p.name] for k, p in binaries.items()):
        raise ValueError('Need a verified v3 --with-defaults build')
    data, models = inputs(args.mips, args.netlib)
    meta = dict(solvers={k: version(k) for k in ('coptpy', 'highspy')}, sha256=frozen,
                wall_s=WALL, reserve_s=RESERVE, threads=1, feasibility=1e-6, mip_gap=0,
                platform=platform.platform(), python=platform.python_version(), models=models)
    # This journal survives an interrupted attempt and is never silently appended to.
    with args.output.open('x') as f:
        print(json.dumps(meta), file=f, flush=True)
        for name, repetition, order, engine in schedule(data):
            with TemporaryDirectory() as temp:
                path = Path(temp).resolve() / (name + '.mps')
                path.write_bytes(data[name])
                record = dict(name=name, repeat=repetition, order=order, engine=engine,
                              **attempt(path, engine, binaries))
                if path.read_bytes() != data[name]:
                    raise ValueError('Source model was modified')
                verify(record, models[name], path, binaries['checker'])
                print(json.dumps(record, allow_nan=False), file=f, flush=True)
                print(name, repetition, engine, record['status'], record.get('checked_objective', '-'),
                      round(record['elapsed_s'], 3), record.get('rejected', ''), flush=True)
        if hashes() != frozen:
            raise ValueError('Executable or benchmark code changed during measurement')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('build', 'mips', 'netlib', 'output'):
        parser.add_argument('--' + arg, type=Path, required=True)
    run(parser.parse_args())
