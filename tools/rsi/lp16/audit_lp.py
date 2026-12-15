"""Combine archived v9 and freshly checked Netlib proofs without mixing their times."""
import argparse
from collections import Counter, defaultdict
import csv
from fractions import Fraction as F
import gzip
from io import StringIO
import json
from math import isfinite
from pathlib import Path
from statistics import median

from run_lp import (BENCH, CACHE, PUBLIC, catalog, decode, digest, encode, frozen, payload,
                    protocol, require, schedule)
from lp16.reader import read
from milp.verify import bound, decode as vector, objective
from v6.verify import verify as old_basis
from v9.check import verify as old_bounded

STAGES = ('v9','v15','v16')


def records(path):
    with gzip.open(path, 'rb') as stream:
        for line in stream:
            data = decode(line)
            require(encode(data)+b'\n' == line, 'Noncanonical entry')
            yield data


def archive(directory):
    proofs = {}
    for proof in records(directory/'proofs.jsonl.gz'):
        key = digest(encode(proof))
        require(key not in proofs, 'Repeated witness')
        proofs[key] = proof
    return proofs


def history(models, cache, full):
    proofs = archive(BENCH)
    groups = defaultdict(list)
    for r in records(BENCH/'trials.jsonl.gz'):
        if r['family'] != 'lp' or r['engine'] != 'v9':
            continue
        name = r['name']
        require(r['sha256'] == models[name]['sha256'] and r['repeat'] == 1+len(groups[name,'v9']),
                'Wrong historical input or repeat')
        value = None
        if 'claim' in r:
            require(r['claim'] == 'exact_optimal' and r['status'] == 'optimal_candidate', 'Wrong v9 claim')
            proof = proofs[r['proof_sha256']]['proof']
            value = F(r['objective'])
            if full:
                check = {'basis':old_basis, 'bounded':old_bounded}[r['route']]
                require(check(payload(cache,r),proof) == value, 'Forged v9 objective')
        groups[name,'v9'].append((value, r['elapsed_s'], r['status']))
    return groups


def replay(p, proof, target):
    x = vector(proof['point'], len(p['cost']))
    y = vector(proof['prices'], len(p['rows']))
    require(objective(p,x) == bound(p,y) == target, 'Failed exact LP verification')


def validate(result, wall):
    elapsed = result['wall_s']
    require(type(elapsed) is float and isfinite(elapsed) and elapsed > 0, 'Bad worker time')
    if result['status'] != 'ok':
        require(result['status'] in ('wall_limit','worker_error') and
                set(result) == {'status','wall_s'}, 'Wrong failure')
        return [(None,elapsed,result['status'])]*2
    require(elapsed <= wall, 'Worker over budget')
    a, b = result['v15'], result['v16']
    for step in (a,b):
        require(set(step) == {'seconds','status'} and type(step['seconds']) is float,
                'Unexpected checkpoint')
    require(0 < a['seconds'] <= b['seconds'] <= elapsed, 'Bad stage timing')
    if a['status'] == 'fit_failed':
        require(b['status'] in ('proved', 'time_limit', 'factor_limit_or_singular', 'certificate_failed'),
                'Unknown reconstruction outcome')
    elif a['status'] in ('reader','no_basis'):
        require(a['status'] == b['status'], 'Recovery without a basis')
    else:
        require(a['status'] == 'proved' and a == b, 'Changed v15 proof or completion time')
    proved = b['status'] == 'proved'
    fields = {'status','wall_s','v15','v16'} | ({'objective','proof_sha256'} if proved else set())
    require(set(result) == fields, 'Unexpected claim or missing certificate')
    return [(F(result['objective']) if stage['status'] == 'proved' else None,
             stage['seconds'], stage['status']) for stage in (a,b)]


def checked(directory, cache, full, crosscheck):
    limits = protocol()['limits']
    meta = decode((directory/'run.json').read_bytes())
    require(all(meta[k] == v for k,v in frozen().items()) and meta['highspy'] == '1.10.0',
            'Schedule, solver or source mismatch')
    models = catalog()
    groups = history(models, cache, full)
    proofs, used = archive(directory), set()
    for expected, row in zip(schedule(), records(directory/'trials.jsonl.gz'), strict=True):
        result = row.pop('result')
        require(row == expected, 'Wrong model, repeat or hash')
        name = row['name']
        pair = validate(result, limits['wall_s'])
        if full:
            p = read(payload(cache, row))
            require(len(p['cost']) == int(models[name]['variables'])
                    and len(p['rows']) == int(models[name]['constraints']), 'Dimension mismatch')
            if crosscheck and row['repeat'] == 0:
                from lp16.cross import check
                check(cache/(name+'.mps'), p)
        for stage, sample in zip(STAGES[1:], pair, strict=True):
            groups[name,stage].append(sample)
        if 'proof_sha256' in result:
            key = result['proof_sha256']
            proof = proofs[key]
            used.add(key)
            require(set(proof) == {'point','prices','model'} and proof['model'] == row['sha256']
                    and len(proof['point']) == int(models[name]['variables'])
                    and len(proof['prices']) == int(models[name]['constraints']), 'Swapped proof')
            if full:
                replay(p, proof, pair[1][0])
    require(used == proofs.keys(), 'Unused proofs')
    return groups


def summarize(models, groups):
    rows = []
    proved = {v:set() for v in STAGES}
    for name, model in sorted(models.items()):
        retained = None
        seen = set()
        for engine in STAGES:
            runs = groups[name,engine]
            require(len(runs) == 2, 'Incomplete schedule')
            values, times, statuses = zip(*runs, strict=True)
            seen.update(v for v in values if v is not None)
            require(len(seen) <= 1, 'Conflicting exact objectives')
            fresh = None not in values
            if fresh:
                retained = values[0]
            if retained is not None:
                proved[engine].add(name)
            rows.append(dict(name=name, variables=int(model['variables']), constraints=int(model['constraints']),
                             sha256=model['sha256'], engine=engine, proved=int(retained is not None),
                             fresh=int(fresh), archived_only=int(retained is not None and not fresh),
                             under_1s=int(fresh and max(times) <= 1), median_ms=round(median(times)*1000,3),
                             objective=retained, status='|'.join(statuses)))

    def stats(engine):
        group = [r for r in rows if r['engine'] == engine]
        data = {key:sum(r[key] for r in group) for key in ('proved','fresh','archived_only','under_1s')}
        return dict(n=len(group), **data, median_ms=round(median(r['median_ms'] for r in group),3),
                    statuses=dict(Counter(s for r in group for s in r['status'].split('|'))))

    total = {v:stats(v) for v in STAGES}
    summary = dict(total=total, attempts=len(models)*2)
    for a, b in zip(STAGES,STAGES[1:]):
        lost = sorted(proved[a]-proved[b])
        gains = sorted(proved[b]-proved[a])
        failure = total[b]['statuses'].get('worker_error',0)
        summary[b] = dict(gains=gains, lost=lost, passed=bool(gains and not lost and not failure))
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return summary, out.getvalue().encode()


def audit(directory, cache, full, crosscheck, write):
    require(full or not (crosscheck or write), 'Crosscheck and writing require --full')
    groups = checked(directory, cache, full, crosscheck)
    summary, data = summarize(catalog(), groups)
    require(summary['total']['v9']['proved'] == 50, 'Unexpected v9 baseline')
    summary['archive'] = {n:digest((directory/n).read_bytes()) for n in
                          ('run.json','trials.jsonl.gz','proofs.jsonl.gz')}
    for name, content in [('results.csv',data),
                          ('summary.json',(json.dumps(summary, indent=2, sort_keys=True)+'\n').encode())]:
        if write:
            (directory/name).write_bytes(content)
        else:
            require((directory/name).read_bytes() == content, 'Stale '+name)
    print(summary['total'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=PUBLIC)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--full', action='store_true')
    parser.add_argument('--crosscheck', action='store_true')
    parser.add_argument('--write', action='store_true')
    audit(**vars(parser.parse_args()))
