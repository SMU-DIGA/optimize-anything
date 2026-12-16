"""Complete symmetric TSPLIB95, CVRPLIB X and XML100 populations.

No route files are included in the input bytes. The release solver's
supported dimensions and formats never determine the published roster.
"""
import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
import io
from itertools import product
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from tools.benchmarks.cvrp import catalog as x, verify
from tools.rsi.cvrp22 import panel as xml
from tools.rsi.tsp20 import panel as tsp

INDEX = x.ROOT / 'docs/benchmarks/final/routes.csv'
INDEX_SHA256 = '0f7e3b456da44405715af808dfaf961e3758ebc9e88d6dc8f5a4d9ac4a50120a'
FIELDS = 'family,suite,name,format,sense,reference_kind,reference,sha256,bytes,source'.split(',')
TSP, X, XML = 'tsplib95-tsp', 'cvrplib-x', 'cvrplib-xml100'
COUNTS = {TSP:111, X:100, XML:10_000}


def require(test, message):
    if not test:
        raise ValueError(message)


def row(suite, name, data, reference, source, proven=True):
    family, fmt = ('tsp', 'tsp') if suite == TSP else ('cvrp', 'vrp')
    return dict(family=family, suite=suite, name=name, format=fmt, sense='min',
                reference_kind='optimal' if proven else 'feasible', reference=str(reference),
                sha256=sha256(data).hexdigest(), bytes=str(len(data)), source=source)


def xml_names():
    """Official XML100 factorial design, in the publisher's group order."""
    cells = product(range(1,4), range(1,4), range(1,8), range(1,7))
    for i, (a,b,c,d) in enumerate(cells):
        for j in range(1, 28 if i < 172 else 27):
            yield f'XML100_{a}{b}{c}{d}_{j:02d}'


def _tours(download):
    archive = tsp.source(tsp.CACHE, tsp.ARCHIVE, download)
    html = tsp.source(tsp.CACHE, tsp.BEST, download).decode('latin1')
    costs = tsp.references()
    # The official table lists two costs for dsj1000. Only the CEIL_2D
    # version is present in the symmetric archive.
    variants = re.findall(r'dsj1000\s*:\s*(\d+)\s*\((\w+)\)', html)
    require(variants == [('18659688','EUC_2D'), ('18660188','CEIL_2D')], 'Changed dsj1000 table')
    costs['dsj1000'] = int(variants[1][0])
    with tarfile.open(fileobj=io.BytesIO(archive), mode='r:gz') as tar:
        members = sorted(s for s in tar.getnames() if s.endswith('.tsp.gz'))
        require(len(members) == COUNTS[TSP] and members == sorted(k+'.tsp.gz' for k in costs),
                'Incomplete symmetric TSPLIB95 roster')
        for member in members:
            name = member.removesuffix('.tsp.gz')
            data = gzip.decompress(tar.extractfile(member).read())
            header = dict(re.findall(r'(?m)^\s*([A-Z_]+)\s*:\s*(\S+)', data.decode('latin1')))
            # The publisher reuses the lin318 header for the fixed-edge
            # variant. Keep its own file name, constraints and objective.
            title = 'lin318' if name == 'linhp318' else name
            require(header['TYPE'] == 'TSP' and header['NAME'].removesuffix('.tsp') == title
                    and header['DIMENSION'] == re.search(r'\d+$', name)[0]
                    and (name != 'dsj1000' or header['EDGE_WEIGHT_TYPE'] == 'CEIL_2D')
                    and (name != 'linhp318' or b'FIXED_EDGES_SECTION\n1 214\n' in data),
                    'Unexpected TSPLIB input '+member)
            yield row(TSP, name, data, costs[name], tsp.URL+tsp.ARCHIVE+'#'+member), data


def _archive(folder, download):
    url, expected = xml.ARCHIVES[folder]
    path = xml.CACHE / (folder+'.7z')
    missing = download and not path.exists()
    if missing:
        with urlopen(url, timeout=90) as stream:
            blob = stream.read(16*1024**2)
    else:
        blob = path.read_bytes()
    require(sha256(blob).hexdigest() == expected, 'Unexpected XML100 archive '+folder)
    if missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as out:
            out.write(blob)
    return path


def _xml(download):
    # Authenticate whole publisher archives before extraction. Extract to a
    # private directory so partial runs cannot change the v23 sample cache.
    tar = shutil.which('bsdtar') or shutil.which('tar')
    if not tar or b'bsdtar' not in subprocess.check_output([tar, '--version']):
        raise RuntimeError('XML100 needs bsdtar (macOS tar or libarchive-tools on Linux)')
    names = list(xml_names())
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        for folder, prefix, ext in [('instances','XML/','.vrp'), ('solutions','','.sol')]:
            archive = _archive(folder, download)
            paths = subprocess.check_output([tar, '-tf', archive], text=True).splitlines()
            expected = [prefix+name+ext for name in names]
            require(sorted(p for p in paths if not p.endswith('/')) == expected,
                    'Incomplete XML100 archive '+folder)
            subprocess.run([tar, '-xf', archive, '-C', tmp], check=True)
        for name in names:
            member = 'XML/'+name+'.vrp'
            data = (tmp/member).read_bytes()
            sol = (tmp/(name+'.sol')).read_bytes()
            # 72 reference files append timing metadata after the route cost.
            sol = re.sub(rb'(?m)^Time [0-9]+(?:\.[0-9]+)?\s*\Z', b'', sol)
            cost = re.search(rb'(?m)^Cost\s+([0-9]+)(?:\.0+)?\s*\Z', sol)
            require(cost and re.search(rb'(?m)^NAME\s*:\s*(\S+)', data)[1].decode() == name,
                    'Unexpected XML100 record '+name)
            ref = int(cost[1])
            require(verify.check_solution(data, sol, ref)['customers'] == 100,
                    'Unexpected customer count for '+name)
            yield row(XML, name, data, ref, xml.ARCHIVES['instances'][0]+'#'+member), data


def _set_x(download):
    inputs = x.originals(fetch=download)
    solutions = x.solutions(fetch=download)
    for item in x.catalog():
        name, ref = item['name'], item['reference']
        data = inputs[name].read_bytes()
        meta = verify.check_solution(data, solutions[name].read_bytes(), int(ref))
        require(str(meta['customers']) == item['customers'] and str(meta['capacity']) == item['capacity'],
                'Changed X metadata '+name)
        yield row(X, name, data, ref, item['source'], item['optimal']=='yes'), data


def _read(download, suites):
    if TSP in suites:
        yield from _tours(download)
    seen = set()
    for suite, loader in ((X, _set_x), (XML, _xml)):
        if suite in suites:
            for item, data in loader(download):
                # Detect repetitions across both sets even after relabeling.
                key = sha256(tsp.encode(xml.fingerprint(data))).digest()
                require(key not in seen, 'Duplicate vehicle-routing problem '+item['name'])
                seen.add(key)
                yield item, data


def catalog(path=INDEX):
    blob = path.read_bytes()
    require(sha256(blob).hexdigest() == INDEX_SHA256, 'Changed final route manifest')
    reader = csv.DictReader(io.StringIO(blob.decode('utf-8')))
    rows = list(reader)
    require(reader.fieldnames == FIELDS and Counter(r['suite'] for r in rows) == COUNTS
            and len({r['sha256'] for r in rows}) == len({(r['suite'],r['name']) for r in rows}) == len(rows)
            and [r['name'] for r in rows if r['suite']==XML] == list(xml_names()),
            'Missing or duplicated final route records')
    return rows


def iter_models(download=False, *, suites=None):
    selected = COUNTS if suites is None else set(suites)
    require(set(selected) <= COUNTS.keys(), 'Unknown route suite')
    rows = (r for r in catalog() if r['suite'] in selected)
    for expected, (item, data) in zip(rows, _read(download, selected), strict=True):
        require(expected == item, 'Changed route record '+expected['name'])
        yield item, data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--download', action='store_true', help='Fetch missing pinned sources and verify')
    mode.add_argument('--verify', action='store_true', help='Verify cached problems and replay CVRP solutions')
    mode.add_argument('--check', action='store_true', help='Verify the frozen manifest offline')
    args = parser.parse_args()
    n = len(catalog()) if args.check else sum(1 for _ in iter_models(args.download))
    print(n, 'routing manifest rows checked' if args.check else 'routing inputs verified')
