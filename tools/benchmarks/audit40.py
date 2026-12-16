"""Check v40 regressions against the two archived v39 panels.

python3 -S -m tools.benchmarks.audit40 --check     # published data only
python3 -S -m tools.benchmarks.audit40 --replay    # all original inputs and witnesses
python3 -S -m tools.benchmarks.audit40 --publish   # local collector output plus replay

Raw MPS files for --replay live under artifacts/v39/blind and artifacts/gap/holdout.
No mode runs the solver. These are previously seen models, not the transfer test.
"""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
import json
from pathlib import Path
from statistics import median
import sys

from . import challenge39, fresh39, fresh39_conflict, gap_witnesses, regression40 as collector
from .peers import ROOT, decode, digest, encode, require

PUBLIC = collector.PUBLIC
CACHE = ROOT/'artifacts/v40'
SUMMARY, TABLE, JOURNAL = 'regression.json', 'regression.csv', 'regression.jsonl.gz'
# The uncompressed canonical bytes are independent of the local gzip implementation.
RAW_SHA = '9c78f0ce7d5749fec551cb852f7375e5c199b56c84c364c46aa3957882ae2b7d'
COLLECTOR_SHA = 'dff716fda83dc025e7e2bacafc43e078e3d1693c3fa0e2ed311b2f13a63277f9'
PREVIOUS = {'prior42': 'a0be2c1c30ed19a9b60bf19895aa6334f9d0135062bc851068b13bd117f2eb4d',
            'dev55': 'c4519e01181d95e6a6f64871a90db026d25cdeddf35e890c620d5a6b7754016c'}
FLAGS = ('point', 'quality', 'dual', 'tight', 'bounded', 'optimal', 'infeasible', 'closed', 'rejected')
FIELDS = ('status', 'reason', 'median_ms', 'points', 'upper', 'lower', 'wall_limits', *FLAGS)


def plan(panel):
    require(digest(Path(collector.__file__).read_bytes()) == COLLECTOR_SHA, 'Changed collector')
    filename = collector.PANELS[panel][0]
    require(digest((collector.PREV/filename).read_bytes()) == PREVIOUS[panel], 'Changed v39 data')
    models = collector.models(panel)
    tasks = list(fresh39.schedule(models))
    spec = dict(binary=collector.BINARY, collector=COLLECTOR_SHA, schedule=digest(encode(tasks)))
    return models, tasks, spec


def collect():
    lines = []
    for panel in PREVIOUS:
        folder = CACHE/panel
        _, tasks, spec = plan(panel)
        require((folder/'run.json').read_bytes() == encode(spec), 'Changed measurement metadata')
        paths = [folder/f'{i:03}.gz' for i in range(len(tasks))]
        require(set(folder.glob('*.gz')) == set(paths), 'Incomplete or unexpected measurements')
        for path in paths:
            trial = decode(gzip.decompress(path.read_bytes()))
            key = None if trial['proof'] is None else digest(encode(trial['proof']))
            lines.append(encode(dict(trial, panel=panel, proof_sha256=key)) + b'\n')
    return gzip.compress(b''.join(lines), mtime=0)


def check_trial(line, panel, task, replay):
    row = decode(line)
    proof, result, key = row['proof'], row['result'], row['proof_sha256']
    expected = dict(task, panel=panel, binary=collector.BINARY, result=result, proof=proof, proof_sha256=key)
    require(line == encode(expected) + b'\n', 'Changed trial, binary or schedule')
    gap_witnesses.validate(dict(family='mip'), result, proof)
    if proof is None:
        require(key is None, 'Missing proof')
    else:
        require(type(proof) is dict and set(proof) == {'format', 'evidence', 'sha256'}
                and proof['format'] == 'oa-mps-1' and proof['sha256'] == task['sha256']
                and digest(encode(proof)) == key, 'Wrong witness or model digest')
    if replay:
        from advance import check
        raw = fresh39.original(collector.PANELS[panel][1], task)
        if task['sha256'] == fresh39_conflict.DIGEST and task['repeat'] == 0:
            require(fresh39_conflict.verify(raw), 'Missing independent conflict proof')
        if proof is not None:
            verified = check.replay(raw, proof)
            require(verified['accepted'] and
                    (verified['claim'], verified['objective'], verified['global_bound']) ==
                    (result['status'], result['objective'], result['bound']), 'CLI replay mismatch')
        elif result['reason']:
            try:
                check.read(raw)
            except ValueError as exc:
                require(gap_witnesses.rejection(str(exc)) == result['reason'], 'Wrong rejection')
            else:
                raise ValueError('Unexpectedly rejected model')
    return result, key


def assess(model, runs):
    ref = Fraction(model['value']) if model['reference'] == 'opt' else None
    conflict = model['sha256'] == fresh39_conflict.DIGEST
    require((model['reference_conflict'] == 'True') == conflict, 'Changed reference conflict')
    if not conflict:
        return challenge39.assess(runs, ref)
    # Match the v39 diagnostic convention. Only the independently verified
    # decimal contradiction is neutralized. Keep the original status strings.
    require(model['name'] == 'neos-1223462' and ref is not None
            and all(r['objective'] is None for r in runs)
            and any(r['status'] == 'exact_infeasible' for r in runs), 'Unexpected conflict')
    safe = [dict(r, status='reference_conflict') if r['status'] == 'exact_infeasible' else r
            for r in runs]
    return dict(challenge39.assess(safe, ref), status='|'.join(r['status'] for r in runs))


def score(panel, models, samples):
    output = []
    for m in models:
        trial = assess(m, samples[m['name']])
        row = dict(panel=panel, **{k: m[k] for k in ('name', 'sha256', 'group', 'reference',
                                                   'value', 'reference_conflict')})
        for field in FIELDS:
            row['v39_'+field] = m['v39_'+field]
            row['v40_'+field] = (str(int(trial[field])) if field in FLAGS else
                                 '' if trial[field] is None else str(trial[field]))
        row['v39_cost'] = ''
        if row['reference'] == 'opt':
            a = trial['upper']
            b = Fraction(row['v39_upper']) if row['v39_upper'] else None
            if a is None or b is None:
                row['v39_cost'] = 'neither' if a is b else 'peer_only' if a is None else 'oa_only'
            else:
                row['v39_cost'] = 'win' if a < b else 'loss' if a > b else 'tie'
        output.append(row)
    return output


def summarize(rows):
    known = [r for r in rows if r['reference'] == 'opt']
    result = dict(models=len(rows), known=len(known), trials=len(rows)*3,
                  reference_conflicts=[r['name'] for r in rows if r['reference_conflict'] == 'True'])
    for engine in ('v39', 'v40'):
        counts = {k: sum(int(r[engine+'_'+k]) for r in rows) for k in (*FLAGS, 'wall_limits')}
        counts['partial'] = sum(0 < int(r[engine+'_points']) < 3 for r in known)
        counts['median_ms'] = round(median(float(r[engine+'_median_ms']) for r in rows), 3)
        result[engine] = counts
    outcomes = Counter(r['v39_cost'] for r in known)
    result['v39_cost'] = {k: outcomes[k] for k in challenge39.PAIRS}
    for metric in ('point', 'quality', 'closed', 'dual', 'tight'):
        a, b = ({r['name'] for r in rows if r[e+'_'+metric] == '1'} for e in ('v40', 'v39'))
        result['v39_'+metric] = dict(gained=sorted(a-b), lost=sorted(b-a), shared=len(a & b))
    return result


def report(blob, replay=False):
    raw = gzip.decompress(blob)
    lines = raw.splitlines(keepends=True)
    require(len(lines) == 291, 'Incomplete regression journal')
    if replay:
        sys.path.insert(0, str(ROOT/'tools/rsi'))
    meta = dict(version='v40', trials=len(lines), models=97, repeats=3, queues=3, threads=1,
                wall_seconds=10, runs={}, previous_sha256=PREVIOUS,
                method='Historical v39 and new v40 runs. All three attempts must qualify. Compare '
                       'worst shared objectives exactly. A missing endpoint scores no success. '
                       'The 1% target uses published optima, normalized by max(1, absolute reference). '
                       'Exclude the disputed infeasibility from conclusion counts only. '
                       'Sessions differ, so median times are descriptive.')
    claims, output = {}, []
    count = index = 0
    for panel in PREVIOUS:
        models, tasks, spec = plan(panel)
        meta['runs'][panel] = spec
        samples = defaultdict(list)
        for item in tasks:
            result, key = check_trial(lines[index], panel, item, replay)
            index += 1
            samples[item['name']].append(result)
            if key is not None:
                count += 1
                claim = (result['status'], result['objective'], result['bound'])
                require(claims.setdefault(key, claim) == claim, 'Inconsistent reused proof')
        rows = score(panel, models, samples)
        meta[panel] = summarize(rows)
        output.extend(rows)
    require(index == len(lines) and digest(raw) == RAW_SHA, 'Changed regression journal')
    table = fresh39.csv_bytes(output)
    meta.update(cli_certificates=count, proofs=len(claims),
                sha256={TABLE: digest(table), JOURNAL: digest(blob)})
    return {TABLE: table, SUMMARY: (json.dumps(meta, sort_keys=True, indent=2)+'\n').encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for option in ('publish', 'check', 'replay'):
        mode.add_argument('--'+option, action='store_true')
    args = parser.parse_args()
    if args.publish:
        blob = collect()
        files = report(blob, replay=True)
        files[JOURNAL] = blob
        for name, data in files.items():
            path = PUBLIC/name
            require(not path.exists() or path.read_bytes() == data, 'Refusing to replace '+name)
        for name, data in files.items():
            (PUBLIC/name).write_bytes(data)
    else:
        for name, data in report((PUBLIC/JOURNAL).read_bytes(), args.replay).items():
            require((PUBLIC/name).read_bytes() == data, 'Stale '+name)
    print('Verified 291 v40 regression trials on 97 previously seen models.')


if __name__ == '__main__':
    main()
