"""Rebuild the paired quality and timing table from archived RSI trials.

Counts cover whole panels. Timings use the same models for every engine in a
panel, requiring four verified optima per engine, or four checked points per
engine for peer comparisons. A time-limited peer can return a checked point.
These are completion times, not time to first solution or to equal quality.

The two clocks cover solver processes and external checks. Checks in v6–v10
include point validation and, for our methods, evidence handling and replay.
Compute solve + check within each attempt before taking any medians. Take
the median over attempts per model, then report the median and nearest-rank
90th percentile over models. Existing round audits handle certificate replay.
"""
import argparse
from collections import defaultdict
import csv
from decimal import Decimal
import gzip
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from statistics import median
from typing import NamedTuple

DOCS = Path(__file__).resolve().parents[3] / 'docs'
OUTPUT = DOCS / 'rsi-history/quality-time.csv'
V5_SHA256 = 'cb3d8f5f4552a9bbc63c8d327df8b288ea685f8fc2c73d4dda714a44007cedd4'
PEERS = ('copt', 'highs')
NETLIB = ('netlib7', 'prior3', 'new17')
# Panel, source run, engines, selected strata, original summary key.
PANELS = (
    ('v5', 'v5', ('v4', 'v5'), ('independent', 'correlated', 'subset'), 'fresh.overall'),
    ('v6', 'v6', ('v5', 'v6'), NETLIB, 'panels.netlib27'),
    ('v7', 'v7', ('v6', 'v7'), ('cover', 'packing', 'residual'), 'generated'),
    ('v8', 'v8', ('v7', 'v8'), ('fresh',), 'fresh'),
    ('v9', 'v9', ('v6', 'v9'), ('sparse', 'dense'), 'panels.synthetic60'),
    ('v10', 'v10', ('v8', 'v10'), ('fresh',), 'fresh'),
    ('v10-stress', 'v10/stress', ('v8', 'v10'), ('stress',), 'stress'),
    ('v9-netlib', 'v9', ('v9', *PEERS), NETLIB, 'panels.netlib27'),
    ('v10-miplib', 'v10', ('v8', 'v10', *PEERS), ('public',), 'public'),
)


class Trial(NamedTuple):
    repeat: int
    checked: bool
    proved: bool
    reported: bool
    solve: Decimal
    check: Decimal


def archive(folder):
    """Normalize the v5 two-build CSV and later per-attempt JSON journals."""
    scores = json.loads((folder / 'summary.json').read_bytes())
    groups = defaultdict(list)
    if folder.name == 'rsi-v5':
        raw = (folder / 'paired.csv').read_bytes()
        if sha256(raw).hexdigest() != V5_SHA256:
            raise ValueError('Changed v5 measurements')
        strata = {}
        for r in csv.DictReader(StringIO(raw.decode('ascii'))):
            name = r['model_sha256']
            strata[name] = r['family']
            repeat = (int(r['build']) - 1) * 2 + int(r['repeat'])
            proved = r['outcome'] == 'exact_integer_optimal'
            checked = proved or r['outcome'] == 'exact_feasible'
            groups[name, r['engine']].append(Trial(
                repeat, checked, proved, False, Decimal(r['solve_us']) / 1000,
                Decimal(r['check_us']) / 1000))
    else:
        models = json.loads((folder / 'protocol.json').read_bytes())['models']
        strata = {k: v.get('panel', v.get('family')) for k, v in models.items()}
        journal = folder / 'trials.jsonl.gz'
        raw = journal.read_bytes()
        if sha256(raw).hexdigest() != scores['files'][journal.name]:
            raise ValueError('Changed measurements in ' + str(folder))
        for line in gzip.decompress(raw).splitlines():
            r = json.loads(line, parse_float=Decimal)
            name = r['name']
            if r['mps_sha256'] != models[name]['mps_sha256']:
                raise ValueError('Input changed for ' + name)
            checked = 'checked_objective' in r
            proved = r.get('claim') in ('exact_optimal', 'exact_integer_optimal')
            if proved and (not checked or not r.get('proof_sha256')):
                raise ValueError('Missing proof or point for ' + name)
            groups[name, r['engine']].append(Trial(
                r['repeat'], checked, proved, r['status'] == 'optimal',
                r['elapsed_s'] * 1000, r['check_s'] * 1000))
    return scores, strata, groups


def summarize(panel, engines, names, groups):
    """Use all four repeats for eligibility. Keep the denominator for quality."""
    criterion = 'checked' if any(e in PEERS for e in engines) else 'proved'
    common = set(names)
    results = []
    for engine in engines:
        checked, proved, reported = set(), set(), set()
        for name in names:
            runs = groups.get((name, engine), ())
            if sorted(r.repeat for r in runs) != [1, 2, 3, 4]:
                raise ValueError(f'Incomplete repeats for {panel} {name} {engine}')
            if any(not t.is_finite() or t < 0 for r in runs for t in (r.solve, r.check)):
                raise ValueError('Invalid elapsed time')
            if all(r.checked for r in runs):
                checked.add(name)
                if all(r.proved for r in runs):
                    proved.add(name)
            if all(r.reported for r in runs):
                reported.add(name)
        common &= checked if criterion == 'checked' else proved
        results.append(dict(panel=panel, engine=engine, criterion=criterion, n=len(names),
                            checked=len(checked), proved=None if engine in PEERS else len(proved),
                            reported_optimal=len(reported) if engine in PEERS else None))

    if not common:
        raise ValueError('No common models for ' + panel)
    for row in results:
        row['common'] = len(common)
        samples = [groups[name, row['engine']] for name in common]
        for field, elapsed in (('solve', lambda r: r.solve), ('check', lambda r: r.check),
                               ('total', lambda r: r.solve + r.check)):
            values = sorted(median(elapsed(r) for r in runs) for runs in samples)
            p90 = values[(9 * len(values) - 1) // 10]
            row[field + '_ms'] = float(round(median(values), 3))
            row[field + '_p90_ms'] = float(round(p90, 3))
    return results


def rows(docs=DOCS):
    """Return numeric rows and reconcile all quality counts with the published scores."""
    records, loaded = [], {}
    for panel, source, engines, include, key in PANELS:
        if source not in loaded:
            loaded[source] = archive(docs / ('rsi-' + source))
        scores, strata, groups = loaded[source]
        for part in key.split('.'):
            scores = scores[part]
        names = {name for name, group in strata.items() if group in include}
        for row in summarize(panel, engines, names, groups):
            score = scores[row['engine']]
            if (row['n'] != scores['n'] or row['proved'] != score.get('proved')
                    or row['checked'] != score.get('checked', score.get('feasible'))
                    or row['reported_optimal'] != score.get('reported_optimal', score.get('native_optimal'))):
                raise ValueError('Quality count differs from archive for ' + panel)
            records.append(row)
    return records


def csv_bytes(records):
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=records[0].keys(), lineterminator='\n')
    writer.writeheader()
    for row in records:
        writer.writerow({k: f'{v:.3f}' if k.endswith('_ms') else v for k, v in row.items()})
    return output.getvalue().encode('ascii')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Compare with the published CSV')
    args = parser.parse_args()
    data = csv_bytes(rows())
    if args.check:
        if OUTPUT.read_bytes() != data:
            raise SystemExit('Stale timing data. Run python3 tools/rsi/reports/timing.py')
    else:
        OUTPUT.write_bytes(data)
    print('Verified' if args.check else 'Wrote', OUTPUT.name)
