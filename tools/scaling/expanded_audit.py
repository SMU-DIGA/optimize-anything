#!/usr/bin/env python3
"""Recheck expanded LP runs from the generated inputs and exact Python fractions.

No solver or checker is invoked. Recorded timings can be checked for consistency
with the budget, but the CSV alone cannot authenticate the clock or executable.
"""
import argparse
from collections import Counter
import csv
from fractions import Fraction
from itertools import zip_longest
import json
from pathlib import Path
import re

from expanded_bench import FIELDS, SEED, REPLAY_SECONDS, digest, encode, schedule
from expanded_cases import cases


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(text):
    require(isinstance(text, str) and re.fullmatch(r'-?[0-9]+(?:/[1-9][0-9]*)?', text),
            'invalid rational')
    return Fraction(text)


def inequalities(model):
    """Original inequalities in certificate order, including both sides of equalities."""
    for row in model['constraints']:
        terms = [(i, number(v)) for i, v in enumerate(row['coefficients']) if v != '0']
        rhs = number(row['rhs'])
        if row['relation'] in ('le', 'eq'):
            yield terms, rhs
        if row['relation'] in ('ge', 'eq'):
            yield [(i, -v) for i, v in terms], -rhs
    for i, var in enumerate(model['variables']):
        yield [(i, 1)], number(var['upper'])
        yield [(i, -1)], -number(var['lower'])


def prove(bundle):
    """Return the original objective or 'infeasible' solely from the primal and dual."""
    model = bundle['model']
    optimal = 'certificate' in bundle
    key = 'certificate' if optimal else 'infeasibility_certificate'
    require(set(bundle) == {'model', key, 'schema_version'} and type(bundle['schema_version']) is int
            and bundle['schema_version'] == (1 if optimal else 2), 'invalid bundle')
    cert = bundle[key]
    keys = {'version', 'dual', 'primal'} if optimal else {'version', 'dual'}
    require(set(cert) == keys and type(cert['version']) is int and cert['version'] == 1, 'invalid certificate')
    n = len(model['variables'])
    costs = list(map(number, model['objective']))
    direction = 1 if model['sense'] == 'max' else -1
    if optimal:
        require(isinstance(cert['primal'], list) and len(cert['primal']) == n, 'wrong primal size')
        x = list(map(number, cert['primal']))
    require(isinstance(cert['dual'], list), 'invalid dual')
    columns = [0] * n
    bound = 0
    for row, raw in zip_longest(inequalities(model), cert['dual']):
        require(row is not None and raw is not None, 'wrong dual size')
        terms, rhs = row
        y = number(raw)
        require(y >= 0, 'negative multiplier')
        if optimal:
            require(sum(x[i] * a for i, a in terms) <= rhs, 'infeasible point')
        bound += y * rhs
        for i, a in terms:
            columns[i] += y * a
    if not optimal:
        require(not any(columns) and bound < 0, 'invalid Farkas contradiction')
        return 'infeasible'
    require(columns == [direction * c for c in costs], 'dual column mismatch')
    objective = sum(c * v for c, v in zip(costs, x))
    require(direction * objective == bound, 'positive duality gap')
    return str(objective)


def check_row(root, row, deadline, cache, packed=None, models=None):
    outcome = row['outcome']
    elapsed = Fraction(row['elapsed_ms'])
    if outcome in ('timeout', 'unsupported', 'unproven'):
        fields = 'claim objective global_bound absolute_gap bundle_path bundle_sha256 bundle_bytes replay_ms'
        require(not any(row[k] for k in fields.split()), 'unproved result carries evidence')
        if outcome == 'timeout':
            require(elapsed >= deadline and row['reason'] == 'wall_limit' and not row['status'],
                    'invalid timeout')
        else:
            require(row['exit'] == '1' and 0 < elapsed <= deadline, 'invalid refusal')
            reasons = ('input_limit', 'unsupported') if outcome == 'unsupported' else (
                'iteration_limit', 'arithmetic_limit', 'unknown')
            require(row['reason'] in reasons, 'invalid stop reason')
            if row['reason'] == 'input_limit':
                n, m = (64, 128) if row['solver'] == 'baseline' else (1024, 2048)
                require(not row['status'] and (int(row['n']) > n or int(row['m']) > m),
                        'incorrect size refusal')
            else:
                require(row['status'] == row['reason'], 'stop reason differs from status')
        return
    require(row['exit'] == '0' and not row['reason'] and 0 < elapsed <= deadline
            and 0 < Fraction(row['replay_ms']) <= REPLAY_SECONDS * 1000, 'failed or late run')
    sha = row['bundle_sha256']
    require(re.fullmatch('[a-f0-9]{64}', sha) and row['bundle_path'] == f'bundles/{sha}.json',
            'invalid archive path')
    if sha not in cache:
        if packed is None:
            data = (root / row['bundle_path']).read_bytes()
        else:
            # Public archives omit the model shared by every repeat. Regenerate it
            # from the manifest and verify the hash of the original complete bundle.
            require(sha in packed and 'model' not in packed[sha], 'missing or invalid proof')
            data = encode(dict(packed[sha], model=models[row['input_sha256']]))
        bundle = json.loads(data)
        require(digest(data) == sha and encode(bundle) == data, 'bundle hash or encoding mismatch')
        original = digest(encode(bundle['model']))
        require(original == row['input_sha256'], 'changed model')
        cache[sha] = (len(data), original, prove(bundle))
    length, original, answer = cache[sha]
    require(original == row['input_sha256'] and str(length) == row['bundle_bytes'], 'wrong input or size')
    require(not row['expected'] or row['expected'] == answer, 'expected answer mismatch')
    if answer == 'infeasible':
        require(outcome == 'infeasible' and row['claim'] == 'exact_infeasible'
                and row['status'] in ('infeasible', 'infeasible_candidate')
                and row['objective'] == row['global_bound'] == row['absolute_gap'] == ''
                and row['expected'] == answer, 'incorrect infeasibility report')
    else:
        require(outcome == 'exact' and row['claim'] == 'exact_optimal'
                and row['status'] in ('optimal', 'optimal_candidate')
                and row['objective'] == row['global_bound'] == answer and row['absolute_gap'] == '0',
                'incorrect optimality report')


def audit(root):
    meta = json.loads((root / 'meta.json').read_bytes())
    repeats = meta['repeats']
    deadline = Fraction(str(meta['timeout_seconds'])) * 1000
    packed_path = root / 'proofs.json'
    packed = json.loads(packed_path.read_bytes()) if packed_path.exists() else None
    models, manifest = {}, []
    for f, n, s, lp, answer in cases(meta['case_seed']):
        key = digest(encode(lp))
        if packed is not None:
            models[key] = lp
        manifest.append(dict(family=f, size=n, seed=s, n=len(lp['variables']), m=len(lp['constraints']),
                             expected=answer, input_sha256=key))
    require(type(repeats) is int and repeats > 0 and 0 < deadline <= 3600000
            and meta['shuffle_seed'] == SEED and meta['replay_seconds'] == REPLAY_SECONDS
            and meta['cases'] == len(manifest) and meta['total'] == len(manifest) * repeats * 2
            and meta['manifest_sha256'] == digest(encode(manifest)), 'invalid experiment metadata')
    for label, file in [('runner', 'expanded_bench.py'), ('cases', 'expanded_cases.py'),
                        ('packing', 'cases.py'), ('bench', 'bench.py')]:
        require(meta[label + '_sha256'] == digest(Path(__file__).with_name(file).read_bytes()),
                f'{file} digest mismatch')
    cache, previous, counts = {}, {}, Counter()
    with (root / 'runs.csv').open(newline='') as stream:
        rows = csv.DictReader(stream)
        require(rows.fieldnames == FIELDS, 'invalid CSV header')
        expected = schedule(len(manifest), repeats)
        for order, pair in enumerate(zip_longest(rows, expected), 1):
            row, slot = pair
            require(row is not None and slot is not None, 'missing or extra measurement')
            rep, i, side = slot
            spec = dict(manifest[i], order=order, repeat=rep, solver=side)
            require(None not in row and all(row[k] == ('' if v is None else str(v)) for k, v in spec.items()),
                    f'wrong case or pairing at measurement {order}')
            try:
                check_row(root, row, deadline, cache, packed, models)
                if row['outcome'] != 'timeout':
                    signature = tuple(row[k] for k in ('outcome', 'status', 'algorithm', 'pivots', 'bundle_sha256'))
                    require(previous.setdefault((side, i), signature) == signature, 'inconsistent repeats')
            except (ValueError, KeyError, TypeError, OSError, ZeroDivisionError) as exc:
                raise ValueError(f'measurement {order}: {exc}') from exc
            counts[row['outcome']] += 1
    if packed is not None:
        require(set(packed) == set(cache), 'extra archived proofs')
    return dict(runs=sum(counts.values()), outcomes=counts, unique_bundles=len(cache),
                checked=counts['exact'] + counts['infeasible'], timeout_seconds=meta['timeout_seconds'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    print(json.dumps(audit(parser.parse_args().directory), sort_keys=True))
