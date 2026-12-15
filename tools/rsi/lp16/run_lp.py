"""Freeze and run both LP candidates serially. Each worker starts from scratch."""
import argparse
import csv
import gzip
from importlib.metadata import version
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PUBLIC = ROOT/'docs/rsi-v16'
BENCH = ROOT/'docs/benchmarks'
CACHE = ROOT/'artifacts/benchmarks/lp'
sys.path[:0] = [str(ROOT/'tools/benchmarks'), str(HERE.parent)]
from protocol import decode, digest, encode, require

PIN = '61100e01740f2f03ab102156a042470b6cf59e0fb743122960c213320f8727cf'


def protocol():
    raw = (PUBLIC/'protocol.json').read_bytes()
    require(digest(raw) == PIN, 'Changed protocol')
    rules = decode(raw)
    for path, key in [(PUBLIC/'feedback.json','feedback'), (BENCH/'lp.csv','catalog'),
                      (BENCH/'trials.jsonl.gz','v9_trials'), (BENCH/'proofs.jsonl.gz','v9_proofs')]:
        require(digest(path.read_bytes()) == rules[key+'_sha256'], 'Changed '+path.name)
    return rules


def catalog():
    with (BENCH/'lp.csv').open() as f:
        return {row['name']: row for row in csv.DictReader(f)}


def schedule():
    models = catalog()
    for repeat in range(2):
        for n in sorted(models, key=lambda n: digest(encode([repeat, n]))):
            yield dict(name=n, repeat=repeat, sha256=models[n]['sha256'])


def frozen():
    files = [HERE/name for name in ('run_lp.py','worker.py','reader.py','recover.py')]
    files.extend(HERE.parent/name for name in ('milp/dual.py','milp/verify.py','milp/model.py',
                                               'v6/verify.py','v9/check.py'))
    files.append(ROOT/'tools/benchmarks/protocol.py')
    return dict(protocol=PIN, schedule=digest(encode(list(schedule()))),
                source={str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in files})


def payload(cache, step):
    raw = (cache/(step['name']+'.mps')).read_bytes()
    require(digest(raw) == step['sha256'], 'Original MPS mismatch')
    return raw


def attempt(raw, limits):
    env = dict(os.environ, **{k:'1' for k in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS',
                                              'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS')})
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/'model.mps'
        path.write_bytes(raw)
        start = monotonic()
        wall = limits['wall_s']
        cmd = [sys.executable, HERE/'worker.py', str(start), str(start+wall-limits['reserve_s']),
               str(limits['simplex_limit_s'])]
        try:
            proc = subprocess.run(cmd, cwd=tmp, env=env, capture_output=True, timeout=wall)
        except subprocess.TimeoutExpired:
            return dict(status='wall_limit', wall_s=monotonic()-start)
        seconds = monotonic()-start
        require(path.read_bytes() == raw, 'Changed input')
        if seconds > wall:
            return dict(status='wall_limit', wall_s=seconds)
        if proc.returncode:
            print(proc.stderr[-450:], flush=True)
            return dict(status='worker_error', wall_s=seconds)
        return dict(decode((Path(tmp)/'result.json').read_bytes()), status='ok', wall_s=seconds)


def run(cache, output):
    limits = protocol()['limits']
    meta = dict(**frozen(), python=platform.python_version(), platform=platform.platform(),
                numpy=version('numpy'), highspy=version('highspy'))
    require(meta['highspy'] == '1.10.0', 'Unexpected HiGHS version')
    output.mkdir(parents=True, exist_ok=False)
    (output/'run.json').write_bytes(encode(meta)+b'\n')
    print('Frozen', digest(encode(meta)), flush=True)
    seen = set()
    with gzip.GzipFile(str(output/'proofs.jsonl.gz'), 'xb', mtime=0) as proofs, \
            gzip.GzipFile(str(output/'trials.jsonl.gz'), 'xb', mtime=0) as trials:
        for i, step in enumerate(schedule(), 1):
            result = attempt(payload(cache, step), limits)
            if 'proof' in result:
                data = encode(dict(model=step['sha256'], **result.pop('proof')))
                key = result['proof_sha256'] = digest(data)
                if key not in seen:
                    seen.add(key)
                    proofs.write(data+b'\n')
            trials.write(encode(dict(**step, result=result))+b'\n')
            if i % 10 == 0 or i == 196:
                print(i, '/196,', len(seen), 'distinct witnesses', flush=True)
                trials.flush()
    require(meta['source'] == frozen()['source'], 'Changed sources')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--output', type=Path, required=True)
    run(**vars(parser.parse_args()))
