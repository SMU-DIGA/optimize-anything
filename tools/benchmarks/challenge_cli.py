"""Collect frozen CLI attempts on the v39 schedule, without exposing names to solvers."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory

from . import fresh39, gap_cli
from .peers import ROOT, decode, digest, encode, require

CACHE = ROOT / 'artifacts/v39'
PUBLIC = ROOT / 'docs/rsi-v39'


def read(task):
    data = gzip.decompress((CACHE / 'blind' / (task['name'] + '.mps.gz')).read_bytes())
    require(digest(data) == task['sha256'], 'Input changed')
    return data


def collect(engine, binary):
    binary = binary.resolve()
    folder = CACHE / engine
    folder.mkdir(parents=True, exist_ok=True)
    fingerprint = digest(binary.read_bytes())
    tasks = list(fresh39.schedule(fresh39.models()))
    spec = encode(dict(binary=fingerprint, schedule=digest(encode(tasks)),
                       collector=digest(Path(__file__).read_bytes())))
    lock = folder / 'run.json'
    if not lock.exists():
        lock.write_bytes(spec)
    require(lock.read_bytes() == spec, 'Cannot resume with changed code or inputs')

    def queue(q):
        for index, task in enumerate(tasks):
            if task['queue'] != q:
                continue
            path = folder / f'{index:03}.json.gz'
            if path.exists():
                row = decode(gzip.decompress(path.read_bytes()))
                require(row['binary'] == fingerprint and row['task'] == task, 'Stale trial')
                continue
            raw = read(task)
            with TemporaryDirectory() as tmp:
                model = Path(tmp).resolve() / 'input.mps'
                model.write_bytes(raw)
                status, elapsed, proof, info = gap_cli.attempt(binary, model, model.with_suffix('.json'))
                require(raw == model.read_bytes(), 'Modified model')
            row = dict(task=task, binary=fingerprint, status=status, elapsed_s=round(elapsed, 6),
                       proof=proof, info=info)
            temp = path.with_suffix('.tmp')
            temp.write_bytes(gzip.compress(encode(row), mtime=0))
            temp.replace(path)
            print(engine, 'completed trial', index, flush=True)

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(queue, range(3)))
    require(digest(binary.read_bytes()) == fingerprint, 'Executable changed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('engine', choices=('v38', 'v39'))
    parser.add_argument('binary', type=Path)
    args = parser.parse_args()
    collect(args.engine, args.binary)
