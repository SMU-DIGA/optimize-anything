"""Maros–Mészáros convex QPs, using the same pinned MAT conversion as the RSI tracks.

The full-file digest authenticates each download. A second digest strips only
the MATLAB 5 header so duplicated payloads cannot cross the historical split.
The mirror stores variable bounds as the last n (identity) rows of A.
"""
import argparse
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / 'artifacts/benchmarks/convex'
INDEX = ROOT / 'docs/benchmarks/convex.csv'
TRACKS = ROOT / 'tools/rsi/track_sources.json'
REPO = 'qpsolvers/maros_meszaros_qpbenchmark'
REVISION = 'afa738d9a66aca7f5ae223034c72f2e9c6866aff'
SOURCE = f'https://raw.githubusercontent.com/{REPO}/{REVISION}/data/'
ARCHIVE = f'https://codeload.github.com/{REPO}/zip/{REVISION}'
PREFIX = f'maros_meszaros_qpbenchmark-{REVISION}/data/'
FIELDS = ('family', 'suite', 'name', 'variables', 'constraints', 'sha256',
          'source', 'prior', 'mat_rows', 'model_sha256', 'alias')
INDEX_SHA256 = '8c55112d24ffce209c3fdb79eb64e321326d9f319adf80cdc92e0a9a2c28604f'
MAX_BYTES = 48 * 1024 * 1024


def digest(raw):
    return sha256(raw).hexdigest()


def prior_files():
    return {Path(name).stem: item['sha256']
            for name, item in json.loads(TRACKS.read_bytes()).items()
            if name.endswith('.mat')}


def catalog(path=INDEX):
    """Read the complete frozen census without network, SciPy or cached files."""
    raw = path.read_bytes()
    if digest(raw) != INDEX_SHA256:
        raise ValueError('Changed Maros–Mészáros census')
    records = list(csv.DictReader(StringIO(raw.decode('ascii'))))
    by_name = {r['name']: r for r in records}
    past = prior_files()
    if len(records) != 138 or len(by_name) != 138 or not past.keys() <= by_name.keys():
        raise ValueError('Incomplete Maros–Mészáros census')
    if any(by_name[name]['sha256'] != value for name, value in past.items()):
        raise ValueError('Changed historical QP inputs')
    seen = {by_name[name]['model_sha256'] for name in past}
    if any(r['prior'] != str(int(r['model_sha256'] in seen)) for r in records):
        raise ValueError('Historical QP or alias marked as unseen')
    return records


def eligibility(row):
    """Apply tools/rsi/registry.py's size caps without loading a dense matrix.

    A converted double-sided constraint can expand into two rows, so this
    dimension-only screen cannot establish actual import or solve success.
    """
    if int(row['variables']) > 8:
        return 'unsupported_variables'
    if int(row['constraints']) > 64:
        return 'unsupported_rows'
    return 'within_dimensions'


def members(raw):
    """Read only direct MAT members, never extract paths or load repository code."""
    if len(raw) > MAX_BYTES:
        raise ValueError('Oversized QP archive')
    with ZipFile(BytesIO(raw)) as z:
        files = {}
        size = 0
        for entry in z.infolist():
            if not entry.filename.endswith('.mat'):
                continue
            name = entry.filename.removeprefix(PREFIX).removesuffix('.mat')
            size += entry.file_size
            if (entry.filename != PREFIX + name + '.mat' or not re.fullmatch(r'[A-Z0-9_-]+', name)
                    or name in files or size > MAX_BYTES):
                raise ValueError('Unexpected MAT archive member')
            files[name] = z.read(entry)
    if len(files) != 138:
        raise ValueError('Expected all 138 MAT problems')
    return files


def verify_file(raw, row):
    if digest(raw) != row['sha256'] or digest(raw[128:]) != row['model_sha256']:
        raise ValueError(f"Changed QP input {row['name']}")


def originals(cache=CACHE, fetch=False):
    """Validate existing bytes and, if requested, download all missing inputs once."""
    records = catalog()
    paths = {r['name']: cache / (r['name'] + '.mat') for r in records}
    missing = []
    for row in records:
        path = paths[row['name']]
        if path.is_file():
            verify_file(path.read_bytes(), row)
        elif fetch:
            missing.append(row['name'])
        else:
            raise FileNotFoundError(path)
    if missing:
        with urlopen(ARCHIVE, timeout=120) as response:
            files = members(response.read(MAX_BYTES + 1))
        if files.keys() != paths.keys():
            raise ValueError('QP member list changed')
        for row in records:
            verify_file(files[row['name']], row)
        cache.mkdir(parents=True, exist_ok=True)
        for name in missing:
            with paths[name].open('xb') as out:
                out.write(files[name])
    return paths


def dimensions(raw):
    """Check the converted matrices without expanding the sparse arrays."""
    from scipy.io import loadmat
    from scipy.sparse import eye

    data = loadmat(BytesIO(raw))
    a, p = data['A'].tocsr(), data['P']
    m, n = a.shape
    if (not m >= n > 0 or data['n'].item() != n or data['m'].item() != m
            or p.shape != (n, n) or (p != p.T).nnz or data['q'].shape != (n, 1)
            or data['r'].shape != (1, 1) or data['l'].shape != (m, 1)
            or data['u'].shape != (m, 1) or (a[-n:] != eye(n)).nnz):
        raise ValueError('Inconsistent MAT dimensions or missing identity block')
    return n, m - n


def census(files):
    """Reconstruct the CSV from authenticated source bytes and historical inputs."""
    past = prior_files()
    seen = {digest(files[name][128:]) for name in past}
    aliases = {}
    text = StringIO()
    writer = csv.writer(text, lineterminator='\n')
    writer.writerow(FIELDS)
    for name, raw in sorted(files.items()):
        if not raw.startswith(b'MATLAB 5.0 MAT-file'):
            raise ValueError('Unknown MAT format')
        n, m = dimensions(raw)
        body = digest(raw[128:])
        writer.writerow(('convex', 'maros-meszaros', name, n, m, digest(raw),
                         SOURCE + name + '.mat', int(body in seen), m + n, body,
                         aliases.get(body, '')))
        aliases.setdefault(body, name)
    return text.getvalue().encode('ascii')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--check', action='store_true', help='Check the frozen CSV offline (default)')
    parser.add_argument('--fetch', action='store_true', help='Fetch and verify missing MAT files')
    parser.add_argument('--verify', action='store_true', help='Check all cached file and model hashes')
    parser.add_argument('--dimensions', action='store_true', help='Rebuild census from cache with SciPy')
    args = parser.parse_args()
    records = catalog()
    if args.fetch or args.verify or args.dimensions:
        paths = originals(args.cache, args.fetch)
        print('Verified MAT files:', len(paths))
        if args.dimensions:
            raw = census({k: path.read_bytes() for k, path in paths.items()})
            if digest(raw) != INDEX_SHA256:
                raise ValueError('MAT dimensions or history differ from the frozen census')
            print('Dimensions verified against the sparse matrices')
    prior = sum(r['prior'] == '1' for r in records)
    unseen = [r for r in records if r['prior'] == '0']
    print('Maros–Mészáros:', len(records), 'prior incl. aliases:', prior,
          'unseen within size caps:', sum(eligibility(r) == 'within_dimensions' for r in unseen))
    print('Unseen within 8 variables but over 64 rows:',
          ', '.join(r['name'] for r in unseen if eligibility(r) == 'unsupported_rows'))


if __name__ == '__main__':
    main()
