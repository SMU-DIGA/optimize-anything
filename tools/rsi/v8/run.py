"""Serial v7 vs v8. Each solve starts in a new process on an anonymous MPS file."""
import argparse
import gzip
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v8.panel8 import (CACHE, HERE, RESERVE, WALL, digest, encode, frozen, inputs,
                       read, require, schedule, source_hashes)
from v7 import run as baseline
from v7.mps import parse


def identity(build):
    meta = baseline.identity(build)
    require(meta['v7'] == read(baseline.PUBLIC/'run.json')['v7'], 'Changed baseline')
    return dict(meta, v8=source_hashes())


def attempt(engine, path, build):
    env = dict(os.environ, **{k:'1' for k in baseline.v6.THREADS})
    start = monotonic()
    cmd = [sys.executable, HERE.parent/engine/'worker.py', engine, path,
           str(start + WALL - RESERVE), build/'v5-oa']
    with subprocess.Popen(cmd, cwd=path.parent, env=env, start_new_session=True,
                          stdout=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                          stderr=subprocess.PIPE) as p:
        try:
            _, err = p.communicate(timeout=max(0, WALL - (monotonic() - start)))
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


def validate(r, engine, spec, path, build, archive, seen):
    if r.get('route') != 'packing':
        return baseline.validate(r, spec, path, build, archive, seen)

    from v8.verify import verify
    start = monotonic()
    proof = r.pop('proof')
    require(engine == 'v8' and proof['rule'] == 'packing' and 'bundle' not in r, 'Invalid proof path')
    problem = parse(path.read_bytes())
    objective, lower = verify(problem, proof)
    require(r['objective'] == str(objective) and r['lower'] == str(lower)
            and r['point'] == dict(zip(problem['names'], proof['point'], strict=True))
            and r['claim'] == ('exact_optimal' if objective == lower else 'certified_interval'),
            'Inconsistent proof')
    payload = encode(proof)
    sha = r['proof_sha256'] = digest(payload)
    if sha not in seen:
        archive.write(payload+b'\n')
        seen.add(sha)
    baseline.v6.validate(r, spec, path, build, archive, seen)
    require('rejected' not in r, 'Rejected packing point')
    r['check_s'] = monotonic()-start


def run(args):
    data = inputs(args.cache, args.fetch)
    models = frozen(data)
    build = args.build.resolve()
    info = identity(build)
    dest = args.output
    dest.mkdir(exist_ok=False, parents=True)
    (dest/'run.json').write_bytes(encode(info)+b'\n')
    seen = set()
    with gzip.GzipFile(str(dest/'proofs.jsonl.gz'), mode='xb', mtime=0) as archive, \
            gzip.GzipFile(str(dest/'trials.jsonl.gz'), mode='xb', mtime=0) as log:
        for i, (name, repeat, position, engine) in enumerate(schedule(models), 1):
            with TemporaryDirectory() as tmp:
                path = Path(tmp).resolve()/'model.mps'
                path.write_bytes(data[name])
                record = attempt(engine, path, build)
                require(path.read_bytes() == data[name], 'Changed input')
                validate(record, engine, models[name], path, build, archive, seen)
                log.write(encode(dict(name=name, repeat=repeat, position=position, engine=engine,
                                      mps_sha256=models[name]['mps_sha256'], **record))+b'\n')
            if i%16 == 0:
                log.flush()
                print(i, 'attempts', len(seen), 'distinct proofs', flush=True)
    require(identity(build) == info, 'Changed run sources')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--fetch', action='store_true')
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args())
