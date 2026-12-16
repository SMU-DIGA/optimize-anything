"""Rebuild v22/v23 from the entire journal. --full verifies all mathematical witnesses."""
import argparse
import csv
from fractions import Fraction as F
import gzip
from io import StringIO
import json
from pathlib import Path
from statistics import median

from tools.benchmarks.cvrp import bounds, verify, catalog as x
from . import check, panel
from .paired import PUBLIC, STAGES, WALL, digest, encode, frozen, models, require, schedule

PROTOCOL = '1b844c0bd576f7cd6c031593614f2892892079e138fb869ed7a3bb26388c9fad'
COUNT = ('feasible', 'matched', 'within_1pct', 'certified_1pct', 'optimal', 'stable', 'improved')
SPLITS = ('regression', 'held_out')


def old_endpoints():
    with (x.INDEX.parent / 'results.csv').open(newline='') as stream:
        return {
            r['name']: (int(r['cost']), int(r['lower']))
            for r in csv.DictReader(stream)
            if r['method'] == 'iterated'
        }


def exact_inputs(population):
    files = {**x.originals(), **panel.originals()}
    refs = {**x.solutions(), **panel.solutions()}
    data = {}
    for name, r in population.items():
        raw = data[name] = files[name].read_bytes()
        require(verify._parse(raw) == verify._parse(panel.search_input(raw)), 'Changed model')
        check_ref = verify.check_solution(raw, refs[name].read_bytes(), int(r['reference']))
        require(
            check_ref['customers'] == int(r['customers'])
            and check_ref['capacity'] == int(r['capacity']),
            'Bad reference metadata',
        )
    require(len({panel.fingerprint(raw) for raw in data.values()}) == len(data), 'Repeated model')
    return data


def records(path):
    with gzip.open(path, 'rb') as stream:
        for line in stream:
            obj = json.loads(line)
            require(encode(obj) + b'\n' == line, 'Noncanonical archive record')
            yield obj


def check_record(r, stages, proofs, used, raw, old):
    name = r['name']
    require(set(stages) == set(STAGES), 'Missing stage')
    elapsed = 0
    base, improved, final = (stages[k] for k in STAGES)
    for stage in STAGES:
        item = stages[stage]
        require(set(item) == {'cost', 'lower', 'seconds', 'proof_sha256'}, 'Unexpected fields')
        cost, lower, key = item['cost'], item['lower'], item['proof_sha256']
        require(
            type(cost) is int
            and type(lower) is int
            and 0 < lower <= cost
            and lower <= int(r['reference'])
            and (r['optimal'] != 'yes' or int(r['reference']) <= cost),
            'Inconsistent interval ' + name,
        )
        require(type(item['seconds']) is float and elapsed < item['seconds'] <= WALL, 'Invalid timing')
        elapsed = item['seconds']
        proof = proofs[key]
        require((proof['name'], proof['stage']) == (name, stage), 'Unrelated witness')
        witness = proof['witness']
        first = key not in used
        used.add(key)
        if stage != 'v23':
            routes = witness['routes']
            require(
                all(
                    type(route) is list and route and all(type(i) is int for i in route)
                    for route in routes
                )
                and sorted(i for route in routes for i in route)
                == list(range(1, int(r['customers']) + 1)),
                'Invalid visits',
            )
            if raw is not None:
                verify.check(raw, routes, cost)
            if stage == 'base':
                require(len(witness['labels']) == int(r['customers']) + 1, 'Bad labels')
                if raw is not None and first:
                    require(
                        bounds.check(raw, witness['labels'])['lower'] == lower, 'Incorrect base bound'
                    )
            else:
                require(lower == base['lower'] and cost <= base['cost'], 'v22 lost an endpoint')
        else:
            require(cost == improved['cost'] and lower >= improved['lower'], 'v23 lost an endpoint')
            # The v22 route and inherited bound have just been checked.
            flow = witness['flow']
            if flow is None:
                require(lower == base['lower'], 'Missing bound witness')
            elif raw is not None:
                require(
                    max(base['lower'], check.check(raw, flow)) == lower, 'Incorrect v23 bound ' + name
                )
    if r['split'] == 'regression':
        require((base['cost'], base['lower']) == old[name], 'Changed legacy endpoint ' + name)


def score(r, trials, stage):
    now = [t[stage] for t in trials]
    u = max(t['cost'] for t in now)
    l = min(t['lower'] for t in now)
    ref = int(r['reference'])
    won = (stage == 'v22' and all(t['v22']['cost'] < t['base']['cost'] for t in trials)) or (
        stage == 'v23' and all(t['v23']['lower'] > t['v22']['lower'] for t in trials)
    )
    return dict(
        name=r['name'],
        split=r['split'],
        customers=int(r['customers']),
        engine=stage,
        reference=ref,
        reference_optimal=r['optimal'],
        cost=u,
        lower=l,
        error_pct=F(100 * (u - ref), ref),
        gap_pct=F(100 * (u - l), u),
        feasible=1,
        matched=int(u == ref),
        within_1pct=int(100 * (u - ref) <= ref),
        certified_1pct=int(100 * (u - l) <= u),
        optimal=int(u == l),
        stable=int(len({(t['cost'], t['lower']) for t in now}) == 1),
        improved=int(won),
        median_ms=median(t['seconds'] for t in now) * 1000,
    )


def describe(rows):
    result = {}
    for stage in STAGES:
        group = [r for r in rows if r['engine'] == stage]
        result[stage] = dict(
            n=len(group),
            **{k: sum(r[k] for r in group) for k in COUNT},
            median_ms=median(r['median_ms'] for r in group),
            median_error_pct=median(r['error_pct'] for r in group),
            median_gap_pct=median(r['gap_pct'] for r in group),
        )
    return result


def gates(by_split, rules):
    factor = F(*rules['median_factor'])
    out = {}
    for stage, prior, metric in (('v22', 'base', 'median_error_pct'), ('v23', 'v22', 'median_gap_pct')):
        partial = {}
        for split, data in by_split.items():
            now, before = data[stage], data[prior]
            partial[split] = dict(
                improved=now['improved'],
                breadth=now['improved'] >= rules['minimum_strict_wins'][split],
                halved=now[metric] <= before[metric] * factor,
            )
        out[stage] = dict(
            passed=all(g['breadth'] and g['halved'] for g in partial.values()), by_split=partial
        )
    return out


def aggregate(directory, full):
    manifest = frozen()
    require(manifest['protocol'] == PROTOCOL, 'Changed v22/v23 contract')
    rules = json.loads((PUBLIC / 'protocol.json').read_bytes())['gate']
    run = json.loads((directory / 'run.json').read_bytes())
    require(
        all(run[k] == v for k, v in manifest.items())
        and (run['highspy'], run['numpy']) == ('1.10.0', '2.2.6'),
        'Different frozen pipeline',
    )
    population = models()
    old = old_endpoints()
    data = exact_inputs(population) if full else {}
    trials = {name: [] for name in population}
    proofs, used = {}, set()
    for record in records(directory / 'proofs.jsonl.gz'):
        key = digest(encode(record))
        require(key not in proofs, 'Duplicate proof')
        proofs[key] = record
    journal = records(directory / 'trials.jsonl.gz')
    maximum = 0.0
    for spec, row in zip(schedule(), journal, strict=True):
        name = spec['name']
        require(
            all(row[k] == v and type(row[k]) is type(v) for k, v in spec.items()), 'Changed schedule'
        )
        require(
            row['status'] == 'ok' and row['wall_s'] == row['stages']['v23']['seconds'],
            'Failed or incomplete attempt, reject both rounds: ' + name,
        )
        check_record(population[name], row['stages'], proofs, used, data.get(name), old)
        trials[name].append(row['stages'])
        maximum = max(maximum, row['wall_s'])
    require(used == proofs.keys(), 'Unreferenced proof')
    rows = [score(r, trials[name], v) for name, r in population.items() for v in STAGES]
    by_split = {k: describe([r for r in rows if r['split'] == k]) for k in SPLITS}
    files = ['run.json', 'proofs.jsonl.gz', 'trials.jsonl.gz']
    summary = dict(
        attempts=len(schedule()),
        max_seconds=maximum,
        witnesses=len(proofs),
        total=describe(rows),
        by_split=by_split,
        gates=gates(by_split, rules),
        archive={k: digest((directory / k).read_bytes()) for k in files},
    )
    out = StringIO()
    writer = csv.DictWriter(out, rows[0].keys(), lineterminator='\n')
    writer.writeheader()
    for r in rows:
        writer.writerow({k: f'{float(v):.6f}' if isinstance(v, (F, float)) else v for k, v in r.items()})
    summary['archive']['results.csv'] = digest(out.getvalue().encode())
    return summary, out.getvalue()


def replay(directory, full=False, write=False):
    require(not write or full, 'Require original inputs before publishing')
    summary, table = aggregate(directory, full)
    content = json.dumps(summary, indent=2, sort_keys=True, default=lambda v: round(float(v), 6)) + '\n'
    for name, value in [('results.csv', table), ('summary.json', content)]:
        path = directory / name
        if write:
            path.write_bytes(value.encode())
        else:
            require(path.read_bytes() == value.encode(), 'Stale ' + name)
    print(
        'Checked',
        summary['attempts'],
        'trials and',
        summary['witnesses'],
        'distinct witnesses',
        'from original inputs' if full else 'from archive',
    )
    print('Acceptance', summary['gates'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=PUBLIC)
    parser.add_argument('--full', action='store_true')
    parser.add_argument('--write', action='store_true')
    replay(**vars(parser.parse_args()))
