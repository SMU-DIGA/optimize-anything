"""Controlled components on v40 development models. No external inputs or wall ranking."""
import argparse
from collections import Counter
from fractions import Fraction as F
import gzip
import json
from pathlib import Path
import sys
from time import monotonic

from . import fresh39, transfer40
from .peers import ROOT, digest, decode, encode, require

sys.path.insert(0, str(ROOT/'tools/rsi'))
from advance import block41, check, refit41
from milp.verify import objective

PUBLIC = ROOT/'docs/rsi-v41'
ARCHIVE = 'ablation-trials.jsonl.gz'
MODES = ('frozen', 'joint', 'refit', 'joint_refit')
LIMITS = dict(blocks=240, solves=1600)


def inputs():
    # The v40 input set has exactly ten mixed models. Use every one, including
    # the model with no v40 incumbent. Neither pure binary panel is eligible.
    blob = (transfer40.PUBLIC/transfer40.JOURNAL).read_bytes()
    require(digest(blob) == 'e490557e26003d62dc8d15fad69edc28d6cdea8757c7721dd7dfe9459f6201ca',
            'Changed v40 application journal')
    initial = {}
    for line in gzip.decompress(blob).splitlines()[1:]:
        row = decode(line)
        if row['engine'] == 'v40':
            proof = row['proof']
            require(initial.setdefault(row['name'], proof) == proof, 'Ambiguous v40 starting point')
    transfer40.frozen()
    for meta, raw, _ in transfer40.generate():
        if not meta['continuous']:
            continue
        p = check.read(raw)
        report = check.replay(raw, initial[meta['name']])
        point = list(map(F, report['solution'])) if report['solution'] else None
        for mode in MODES:
            yield dict(name=meta['name'], sha256=digest(raw), mode=mode), p, point


def collect():
    for task, p, point in inputs():
        stats = dict(blocks=0, changes=0, layers=0, solves=0)
        end = monotonic()+45
        mode = task['mode']
        if mode != 'refit':
            trial = block41.improve(p, point, end, responses=mode != 'frozen',
                                    attempts=LIMITS['blocks'], stats=stats)
            if trial is not None:
                point = trial
        if mode in ('refit', 'joint_refit'):
            trial = refit41.improve(p, point, end, limit=LIMITS['solves'], stats=stats)
            if trial is not None:
                point = trial
        require(monotonic() < end, 'Guard interrupted fixed-work comparison')
        yield dict(task, point=None if point is None else list(map(str, point)), stats=stats)


def report(blob):
    rows = []
    scores = {mode: Counter(models=0, improved=0, added=0, tied=0, missing=0) for mode in MODES}
    for line, (task, p, initial) in zip(gzip.decompress(blob).splitlines(), inputs(), strict=True):
        data = decode(line)
        stats, solution = data['stats'], data['point']
        require(encode(dict(task, stats=stats, point=solution)) == line, 'Unexpected order or model')
        require(set(stats) == {'blocks', 'changes', 'layers', 'solves'}
                and all(type(v) is int and 0 <= v for v in stats.values())
                and all(stats[k] <= limit for k, limit in LIMITS.items())
                and stats['changes'] <= stats['blocks'], 'Invalid counters')
        mode = task['mode']
        if mode == 'refit':
            require(not any(stats[k] for k in ('blocks', 'changes', 'layers')), 'Unexpected blocks')
        if mode in ('frozen', 'joint'):
            require(not stats['solves'], 'Unexpected LP call')
        before = None if initial is None else objective(p, initial)
        after = None
        if solution is not None:
            # The exact checker reconstructs every cost without trusting the runner.
            after = check.canonical(p, dict(point=solution, prices=None))[0]
        require(before is None or (after is not None and after <= before), 'Lost or worse incumbent')
        outcome = ('missing' if after is None else 'added' if before is None else
                   'improved' if after < before else 'tied')
        scores[mode].update(models=1, **{outcome: 1}, **stats)
        rows.append(dict(task, before=before, after=after, outcome=outcome, **stats))
    require(len(rows) == 40, 'Incomplete panel')
    summary = dict(comparisons=scores, limits=LIMITS, trials=len(rows), models=10,
                   archive_sha256=digest(blob),
                   scope='Components from the same v40 endpoints. Same caps per enabled component. '
                         'Combined mode has both budgets. No CLI timing or holdout score.',
                   sources={Path(m.__file__).name: digest(Path(m.__file__).read_bytes())
                            for m in (block41, refit41, sys.modules[__name__])})
    return {'ablation.csv': fresh39.csv_bytes(rows),
            'ablation.json': (json.dumps(summary, sort_keys=True, indent=2)+'\n').encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    task = parser.add_mutually_exclusive_group(required=True)
    task.add_argument('--collect', type=Path)
    task.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if args.collect:
        data = gzip.compress(b''.join(encode(row)+b'\n' for row in collect()), mtime=0)
        outputs = report(data)
        args.collect.mkdir(parents=True, exist_ok=False)
        for name, content in {ARCHIVE: data, **outputs}.items():
            (args.collect/name).write_bytes(content)
    else:
        for name, content in report((PUBLIC/ARCHIVE).read_bytes()).items():
            require((PUBLIC/name).read_bytes() == content, 'Changed '+name)
    print('Verified 40 v41 component trials and all final plans')


if __name__ == '__main__':
    main()
