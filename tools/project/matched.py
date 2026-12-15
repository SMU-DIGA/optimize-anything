"""Validate and export the same-machine comparison journals."""
from collections import defaultdict
import csv
from io import StringIO

from scaling.matched_replay import validate
from scaling import round4

ENGINES = ('product', 'v3', 'copt', 'highs')


def results(path):
    meta, rows = validate(path)
    if (meta['solvers'] != {'coptpy': '9.0.1', 'highspy': '1.10.0'}
            or meta['platform'] != 'macOS-15.7.9-arm64-arm-64bit'):
        raise ValueError('Review the machine and solver labels')
    groups = defaultdict(list)
    for row in rows:
        groups[row['name'], row['engine']].append(row)
    # Keep the bilingual interpretation in sync with the runs. Reference
    # matching and an engine's stopping status are independent outcomes.
    for key, expected in zip(ENGINES, ((3, 1, 1), (3, 2, 1), (11, 8, 8), (11, 7, 7))):
        series = [groups[name, key] for name in meta['models']]
        covered = sum(grade(s) != 'miss' for s in series)
        matched = sum(grade(s) == 'hit' for s in series)
        optimal = sum(all(r['status'] in ('optimal', 'optimal_candidate') for r in s) for s in series)
        if (covered, matched, optimal) != expected:
            raise ValueError(f'Review the matched results for {key}')
    shared = [name for name in meta['models'] if all(grade(groups[name, k]) == 'hit' for k in ENGINES)]
    if shared != ['netlib-sc105']:
        raise ValueError('Review the shared reference matches')
    return meta['models'], groups


def summary_csv(path, validator=validate):
    """Flatten the public journal without duplicating large primal vectors."""
    meta, rows = validator(path)
    output = StringIO()
    keys = ('name engine repeat order status elapsed_s reference reference_tolerance objective '
            'checked_objective reference_hit max_violation bound nodes iterations claim '
            'proof_sha256 mps_sha256').split()
    writer = csv.DictWriter(output, fieldnames=keys, extrasaction='ignore', lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({**meta['models'][row['name']], **row})
    return output.getvalue()


def grade(runs):
    if all(r.get('reference_hit') for r in runs):
        return 'hit'
    if all('checked_objective' in r for r in runs):
        return 'feasible'
    return 'miss'


def round4_results(path, previous):
    """Link the two-version replay to the published matched panel."""
    models, original = previous
    meta, records = round4.validate(path)
    if models != meta['models'] or meta['platform'] != 'macOS-15.7.9-arm64-arm-64bit':
        raise ValueError('Review the matched models or machine')
    groups = defaultdict(list)
    for row in records:
        groups[row['name'], row['engine']].append(row)

    def outcomes(rows):
        keys = ('status', 'claim', 'objective', 'checked_objective', 'reference_hit', 'converted_sha256')
        return {tuple(r.get(k) for k in keys) for r in rows}

    for name in models:
        before, after = groups[name, 'v3'], groups[name, 'v4']
        if outcomes(before) != outcomes(original[name, 'v3']) or len(outcomes(after)) != 1:
            raise ValueError(f'Review the replay on {name}')
        if name in ('gen-ip002', 'gen-ip054'):
            expected = -4595.5350893 if name == 'gen-ip002' else 7366.682710761
            if (grade(before) != 'miss' or grade(after) != 'feasible'
                    or after[0]['checked_objective'] != expected or after[0]['status'] != 'arithmetic_limit'):
                raise ValueError(f'Review the recovered integer point on {name}')
        elif outcomes(before) != outcomes(after):
            raise ValueError(f'Review the v4 outcome on {name}')
    return groups
