"""Independently replay v8 and v7 proof archives and rebuild paired four-run scores."""
import argparse
from collections import Counter, defaultdict
import csv
from fractions import Fraction as F
from io import StringIO
import json
from pathlib import Path
from statistics import mean, median
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v8.panel8 import (CACHE, ENGINES, MIN_GAIN, PUBLIC, REPEATS, SIZES, WALL, digest, encode,
                       frozen, inputs, read, require, schedule, source_hashes)
from v7 import audit as prior
from v7.mps import parse

FILES = ('run.json', 'proofs.jsonl.gz', 'trials.jsonl.gz')


def check_source(directory):
    prior.check_source(directory)
    meta = read(directory/'run.json')
    require(meta['v7'] == read(prior.PUBLIC/'run.json')['v7'], 'Changed v7 baseline')
    require(meta['v8'] == source_hashes(), 'Changed v8 source')


def validate(r, slot, model):
    """Apply the same journal rules as v7. Replay checks the original, unmodified proof."""
    name, repeat, position, engine = slot
    require(engine in ENGINES and r['engine'] == engine, 'Unexpected solver')
    if engine == 'v7':
        return prior.validate(r, slot, model)
    # The old schema knows only one exact solver with a native proof. Reuse its
    # schedule, timeout and checked-point checks on a copy of the new record.
    record = dict(r, engine='v7')
    if r.get('route') == 'packing':
        require(r.get('claim') == 'exact_optimal', 'Packing enumeration must be complete')
        record['route'] = 'lp'  # Same primal, lower-bound and claim fields.
    prior.validate(record, (name, repeat, position, 'v7'), model)


def replay_proof(proof, r, raw, checker):
    if r['route'] != 'packing':
        return prior.replay_proof(proof, r, raw, checker)
    from v8.verify import verify
    require(r['engine'] == 'v8' and proof['rule'] == 'packing', 'Wrong evidence path')
    if raw is None:
        return 'needs public input'
    problem = parse(raw)
    require(dict(zip(problem['names'], proof['point'], strict=True)) == r['point'], 'Wrong point')
    objective, lower = verify(problem, proof)
    require(str(objective) == r['objective'] and str(lower) == r['lower'], 'Wrong objective or bound')
    return 'packing'


def replay(directory, models, data, checker=None, points=False):
    check_source(directory)
    archive = {}
    for proof in prior.records(directory/'proofs.jsonl.gz'):
        key = digest(encode(proof))
        require(key not in archive, 'Duplicate proof')
        archive[key] = proof
    groups = defaultdict(list)
    seen, checks, counts = {}, {}, Counter()
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/'model.mps'
        if points:
            require(data.keys() == models.keys(), 'Original MPS files required')
            for raw in data.values():
                path.write_bytes(raw)
                prior.check_matrix(path)
        journal = prior.records(directory/'trials.jsonl.gz')
        for slot, r in zip(schedule(models), journal, strict=True):
            name, _, _, engine = slot
            validate(r, slot, models[name])
            groups[name, engine].append(r)
            if 'proof_sha256' not in r:
                continue
            key = r['proof_sha256']
            require(key in archive, 'Unknown proof')
            claim = (name, r['route'], r['point'], r['objective'], r.get('lower'), r['claim'])
            if key not in seen:
                counts[replay_proof(archive[key], r, data.get(name), checker)] += 1
                seen[key] = claim
            require(seen[key] == claim, 'Claim changed under identical proof')
            if points:
                point = (name, encode(r['point']), r['objective'])
                if point not in checks:
                    path.write_bytes(data[name])
                    result = prior.check_point(path, r['point'], r['objective'], r['objective'])
                    del result['reference_hit']
                    checks[point] = result
                require(all(r.get(k) == v for k,v in checks[point].items()), 'Changed point check')
    require(archive.keys() == seen.keys(), 'Unused proof')
    print('Proofs:', dict(counts), 'Distinct point checks:', len(checks))
    return groups


def score(models, groups):
    """Conservative minimization endpoints. Never select a solver's best trial."""
    expected = {(n,e) for n in models for e in ENGINES}
    require(expected == groups.keys(), 'Incomplete panel')
    rows, bounds = {}, {}
    for name, engine in sorted(expected):
        spec = models[name]
        runs = groups[name, engine]
        require([r['repeat'] for r in runs] == list(range(1, REPEATS + 1)), 'Incomplete repetitions')
        ok = all('checked_objective' in r for r in runs)
        known = ok and all(prior.bound(r) is not None for r in runs)
        exact = ok and all(r.get('claim') in prior.EXACT for r in runs)
        hi = max(F(r['objective']) for r in runs) if ok else None
        lo = min(prior.bound(r) for r in runs) if known else None
        require(not known or lo <= hi, 'Empty interval')
        require(not exact or lo == hi, 'Inconsistent optima')
        bounds[name, engine] = hi, lo
        rows[name, engine] = dict(name=name, panel=spec['panel'], family=spec['family'],
            discrete=spec['discrete'], cols=spec['cols'], rows=spec['rows'], engine=engine,
            checked=int(ok), bounded=int(known), proved=int(exact), native_optimal=None,
            worst_objective=float(hi) if ok else None, verified_lower=float(lo) if known else None,
            absolute_gap=float(hi-lo) if known else None,
            median_ms=round(1000*median(r['elapsed_s'] for r in runs), 3),
            check_ms=round(1000*median(r['check_s'] for r in runs), 3),
            status='|'.join(r['status'] for r in runs))

    def compare(names):
        block = dict(n=len(names), improved=[], worse=[], gained_points=[], lost_points=[],
                     gained_proofs=[], lost_proofs=[], stronger_bounds=[], weaker_bounds=[])
        for engine in ENGINES:
            stats = {k:sum(rows[n, engine][k] for n in names) for k in ('checked','bounded','proved')}
            runs = [r for n in names for r in groups[n, engine]]
            stats['median_ms'] = round(1000*median(r['elapsed_s'] for r in runs), 3)
            stats['par2_ms'] = round(1000*mean(
                r['elapsed_s'] if r.get('claim') in prior.EXACT else WALL*2 for r in runs), 3)
            block[engine] = stats
        for n in names:
            (a, la), (b, lb) = (bounds[n, e] for e in ENGINES)
            if a is not None and b is not None:
                if a != b:
                    block['improved' if b < a else 'worse'].append(n)
            elif a != b:
                block['lost_points' if b is None else 'gained_points'].append(n)
            if la != lb:
                stronger = la is None or (lb is not None and lb > la)
                block['stronger_bounds' if stronger else 'weaker_bounds'].append(n)
            old, new = (rows[n, e]['proved'] for e in ENGINES)
            if old != new:
                block['lost_proofs' if old else 'gained_proofs'].append(n)
        return block

    sets = {k:sorted(n for n,m in models.items() if m['panel'] == k)
            for k in ('fresh', 'regression', 'controls', 'public')}
    blocks = {k:compare(names) for k, names in sets.items()}
    scaling = {k:[dict(size=s, **compare([n for n in sets[k] if models[n]['discrete'] == s]))
                  for s in SIZES] for k in ('fresh', 'regression')}
    gain = blocks['fresh']['v8']['proved'] - blocks['fresh']['v7']['proved']
    passed = gain >= MIN_GAIN and not any(
        block[key] for block in blocks.values()
        for key in ('lost_points', 'lost_proofs', 'worse', 'weaker_bounds'))
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=next(iter(rows.values())).keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows.values())
    return dict(attempts=REPEATS*len(rows), models=len(models), score_gates_pass=passed,
                additional=dict(proved=gain), scaling=scaling, **blocks), stream.getvalue().encode()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--directory', type=Path, default=PUBLIC)
    p.add_argument('--cache', type=Path, default=CACHE)
    p.add_argument('--public', action='store_true', help='Check public MPS in cache')
    p.add_argument('--fetch', action='store_true', help='Download missing public inputs')
    p.add_argument('--checker', type=Path, help='Run oa-check-all on Rust bundles')
    p.add_argument('--points', action='store_true', help='Check matrices and points with highspy')
    p.add_argument('--write', action='store_true', help='Create summary and table without overwriting')
    args = p.parse_args()
    data = inputs(args.cache, args.fetch, args.public or args.fetch or args.points)
    models = frozen(data)
    result, table = score(models, replay(args.directory, models, data, args.checker, args.points))
    result['files'] = {f:digest((args.directory/f).read_bytes()) for f in FILES}
    summary = (json.dumps(result, sort_keys=True, indent=2)+'\n').encode()
    for name, body in [('summary.json', summary), ('results.csv', table)]:
        path = args.directory/name
        if args.write:
            with path.open('xb') as out:
                out.write(body)
        else:
            require(path.read_bytes() == body, 'Stale score '+name)
    print('Score gates:', result['score_gates_pass'], 'Fresh gains:', result['additional'])
    print('Full replay:', bool(args.checker and args.points))


if __name__ == '__main__':
    main()
