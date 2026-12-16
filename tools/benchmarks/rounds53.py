"""Cumulative search ablation on 16 known cases and 8 cold diagnostics.

The command times search, excluding external verification. --check validates
accounting offline and replays generated models. --replay also needs the
OR-Library cache populated by tools.benchmarks.external43 --download.
"""
import argparse
from fractions import Fraction as F
import gzip
from itertools import combinations
from pathlib import Path
import sys
from time import monotonic

from . import depth43 as old, fresh39
from .peers import ROOT, digest, encode, decode, require
from advance import check, search43, tree43, adaptive53, price46, repair47, parity51

PUBLIC = ROOT/'docs/rsi-v53'
JOURNAL = 'rounds-trials.jsonl.gz'
LEVELS = range(43,54)
COUNTS = ('lp_calls','nodes','cuts','probes','repaired','dives','dive_found','conflicts',
          'repriced','cycles','parity','rays')


def graph(kind, n, copies):
    """Vertex covers on odd cycles or edge covers on odd cliques."""
    rows, columns, rhs, bounds = [], [], [], []
    for block in range(copies):
        edges = ([(j,(j+1)%n) for j in range(n)] if kind == 'cycle'
                 else list(combinations(range(n),2)))
        for j in range(n):
            rows.append(f' G R{n*block+j}')
            rhs.append(f' B R{n*block+j} 1')
        for i,(u,v) in enumerate(edges):
            x = f'X{block}_{i}'
            columns.extend([f' {x} OBJ 1 R{n*block+u} 1', f' {x} R{n*block+v} 1'])
            bounds.append(f' BV B {x}')
    return '\n'.join(['NAME COVER','ROWS',' N OBJ',*rows,'COLUMNS',*columns,
                      'RHS',*rhs,'BOUNDS',*bounds,'ENDATA','']).encode()


def cases(cache):
    yield from old.cases(cache)
    for group in ('cycle','clique'):
        for n, copies in [(5,4), (5,8), (7,5), (9,5)]:
            raw = graph(group,n,copies)
            name = f'{group}-{n}x{copies}'
            yield dict(name=name, group=group, sha256=digest(raw)), raw, None, [], copies*((n+1)//2), None


def collect(models):
    for meta, raw, fixed, initial, _, _ in models:
        for level in LEVELS:
            p = check.read(raw)
            stats = {}
            with old.count_runs() as work:
                start = monotonic()
                end = start+old.GUARD
                if level == 43:
                    y, cert = search43.search(p,fixed,end,stats,initial=initial,**old.STAGES['feedback'])
                else:
                    run = adaptive53.portfolio if level >= 52 else adaptive53.search
                    y, cert = run(p,fixed,end,stats,initial=initial,level=level)
                elapsed = round(monotonic()-start,6)
            require(len(work) == stats['lp_calls'], 'Unaccounted solver work')
            point = y if y is not None else fixed
            evidence = dict(point=None if point is None else list(map(str,point)), prices=None)
            if cert is not None:
                evidence['cuts'] = cert
            cost, bound = check.canonical(p,evidence)
            yield encode(dict(meta, level=level, stats=stats, seconds=elapsed, proof=evidence,
                              cost=None if cost is None else str(cost),
                              bound=None if bound is None else str(bound)))+b'\n'
        print(meta['name'],flush=True)


def row(t, meta, raw, fixed, reference, prior, level):
    require(all(t[k] == v for k,v in meta.items()) and t['level'] == level, 'Different task or order')
    s, proof = t['stats'], t['proof']
    require(s['ran'] and 0 < t['seconds'] < old.GUARD-0.2, 'Timeout or skipped')
    attempts = s['attempts'] if level >= 52 else [s]
    require(1 <= len(attempts) <= 2 and sum(a['lp_calls'] for a in attempts)==s['lp_calls'] and
            1 <= s['lp_calls'] <= 255, 'Invalid work')
    for a in attempts:
        require(1 <= a['nodes'] <= 255 and 0 <= a['depth'] <= 24 and
                a['stopped'] in ('complete','open','lp_limit','node_limit','proof_limit'), 'Invalid search')
        require(all(type(a.get(k,0)) in (int,bool) and a.get(k,0) >= 0 for k in COUNTS), 'Invalid count')
    if fixed is not None:
        require(proof['point'] == list(map(str,fixed)) and F(t['cost']) == reference, 'Changed fixed point')
    if raw is not None:
        bundle = dict(format=check.SCHEMA,sha256=meta['sha256'],evidence=proof)
        result = check.replay(raw,bundle)
        require(result['accepted'] and (result['objective'],result['global_bound'])==(t['cost'],t['bound']),
                'Invalid endpoint')
    offered = F(t['bound']) if t['bound'] is not None else None
    cost = F(t['cost']) if t['cost'] is not None else None
    lower = max((b for b in (prior,offered) if b is not None), default=None)
    require((lower is None or lower <= reference) and (cost is None or cost >= reference), 'Reference conflict')
    return dict(name=meta['name'], group=meta['group'], level=level, fixed=fixed is not None,
                cost=t['cost'], proposed=t['bound'], lower=None if lower is None else str(lower),
                closed=cost is not None and lower == cost, seconds=t['seconds'],
                restarts=len(attempts)-1, **{k:sum(a.get(k,0) for a in attempts) for k in COUNTS})


def summarize(rows):
    totals = {}
    for level in LEVELS:
        part = [r for r in rows if r['level']==level]
        totals[str(level)] = dict(n=len(part), plans=sum(r['cost'] is not None for r in part),
            closed=sum(r['closed'] for r in part), seconds=round(sum(r['seconds'] for r in part),6),
            **{k:sum(r[k] for r in part) for k in (*COUNTS,'restarts')})
    return totals


def report(models, blob):
    trials = gzip.decompress(blob).splitlines()
    require(len(trials)==len(models)*len(LEVELS), 'Missing trial')
    it = iter(trials)
    rows = [row(decode(next(it)),meta,raw,x,u,b,level)
            for meta,raw,x,_,u,b in models for level in LEVELS]
    table = fresh39.csv_bytes(rows)
    info = dict(diagnostic_only=True, levels=summarize(rows), rows=rows, trials=len(trials),
                known=summarize([r for r in rows if r['fixed']]),
                cold=summarize([r for r in rows if not r['fixed']]),
                sha256={JOURNAL:digest(blob),'rounds.csv':digest(table),'baseline':old.BASELINE},
                sources={Path(m.__file__).name:digest(Path(m.__file__).read_bytes())
                         for m in (sys.modules[__name__],search43,adaptive53,tree43,price46,repair47,parity51)},
                note='Search components only. Each trial gets up to 255 Highs.run calls. '
                'v43 limits nodes to 243 to reserve calls for cuts. v52 and v53 share calls across attempts. '
                'Reuse the published v42 plan, residual rows and best available bound on 16 known models. '
                'Eight constructed diagnostics start without a point or bound. Timings are single runs.')
    return {'rounds.csv':table, 'rounds.json':old.panel.prior.formatted(info)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--check', action='store_true')
    group.add_argument('--replay', action='store_true')
    group.add_argument('--collect', type=Path)
    args = parser.parse_args()
    models = list(cases(None if args.check else old.panel.CACHE))
    if args.collect:
        blob = gzip.compress(b''.join(collect(models)),mtime=0)
        files = {JOURNAL:blob, **report(models,blob)}
        args.collect.mkdir(exist_ok=True,parents=True)
        for name,data in files.items():
            with (args.collect/name).open('xb') as f:
                f.write(data)
    else:
        blob = (PUBLIC/JOURNAL).read_bytes()
        require(digest(blob) == '90f6ff6050ffec5b3c61652c209ce6ac7871c7f7f44e1a7410470a8ed03f9988',
                'Wrong round trials')
        for name,data in report(models,blob).items():
            require((PUBLIC/name).read_bytes()==data,'Changed '+name)
    print('Checked cumulative search ablation on 24 models.')


if __name__ == '__main__':
    main()
