"""Offline CLI development cases. All public sources have appeared in prior experiments.

The Maros–Mészáros references use the converted objectives without the MAT
constants, as in docs/rsi-tracks/evidence.jsonl. The two small TSP optima
come from Held–Karp in track_combinatorial, and the eight-customer optimum
from exhaustive routing in tests/cli/rsi_routes.py. No solver gets a reference.
"""
from math import isqrt
from pathlib import Path
from random import Random
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic_ns

from tools.rsi import benchmark_functions, track_combinatorial, track_sources
from tools.scaling import cases as scaling
from .peers import ROOT, decode, digest, encode, require


def _route(name, size, capacity=None, clustered=False):
    """Fixed integer geometry, with a central depot for capacitated routes."""
    rng = Random(name)
    points = [(500, 500)] if capacity else []
    for i in range(size):
        if clustered:
            x, y = ((200, 200), (200, 800), (800, 200), (800, 800))[i % 4]
            points.append((x + rng.randint(-70, 70), y + rng.randint(-70, 70)))
        else:
            points.append((rng.randrange(1000), rng.randrange(1000)))
    d = [[isqrt((x-a)**2 + (y-b)**2) for a, b in points] for x, y in points]
    if capacity:
        model = dict(type='vehicle_routing', name=name, distances=d, capacity=capacity,
                     demands=[0] + [rng.randint(1, 9) for _ in range(size)])
    else:
        model = dict(type='traveling_salesperson', name=name, cities=list(map(str, range(size))),
                     distances=[list(map(str, row)) for row in d])
    return dict(kind='combinatorial', model=model)


def _models():
    qp = {c['name']: c['model'] for c in track_sources.qp_cases()}
    yield ('convex-qp', 'maros-json', qp['maros-hs35mod'], '-35/4',
           'Check a coupled Hessian with a variable fixed at one half.')
    yield ('convex-qp', 'maros-json', qp['maros-hs51'], '-6',
           'Check three equalities and large finite bounds.')
    # The active budget multiplier is 62/15, with x_i = max(0, (-c_i - 62/15)/8).
    yield ('convex-qp', 'oa-scaling', scaling.model('qp', 8, 0), '-3269/180',
           'Exercise the eight-variable limit with a tight budget and active box bounds.')

    rose, optimum, _ = benchmark_functions.functions()['sfu-rosenbrock-2d']
    yield ('nonconvex', 'sfu', rose, optimum, 'Search the narrow curved valley of a quartic.')
    nonlinear = {c['name']: c['model'] for c in track_sources.nonlinear_cases()}
    yield ('nonconvex', 'cutest-json', nonlinear['cutest-hs71'], '',
           'Find a feasible point with both a quadratic equality and a product constraint.')
    # Integer variant of MINLPLib st_e01. For x,y >= 1, x+y <= xy+1 <= 5.
    # With either variable zero the maximum is 6, reached at (6,0).
    problem = nonlinear['minlplib-st_e01']
    body = problem['model']
    body.update(name='integer-st-e01-max', sense='max')
    for variable in body['variables']:
        variable['kind'] = 'integer'
    for term in body['objective']:
        term['coefficient'] = '1'
    yield ('nonconvex', 'oa-integer', problem, '6',
           'Maximize an integer sum under a bilinear capacity constraint.')

    tours = {c['name']: c['model'] for c in track_combinatorial.cases() if c['family'] == 'tsp'}
    yield ('tsp', 'oa-directed', tours['tsp-directed-6'], '1305',
           'Exercise the small asymmetric tour reduction to integer programming.')
    yield ('tsp', 'ortools', tours['ortools-tsp'], '4384',
           'Check symmetric tour bounds on the public 17-stop city grid.')
    yield ('tsp', 'oa-routing', _route('tour-uniform-100', 100), '',
           'Stress tour improvement and one-tree bounds across 100 scattered cities.')
    yield ('cvrp', 'oa-example', decode((ROOT / 'examples/cvrp.json').read_bytes()), '308',
           'Check eight customers whose total demand fills exactly three vehicles.')
    yield ('cvrp', 'oa-routing', _route('delivery-clusters-32', 32, 18, True), '',
           'Balance tight capacity against travel between four customer clusters.')
    yield ('cvrp', 'oa-routing', _route('delivery-uniform-100', 100, 50), '',
           'Stress capacity bounds and local moves on 100 scattered customers.')


def _selected():
    for track, suite, problem, ref, reason in _models():
        body = problem['model']
        model = body.get('linear', body)
        raw = encode(problem)
        yield dict(track=track, suite=suite, name=model['name'], sha256=digest(raw),
                   reason=reason, sense=model.get('sense', 'min'), format='json',
                   reference_kind='optimal' if ref else 'unknown', reference=ref), raw


def cases():
    return [case for case, _ in _selected()]


def stage(cases, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    selected = {case['sha256']: (case, raw) for case, raw in _selected()}
    for case in cases:
        expected, raw = selected.pop(case['sha256'], (None, None))
        require(case == expected, 'Unknown, duplicate or modified native case')
        with (directory / (case['sha256'] + '.json')).open('xb') as output:
            output.write(raw)


def _replay(raw, proof, checker):
    """Bind the full problem before passing evidence to the frozen oa-check-all."""
    require(isinstance(proof, dict) and encode(proof.get('problem')) == encode(decode(raw)),
            'Native evidence for a different problem')
    checked = subprocess.run([checker, '-'], input=encode(proof), capture_output=True, timeout=60)
    require(checked.returncode == 0, 'Rejected native evidence')
    details = decode(checked.stdout)
    require(details['accepted'] is True, 'Unverified native evidence')
    return details


def verify(path, proof, checker):
    details = _replay(Path(path).read_bytes(), proof, checker)
    return details['claim'], details['objective'], details['global_bound']


def attempt(binary, checker, path, env, wall):
    """Time one cold solve through export. Independent replay is outside the clock."""
    raw = Path(path).read_bytes()
    result = dict(status='error', objective=None, bound=None, proof=None, elapsed_ns=None)
    with TemporaryDirectory() as tmp:
        source, export = Path(tmp) / 'input.json', Path(tmp) / 'proof.json'
        source.write_bytes(raw)
        cmd = [Path(binary).resolve(), 'solve', source, '--json', '--output', export]
        start = monotonic_ns()
        try:
            proc = subprocess.run(cmd, cwd=tmp, env=env, capture_output=True, timeout=wall)
        except subprocess.TimeoutExpired:
            proc = None
        result['elapsed_ns'] = monotonic_ns() - start
        if proc is None or result['elapsed_ns'] > wall * 10**9:
            return dict(result, status='wall_limit')
        if not proc.stdout:
            return dict(result, status='rejected') if proc.returncode == 1 else result
        try:
            reply = decode(proc.stdout)
            proof = reply.get('bundle')
            if proof is None and proc.returncode == 1 and not reply.get('verification'):
                return dict(result, status='no_claim')
            require(proc.returncode == 0 and decode(export.read_bytes()) == proof
                    and source.read_bytes() == raw, 'Changed problem or missing export')
            details = _replay(raw, proof, checker)
            require(reply['verification']['accepted'] is True
                    and reply['verification']['claim'] == details['claim']
                    and all(details.get(k) == reply['result'].get(k) for k in
                            ('solution', 'objective', 'global_bound', 'absolute_gap', 'routes')),
                    'Native verification mismatch')
            return dict(result, status=details['claim'], objective=details['objective'],
                        bound=details['global_bound'], proof=proof)
        except (ValueError, TypeError, KeyError, AttributeError, OSError, subprocess.SubprocessError):
            return dict(result, status='invalid_proof')
