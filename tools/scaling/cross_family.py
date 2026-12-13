#!/usr/bin/env python3
"""Compare product CLI guarantees on the 45 existing RSI fixtures, with no timing score."""
import argparse
import csv
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rsi'))
import run


def compare(args):
    cases, manifest = run.select_cases(args)
    inputs = cases['train'] + cases['holdout']
    if len(inputs) != 45:
        raise ValueError('expected full combined corpus')
    checker = args.checker.resolve()
    protected = {str(path): run.digest(path) for path in
                 (checker, args.baseline.resolve(), args.candidate.resolve())}
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        run.freeze_split(root / 'cases', inputs, protected)
        scores = []
        for binary in (args.baseline, args.candidate):
            solver = dict(command=[str(binary.resolve())], files={})
            score = run.evaluate(solver, inputs, checker, protected, root, args)
            if not score['eligible']:
                raise ValueError(score['rejection'])
            scores.append(score)
    rows = []
    for spec, old, new in zip(manifest, scores[0]['cases'], scores[1]['cases'], strict=True):
        if not spec['name'] == old['name'] == new['name']:
            raise ValueError('unpaired cases')
        row = dict(name=spec['name'], split=spec['split'], family=old['family'],
                   semantic_sha256=spec['semantic_sha256'], sense=old['sense'])
        for side, result in [('baseline', old), ('candidate', new)]:
            for metric in ('claim', 'checked_objective', 'absolute_gap', 'reference_error'):
                row[side + '_' + metric] = result.get(metric)
        rows.append(row)
    with args.output.open('x', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    if not run.no_regressions(*scores):
        raise ValueError('quality regression, inspect paired CSV')
    print('Checked', len(rows), 'paired models. No evidence or objective regressions.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for opt in ('baseline', 'candidate', 'checker', 'output'):
        parser.add_argument('--' + opt, type=Path, required=True)
    parser.set_defaults(corpus='combined', cases_per_split=None, benchmark_cache=run.CACHE,
                        repeats=1, timeout=10)
    compare(parser.parse_args())
