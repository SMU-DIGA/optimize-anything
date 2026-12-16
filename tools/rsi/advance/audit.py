"""Audit all sparse checkpoints. Full replay needs the original cached MPS files."""
import argparse
import csv
from fractions import Fraction as F
import gzip
from io import StringIO
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from advance import check
from advance.panel import ROOT, PUBLIC, REPEATS, cases, digest, encode, load, rows
from milp.verify import require

FILES = ('protocol.json', 'baseline.csv', 'trials.jsonl.gz', 'proofs.jsonl.gz', 'results.csv')


def records(path):
    with gzip.open(path, 'rb') as f:
        for line in f:
            yield json.loads(line, object_pairs_hook=check.unique)


def population(mode):
    if mode is None:
        return cases()
    require(mode in ('default', 'hybrid'), 'Unsupported comparison mode')
    return {k:v for k,v in cases().items() if k[0]=='mip'}


def stages(k, mode=None):
    if mode:
        return ['30','32','33','34'] if mode=='default' else ['hybrid']
    return list(map(str, range(24,26) if k=='lp' else range(26,32)))


def archive(directory, output, mode=None, *, extra=None):
    """Group identical evidence by digest. Model hashes bind certificates to their input."""
    seen = set()
    with gzip.open(output/'trials.jsonl.gz','xb') as log, gzip.open(output/'proofs.jsonl.gz','xb') as store:
        for (family, name), sha in (population(mode) | (extra or {})).items():
            raw = load((family,name),sha)
            p = None
            cached = {}
            for repeat in range(REPEATS[family]):
                f = directory/f'{family}-{name}-{repeat}.json.gz'
                trial = json.loads(gzip.decompress(f.read_bytes()),object_pairs_hook=check.unique)
                require((family,name,sha,repeat)==tuple(trial[k] for k in ('family','name','sha256','repeat')),
                        'Unexpected input')
                for key,(seconds,proof) in trial['stages'].items():
                    ref = None
                    if proof:
                        if p is None:
                            p = check.read(raw)
                        bundle = dict(format=check.SCHEMA,sha256=sha,evidence=proof)
                        ref = digest(encode(bundle))
                        if ref not in cached:
                            report = check.report(p,check.internal(proof))
                            cached[ref] = {k:report[k] for k in ('claim','objective','global_bound')}
                        if ref not in seen:
                            seen.add(ref)
                            store.write(encode(bundle)+b'\n')
                    record = cached.get(ref,dict(claim='no_claim',objective=None,global_bound=None))
                    trial['stages'][key] = dict(seconds=seconds,witness=ref,**record)
                log.write(encode(trial)+b'\n')


def verify_records(output, full, cross, mode=None, *, extra=None):
    catalog, trials, binaries, used = population(mode), {}, set(), {}
    if extra:
        catalog.update(extra)
    for trial in records(output/'trials.jsonl.gz'):
        key = trial['family'],trial['name']
        require(trial.get('mode') == mode, 'Wrong solver mode')
        count = REPEATS[key[0]]
        i = trial['repeat']
        require(trial['sha256']==catalog[key] and type(i) is int and 0<=i<count
                and (key,i) not in trials, 'Invalid trial provenance')
        binaries.add(trial['binary'])
        elapsed = trial['seconds']
        entries = trial['stages']
        expected = stages(key[0],mode)
        if extra and mode=='default':
            expected = ['38'] if key in extra else ['34','35','36','37']
        if trial['state']=='timeout':
            require(elapsed>=9.99 and not entries, 'Unexpected deadline')
        elif trial['state']=='rejected' and extra:
            require(0<elapsed<=10 and not entries, 'Invalid rejection')
        else:
            require(0<elapsed<=10 and list(entries)==expected and
                    trial['state']==entries[expected[-1]]['claim'], 'Invalid completion')
        previous = (None,None)
        empty = False
        for stage in entries.values():
            ref = stage['witness']
            require(0<=stage['seconds']<=elapsed+.002, 'Invalid checkpoint time')
            data = {k:stage[k] for k in ('claim','objective','global_bound')}
            if ref is None:
                require(data==dict(claim='no_claim',objective=None,global_bound=None), 'Missing proof')
            else:
                match = key,data
                require(used.setdefault(ref,match)==match, 'Inconsistent proof target')
            now = endpoints(stage)
            if stage['claim']=='exact_infeasible':
                require(extra and previous[0] is None and now==(None,None), 'Conflicting contradiction')
                empty = True
            else:
                require(not empty and (previous[0] is None or now[0] is not None and now[0]<=previous[0])
                        and (previous[1] is None or now[1] is not None and now[1]>=previous[1]),
                        'Worse verified endpoint')
            previous = now
        trials[key,i] = trial
    expected = sum(REPEATS[key[0]] for key in catalog)
    require(len(trials)==expected and len(binaries)==1,'Expected all trials with one executable')
    if cross:
        from milp.crosscheck import check_model
        from lp16.cross import check as compare
        for key, sha in catalog.items():
            raw = load(key,sha)
            if extra and all(trials[key,i]['state']=='rejected' for i in range(REPEATS[key[0]])):
                # No evidence was scored. Skip oversized inputs an independent reader would load.
                try:
                    check.read(raw)
                except ValueError:
                    continue
            if key[0]=='lp':
                compare(ROOT/'artifacts/benchmarks/lp'/(key[1]+'.mps'),check.read(raw))
            else:
                check_model(raw)
    last = None
    for bundle in records(output/'proofs.jsonl.gz'):
        key, data = used.pop(digest(encode(bundle)))
        require(bundle['sha256']==catalog[key] and bundle['format']==check.SCHEMA,'Wrong source')
        if full:
            if key != last:
                p = check.read(load(key,catalog[key]))
                last = key
            report = check.report(p,check.internal(bundle['evidence']))
            require(data=={k:report[k] for k in data},'Independent replay failed')
    require(not used,'Missing witnesses')
    return trials, binaries.pop()


def endpoints(r):
    return tuple(F(r[k]) if r.get(k) is not None else None for k in ('objective','global_bound'))


def present(values, aggregate):
    return aggregate(values) if None not in values else None


def aggregate(trials, output, mode=None):
    peers = {(r['family'],r['name']):r for r in rows(ROOT/'docs/peers/results.csv')
             if r['engine']=='copt' and r['ran']=='1'}
    base = {(r['family'],r['name']):r for r in rows(output/'baseline.csv')}
    targets = {r['name']:F(r['v38_value']) for r in rows(ROOT/'docs/rsi-v19/results.csv')
               if r['engine']=='v19' and r['v38_status']=='opt'}
    require(set(peers)==set(base)==set(cases()),'Population mismatch')
    catalog = population(mode)
    results = []
    for key,peer in peers.items():
        if key not in catalog:
            continue
        family,name = key
        sample = [trials[key,i] for i in range(REPEATS[family])]
        b = base[key]
        previous = [(F(b['cost']) if b['cost'] else None, None)] * len(sample)
        target = targets.get(name) if family=='mip' else None
        for version in stages(family,mode):
            entries = [t['stages'].get(version,{}) for t in sample]
            current = list(map(endpoints,entries))
            upper = present([a for a,_ in current],max)
            lower = present([b for _,b in current],min)
            proved = all(r.get('claim') in ('exact_optimal','exact_integer_optimal') for r in entries)
            def gain(idx):
                def better(a,b):
                    if b is None:
                        return False
                    if a is None:
                        return True
                    return b<a if idx==0 else b>a+max(1,abs(a))*F(1,10**6)
                return all(better(a[idx],b[idx]) for a,b in zip(previous,current))
            cost_gain = gain(0)
            bound_gain = gain(1)
            improved = (proved and base[key]['status']!='exact_optimal' if version=='24' else
                        proved and any(a is None for a,b in previous) if version=='25' else
                        bound_gain if version=='30' else cost_gain or (version=='28' and bound_gain))
            if mode and version in ('30','hybrid'):
                # Separate cold runs have no preceding checkpoint for paired gains.
                improved = cost_gain = bound_gain = False
            elif version == '34':
                improved = bound_gain
            if family=='lp' and proved:
                require(abs(F(peer['objective'])-upper)<=max(1,abs(upper))*F(1,10**6),
                        'COPT LP disagreement on '+name)
            if upper is not None and target is not None:
                require(upper >= target-max(1,abs(target))*F(1,10**6),'Reference conflict on '+name)
            near = target is not None and upper is not None and abs(upper-target)*100<=max(1,abs(target))
            results.append(dict(family=family,name=name,stage='v'+version if version.isdigit() else version,feasible=int(upper is not None),
                                optimal=int(proved),near=int(near),improved=int(improved),
                                better_point=int(cost_gain),better_bound=int(bound_gain),
                                objective=upper if upper is not None else '',
                                lower=lower if lower is not None else '',
                                reference=target if target is not None else '',
                                copt_objective=peer['objective'], copt_optimal=peer['optimal'],
                                copt_near=peer['within_1pct'] if target is not None else '',
                                full_run_ms=round(1000*median(t['seconds'] for t in sample),3),
                                statuses='|'.join(r.get('claim','timeout') for r in entries)))
            previous = current
    return results


def baseline(results, output):
    scores = {}
    refs = {r['name']:r['reference'] for r in results if r['stage']=='v26'}
    for family in REPEATS:
        group = [r for r in rows(output/'baseline.csv') if r['family']==family]
        scores[family] = dict(models=len(group),
            optimal=sum(r['status'] in ('exact_optimal','exact_integer_optimal') for r in group))
        if family == 'mip':
            points = [(F(r['cost']), refs[r['name']]) for r in group if r['cost']]
            scores[family].update(feasible=len(points),
                near=sum(t != '' and abs(c-t)*100<=max(1,abs(t)) for c,t in points))
    return scores


def summary(results, trials, binary, output):
    stages = {}
    for version in range(24,32):
        rr = [r for r in results if r['stage']=='v'+str(version)]
        record = dict(models=len(rr),**{k:sum(r[k] for r in rr)
                        for k in ('feasible','optimal','near','improved','better_point','better_bound')})
        stages[str(version)] = record
    a,b,c,d,e,f,g,h = stages.values()
    passed = [a['optimal']>=75, b['optimal']>=89 and b['optimal']>=a['optimal'],
              c['feasible']>=24, d['better_point']>=8, e['improved']>=10 and e['feasible']>=28,
              f['better_point']>=3 and f['near']>=e['near']+2, g['better_bound']>=4 and
              g['optimal']>f['optimal'], h['feasible']>=30 and h['near']>=15 and h['feasible']>=g['feasible']]
    for r,p in zip(stages.values(),passed):
        r['accepted'] = p
    copt = {}
    for k,s in [('lp','v25'),('mip','v31')]:
        rs = [r for r in results if r['stage']==s]
        copt[k]=dict(models=len(rs),optimal=sum(int(r['copt_optimal']) for r in rs),
                     feasible=sum(bool(r['copt_objective']) for r in rs),
                     near=sum(int(r['copt_near'] or 0) for r in rs))
    return dict(version='v31',stages=stages,copt=copt,trials=len(trials),binary_sha256=binary,
                timeouts=sum(t['state']=='timeout' for t in trials.values()),
                baseline=baseline(results, output))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--directory',type=Path,default=PUBLIC)
    ap.add_argument('--archive',type=Path,help='Write a fresh archive from these CLI runs')
    ap.add_argument('--full',action='store_true')
    ap.add_argument('--cross',action='store_true')
    args = ap.parse_args()
    out = args.directory
    if args.archive:
        archive(args.archive,out)
    trials,binary = verify_records(out,args.full,args.cross)
    data = aggregate(trials,out)
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(data[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(data)
    stats = summary(data,trials,binary,out)
    if args.archive:
        with (out/'results.csv').open('xb') as f:
            f.write(buf.getvalue().encode())
    stats['sha256'] = {name:digest((out/name).read_bytes()) for name in FILES}
    if args.archive:
        with (out/'summary.json').open('x') as f:
            json.dump(stats,f,indent=2)
            f.write('\n')
    require((out/'results.csv').read_text()==buf.getvalue() and
            json.loads((out/'summary.json').read_bytes())==stats,'Changed scores')
    print(stats['trials'],'attempts,',stats['timeouts'],'timeouts')
    for k,v in stats['stages'].items():
        print(k, v)


if __name__ == '__main__':
    main()
