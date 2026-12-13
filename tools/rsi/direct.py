#!/usr/bin/env python3
"""Direct, post-selection comparison. Run the same 45 inputs through both entry points."""
import argparse
import csv
import json
from pathlib import Path
import tempfile

import run

STAGES = ('product', 'v2', 'v3')
ENTRY = ('oa-solver-lab', 'oa')
CORPUS = 'c90f4518a352306a0044ad22663f0cc6d4a5f6f5a5c4a900f01e660d253d7f26'


def schedule(index, paired, stages=STAGES):
    if paired:
        # Separate sensitivity check. Each member of the pair goes first three times.
        for pair in range(6):
            for i in range(45):
                versions = stages[1:] if (i + index + pair) % 2 else stages[1:][::-1]
                yield 'oa', i, versions, pair + 1
    else:
        for entry in ENTRY:
            for i in range(45):
                order = stages[i % 3:] + stages[:i % 3]
                yield entry, i, order if index == 1 else order[::-1], None


def measure(build, index, args):
    meta = json.loads((build / 'manifest.json').read_text())
    checker = build / 'oa-check-all'
    protected = {str(checker): meta['binaries']['oa-check-all']}
    stages = ('product', 'v3', 'v4') if meta['version'] == 'v4' else STAGES
    for stage in stages:
        for entry in ENTRY:
            name = stage + '-' + entry
            protected[str(build / name)] = meta['defaults'][name]
    run.assert_unchanged(protected)
    cases, manifest = run.select_cases(args)
    inputs = cases['train'] + cases['holdout']
    if run.manifest_digest(manifest) != CORPUS or len(inputs) != 45:
        raise ValueError('Unexpected combined corpus')
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        run.freeze_split(work / 'cases', inputs, protected)
        for entry, i, order, pair in schedule(index, args.paired, stages):
            case, spec = inputs[i], manifest[i]
            for position, stage in enumerate(order, start=1):
                binary = build / (stage + '-' + entry)
                solver = dict(command=[str(binary)], files={})
                group = run.evaluate(solver, [case], checker, protected, work, args)
                if not group['eligible']:
                    raise ValueError((entry, stage, spec['name'], group['rejection']))
                row = group['cases'][0]
                if row['name'] != spec['name']:
                    raise ValueError('Mismatched input')
                yield dict(**({'pair': pair} if pair else {}), build=index, entry=entry, stage=stage, order=position,
                           split=spec['split'], name=row['name'], family=row['family'],
                           claim=row['claim'], sense=row['sense'], checked_objective=row['checked_objective'],
                           absolute_gap=row['absolute_gap'], reference_error=row.get('reference_error'),
                           median_seconds=row['median_seconds'], samples_seconds=json.dumps(row['samples_seconds']),
                           semantic_sha256=spec['semantic_sha256'], binary_sha256=protected[str(binary)],
                           checker_sha256=protected[str(checker)])
        print('Verified build', index, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('builds', type=Path, nargs=2)
    parser.add_argument('--benchmark-cache', type=Path, default=run.CACHE)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--paired', action='store_true', help='six interleaved predecessor/candidate CLI pairs per case')
    parser.set_defaults(corpus='combined', cases_per_split=None, repeats=5, timeout=30)
    args = parser.parse_args()
    if args.paired:
        args.repeats = 1
    builds = [b.resolve() for b in args.builds]
    manifests = [json.loads((b / 'manifest.json').read_text()) for b in builds]
    if builds[0] == builds[1] or any(manifests[0][field] != manifests[1][field]
                                      for field in ('original', 'baseline', 'candidate')):
        raise ValueError('Supply separate builds of the same three sources')
    with args.output.open('x', newline='') as out:
        writer = None
        for index, build in enumerate(builds, 1):
            for record in measure(build, index, args):
                if writer is None:
                    writer = csv.DictWriter(out, fieldnames=list(record), lineterminator='\n')
                    writer.writeheader()
                writer.writerow(record)
