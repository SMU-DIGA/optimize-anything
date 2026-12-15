"""Audit the paired archive. --full replays original MPS bytes without running a solver."""
from collections import defaultdict
import argparse
import csv
from fractions import Fraction
import gzip
from io import StringIO
import json
from math import isfinite
from pathlib import Path
from statistics import median

from panel import (CACHE, ENGINES, PUBLIC, REPEATS, SPLITS, WALL, decode, digest,
                   encode, frozen, require, schedule, screen)
from milp.verify import replay


def verify_record(raw, engine, record, witness, checker=None, crosscheck=False):
    """Bind a reported result to its proof. Without raw input only the archive is audited."""
    sparse = record.get('route') == 'sparse'
    require(not sparse or engine != 'v10', 'v10 cannot use sparse route')
    if witness is None:
        require(not set(record).intersection(('objective', 'lower', 'box', 'point', 'claim')) and
                record['status'] not in ('checked', 'verified_candidate', 'optimal_candidate'),
                'Missing certificate')
        return None, None, None
    if sparse:
        require(record['status'] == 'checked' and set(witness) == {'proof'} and
                (engine == 'v12' or witness['proof']['point'] is None), 'Invalid sparse claim')
    else:
        require('box' not in record and 'claim' in record, 'Unknown inherited record')
    claimed = tuple(Fraction(record[k]) if k in record else None for k in ('objective','lower','box'))
    if record.get('claim') in ('exact_integer_optimal','exact_optimal') and 'lower' not in record:
        claimed = claimed[0], claimed[0], None
    upper, lower, box = claimed
    require(upper is not None or lower is not None, 'No endpoint')
    require(upper is None or lower is None or lower <= upper, 'Inverted interval')
    require(box is None or (lower is not None and box <= lower), 'Invalid box comparison')
    if raw is not None:
        if sparse:
            actual = replay(raw, witness['proof'])
        else:
            from evidence import check
            u, l = check(raw, dict(record, engine='v10', family='mip'), witness, checker, crosscheck)
            actual = u, l, None
        require(actual == claimed, 'Proof does not certify reported endpoints')
    return claimed


def checked(directory, models, full, cache, checker, crosscheck):
    meta = decode((directory/'run.json').read_bytes())
    require(meta['development'] is False and all(meta[k] == v for k,v in frozen().items()),
            'Not a complete run of these sources')
    with gzip.open(directory/'proofs.jsonl.gz', 'rb') as stream:
        proofs = {}
        for line in stream:
            proof = decode(line)
            key = digest(encode(proof))
            require(key not in proofs, 'Duplicate certificate')
            proofs[key] = proof
    consumed, verified, compared = set(), {}, set()
    results = defaultdict(list)
    with gzip.open(directory/'trials.jsonl.gz', 'rb') as stream:
        for line, expected in zip(stream, schedule(models), strict=True):
            entry = decode(line)
            record = entry.pop('result')
            require(entry == expected, 'Wrong input hash, schedule or repetition')
            name, engine = entry['name'], entry['engine']
            seconds = record['elapsed_s']
            require(type(seconds) is float and isfinite(seconds) and seconds > 0 and
                    (seconds <= WALL or record['status'] == 'wall_limit'), 'Wrong duration')
            witness = None
            if 'proof_sha256' in record:
                key = record['proof_sha256']
                witness = proofs[key]
                consumed.add(key)
                if record.get('route') == 'sparse':
                    require(witness['proof']['model'] == entry['sha256'], 'Swapped sparse proof')
            raw = None
            if full:
                from run import payload
                raw = payload(cache, models[name])
                if crosscheck and name not in compared and witness and record.get('route') == 'sparse':
                    from milp.crosscheck import check_model
                    check_model(raw)
                    compared.add(name)
            # The result, engine and original hash must all agree before sharing a replay.
            stamp = encode([entry['sha256'], engine, {k:v for k,v in record.items() if k!='elapsed_s'}])
            if stamp not in verified:
                verified[stamp] = verify_record(raw, engine, record, witness, checker, crosscheck)
            results[name, engine].append((*verified[stamp], 1000*seconds, record['status']))
    require(consumed == proofs.keys(), 'Unused witness')
    return results


def comparison(models, results, before, after, metric):
    lost, gains = [], []
    for name, info in models.items():
        if info['split'] == 'outside':
            continue
        a, b = results[name,before], results[name,after]
        for old, new in zip(a,b,strict=True):
            for i in (0,1):
                if old[i] is not None and (new[i] is None or
                        (new[i] > old[i] if i == 0 else new[i] < old[i])):
                    lost.append([name,i])
        if info['split'] != 'held_out':
            continue
        if metric == 'bound':
            if all(o[1] is None and n[1] is not None and (n[2] is None or n[1] > n[2])
                   for o,n in zip(a,b,strict=True)):
                gains.append(name)
        elif all(o[0] is None and n[0] is not None for o,n in zip(a,b,strict=True)):
            gains.append(name)
    return dict(primary=metric, gains=gains, lost_endpoints=lost, passed=bool(gains and not lost))


def aggregate(models, results):
    rows = []
    for (name, engine), runs in sorted(results.items()):
        require(len(runs) == REPEATS, 'Incomplete trials')
        costs, lowers, boxes, times, statuses = zip(*runs, strict=True)
        cost = None if None in costs else max(costs)
        lower = None if None in lowers else min(lowers)
        box = None if None in boxes else max(boxes)
        both = cost is not None and lower is not None
        rows.append(dict(**models[name], engine=engine, statuses='|'.join(statuses),
                         feasible=int(cost is not None), bounded=int(lower is not None),
                         box_only=int(lower is not None and lower == box), interval=int(both),
                         optimal=int(both and cost == lower), cost=cost, lower=lower, box=box,
                         gap=cost-lower if both else None, median_ms=round(median(times),3),
                         point_ms=round(median(times),3) if cost is not None else None))

    def describe(sample):
        result = dict(n=len(sample))
        for flag in ('bounded','box_only','feasible','interval','optimal'):
            result[flag] = sum(r[flag] for r in sample)
        for field in ('median_ms', 'point_ms'):
            values = [r[field] for r in sample if r[field] is not None]
            result[field] = round(median(values),3) if values else None
        return result

    def group(sample):
        return {e:describe([r for r in sample if r['engine']==e]) for e in ENGINES}

    summary = dict(total=group(rows), attempts=sum(map(len, results.values())),
                   by_split={s:group([r for r in rows if r['split']==s]) for s in SPLITS},
                   by_size={f'{a+1}-{b}':group([r for r in rows if a < r['variables'] <= b])
                            for a,b in [(0,256),(256,512),(512,1024)]},
                   v11=comparison(models, results, 'v10', 'v11', 'bound'),
                   v12=comparison(models, results, 'v11', 'v12', 'point'))
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return summary, stream.getvalue().encode()


def audit(directory, full, cache, checker, crosscheck, write):
    require(not (write or crosscheck) or full, 'Writing or crosschecking requires --full')
    models = screen()
    results = checked(directory, models, full, cache, checker, crosscheck)
    summary, details = aggregate(models,results)
    summary['archive'] = {name:digest((directory/name).read_bytes()) for name in
                          ('run.json','proofs.jsonl.gz','trials.jsonl.gz')}
    for name, data in [('results.csv',details),
                       ('summary.json',(json.dumps(summary, indent=2, sort_keys=True)+'\n').encode())]:
        if write:
            (directory/name).write_bytes(data)
        else:
            require((directory/name).read_bytes() == data, 'Changed '+name)
    print(summary['attempts'], 'attempts.', {k:summary[k] for k in ('v11','v12')})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=PUBLIC)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--checker', type=Path)
    parser.add_argument('--full', action='store_true', help='Replay each proof on its original MPS')
    parser.add_argument('--crosscheck', action='store_true', help='Also compare with HiGHS MPS reader')
    parser.add_argument('--write', action='store_true')
    audit(**vars(parser.parse_args()))
