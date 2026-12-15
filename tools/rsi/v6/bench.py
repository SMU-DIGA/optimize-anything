"""Serial matched v5/v6, COPT and HiGHS runs on frozen MPS bytes."""
import argparse
from fractions import Fraction
import gzip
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

from panel import (CACHE, HERE, PUBLIC, RESERVE, ROOT, WALL, digest, encode,
                   frozen, inputs, read, require, schedule)
from verify import verify
sys.path.insert(0, str(ROOT/'tools/scaling'))
from matched import THREADS
from matched_check import check_point


def identity(build):
    m = read(build/'manifest.json')
    baseline = read(ROOT/'docs/rsi-v5/run.json')
    require(m['version'] == 'v5' and m['patch_sha256'] == baseline['patch'], 'Not a v5 build')
    # --with-defaults also copies two platform files for the CLI build.
    inventory = dict(m['candidate'])
    for base in ('Info.plist', 'macos.m'):
        path = 'crates/optimize-cli/src/voice/' + base
        require(inventory.pop(path) == digest((ROOT/path).read_bytes()), 'Changed platform source')
    require(digest(encode(inventory)) == baseline['builds'][0]['sources']['candidate'],
            'Changed v5 sources')
    binaries = {k: digest((build/k).read_bytes()) for k in ('v5-oa', 'oa-check-all')}
    require(binaries['v5-oa'] == m['defaults']['v5-oa'] and
            binaries['oa-check-all'] == m['binaries']['oa-check-all'], 'Build changed')
    paths = [HERE/file for file in ('model.py', 'basis.py', 'verify.py', 'synthetic.py',
                                    'worker.py', 'bench.py', 'panel.py')]
    paths += [PUBLIC/'protocol.json', ROOT/'tools/rsi/benchmark_mps.py',
              ROOT/'tools/scaling/matched_check.py', ROOT/'tools/scaling/matched_worker.py']
    return dict(binaries=binaries, source={str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in paths},
                packages={k:version(k) for k in ('highspy','coptpy','numpy')},
                platform=platform.platform(), python=platform.python_version())


def timed(engine, path, build):
    env = dict(os.environ, **{k:'1' for k in THREADS})
    start = monotonic()
    cmd = [sys.executable, HERE/'worker.py', engine, path, str(start+WALL-RESERVE), build/'v5-oa']
    with subprocess.Popen(cmd, cwd=path.parent, env=env, start_new_session=True,
                          stdout=subprocess.DEVNULL, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE) as p:
        try:
            _, err = p.communicate(timeout=max(0, WALL-(monotonic()-start)))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.communicate()
            return dict(status='wall_limit', elapsed_s=monotonic()-start)
        elapsed = monotonic()-start
        if elapsed > WALL:
            return dict(status='wall_limit', elapsed_s=elapsed)
        require(p.returncode == 0, f'Infrastructure error {engine}: {err[-600:]!r}')
    return dict(read(path.parent/'result.json'), elapsed_s=elapsed)


def validate(record, spec, path, build, archive, seen):
    """Checks outside the clock. Keep failed peer points for independent rechecking."""
    start = monotonic()
    for field in ('cols','rows'):
        require(record.get(field, spec[field]) == spec[field], 'Model size mismatch')
    proof = record.pop('proof', None)
    bundle = record.pop('bundle', None)
    if proof is not None:
        objective = verify(path.read_bytes(), proof)
        require(str(objective) == record['objective'], 'Wrong objective')
        record['point'] = proof['point']
    elif bundle is not None:
        converted = path.parent/'input.json'
        require(read(converted) == bundle['model'], 'Model substitution')
        verdict = json.loads(subprocess.check_output([build/'oa-check-all', '-'], input=encode(bundle), timeout=10))
        require(verdict['accepted'] and verdict['claim'] == record['claim'] and
                Fraction(verdict['objective']) == Fraction(record['objective']), 'Rust rejection')
        proof = bundle
    if proof is not None:
        data = encode(proof)
        key = record['proof_sha256'] = digest(data)
        if key not in seen:
            archive.write(data+b'\n')
            seen.add(key)
    if 'point' in record:
        try:
            # Quality against a reference is computed later, separately from feasibility.
            record.update(check_point(path, record['point'], record['objective'],
                                      spec.get('reference',record['objective'])))
            record.pop('reference_hit')
        except ValueError as e:
            record['rejected'] = str(e)
            require(proof is None, 'Invalid OA point')
    record['check_s'] = monotonic()-start


def run(args):
    models = frozen()
    data = inputs(models, args.cache, args.fetch)
    build = args.build.resolve()
    metadata = identity(build)
    dest = args.output
    dest.mkdir(exist_ok=False, parents=True)
    (dest/'run.json').write_bytes(encode(metadata)+b'\n')
    seen = set()
    with gzip.GzipFile(str(dest/'proofs.jsonl.gz'), mode='xb', mtime=0) as archive, \
            (dest/'trials.jsonl').open('xb') as log:
        for i, (name, repeat, position, engine) in enumerate(schedule(models), 1):
            spec = models[name]
            with TemporaryDirectory() as temp:
                # Only the historical adapter's LP/MIP selector needs the prefix.
                path = Path(temp).resolve()/('model.mps' if spec['panel']=='mip4' else 'netlib-model.mps')
                path.write_bytes(data[name])
                record = timed(engine, path, build)
                require(path.read_bytes() == data[name], 'Changed raw MPS')
                validate(record, spec, path, build, archive, seen)
                log.write(encode(dict(name=name,repeat=repeat,position=position,engine=engine,
                                      mps_sha256=spec['mps_sha256'],**record))+b'\n')
                log.flush()
            if i % 40 == 0:
                print(i, 'attempts', len(seen), 'unique proofs', flush=True)
    require(metadata == identity(build), 'Run inputs changed')
    print(i, 'attempts', len(seen), 'unique proofs')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--fetch', action='store_true')
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args())
