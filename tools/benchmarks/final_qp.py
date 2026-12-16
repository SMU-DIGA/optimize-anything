"""Complete Maros–Mészáros and QPLIB inputs for RSI final evaluation.

Only the inventory is published. Download the unmodified inputs locally.
QPLIB data by Furini et al., https://doi.org/10.1007/s12532-018-0147-4
(CC BY 4.0, https://creativecommons.org/licenses/by/4.0/).
See docs/benchmarks/final/qp.md for the source snapshots and transformations.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from decimal import Decimal
from hashlib import sha256
import html
from io import StringIO
from pathlib import Path
import re
from zipfile import ZipFile

from . import convex, nonconvex
from .nonconvex import obtain, require

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT/'artifacts/benchmarks/final-qp'
INDEX = ROOT/'docs/benchmarks/final/qp.csv'
FIELDS = ('family','suite','name','format','sense','reference_kind','reference','sha256','bytes','source')
MAROS = 'maros-meszaros'
COUNTS = {MAROS:138, 'qplib':453}
MIRROR = 'optimizers/maros-meszaros-mirror'
REV = '9adfb5707b1e0b83a2e0a26cc8310704ff01b7c1'
ARCHIVE = f'https://codeload.github.com/{MIRROR}/zip/{REV}'
PREFIX = f'maros-meszaros-mirror-{REV}/'
MAROS_SOURCE = f'https://raw.githubusercontent.com/{MIRROR}/{REV}/'
MAROS_TABLE = ('https://raw.githubusercontent.com/YimingYAN/QP-Test-Problems/'
               '871cc300154cfb438acc20f52b2c585db3f11e31/QPS_Files/00README.QP')
SOLU = nonconvex.BASE + 'qplib.solu'
INDEX_SHA256 = '522dc95e3a380eb97879da68dddd52dd09d2542bc2c0591c3440e813644e2150'
SOURCES = {
    '00README.QP': (MAROS_TABLE, 'cde81a616bbcb6379190ce845295be034c6676ca247e4484d5d8b7ead0daf4ce'),
    'instances.html': (nonconvex.INDEX, '91d3a372b211d3f9dfc9ead011e6fcdb613cc5883025c70bfce9139b83f32258'),
    'qplib.solu': (SOLU, '5095c3a225d07e8e9c722cee931b21e0a5b3760261c72e5a7cc7a3c303c9e8ee'),
}


def decimal(s):
    value = Decimal(s)
    require(value.is_finite(), 'Nonfinite reference')
    return format(value, 'f')


def maros_table(raw):
    """Match the BPMPD table to every name and dimension in the earlier MAT census."""
    old = {r['name']:r for r in convex.catalog()}
    table = {}
    for line in raw.decode('ascii').splitlines():
        if re.match(r'^\S+\s+\d+\s+\d+', line):
            name, m, n, _, _, _, cost = line.split()
            name = re.sub(r'^CVXQP([123])([SML])$', r'CVXQP\1_\2', name.upper())
            require(name in old and name not in table and
                    (m,n) == (old[name]['constraints'],old[name]['variables']),
                    'Unexpected BPMPD problem '+name)
            table[name] = decimal(cost)
    require(table.keys() == old.keys(), 'Incomplete Maros–Mészáros roster')
    return table


def qplib_table(listing, solutions):
    # The old module authenticates all 453 rows before taking its 102-row subset.
    nonconvex.population(listing)
    table = {}
    body = listing.decode().split('<TBODY>')[-1].split('</TBODY>')[0]
    for tr in re.findall(r'<TR\b[^>]*>(.*?)</TR>', body, re.S):
        cells = [html.unescape(re.sub(r'<[^>]+>', '', td)).strip()
                 for td in re.findall(r'<TD\b[^>]*>(.*?)</TD>', tr, re.S)]
        name = 'QPLIB_'+cells[0].partition(' ')[0]
        code = cells[2]+cells[5]+cells[9]
        table[name] = (code, cells[6], cells[10])
    refs = {}
    for line in solutions.decode('ascii').splitlines():
        status, name, cost = line.split()
        require(status == '=best=' and name in table and name not in refs, 'Bad QPLIB solution entry')
        refs[name] = decimal(cost)
    require(len(table) == 453 and len(refs) == 447, 'Incomplete QPLIB snapshot')
    return table, refs


def qplib_header(raw, name, metadata):
    code, n, m = metadata
    fields = [s.split(b'#',1)[0].strip().decode('ascii') for s in raw[:2048].splitlines()[:5]]
    # Bounds-only and unconstrained models omit the constraint count.
    count = '0' if code[2] in 'BN' else fields[4]
    require((fields[0],fields[1],fields[3],count) == (name,code,n,m)
            and fields[2] in ('minimize','maximize'), 'QPLIB header mismatch '+name)
    family = ('mi' if code[1] != 'C' else '') + ('qp' if code[2] in 'BNL' else 'qcqp')
    return family, fields[2][:3]


def catalog(path=INDEX):
    """Validate the entire roster offline, including cases without reference values."""
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == INDEX_SHA256, 'Changed final QP manifest')
    reader = csv.DictReader(StringIO(raw.decode('ascii')))
    rows = list(reader)
    require(tuple(reader.fieldnames) == FIELDS and
            Counter(r['suite'] for r in rows) == COUNTS and
            len({(r['suite'], r['name']) for r in rows}) == len(rows), 'Incomplete QP roster')
    require({r['name'] for r in rows if r['suite'] == MAROS} ==
            {r['name'] for r in convex.catalog()}, 'Historical MAT roster mismatch')
    by_name = {r['name']:r for r in rows if r['suite'] == 'qplib'}
    for old in nonconvex.catalog():
        row = by_name.get(old['name'])
        require(row and row['sha256'] == old['sha256'] and row['sense'] == old['sense'][:3],
                'Historical QPLIB input mismatch')
    return rows


def validate(row, raw):
    require(str(len(raw)) == row['bytes'] and sha256(raw).hexdigest() == row['sha256'],
            'Changed quadratic input '+row['name'])


def maros_files(cache, download, rows):
    archive = cache/'maros.zip'
    names = {PREFIX+r['name']+'.SIF':r for r in rows}
    def check(path):
        with ZipFile(path) as z:
            members = [m for m in z.infolist() if m.filename.endswith('.SIF')]
            require(len(members) == len(names) and {m.filename for m in members} == names.keys(),
                    'Changed SIF roster')
            for member in members:
                require(str(member.file_size) == names[member.filename]['bytes'], 'Changed SIF size')
                validate(names[member.filename], z.read(member))
    # Authenticate individual SIF members, independent of ZIP compression parameters.
    obtain(archive, ARCHIVE, 48 << 20, check, download)
    with ZipFile(archive) as z:
        for key,row in names.items():
            yield row,z.read(key)


def qplib_path(name, cache):
    # Reuse the original 102 files only in the standard shared cache.
    old = nonconvex.CACHE/(name+'.qplib')
    if cache == CACHE and old.is_file():
        return old
    return cache/'qplib'/(name+'.qplib')


def iter_models(download=False, *, suites=None, cache=CACHE):
    """Read only requested suites, always validating the full frozen roster."""
    selected = set(COUNTS) if suites is None else set(suites)
    require(selected and selected <= COUNTS.keys(), 'Unknown quadratic suite')
    rows = catalog()
    if MAROS in selected:
        yield from maros_files(cache,download,[r for r in rows if r['suite']==MAROS])
    if 'qplib' not in selected:
        return
    models = [r for r in rows if r['suite']=='qplib']
    if download:
        def fetch(row):
            path = qplib_path(row['name'],cache)
            if not path.exists():
                obtain(path, row['source'], int(row['bytes']),
                       lambda p: validate(row,p.read_bytes()), True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(fetch,models))
    for row in models:
        path = qplib_path(row['name'],cache)
        require(path.stat().st_size == int(row['bytes']), 'Changed QPLIB size '+row['name'])
        raw = path.read_bytes()
        validate(row,raw)
        yield row,raw


def audit_sources(cache=CACHE, download=False):
    """Check reference provenance independently. Never refresh scores in place."""
    for name,(url,digest) in SOURCES.items():
        def check(path):
            require(sha256(path.read_bytes()).hexdigest() == digest, 'Changed QP snapshot '+name)
        obtain(cache/name, url, 2 << 20, check, download)
    maros = maros_table((cache/'00README.QP').read_bytes())
    table, refs = qplib_table((cache/'instances.html').read_bytes(),(cache/'qplib.solu').read_bytes())
    alias = {}
    for row,raw in iter_models(download=download,cache=cache):
        name = row['name']
        if row['suite'] == MAROS:
            require(raw[:96].split()[:2] == [b'NAME', name.encode()] and b'\nROWS' in raw,
                    'Wrong Maros–Mészáros name '+name)
            if name in ('HS268','S268'):
                alias[name] = raw.partition(b'\nROWS')[2]
            expected = ('qp','qps','min','numerical',maros[name],MAROS_SOURCE+name+'.SIF')
        else:
            family, sense = qplib_header(raw,name,table[name])
            expected = (family,'qplib',sense,'feasible' if name in refs else 'unknown',
                        refs.get(name,''),nonconvex.BASE+'qplib/'+name+'.qplib')
        require(tuple(row[k] for k in ('family','format','sense','reference_kind','reference','source'))
                == expected, 'Changed QP metadata '+name)
    require(alias['HS268'] == alias['S268'], 'Changed HS268/S268 alias')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    mode = parser.add_mutually_exclusive_group(required=True)
    for option in ('check','download','verify'):
        mode.add_argument('--'+option,action='store_true')
    parser.add_argument('--sources',action='store_true',help='also authenticate original reference tables')
    args = parser.parse_args()
    if args.check and args.sources:
        parser.error('--sources requires --verify or --download')
    if args.sources:
        audit_sources(args.cache,args.download)
    elif not args.check:
        for _ in iter_models(args.download,cache=args.cache):
            pass
    rows = catalog()
    print(f'Checked {len(rows)} quadratic models, 138 Maros–Mészáros and 453 QPLIB',
          '(manifest only)' if args.check else '(all bytes)')


if __name__ == '__main__':
    main()
