"""Same branching heuristic, different equality filters. Not CLI timings or a holdout."""
import argparse
from collections import defaultdict
import gzip
from pathlib import Path
from time import monotonic
import sys

from . import fresh39, fresh39_reserve, transfer40
from .peers import ROOT, decode, digest, encode, require, table

sys.path.insert(0, str(ROOT / 'tools/rsi'))
from advance import check, search40, support40

PUBLIC = ROOT / 'docs/rsi-v40'
LEVELS = ('off', 'interval', 'gcd', 'full')
LIMIT = 128
WITNESSES = 'ablation-trials.jsonl.gz'


def panel():
    data, samples, _ = fresh39_reserve.archive()
    other = fresh39_reserve.outcomes(data, samples)
    hard = [r for r in table(ROOT / 'docs/rsi-v39/results.csv')
            if other[r['name']]['point'] and r['v39_point'] == '0']
    require(len(hard) == 9, 'Changed pilot panel')
    for r in hard:
        yield 'pilot', r, None
    transfer40.frozen()
    for r, raw, _ in transfer40.generate():
        yield 'synthetic', r, raw


def order():
    for group, model, raw in panel():
        for level in LEVELS:
            yield dict(panel=group, name=model['name'], sha256=model['sha256'], level=level), raw


def collect():
    records = []
    for key, raw in order():
        if raw is None:
            raw = fresh39.original(fresh39.CACHE, key)
        p, stats = check.read(raw), {}
        # The wall guard protects the host. A binding limit invalidates this
        # work-normalized experiment instead of awarding an early exit.
        end = monotonic() + 60
        point = search40.first(p, end, level=key['level'], stats=stats, max_lp=LIMIT)
        require(monotonic() < end, 'Wall guard interrupted LP budget')
        proof = None
        if point is not None:
            proof = dict(format=check.SCHEMA, sha256=key['sha256'],
                         evidence=dict(point=list(map(str, point)), prices=None))
            check.replay(raw, proof)
        records.append(encode(dict(key, stats=stats, proof=proof)) + b'\n')
    return gzip.compress(b''.join(records), mtime=0)


def report(archive, replay=False):
    records = []
    totals = defaultdict(dict)
    for line, (key, raw) in zip(gzip.decompress(archive).splitlines(), order(), strict=True):
        row = decode(line)
        proof, stats = row['proof'], row['stats']
        require(encode(dict(key, proof=proof, stats=stats)) == line, 'Changed ablation schedule')
        require(set(stats) == {'scans', 'implied', 'conflicts', 'solves'}
                and all(type(v) is int and v >= 0 for v in stats.values())
                and stats['solves'] <= LIMIT, 'Invalid work counters')
        if key['level'] == 'off':
            require(not any(stats[k] for k in ('scans', 'implied', 'conflicts')), 'Control propagated')
        if proof is not None:
            require(proof['sha256'] == key['sha256'] and proof['format'] == check.SCHEMA
                    and proof['evidence']['point'] is not None and stats['solves'] > 0, 'Invalid proposal')
            if replay:
                report = check.replay(raw if raw is not None else fresh39.original(fresh39.CACHE, key), proof)
                require(report['accepted'] and report['claim'] == 'exact_feasible', 'Failed ablation replay')
        records.append(dict(key, point=int(proof is not None), **stats))
        counts = totals[key['panel']].setdefault(key['level'], dict(models=0, point=0, scans=0,
                                                                   implied=0, conflicts=0, solves=0))
        for k in counts:
            counts[k] += 1 if k == 'models' else records[-1][k]
    import json
    out = dict(max_lp_calls=LIMIT, comparisons=totals, archive_sha256=digest(archive),
               source={Path(m.__file__).name: digest(Path(m.__file__).read_bytes()) for m in
                       (search40, support40, sys.modules[__name__])},
               scope='One standalone first-point dive per case and level, fixed LP-call cap. '
                     'Same priority and seed. No CLI portfolio, wall-time ranking or reference objective.')
    return {'ablation.csv': fresh39.csv_bytes(records),
            'ablation.json': (json.dumps(out, sort_keys=True, indent=2) + '\n').encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--collect', type=Path)
    group.add_argument('--check', action='store_true')
    group.add_argument('--replay', action='store_true')
    args = parser.parse_args()
    if args.collect:
        blob = collect()
        results = report(blob, replay=True)
        args.collect.mkdir(parents=True, exist_ok=False)
        for name, data in {WITNESSES: blob, **results}.items():
            (args.collect / name).write_bytes(data)
    else:
        for name, data in report((PUBLIC / WITNESSES).read_bytes(), args.replay).items():
            require((PUBLIC / name).read_bytes() == data, 'Stale ' + name)
    print('Equality-filter comparison verified')


if __name__ == '__main__':
    main()
