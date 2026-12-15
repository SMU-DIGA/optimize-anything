"""Check the cumulative v12–v14 archive and regenerate paired metrics."""
import argparse
from collections import defaultdict
import csv
from fractions import Fraction as F
import gzip
from io import StringIO
import json
from math import isfinite
from pathlib import Path
from statistics import median

from rounds import (CACHE, PUBLIC, REPEATS, RESERVE, STAGES, WALL, decode, digest, encode, frozen,
                    panel, payload, require, schedule, screen)
from milp.audit import verify_record
from milp.model import parse
from milp.verify import decode as exact_vector, objective
from protocol import mip
from run import sources


def stamps(when, cost, lower, times):
    """First observable checked point, certified 1% and exact proof, respectively."""
    if cost is None:
        return
    times.setdefault('first', when)
    if lower is not None:
        require(lower <= cost, 'Contradictory endpoints')
        if 100*(cost-lower) <= max(1, abs(cost)):
            times.setdefault('target', when)
        if cost == lower:
            times.setdefault('proof', when)


def check_trial(result, model, proofs, used, raw=None, checker=None, crosscheck=False):
    wall, status = result['wall_s'], result['status']
    require(type(wall) is float and isfinite(wall) and wall > 0, 'Bad wall time')
    if status != 'ok':
        require(set(result) == {'status', 'wall_s'} and status in ('worker_error', 'wall_limit'),
                'Malformed failure')
        return [dict(cost=None, lower=None, box=None, seconds=wall, stop=status, failed=True)] * 3
    require(wall <= WALL, 'Over budget')
    previous = 0

    def tick(entry):
        nonlocal previous
        elapsed = entry['seconds']
        require(type(elapsed) is float and 0 < elapsed <= wall and previous <= elapsed,
                'Out-of-order checkpoint')
        previous = elapsed
        return elapsed

    def witness(entry):
        key = entry['proof_sha256']
        require(key in proofs, 'Missing witness')
        used.add(key)
        return proofs[key]

    baseline = result['v12']
    record = baseline['record']
    proof = witness(record) if 'proof_sha256' in record else None
    if proof and record.get('route') == 'sparse':
        require(proof['proof']['model'] == model['sha256'], 'Swapped baseline model')
    cost, lower, box = verify_record(raw, 'v12', record, proof, checker, crosscheck)
    times = {}
    stamps(tick(baseline), cost, lower, times)

    def snapshot(stop):
        return dict(cost=cost, lower=lower, box=box, seconds=previous, stop=stop, failed=False, **times)

    rows = [snapshot(record['status'] if cost is not None or record['status'] != 'checked'
                     else 'bound_only')]
    problem = None
    for stage in STAGES[1:]:
        part = result[stage]
        count, rejected, events = part['offered'], part['rejected'], part['events']
        require(type(count) is int and type(rejected) is int and 0 <= rejected <= count-len(events),
                'Bad offer counts')
        stop = part['stop']
        if events:
            allowed = ('improved', 'time_limit')
        elif not count:
            allowed = ('unsupported', 'no_budget', 'no_proposal', 'time_limit', 'proved')
        else:
            allowed = ('time_limit', 'rejected' if count == rejected else 'no_improvement')
        require(stop in allowed and (stop != 'proved' or cost is not None and lower == cost),
                'Bad stage outcome')
        for event in events:
            point = witness(event)
            require(set(point) == {'model', 'point'} and point['model'] == model['sha256'],
                    'Swapped improvement')
            x = exact_vector(point['point'], model['variables'])
            value = F(event['objective'])
            require(cost is None or value < cost, 'Unimproved incumbent')
            if raw is not None:
                if problem is None:
                    problem = parse(raw)
                require(objective(problem, x) == value, 'Incorrect objective')
            cost = value
            require(tick(event) <= WALL-RESERVE, 'Late incumbent')
            stamps(previous, cost, lower, times)
        tick(part)
        rows.append(snapshot(stop))
    return rows


def checked(directory, models, full, cache, checker, crosscheck):
    meta = decode((directory/'run.json').read_bytes())
    require(all(meta[k] == v for k, v in frozen().items()) and meta['highspy'] == '1.10.0'
            and meta['fallback']['source'] == sources(),
            'Source or schedule mismatch')
    proofs, used = {}, set()
    with gzip.open(directory/'proofs.jsonl.gz', 'rb') as stream:
        for line in stream:
            proof = decode(line)
            key = digest(encode(proof))
            require(key not in proofs, 'Duplicate witness')
            proofs[key] = proof
    trials = defaultdict(list)
    compared = set()
    with gzip.open(directory/'trials.jsonl.gz', 'rb') as stream:
        for line, expected in zip(stream, schedule(models), strict=True):
            row = decode(line)
            result = row.pop('result')
            require(row == expected, 'Unexpected schedule, model hash or repeat')
            name = row['name']
            raw = payload(cache, models[name]) if full else None
            if crosscheck and name not in compared:
                from milp.crosscheck import check_model
                check_model(raw)
                compared.add(name)
            parts = check_trial(result, models[name], proofs, used, raw, checker, crosscheck)
            for stage, sample in zip(STAGES, parts, strict=True):
                trials[name, stage].append(sample)
    require(used == proofs.keys(), 'Unreferenced evidence')
    return trials


def quality(cost, status, value):
    """v38 values enter only here, after proof replay. Never compare to a best-known point."""
    require(status in ('opt', 'best', 'inf') and bool(value) == (status != 'inf'), 'Bad reference')
    if cost is None or status != 'opt':
        return None, 0, 0
    target = F(value)
    error = abs(cost-target) / max(1, abs(target))
    return f'{float(error):.10g}', int(error <= F(1,100)), int(error <= F(1,10**6))


def summarize(model, engine, samples, reference):
    require(len(samples) == REPEATS, 'Wrong repeat count')

    def reduce(field, op):
        values = [s.get(field) for s in samples]
        return None if None in values else op(values)

    def ms(field):
        seconds = reduce(field, median)
        return round(1000*seconds, 3) if seconds is not None else None

    cost, lower, box = reduce('cost', max), reduce('lower', min), reduce('box', max)
    status, value = reference
    error, close, matched = quality(cost, status, value)
    interval = cost is not None and lower is not None
    return dict(**model, engine=engine, feasible=int(cost is not None), bounded=int(lower is not None),
                box_only=int(lower is not None and box == lower), optimal=int(interval and cost == lower),
                cost=cost, lower=lower, gap=cost-lower if interval else None, median_ms=ms('seconds'),
                first_ms=ms('first'), target_ms=ms('target'), proof_ms=ms('proof'),
                v38_status=status, v38_value=value, scaled_error=error, within_1pct=close, matched=matched,
                stop='|'.join(s['stop'] for s in samples))


def describe(rows):
    stats = dict(n=len(rows), reference_infeasible=sum(r['v38_status'] == 'inf' for r in rows))
    for key in ('feasible', 'bounded', 'box_only', 'optimal', 'within_1pct', 'matched'):
        stats[key] = sum(r[key] for r in rows)
    stats['certified_1pct'] = sum(r['target_ms'] is not None for r in rows)
    stats['median_ms'] = round(median(r['median_ms'] for r in rows), 3)
    return stats


def compare(models, trials, before, after, historical):
    gains, lost, failures = [], [], []
    by_split = defaultdict(list)
    for name, model in models.items():
        group = model['split']
        if group == 'outside':
            continue
        wins = 0
        for idx, (old, new) in enumerate(zip(trials[name, before], trials[name, after], strict=True)):
            if new['failed'] or old['failed']:
                failures.append([name, idx])
            previous = [('paired', old)]
            if group == 'regression':
                previous.append(('published', historical[name]))
            for kind, prior in previous:
                for key in ('cost', 'lower'):
                    a, b = prior[key], new[key]
                    if a is not None and (b is None or (b > a if key == 'cost' else b < a)):
                        lost.append([name, idx, kind, key])
            if new['cost'] is not None and (old['cost'] is None or new['cost'] < old['cost']):
                wins += 1
        if wins == REPEATS:
            by_split[group].append(name)
            if group == 'held_out':
                gains.append(name)
    return dict(gains=gains, improved_by_split={s:by_split[s] for s in ('regression','related','held_out')},
                lost_endpoints=lost, failures=failures, passed=bool(gains and not lost and not failures))


def aggregate(models, trials, refs):
    with (panel.PUBLIC/'results.csv').open() as stream:
        historical = {r['name']: {k: F(r[k]) if r[k] else None for k in ('cost','lower')}
                      for r in csv.DictReader(stream) if r['engine'] == 'v12'}
    rows = [summarize(models[n], e, samples, refs[n]) for (n, e), samples in sorted(trials.items())]

    def group(sample):
        return {e: describe([row for row in sample if row['engine'] == e]) for e in STAGES}

    summary = dict(total=group(rows), attempts=len(rows)//len(STAGES)*REPEATS,
                   by_split={s: group([r for r in rows if r['split'] == s])
                             for s in ('regression', 'related', 'held_out')},
                   by_size={f'{a+1}-{b}': group([r for r in rows if a < r['variables'] <= b])
                            for a,b in [(0,256),(256,512),(512,1024),(1024,2048)]})
    for old, new in zip(STAGES, STAGES[1:]):
        summary[new] = compare(models, trials, old, new, historical)
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return summary, output.getvalue().encode()


def review(directory, full, cache, checker, crosscheck, write):
    require(full or not (crosscheck or write), 'Use --full to crosscheck or write')
    models = screen()
    trials = checked(directory, models, full, cache, checker, crosscheck)
    if full:
        refs = {n: (s.strip('='), str(v) if v is not None else '')
                for n,(s,v) in mip.references(cache/'mip').items()}
    else:
        with (directory/'results.csv').open() as stream:
            refs = {r['name']: (r['v38_status'], r['v38_value']) for r in csv.DictReader(stream)}
    summary, data = aggregate(models, trials, refs)
    summary['archive'] = {name: digest((directory/name).read_bytes()) for name in
                          ('run.json','proofs.jsonl.gz','trials.jsonl.gz')}
    for name, content in [('results.csv', data),
                          ('summary.json', (json.dumps(summary, sort_keys=True, indent=2)+'\n').encode())]:
        if write:
            (directory/name).write_bytes(content)
        else:
            require((directory/name).read_bytes() == content, 'Changed '+name)
    print(summary['attempts'], 'processes.', {k:summary[k] for k in ('v13','v14')})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=PUBLIC)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--checker', type=Path)
    parser.add_argument('--full', action='store_true', help='Replay every point and proof on original MPS')
    parser.add_argument('--crosscheck', action='store_true', help='Compare against HiGHS MPS reader')
    parser.add_argument('--write', action='store_true')
    review(**vars(parser.parse_args()))
