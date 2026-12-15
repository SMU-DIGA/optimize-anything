"""Reproduce the continuous, nonconvex part of the official QPLIB listing.

Data and classification by Furini et al. (2018), https://doi.org/10.1007/s12532-018-0147-4
QPLIB is licensed under CC BY 4.0, https://creativecommons.org/licenses/by/4.0/
The CSV filters and annotates https://qplib.zib.de/instances.html.
The local cache keeps original .qplib bytes. No solution files are requested.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
import html
import io
from pathlib import Path
import re
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / 'artifacts/benchmarks/nonconvex'
CATALOG = ROOT / 'docs/benchmarks/nonconvex.csv'
BASE = 'https://qplib.zib.de/'
INDEX = BASE + 'instances.html'
FIELDS = ('family', 'suite', 'name', 'variables', 'constraints', 'sha256', 'source',
          'prior', 'probtype', 'sense', 'quadratic_constraints')
# Pin model metadata, independent of presentation, order and solution updates.
POPULATION = 'ea544ea5496e8d1cd288e95e0f721fd145bf5e08b237711434624c0088fe4df0'
MANIFEST = '370e23b265c456681c2187617670321a1bd03f85500b67e5dbcf6e999ea9ebe9'


def require(test, message):
    if not test:
        raise ValueError(message)


def population(raw):
    """Apply V = C and Cvx = '-' to every row, before checking solver support."""
    body = raw.decode('utf-8').split('<TBODY>')[-1].split('</TBODY>')[0]
    records = []
    for tr in re.findall(r'<TR\b[^>]*>(.*?)</TR>', body, re.S):
        cells = [html.unescape(re.sub(r'<[^>]+>', '', td)).strip()
                 for td in re.findall(r'<TD\b[^>]*>(.*?)</TD>', tr, re.S)]
        require(len(cells) == 13, 'QPLIB listing schema changed')
        ident = cells[0].partition(' ')[0]
        require(re.fullmatch('[0-9]{4,5}', ident)
                and f'href="qplib/QPLIB_{ident}.qplib"' in tr, 'Missing original file')
        records.append((ident, cells[1], cells[2], cells[5], cells[6],
                        cells[9], cells[10], cells[11]))
    require(len(records) == len({r[0] for r in records}) == 453, 'Incomplete QPLIB listing')
    canonical = ''.join('|'.join(r)+'\n' for r in sorted(records))
    require(sha256(canonical.encode()).hexdigest() == POPULATION, 'Changed QPLIB population')
    return [dict(name='QPLIB_'+ident, variables=n, constraints=m, quadratic_constraints=q,
                 probtype=obj+kind+rows)
            for ident, cvx, obj, kind, n, rows, m, q in sorted(records)
            if kind == 'C' and cvx == '-']


def catalog(path=CATALOG):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == MANIFEST, 'Changed QPLIB manifest')
    reader = csv.DictReader(io.StringIO(raw.decode('ascii')))
    rows = list(reader)
    require(tuple(reader.fieldnames) == FIELDS and len(rows) == 102, 'Unexpected census')
    require(len({r['name'] for r in rows}) == len({r['sha256'] for r in rows}) == len(rows),
            'Duplicate model')
    for r in rows:
        name = r['name']
        require(r['family'] == 'nonconvex' and r['suite'] == 'qplib' and r['prior'] == '0'
                and re.fullmatch(r'QPLIB_[0-9]{4,5}', name)
                and r['source'] == BASE + f'qplib/{name}.qplib'
                and re.fullmatch('[a-f0-9]{64}', r['sha256'])
                and r['sense'] in ('minimize', 'maximize')
                and r['probtype'][1] == 'C' and 'Q' in r['probtype']
                and 0 <= int(r['quadratic_constraints']) <= int(r['constraints'])
                and int(r['variables']) > 0, f'Invalid QPLIB entry {name}')
    return rows


def inspect(path, row):
    """Check identity and dimensions in the model itself and hash the entire file."""
    with path.open('rb') as file:
        header = [file.readline(512).partition(b'#')[0].strip().decode('ascii') for _ in range(5)]
        expected = [row['name'], row['probtype'], row['variables'], row['constraints']]
        require(header[:2]+header[3:] == expected and header[2] in ('minimize', 'maximize'),
                f'QPLIB header mismatch for {row["name"]}')
        file.seek(0)
        h = sha256()
        for chunk in iter(lambda: file.read(1 << 20), b''):
            h.update(chunk)
    return header[2], h.hexdigest()


def obtain(path, url, limit, check, fetch):
    """Validate cached data on every run. Install a download only after verification."""
    if path.exists() or not fetch:
        check(path)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        part = Path(tmp) / path.name
        for attempt in range(3):
            try:
                with urllib.request.urlopen(url, timeout=90) as src, part.open('wb') as dst:
                    require(src.geturl() == url, 'Unexpected redirect')
                    for chunk in iter(lambda: src.read(1 << 20), b''):
                        require(dst.tell()+len(chunk) <= limit, 'Unexpected download size')
                        dst.write(chunk)
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2**attempt)
        check(part)
        part.replace(path)


def originals(cache=CACHE, fetch=False):
    rows = catalog()

    def check_index(path):
        selected = population(path.read_bytes())
        require(len(selected) == len(rows) and all(
            all(row[k] == v for k, v in metadata.items())
            for metadata, row in zip(selected, rows, strict=True)), 'Wrong QPLIB selection')

    obtain(cache/'instances.html', INDEX, 2 << 20, check_index, fetch)

    def one(row):
        def check(path):
            require(inspect(path, row) == (row['sense'], row['sha256']),
                    f'Changed model {row["name"]}')
        path = cache/(row['name']+'.qplib')
        obtain(path, row['source'], 512 << 20, check, fetch)
        return row['name'], path

    with ThreadPoolExecutor(max_workers=3) as pool:
        return dict(pool.map(one, rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--check', action='store_true', help='Validate the pinned CSV offline')
    action.add_argument('--verify', action='store_true', help='Verify cached listing and model bytes')
    action.add_argument('--fetch', action='store_true', help='Fetch missing files and verify all')
    args = parser.parse_args()
    if args.check:
        print(f'QPLIB continuous nonconvex manifest checked ({len(catalog())} entries)')
    else:
        print(f'QPLIB original models verified ({len(originals(args.cache, args.fetch))} files)')


if __name__ == '__main__':
    main()
