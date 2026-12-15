"""Run a single frozen schedule, serially. No reference values enter a worker."""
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

from panel import (CACHE, HERE, RESERVE, WALL, decode, digest, encode, frozen, require,
                   schedule, screen)
from run import identity, payload, THREADS


def attempt(path, engine, binary):
    env = dict(os.environ, **{key:'1' for key in THREADS})
    start = monotonic()
    command = [sys.executable, HERE/'worker.py', engine, path, str(start + WALL - RESERVE), binary]
    with subprocess.Popen(command, cwd=path.parent, start_new_session=True, env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE) as proc:
        try:
            _, err = proc.communicate(timeout=max(0, WALL - (monotonic() - start)))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            return dict(status='wall_limit', elapsed_s=monotonic()-start)
        elapsed = monotonic() - start
        if elapsed > WALL:
            return dict(status='wall_limit', elapsed_s=elapsed)
        if proc.returncode:
            print('Worker exit', proc.returncode, err[-400:], flush=True)
            return dict(status='worker_error', elapsed_s=elapsed)
    return dict(decode((path.parent/'result.json').read_bytes()), elapsed_s=elapsed)


def run(build, cache, output, development=False):
    models = screen()
    steps = [s for s in schedule(models) if not development or
             (s['repeat'] == 0 and models[s['name']]['split'] == 'regression')]
    meta = dict(**frozen(), development=development, highspy=version('highspy'),
                machine=platform.machine(), fallback=identity(build))
    print('Frozen sources and schedule', digest(encode(meta)), flush=True)
    inputs = {n: payload(cache, models[n]) for n in sorted({s['name'] for s in steps})}
    output.mkdir(parents=True, exist_ok=False)
    (output/'run.json').write_bytes(encode(meta)+b'\n')
    seen = set()
    with gzip.GzipFile(str(output/'proofs.jsonl.gz'), mode='xb', mtime=0) as proofs, \
            gzip.GzipFile(str(output/'trials.jsonl.gz'), mode='xb', mtime=0) as trials:
        for i, step in enumerate(steps, 1):
            raw = inputs[step['name']]
            with TemporaryDirectory() as tmp:
                path = Path(tmp).resolve()/'model.mps'
                path.write_bytes(raw)
                result = attempt(path, step['engine'], build/'v5-oa')
                require(path.read_bytes() == raw, 'Changed input')
            witness = {k:result.pop(k) for k in ('proof','bundle') if k in result}
            if witness:
                body = encode(witness)
                key = result['proof_sha256'] = digest(body)
                if key not in seen:
                    proofs.write(body+b'\n')
                    seen.add(key)
            trials.write(encode(dict(**step, result=result))+b'\n')
            if i % 9 == 0 or i == len(steps):
                trials.flush()
                print(i, '/', len(steps), flush=True)
    require(frozen()['source'] == meta['source'] and identity(build) == meta['fallback'],
            'Worker or binary changed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--development', action='store_true', help='Regression only, one pass')
    args = parser.parse_args()
    run(args.build.resolve(), args.cache, args.output, args.development)
