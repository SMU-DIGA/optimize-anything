#!/usr/bin/env python3
"""A fixed-size sweep for the original, v3 and v4 lab builds. No selection."""
import argparse
import csv
from fractions import Fraction as F
import gzip
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import platform
from random import Random
import subprocess
from time import perf_counter_ns

import run
import track_control
from registry import require

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / 'docs/rsi-validation'
SIZES = (8, 16, 32, 64, 128, 256, 512, 1024)
GRIDS = {'capacity': SIZES, 'ring': SIZES, 'binary': (4, 8, 16, 32, 64), 'qp': (2, 4, 6, 8)}
ENGINES = {'original': 'product-oa-solver-lab', 'v3': 'baseline', 'v4': 'candidate'}
CHECKER = 'oa-check-all'
SEEDS = range(701, 713)
LIMIT_MS = 500
VERIFY_MS = 1000
FIELDS = ('family', 'n', 'seed', 'model_sha256', 'reference', 'repeat', 'position', 'engine',
          'solve_us', 'check_us', 'outcome', 'objective', 'bundle_sha256')
EXACT = {'capacity': 'exact_optimal', 'ring': 'exact_optimal', 'binary': 'exact_integer_optimal',
         'qp': 'exact_convex_quadratic_optimal'}


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(data):
    return sha256(data).hexdigest()


def make(family, n, seed):
    """Generate model and exact optimum without calling any tested solver."""
    rng = Random(f'validation-v1/{family}/{n}/{seed}')
    binary = family == 'binary'
    variables = [dict(name=f'x{i}', kind='binary' if binary else 'continuous',
                      lower='0', upper='1') for i in range(n)]
    m = dict(name=f'{family}-{n}-{seed}', sense='max', variables=variables, constraints=[])

    def row(a, rhs):
        m['constraints'].append(dict(name='r'+str(len(m['constraints'])),
                                     coefficients=list(map(str, a)), relation='le', rhs=str(rhs)))

    if family in ('capacity', 'binary'):
        w = [rng.randint(3, 100) for _ in range(n)]
        p = [rng.randint(1, 150) for _ in range(n)]
        cap = sum(w) // 2
        m['objective'] = list(map(str, p))
        row(w, cap)
        if binary:
            # Descending capacities prevent reusing an item.
            dp = [0] * (cap+1)
            for weight, profit in zip(w, p):
                for j in range(cap, weight-1, -1):
                    dp[j] = max(dp[j], dp[j-weight]+profit)
            return m, str(dp[cap])
        # Fractional knapsack. Exchange mass towards the highest remaining density.
        value = F()
        for j in sorted(range(n), key=lambda i: F(p[i], w[i]), reverse=True):
            take = min(cap, w[j])
            value += F(take*p[j], w[j])
            cap -= take
        return m, str(value)
    if family == 'ring':
        # Positive combination of edge inequalities, all tight at the half vector.
        order = list(range(n))
        rng.shuffle(order)
        cost, optimum = [0]*n, 0
        for i, u in enumerate(order):
            v = order[i-1]
            a = [0]*n
            a[u] = a[v] = 1
            row(a, 1)
            multiplier = rng.randint(1, 99)
            cost[u] += multiplier
            cost[v] += multiplier
            optimum += multiplier
        m['objective'] = list(map(str, cost))
        return m, str(optimum)
    require(family == 'qp', 'Unknown family')
    # Q diagonal positive. At the interior target, gradient = -lambda * resource.
    d = [rng.randint(2, 21) for _ in range(n)]
    target = [F(rng.randint(1, 9), 10) for _ in range(n)]
    a = [rng.randint(1, 11) for _ in range(n)]
    lam = rng.randint(1, 7)
    c = [-d[i]*target[i]-lam*a[i] for i in range(n)]
    row(a, sum(x*w for x, w in zip(target, a)))
    m.update(sense='min', objective=list(map(str, c)))
    q = [[str(t if i == j else 0) for j in range(n)] for i, t in enumerate(d)]
    value = sum((d[i]*x/2+c[i])*x for i, x in enumerate(target))
    return dict(kind='quadratic', model=dict(linear=m, quadratic=q)), str(value)


def design():
    # Mix easy and hard inputs, without looking at results. Within a case,
    # rotate the order so each engine occupies each position once.
    keys = [(f, n, s) for f, grid in GRIDS.items() for n in grid for s in SEEDS]
    Random('validation-v1/order').shuffle(keys)
    for f, n, seed in keys:
        engines = list(ENGINES)
        if seed % 2:
            engines.reverse()
        for rep in range(3):
            j = (rep + seed//2) % 3
            for pos, engine in enumerate(engines[j:]+engines[:j], 1):
                yield (f, n, seed), (rep+1, pos, engine)


def files(build):
    manifest = json.loads((build/'manifest.json').read_text())
    require(manifest['version'] == 'v4' and 'defaults' in manifest, 'Use build_search.py --version v4 --with-defaults')
    # This sweep still compares the pre-RSI sources against v3/v4.
    sources = {k: manifest.get(k) for k in ('original', 'baseline', 'candidate')}
    require(run.manifest_digest(sources) == track_control.SOURCES, 'Historical source inventory changed')
    for v, field in enumerate(('v1_patch', 'v2_patch', 'baseline_patch', 'patch'), 1):
        require(run.digest(ROOT/f'tools/rsi/candidates/search-v{v}.patch') ==
                manifest[field+'_sha256'], f'Changed patch v{v}')
    hashes = {**manifest['defaults'], **manifest['binaries']}
    paths = [*ENGINES.values(), CHECKER]
    for name in paths:
        require(run.digest(build/name) == hashes[name], f'Binary changed: {name}')
    return {name: hashes[name] for name in paths}


def timed(args, ms, data=None):
    start = perf_counter_ns()
    try:
        proc = subprocess.run(args, input=data, capture_output=True, timeout=ms/1000)
    except subprocess.TimeoutExpired:
        proc = None
    us = (perf_counter_ns()-start+999)//1000
    return us, proc if us <= ms*1000 else None


def attempt(build, path, engine, model, family, optimum, proofs):
    us, proc = timed([build/ENGINES[engine], '--rule', 'dantzig', 'solve', path, '--json'], LIMIT_MS)
    if proc is None:
        return us, 0, 'timeout', '', ''
    require(proc.returncode in (0, 1), f'Unexpected solver exit {proc.returncode}: {proc.stderr[:160]}')
    envelope = run.decode_json(proc.stdout)
    result = envelope['result']
    bundle = envelope.get('bundle')
    if bundle is None:
        require(result['status'] in run.LIMITS and all(result.get(k) is None for k in
                ('solution', 'objective', 'global_bound', 'absolute_gap')), 'Unsupported claim')
        return us, 0, result['status'], '', ''
    require(proc.returncode == 0 and run.original_problem(bundle) == model, 'Model mismatch')
    raw = encode(bundle)
    h = digest(raw)
    if not (proofs/h).exists():
        (proofs/h).write_bytes(gzip.compress(raw, mtime=0))
    vs, check = timed([build/CHECKER, '-'], VERIFY_MS, raw)
    if check is None:
        return us, vs, 'check_timeout', '', h
    require(check.returncode == 0, f'Checker rejected {h}: {check.stderr[:160]}')
    verified = run.decode_json(check.stdout)
    claim = verified['claim']
    require(verified.get('accepted') is True and claim in (EXACT[family], 'exact_feasible'),
            'Unexpected claim')
    if family == 'qp':
        run.validate_advanced(envelope, model, verified)
    else:
        run.validate_result(envelope, model, claim)
    obj = F(verified['objective'])
    require(obj == F(result['objective']), 'Objective mismatch')
    require(obj == F(optimum) or (claim == 'exact_feasible' and
            (obj > F(optimum) if family == 'qp' else obj < F(optimum))), 'Oracle contradiction')
    return us, vs, claim, str(obj), h


def collect(build, output):
    hashes = files(build)
    output.mkdir(parents=True, exist_ok=False)
    proofs = output/'proofs'
    proofs.mkdir()
    meta = dict(platform=platform.platform(), python=platform.python_version(), binaries=hashes,
                script=run.digest(__file__), solver_ms=LIMIT_MS, checker_ms=VERIFY_MS,
                arguments=['--rule', 'dantzig'], checker=CHECKER)
    (output/'scale.json').write_text(json.dumps(meta, indent=2)+'\n')
    with (output/'scale.csv').open('w', newline='') as stream:
        w = csv.writer(stream, lineterminator='\n')
        w.writerow(FIELDS)
        for index, (key, slots) in enumerate(groupby(design(), lambda x: x[0]), 1):
            model, ref = make(*key)
            raw = encode(model)
            path = output/'input.json'
            path.write_bytes(raw)
            for _, (rep, pos, engine) in slots:
                obs = attempt(build, path, engine, model, key[0], ref, proofs)
                w.writerow((*key, digest(raw), ref, rep, pos, engine, *obs))
                stream.flush()
            if index % 10 == 0:
                print(index, key, flush=True)
    require(hashes == files(build), 'Executables changed')
    (output/'input.json').unlink()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    collect(args.build, args.output)
