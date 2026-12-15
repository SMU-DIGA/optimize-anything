"""After timing, reconstruct TSPLIB edges and price each supplied optimum tour."""
from decimal import Decimal, localcontext
import gzip
from io import BytesIO
from itertools import combinations
from math import asin, cos, isqrt, sin, sqrt
import re
import tarfile

if __package__:
    from .panel import ARCHIVE, require, source
else:
    from panel import ARCHIVE, require, source


def _read(raw):
    header, section, data = re.split(
        r'(?m)^\s*(EDGE_WEIGHT_SECTION|NODE_COORD_SECTION|TOUR_SECTION)\s*$',
        raw.decode('latin1'), maxsplit=1)
    fields = dict(re.findall(r'(?m)^([A-Z_]+)\s*:\s*(\S+)', header))
    return fields, section, data.split()


def _explicit(fmt, n, tokens):
    if 'DISPLAY_DATA_SECTION' in tokens:
        tokens = tokens[:tokens.index('DISPLAY_DATA_SECTION')]
    values = list(map(int, tokens))
    size = {'FULL_MATRIX': n*n, 'UPPER_ROW': n*(n-1)//2, 'LOWER_DIAG_ROW': n*(n+1)//2}
    require(size.get(fmt) == len(values), 'Unexpected number of weights')

    def edge(i, j):
        if fmt == 'FULL_MATRIX':
            return values[n*i + j]
        a, b = min(i, j), max(i, j)
        if fmt == 'LOWER_DIAG_ROW':
            return values[b*(b+1)//2 + a]
        return 0 if a == b else values[a*(2*n-a-1)//2 + b-a-1]

    return [[edge(i, j) for j in range(n)] for i in range(n)]


def _angle(value):
    degrees = int(value)
    minutes = (value-degrees)*100
    return float(Decimal('3.141592') * (degrees + minutes/60) / 180)


def _coordinate_edges(metric, n, tokens):
    require(len(tokens) == 3*n and metric in ('ATT', 'EUC_2D', 'GEO'), 'Unknown coordinates')
    points = {int(i): (Decimal(x), Decimal(y))
              for i, x, y in zip(tokens[::3], tokens[1::3], tokens[2::3])}
    require(sorted(points) == list(range(1, n+1)), 'Unexpected city labels')
    if metric == 'GEO':
        coords = [tuple(map(_angle, points[i])) for i in sorted(points)]
    else:
        # Clear decimal denominators once so that half-distance ties and
        # exact multiples of sqrt(10) require no floating-point tolerance.
        scale = 10**max(0, max(-x.as_tuple().exponent for xy in points.values() for x in xy))
        coords = [(int(x*scale), int(y*scale)) for _, (x, y) in sorted(points.items())]
    matrix = [[0]*n for _ in range(n)]
    for i, j in combinations(range(n), 2):
        x, y = coords[i]
        u, v = coords[j]
        if metric == 'GEO':
            hav = sin((x-u)/2)**2 + cos(x)*cos(u)*sin((y-v)/2)**2
            d = 1 + int(2*6378.388*asin(sqrt(min(1, max(0, hav)))))
        else:
            sq = (x-u)**2 + (y-v)**2
            if metric == 'ATT':
                d = 1 + isqrt((sq-1)//(10*scale**2)) if sq else 0
            else:
                d = (isqrt(4*sq)//scale + 1)//2
        matrix[i][j] = matrix[j][i] = d
    return matrix


def _matrix(name, raw):
    fields, section, tokens = _read(raw)
    require(fields['NAME'] in (name, name+'.tsp') and fields['TYPE'] == 'TSP'
            and tokens.pop() == 'EOF', 'Wrong input '+name)
    metric, n = fields['EDGE_WEIGHT_TYPE'], int(fields['DIMENSION'])
    require(15 <= n <= 150, 'Outside TSP panel')
    if metric == 'EXPLICIT':
        require(section == 'EDGE_WEIGHT_SECTION', 'Missing weights')
        return _explicit(fields['EDGE_WEIGHT_FORMAT'], n, tokens)
    require(section == 'NODE_COORD_SECTION', 'Missing coordinates')
    with localcontext() as context:
        context.prec = 50
        return _coordinate_edges(metric, n, tokens)


def _tour(name, raw, matrix):
    fields, section, tokens = _read(raw)
    n = len(matrix)
    # rd100 omits DIMENSION. Some files end directly at the -1 sentinel.
    require(fields['NAME'] == name+'.opt.tour' and fields['TYPE'] == 'TOUR'
            and int(fields.get('DIMENSION', n)) == n and section == 'TOUR_SECTION'
            and tokens[n:] in (['-1'], ['-1', 'EOF']), 'Malformed tour '+name)
    order = [int(s)-1 for s in tokens[:n]]
    require(sorted(order) == list(range(n)), 'Invalid city permutation '+name)
    return sum(matrix[a][b] for a, b in zip(order, order[1:]+order[:1]))


def crosscheck(cache, matrices, references):
    """Check every provided cost matrix and all available tours in the pinned tar."""
    verified = []
    with tarfile.open(fileobj=BytesIO(source(cache, ARCHIVE)), mode='r:gz') as tar:
        members = set(tar.getnames())
        names = {m.removesuffix('.tsp.gz') for m in members if m.endswith('.tsp.gz')
                 and 15 <= int(re.search(r'(\d+)\.tsp\.gz$', m)[1]) <= 150}
        require(names == matrices.keys() and names <= references.keys(), 'Missing TSP input')
        for name in sorted(names):
            raw = gzip.decompress(tar.extractfile(name+'.tsp.gz').read())
            matrix = _matrix(name, raw)
            require(matrix == matrices[name], 'Distance mismatch '+name)
            member = name+'.opt.tour.gz'
            if member in members:
                raw = gzip.decompress(tar.extractfile(member).read())
                require(_tour(name, raw, matrix) == references[name], 'Tour cost mismatch '+name)
                verified.append(name)
    return verified
