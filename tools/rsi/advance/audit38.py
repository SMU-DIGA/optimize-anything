"""Account for all v35–38 runs and replay optional integer contradictions and lower bounds."""
import argparse
import csv
from fractions import Fraction as F
from io import StringIO
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from advance import audit, check
from advance.panel import EXPANDED, PUBLIC, ROOT, additional, digest, load, rows
from milp.verify import require

PRIOR = PUBLIC.with_name('rsi-v34') / 'summary.json'
PROTOCOL = 'fc7fefcf8c400a88e27dc34998aed718b47dbc5d271334f94194f6ae8e9762ae'
MODES = ('default', 'hybrid')


def table(data):
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=list(data[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(data)
    return out.getvalue().encode()


def references(out, extra, refresh, write):
    path = out/'reference.csv'
    if refresh:
        # The reference file is never available to the solver or timing harness.
        sys.path.insert(0, str(ROOT))
        from tools.benchmarks.mip import references as official
        src = official()
        data = []
        for _, name in extra:
            status, val = src[name]
            data.append(dict(name=name, status=status.strip('='), value=val if val is not None else ''))
        if write:
            with path.open('xb') as stream:
                stream.write(table(data))
        require(path.read_bytes()==table(data), 'Different official reference values')
    known = {r['name']:(r['v38_status'], r['v38_value']) for r in rows(ROOT/'docs/rsi-v19/results.csv')
             if r['engine']=='v19'}
    refs = {r['name']:(r['status'], r['value']) for r in rows(path)}
    require(set(refs)=={n for _,n in extra} and not refs.keys() & known.keys(),
            'Reference population mismatch')
    return known | refs


def outcomes(records, extra, refs, mode):
    peers = {r['name']:r for r in rows(ROOT/'docs/peers/results.csv')
             if r['family']=='mip' and r['engine']=='copt' and r['ran']=='1'}
    result = []
    for key in (audit.population(mode) | extra):
        expanded = key in extra
        name = key[1]
        status, value = refs[name]
        require(status in ('opt', 'inf', 'best') and bool(value)==(status!='inf'), 'Bad target')
        target = F(value) if status=='opt' else None
        peer = peers.get(name, {})
        sample = [records[key, i] for i in range(3)]
        stages = ['v38'] if expanded else ['v34','v35','v36','v37']
        if mode=='hybrid':
            stages = ['expanded_hybrid' if expanded else 'hybrid']
        previous = None
        for stage in stages:
            code = 'hybrid' if mode=='hybrid' else stage[1:]
            parts = [r['stages'].get(code, {}) for r in sample]
            endpoints = list(map(audit.endpoints, parts))
            high = audit.present([a for a,b in endpoints], max)
            low = audit.present([b for a,b in endpoints], min)
            claims = [p.get('claim',r['state']) for p,r in zip(parts,sample)]
            optimal = all(k=='exact_integer_optimal' for k in claims)
            empty = all(k=='exact_infeasible' for k in claims)
            for (a,b), claim in zip(endpoints,claims):
                if status == 'inf':
                    require(a is None, 'Verified solution conflicts with infeasibility')
                else:
                    require(claim!='exact_infeasible', 'Contradiction on a feasible model')
                if target is not None:
                    tol = max(1,abs(target))*F(1,10**6)
                    require((a is None or a>=target-tol) and (b is None or b<=target+tol),
                            'Reference conflict: '+name)
            near = high is not None and target is not None and abs(high-target)*100<=max(1,abs(target))
            gain = previous is not None and all(b is not None and
                (prev is None or b>prev+max(1,abs(prev))*F(1,10**6))
                for (_,b),(_,prev) in zip(endpoints, previous))
            better_point = previous is not None and all(a is not None and
                (prev is None or a<prev) for (a,_),(prev,_) in zip(endpoints, previous))
            improved = {'v35':gain, 'v36':empty, 'v37':gain, 'v38':high is not None}.get(stage,False)
            result.append(dict(panel='expanded' if expanded else 'known', family='mip', name=name,
                stage=stage, feasible=int(high is not None), bounded=int(low is not None),
                optimal=int(optimal), infeasible=int(empty), near=int(near), improved=int(improved),
                better_point=int(better_point), better_bound=int(gain),
                objective=high if high is not None else '', lower=low if low is not None else '',
                reference=target if target is not None else '', reference_status=status,
                copt_objective=peer.get('objective',''), copt_optimal=peer.get('optimal',''),
                copt_near=peer.get('within_1pct','') if target is not None else '',
                full_run_ms=round(1000*median(t['seconds'] for t in sample),3),
                statuses='|'.join(claims)))
            previous = endpoints
    return result


def summary(data):
    stages = {}
    for code in ('34','35','36','37','hybrid','38','expanded_hybrid'):
        items = [r for r in data if r['stage']==('v'+code if code.isdigit() else code)]
        require(len(items)==(31 if code in ('38','expanded_hybrid') else 38), 'Incomplete scores')
        stages[code] = dict(models=len(items), references=sum(r['reference']!='' for r in items),
            **{k:sum(r[k] for r in items) for k in
               ('feasible','bounded','optimal','infeasible','near','improved','better_point','better_bound')})
    a,b,c,d,h,e,f = stages.values()
    old = json.loads(PRIOR.read_bytes())
    a['accepted'] = all(a[k]>=old['stages']['34'][k] for k in ('optimal','feasible','near'))
    b['accepted'] = b['optimal'] > a['optimal']
    c['accepted'] = c['infeasible'] >= 1
    d['accepted'] = d['better_bound'] >= 3 and d['optimal'] > c['optimal']
    h['accepted'] = h['feasible']>=old['near_copt']['mip_feasible'] and h['near']>=old['near_copt']['mip_within_1pct']
    f['accepted'] = f['feasible']>=15
    e['accepted'] = e['feasible']>=10 and e['bounded']>=24 and f['accepted']
    return dict(version='v38', stages=stages, v34_summary_sha256=digest(PRIOR.read_bytes()))


def rejection_reasons(trials, extra):
    reasons = {}
    catalog = audit.population('default') | extra
    for (key,_), trial in trials.items():
        if trial['state']!='rejected' or key[1] in reasons:
            continue
        try:
            check.read(load(key,catalog[key]))
        except ValueError as err:
            reasons[key[1]] = str(err)[:120]
        else:
            raise ValueError('Unexpected executable rejection for '+key[1])
    return reasons


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--directory', type=Path, default=EXPANDED)
    ap.add_argument('--archive', type=Path, help='Fresh cold runs, default/ and hybrid/')
    ap.add_argument('--full', action='store_true', help='Replay every distinct certificate on the original MPS')
    ap.add_argument('--cross', action='store_true', help='Also compare each accepted input with HiGHS')
    args = ap.parse_args()
    out, extra = args.directory, additional()
    require(digest((out/'protocol.json').read_bytes())==PROTOCOL and
            (out/'expanded.csv').read_bytes()==(EXPANDED/'expanded.csv').read_bytes(), 'Study changed')
    files = ['protocol.json','expanded.csv','reference.csv','results.csv']
    total = rejected = timeouts = 0
    data, binaries, reasons = [], set(), {}
    refs = references(out, extra, args.full or args.archive, args.archive)
    for mode in MODES:
        directory = out/mode
        if args.archive:
            directory.mkdir()
            audit.archive(args.archive/mode, directory, mode, extra=extra)
        records, binary = audit.verify_records(directory, args.full, args.cross and mode=='default',
                                               mode, extra=extra)
        binaries.add(binary)
        total += len(records)
        timeouts += sum(t['state']=='timeout' for t in records.values())
        rejected += sum(t['state']=='rejected' for t in records.values())
        if args.full or args.archive:
            reasons.update(rejection_reasons(records,extra))
        data.extend(outcomes(records, extra, refs, mode))
        files.extend(mode+'/'+name for name in ('trials.jsonl.gz','proofs.jsonl.gz'))
    require(total==414 and len(binaries)==1, 'Unexpected binary or trial count')
    if args.archive:
        with (out/'results.csv').open('xb') as stream:
            stream.write(table(data))
    stats = summary(data)
    if not (args.full or args.archive):
        reasons = json.loads((out/'summary.json').read_bytes())['rejection_reasons']
    require(set(reasons)=={r['name'] for r in data if 'rejected' in r['statuses']}, 'Rejection list changed')
    stats.update(trials=total, timeouts=timeouts, rejected=rejected, rejection_reasons=reasons,
                 binary_sha256=binaries.pop(), sha256={f:digest((out/f).read_bytes()) for f in files})
    if args.archive:
        with (out/'summary.json').open('x') as stream:
            json.dump(stats, stream, indent=2)
            stream.write('\n')
    require((out/'results.csv').read_bytes()==table(data) and
            json.loads((out/'summary.json').read_bytes())==stats, 'Changed measurements')
    print(total, 'attempts,', timeouts, 'timeouts,', rejected, 'rejected')
    for k,v in stats['stages'].items():
        print(k, v)


if __name__ == '__main__':
    main()
