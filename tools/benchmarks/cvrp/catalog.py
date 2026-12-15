"""Pinned CVRPLIB Set X, Uchoa et al. (2017), doi:10.1016/j.ejor.2016.08.012.

Snapshot of the 100 instance and solution links in Set X on 2026-12-15.
CVRPLIB uses nearest-integer Euclidean distances and a free route count.
The k suffix is part of the name. 'optimal' is the library's yes/no flag,
not an independently checked proof. Best-known solutions can change.

The publisher's set archives are 7z. Use individual official links so the
standard library alone can reproduce the snapshot. Keep solutions separate
from the solver inputs and refuse changed bytes, including newer solutions.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path
import re
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[3]
CACHE = ROOT / 'artifacts/benchmarks/cvrp'
INDEX = ROOT / 'docs/benchmarks/cvrp/instances.csv'
INDEX_SHA256 = 'e4568506866ad9ce58a3c2db3b38ae5340f9b90acabbae6927b7ac528d82bcec'
ROSTER = 'https://galgos.inf.puc-rio.br/cvrplib/en/cvrp/instances'
SOURCE = 'https://galgos.inf.puc-rio.br/cvrplib/en/download/'
LIMIT = 64 * 1024


def catalog(path=INDEX):
    """Read the immutable manifest offline, in ascending customer count."""
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != INDEX_SHA256:
        raise ValueError('Changed CVRPLIB X manifest')
    rows = list(csv.DictReader(StringIO(raw.decode('ascii'))))
    if (len(rows) != 100 or any(len({r[key] for r in rows}) != 100
                               for key in ('name', 'customers', 'sha256', 'solution_sha256'))):
        raise ValueError('Incomplete or duplicate CVRPLIB X records')
    for i, row in enumerate(rows, 158):
        if (not re.fullmatch(rf"X-n{int(row['customers'])+1}-k[0-9]+", row['name'])
                or row['optimal'] not in ('yes', 'no')
                or row['source'] != SOURCE + f'instance/{i}'
                or row['solution_source'] != SOURCE + f'bks/{i}'):
            raise ValueError('Invalid CVRPLIB X metadata')
    return rows


def compare_roster(html):
    """Compare a saved copy of the official page with the frozen metadata."""
    rows = catalog()
    blocks = re.findall(r'<tr[^>]*id="set-17"[^>]*>(.*?)</tr>', html, re.S)
    for row, block in zip(rows, blocks, strict=True):
        cells = [re.sub(r'<[^>]+>', '', cell).strip().strip('$').replace('{,}', '')
                 for cell in re.findall(r'<td[^>]*>(.*?)</td>', block, re.S)]
        # The third column is the library's vehicle count, not a fleet cap.
        values = [row[k] for k in ('name', 'customers', 'capacity', 'reference', 'optimal')]
        links = re.findall(r'href="/cvrplib/en/download/((?:instance|bks)/[0-9]+)"', block)
        if (cells[:2] + cells[3:6] != values
                or [SOURCE + link for link in links] != [row['source'], row['solution_source']]):
            raise ValueError('Official CVRPLIB X listing differs at ' + row['name'])


def verify(raw, row, solution):
    key = 'solution_sha256' if solution else 'sha256'
    if len(raw) > LIMIT or sha256(raw).hexdigest() != row[key]:
        raise ValueError(f"CVRPLIB X {key} mismatch for {row['name']}")
    text = raw.decode('ascii')
    if solution:
        # A few official files write an integer cost with trailing zeros.
        if not re.search(r'(?m)^Cost\s+' + row['reference'] + r'(?:\.0+)?\s*\Z', text):
            raise ValueError('Wrong solution cost for ' + row['name'])
    else:
        expected = dict(NAME=row['name'], TYPE='CVRP', DIMENSION=str(int(row['customers']) + 1),
                        CAPACITY=row['capacity'], EDGE_WEIGHT_TYPE='EUC_2D')
        fields = dict(re.findall(r'(?m)^([A-Z_]+)\s*:\s*(\S+)\s*$', text))
        if not expected.items() <= fields.items():
            raise ValueError('Wrong CVRPLIB X headers for ' + row['name'])


def download(url):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=45) as response:
                return response.read(LIMIT + 1)
        except (URLError, TimeoutError) as error:
            if attempt == 2 or (isinstance(error, HTTPError) and error.code < 500):
                raise
            sleep(2 ** attempt)


def files(cache, fetch, solution):
    folder, extension, source = (('solutions', '.sol', 'solution_source') if solution else
                                 ('instances', '.vrp', 'source'))
    directory = cache / folder
    rows = catalog()
    paths = {r['name']: directory / (r['name'] + extension) for r in rows}
    missing = []
    for row in rows:
        path = paths[row['name']]
        if fetch and not path.exists():
            missing.append(row)
        else:
            with path.open('rb') as stream:
                verify(stream.read(LIMIT + 1), row, solution)

    def obtain(row):
        raw = download(row[source])
        verify(raw, row, solution)
        with paths[row['name']].open('xb') as out:
            out.write(raw)

    if missing:
        directory.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(obtain, missing))
    return paths


def originals(cache=CACHE, fetch=False):
    """Return authenticated .vrp files only, without opening any solutions."""
    return files(cache, fetch, False)


def solutions(cache=CACHE, fetch=False):
    """Return authenticated .sol files for independent replay."""
    return files(cache, fetch, True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true', help='Check the frozen CSV offline')
    mode.add_argument('--verify', action='store_true', help='Also verify all cached files')
    mode.add_argument('--fetch', action='store_true', help='Download missing files and verify')
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--roster', type=Path, help='Compare saved HTML from ' + ROSTER)
    args = parser.parse_args()
    rows = catalog()
    if args.roster:
        compare_roster(args.roster.read_text(encoding='utf8'))
    if not args.check:
        originals(args.cache, args.fetch)
        solutions(args.cache, args.fetch)
    print('CVRPLIB X', len(rows), 'instances,', sum(r['optimal'] == 'yes' for r in rows),
          'marked optimal by CVRPLIB,', 'manifest checked' if args.check else '200 files verified')
