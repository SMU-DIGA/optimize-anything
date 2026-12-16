"""Recheck both earlier OR-Library panels. Historical data, no acceptance decision."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as F
import gzip
import sys
from pathlib import Path

from . import external54 as trial
from .peers import ROOT, decode, digest, encode, require

sys.path.insert(0, str(ROOT/'tools/rsi'))
from advance import check

PANELS = {'v43':trial.prev.old, 'v53':trial.prev}
JOURNAL = 'regression-trials.jsonl.gz'


def models(replay):
    for label, module in PANELS.items():
        data = module.inputs(module.CACHE) if replay else {}
        for m in module.frozen()['models']:
            yield label, m, data.get(m['name'])


def collect(binary):
    require(digest(binary.read_bytes()) == trial.CANDIDATE, 'Different packaged CLI')
    cases = list(models(True))
    def solve(item):
        panel, m, raw = item
        # external53 dispatches --adaptive and verifies each exported file.
        run = trial.prev.attempt('v53',binary.resolve(),raw)
        return encode(dict(run,engine='v54',panel=panel,name=m['name'],sha256=digest(raw)))
    with ThreadPoolExecutor(2) as pool:
        return gzip.compress(b'\n'.join(pool.map(solve,cases))+b'\n',mtime=0)


def report(blob, replay):
    rows = []
    for line, (panel,m,raw) in zip(gzip.decompress(blob).splitlines(),models(replay),strict=True):
        t = decode(line)
        require((t['engine'],t['panel'],t['name'],t['sha256']) ==
                ('v54',panel,m['name'],m['sha256']), 'Wrong task')
        b, r = t['proof'],t['result']
        if b:
            require(b['sha256']==m['sha256'] and b['format']==check.SCHEMA, 'Wrong evidence')
            if raw is not None:
                verified = check.replay(raw,b)
                require(verified['accepted'] and
                        [verified[k] for k in ('claim','objective','global_bound')] ==
                        [r[k] for k in ('status','objective','bound')], 'Replay mismatch')
        else:
            require(r['status'] in ('no_claim','wall_limit','rejected'), 'Missing evidence')
        optimal = r['status']=='exact_integer_optimal'
        if optimal:
            require(r['objective']==r['bound'] and F(r['objective'])<=F(m['reference']), 'Conflicting optimum')
        rows.append(dict(panel=panel,name=t['name'],claim=r['status'],objective=r['objective'],bound=r['bound'],
                         reference=m['reference'],seconds=r['elapsed_s'],optimal=int(optimal),
                         core=int(bool(b and b['evidence'].get('cuts',{}).get('kind')=='binary_core'))))
    table = trial.fresh39.csv_bytes(rows)
    stats = {k:dict(n=sum(r['panel']==k for r in rows),
                    optimal=sum(r['optimal'] for r in rows if r['panel']==k),
                    core=sum(r['core'] for r in rows if r['panel']==k)) for k in PANELS}
    info = dict(diagnostic_only=True, repeats=1, queues=2, wall_limit=10, options=['--adaptive'],
                binary=trial.CANDIDATE, panels=stats, trials=len(rows),
                sha256={JOURNAL:digest(blob),'regression.csv':digest(table)})
    return {'regression.csv':table,'regression.json':trial.prior.formatted(info)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--check',action='store_true')
    group.add_argument('--replay',action='store_true')
    group.add_argument('--collect',type=Path)
    parser.add_argument('--output',type=Path,default=trial.PUBLIC)
    args = parser.parse_args()
    if args.collect:
        blob = collect(args.collect)
        files = {JOURNAL:blob,**report(blob,True)}
        args.output.mkdir(parents=True,exist_ok=True)
        for name,data in files.items():
            with (args.output/name).open('xb') as f:
                f.write(data)
    else:
        blob = (trial.PUBLIC/JOURNAL).read_bytes()
        require(digest(blob)=='583f8afec739d894724027d0a860ecada7b7d7b22d400b56965621a1a04784c7',
                'Changed regression archive')
        for name,data in report(blob,args.replay).items():
            require((trial.PUBLIC/name).read_bytes()==data, 'Changed '+name)
    print('Verified 41 historical OR-Library package trials.')
