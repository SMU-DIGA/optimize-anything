"""TSPLIB95 inputs and the sealed 15–150 city symmetric panel. No tour files enter workers."""
import argparse
import csv
import gzip
import hashlib
import io
import json
from math import acos, ceil, cos, hypot, isfinite, sqrt
from pathlib import Path
import re
import tarfile
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PUBLIC = ROOT / 'docs/rsi-v21'
CACHE = ROOT / 'artifacts/benchmarks/tsp21'
URL = 'https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/tsp/'
ARCHIVE = 'ALL_tsp.tar.gz'
BEST = 'TSP-BEST.html'
HASHES = {
    ARCHIVE: '0b0b9a2958ea0ac7c854bf2589b37b76b38b27bca04815d86489e4d76fa3ac61',
    BEST: '024f3968adbbe0275e9ee7f7b86ad5b12e553052e7ec3c0d3d8ef762d1732e8e',
}


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def source(cache, name, fetch=False):
    path = cache / name
    if not path.exists() and fetch:
        with urlopen(URL + name, timeout=60) as response:
            data = response.read(8 * 1024**2)
        require(digest(data) == HASHES[name], 'Unexpected download ' + name)
        cache.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(data)
    data = path.read_bytes()
    require(digest(data) == HASHES[name], 'Unexpected source ' + name)
    return data


def parse(raw):
    """Read the symmetric subset in this panel. Display coordinates never define explicit costs."""
    lines = [line.strip() for line in raw.decode('latin1').splitlines() if line.strip()]
    require(lines and lines[-1] == 'EOF', 'Missing TSPLIB terminator')
    fields = {}
    for pos, line in enumerate(lines):
        if line.endswith('_SECTION'):
            break
        key, sep, value = line.partition(':')
        key = key.strip()
        require(sep and (key not in fields or key == 'COMMENT'), 'Invalid header')
        fields[key] = value.strip()
    n = int(fields['DIMENSION'])
    kind = fields['EDGE_WEIGHT_TYPE']
    require(fields['TYPE'] == 'TSP' and 3 <= n <= 150, 'Expected symmetric TSP')
    items = ' '.join(lines[pos + 1:-1]).split()
    matrix = [[0] * n for _ in range(n)]
    if kind == 'EXPLICIT':
        require(lines[pos] == 'EDGE_WEIGHT_SECTION', 'Missing costs')
        if 'DISPLAY_DATA_SECTION' in items:
            items = items[:items.index('DISPLAY_DATA_SECTION')]
        form = fields['EDGE_WEIGHT_FORMAT']
        if form == 'FULL_MATRIX':
            indices = [(i, j) for i in range(n) for j in range(n)]
        elif form == 'LOWER_DIAG_ROW':
            indices = [(i, j) for i in range(n) for j in range(i + 1)]
        elif form == 'UPPER_ROW':
            indices = [(i, j) for i in range(n) for j in range(i + 1, n)]
        else:
            raise ValueError('Unsupported matrix layout')
        for (i, j), value in zip(indices, items, strict=True):
            matrix[i][j] = int(value)
            if form != 'FULL_MATRIX':
                matrix[j][i] = int(value)
    else:
        require(lines[pos] == 'NODE_COORD_SECTION' and len(items) == 3*n
                and kind in ('EUC_2D', 'ATT', 'GEO'), 'Expected 2D coordinates')
        points = {}
        for k in range(0, 3*n, 3):
            point = tuple(map(float, items[k+1:k+3]))
            require(all(isfinite(v) for v in point), 'Invalid coordinate')
            if kind == 'GEO':
                # TSPLIB specifies this truncated pi, degrees followed by minutes.
                point = tuple(3.141592 * (int(v) + 5*(v-int(v))/3) / 180 for v in point)
            points[int(items[k])-1] = point
        require(points.keys() == set(range(n)), 'Missing or duplicate node')
        for i in range(n):
            x, y = points[i]
            for j in range(i):
                a, b = points[j]
                if kind == 'EUC_2D':
                    value = int(hypot(x-a, y-b) + 0.5)
                elif kind == 'ATT':
                    value = ceil(sqrt(((x-a)**2 + (y-b)**2)/10))
                else:
                    q = cos(y-b)
                    value = int(6378.388 * acos(0.5*((1+q)*cos(x-a) - (1-q)*cos(x+a))) + 1)
                matrix[i][j] = matrix[j][i] = value
    require(all(matrix[i][i] == 0 and all(0 <= matrix[i][j] == matrix[j][i] for j in range(i))
                for i in range(n)), 'Invalid distance matrix')
    return fields['NAME'].removesuffix('.tsp'), kind, matrix


def group(name):
    family = re.sub('[0-9]+$', '', name)
    if family.startswith(('kro', 'bay')):
        family = family[:3]
    split = ('regression' if name in ('gr17', 'fri26') else
             'related' if family == 'gr' else 'held_out')
    return family, split


def originals(cache=CACHE, fetch=False):
    archive = source(cache, ARCHIVE, fetch)
    result = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode='r:gz') as tar:
        names = [s for s in tar.getnames() if s.endswith('.tsp.gz')]
        require(len(set(names)) == len(names) == 111, 'Changed symmetric population')
        for member in sorted(names):
            name = member.removesuffix('.tsp.gz')
            n = int(re.search('[0-9]+$', name)[0])
            if 15 <= n <= 150:
                result[name] = gzip.decompress(tar.extractfile(member).read())
    require(len(result) == 40, 'Unexpected size screen')
    return result


def references(cache=CACHE, fetch=False):
    html = source(cache, BEST, fetch).decode('latin1')
    plain = re.sub('<[^>]+>', ' ', html)
    return {name:int(cost) for name, cost in re.findall(r'([a-zA-Z0-9]+)\s*:\s*(\d+)', plain)
            if name != 'dsj1000'}  # Two distance conventions, outside this panel.


def catalog(inputs):
    output = io.StringIO()
    writer = csv.writer(output, lineterminator='\n')
    writer.writerow(['name','series','split','cities','metric','input_sha256','matrix_sha256'])
    for name, raw in sorted(inputs.items()):
        label, kind, matrix = parse(raw)
        require(label == name and len(matrix) == int(re.search('[0-9]+$', name)[0]), 'Wrong name or dimension')
        writer.writerow([name, *group(name), len(matrix), kind, digest(raw), digest(encode(matrix))])
    return output.getvalue().encode()


def models():
    with (PUBLIC/'instances.csv').open() as stream:
        return {r['name']:dict(r, cities=int(r['cities'])) for r in csv.DictReader(stream)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--fetch', action='store_true')
    opts = parser.parse_args()
    raw = originals(opts.cache, opts.fetch)
    require(catalog(raw) == (PUBLIC/'instances.csv').read_bytes(), 'Panel mismatch')
    require(raw.keys() <= references(opts.cache, opts.fetch).keys(), 'Missing reference')
    print('Verified both sources and all 40 TSPLIB inputs and matrices.')
