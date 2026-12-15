"""Reconstruct the 98-entry Netlib LP summary table using pinned MPS mirrors."""
import argparse
import csv
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import tarfile
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
CSV = ROOT/'docs/benchmarks/lp.csv'
CACHE = ROOT/'artifacts/benchmarks/lp'
TABLE = 'https://netlib.org/lp/data/readme'
TABLE_SHA = '3e88f372892982e84ab41a65e005ecf1b4fbf19f3e8ada9fcb59a5ae87dd003c'
MIRRORS = (
    ('netlib', 'coin-or-tools/Data-Netlib', 'f1cc423067407d55d579c9c35fb01edf860dbc24'),
    ('ral', 'ralna/netlib-lp', '1a17a6aa3ad2223f0e36c0d3dc4c5c8b73e4b97e'),
)
# These seven are missing from the COIN-OR mirror. The RAL copies have an
# .SIF suffix but use only linear fixed-column MPS sections, kept verbatim.
RAL = {'pilot.ja', 'pilot.we', 'qap8', 'qap12', 'qap15', 'stocfor3', 'truss'}
CATALOG_SHA = '2a2dc03496f3eecbfd0efe42c90877753eae9eee9264eee736d0dc4b09df4648'


def require(test, message):
    if not test:
        raise ValueError(message)


def member(name):
    return (name.upper().replace('.', '-')+'.SIF' if name in RAL else name+'.mps.gz')


def url(name):
    _, repo, commit = MIRRORS[int(name in RAL)]
    return f'https://raw.githubusercontent.com/{repo}/{commit}/{member(name)}'


def prior():
    models = json.loads((ROOT/'docs/rsi-v6/protocol.json').read_bytes())['models']
    return {k[7:]: m['mps_sha256'] for k,m in models.items() if k.startswith('netlib-')}


def catalog():
    raw = CSV.read_bytes()
    require(sha256(raw).hexdigest() == CATALOG_SHA, 'Netlib catalog mismatch')
    rows = list(csv.DictReader(raw.decode('ascii').splitlines()))
    seen = prior()
    require(len({r['name'] for r in rows}) == len({r['sha256'] for r in rows}) == len(rows) == 98,
            'Wrong Netlib population')
    require({r['name']:r['sha256'] for r in rows if r['prior']=='1'} == seen, 'Netlib overlap')
    for r in rows:
        require(r['family']=='lp' and r['suite']=='netlib' and r['source']==url(r['name'])
                and r['prior'] in ('0','1') and int(r['variables']) > 0
                and int(r['constraints']) > 0, 'Wrong Netlib metadata')
    return rows


def cached(file, url, fetch):
    if not file.exists() and fetch:
        file.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=file.parent) as out, urlopen(url, timeout=120) as src:
            while chunk := src.read(1 << 20):
                require(out.tell()+len(chunk) < 64*1024**2, 'Unexpected LP archive size')
                out.write(chunk)
            out.flush()
            # Hard-link only a completed download. Never overwrite an existing cache.
            file.hardlink_to(out.name)
    return file


def summary(table):
    require(sha256(table).hexdigest() == TABLE_SHA, 'Unexpected Netlib table revision')
    section = table.decode('ascii').split('PROBLEM SUMMARY TABLE\n')[-1].split('BOUND-TYPE TABLE')[0]
    rows = {}
    for line in section.splitlines():
        if re.match(r'^[A-Z0-9.-]+\s+\d+\s+\d+\s+\d+\s', line):
            name, m, n, *_ = line.split()
            rows[name.lower().replace('vtp.base', 'vtpbase')] = int(n), int(m)-1
    require(len(rows) == 98, 'Incomplete LP summary')
    return rows


def dimensions(raw):
    lines = [line.rstrip() for line in raw.splitlines() if line.strip() and line[:1] != b'*']
    require(all(line.split()[0] in (b'NAME',b'ROWS',b'COLUMNS',b'RHS',b'BOUNDS',b'RANGES',b'ENDATA')
                for line in lines if line[:1] != b' '), 'Nonlinear SIF record')
    start, cols = lines.index(b'ROWS'), lines.index(b'COLUMNS')
    end = next(i for i in range(cols+1, len(lines)) if lines[i][:1] != b' ')
    return (len({line[4:12].strip() for line in lines[cols+1:end]}),
            sum(line[1:3].strip()!=b'N' for line in lines[start+1:cols]))


def rebuild(cache, fetch):
    table = summary(cached(cache/'table.txt', TABLE, fetch).read_bytes())
    by_member = {member(k):k for k in table}
    seen, result = prior(), {}
    for tag, repo, rev in MIRRORS:
        archive = cached(cache/(tag+'.tar.gz'), f'https://codeload.github.com/{repo}/tar.gz/{rev}', fetch)
        with tarfile.open(archive, 'r|gz') as src:
            for item in src:
                filename = item.name.split('/')[-1]
                name = by_member.get(filename)
                if name is None or (name in RAL) != (tag=='ral'):
                    continue
                require(item.isfile() and item.size <= 32*1024**2 and name not in result,
                        'Invalid LP archive member')
                raw = src.extractfile(item).read()
                if name not in RAL:
                    with gzip.GzipFile(fileobj=BytesIO(raw)) as gz:
                        raw = gz.read(32*1024**2 + 1)
                    require(len(raw) <= 32*1024**2, 'Oversized LP model')
                n, m = dimensions(raw)
                # BOEING1 has 351 constraint rows plus the objective in this
                # file. The historical table reports 351 including the objective.
                require((n, m-int(name=='boeing1')) == table[name], 'Changed LP dimensions '+name)
                digest = sha256(raw).hexdigest()
                require(seen.get(name, digest) == digest, 'Changed prior MPS')
                result[name] = (dict(family='lp', suite='netlib', name=name, variables=str(n),
                                     constraints=str(m), sha256=digest, source=url(name),
                                     prior=str(int(name in seen))), raw)
    require(result.keys()==table.keys(), 'Missing Netlib entry')
    return {k:result[k] for k in sorted(result)}


def originals(cache=CACHE, fetch=False):
    rows = catalog()
    paths = {r['name']:cache/(r['name']+'.mps') for r in rows}
    if fetch and not all(p.is_file() for p in paths.values()):
        rebuilt = rebuild(cache, fetch)
        require([row for row,_ in rebuilt.values()] == rows, 'Wrong Netlib sources')
        for name, (_, raw) in rebuilt.items():
            if not paths[name].exists():
                with paths[name].open('xb') as out:
                    out.write(raw)
    for row in rows:
        file = paths[row['name']]
        require(sha256(file.read_bytes()).hexdigest()==row['sha256'], 'LP input mismatch '+file.name)
    return paths


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    modes = parser.add_mutually_exclusive_group(required=True)
    for name in ('check','fetch','verify'):
        modes.add_argument('--'+name, action='store_true')
    args = parser.parse_args()
    if not args.check:
        originals(args.cache, args.fetch)
    print('Netlib summary table:', len(catalog()), 'models,', len(prior()), 'prior inputs')
