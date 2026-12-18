"""Native development panel with three size bands in each of four tracks.

Run python3 -S -m tools.benchmarks.feedback_native_v2 prepare once to obtain
the TSPLIB archive, XML100 instances (bsdtar) and three CVRPLIB X files.
Use verify to check cached original bytes and the converted JSON offline.
Only digests and metadata belong in the repository. The converted Maros
references follow docs/rsi-tracks/evidence.jsonl and omit MAT constants.
"""
import argparse
from fractions import Fraction
from itertools import chain, combinations, islice
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.rsi.cvrp22 import panel as xml
from tools.rsi.tsp20 import panel as tsp
from tools.rsi import track_sources
from tools.scaling import cases as scaling
from . import feedback_native as v1, final_catalog
from .cvrp import catalog as x, verify as vehicle
from .feedback_native import attempt, verify
from .peers import digest, encode, require


# Pin the CLI JSON separately from the original bytes in the final roster.
ROUTES = {
    'fri26': ('small', 'medium', '26 cities',
              'Use explicit symmetric weights instead of geometric distances.',
              'd7cebb40d577a09cb00ccc1d251b7ed2f3a51644895dcf4c3c604824c3b7e832'),
    'att48': ('medium', 'medium', '48 cities',
              'Exercise the TSPLIB pseudo-Euclidean ATT distance rule.',
              '51f84541a556ee1a055c07494595f03859abefd6a4f78d4f9fb8a0ab1ad5223b'),
    'berlin52': ('medium', 'easy', '52 cities',
                 'Check a compact Euclidean tour against a published optimum.',
                 '0ec4b0ffea9ec956fc2780f02606c89c1656f902de88e3c777f020e1960c6b10'),
    'eil76': ('medium', 'medium', '76 cities',
              'Check tour exchanges on a grid with many rounded distance ties.',
              'ff1a859e88b0919b0a12ce448998b98d553e52502c6e0ee9f720fad32bef5390'),
    'gr137': ('large', 'hard', '137 cities',
              'Check geographic edge weights and bounds on a large tour.',
              '5a5c0001f3665ff248c72ec8040332626e3394d1b0ba726e763f8681046de78f'),
    'ch150': ('large', 'hard', '150 cities',
              'Exercise the largest supported symmetric tour at 150 cities.',
              '9b551dd52d11a6e60a619074381b5969a0cff26a42fda382975930df5b81d709'),
    'XML100_1111_01': ('medium', 'easy', '100 customers, capacity 4',
                       'Check short routes with identical unit demands.',
                       'b34c9e98604cfeb703a283066151929ae74700748466019c9b9bb15cff2197d0'),
    'XML100_3356_01': ('medium', 'hard', '100 customers, capacity 2040',
                       'Test long routes with heterogeneous demands at the same customer count.',
                       '7914264215acfd0c7fbc6a0f6b791c66de456b8953c37f766e3ec83e5d4487c3'),
    'X-n153-k22': ('large', 'medium', '152 customers, capacity 144',
                   'Balance demands ranging from 1 to 98 across a large fleet.',
                   'fe4bb7b63da510f25442429908ec29b774030df12d6b30129ee8bede7b6727d4'),
    'X-n219-k73': ('large', 'hard', '218 customers, capacity 3',
                   'Test grouping when each truck can visit at most three customers.',
                   '80f7128a59e7f62217e61b6dd6d1721d7c466addb228b76905e8d50e9190f20d'),
    'X-n256-k16': ('large', 'hard', '255 customers, capacity 1225',
                   'Stress large load exchanges one customer below the native limit.',
                   'b0ba22b75c189e96f5db68247e84c447f9039b6627b0529e8e86138860442f08'),
}


def _tight_qp(n):
    """All pair bounds imply mean(x) <= 1/2. Concavity gives 3n/4 at x_i=1/2."""
    problem = scaling.model('qp', n, 0)
    body = problem['model']
    sets = chain(combinations(range(n), 2), combinations(range(n), 3))
    rows = [dict(name=f'r{i}', coefficients=[str(int(j in group)) for j in range(n)],
                 relation='le', rhs=str(Fraction(len(group), 2)))
            for i, group in enumerate(islice(sets, 64 - 2*n))]
    body['linear'].update(name=f'tight-qp-{n}', sense='max', objective=['2']*n, constraints=rows)
    body['quadratic'] = [['-2' if i == j else '0' for j in range(n)] for i in range(n)]
    return problem


def _coupled(n):
    """Sum (x_i^4-1)^2 and adjacent (x_i-x_{i+1})^2 with a tight ball constraint."""
    def term(c, indices=(), power=1):
        return dict(coefficient=str(c), powers=[power if i in indices else 0 for i in range(n)])

    objective = [term(n)]
    for i in range(n):
        objective.extend([term(1, [i], 8), term(-2, [i], 4),
                          term(1 if i in (0, n-1) else 2, [i], 2)])
        if i:
            objective.append(term(-2, [i-1, i]))
    ball = dict(name='ball', relation='le', rhs=str(n), polynomial=[term(1, [i], 2) for i in range(n)])
    variables = [dict(name=f'x{i}', lower='-2', upper='2', kind='continuous') for i in range(n)]
    return dict(kind='polynomial', model=dict(name=f'coupled-degree8-{n}', sense='min',
                variables=variables, objective=objective, constraints=[ball]))


def _local():
    # Preserve all v1 controls with their original digests and selection reasons.
    original = {
        'maros-hs35mod': ('small', 'medium'), 'maros-hs51': ('medium', 'easy'),
        'qp-8-0': ('large', 'medium'), 'sfu-rosenbrock-2d': ('small', 'medium'),
        'cutest-hs71': ('medium', 'hard'), 'integer-st-e01-max': ('small', 'easy'),
        'tsp-directed-6': ('small', 'easy'), 'ortools-tsp': ('small', 'easy'),
        'tour-uniform-100': ('large', 'hard'), '仓库配送': ('small', 'easy'),
        'delivery-clusters-32': ('small', 'medium'), 'delivery-uniform-100': ('medium', 'medium'),
    }
    models = {p['model'].get('linear', p['model'])['name']: (t, s, p, ref, reason)
              for t, s, p, ref, reason in v1._models()}
    for name, (band, difficulty) in original.items():
        yield (*models[name], band, difficulty, False)

    qp = {c['name']: c['model'] for c in track_sources.qp_cases()}
    for name, ref, band, difficulty, reason in (
        ('maros-tame', '0', 'small', 'easy', 'Check a rank-deficient Hessian with one equality.'),
        ('maros-zecevic2', '-33/8', 'small', 'easy', 'Check a linear direction in a convex quadratic.'),
        ('maros-hs76', '-103/22', 'medium', 'medium', 'Test coupled rows and a fractional right-hand side.'),
        ('maros-hs268', '-14463', 'medium', 'hard', 'Exercise dense curvature and large coefficients.'),
    ):
        yield 'convex-qp', 'maros-json', qp[name], ref, reason, band, difficulty, False
    for n in (8, 9):
        reason = ('Check 64 canonical rows with every pair and triple row tight.' if n == 8 else
                  'Probe rejection at nine variables beyond the eight-variable QP limit.')
        yield ('convex-qp', 'oa-tight', _tight_qp(n), str(Fraction(3*n, 4)), reason,
               'large', 'hard', n > 8)

    nonlinear = {c['name']: c for c in track_sources.nonlinear_cases()}
    for name, band, reason in (
        ('minlplib-ex4_1_6', 'small', 'Check multiple wells in one variable at degree six.'),
        ('cutest-hs45', 'medium', 'Check monotone multilinear search on five unequal boxes.'),
    ):
        c = nonlinear[name]
        yield 'nonconvex', c['family'].lower()+'-json', c['model'], c['reference'], reason, band, 'easy', False
    wells = scaling.model('quartic', 8, 0)
    optimum = -sum(Fraction(t['coefficient']) for t in wells['model']['objective'] if sum(t['powers']) == 4)
    yield ('nonconvex', 'oa-scaling', wells, str(optimum), 'Check eight separable double wells.',
           'large', 'medium', False)
    for n, band, difficulty, reason in (
        (4, 'medium', 'medium', 'Exercise the maximum polynomial degree under a ball constraint.'),
        (8, 'large', 'hard', 'Couple eight double wells at the variable and degree limits.'),
        (9, 'large', 'hard', 'Probe rejection above the eight-variable polynomial limit.'),
    ):
        yield 'nonconvex', 'oa-coupled', _coupled(n), '0', reason, band, difficulty, n > 8

    distances = models['ortools-tsp'][2]['model']['distances']
    delivery = dict(type='vehicle_routing', name='grid-pairs-16', capacity=2, demands=[0]+[1]*16,
                    distances=[list(map(int, row)) for row in distances])
    yield ('cvrp', 'oa-grid', dict(kind='combinatorial', model=delivery), '9700',
           'Check pair assignments on the OR-Tools grid with the first stop as depot.',
           'small', 'easy', False)


def _size(track, m):
    if track == 'tsp':
        return f"{len(m['cities'])} cities"
    if track == 'cvrp':
        return f"{len(m['demands'])-1} customers, capacity {m['capacity']}"
    n, rows = len(m['variables']), len(m['constraints'])
    return f"{n} variable{'s' if n != 1 else ''}, {rows} constraint{'s' if rows != 1 else ''}"


def _selected():
    for track, suite, problem, ref, reason, band, difficulty, boundary in _local():
        body = problem['model']
        model = body.get('linear', body)
        raw = encode(problem)
        yield dict(track=track, suite=suite, name=model['name'], sha256=digest(raw),
                   reason=reason, sense=model.get('sense', 'min'), format='json',
                   reference_kind='optimal' if ref else 'unknown', reference=ref,
                   size_band=band, size=_size(track, model), difficulty=difficulty, boundary=boundary), raw
    rows = {r['name']: r for t in ('tsp', 'cvrp') for r in final_catalog.catalog(t) if r['name'] in ROUTES}
    for name, (band, difficulty, size, reason, sha) in ROUTES.items():
        row = rows[name]
        yield dict(track=row['family'], suite=row['suite'], name=name, sha256=sha, reason=reason,
                   sense=row['sense'], format='json', reference_kind=row['reference_kind'],
                   reference=row['reference'], size_band=band, size=size, difficulty=difficulty,
                   boundary=False), row


def cases():
    """Build the manifest without any cache, extraction tool or network."""
    return [case for case, _ in _selected()]


def _convert(row, tours, download):
    name = row['name']
    if row['family'] == 'tsp':
        raw = tours[name]
    else:
        is_xml = name.startswith('XML100_')
        cache = xml.CACHE if is_xml else x.CACHE
        path = cache / 'instances' / (name + '.vrp')
        if download and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            if is_xml:
                xml._extract(cache, 'instances', [path])
            else:
                data = x.download(row['source'])
                require(digest(data) == row['sha256'], 'Unexpected CVRPLIB input ' + name)
                with path.open('xb') as stream:
                    stream.write(data)
        raw = path.read_bytes()
    require(digest(raw) == row['sha256'], 'Changed original route input ' + name)
    if row['family'] == 'tsp':
        label, _, d = tsp.parse(raw)
        require(label == name, 'Changed TSPLIB label')
        model = dict(type='traveling_salesperson', name=name, cities=list(map(str, range(len(d)))),
                     distances=[list(map(str, r)) for r in d])
    else:
        points, demands, capacity = vehicle._parse(raw)
        model = dict(type='vehicle_routing', name=name, demands=demands, capacity=capacity,
                     distances=[[vehicle._distance(a, b) for b in points] for a in points])
    return encode(dict(kind='combinatorial', model=model))


def stage(rows, directory, *, download=False):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    selected = {case['sha256']: (case, source) for case, source in _selected()}
    tours = None
    for row in rows:
        case, source = selected.pop(row['sha256'], (None, None))
        require(case == row, 'Unknown, duplicate or modified native case')
        if isinstance(source, bytes):
            raw = source
        else:
            if row['track'] == 'tsp' and tours is None:
                tours = tsp.originals(fetch=download)
            raw = _convert(source, tours, download)
        require(digest(raw) == row['sha256'], 'Changed native input ' + row['name'])
        with (directory / (row['sha256'] + '.json')).open('xb') as stream:
            stream.write(raw)


def prepare(download=True):
    rows = cases()
    with TemporaryDirectory() as directory:
        stage(rows, directory, download=download)
    return len(rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'verify'))
    args = parser.parse_args()
    print('Verified', prepare(download=args.command == 'prepare'), 'native development inputs.')
