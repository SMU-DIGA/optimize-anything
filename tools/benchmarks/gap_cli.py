"""Cold runs of the shipping MPS CLI. Keep compressed, replayable witnesses per input."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
REPEATS = {'lp': 2, 'mip': 3}
QUEUES = 3


def digest(raw):
    return sha256(raw).hexdigest()


def encode(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()


def models():
    result = {}
    for family in REPEATS:
        with (ROOT / 'docs/benchmarks' / f'{family}.csv').open() as f:
            for row in csv.DictReader(f):
                if family == 'lp' or (int(row['variables']) <= 8192 and int(row['constraints']) <= 16384):
                    result[family, row['name']] = row['sha256']
    if [sum(k[0] == family for k in result) for family in REPEATS] != [98, 95]:
        raise ValueError('Review frozen model selection before changing the benchmark')
    return result


def read_model(family, name, expected):
    path = ROOT / 'artifacts/benchmarks' / family / (name + '.mps')
    raw = path.read_bytes() if family == 'lp' else gzip.decompress(path.with_suffix('.mps.gz').read_bytes())
    if digest(raw) != expected:
        raise ValueError('Model digest mismatch: ' + name)
    return raw


def attempt(binary, model, cert):
    start = monotonic()
    try:
        proc = subprocess.run([binary, 'solve', model, '--json', '--output', cert],
                              capture_output=True, cwd=model.parent, timeout=10)
    except subprocess.TimeoutExpired:
        return 'wall_limit', monotonic() - start, None, None
    elapsed = monotonic() - start
    if elapsed > 10:
        return 'wall_limit', elapsed, None, None
    if not proc.stdout and proc.returncode == 1:
        return 'rejected', elapsed, None, proc.stderr.decode(errors='replace')[-400:]
    data = json.loads(proc.stdout)
    if not data['bundle']:
        if proc.returncode != 1 or data['verification']['accepted']:
            raise ValueError('Inconsistent empty bundle')
        return 'no_claim', elapsed, None, None
    if proc.returncode or not data['verification']['accepted'] or json.loads(cert.read_bytes()) != data['bundle']:
        raise ValueError('Inconsistent exported certificate')
    replay = json.loads(subprocess.check_output(
        [binary, 'verify', cert, '--model', model, '--json'], cwd=model.parent, timeout=60))
    if (not replay['accepted'] or replay['claim'] != data['verification']['claim']
            or any(replay[k] != data['result'][k] for k in
                   ('objective', 'global_bound', 'absolute_gap', 'solution', 'columns'))):
        raise ValueError('Certificate replay mismatch')
    return replay['claim'], elapsed, data['bundle'], [replay['objective'], replay['global_bound']]


def run(binary, target):
    binary = binary.resolve()
    fingerprint = digest(binary.read_bytes())
    target.mkdir(parents=True, exist_ok=True)
    panel = models()
    tasks = [(rep, fam, name) for fam, name in panel for rep in range(REPEATS[fam])]
    tasks.sort(key=lambda t: (t[0], digest(encode(t))))

    def queue(q):
        for rep, family, name in tasks[q::QUEUES]:
            out = target / f'{family}-{name}-{rep}.json.gz'
            if out.exists():
                if json.loads(gzip.decompress(out.read_bytes()))['binary'] != fingerprint:
                    raise ValueError('Cannot resume on a different binary')
                continue
            raw = read_model(family, name, panel[family, name])
            with tempfile.TemporaryDirectory() as tmp:
                model = Path(tmp).resolve() / 'input.mps'
                model.write_bytes(raw)
                state, elapsed, proof, info = attempt(binary, model, model.with_suffix('.json'))
                if model.read_bytes() != raw:
                    raise ValueError('Input changed')
            record = dict(family=family, name=name, repeat=rep, sha256=digest(raw), binary=fingerprint,
                          queue=q, status=state, elapsed_s=round(elapsed, 6), proof=proof, info=info)
            out.write_bytes(gzip.compress(encode(record), mtime=0))
            print(q, rep, family, name, state, round(elapsed, 3), flush=True)

    with ThreadPoolExecutor(max_workers=QUEUES) as pool:
        list(pool.map(queue, range(QUEUES)))
    if digest(binary.read_bytes()) != fingerprint:
        raise ValueError('Executable changed during the run')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, default=ROOT / 'target/release/optimize-anything')
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/gap/cli')
    args = parser.parse_args()
    run(args.binary, args.output)
