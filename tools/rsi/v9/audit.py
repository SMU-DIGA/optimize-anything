"""Recompute v9 scores and replay generated certificates without NumPy or any solver."""
import argparse
from collections import Counter, defaultdict
import csv
from fractions import Fraction
from io import StringIO
import json
from pathlib import Path
from statistics import mean, median
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v9.design import (CACHE, ENGINES, OA, PUBLIC, ROOT, WALL, digest, encode, frozen,
                       inputs, read, require, schedule, source_hashes)
from v9.check import verify
from v9.generated import FAMILIES, SIZES
from v6.audit import (SOURCES, check_point, exact, hit, records, replay_bundle,
                      validate as validate_v6)


def validate(record, slot, spec):
    """Keep the v6 record rules, with one additional exact LP route for v9."""
    name, rep, position, engine = slot
    route = record.get('route')
    require(record['engine'] == engine and engine in ENGINES, 'Invalid method')
    if route == 'bounded':
        require(engine == 'v9' and record['status'] == 'optimal_candidate', 'Invalid bounded proof')
    if engine in OA and 'point' in record:
        # The fallback reports node and bound fields, the basis routes do not.
        native = route in ('bounded', 'basis')
        require(('nodes' in record) == ('bound' in record) == (not native), 'Unbound proof route')
        require('iterations' in record, 'Missing iteration count')
    if engine == 'v9':
        record = dict(record, engine='v6')
        if route == 'bounded':
            record['route'] = 'basis'
        slot = name, rep, position, 'v6'
    validate_v6(record, slot, spec)
    if exact(record) and spec['panel'] in FAMILIES:
        require(record['objective'] == spec['reference'], 'Wrong generated optimum')


def replay_proof(proof, record, raw, checker):
    if record.get('route') != 'bounded':
        # The v6 replay adapter selects expanded LPs by filename prefix.
        legacy = dict(record, name=record['name'].removeprefix('box-'))
        return replay_bundle(proof, legacy, raw, checker)
    require(proof['point'] == record['point'] and proof['objective'] == record['objective'],
            'Unbound bounded proof')
    if raw is None:
        return 'bounded LP without public input'
    require(str(verify(raw, proof)) == record['objective'], 'Bounded LP replay failed')
    return 'bounded LP'


def replay(directory, models, data, checker, points):
    metadata = read(directory / 'run.json')
    require(metadata['source'] == {k:digest((ROOT/k).read_bytes()) for k in SOURCES}
            and metadata['v9'] == source_hashes(), 'Source mismatch')
    archive = {}
    for proof in records(directory / 'proofs.jsonl.gz'):
        key = digest(encode(proof))
        require(key not in archive, 'Duplicate proof')
        archive[key] = proof

    journal = directory / 'trials.jsonl'
    packed = directory / 'trials.jsonl.gz'
    require(journal.exists() != packed.exists(), 'Expected exactly one journal')
    journal = journal if journal.exists() else packed
    groups, bundles, points_seen, counts = defaultdict(list), {}, {}, Counter()
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'model.mps'
        for slot, r in zip(schedule(models), records(journal), strict=True):
            name, _, _, engine = slot
            validate(r, slot, models[name])
            groups[name, engine].append(r)
            if 'proof_sha256' in r:
                key = r['proof_sha256']
                require(key in archive, 'Missing proof')
                binding = name, r['point'], r['objective'], r['claim'], r['route']
                if key not in bundles:
                    counts[replay_proof(archive[key], r, data.get(name), checker)] += 1
                    bundles[key] = binding
                require(bundles[key] == binding, 'Conflicting claims for one proof')
            if points and 'point' in r:
                key = name, encode(r['point']), r['objective']
                if key not in points_seen:
                    path.write_bytes(data[name])
                    try:
                        result = check_point(path, r['point'], r['objective'], r['objective'])
                        result.pop('reference_hit')
                    except ValueError as exc:
                        result = dict(rejected=str(exc))
                    points_seen[key] = result
                require(all(r.get(k) == v for k,v in points_seen[key].items()), 'Point mismatch')
    require(bundles.keys() == archive.keys(), 'Unused proof')
    print('Distinct bundles:', dict(counts), 'Distinct points replayed:', len(points_seen))
    files = [directory/'run.json', directory/'proofs.jsonl.gz', journal]
    return groups, {f.name:digest(f.read_bytes()) for f in files}


def score(models, groups):
    expected = {(name, engine) for name, _, _, engine in schedule(models)}
    require(groups.keys() == expected, 'Missing or unexpected case')
    rows, cases = [], {}
    best = {}
    for (name, engine), trials in sorted(groups.items()):
        spec = models[name]
        require([r['repeat'] for r in trials] == [1, 2, 3, 4], 'Missing repetitions')
        feasible = all('checked_objective' in r for r in trials)
        for r in trials:
            if exact(r):
                obj = Fraction(r['objective'])
                require(best.setdefault(name, obj) == obj, 'Inconsistent exact optima')
        row = dict(name=name, panel=spec['panel'], rows=spec['rows'], cols=spec['cols'], engine=engine,
                   checked=int(feasible), proved=int(all(map(exact, trials))) if engine in OA else None,
                   reported_optimal=int(all(r['status']=='optimal' for r in trials)) if engine not in OA else None,
                   reference=spec.get('reference'),
                   hit=int(all(hit(r, spec) for r in trials)) if 'reference' in spec else None,
                   worst_objective=max(r['checked_objective'] for r in trials) if feasible else None,
                   solve_ms=round(1000*median(r['elapsed_s'] for r in trials), 3),
                   check_ms=round(1000*median(r['check_s'] for r in trials), 3),
                   status='|'.join(r['status'] for r in trials))
        rows.append(row)
        cases[name, engine] = row
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)

    def aggregate(names):
        result = dict(n=len(names), references=sum('reference' in models[n] for n in names))
        engines = ENGINES if names[0].startswith('netlib-') else OA
        for engine in engines:
            block = [cases[n,engine] for n in names]
            stats = {k:sum(row[k] or 0 for row in block) for k in
                     ('checked','hit','proved' if engine in OA else 'reported_optimal')}
            if engine in OA:
                stats['par2_ms'] = round(1000*mean(
                    r['elapsed_s'] if exact(r) else 2*WALL for n in names for r in groups[n,engine]), 3)
            result[engine] = stats
        return result

    netlib = [n for n in models if n.startswith('netlib-')]
    generated = [n for n in models if n not in netlib]
    panels = dict(netlib27=aggregate(netlib), synthetic60=aggregate(generated))
    scaling = {}
    for f in FAMILIES:
        family = [n for n in generated if models[n]['panel']==f]
        panels[f] = aggregate(family)
        scaling[f] = [dict(size=size, **aggregate([n for n in family if models[n]['cols']==size]))
                      for size in SIZES]

    lost_proofs, lost_points, worse, gained = [], [], [], []
    for n in models:
        old, new = cases[n,'v6'], cases[n,'v9']
        if new['proved'] > old['proved']:
            gained.append(n)
        if old['proved'] > new['proved']:
            lost_proofs.append(n)
        if old['checked']:
            if not new['checked']:
                lost_points.append(n)
            elif max(Fraction(r['objective']) for r in groups[n,'v9']) > max(
                    Fraction(r['objective']) for r in groups[n,'v6']):
                worse.append(n)

    with (ROOT/'docs/rsi-v6/results.csv').open(newline='') as f:
        historical = {r['name'] for r in csv.DictReader(f)
                      if r['name'] in netlib and r['engine']=='v6' and r['proved']=='1'}
    require(len(historical)==18, 'Unexpected v6 proof history')
    lost_history = sorted(n for n in historical if not cases[n,'v9']['proved'])
    public_gain = panels['netlib27']['v9']['proved'] - panels['netlib27']['v6']['proved']
    fresh = panels['synthetic60']
    fresh_gain = fresh['v9']['proved'] - fresh['v6']['proved']
    passed = (fresh_gain >= 12 and fresh['v9']['proved'] >= 42 and
              all(panels[f]['v9']['proved'] >= 16 for f in FAMILIES)
              and public_gain >= 4 and not (lost_proofs or lost_points or worse or lost_history))
    common = [n for n in netlib if all(cases[n,e]['checked'] for e in ('v9','copt','highs'))]
    shared = {'n':len(common)}
    if common:
        for e in ('v9','copt','highs'):
            shared[e] = {key:round(1000*median(median(r[key] for r in groups[n,e]) for n in common), 3)
                         for key in ('elapsed_s', 'check_s')}
    result = dict(attempts=sum(map(len, groups.values())), models=len(models), panels=panels,
                  scaling=scaling, shared_lp_ms=shared, additional=public_gain, fresh_gain=fresh_gain,
                  gained_proofs=gained, lost_proofs=lost_proofs, lost_points=lost_points,
                  lost_history=lost_history, worse=worse, score_gates_pass=passed)
    return result, out.getvalue().encode()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--directory', type=Path, default=PUBLIC)
    p.add_argument('--cache', type=Path, default=CACHE)
    p.add_argument('--public', action='store_true', help='Include original public MPS from cache')
    p.add_argument('--fetch', action='store_true', help='Download missing public MPS and verify hashes')
    p.add_argument('--checker', type=Path, help='Replay v5 Rust bundles with oa-check-all')
    p.add_argument('--points', action='store_true', help='Replay every checked point with highspy')
    p.add_argument('--write', action='store_true', help='Create scores in a fresh directory')
    args = p.parse_args()
    models = frozen()
    data = inputs(models, args.cache, args.fetch, args.public or args.fetch or args.points)
    groups, files = replay(args.directory, models, data, args.checker, args.points)
    result, table = score(models, groups)
    result['files'] = files
    summary = (json.dumps(result, sort_keys=True, indent=2)+'\n').encode()
    for f, body in [('summary.json', summary), ('results.csv', table)]:
        dest = args.directory/f
        if args.write:
            with dest.open('xb') as stream:
                stream.write(body)
        else:
            require(body == dest.read_bytes(), 'Score mismatch: '+f)
    print('Score gates:', result['score_gates_pass'], 'Additional LP proofs:', result['additional'])
    print('Full replay:', bool(args.points and args.checker))


if __name__ == '__main__':
    main()
