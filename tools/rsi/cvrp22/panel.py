"""CVRPLIB XML100 public holdout, https://galgos.inf.puc-rio.br/cvrplib/en/cvrp/xml100.

The XML100 paper is https://openreview.net/forum?id=yHiMXKN6nTl. Cross all
3 depot placements, 3 customer distributions and 6 route length classes.
Cycle through the seven demand classes and take replicate 01 in each cell.
The library's optimality label is independent of our certificate checks.
"""
import argparse
import csv
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from tools.benchmarks.cvrp import catalog as x, verify

ROOT = Path(__file__).resolve().parents[3]
CACHE = ROOT / 'artifacts/benchmarks/panel23'
INDEX = ROOT / 'docs/rsi-v23/heldout.csv'
INDEX_SHA256 = 'd41143ae6ffd242620664a2ebdb7d722c6e3f8f5d05dbd7f1362af87a777905e'
BASE = 'https://galgos.inf.puc-rio.br/cvrplib/'
ARCHIVES = {
    'instances': (BASE + 'en/download/instance-set/20',
                  '08d3084a762954e215721abfca5e89a09966edd9d904380c261fffe6ce8aa991'),
    'solutions': (BASE + 'uploads/files/xml100/solutions.7z',
                  '69239d2385919c8b009ff6472fa72ade1e47b7deb9a436495f237f44943e011b'),
}


def catalog(path=INDEX):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != INDEX_SHA256:
        raise ValueError('Changed XML100 manifest')
    rows = list(csv.DictReader(StringIO(raw.decode('ascii'))))
    cells = product(range(1, 4), range(1, 4), range(1, 7))
    names = [f'XML100_{a}{b}{1 + i % 7}{d}_01' for i, (a, b, d) in enumerate(cells)]
    if [r['name'] for r in rows] != names or any(
            r['source'] != ARCHIVES['instances'][0]
            or r['solution_source'] != ARCHIVES['solutions'][0]
            or r['customers'] != '100' or r['optimal'] != 'yes' for r in rows):
        raise ValueError('Unexpected XML100 sample')
    return rows


def search_input(raw: bytes) -> bytes:
    """Anonymise authenticated X and XML100 inputs before either solver runs."""
    clean = re.sub(rb'(?m)^[ \t]*(?:NAME|COMMENT)[ \t]*:[^\n]*\n', b'', raw)
    return b'NAME : CVRP\n' + clean


def _extract(cache, folder, paths):
    # Hash the complete publisher archive before passing any bytes to libarchive.
    url, expected = ARCHIVES[folder]
    source = cache / (folder + '.7z')
    if not source.exists():
        with urlopen(url, timeout=90) as response:
            data = response.read(16 * 1024 * 1024)
        if sha256(data).hexdigest() != expected:
            raise ValueError(f'Changed XML100 {folder} archive')
        with source.open('xb') as out:
            out.write(data)
    elif sha256(source.read_bytes()).hexdigest() != expected:
        raise ValueError('Unexpected cache archive ' + str(source))
    prefix = 'XML/' if folder == 'instances' else ''
    with TemporaryDirectory(dir=cache) as tmp:
        tar = shutil.which('bsdtar') or 'tar'  # macOS ships bsdtar as tar.
        subprocess.run([tar, 'xf', str(source), '-C', tmp,
                        *(prefix + p.name for p in paths)], check=True)
        for path in paths:
            data = (Path(tmp) / prefix / path.name).read_bytes()
            if folder == 'solutions':
                # Two official files have non-route timing metadata after Cost.
                data = re.sub(rb'(?m)^Time [0-9]+(?:\.[0-9]+)?\s*\Z', b'', data)
            with path.open('xb') as out:
                out.write(data)


def _files(cache, fetch, solution):
    folder, ext = ('solutions', '.sol') if solution else ('instances', '.vrp')
    rows = catalog()
    paths = {r['name']: cache / folder / (r['name'] + ext) for r in rows}
    missing = [path for path in paths.values() if not path.exists()]
    if fetch and missing:
        (cache / folder).mkdir(parents=True, exist_ok=True)
        _extract(cache, folder, missing)
    for row in rows:
        data = paths[row['name']].read_bytes()
        digest = row['solution_sha256' if solution else 'sha256']
        if sha256(data).hexdigest() != digest:
            raise ValueError('Unexpected XML100 ' + folder + ' file for ' + row['name'])
    return paths


def originals(cache=CACHE, fetch=False):
    return _files(cache, fetch, False)


def solutions(cache=CACHE, fetch=False):
    return _files(cache, fetch, True)


def fingerprint(raw):
    """Ignore labels and customer ordering when detecting reused inputs."""
    coords, loads, capacity = verify._parse(raw)
    clients = sorted((a, b, q) for (a, b), q in zip(coords[1:], loads[1:], strict=True))
    return tuple(coords[0]), capacity, tuple(clients)


def check(cache=CACHE, fetch=False):
    inputs = originals(cache, fetch)
    refs = solutions(cache, fetch)
    seen = set()
    for row in catalog():
        raw = inputs[row['name']].read_bytes()
        proof = refs[row['name']].read_bytes()
        info = verify.check_solution(raw, proof, int(row['reference']))
        if (info['customers'] != int(row['customers']) or info['capacity'] != int(row['capacity'])
                or verify._parse(raw) != verify._parse(search_input(raw))):
            raise ValueError('Incorrect problem metadata ' + row['name'])
        seen.add(fingerprint(raw))
    if len(seen) != len(inputs):
        raise ValueError('Duplicate XML100 inputs')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true', help='Check only the frozen manifest')
    mode.add_argument('--verify', action='store_true', help='Replay XML100 reference routes')
    mode.add_argument('--fetch', action='store_true', help='Fetch with bsdtar and verify')
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--compare-x', action='store_true', help='Require distinct cached X and XML100 data')
    args = parser.parse_args()
    if not args.check:
        check(args.cache, args.fetch)
    if args.compare_x:
        panel = {**x.originals(), **originals(args.cache)}
        if len({fingerprint(p.read_bytes()) for p in panel.values()}) != 154:
            raise ValueError('Duplicate X or XML100 inputs')
    print('XML100', len(catalog()), 'manifest checked' if args.check else 'reference routes verified')
