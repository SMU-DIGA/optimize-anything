"""Repeat the v43 package panel with --adaptive. Historical comparison only."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as F
import gzip
from pathlib import Path
from statistics import mean, median
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from . import package43 as old, fresh39
from .peers import ROOT, decode, digest, encode, require
from advance import check

PUBLIC = ROOT/'docs/rsi-v53'
JOURNAL = 'package-trials.jsonl.gz'
BINARY = 'fdc6bb500692dabfa04eaf9bd099b7e98eb27c98a9250f15a3fa7e5b98b05050'


def collect(binary):
    require(digest(binary.read_bytes()) == BINARY, 'Expected the frozen package')
    def run(args):
        panel, model, raw = args
        with TemporaryDirectory() as folder:
            path, proof = Path(folder)/'model.mps', Path(folder)/'cert.json'
            path.write_bytes(raw)
            start = monotonic()
            run = subprocess.run([binary, 'solve', path, '--adaptive', '--json', '--rsi-trace',
                                  '--output', proof], capture_output=True, timeout=33)
            seconds = round(monotonic()-start, 6)
            answer = decode(run.stdout)
            bundle = answer['bundle']
            require((run.returncode, answer['verification']['accepted']) ==
                    ((0, True) if bundle else (1, False)), 'Unexpected exit status')
            if bundle:
                require(bundle == decode(proof.read_bytes()), 'Export mismatch')
                endpoint = old.replay(raw, bundle)
                replay = decode(subprocess.check_output([binary, 'verify', proof, '--model', path,
                                                         '--json'], timeout=33))
                require(endpoint == [replay[k] for k in ('claim', 'objective', 'global_bound')], 'Bad replay')
            else:
                endpoint = ['no_claim', None, None]
            require(endpoint == [answer['result'].get(k) for k in ('status','objective','global_bound')],
                    'Mismatched endpoint')
            print(panel, model['name'], endpoint[0], seconds, flush=True)
            return encode(dict(panel=panel, name=model['name'], binary=BINARY, elapsed=seconds,
                               sha256=digest(raw), stats=answer['adaptive'], proof=bundle, endpoint=endpoint))
    with ThreadPoolExecutor(max_workers=2) as pool:
        return gzip.compress(b'\n'.join(pool.map(run, old.inputs(True)))+b'\n', mtime=0)


def change(a, b, sign):
    if a is None or b is None:
        return 'absent' if a == b else 'new' if b is not None else 'lost'
    return 'tie' if a == b else 'win' if sign*(b-a) > 0 else 'loss'


def report(blob, exact):
    previous = gzip.decompress((old.ext.PUBLIC/old.JOURNAL).read_bytes())
    require(digest(previous) == old.ARCHIVE, 'Different baseline')
    rows = []
    for line, baseline, (panel, meta, raw) in zip(gzip.decompress(blob).splitlines(), previous.splitlines(),
                                                 old.inputs(exact), strict=True):
        r, before = decode(line), decode(baseline)
        for t, sha in ((r,BINARY), (before,old.BINARY)):
            require((t['name'], t['sha256'], t['panel'], t['binary']) ==
                    (meta['name'], meta['sha256'], panel, sha), 'Wrong comparison')
        s = r['stats']
        require(0 < r['elapsed'] <= 33 and 0 <= s.get('lp_calls',0) <= 255 and
                (not s['early_exit'] or s['ran']), 'Invalid budget')
        row = dict(panel=panel, name=r['name'], ran=int(s['ran']), early=int(s['early_exit']),
                   seconds=r['elapsed'], calls=s.get('lp_calls',0))
        for version, bundle, endpoint in [('v43', before['proof'], before['endpoints'][1]),
                                          ('v53', r['proof'], r['endpoint'])]:
            if not bundle:
                require(endpoint == ['no_claim',None,None], 'Missing certificate')
            else:
                require(bundle['sha256'] == meta['sha256'] and bundle['format'] == check.SCHEMA, 'Bad proof')
                if raw is not None:
                    require(old.replay(raw,bundle) == endpoint, 'Rejected proof')
            u,b = (F(x) if x is not None else None for x in endpoint[1:])
            gap = None if u is None or b is None else 100*(u-b)/max(1,abs(u))
            require(gap is None or gap >= 0, 'Inverted bound')
            row.update({version+'_'+k:v for k,v in dict(claim=endpoint[0], cost=u, bound=b, gap=gap).items()})
        for key, sign in [('cost',-1),('bound',1),('gap',-1)]:
            row[key] = change(row['v43_'+key],row['v53_'+key],sign)
        rows.append(row)
    table = fresh39.csv_bytes(rows)
    groups = {}
    for panel in old.PANELS:
        part = [r for r in rows if r['panel'] == panel]
        stats = dict(models=len(part),ran=sum(r['ran'] for r in part),early=sum(r['early'] for r in part),
                     past_10s=[r['name'] for r in part if r['seconds']>10],
                     median_s=median(r['seconds'] for r in part))
        for key in ('cost','bound','gap'):
            stats[key] = Counter(r[key] for r in part)
        for version in ('v43','v53'):
            gaps = [r[version+'_gap'] for r in part if r[version+'_gap'] is not None]
            stats[version] = dict(paired=len(gaps),optimal=gaps.count(0),tight=sum(g<=1 for g in gaps),
                                  median_gap_pct=round(float(median(gaps)),6))
        shared = [r for r in part if r['v43_gap'] is not None and r['v53_gap'] is not None]
        stats['shared'] = dict(n=len(shared))
        for version in ('v43','v53'):
            gaps = [r[version+'_gap'] for r in shared]
            stats['shared'][version] = dict(mean_gap_pct=round(float(mean(gaps)),6),
                                            median_gap_pct=round(float(median(gaps)),6))
        groups[panel] = stats
    info = dict(by_panel=groups, diagnostic_only=True, binary=BINARY, queues=2, timeout_s=33,
                note='One --adaptive --rsi-trace run per model vs archived v43 default, separate sessions. '
                     'All runs retained including those beyond 10s. Timing excludes separate replay.',
                sha256={JOURNAL:digest(blob),'package.csv':digest(table),'baseline_decompressed':old.ARCHIVE})
    return {'package.csv':table, 'package.json':old.ext.prior.formatted(info)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--collect', type=Path, metavar='BINARY')
    group.add_argument('--replay', action='store_true')
    group.add_argument('--check', action='store_true')
    parser.add_argument('--output', type=Path, default=PUBLIC)
    args = parser.parse_args()
    if args.collect:
        blob = collect(args.collect.resolve())
        files = {JOURNAL:blob, **report(blob, True)}
        args.output.mkdir(exist_ok=True, parents=True)
        for name, data in files.items():
            with (args.output/name).open('xb') as stream:
                stream.write(data)
    else:
        blob = (PUBLIC/JOURNAL).read_bytes()
        require(digest(blob) == '7f491646c1d11379e89f8f08554e90ddf18055dabd75e8a6ca5c6285501da868',
                'Wrong package trials')
        for name, data in report(blob, args.replay).items():
            require((PUBLIC/name).read_bytes()==data, 'Changed '+name)
    print('Verified historical v43 vs adaptive package comparison.')


if __name__ == '__main__':
    main()
