"""Sensitivity diagnostic on ALL newly feasible cases relative to packaged v56.

Reorder rows, columns and terms and discard names before calling only the
new projection stage, without the initial LP seed. Map accepted candidates
back to the original matrix before counting. No timing or benchmark credit.
"""
import argparse
from fractions import Fraction
import gzip
import json
from pathlib import Path
from random import Random
from unittest.mock import patch

from . import audit57, final_catalog as c, final_runner, mip, transfer57
from .peers import digest, encode, require

SEEDS = (0, 1, 2, 3)  # Zero means original order, with names removed.
ARCHIVE = audit57.OUT/'permutations.json.gz'


def permute(p, seed):
    rng = Random(seed)
    old = list(range(len(p['cost'])))
    if seed:
        rng.shuffle(old)
    new = {j:i for i, j in enumerate(old)}
    model = {k:[p[k][j] for j in old] for k in ('cost','lower','upper','integer')}
    rows = []
    for lo, row, hi in p['rows']:
        terms = list(row.items())
        if seed:
            rng.shuffle(terms)
        rows.append((lo, {new[j]:a for j,a in terms}, hi))
    if seed:
        rng.shuffle(rows)
    model.update(rows=rows, offset=p['offset'], names=['x'+str(i) for i in range(len(old))])
    return model, old


def original(row):
    with gzip.open(mip.CACHE/(row['name']+'.mps.gz'),'rb') as f:
        raw = f.read(int(row['bytes'])+1)
    require(digest(raw) == row['sha256'], 'Changed MPS input')
    return transfer57.check.read(raw)


def gains():
    study = json.loads((audit57.OUT/'summary.json').read_bytes())
    index = {r['name']:r for r in c.catalog('milp')}
    rows = [index[k] for k in study['changes']['feasible']['right_only']]
    return study['binary_sha256']['v57'], rows


def collect(binary):
    expected, rows = gains()
    require(expected==transfer57.check_package(binary), 'Use the evaluated binary')
    records = []
    with patch.object(transfer57.batch55, 'EXECUTABLE', str(binary.resolve(strict=True))):
        for row in rows:
            p = original(row)
            for seed in SEEDS:
                q, _ = permute(p, seed)
                trial = transfer57.isolate(q)
                if trial['point'] is not None:
                    # Store the vector in solver order. Verification rebuilds
                    # the permutation from the seed before checking both models.
                    x = list(map(Fraction, trial['point']))
                    trial['objective'] = str(transfer57.verify.objective(q, x))
                records.append(dict(name=row['name'], sha256=row['sha256'], seed=seed, **trial))
    require(expected==final_runner.file_sha(binary), 'Binary changed')
    return dict(binary_sha256=expected, records=records)


def replay(data, inputs=True):
    expected, rows = gains()
    require(data['binary_sha256']==expected and len(data['records'])==len(rows)*len(SEEDS),
            'Wrong package or incomplete diagnostics')
    records = iter(data['records'])
    totals = {}
    for row in rows:
        p = original(row) if inputs else None
        hits = []
        for seed in SEEDS:
            trial = next(records)
            require((row['name'],row['sha256'],seed)==(trial['name'],trial['sha256'],trial['seed']),
                    'Stale or missing permutation')
            ok = trial['point'] is not None
            require(ok == ('objective' in trial), 'Unpaired objective')
            if ok:
                require(trial['active'] is True and trial['method'], 'Missing projection identity')
            if inputs and ok:
                q, old = permute(p, seed)
                x = list(map(Fraction, trial['point']))
                cost = transfer57.verify.objective(q, x)
                point = [None]*len(old)
                for j, value in zip(old, x, strict=True):
                    point[j] = value
                require(str(cost) == trial['objective'] and
                        transfer57.verify.objective(p, point) == cost, 'Incorrect mapped cost')
                transfer57.check.report(p, dict(point=list(map(str, point)), prices=None))
            hits.append(ok)
        totals[row['name']] = dict(original=hits[0], shuffled=sum(hits[1:]))
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.binary or args.output:
        if not (args.binary and args.output):
            parser.error('Pass --binary and --output together to collect')
        data = collect(args.binary)
        totals = replay(data)
        with args.output.open('xb') as f:
            f.write(gzip.compress(encode(data),mtime=0))
    else:
        data = json.loads(gzip.decompress(ARCHIVE.read_bytes()))
        totals = replay(data)
    print(totals)


if __name__ == '__main__':
    main()
