"""Paired baseline and later RSI workers on the frozen public catalog."""
import argparse
import gzip
from importlib.metadata import version
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from protocol import (CACHE, HERE, PUBLIC, RESERVE, ROOT, WALL, decode, digest, encode,
                      frozen, inventory, require, schedule)

THREADS = ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS',
           'VECLIB_MAXIMUM_THREADS','RAYON_NUM_THREADS','TOKIO_WORKER_THREADS')


def payload(cache, spec):
    name = spec['name']
    if spec['family']=='lp':
        raw = (cache/'lp'/(name+'.mps')).read_bytes()
    else:
        with gzip.open(cache/'mip'/(name+'.mps.gz'), 'rb') as stream:
            raw = stream.read(8*1024**2+1)
    require(digest(raw) == spec['sha256'], 'Original input mismatch '+name)
    return raw


def sources():
    return {str(p.relative_to(ROOT)):digest(p.read_bytes())
            for p in [HERE/(n+'.py') for n in ('protocol','run','lp','mip','convex','nonconvex')]
            + [PUBLIC/'protocol.json']}


def identity(build):
    base = decode((build/'manifest.json').read_bytes())
    old = decode((ROOT/'docs/rsi-v5/run.json').read_bytes())
    require(base['version']=='v5' and base['patch_sha256']==old['patch'], 'Expected v5 baseline')
    binaries = {name:digest((build/name).read_bytes()) for name in ('v5-oa','oa-check-all')}
    require(binaries['v5-oa']==base['defaults']['v5-oa'] and
            binaries['oa-check-all']==base['binaries']['oa-check-all'], 'Unexpected v5 binaries')
    return dict(source=sources(), binaries=binaries, python=platform.python_version(),
                numpy=version('numpy'), platform=platform.platform())


def attempt(engine, path, binary):
    cmd = [sys.executable, ROOT/f'tools/rsi/{engine}/worker.py']
    if engine != 'v9':
        cmd.append(engine)
    env = dict(os.environ, **{k:'1' for k in THREADS})
    start = monotonic()
    cmd.extend([path, str(start + WALL - RESERVE), binary])
    with subprocess.Popen(cmd, cwd=path.parent, start_new_session=True, env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE) as proc:
        try:
            _, err = proc.communicate(timeout=max(0, WALL - (monotonic()-start)))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            return dict(status='wall_limit', elapsed_s=monotonic()-start)
        elapsed = monotonic()-start
        if elapsed > WALL:
            return dict(status='wall_limit', elapsed_s=elapsed)
        if proc.returncode:
            # Leave the failure in the denominator. Avoid publishing local paths.
            print('Worker exit', proc.returncode, err[-400:], flush=True)
            return dict(status='worker_error', returncode=proc.returncode, elapsed_s=elapsed)
    return dict(decode((path.parent/'result.json').read_bytes()), elapsed_s=elapsed)


def run(build, cache, output):
    models = frozen()
    meta = identity(build)
    inputs = {k:payload(cache,s) for k,s in models.items() if s['scope']=='attempt'}
    output.mkdir(parents=True, exist_ok=False)
    (output/'run.json').write_bytes(encode(meta)+b'\n')
    seen = set()
    with gzip.GzipFile(str(output/'proofs.jsonl.gz'), mode='xb', mtime=0) as proofs, \
            gzip.GzipFile(str(output/'trials.jsonl.gz'), mode='xb', mtime=0) as trials:
        for i, (family, name, repeat, position, engine) in enumerate(schedule(models),1):
            raw = inputs[family,name]
            with TemporaryDirectory() as tmp:
                path = Path(tmp).resolve()/('netlib-model.mps' if family=='lp' else 'model.mps')
                path.write_bytes(raw)
                record = attempt(engine, path, build/'v5-oa')
                require(path.read_bytes() == raw, 'Input changed')
            witness = {k:record.pop(k) for k in ('proof','bundle') if k in record}
            if witness:
                body = encode(witness)
                sha = record['proof_sha256'] = digest(body)
                if sha not in seen:
                    proofs.write(body+b'\n')
                    seen.add(sha)
            trials.write(encode(dict(family=family, name=name, repeat=repeat, position=position,
                                     sha256=digest(raw), engine=engine, **record))+b'\n')
            if i%12 == 0:
                print(i, 'attempts', len(seen), 'distinct proofs', flush=True)
                trials.flush()
    inventory()
    require(identity(build) == meta, 'Source or binary changed')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cache', type=Path, default=CACHE)
    p.add_argument('--build', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    run(args.build.resolve(), args.cache, args.output)
