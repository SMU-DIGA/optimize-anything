"""Run independent, serial v6/v9 and commercial LP trials under identical wall limits."""
import argparse
import gzip
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from design import (ROOT, HERE, CACHE, PUBLIC, WALL, RESERVE, digest, encode, frozen,
                    inputs, read, require, schedule, source_hashes)
from v9.check import verify
from v6 import bench as v6


def identity(build):
    meta = v6.identity(build)
    require(meta['source'] == read(ROOT/'docs/rsi-v6/run.json')['source'], 'v6 source changed')
    meta['v9'] = source_hashes()
    return meta


def attempt(engine, path, build):
    if engine != 'v9':
        return v6.timed(engine, path, build)
    env = dict(os.environ, **{k:'1' for k in v6.THREADS})
    start = monotonic()
    cmd = [sys.executable, HERE/'worker.py', path, str(start+WALL-RESERVE), build/'v5-oa']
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


def validate(r, spec, path, build, archive, seen):
    start = monotonic()
    if r.get('route') == 'bounded':
        proof = r.pop('proof')
        objective = verify(path.read_bytes(), proof)
        require(r['objective'] == str(objective) and r['claim'] == 'exact_optimal'
                and 'bundle' not in r, 'Inconsistent LP certificate')
        r['point'] = proof['point']
        payload = encode(proof)
        sha = r['proof_sha256'] = digest(payload)
        if sha not in seen:
            archive.write(payload+b'\n')
            seen.add(sha)
    v6.validate(r, spec, path, build, archive, seen)
    require('proof_sha256' not in r or 'rejected' not in r, 'OA point rejected')
    r['check_s'] = monotonic()-start


def run(args):
    models = frozen()
    data = inputs(models, args.cache, args.fetch)
    build = args.build.resolve()
    info = identity(build)
    dest = args.output
    dest.mkdir(exist_ok=False, parents=True)
    (dest/'run.json').write_bytes(encode(info)+b'\n')
    seen = set()
    with gzip.GzipFile(str(dest/'proofs.jsonl.gz'), mode='xb', mtime=0) as archive, \
            (dest/'trials.jsonl').open('xb') as log:
        for i, (name, repeat, position, engine) in enumerate(schedule(models), 1):
            with TemporaryDirectory() as tmp:
                path = Path(tmp).resolve()/'netlib-model.mps'
                path.write_bytes(data[name])
                record = attempt(engine, path, build)
                require(path.read_bytes()==data[name], 'Changed input')
                validate(record, models[name], path, build, archive, seen)
                log.write(encode(dict(name=name,repeat=repeat,position=position,engine=engine,
                                      mps_sha256=models[name]['mps_sha256'],**record))+b'\n')
                log.flush()
            if i%24==0:
                print(i, 'attempts', len(seen), 'distinct proofs', flush=True)
    require(identity(build)==info, 'Changed run sources')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--fetch', action='store_true')
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args())
