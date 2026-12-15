"""Replay the v14 evidence, v17 bound and every accepted v18/v19 incumbent."""
import argparse
from collections import defaultdict
import csv
from fractions import Fraction as F
import gzip
from io import StringIO
import json
from pathlib import Path

from series import (CACHE, PUBLIC, REPEATS, RESERVE, SPLITS, STAGES, WALL, decode, digest, encode,
                    frozen, payload, require, rounds, screen)
import review
from milp import check17
from milp.model import parse
from milp.verify import decode as exact_vector, objective
from protocol import mip
from run import sources


def check_trial(result, model, proofs, used, raw=None, checker=None, crosscheck=False):
    base = review.check_trial(result, model, proofs, used, raw, checker, crosscheck)[-1]
    if base['failed']:
        return [base]*len(STAGES)
    require(set(result) == {'v12','v13','v14','v17','v18','v19','status','wall_s'}, 'Unexpected stages')
    current = base.copy()
    when = current['seconds']
    problem = None

    def tick(entry, accepted=False):
        nonlocal when
        secs = entry['seconds']
        require(type(secs) is float and when <= secs <= result['wall_s']
                and (not accepted or secs <= WALL-RESERVE), 'Invalid stage time')
        when = secs

    def witness(item, field):
        nonlocal problem
        key = item['proof_sha256']
        require(key in proofs, 'Missing proof')
        used.add(key)
        wrapper = proofs[key]
        require(set(wrapper) == {'model', field} and wrapper['model'] == model['sha256'],
                'Substituted model or witness')
        if raw is not None and problem is None:
            problem = parse(raw)
        return wrapper[field]

    def finish(part):
        review.stamps(when, current['cost'], current['lower'], current)
        current.update(stop=part['stop'], seconds=when)
        return current.copy()

    bound = result['v17']
    accepted = bound['stop'] == 'improved'
    tick(bound, accepted)
    if accepted:
        require(set(bound) == {'lower','proof_sha256','seconds','stop'}, 'Malformed bound')
        proof = witness(bound, 'certificate')
        value = F(bound['lower'])
        require(current['lower'] is None or value > current['lower'], 'No bound improvement')
        if raw is not None:
            require(check17.verify(problem, proof) == value, 'Unverified lower endpoint')
        current['lower'] = value
    else:
        require(set(bound) == {'seconds','stop'} and bound['stop'] in
                ('no_budget','unsupported','time_limit','rejected','no_improvement','proved','no_proposal'),
                'Unexpected bound claim')
    stages = [base, finish(bound)]
    for version in ('v18', 'v19'):
        part = result[version]
        require(set(part) == {'seconds','stop','events','offered','rejected'}, 'Unexpected point claim')
        count, rejected, events = part['offered'], part['rejected'], part['events']
        require(type(count) is int and type(rejected) is int and 0 <= rejected <= count-len(events),
                'Inconsistent proposal count')
        stops = {'time_limit'}
        if events:
            stops.add('improved')
        elif count:
            stops.add('rejected' if rejected == count else 'no_improvement')
        else:
            stops.update(('no_budget','unsupported','no_proposal','proved'))
        require(part['stop'] in stops, 'Inconsistent search outcome')
        for event in events:
            require(set(event) == {'seconds','objective','proof_sha256'}, 'Unexpected event')
            tick(event, True)
            point = exact_vector(witness(event, 'point'), model['variables'])
            cost = F(event['objective'])
            require(current['cost'] is None or cost < current['cost'], 'No cost improvement')
            if raw is not None:
                require(objective(problem, point) == cost, 'Unverified cost')
            current['cost'] = cost
            review.stamps(when, cost, current['lower'], current)
        tick(part)
        stages.append(finish(part))
    for row in stages:
        require(row['stop'] != 'proved' or 'proof' in row, 'False optimality claim')
    return stages


def checked(directory, models, full, cache, checker, crosscheck):
    meta = decode((directory/'run.json').read_bytes())
    require(all(meta[k] == v for k, v in frozen().items()) and meta['highspy'] == '1.10.0'
            and meta['fallback']['source'] == sources(), 'Source or schedule mismatch')
    proofs, used = {}, set()
    with gzip.open(directory/'proofs.jsonl.gz', 'rb') as stream:
        for line in stream:
            proof = decode(line)
            key = digest(encode(proof))
            require(key not in proofs, 'Duplicate witness')
            proofs[key] = proof
    trials = defaultdict(list)
    with gzip.open(directory/'trials.jsonl.gz', 'rb') as stream:
        for line, expected in zip(stream, rounds.schedule(models), strict=True):
            row = decode(line)
            result = row.pop('result')
            require(row == expected, 'Wrong schedule, model hash or repeat')
            name = row['name']
            raw = payload(cache, models[name]) if full else None
            if crosscheck and not row['repeat'] and result['status'] == 'ok':
                from milp.crosscheck import check_model
                if result['v12']['record']['status'] != 'unsupported':
                    check_model(raw)
            stages = check_trial(result, models[name], proofs, used, raw, checker, crosscheck)
            for version, sample in zip(STAGES, stages, strict=True):
                trials[name, version].append(sample)
    require(used == proofs.keys(), 'Unused witness')
    return trials


def bound_gain(old, new):
    a, b = old['lower'], new['lower']
    return b is not None and (a is None or (b > a and
           (b == new['cost'] or 10**6*(b-a) >= max(1, abs(a)))))


def decision(models, trials, old, new, historical):
    # The prior cost gate also checks every individual endpoint and process failure.
    result = review.compare(models, trials, old, new, historical)
    if new == 'v17':
        groups = {key:[] for key in SPLITS}
        for n, m in models.items():
            if m['split'] == 'outside':
                continue
            if all(bound_gain(a,b) for a,b in zip(trials[n,old], trials[n,new], strict=True)):
                groups[m['split']].append(n)
        result.update(gains=groups['held_out'], improved_by_split=groups,
                      passed=bool(groups['held_out'] and not result['failures'] and not result['lost_endpoints']))
    return result


def aggregate(models, trials, refs):
    with (rounds.PUBLIC/'results.csv').open() as stream:
        historical = {r['name']: {k:F(r[k]) if r[k] else None for k in ('cost','lower')}
                      for r in csv.DictReader(stream) if r['engine'] == 'v14'}
    rows = [review.summarize(models[n], v, samples, refs[n]) for (n,v),samples in sorted(trials.items())]

    def group(sample):
        return {v:review.describe([r for r in sample if r['engine'] == v]) for v in STAGES}

    summary = dict(total=group(rows), attempts=len(rows)//len(STAGES)*REPEATS,
                   by_split={s:group([r for r in rows if r['split'] == s]) for s in SPLITS},
                   original28=group([r for r in rows if r['variables']<=1024 and r['constraints']<=2048]),
                   by_size={f'{a+1}-{b}':group([r for r in rows if a < r['variables'] <= b])
                            for a,b in [(0,512),(512,1024),(1024,2048),(2048,3072)]})
    for old, new in zip(STAGES, STAGES[1:]):
        summary[new] = decision(models, trials, old, new, historical)
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return summary, output.getvalue().encode()


def replay(directory, full, cache, checker, crosscheck, write):
    require(full or not (crosscheck or write), 'Use --full to write or crosscheck')
    models = screen()
    trials = checked(directory, models, full, cache, checker, crosscheck)
    if full:
        refs = {n:(s.strip('='), str(v) if v is not None else '')
                for n,(s,v) in mip.references(cache/'mip').items()}
    else:
        with (directory/'results.csv').open() as stream:
            refs = {r['name']:(r['v38_status'],r['v38_value']) for r in csv.DictReader(stream)}
    summary, data = aggregate(models, trials, refs)
    summary['archive'] = {name:digest((directory/name).read_bytes()) for name in
                          ('run.json','proofs.jsonl.gz','trials.jsonl.gz')}
    for name, content in [('results.csv', data),
                          ('summary.json', (json.dumps(summary, sort_keys=True, indent=2)+'\n').encode())]:
        if write:
            (directory/name).write_bytes(content)
        else:
            require((directory/name).read_bytes() == content, 'Changed '+name)
    print(summary['attempts'], 'processes.', {v:summary[v]['passed'] for v in STAGES[1:]})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=PUBLIC)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--checker', type=Path)
    parser.add_argument('--full', action='store_true', help='Verify evidence on original models and v38 data')
    parser.add_argument('--crosscheck', action='store_true', help='Compare against HiGHS MPS reader')
    parser.add_argument('--write', action='store_true')
    replay(**vars(parser.parse_args()))
