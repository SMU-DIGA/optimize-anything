#!/usr/bin/env python3
"""Replay the frozen J30 searches on the 432 replicates outside the original panel.

The unit is one J30 instance. Run one shared search seed per instance. Compare
incumbents at matched prefixes of a single 64-construction trajectory per method.
No objective reference goes into search, stopping, verification or propagation.
Use --fetch on first use, --check for a full rerun, --audit for witness replay.
"""
import argparse
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
from random import Random
from statistics import fmean
from unittest.mock import patch
from zipfile import ZipFile

from registry import require
import schedule_audit
from schedule_propagation import tighten
import track_schedule as schedule

OUT = Path(__file__).resolve().parents[2] / 'docs/rsi-validation'
BUDGETS = (1, 4, 16, 64)
GROUPS = range(1, 49)
REPLICATES = range(2, 11)
DRAWS = 10000
BOOT_SEED = 20261214
METHODS = ('restart', 'lns')


def cases(source):
    archive = schedule._source(source, 'j30.sm.zip')
    table = schedule._source(source, 'j30.opt').decode('ascii').splitlines()[20:]
    refs = {(int(g), int(i)): int(obj) for g, i, obj, _ in map(str.split, table)}
    keys = {(g, i) for g in GROUPS for i in range(1, 11)}
    require(len(table) == len(keys) and refs.keys() == keys, 'Incomplete J30 references')
    names = {f'j30{g}_{i}.sm' for g, i in keys}
    with ZipFile(BytesIO(archive)) as z:
        require(len(z.namelist()) == len(keys) and set(z.namelist()) == names, 'Bad J30 panel')
        for g in GROUPS:
            for i in REPLICATES:
                name = f'j30{g}_{i}'
                seed = 10000 + g * 100 + i
                model = schedule._parse_j30(z.read(name + '.sm'), seed)
                yield dict(name=name, group=g, replicate=i, seed=seed), model, refs[g, i]


def trajectory(model, method):
    """Observe each original construction and verify even discarded schedules."""
    serial = schedule._serial
    count, best, saved = 0, None, {}

    def observe(*args):
        nonlocal count, best
        starts = serial(*args)
        schedule.verify(model, dict(starts=starts))
        count += 1
        # Original LNS accepts ties. Restarts keep the earliest equal incumbent.
        if best is None or starts[-1] < best[-1] or (method == 'lns' and starts[-1] == best[-1]):
            best = starts.copy()
        if count in BUDGETS:
            saved[count] = best
        return starts

    search = {'restart': schedule_audit.restarts, 'lns': schedule.solve}[method]
    with patch.object(schedule, '_serial', observe):
        final = search(model)
    require(count == BUDGETS[-1] and final == dict(starts=best), 'Search trace mismatch')
    return saved


def compare(info, model, reference, traces):
    """Independently check each retained witness. Bound uses only the common start."""
    first = traces['restart'][1]
    require(first == traces['lns'][1], 'Different initial schedules')
    lower = int(schedule.verify(model, dict(starts=first))['bound'])
    propagated = tighten(model, lower, first[-1])
    require(lower <= propagated <= reference, 'Lower bound contradicts PSPLIB optimum')
    previous = dict.fromkeys(METHODS, first[-1])
    for budget in BUDGETS:
        starts = {k: traces[k][budget] for k in METHODS}
        for k in METHODS:
            value = int(schedule.verify(model, dict(starts=starts[k]))['objective'])
            require(reference <= value <= previous[k], 'Contradiction or degrading incumbent')
            previous[k] = value
        a, b = previous['restart'], previous['lns']
        yield dict(**info, constructions=budget, restart=a, lns=b,
                   lns_result='win' if b < a else 'loss' if b > a else 'tie',
                   reference=reference, initial_bound=lower, propagated_bound=propagated,
                   restart_starts=' '.join(map(str, starts['restart'])),
                   lns_starts=' '.join(map(str, starts['lns'])))


def evaluate(source, audit=None):
    if audit is not None:
        reader = csv.DictReader(StringIO(audit))
    for info, model, ref in cases(source):
        if audit is None:
            traces = {k: trajectory(model, k) for k in METHODS}
        else:
            traces = {k: {} for k in METHODS}
            for b in BUDGETS:
                row = next(reader, None)
                require(row and row['name'] == info['name'] and row['constructions'] == str(b),
                        'Missing, reordered or substituted instance or budget')
                for k in METHODS:
                    traces[k][b] = list(map(int, row[k + '_starts'].split()))
        yield from compare(info, model, ref, traces)
    if audit is not None:
        require(next(reader, None) is None, 'Trailing schedule rows')


def interval(deltas):
    """95% percentile interval on paired changes, resampling entire J30 groups."""
    means = [fmean(deltas[g]) for g in GROUPS]
    rng = Random(BOOT_SEED)
    draws = sorted(fmean(rng.choices(means, k=len(means))) for _ in range(DRAWS))
    return draws[DRAWS // 40], draws[-1 - DRAWS // 40]


def summarize(rows):
    for budget in BUDGETS:
        panel = [r for r in rows if r['constructions'] == budget]
        require([(r['group'], r['replicate']) for r in panel] ==
                [(g, i) for g in GROUPS for i in REPLICATES], 'Incomplete schedule grid')
        counts = [sum(r['lns_result'] == v for r in panel) for v in ('win', 'tie', 'loss')]
        stats = dict(constructions=budget, n=len(panel), wins=counts[0], ties=counts[1], losses=counts[2])
        for k in METHODS:
            stats[k + '_matches'] = sum(r[k] == r['reference'] for r in panel)
            stats[k + '_proved'] = sum(r[k] == r['propagated_bound'] for r in panel)
            gap = fmean(100 * (r[k] - r['reference']) / r['reference'] for r in panel)
            stats[k + '_gap_pct'] = f'{gap:.6f}'
        deltas = {g: [] for g in GROUPS}
        for r in panel:
            deltas[r['group']].append(100 * (r['restart'] - r['lns']) / r['reference'])
        lo, hi = interval(deltas)
        gain = fmean(fmean(v) for v in deltas.values())
        yield dict(**stats, gain_pp=f'{gain:.6f}', gain_low_pp=f'{lo:.6f}', gain_high_pp=f'{hi:.6f}')


def csv_text(rows):
    stream = StringIO()
    writer = csv.DictWriter(stream, list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def artifacts(rows):
    files = {'schedule.csv': csv_text(rows), 'schedule-summary.csv': csv_text(list(summarize(rows)))}
    scripts = ['track_schedule.py', 'schedule_audit.py', 'schedule_propagation.py']
    meta = dict(
        benchmark='PSPLIB J30 single-mode RCPSP',
        groups=[1, 48], replicates=[2, 10], excluded='Replicate 1 in each group used in development',
        seed='10000 + 100 * group + replicate, paired across methods', constructions=BUDGETS,
        primary_endpoint='Mean excess makespan over published optimum at 64 constructions',
        curve='Matched search prefixes, no wall-clock matching. Both start with the serial schedule.',
        gap_pct='100 * (makespan - published optimum) / published optimum, averaged over 432 cases',
        gain_pp='Paired restart gap minus LNS gap in percentage points. Positive favors LNS.',
        interval='Pointwise 95% percentile bootstrap, 48 paired groups with replacement, '
                 '9 replicates per group, sorted draws at zero-based indices 250 and 9749',
        bootstrap_draws=DRAWS, bootstrap_seed=BOOT_SEED,
        proved='Checked feasible makespan equals the propagated lower bound from the common first schedule',
        sources=[dict(url=schedule.SOURCE + url, sha256=h) for url, h in schedule.FILES.values()],
        algorithm_sha256={f: sha256(Path(__file__).with_name(f).read_bytes()).hexdigest() for f in scripts},
        result_sha256={f: sha256(data.encode()).hexdigest() for f, data in files.items()})
    files['schedule.json'] = json.dumps(meta, indent=2, sort_keys=True) + '\n'
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=schedule_audit.PANEL)
    parser.add_argument('--output', type=Path, default=OUT)
    parser.add_argument('--fetch', action='store_true', help='Download missing hash-pinned PSPLIB files')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--check', action='store_true', help='Run both searches and compare every output')
    action.add_argument('--audit', action='store_true', help='Check saved witnesses and tables without search')
    args = parser.parse_args()
    if args.fetch:
        schedule.download(args.source)
    audit = (args.output / 'schedule.csv').read_text() if args.audit else None
    files = artifacts(list(evaluate(args.source, audit)))
    if args.check or args.audit:
        for name, data in files.items():
            require((args.output / name).read_bytes() == data.encode(), f'Changed report {name}')
    else:
        args.output.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            (args.output / name).write_bytes(data.encode())
    print(files['schedule-summary.csv'], end='')


if __name__ == '__main__':
    main()
