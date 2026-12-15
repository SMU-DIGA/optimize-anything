"""Serial cold starts with a shared wall limit and independent runs per repetition."""
import argparse
import gzip
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from panel import (CACHE, HASHES, HERE, PUBLIC, ROOT, URL, catalog, digest, encode,
                   models, originals, require)

PROTOCOL = '12b477786f0fa8f4acbe58a6383ee133abe65c85e26f7a3157b3c8944a6f0929'
WALL, REPEATS = 10, 3
STAGES = ('base', 'v20', 'v21')
THREADS = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS',
           'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'BLIS_NUM_THREADS')


def schedule(panel):
    return [dict(name=name, repeat=r) for r in range(REPEATS)
            for name in sorted(panel, key=lambda name:digest(encode([r, name])))]


def frozen():
    raw = (PUBLIC/'protocol.json').read_bytes()
    require(digest(raw) == PROTOCOL, 'Changed protocol')
    rules = json.loads(raw)
    feedback = (PUBLIC/'feedback.json').read_bytes()
    require(rules['limits'] == dict(threads=1, seconds=WALL, repeats=REPEATS)
            and rules['source_sha256'] == HASHES and rules['upstream'] == URL
            and rules['feedback_sha256'] == digest(feedback)
            and rules['instances_sha256'] == digest((PUBLIC/'instances.csv').read_bytes())
            and rules['baseline_source'] == digest((HERE.parent/'track_combinatorial.py').read_bytes())
            and json.loads(feedback)['prior_track_sha256'] == digest((ROOT/'docs/rsi-tracks/results.csv').read_bytes()),
            'Changed inputs, baseline or feedback')
    files = [HERE.parent/'track_combinatorial.py'] + [
        HERE/(f+'.py') for f in ('panel','worker','paired','verify','search20','search21')]
    return dict(protocol=PROTOCOL, schedule=digest(encode(schedule(models()))),
                source={str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in files})


def launch(raw):
    env = dict(os.environ, **{key:'1' for key in THREADS}, PYTHONHASHSEED='0')
    with TemporaryDirectory() as directory:
        start = monotonic()
        args = [sys.executable, HERE/'worker.py', str(start)]
        try:
            proc = subprocess.run(args, cwd=directory, input=raw, env=env,
                                  timeout=WALL, capture_output=True)
        except subprocess.TimeoutExpired:
            return dict(status='timeout', wall_s=monotonic()-start)
        wall = monotonic()-start
        if wall > WALL:
            return dict(status='timeout', wall_s=wall)
        if proc.returncode != 0:
            print('Worker failed', proc.stderr[-400:], file=sys.stderr, flush=True)
            return dict(status='error', wall_s=wall)
        return dict(status='ok', wall_s=wall, **json.loads(proc.stdout))


def run(output, cache):
    meta = dict(**frozen(), highspy=version('highspy'), numpy=version('numpy'),
                python=platform.python_version(), platform=platform.platform())
    require(meta['highspy'] == '1.10.0', 'Expected HiGHS 1.10.0')
    data = originals(cache)
    require(catalog(data) == (PUBLIC/'instances.csv').read_bytes(), 'Changed instances')
    output.mkdir(parents=True, exist_ok=False)
    (output/'run.json').write_bytes(encode(meta)+b'\n')
    print('Sealed', digest(encode(meta)), flush=True)
    seen = set()
    steps = schedule(models())
    with gzip.GzipFile(str(output/'trials.jsonl.gz'), 'xb', mtime=0) as trials, \
            gzip.GzipFile(str(output/'proofs.jsonl.gz'), 'xb', mtime=0) as proofs:
        for i, step in enumerate(steps, 1):
            row = launch(data[step['name']])
            for stage, item in row.get('stages', {}).items():
                blob = encode(dict(model=row['matrix_sha256'], stage=stage,
                                   witness=item.pop('witness')))
                key = item['proof_sha256'] = digest(blob)
                if key not in seen:
                    proofs.write(blob+b'\n')
                    seen.add(key)
            trials.write(encode(dict(**step, **row))+b'\n')
            if i % 10 == 0:
                trials.flush()
                print(i, '/', len(steps), flush=True)
    require(meta['source'] == frozen()['source'], 'Sources changed during run')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cache', type=Path, default=CACHE)
    run(**vars(parser.parse_args()))
