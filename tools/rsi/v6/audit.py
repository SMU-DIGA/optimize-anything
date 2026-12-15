"""Rebuild v6 scores from complete trials. Optionally replay against every original MPS."""
import argparse
from collections import Counter, defaultdict
import csv
from fractions import Fraction
import gzip
from io import StringIO
import json
from math import isfinite
from pathlib import Path
from statistics import mean, median
import subprocess
import sys
from tempfile import TemporaryDirectory

from panel import (CACHE, ENGINES, PUBLIC, ROOT, WALL, digest, encode, frozen, inputs,
                   read, require, schedule, unique)
from synthetic import FAMILIES, SIZES
from verify import verify

sys.path.insert(0, str(ROOT/'tools/rsi'))
sys.path.insert(0, str(ROOT/'tools/scaling'))
from benchmark_mps import load_mps
from matched_check import check_point

OA = ('v5', 'v6')
LP = ('netlib7', 'prior3', 'new17')
SOURCES = {'tools/rsi/v6/'+f+'.py' for f in
           ('model', 'basis', 'verify', 'synthetic', 'worker', 'bench', 'panel')} | {
               'docs/rsi-v6/protocol.json', 'tools/rsi/benchmark_mps.py',
               'tools/scaling/matched_check.py', 'tools/scaling/matched_worker.py'}


def records(path):
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rb') as stream:
        for line in stream:
            obj = json.loads(line, object_pairs_hook=unique)
            require(encode(obj)+b'\n' == line, 'Non-canonical journal entry')
            yield obj


def validate(r, expected, spec):
    name, repeat, position, engine = expected
    require(all(type(r[k]) is int for k in ('repeat','position')), 'Schedule mismatch')
    require((r['name'], r['repeat'], r['position'], r['engine']) == expected, 'Schedule mismatch')
    require(r['mps_sha256'] == spec['mps_sha256'], 'Wrong input hash')
    for k in ('rows', 'cols'):
        require(r.get(k, spec[k]) == spec[k], 'Wrong dimensions')
    for k in ('elapsed_s', 'check_s'):
        require(type(r[k]) in (int, float) and isfinite(r[k]) and r[k] >= 0, 'Invalid clock')
    require(r['elapsed_s'] > 0 and (r['elapsed_s'] > WALL) == (r['status'] == 'wall_limit'),
            'Clock inconsistent with timeout')
    point = 'point' in r
    checked = 'checked_objective' in r
    proof = 'proof_sha256' in r
    require(point == ('objective' in r) and checked == ('max_violation' in r)
            and point == (checked or 'rejected' in r) and not (checked and 'rejected' in r),
            'Incomplete point check')
    require(not point or (r['status'] not in ('wall_limit', 'import_error') and r['point']
                          and len(r['point']) == spec['cols']), 'Invalid point')
    if checked:
        require(0 <= r['max_violation'] <= 1e-6 and isfinite(r['checked_objective'])
                and abs(float(Fraction(str(r['objective'])))-r['checked_objective']) <= 1.01e-6,
                'Bad objective or violation')
    require(proof == ('claim' in r) and proof == (engine in OA and point), 'Inconsistent claim')
    if engine in OA:
        require('rejected' not in r and r['status'] in (
            'optimal_candidate', 'import_error', 'iteration_limit', 'arithmetic_limit',
            'node_limit', 'time_limit', 'wall_limit'), 'Unknown OA outcome')
        if r['status'] not in ('time_limit', 'wall_limit'):
            require(r['route'] in (('v5',) if engine == 'v5' else ('basis', 'unsupported', 'no_basis')),
                    'Invalid route')
        if r.get('route') == 'basis':
            require(r['status'] == 'optimal_candidate' and spec['panel'] != 'mip4', 'Invalid basis')
        require((r['status'] == 'optimal_candidate') == (r.get('claim') == 'exact_optimal')
                and (not proof or r['claim'] in ('exact_optimal', 'exact_feasible')), 'Invalid claim')
    else:
        require('route' not in r and r['status'] != 'optimal_candidate', 'Wrong engine')


def replay_bundle(proof, r, raw, checker):
    if r.get('route') == 'basis':
        require(proof['point'] == r['point'] and proof['objective'] == r['objective'],
                'Unbound LP proof')
        if raw is not None:
            require(str(verify(raw, proof)) == r['objective'], 'LP replay failed')
            return 'exact LP'
        return 'LP without public input'
    model = proof['model']
    names = [v['name'] for v in model['variables']]
    sol = proof['certificate']['primal'] if r['claim'] == 'exact_optimal' else proof['feasible_solution']
    require(dict(zip(names, sol, strict=True)) == r['point'], 'Unbound Rust proof')
    if raw is not None:
        lp = r['name'].startswith(('netlib-', 'sparse-', 'dense-'))
        converted = load_mps(raw, 'netlib-model' if lp else 'model', expanded_lp=lp, positive_cost_box=True)
        require(converted == model, 'Model mismatch')
    if checker:
        v = json.loads(subprocess.check_output([checker, '-'], input=encode(proof), timeout=10))
        require(v['accepted'] and v['claim'] == r['claim'] and v['solution'] == sol
                and Fraction(v['objective']) == Fraction(r['objective']), 'Rust replay failed')
        return 'Rust' if raw is not None else 'Rust without public input'
    return 'Rust without checker'


def replay(directory, data, models, checker, points):
    metadata = read(directory/'run.json')
    require(metadata['source'] == {k: digest((ROOT/k).read_bytes()) for k in SOURCES}, 'Changed source')
    archive = {}
    for proof in records(directory/'proofs.jsonl.gz'):
        sha = digest(encode(proof))
        require(sha not in archive, 'Duplicate proof')
        archive[sha] = proof
    path = directory/'trials.jsonl'
    journal = path.with_suffix('.jsonl.gz')
    require(path.exists() != journal.exists(), 'Expected exactly one journal')
    path = path if path.exists() else journal
    by_key, seen, checked, count = defaultdict(list), {}, {}, Counter()
    with TemporaryDirectory() as tmp:
        original = Path(tmp)/'model.mps'
        for exp, r in zip(schedule(models), records(path), strict=True):
            name, _, _, engine = exp
            validate(r, exp, models[name])
            by_key[name, engine].append(r)
            if 'proof_sha256' in r:
                key = r['proof_sha256']
                require(key in archive, 'Missing proof')
                claim = (name, r['point'], r['objective'], r['claim'], r.get('route') == 'basis')
                if key not in seen:
                    count[replay_bundle(archive[key], r, data.get(name), checker)] += 1
                    seen[key] = claim
                require(claim == seen[key], 'Changed claim')
            if points and 'point' in r:
                key = (name, encode(r['point']), r['objective'])
                if key not in checked:
                    original.write_bytes(data[name])
                    try:
                        result = check_point(original, r['point'], r['objective'], r['objective'])
                        result.pop('reference_hit')
                    except ValueError as exc:
                        result = dict(rejected=str(exc))
                    checked[key] = result
                require(all(r.get(k) == v for k, v in checked[key].items()), 'Point check mismatch')
    require(archive.keys() == seen.keys(), 'Orphaned proof')
    print('Distinct bundles:', dict(count), 'Distinct points replayed:', len(checked))
    return by_key, {p.name:digest(p.read_bytes()) for p in (directory/'run.json', path, directory/'proofs.jsonl.gz')}


def hit(r, spec):
    if 'reference' not in spec or 'checked_objective' not in r:
        return False
    value = Fraction(r['objective']) if spec['panel'] in FAMILIES else Fraction(str(r['checked_objective']))
    return abs(value-Fraction(str(spec['reference']))) <= Fraction(str(spec['reference_tolerance']))


def exact(r):
    return r.get('claim') == 'exact_optimal'


def score(models, groups):
    rows, cases = [], {}
    for (name, engine), runs in sorted(groups.items()):
        spec = models[name]
        require([r['repeat'] for r in runs] == [1, 2, 3, 4], 'Missing repetitions')
        feasible = all('checked_objective' in r for r in runs)
        row = dict(name=name, panel=spec['panel'], rows=spec['rows'], cols=spec['cols'], engine=engine,
                   checked=int(feasible), proved=int(all(map(exact, runs))) if engine in OA else None,
                   reported_optimal=int(all(r['status']=='optimal' for r in runs)) if engine not in OA else None,
                   reference=spec.get('reference'),
                   hit=int(all(hit(r, spec) for r in runs)) if 'reference' in spec else None,
                   worst_objective=max(r['checked_objective'] for r in runs) if feasible else None,
                   solve_ms=round(1000*median(r['elapsed_s'] for r in runs), 3),
                   check_ms=round(1000*median(r['check_s'] for r in runs), 3),
                   status='|'.join(r['status'] for r in runs))
        rows.append(row)
        cases[name, engine] = row
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)

    def aggregate(panels, size=None):
        names = [n for n,s in models.items() if s['panel'] in panels and (size is None or s['cols']==size)]
        result = dict(n=len(names), references=sum('reference' in models[n] for n in names))
        for engine in (OA if panels[0] in FAMILIES else ENGINES):
            block = [cases[n,engine] for n in names]
            stats = {k:sum(row[k] or 0 for row in block) for k in
                     ('checked','hit','proved' if engine in OA else 'reported_optimal')}
            if engine in OA:
                stats['par2_ms'] = round(1000*mean(
                    r['elapsed_s'] if exact(r) else 2*WALL for n in names for r in groups[n,engine]), 3)
            result[engine] = stats
        return result

    panels = {p:aggregate((p,)) for p in (*LP, 'mip4', *FAMILIES)}
    panels.update(netlib27=aggregate(LP), public31=aggregate((*LP, 'mip4')),
                  matched11=aggregate(('netlib7', 'mip4')), synthetic60=aggregate(FAMILIES))
    scaling = {f:[dict(size=n, **aggregate((f,), n)) for n in SIZES] for f in FAMILIES}
    lost_proofs, lost_points, worse = [], [], []
    for n in models:
        old, new = cases[n,'v5'], cases[n,'v6']
        if old['proved'] and not new['proved']:
            lost_proofs.append(n)
        if old['checked']:
            if not new['checked']:
                lost_points.append(n)
            elif max(Fraction(r['objective']) for r in groups[n,'v6']) > max(
                    Fraction(r['objective']) for r in groups[n,'v5']):
                worse.append(n)
    gain = panels['new17']['v6']['proved'] - panels['new17']['v5']['proved']
    passed = gain >= 4 and panels['netlib7']['v6']['proved'] >= 5 and not (lost_proofs or lost_points or worse)
    common = [n for n,s in models.items() if s['panel'] in LP and
              all(cases[n,e]['checked'] for e in ('v6','copt','highs'))]
    shared = {'n':len(common)}
    if common:
        for e in ('v6','copt','highs'):
            shared[e] = {key:round(1000*median(median(r[key] for r in groups[n,e]) for n in common), 3)
                         for key in ('elapsed_s', 'check_s')}
    result = dict(attempts=sum(map(len, groups.values())), models=len(models), panels=panels,
                  scaling=scaling, shared_lp_ms=shared, additional=gain, lost_proofs=lost_proofs,
                  lost_points=lost_points, worse=worse, score_gates_pass=passed)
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
    groups, files = replay(args.directory, data, models, args.checker, args.points)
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
