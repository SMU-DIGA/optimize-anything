"""Authenticate MIPLIB 2017 Benchmark Set v2 and its original MPS files.

The pinned ZIP has 240 individual gzip streams. The public CSV contains
digests of the uncompressed MPS files, dimensions before presolve and prior
exposure through v10. Reference values are optional and kept separate.
"""
import argparse
from collections import Counter
import csv
from decimal import Decimal
import gzip
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.scaling.miplib_dimensions import counts, dimensions

CACHE = ROOT / 'artifacts/benchmarks/mip'
INDEX = ROOT / 'docs/benchmarks/mip.csv'
HISTORY = ROOT / 'docs/scaling/commercial/milp-limits.csv'
INDEX_SHA256 = '85ad89c56e041e2dce87c7f7a7dd63a2234ede10e860f2ca91072598359ccb4c'
DIMENSIONS_SHA256 = 'dadc9c068df1a760de41b46fdb8350ea7c736676f99ab68f96c32d33d40fde14'
HOST = 'https://miplib.zib.de/'
ARCHIVE = 'benchmark.zip'
ROSTER = 'benchmark-v2.test'
TABLE = 'tag_benchmark.html'
SOLUTION = 'miplib2017-v38.solu'
PINS = {
    ARCHIVE: 'c756eefd544d83b31809306b45d3549a1a5b9378e6aa78b68738b1a3b6a418fa',
    ROSTER: '0ee9758dba64bb1689cc121c794ee547992a046bcabe1cce9ea79158375dabd5',
    SOLUTION: '10d8707da8d8ed9935af8ed94cb90fe62e038cc28aa7c653309470b9e8703ea7',
}
FIELDS = ('family', 'suite', 'name', 'variables', 'constraints', 'sha256', 'source', 'prior')


def stream_digest(stream, limit):
    # Largest member exceeds 1.4 GB after decompression.
    digest = sha256()
    for piece in iter(lambda: stream.read(1 << 20), b''):
        limit -= len(piece)
        if limit < 0:
            raise ValueError('Oversized MIPLIB input')
        digest.update(piece)
    return digest.hexdigest()


def verify_dimensions(models):
    # The live table changes ordering, statuses and solution values. Bind only
    # the canonical dimensions and cross-check all historical size thresholds.
    raw = ''.join(f'{name},{n},{m}\n' for name, (n, m) in sorted(models.items()))
    if sha256(raw.encode('ascii')).hexdigest() != DIMENSIONS_SHA256:
        raise ValueError('Changed MIPLIB dimensions')
    if counts(models) != HISTORY.read_text(encoding='ascii'):
        raise ValueError('MIPLIB size screen changed')


def source(name):
    return HOST + 'downloads/' + ARCHIVE + '#' + name + '.mps.gz'


def catalog(path=INDEX):
    """Validate the full local manifest without needing the 317 MiB archive."""
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != INDEX_SHA256:
        raise ValueError('Changed MIPLIB census')
    records = list(csv.DictReader(StringIO(raw.decode('ascii'))))
    if (tuple(records[0]) != FIELDS or
            [r['name'] for r in records] != sorted(r['name'] for r in records) or
            any((r['family'], r['suite'], r['source']) != ('mip', 'miplib2017', source(r['name']))
                or r['prior'] not in ('0', '1') for r in records)):
        raise ValueError('Invalid MIPLIB names, order or source URLs')
    models = {r['name']: (int(r['variables']), int(r['constraints'])) for r in records}
    if len(records) != len(models) or len({r['sha256'] for r in records}) != 240:
        raise ValueError('Duplicate or missing MIPLIB inputs')
    verify_dimensions(models)
    for version in (7, 8, 10):
        protocol = json.loads((ROOT / f'docs/rsi-v{version}/protocol.json').read_bytes())
        prior = {k: v['mps_sha256'] for k, v in protocol['models'].items()
                 if v['family'] == 'public'}
        if len(prior) != 6 or prior != {r['name']: r['sha256'] for r in records if r['prior'] == '1'}:
            raise ValueError(f'MIPLIB historical overlap changed in v{version}')
    return records


def obtain(cache, name, fetch):
    """Publish only validated bytes. A corrupt existing file is never replaced."""
    path = cache / name
    cap = (330 if name == ARCHIVE else 2) << 20

    def validate(file):
        if name == TABLE:
            if file.stat().st_size > cap:
                raise ValueError('Oversized MIPLIB table')
            verify_dimensions(dimensions(file.read_text(encoding='utf8')))
        else:
            with file.open('rb') as stream:
                if stream_digest(stream, cap) != PINS[name]:
                    raise ValueError(f'MIPLIB source hash mismatch for {name}')

    if path.exists() or not fetch:
        validate(path)
        return path
    cache.mkdir(parents=True, exist_ok=True)
    url = HOST + ('' if name == TABLE else 'downloads/') + name
    with urlopen(url, timeout=120) as response, NamedTemporaryFile(dir=cache) as tmp:
        remaining = cap
        for piece in iter(lambda: response.read(1 << 20), b''):
            remaining -= len(piece)
            if remaining < 0:
                raise ValueError(f'MIPLIB download too large for {name}')
            tmp.write(piece)
        tmp.flush()
        validate(Path(tmp.name))
        path.hardlink_to(tmp.name)
    return path


def verify_file(path, record):
    with gzip.open(path, 'rb') as stream:
        if stream_digest(stream, 1500 << 20) != record['sha256']:
            raise ValueError(f"Changed MIPLIB original {record['name']}")


def originals(cache=CACHE, fetch=False):
    """Verify every model against the official roster, dimensions and frozen MPS digests."""
    records = catalog()
    paths = {r['name']: cache / (r['name'] + '.mps.gz') for r in records}
    members = {path.name for path in paths.values()}
    manifest = obtain(cache, ROSTER, fetch).read_text(encoding='ascii').splitlines()
    if len(manifest) != len(members) or set(manifest) != members:
        raise ValueError('Unexpected MIPLIB v2 roster')
    obtain(cache, TABLE, fetch)
    missing = []
    for r in records:
        path = paths[r['name']]
        if path.is_file():
            verify_file(path, r)
        elif fetch:
            missing.append(r)
        else:
            raise FileNotFoundError(path)
    if missing:
        with ZipFile(obtain(cache, ARCHIVE, True)) as archive:
            names = archive.namelist()
            if len(names) != len(members) or set(names) != members:
                raise ValueError('Unexpected MIPLIB archive members')
            for r in missing:
                dest = paths[r['name']]
                # Names come from the pinned manifest, never archive paths.
                with NamedTemporaryFile(dir=cache) as tmp:
                    tmp.write(archive.read(dest.name))
                    tmp.flush()
                    verify_file(Path(tmp.name), r)
                    dest.hardlink_to(tmp.name)
    return paths


def references(cache=CACHE, fetch=False):
    """For post-run comparison only. A best known incumbent is not an optimum."""
    expected = {r['name'] for r in catalog()}
    result = {}
    for line in obtain(cache, SOLUTION, fetch).read_text(encoding='ascii').splitlines():
        tokens = line.split()
        if len(tokens) < 2 or tokens[1] not in expected:
            continue
        kind, name, *values = tokens
        if (name in result or kind not in ('=inf=', '=best=', '=opt=')
                or len(values) != int(kind != '=inf=')):
            raise ValueError('Invalid MIPLIB solution entry')
        result[name] = (kind, Decimal(values[0]) if values else None)
    if result.keys() != expected:
        raise ValueError('Missing MIPLIB reference')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cache', type=Path, default=CACHE)
    p.add_argument('--check', action='store_true', help='Validate the frozen CSV offline (default)')
    p.add_argument('--fetch', action='store_true', help='Download missing originals and verify hashes')
    p.add_argument('--verify', '--verify-cache', action='store_true', help='Verify the local cache')
    p.add_argument('--references', action='store_true', help='Also validate the separate v38 solutions')
    args = p.parse_args()
    records = catalog()
    print('MIPLIB 2017 v2:', len(records), 'previously evaluated:', sum(int(r['prior']) for r in records))
    if args.fetch or args.verify:
        print('Verified MPS originals:', len(originals(args.cache, args.fetch)))
    if args.references:
        statuses = Counter(k for k, _ in references(args.cache, args.fetch).values())
        print('Official reference statuses:', dict(statuses))


if __name__ == '__main__':
    main()
