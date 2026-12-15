"""Replay v10 evidence and compare four-run endpoints on the frozen panel."""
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
from v10.panel10 import (CACHE, ENGINES, MIN_GAIN, OA, PEERS, PUBLIC, REPEATS, SIZES, WALL,
                         digest, encode, frozen, inputs, panel8, read, require, schedule, source_hashes)
from v8 import audit as baseline
from v7 import audit as prior
from v7.mps import parse

FILES = ('run.json', 'proofs.jsonl.gz', 'trials.jsonl.gz')


def check_source(directory):
    baseline.check_source(directory)
    meta = read(directory/'run.json')
    require(meta['v8'] == read(panel8.PUBLIC/'run.json')['v8'], 'Changed v8 baseline')
    require(meta['v10'] == source_hashes(), 'Changed v10 source')


def validate(r, slot, model):
    """Use previous journal rules for the common fields, then replay the original proof."""
    name, repeat, position, engine = slot
    require(engine in ENGINES and engine == r['engine'], 'Wrong solver')
    if engine in PEERS:
        return prior.validate(r, slot, model)
    if engine == 'v8':
        return baseline.validate(r, slot, model)
    record = dict(r, engine='v8')
    if r.get('route') == 'tree':
        record['route'] = 'lp'  # Both use the LP interval fields.
    baseline.validate(record, (name, repeat, position, 'v8'), model)


def replay_proof(proof, r, raw, checker):
    if r['route'] != 'tree':
        require(r['engine'] in OA, 'Unexpected solver proof')
        return baseline.replay_proof(proof, dict(r, engine='v8'), raw, checker)
    from v10.verify import verify
    require(r['engine'] == 'v10' and proof['rule'] == 'tree', 'Wrong tree proof route')
    if raw is None:
        return 'needs public input'
    p = parse(raw)
    require(dict(zip(p['names'], proof['point'], strict=True)) == r['point'], 'Point substitution')
    objective, lower = verify(p, proof)
    require(str(objective) == r['objective'] and str(lower) == r['lower'], 'Bound substitution')
    return 'tree'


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
            if 'proof_sha256' in r:
                key = r['proof_sha256']
                require(key in archive, 'Unknown proof')
                claim = (name, r['route'], r['point'], r['objective'], r.get('lower'), r['claim'])
                if key not in seen:
                    counts[replay_proof(archive[key], r, data.get(name), checker)] += 1
                    seen[key] = claim
                require(seen[key] == claim, 'Claim changed under identical proof')
            # This applies to numerical peers too, including any rejected result.
            if points and 'point' in r:
                point = (name, encode(r['point']), r['objective'])
                if point not in checks:
                    path.write_bytes(data[name])
                    try:
                        result = prior.check_point(path, r['point'], r['objective'], r['objective'])
                        del result['reference_hit']
                    except ValueError as exc:
                        result = dict(rejected=str(exc))
                    checks[point] = result
                require(all(r.get(k) == v for k,v in checks[point].items()), 'Changed point check')
    require(archive.keys() == seen.keys(), 'Unused proof')
    print('Proofs:', dict(counts), 'Distinct point checks:', len(checks))
    return groups


def compare_peer(names, engine, peer, bounds):
    """Compare checked candidate quality only. Neither status nor time breaks a tie."""
    block = dict(wins=[], ties=[], losses=[], unpaired=[])
    for name in names:
        a, b = bounds[name, engine][0], bounds[name, peer][0]
        if a is None or b is None:
            result = 'unpaired'
        elif abs(a-b) <= F(1, 1_000_000):
            result = 'ties'
        else:
            result = 'wins' if a < b else 'losses'
        block[result].append(name)
    return block


def paired(models, groups, scales, extra=()):
    """Compare the worst upper endpoint and weakest certified lower endpoint."""
    expected = {(n, e) for n, _, _, e in schedule(models)}
    require(expected == groups.keys(), 'Incomplete panel')
    rows, bounds = {}, {}
    for name, engine in sorted(expected):
        spec = models[name]
        runs = groups[name, engine]
        require([r['repeat'] for r in runs] == list(range(1, REPEATS + 1)), 'Incomplete repetitions')
        ok = all('checked_objective' in r for r in runs)
        native = engine in OA
        known = native and ok and all(prior.bound(r) is not None for r in runs)
        exact = native and ok and all(r.get('claim') in prior.EXACT for r in runs)
        field = 'objective' if native else 'checked_objective'
        hi = max(F(str(r[field])) for r in runs) if ok else None
        lo = min(prior.bound(r) for r in runs) if known else None
        require(not known or lo <= hi, 'Empty interval')
        require(not exact or lo == hi, 'Inconsistent optima')
        bounds[name, engine] = hi, lo
        rows[name, engine] = dict(name=name, panel=spec['panel'], family=spec['family'],
            discrete=spec['discrete'], cols=spec['cols'], rows=spec['rows'], engine=engine,
            checked=int(ok), bounded=int(known) if native else None, proved=int(exact) if native else None,
            native_optimal=None if native else int(all(r['status'] == 'optimal' for r in runs)),
            worst_objective=float(hi) if ok else None, verified_lower=float(lo) if known else None,
            absolute_gap=float(hi-lo) if known else None,
            median_ms=round(1000*median(r['elapsed_s'] for r in runs), 3),
            check_ms=round(1000*median(r['check_s'] for r in runs), 3),
            status='|'.join(r['status'] for r in runs))

    def compare(names, engines=OA):
        block = dict(n=len(names), improved=[], worse=[], gained_points=[], lost_points=[],
                     gained_proofs=[], lost_proofs=[], stronger_bounds=[], weaker_bounds=[])
        for engine in engines:
            keys = ('checked','bounded','proved') if engine in OA else ('checked','native_optimal')
            stats = {k:sum(rows[n, engine][k] for n in names) for k in keys}
            runs = [r for n in names for r in groups[n, engine]]
            stats['median_ms'] = round(1000*median(r['elapsed_s'] for r in runs), 3)
            if engine in OA:
                stats['par2_ms'] = round(1000*mean(
                    r['elapsed_s'] if r.get('claim') in prior.EXACT else WALL*2 for r in runs), 3)
            block[engine] = stats
        for n in names:
            (a, la), (b, lb) = (bounds[n, e] for e in OA)
            if a is not None and b is not None:
                if a != b:
                    block['improved' if b < a else 'worse'].append(n)
            elif a != b:
                block['lost_points' if b is None else 'gained_points'].append(n)
            if la != lb:
                stronger = la is None or (lb is not None and lb > la)
                block['stronger_bounds' if stronger else 'weaker_bounds'].append(n)
            old, new = (rows[n, e]['proved'] for e in OA)
            if old != new:
                block['lost_proofs' if old else 'gained_proofs'].append(n)
        return block

    sets = {k:sorted(n for n,m in models.items() if m['panel'] == k)
            for k in (*scales, *extra)}
    blocks = {k:compare(names, ENGINES if k == 'public' else OA) for k, names in sets.items()}
    if 'public' in blocks:
        blocks['public']['wtl'] = {
            e:{p:compare_peer(sets['public'], e, p, bounds) for p in PEERS} for e in OA}
    scaling = {k:[dict(size=s, **compare([n for n in sets[k] if models[n]['discrete'] == s]))
                  for s in sizes] for k, sizes in scales.items()}
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=next(iter(rows.values())).keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows.values())
    result = dict(attempts=REPEATS*len(rows), models=len(models), scaling=scaling, **blocks)
    return result, stream.getvalue().encode()


def score(models, groups):
    result, table = paired(models, groups, SIZES, ('controls', 'public'))
    public = result['public']
    gain = result['fresh']['v10']['proved'] - result['fresh']['v8']['proved']
    public_gain = bool(public['improved'] or public['stronger_bounds'])
    passed = gain >= MIN_GAIN and public_gain and not any(
        result[panel][key] for panel in (*SIZES, 'controls', 'public')
        for key in ('lost_points', 'lost_proofs', 'worse', 'weaker_bounds'))
    return dict(result, score_gates_pass=passed, additional=dict(proved=gain)), table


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
