"""Reconstruct all CVRP results. Full mode checks the claims against the original files."""
import argparse
from collections import Counter, defaultdict
import csv
from fractions import Fraction as F
import gzip
from io import StringIO
import json
from pathlib import Path
from statistics import median

from . import bounds, catalog, verify
from .experiment import (BINS, METHODS, PUBLIC, REPEATS, WALL, decode, digest,
                         encode, frozen, require, schedule)


def validate(row, slot):
    require(all(type(row[k]) is type(v) and row[k]==v for k,v in slot.items()),
            'Mismatched, missing or out-of-order attempt')
    status, elapsed = row['status'], row['elapsed_ns']
    require(type(elapsed) is int and elapsed>0 and
            (status=='timeout')==(elapsed>WALL*10**9), 'Inconsistent elapsed time')
    need = {'submitted':{'cost','routes'}, 'worker_error':{'returncode'},
            'timeout':set(), 'bad_output':set()}
    require(status in need and set(row)==set(slot)|{'status','elapsed_ns'}|need[status],
            'Incorrect result fields')


def records(path):
    with gzip.open(path,'rb') as stream:
        for line in stream:
            row = decode(line)
            require(encode(row)+b'\n'==line,'Noncanonical route record')
            yield row


def replay(directory, cases, cache, write):
    """External checks are deliberately outside the worker budget."""
    inputs = catalog.originals(cache) if cache else {}
    solutions = catalog.solutions(cache) if cache else {}
    path = directory/'checks.json.gz'
    saved = {} if write else decode(gzip.decompress(path.read_bytes()))
    model_checks = {}
    for row in cases:
        key, ref = row['name'], int(row['reference'])
        if cache:
            raw = inputs[key].read_bytes()
            original = verify.check_solution(raw, solutions[key].read_bytes(), ref)
            require(original['customers']==int(row['customers']) and
                    original['capacity']==int(row['capacity']), 'Manifest dimensions changed')
            witness = bounds.propose(raw) if write else saved['models'][key]['potential']
            detail = dict(official_vehicles=original['vehicles'], potential=witness,
                          **bounds.check(raw,witness))
        else:
            detail = saved['models'][key]
        require(0<detail['lower']==max(detail['degree'],detail['radial'])<=ref,
                'Invalid lower bound or reference cost')
        model_checks[key] = detail
    verdicts, groups = {}, defaultdict(list)
    for slot,row in zip(schedule(cases), records(directory/'routes.jsonl.gz'), strict=True):
        validate(row,slot)
        key = row['name']
        token = digest(encode(row))
        if row['status']=='submitted':
            if cache:
                try:
                    result = verify.check(inputs[key].read_bytes(),row['routes'],row['cost'])
                except ValueError as error:
                    result = dict(rejected=str(error))
            else:
                result = saved['verdicts'][token]
            verdicts[token] = result
            if 'rejected' in result:
                row['status'] = 'rejected'
            else:
                require(type(row['cost']) is int and row['cost']>=model_checks[key]['lower']
                        and result['vehicles']==len(row['routes'])
                        and all(type(v) is int for route in row['routes'] for v in route)
                        and sorted(v for route in row['routes'] for v in route)
                            ==list(range(1,result['customers']+1)), 'Invalid saved route')
                row['status'] = 'checked'
        groups[key,row['method']].append(row)
    checks = dict(models=model_checks,verdicts=verdicts)
    if write:
        with path.open('xb') as f:
            f.write(gzip.compress(encode(checks)+b'\n',mtime=0))
    else:
        require(encode(saved)==encode(checks),'Changed external verdict or witness')
    return groups,model_checks


def model_row(spec, method, runs, bound):
    require(len(runs)==REPEATS,'Incomplete pair')
    ref, lower = int(spec['reference']),bound['lower']
    ok = all(r['status']=='checked' for r in runs)
    worst = max(runs,key=lambda r:r['cost']) if ok else {}
    cost = worst.get('cost')
    return dict(name=spec['name'],customers=int(spec['customers']),capacity=int(spec['capacity']),
                reference=ref,optimal=spec['optimal'],method=method,
                status='|'.join(r['status'] for r in runs),checked=int(ok),cost=cost,
                vehicles=len(worst['routes']) if ok else None,
                gap_pct=round(float(F(100*(cost-ref),ref)),6) if ok else None,
                lower=lower,degree=bound['degree'],radial=bound['radial'],
                certified_gap=cost-lower if ok else None,proved=int(ok and cost==lower),
                median_ms=round(median(r['elapsed_ns'] for r in runs)/1e6,6))


def metrics(rows):
    valid = [r for r in rows if r['checked']]
    gaps = [F(100*(r['cost']-r['reference']),r['reference']) for r in valid]
    times = [r['median_ms'] for r in rows]
    return dict(checked=len(valid), median_gap_pct=round(float(median(gaps)),6) if gaps else None,
                mean_gap_pct=round(float(sum(gaps)/len(gaps)),6) if gaps else None,
                worst_gap_pct=round(float(max(gaps)),6) if gaps else None,
                median_ms=round(median(times),6) if times else None,
                proved=sum(r['proved'] for r in valid),matches=gaps.count(0),
                below_reference=sum(g<0 for g in gaps))


def block(rows):
    methods = {m:metrics([r for r in rows if r['method']==m]) for m in METHODS}
    return dict(models=len(rows)//len(METHODS),methods=methods)


def compare(rows, method, baseline='savings'):
    costs = {(r['name'],r['method']):r['cost'] for r in rows}
    counts = dict(wins=0,ties=0,losses=0,unpaired=0)
    for (name,m),new in costs.items():
        if m!=method:
            continue
        old = costs[name,baseline]
        kind = ('unpaired' if new is None or old is None else
                'wins' if new<old else 'losses' if new>old else 'ties')
        counts[kind] += 1
    return counts


def score(cases,groups,checks):
    rows = [model_row(r,m,groups[r['name'],m],checks[r['name']]) for r in cases for m in METHODS]
    results = StringIO()
    writer = csv.DictWriter(results,fieldnames=rows[0].keys(),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    report = block(rows)
    counts = Counter(r['status'] for runs in groups.values() for r in runs)
    report.update(attempts=sum(counts.values()),statuses=dict(counts),wall_s=WALL,repeats=REPEATS,
                  comparisons={m:compare(rows,m) for m in METHODS[1:]},
                  iterated_vs_descent=compare(rows,'iterated','descent'),
                  library_optimal={k:block([r for r in rows if r['optimal']==k]) for k in ('yes','no')},
                  bins=[dict(up_to=b,**block([r for r in rows if a<r['customers']<=b]))
                        for a,b in zip((0,*BINS[:-1]),BINS,strict=True)])
    paired = report['comparisons']['iterated']
    report['retained'] = False
    if paired['unpaired']==0 and paired['losses']==0:
        # Decide on unrounded fractions, never on the displayed percentages.
        def gap(method):
            return median(F(100*(r['cost']-r['reference']),r['reference'])
                          for r in rows if r['method']==method)
        report['retained'] = gap('savings')-gap('iterated')>=1
    return report,results.getvalue().encode()


def audit(directory=PUBLIC,cache=None,write=False):
    rules = frozen()
    require(not write or cache is not None, 'Publishing requires full verification')
    meta = decode((directory/'run.json').read_bytes())
    require(meta['protocol']==digest(encode(rules)+b'\n'), 'Unexpected protocol')
    cases = catalog.catalog()
    groups,checks = replay(directory,cases,cache,write)
    summary,results = score(cases,groups,checks)
    summary['files'] = {f:digest((directory/f).read_bytes())
                        for f in ('run.json','routes.jsonl.gz','checks.json.gz')}
    summary['files']['results.csv'] = digest(results)
    raw = (json.dumps(summary,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    for filename, content in [('results.csv',results),('summary.json',raw)]:
        path = directory/filename
        if write:
            with path.open('xb') as out:
                out.write(content)
        else:
            require(path.read_bytes()==content,'Changed CVRP report '+filename)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory',type=Path,default=PUBLIC)
    parser.add_argument('--cache',type=Path,default=catalog.CACHE)
    parser.add_argument('--full',action='store_true')
    parser.add_argument('--write',action='store_true')
    args = parser.parse_args()
    result = audit(args.directory,args.cache if args.full else None,args.write)
    print('Original files verified' if args.full else 'Offline accounting',result['statuses'])
    for name,detail in result['methods'].items():
        print(name,detail)
    print(result['comparisons'],'retained',result['retained'])
