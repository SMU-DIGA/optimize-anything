"""Pinned small public cases for the experimental tracks. No network at evaluation time."""
import argparse
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / 'artifacts/rsi/tracks/sources'
INDEX = Path(__file__).with_name('track_sources.json')
MAT = 'https://raw.githubusercontent.com/qpsolvers/maros_meszaros_qpbenchmark/afa738d9a66aca7f5ae223034c72f2e9c6866aff/data/'
SIF = 'https://raw.githubusercontent.com/ralna/SIF/54588673de0b7105a0e78d432a767236cbfd27a4/'
GAMS = 'https://minlplib.org/gms/'


def url(filename):
    return {'.SIF': SIF, '.mat': MAT, '.gms': GAMS}[Path(filename).suffix] + filename


def originals(directory, fetch=False):
    """Optional byte-for-byte source audit. Never execute downloaded files."""
    for filename, entry in json.loads(INDEX.read_text()).items():
        path = directory / filename
        if not path.exists() and fetch:
            with urllib.request.urlopen(url(filename), timeout=30) as response:
                blob = response.read(1024 * 1024)
            if sha256(blob).hexdigest() != entry['sha256']:
                raise ValueError(f'Unexpected download for {filename}')
            directory.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)
        if sha256(path.read_bytes()).hexdigest() != entry['sha256']:
            raise ValueError(f'Source changed for {filename}')
        if filename.endswith('.mat') and read_qp(path) != entry['model']:
            raise ValueError(f'Converted problem changed for {filename}')


def number(x):
    return str(F(str(x)))


def read_qp(path):
    """Read the selected MAT files. Retain the actual finite 1e20 box sentinels."""
    from scipy.io import loadmat
    data = loadmat(path)
    vector = lambda k: [number(x) for x in data[k].reshape(-1)]
    matrix = lambda k: [list(map(number, row)) for row in data[k].toarray()]
    a, q, lower, upper = matrix('A'), vector('q'), vector('l'), vector('u')
    n = len(q)
    if (len(a) != len(lower) or len(a) != len(upper) or
            a[-n:] != [[str(int(i == j)) for j in range(n)] for i in range(n)]):
        raise ValueError('Expected final identity block')
    variables = [dict(name=f'x{i}', kind='continuous', lower=l, upper=u)
                 for i, (l, u) in enumerate(zip(lower[-n:], upper[-n:]))]
    rows = []
    for i, coeffs in enumerate(a[:-n]):
        l, u = lower[i], upper[i]
        for relation, rhs in ([('eq', l)] if l == u else [('ge', l), ('le', u)]):
            rows.append(dict(name=f'r{i}-{relation}', relation=relation, rhs=rhs, coefficients=coeffs))
    linear = dict(name='maros-' + path.stem.lower(), sense='min', variables=variables,
                  objective=q, constraints=rows)
    # Both OA and the candidate receive the same variable-dependent objective.
    return dict(kind='quadratic', model=dict(linear=linear, quadratic=matrix('P')))


def qp_cases():
    for filename, spec in json.loads(INDEX.read_text()).items():
        if filename.endswith('.mat'):
            model = spec['model']
            yield dict(name=model['model']['linear']['name'], family='Maros-Meszaros',
                       split=spec['split'], sense='min', model=model, source=url(filename),
                       source_sha256=spec['sha256'], objective_offset=spec['offset'])


def nonlinear_cases():
    """Manual polynomial transcriptions of the indexed GAMS/SIF models.

    Eliminate only the GAMS objective variable. A tuple contains a coefficient
    followed by the powers in the original column order.
    """
    specs = json.loads(INDEX.read_text())

    def case(filename, bounds, objective, *constraints, reference=None):
        def poly(rows):
            return [dict(coefficient=number(c), powers=p) for c, *p in rows]
        spec = specs[filename]
        family = 'CUTEst' if filename.endswith('.SIF') else 'MINLPLib'
        name = family.lower() + '-' + Path(filename).stem.lower()
        variables = [dict(name=f'x{i+1}', lower=str(l), upper=str(u), kind='continuous')
                     for i, (l, u) in enumerate(bounds)]
        rows = [dict(name=f'c{i}', relation=op, rhs=str(rhs), polynomial=poly(p))
                for i, (op, rhs, p) in enumerate(constraints)]
        model = dict(name=name, sense='min', variables=variables, objective=poly(objective), constraints=rows)
        result = dict(name=name, family=family, split=spec['split'], sense='min',
                      model=dict(kind='polynomial', model=model), source=url(filename),
                      source_sha256=spec['sha256'])
        if reference is not None:
            result['reference'] = str(reference)
        return result

    yield case('ex4_1_1.gms', [(-2, 11)], [(1, 6), ('-2.08', 5), ('.4875', 4), ('7.1', 3),
                                          ('-3.95', 2), (-1, 1), ('.1', 0)])
    yield case('ex4_1_4.gms', [(-5, 5)], [(4, 2), (-4, 3), (1, 4)], reference=0)
    yield case('ex4_1_6.gms', [(-5, 5)], [(1, 6), (-15, 4), (27, 2), (250, 0)], reference=7)
    yield case('ex4_1_7.gms', [(-5, 5)], [(1, 4), (-3, 3), ('-1.5', 2), (10, 1)])
    yield case('ex4_1_8.gms', [(0, 2), (0, 3)], [(1, 0, 2), (-7, 0, 1), (-12, 1, 0)],
               ('eq', 2, [(2, 4, 0), (1, 0, 1)]))
    yield case('st_e01.gms', [(0, 6), (0, 4)], [(-1, 1, 0), (-1, 0, 1)],
               ('le', 4, [(1, 1, 1)]), reference='-20/3')
    yield case('HS18.SIF', [(2, 50), (0, 50)], [('.01', 2, 0), (1, 0, 2)],
               ('ge', 25, [(1, 1, 1)]), ('ge', 25, [(1, 2, 0), (1, 0, 2)]), reference=5)
    yield case('HS45.SIF', [(0, i) for i in range(1, 6)],
               [(2, 0, 0, 0, 0, 0), ('-1/120', 1, 1, 1, 1, 1)], reference=1)
    yield case('HS71.SIF', [(1, 5)] * 4,
               [(1, 2, 0, 0, 1), (1, 1, 1, 0, 1), (1, 1, 0, 1, 1), (1, 0, 0, 1, 0)],
               ('ge', 25, [(1, 1, 1, 1, 1)]),
               ('eq', 40, [(1, 2, 0, 0, 0), (1, 0, 2, 0, 0), (1, 0, 0, 2, 0), (1, 0, 0, 0, 2)]))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch', action='store_true')
    parser.add_argument('--cache', type=Path, default=CACHE)
    opts = parser.parse_args()
    originals(opts.cache, opts.fetch)
    print('Verified original file hashes and MAT conversions.')
