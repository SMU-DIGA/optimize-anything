"""One paired CLI smoke test on each v42-eligible historical MIPLIB input.

--check verifies the frozen archive and rebuilds the CSV and summary offline.
--replay additionally screens the original 97 inputs and replays every endpoint
on cached MPS bytes. Neither option launches a new search.
"""
import argparse
from collections import Counter
from fractions import Fraction as F
import gzip
import json
from statistics import median

from . import gap_witnesses, public42 as study, transfer42
from .peers import decode, digest, encode, require, table

PUBLIC = study.PUBLIC
JOURNAL = 'cli-trials.jsonl.gz'
FROZEN = '0af499ccf89ceaf661efa53c0cdaef1642bf73b3985dab4008ae2354c718c841'
SCREEN = '2d7b8eb78cf25989f602007c27e779e9903c89a507bf66a83a0d5335ef5d8b5b'
ENGINES = ('v41', 'v42')


def selection(exact):
    require(digest((PUBLIC/'public.csv').read_bytes()) == SCREEN, 'Changed eligibility table')
    rows = []
    for m, saved in zip(study.models(), table(PUBLIC/'public.csv'), strict=True):
        require(all(m[k] == saved[k] for k in ('panel', 'name', 'sha256')), 'Changed model')
        raw = None
        if exact:
            status, raw, _ = study.screen(m)
            require(status == saved['screen'], 'Changed eligibility')
        if saved['screen'] == 'eligible':
            rows.append((m, raw))
    require(len(rows) == 20, 'Wrong selection size')
    return sorted(rows, key=lambda pair: pair[0]['sha256'])


def endpoint(m, data, proof, seconds, raw):
    require(type(proof) is dict and set(proof) == {'format', 'sha256', 'evidence'}
            and proof['format'] == study.check.SCHEMA and proof['sha256'] == m['sha256'],
            'Wrong certificate or model')
    result = dict(status=data['status'], objective=data['objective'], bound=data['bound'],
                  elapsed_s=seconds, reason=None)
    gap_witnesses.validate(dict(family='mip'), result, proof)
    if raw is not None:
        checked = study.check.replay(raw, proof)
        require(checked['accepted'] and checked['claim'] == data['status']
                and checked['objective'] == data['objective']
                and checked['global_bound'] == data['bound'], 'Exact endpoint mismatch')
    upper, lower = (None if data[k] is None else F(data[k]) for k in ('objective', 'bound'))
    if m['reference'] == 'opt':
        ref = F(m['value'])
        eps = max(1, abs(ref))/10**6
        require((lower is None or lower <= ref+eps) and (upper is None or upper >= ref-eps)
                and data['status'] != 'exact_infeasible', 'Reference conflict')
    gap = None if upper is None or lower is None else 100*(upper-lower)/max(1, abs(upper))
    return dict(status=data['status'], upper=upper, lower=lower, gap_pct=gap)


def paired(index, m, raw, records):
    row = dict(panel=m['panel'], name=m['name'], sha256=m['sha256'])
    endpoints = {}
    # Adjacent launches for each case. Alternate which binary starts first.
    for engine, trial in zip(ENGINES[::1 if index % 2 == 0 else -1], records, strict=True):
        keys = {'engine', 'binary_sha256', 'name', 'sha256', 'proof', 'status', 'objective', 'bound', 'elapsed_s'}
        if engine == 'v42':
            keys.update(('stage40', 'stage42_s'))
        require(set(trial) == keys and trial['engine'] == engine
                and trial['binary_sha256'] == transfer42.BINARIES[engine]
                and trial['name'] == m['name'] and trial['sha256'] == m['sha256'], 'Wrong launch')
        seconds = trial['elapsed_s']
        row[engine+'_s'] = seconds
        proof = trial['proof']
        endpoints[engine] = endpoint(m, trial, proof, seconds, raw)
        if engine == 'v42':
            before, after = trial['stage40'], trial['stage42_s']
            require(set(before) == {'seconds', 'proof', 'status', 'objective', 'bound'}
                    and 0 < before['seconds'] <= seconds and
                    (before['proof'] == 'final' or after is not None)
                    and (after is None or before['seconds'] <= after <= seconds), 'Bad stage order')
            row.update(stage40_s=before['seconds'], stage42_s=after, entered=int(after is not None))
            prior = proof if before['proof'] == 'final' else before['proof']
            endpoints['stage40'] = endpoint(m, before, prior, before['seconds'], raw)
            require(prior['evidence'].get('point') == proof['evidence'].get('point'),
                    'New stage changed the plan')
    for engine in ('v41', 'stage40', 'v42'):
        row.update({engine+'_'+k: v for k, v in endpoints[engine].items()})
    for label, old in (('across', 'v41'), ('within', 'stage40')):
        for metric, direction in (('upper', 1), ('lower', -1)):
            a, b = endpoints[old][metric], endpoints['v42'][metric]
            require((a is None) == (b is None), 'Endpoint coverage changed')
            row[label+'_'+metric] = ('absent' if a is None else 'tie' if a == b
                                     else 'win' if direction*(b-a) < 0 else 'loss')
    require(row['within_upper'] in ('absent', 'tie') and row['within_lower'] != 'loss',
            'New stage regressed')
    return row


def report(blob, exact=False):
    data = gzip.decompress(blob)
    require(digest(data) == FROZEN, 'Changed CLI archive')
    records = list(map(decode, data.splitlines()))
    panel = selection(exact)
    require(len(records) == 2*len(panel), 'Incomplete runs')
    rows = [paired(i, m, raw, records[2*i:2*i+2]) for i, (m, raw) in enumerate(panel)]
    results = study.fresh39.csv_bytes(rows)
    stats = {}
    for e in ('v41', 'stage40', 'v42'):
        gaps = [r[e+'_gap_pct'] for r in rows if r[e+'_gap_pct'] is not None]
        stats[e] = dict(status=Counter(r[e+'_status'] for r in rows), gaps=len(gaps),
                        tight=sum(x <= 1 for x in gaps), median_gap_pct=round(float(median(gaps)), 6),
                        plans=sum(r[e+'_upper'] is not None for r in rows),
                        bounds=sum(r[e+'_lower'] is not None for r in rows),
                        median_ms=round(1000*median(r[e+'_s'] for r in rows), 3))
    for key in ('across_upper', 'across_lower', 'within_upper', 'within_lower'):
        stats[key] = Counter(r[key] for r in rows)
    info = dict(stats, version='v42', diagnostic_only=True, models=len(rows), trials=len(records),
                entered=sum(r['entered'] for r in rows), wall_seconds=10, queues=2,
                binaries={v: transfer42.BINARIES[v] for v in ENGINES},
                stronger=[r['name'] for r in rows if r['within_lower'] == 'win'],
                regressions=[r['name'] for r in rows if r['across_upper'] == 'loss'],
                sha256={JOURNAL: digest(blob), 'public.csv': SCREEN, 'cli.csv': digest(results)},
                method='All eligible public42 cases. One cold launch per case and binary, --rsi-trace '
                       'and default MPS search. Sorted by input digest, alternating binary order. '
                       'Startup and export included, separate replay excluded. Across compares v42 '
                       'with v41. Within compares v42 final with its own stage 40. Stage times are '
                       'cumulative worker seconds. Gap = 100*(U-L)/max(1,abs(U)) on paired endpoints. '
                       'Single observations cannot establish repeatability or explain timing effects.')
    return {'cli.csv': results, 'cli.json': (json.dumps(info, indent=2, sort_keys=True)+'\n').encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--replay', action='store_true')
    args = parser.parse_args()
    for name, data in report((PUBLIC/JOURNAL).read_bytes(), args.replay).items():
        require((PUBLIC/name).read_bytes() == data, 'Stale '+name)
    print('Verified 40 historical CLI runs and 20 intermediate endpoints')


if __name__ == '__main__':
    main()
