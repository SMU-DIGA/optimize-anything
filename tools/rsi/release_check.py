#!/usr/bin/env python3
"""Check the native Release executable on archived panels. No network or solver dependency."""
import argparse
from collections import Counter
import csv
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from protocol import no_weaker
from tsp20 import panel, verify
from v7 import generated, mps
from v9 import check, generated as box

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks.cvrp import verify as vehicle
from tools.rsi.cvrp22 import check as flow, panel as xml


def require(condition, why):
    if not condition:
        raise ValueError(why)


def linear():
    for name, kind, _, raw, target in box.cases():
        if kind != 'sparse':
            continue  # The dense generator has free columns.
        cols, limits, rows, cost = check.read_lp(raw)
        variables = [dict(name=j, kind='continuous', lower=str(a), upper=str(b))
                     for j, (a, b) in limits.items()]
        constraints = [dict(name=r, coefficients=[str(col.get(r, 0)) for col in cols.values()],
                            relation='le' if lo is None else 'ge', rhs=str(hi if lo is None else lo))
                       for r, (lo, hi) in rows.items()]
        yield 'lp', dict(name=name, sense='min', variables=variables, objective=list(map(str, cost.values())),
                         constraints=constraints), target, None
    fresh = [(f'packing-{n}-{s}', generated._instance('packing', n, s))
             for n in generated.SIZES for s in range(8101, 8105)]
    for name, raw in [*generated.cases(), *fresh]:
        p = mps.parse(raw)
        rows = [dict(name=f'r{i}', coefficients=list(map(str, a)), rhs=str(b),
                     relation={'E': 'eq', 'L': 'le', 'G': 'ge'}[k]) for i, (k, a, b) in enumerate(p['rows'])]
        # Each unbounded continuous column is a nonnegative unit slack in
        # a nonnegative equality, so the largest RHS is a valid upper bound.
        variables = []
        for j, (key, integer, hi) in enumerate(zip(p['names'], p['integer'], p['upper'], strict=True)):
            if hi is None:
                require(not integer and any(k == 'E' and a[j] == 1 and min(a) >= 0
                                            for k, a, _ in p['rows']), name)
                hi = max(b for _, _, b in p['rows'])
            kind = ('binary' if hi == 1 else 'integer') if integer else 'continuous'
            variables.append(dict(name=key, kind=kind, lower='0', upper=str(hi)))
        yield 'milp', dict(name=name, sense='min', variables=variables,
                           objective=list(map(str, p['cost'])), constraints=rows), None, None


def tours():
    raw = panel.originals()
    require(panel.catalog(raw) == (panel.PUBLIC / 'instances.csv').read_bytes(), 'TSPLIB panel drift')
    refs = panel.references()
    for name, data in raw.items():
        _, _, d = panel.parse(data)
        problem = dict(type='traveling_salesperson', name=name, cities=list(map(str, range(len(d)))),
                       distances=[list(map(str, row)) for row in d])
        yield 'tsp', dict(kind='combinatorial', model=problem), refs[name], d


def vehicles():
    for row in xml.catalog():
        name = row['name']
        data = (xml.CACHE / 'instances' / (name + '.vrp')).read_bytes()
        require(xml.sha256(data).hexdigest() == row['sha256'], name)
        points, q, cap = vehicle._parse(data)
        problem = dict(type='vehicle_routing', name=name, capacity=cap, demands=q,
                       distances=[[vehicle._distance(i, j) for j in points] for i in points])
        yield 'cvrp', dict(kind='combinatorial', model=problem), int(row['reference']), data


def check_tree(d, nodes, correction=0):
    """Replay the CLI edge splits with the historical v20 integer checker."""
    node = next(nodes)
    lower = max(0, verify.one_tree(d, dict(root=0, scale=1, penalties=node['prices'])) + correction)
    if node.get('split'):
        a, b = node['split']
        children = []
        for price in (10**16, -10**16):
            d[a][b] += price
            d[b][a] += price
            children.append(check_tree(d, nodes, correction - min(0, price)))
            d[a][b] -= price
            d[b][a] -= price
        lower = max(lower, min(children))
    return (lower + 65535) // 65536 * 65536


def solve(binary, model, path):
    path.write_text(json.dumps(model))
    out = subprocess.run([binary, 'solve', path, '--json'], text=True, capture_output=True, timeout=60)
    data = json.loads(out.stdout)
    result = data['result']
    if not data.get('bundle'):
        require(out.returncode == 1 and result['status'] == 'arithmetic_limit'
                and not result.get('solution') and not result.get('objective'), path)
        return dict(claim='no_claim', checked_objective=None, absolute_gap=None, sense='min'), None
    proof = data['bundle']
    require(out.returncode == 0 and proof.get('problem', proof.get('model')) == model, path)
    path.write_text(json.dumps(proof))
    checked = json.loads(subprocess.check_output([binary, 'verify', path, '--json'], timeout=30))
    require(checked['accepted'] and checked['claim'] == data['verification']['claim']
            and all(checked.get(k) == result.get(k) for k in
                    ('objective', 'solution', 'global_bound', 'absolute_gap', 'routes')), path)
    return dict(claim=checked['claim'], checked_objective=checked['objective'],
                absolute_gap=checked['absolute_gap'], sense='min', lower=checked['global_bound']), proof


def measure(args, path):
    for group in args.groups:
        counts = Counter()
        for kind, model, ref, original in {'linear': linear, 'tsp': tours, 'cvrp': vehicles}[group]():
            name = model.get('model', model)['name']
            old = None
            if group == 'linear':
                old, _ = solve(args.before, model, path)
            new, proof = solve(args.binary, model, path)
            require(proof is not None and (old is None or no_weaker(old, new)), name)
            value = Fraction(new['checked_objective'])
            lower = Fraction(new['lower']) if new['lower'] is not None else None
            if old:
                counts['previous proofs'] += old['absolute_gap'] == '0'
                counts['better values'] += old['checked_objective'] is not None and value < Fraction(old['checked_objective'])
            if ref is not None:
                require(lower is not None and lower <= ref <= value, (name, lower, ref, value))
                counts['matches'] += value == ref
            if kind == 'tsp':
                c = proof['evidence']['certificate']
                require(verify.tour_cost(original, c['tour']) == value, name)
                nodes = iter(c['nodes'])
                tree = check_tree([[v * 65536 for v in row] for row in original], nodes)
                require(next(nodes, None) is None and tree == lower * 65536, name)
            if kind == 'cvrp':
                c = proof['evidence']['certificate'].copy()
                vehicle.check(original, c.pop('routes'), int(value))
                require(max(0, flow.check(original, c)) == lower, name)
            counts['proofs'] += new['absolute_gap'] == '0'
            counts['checked'] += 1
            yield dict(panel=kind, name=name, reference=ref,
                       before_claim=old and old['claim'], before_objective=old and old['checked_objective'],
                       claim=new['claim'], objective=value, lower=lower, gap=new['absolute_gap'])
        print(group, dict(counts), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--before', type=Path)
    parser.add_argument('--groups', nargs='+', choices=['linear', 'tsp', 'cvrp'], default=['linear', 'tsp', 'cvrp'])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if 'linear' in args.groups and not args.before:
        parser.error('linear requires the previous CLI via --before')
    with TemporaryDirectory() as directory, args.output.open('x', newline='') as stream:
        writer = None
        for row in measure(args, Path(directory) / 'input.json'):
            if writer is None:
                writer = csv.DictWriter(stream, fieldnames=list(row), lineterminator='\n')
                writer.writeheader()
            writer.writerow(row)
            stream.flush()
