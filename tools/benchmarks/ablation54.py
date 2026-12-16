"""Retrospective binary packing components on the six open v53 knapsacks.

Use external53 --download first for collection or --replay. The offline
--check mode reads only pinned archives. No model in the v54 test is used.
"""
import argparse
from fractions import Fraction as F
import gzip
from pathlib import Path
from statistics import mean, median
import sys
from time import monotonic

from . import external53 as old, fresh39
from .peers import ROOT, decode, digest, encode, require
from .starts42 import count_runs

sys.path.insert(0, str(ROOT/'tools/rsi'))
from advance import check, core54, coreprimal54, scan54
from milp import dual

PUBLIC = ROOT/'docs/rsi-v54'
JOURNAL = 'ablation-trials.jsonl.gz'
ARCHIVE = '231b5b38a704f0d24ed3d23d75307c9be18daf9fa5e8ef551bbd9758839b047d'
STAGES = ('root', 'primal', 'scan', 'combined')
GUARD = 20


def models(cache):
    archive = (old.PUBLIC/old.JOURNAL).read_bytes()
    require(digest(archive) == old.ARCHIVE, 'Changed v53 evidence')
    panel, samples, _, _ = old.audit(archive)
    originals = old.inputs(cache) if cache is not None else {}
    records = [t for t in map(decode, gzip.decompress(archive).splitlines()[1:]) if t['engine']=='v53']
    for meta in panel:
        if meta['group'] != 'mknap':
            continue
        name = meta['name']
        raw = originals.get(name)
        previous = old.base.assess(samples[name,'v53'])
        require(previous['point'] and previous['bounded'] and not previous['optimal'], 'Unexpected v53 status')
        prior = [t for t in records if t['name']==name]
        if raw is not None:
            for t in prior:
                result = t['result']
                old.base.replay(raw, t['proof'], result['status'], result['objective'], result['bound'])
        # An actual archived point attains this worst repeat cost.
        point = next(t['proof']['evidence']['point'] for t in prior if F(t['result']['objective'])==previous['upper'])
        yield meta, raw, point, -int(previous['upper']), -int(previous['lower'])


def collect(cases):
    import highspy
    import numpy
    for index, (meta, raw, previous, _, _) in enumerate(cases):
        p = check.read(raw)
        require(core54.eligible(p) and p['offset']==0, 'Ineligible input')
        records = {}
        # Alternate the two scan orders to avoid always running one first.
        order = STAGES if index%2 == 0 else STAGES[:2]+('combined','scan')
        for stage in order:
            stats = {}
            with count_runs() as work:
                start = monotonic()
                if stage in ('root','primal'):
                    lp = dual.solve_lp(p, start+GUARD)
                    prices = [F(min(10**15, max(0,round(-v*core54.SCALE))),core54.SCALE)
                              for v in lp.getSolution().row_dual]
                    point = previous
                    if stage=='primal':
                        x = coreprimal54.propose(p, start+GUARD, prices, stats)
                        point = list(map(str,x))
                    proof = dict(point=point, prices=[str(-v) for v in prices])
                else:
                    proof = scan54.propose(p, start+GUARD, stats, use_primal=stage=='combined')
                elapsed = round(monotonic()-start,6)
            require(len(work)==1, 'Expected exactly one LP solve')
            bundle = dict(format=check.SCHEMA, sha256=meta['sha256'], evidence=check.wire(proof))
            start = monotonic()
            result = check.replay(raw,bundle)
            replay = round(monotonic()-start,6)
            records[stage] = dict(seconds=elapsed, replay_seconds=replay, calls=len(work), stats=stats,
                                  profit=-int(result['objective']), bound=-int(result['global_bound']), proof=bundle)
        print(meta['name'],[(k,records[k]['profit'],records[k]['bound']) for k in STAGES], flush=True)
        yield encode(dict(name=meta['name'], highspy=highspy.Highs().version(), numpy=numpy.__version__,
                          records=records))+b'\n'


def audit(t, meta, raw, previous, profit, bound):
    require(t['name']==meta['name'] and set(t['records'])==set(STAGES), 'Wrong input or missing stage')
    row = dict(name=t['name'], sha256=meta['sha256'], reference=-int(meta['reference']),
               v53_profit=profit, v53_bound=bound)
    records = t['records']
    for stage in STAGES:
        rec = records[stage]
        stats, bundle = rec['stats'], rec['proof']
        require(bundle['sha256']==row['sha256'] and bundle['format']==check.SCHEMA and
                0 < rec['seconds'] < GUARD-0.1 and 0 < rec['replay_seconds'] and rec['calls']==1,
                'Changed identity, work or interruption')
        proof = bundle['evidence']
        if raw is not None:
            result = check.replay(raw,bundle)
            require(result['accepted'] and result['objective']==str(-rec['profit'])
                    and result['global_bound']==str(-rec['bound']), 'Endpoint does not replay')
        if stage == 'root':
            require(proof['point']==previous and rec['profit']==profit, 'Wrong archived point')
            root_prices = proof['prices']
        elif stage == 'primal':
            require(proof['prices']==root_prices and rec['bound']==row['root_bound'], 'Different root bound')
        else:
            cert = proof['cuts']
            require(cert['kind']=='binary_core' and
                    [str(F(-int(v),core54.SCALE)) for v in cert['weights']]==root_prices,
                    'Different search prices')
            require(stats['start_profit']==(0 if stage=='scan' else row['primal_profit'])
                    and stats['root_profit_bound']==row['root_bound'] and stats['profit']==rec['profit']
                    and stats['profit_bound']==rec['bound']==int(cert['target'])-1
                    and stats['stopped']==('optimal' if rec['profit']==rec['bound'] else 'partial')
                    and 0 <= stats['visits'] <= core54.MAX_VISITS, 'Invalid scan accounting')
            row[stage+'_visits'] = stats['visits']
        require(0 <= rec['profit'] <= rec['bound'] <= records['root']['bound'], 'Invalid endpoints')
        for key in ('profit','bound','seconds','replay_seconds'):
            row[stage+'_'+key] = rec[key]
    require(max(row['reference'], *(row[k+'_profit'] for k in ('v53', *STAGES))) <=
            min(row[k+'_bound'] for k in ('v53', *STAGES)), 'Conflicting plans and bounds')
    return row


def summary(rows, key):
    gaps = [F(100*(r[key+'_bound']-r[key+'_profit']),max(1,r[key+'_profit'])) for r in rows]
    return dict(plans=len(rows), optimal=gaps.count(0), tight=sum(g <= 1 for g in gaps),
                mean_gap_pct=old.base.pct(mean(gaps)), median_gap_pct=old.base.pct(median(gaps)),
                matches_reference=sum(r[key+'_profit']==r['reference'] for r in rows),
                visits=sum(r.get(key+'_visits',0) for r in rows),
                seconds=round(sum(r[key+'_seconds'] for r in rows),6) if key!='v53' else None,
                replay_seconds=round(sum(r[key+'_replay_seconds'] for r in rows),6) if key!='v53' else None)


def report(blob, cache=None):
    lines = gzip.decompress(blob).splitlines()
    require(len(lines)==6, 'Missing trial')
    rows = [audit(decode(line), *args) for line,args in zip(lines,models(cache),strict=True)]
    table = fresh39.csv_bytes(rows)
    metrics = {k:summary(rows,k) for k in ('v53', *STAGES)}
    info = dict(diagnostic_only=True, models=len(rows), trials=len(rows)*len(STAGES), methods=metrics, rows=rows,
                sources={Path(m.__file__).name:digest(Path(m.__file__).read_bytes())
                         for m in (core54,coreprimal54,scan54)},
                sha256={JOURNAL:digest(blob),'ablation.csv':digest(table),'v53':old.ARCHIVE},
                note='Positive profits, upper bounds. Root pairs rounded LP prices with the archived v53 plan. '
                     'Primal uses those prices with a two-block proposal. Scan starts at zero. Combined runs both. '
                     'One in-process trial per component including one LP, with timing totals in seconds. '
                     'Replay timing includes MPS parsing. Archived v53 uses the weakest of two runs per endpoint. '
                     'The reference is a feasible value. No admission decision uses these models.')
    return {'ablation.csv':table, 'ablation.json':old.prior.formatted(info)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--check', action='store_true')
    group.add_argument('--replay', action='store_true')
    group.add_argument('--collect', type=Path)
    parser.add_argument('--cache', type=Path, default=old.CACHE)
    args = parser.parse_args()
    if args.collect:
        blob = gzip.compress(b''.join(collect(models(args.cache))),mtime=0)
        files = {JOURNAL:blob, **report(blob,args.cache)}
        args.collect.mkdir(exist_ok=True,parents=True)
        for name,data in files.items():
            with (args.collect/name).open('xb') as f:
                f.write(data)
    else:
        blob = (PUBLIC/JOURNAL).read_bytes()
        require(digest(blob)==ARCHIVE, 'Changed binary packing archive')
        for name,data in report(blob,None if args.check else args.cache).items():
            require((PUBLIC/name).read_bytes()==data,'Changed '+name)
    print('Checked 24 binary packing component trials on six v53 development cases.')


if __name__ == '__main__':
    main()
