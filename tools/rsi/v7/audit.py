"""Rebuild paired v7 scores. Full replay uses original MPS, independent Rust and Python checks."""
import argparse
from collections import Counter, defaultdict
import csv
from fractions import Fraction as F
import gzip
from io import StringIO
import json
from math import isfinite
from pathlib import Path
from statistics import mean, median
import subprocess
import sys
from tempfile import TemporaryDirectory

from design import (CACHE, ENGINES, FAMILIES, OA, PUBLIC, ROOT, SIZES, WALL, digest, encode,
                    frozen, inputs, parse, read, require, schedule, unique)
from v7.verify import verify
from benchmark_mps import load_mps
sys.path.insert(0, str(ROOT/'tools/scaling'))
from matched_check import check_point

EXACT = ('exact_integer_optimal', 'exact_optimal')
NATIVE = ('lp', 'residual')


def records(path):
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rb') as f:
        for line in f:
            obj = json.loads(line, object_pairs_hook=unique)
            require(encode(obj)+b'\n' == line, 'Non-canonical record')
            yield obj


def check_source(directory):
    run = read(directory/'run.json')
    expected = read(ROOT/'docs/rsi-v6/run.json')['source']
    require(run['source'] == expected, 'Wrong baseline')
    names = ('run','design','worker','mps','root','cover','residual','verify','generated')
    require(set(run['v7']) == {f'tools/rsi/v7/{n}.py' for n in names} |
            {'docs/rsi-v7/protocol.json','tools/scaling/matched.py'}, 'Missing source hash')
    for k,v in {**run['source'], **run['v7']}.items():
        require(digest((ROOT/k).read_bytes()) == v, f'Changed source {k}')


def validate(r, slot, model):
    for field, value in zip(('name','repeat','position','engine'), slot, strict=True):
        require(type(r[field]) is type(value) and r[field] == value, 'Invalid schedule')
    require(all(r.get(k,model[k])==model[k] for k in ('cols','rows'))
            and r['mps_sha256']==model['mps_sha256'], 'Changed model')
    for k in ('check_s','elapsed_s'):
        require(type(r[k]) in (float,int) and isfinite(r[k]) and r[k]>=0, 'Invalid timing')
    require(r['elapsed_s']>0 and (r['elapsed_s']>WALL)==(r['status']=='wall_limit'), 'Wrong timeout')
    point, checked = 'point' in r, 'checked_objective' in r
    require(point==('objective' in r) and checked==('max_violation' in r)
            and int(point)==int(checked)+int('rejected' in r), 'Missing point/validation')
    if point:
        require(type(r['point']) is dict and len(r['point'])==model['cols'] and
                r['status'] not in ('wall_limit','import_error'), 'Bad point')
    if checked:
        require(isfinite(r['checked_objective']) and 0<=r['max_violation']<=1e-6 and
                abs(float(F(str(r['objective'])))-r['checked_objective'])<=1.01e-6, 'Bad check')
    oa = r['engine'] in OA
    require(('proof_sha256' in r)==('claim' in r)==(oa and point), 'Missing or misplaced proof')
    native = r.get('route') in NATIVE
    require(('lower' in r)==native, 'Unexpected bound')
    if not oa:
        require('route' not in r and r['status'] in ('optimal','time_limit','wall_limit','import_error'),
                'Invalid numerical status')
        return
    require('rejected' not in r, 'Rejected OA result')
    if native:
        require(r['engine']=='v7' and point and r['status']=='verified_candidate', 'Wrong evidence path')
        lo, hi = F(r['lower']), F(r['objective'])
        require(lo<=hi and r['claim']==('exact_optimal' if lo==hi else 'certified_interval')
                and (lo==hi or r['route']=='lp'), 'Invalid certificate interval')
    else:
        require(r['status'] in ('optimal_candidate','iteration_limit','arithmetic_limit','node_limit',
                                'import_error','time_limit','wall_limit') and
                (r.get('route')=='unsupported' or r['status'] in ('time_limit','wall_limit')),
                'Unexpected baseline status')
        require((r['status']=='optimal_candidate')==(r.get('claim')=='exact_integer_optimal')
                and (not point or r['claim'] in ('exact_feasible','exact_integer_optimal')), 'Wrong Rust claim')


def bound(r):
    if r.get('claim') in EXACT:
        return F(r['objective'])
    if r.get('claim') == 'certified_interval':
        return F(r['lower'])
    return None


def replay_proof(proof, r, raw, checker):
    if r['route'] in NATIVE:
        require(proof['rule']==r['route'], 'Wrong rule')
        if raw is None:
            return 'needs public input'
        p = parse(raw)
        require(dict(zip(p['names'],proof['point'],strict=True))==r['point'], 'Point substitution')
        hi, lo = verify(p, proof)
        require(str(hi)==r['objective'] and str(lo)==r['lower'], 'Bound substitution')
        return r['route']
    m = proof['model']
    if raw is not None:
        require(m==load_mps(raw, 'model', positive_cost_box=True), 'Changed Rust model')
    if 'mip_certificate' in proof:
        x = proof['mip_certificate']['incumbent']
    elif 'certificate' in proof:
        x = proof['certificate']['primal']
    else:
        x = proof['feasible_solution']
    require(dict(zip([v['name'] for v in m['variables']], x, strict=True))==r['point'], 'Wrong point')
    require(sum(F(c)*F(z) for c,z in zip(m['objective'],x,strict=True))==F(r['objective']), 'Wrong cost')
    if not checker:
        return 'needs Rust checker'
    v = json.loads(subprocess.check_output([checker,'-'], input=encode(proof), timeout=10))
    require(v['accepted'] and v['solution']==x and v['claim']==r['claim']
            and F(v['objective'])==F(r['objective']), 'Rust replay failed')
    return 'Rust' if raw is not None else 'Rust without public input'


def check_matrix(path):
    """Compare the entire parsed model with a second reader, including the continuous tail."""
    import highspy as h
    reader = h.Highs()
    reader.setOptionValue('output_flag',False)
    require(reader.readModel(str(path))==h.HighsStatus.kOk, 'MPS read error')
    lp, p = reader.getLp(), parse(path.read_bytes())
    a = lp.a_matrix_
    require(a.format_==h.MatrixFormat.kColwise and lp.offset_==0 and lp.sense_==h.ObjSense.kMinimize
            and reader.getHessianNumNz()==0 and lp.col_names_==p['names'] and lp.num_row_==len(p['rows']),
            'MPS structure mismatch')
    types = [h.HighsVarType.kInteger if b else h.HighsVarType.kContinuous for b in p['integer']]
    require(types==lp.integrality_ and all(x==0 for x in lp.col_lower_), 'MPS domains mismatch')
    def finite(x):
        return F(str(x)) if isfinite(x) else x
    require(list(map(finite,lp.col_cost_))==p['cost'] and list(map(finite,lp.col_upper_))==
            [float('inf') if u is None else u for u in p['upper']], 'MPS costs/bounds mismatch')
    for i,(kind,_,b) in enumerate(p['rows']):
        require(finite(lp.row_lower_[i])==(float('-inf') if kind=='L' else b) and
                finite(lp.row_upper_[i])==(float('inf') if kind=='G' else b), 'MPS row mismatch')
    for j in range(lp.num_col_):
        column = [F(0)]*lp.num_row_
        for k in range(a.start_[j],a.start_[j+1]):
            column[a.index_[k]] += finite(a.value_[k])
        require(column==[row[j] for _,row,_ in p['rows']], 'MPS coefficient mismatch')


def replay(directory, models, data, checker, points):
    check_source(directory)
    archive = {}
    for proof in records(directory/'proofs.jsonl.gz'):
        sha = digest(encode(proof))
        require(sha not in archive,'Duplicate proof')
        archive[sha] = proof
    path = directory/'trials.jsonl'
    gz = directory/'trials.jsonl.gz'
    require(gz.exists()!=path.exists(),'Need one journal')
    journal = path if path.exists() else gz
    groups, seen, checks, counts = defaultdict(list), {}, {}, Counter()
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/'model.mps'
        if points:
            for raw in data.values():
                path.write_bytes(raw)
                check_matrix(path)
        for slot, r in zip(schedule(models),records(journal), strict=True):
            name, _, _, engine = slot
            validate(r, slot, models[name])
            groups[name,engine].append(r)
            if 'proof_sha256' in r:
                key = r['proof_sha256']
                require(key in archive,'Missing proof')
                claim = (name,r['route'],r['point'],r['objective'],r.get('lower'),r['claim'])
                if key not in seen:
                    counts[replay_proof(archive[key],r,data.get(name),checker)] += 1
                    seen[key] = claim
                require(seen[key]==claim,'Inconsistent repeated claim')
            if points and 'point' in r:
                key = (name,encode(r['point']),r['objective'])
                if key not in checks:
                    path.write_bytes(data[name])
                    try:
                        result = check_point(path,r['point'],r['objective'],r['objective'])
                        del result['reference_hit']
                    except ValueError as e:
                        result = dict(rejected=str(e))
                    checks[key] = result
                require(all(r.get(k)==v for k,v in checks[key].items()), 'Point replay failed')
    require(archive.keys()==seen.keys(), 'Unused proof')
    print('Proofs:',dict(counts),'Distinct point checks:',len(checks))
    return groups, {f.name:digest(f.read_bytes()) for f in (directory/'run.json',directory/'proofs.jsonl.gz',journal)}


def score(models, groups):
    """A complete four-run block, never the best attempt, is the unit of analysis."""
    expected = {(n,e) for n,_,_,e in schedule(models)}
    require(expected==groups.keys(), 'Incomplete panel')
    rows, values = {}, {}
    for name,e in sorted(expected):
        spec = models[name]
        runs = groups[name,e]
        require([r['repeat'] for r in runs]==[1,2,3,4], 'Incomplete repetitions')
        ok = all('checked_objective' in r for r in runs)
        known = ok and all(bound(r) is not None for r in runs)
        exact = ok and all(r.get('claim') in EXACT for r in runs)
        hi = max(F(str(r['objective'])) for r in runs) if ok else None
        lo = min(bound(r) for r in runs) if known else None
        require(not known or lo<=hi, 'Empty interval')
        require(not exact or lo==hi, 'Inconsistent exact optima')
        values[name,e] = hi
        rows[name,e] = dict(name=name, family=spec['family'], discrete=spec['discrete'],
                            cols=spec['cols'],rows=spec['rows'],engine=e, checked=int(ok),
                            bounded=int(known) if e in OA else None,
                            proved=int(exact) if e in OA else None,
                            native_optimal=int(all(r['status']=='optimal' for r in runs)) if e not in OA else None,
                            worst_objective=float(hi) if ok else None,
                            verified_lower=float(lo) if known else None,
                            absolute_gap=float(hi-lo) if known else None,
                            median_ms=round(1000*median(r['elapsed_s'] for r in runs),3),
                            check_ms=round(1000*median(r['check_s'] for r in runs),3),
                            status='|'.join(r['status'] for r in runs))
    out = StringIO()
    writer = csv.DictWriter(out,fieldnames=next(iter(rows.values())).keys(),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows.values())

    def compare(names, engines=OA):
        block = dict(n=len(names), improved=[], gained_points=[], lost_points=[], lost_proofs=[],
                     worse=[], gained_proofs=[])
        for e in engines:
            keys = ('checked','bounded','proved') if e in OA else ('checked','native_optimal')
            stats = {k:sum(rows[n,e][k] for n in names) for k in keys}
            runs = [r for n in names for r in groups[n,e]]
            stats['median_ms'] = round(1000*median(r['elapsed_s'] for r in runs),3)
            if e in OA:
                stats['par2_ms'] = round(1000*mean(
                    r['elapsed_s'] if r.get('claim') in EXACT else WALL*2 for r in runs),3)
            block[e] = stats
        for n in names:
            a,b = values[n,'v6'],values[n,'v7']
            if a is not None and b is not None:
                if b<a:
                    block['improved'].append(n)
                elif b>a:
                    block['worse'].append(n)
            elif a!=b:
                block['lost_points' if b is None else 'gained_points'].append(n)
            old, new = rows[n,'v6']['proved'], rows[n,'v7']['proved']
            if old!=new:
                block['lost_proofs' if old else 'gained_proofs'].append(n)
        return block

    sets = {k:sorted(n for n,m in models.items() if m['family']==k) for k in ('public',*FAMILIES)}
    public = compare(sets['public'], ENGINES)
    new = compare(sorted(n for f in FAMILIES for n in sets[f]))
    scales = {f:[dict(size=s,**compare([n for n in sets[f] if models[n]['discrete']==s]))
                 for s in SIZES] for f in FAMILIES}
    gains = {k:new['v7'][k]-new['v6'][k] for k in ('proved','bounded')}
    passed = (gains['proved']>=8 and gains['bounded']>=20 and len(public['improved'])>=2
              and public['v7']['proved']>=1 and
              not any(block[k] for block in (public,new) for k in ('lost_points','lost_proofs','worse')))
    return dict(attempts=4*len(rows),models=len(models),score_gates_pass=passed,additional=gains,
                public=public,generated=new,families={f:compare(sets[f]) for f in FAMILIES},
                scaling=scales),out.getvalue().encode()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--directory', type=Path, default=PUBLIC)
    p.add_argument('--cache', type=Path, default=CACHE)
    p.add_argument('--public', action='store_true', help='Check public MPS in cache')
    p.add_argument('--fetch', action='store_true', help='Download missing pinned public inputs')
    p.add_argument('--checker', type=Path, help='Run oa-check-all on Rust bundles')
    p.add_argument('--points', action='store_true', help='Recheck every matrix and point using highspy')
    p.add_argument('--write', action='store_true', help='Create score files, refusing to overwrite')
    args = p.parse_args()
    data = inputs(args.cache, args.fetch, args.public or args.fetch or args.points)
    models = frozen(data)
    groups, files = replay(args.directory,models,data,args.checker,args.points)
    result, table = score(models,groups)
    result['files'] = files
    summary = (json.dumps(result,sort_keys=True,indent=2)+'\n').encode()
    for f,body in [('summary.json',summary),('results.csv',table)]:
        dest = args.directory/f
        if args.write:
            with dest.open('xb') as stream:
                stream.write(body)
        else:
            require(dest.read_bytes()==body,'Stale score '+f)
    print('Score gates:', result['score_gates_pass'], 'Generated gains:', result['additional'])
    print('Full replay:',bool(args.checker and args.points))


if __name__ == '__main__':
    main()
