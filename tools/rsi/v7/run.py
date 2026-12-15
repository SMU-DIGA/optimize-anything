"""Run independent, serial v6/v7 and commercial MIP trials under identical wall limits."""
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
                    inputs, parse, read, require, schedule)
from v7.verify import verify
sys.path.insert(0, str(HERE.parent/'v6'))
from v6 import bench as v6


def identity(build):
    meta = v6.identity(build)
    require(meta['source'] == read(ROOT/'docs/rsi-v6/run.json')['source'], 'v6 source changed')
    files = [HERE/(s+'.py') for s in
             ('run', 'design', 'worker', 'mps', 'root', 'cover', 'residual', 'verify', 'generated')]
    files.extend((PUBLIC/'protocol.json', ROOT/'tools/scaling/matched.py'))
    meta['v7'] = {str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in files}
    return meta


def attempt(engine, path, build):
    if engine != 'v7':
        return v6.timed(engine, path, build)
    env = dict(os.environ, **{k:'1' for k in v6.THREADS})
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


def validate(r, spec, path, build, archive, seen):
    start = monotonic()
    proof = r.pop('proof', None)
    if proof is not None:
        p = parse(path.read_bytes())
        objective, lower = verify(p, proof)
        require(r['objective']==str(objective) and r['lower']==str(lower) and
                r['point']==dict(zip(p['names'],proof['point'],strict=True)) and
                r['claim']==('exact_optimal' if lower==objective else 'certified_interval')
                and 'bundle' not in r, 'Inconsistent proof')
        payload = encode(proof)
        sha = r['proof_sha256'] = digest(payload)
        if sha not in seen:
            archive.write(payload+b'\n')
            seen.add(sha)
    v6.validate(r, spec, path, build, archive, seen)
    require(proof is None or 'rejected' not in r, 'OA point rejected')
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
            (dest/'trials.jsonl').open('xb') as log:
        for i, (name, repeat, position, engine) in enumerate(schedule(models), 1):
            with TemporaryDirectory() as tmp:
                path = Path(tmp).resolve()/'model.mps'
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
