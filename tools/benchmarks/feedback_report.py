"""Rebuild per-case feedback from checked evidence. Never pool across problem families."""
from collections import Counter
import csv
from fractions import Fraction
import gzip
from io import StringIO
import re

from . import feedback as f, final_report, final_runner
from .peers import decode, require

OPTIMAL = {'exact_optimal', 'exact_integer_optimal', 'exact_convex_quadratic_optimal'}
INFEASIBLE = {'exact_infeasible', 'exact_integer_infeasible'}
FAILURES = final_report.FAILURES['oa']


def check_record(t, case, expected, path, replay_mps, binaries, python, env, research):
    repeat, engine = expected
    require(isinstance(t, dict) and set(t) == final_report.FIELDS and
            all(t[k] == case[k] for k in ('suite', 'name', 'sha256')) and
            type(t['repeat']) is int and (t['repeat'], t['engine']) == expected,
            'Missing, reordered or misidentified trial')
    status, proof, ns = t['status'], t['proof'], t['elapsed_ns']
    cap = f.WALL * 10**9
    require(type(status) is str and type(ns) is int and ns > 0
            and (ns >= cap if status == 'wall_limit' else ns <= cap),
            'Inconsistent trial time')
    if status in FAILURES:
        require(proof is t['objective'] is t['bound'] is None, 'Result attached to failure')
        return
    if case['format'] == 'mps':
        final_report.trial(dict(t, engine='oa'), case, repeat, 'oa',
                           lambda bundle: replay_mps(path.read_bytes(), bundle), cap)
        return
    if case['format'] == 'json':
        checked = f.feedback_native.verify(path, proof, binaries['checker'])
    else:
        values = research.verify(case, path, proof, python, engine=engine, repeat=repeat, env=env)
        checked = ('verified_point', values['objective'], values['bound'])
    require(checked == (status, t['objective'], t['bound']), 'Replayed result differs from journal')


def paired(runs, sense):
    """Both repeats must support the endpoint. Retain each failure and the weaker bound."""
    def endpoint(key, worst):
        values = [r[key] for r in runs]
        if None in values:
            return None
        return worst(values, key=Fraction)

    statuses = [r['status'] for r in runs]
    point = endpoint('objective', max if sense == 'min' else min)
    bound = endpoint('bound', min if sense == 'min' else max)
    gap = None
    if point is not None and bound is not None:
        gap = float(abs(Fraction(point) - Fraction(bound)) / max(1, abs(Fraction(point))))
    return dict(statuses='|'.join(statuses), objective=point, bound=bound, relative_gap=gap,
                optimal=all(s in OPTIMAL for s in statuses),
                infeasible=all(s in INFEASIBLE for s in statuses),
                elapsed_ms_1=runs[0]['elapsed_ns']/1e6, elapsed_ms_2=runs[1]['elapsed_ns']/1e6)


def change(old, new, minimize):
    if old is None or new is None:
        return 'missing' if old is new else 'lost' if new is None else 'gained'
    a, b = Fraction(old), Fraction(new)
    if a == b:
        return 'same'
    return 'improved' if (b < a) == minimize else 'worse'


def compare(case, records, research=f.feedback_research):
    minimize = case['sense'] == 'min'
    before, after = [[r for r in records if r['engine'] == e] for e in f.ENGINES]
    a, b = paired(before, case['sense']), paired(after, case['sense'])
    methods = (research.methods(case['track']) if case['format'] == 'research'
               else dict(baseline='baseline_cli', candidate='candidate_cli'))
    row = {k: case[k] for k in ('track', 'suite', 'name', 'sha256', 'sense',
                                'reference_kind', 'reference')}
    if 'size_band' in case:
        row.update({k: case[k] for k in ('size_band', 'size', 'difficulty', 'boundary', 'reason')})
    for engine, values in zip(f.ENGINES, (a, b)):
        point = values['objective']
        distance = None
        if point is not None and case['reference']:
            ref = Fraction(case['reference'])
            distance = float((Fraction(point)-ref) * (1 if minimize else -1) / max(1, abs(ref)))
        values.update(method=methods[engine], reference_gap=distance)
        row.update({engine+'_'+k: v for k, v in values.items()})

    # Keep the per-seed direction even when the worse endpoint masks a reversal.
    for k, lower in [('objective', minimize), ('bound', not minimize)]:
        row[k+'_change'] = change(a[k], b[k], lower)
        row[k+'_by_repeat'] = '|'.join(change(x[k], y[k], lower)
                                        for x, y in zip(before, after, strict=True))
    flags = []
    for k in ('optimal', 'infeasible'):
        if a[k] != b[k]:
            flags.append(k + ('_gained' if b[k] else '_lost'))
    for k in ('objective', 'bound'):
        delta = row[k+'_change']
        if delta not in ('same', 'missing'):
            flags.append(k+'_'+delta)
        if len(set(row[k+'_by_repeat'].split('|'))) > 1:
            flags.append(k+'_mixed')
    points = [Fraction(t['objective']) for t in records if t['objective'] is not None]
    bounds = [Fraction(t['bound']) for t in records if t['bound'] is not None]
    states = {t['status'] for t in records}
    if (points and (states & INFEASIBLE or case['reference_kind'] == 'infeasible')
            or states & INFEASIBLE and case['reference_kind'] in ('optimal', 'feasible')
            or points and bounds and (min(points) < max(bounds) if minimize else max(points) > min(bounds))):
        flags.append('conflict')
    if states & {'invalid_proof', 'error'}:
        flags.append('check_failure')
    kind = case['reference_kind']
    if kind in ('optimal', 'rounded_optimum', 'feasible'):
        ref = Fraction(case['reference'])
        tol = final_report.TOL * max(1, abs(ref))
        direction = 1 if minimize else -1
        differs = any(t['status'] in OPTIMAL and abs(Fraction(t['objective']) - ref) > tol
                      for t in records)
        if kind == 'rounded_optimum':
            if differs:
                flags.append('reference_differs')
        elif (kind == 'optimal' and (differs or any(direction * (ref - p) > tol for p in points))
              or any(direction * (v - ref) > tol for v in bounds)):
            flags.append('reference_conflict')
    row['time_ratio'] = None
    same_proof = (a['optimal'] and b['optimal'] and len(set(points)) == 1
                  or a['infeasible'] and b['infeasible'])
    if same_proof and not case.get('boundary') and not {'conflict', 'reference_conflict'}.intersection(flags):
        row['time_ratio'] = sum(t['elapsed_ns'] for t in after) / sum(t['elapsed_ns'] for t in before)
    row['flags'] = '|'.join(flags)
    return row


def diagnostics(rows):
    """Keep failure counts per attempt, but endpoint comparisons per model."""
    def paired_count(key):
        return sum(all(r[e+'_'+key] is not None for e in f.ENGINES) for r in rows)

    changes = Counter(flag for r in rows for flag in r['flags'].split('|') if flag)
    failures = {e: dict(Counter(s for r in rows for s in r[e+'_statuses'].split('|')
                                if s in FAILURES)) for e in f.ENGINES}
    return dict(models=len(rows), paired_objectives=paired_count('objective'),
                paired_bounds=paired_count('bound'), cases_by_change=dict(changes),
                failed_attempts=failures)


def by_size(table):
    result = {}
    for band in f.BANDS:
        rows = [r for r in table if r['size_band'] == band]
        if rows:
            result[band] = dict(models=len(rows),
                                ordinary=diagnostics([r for r in rows if not r['boundary']]),
                                limit_probes=diagnostics([r for r in rows if r['boundary']]))
    return result


def summarize(rows, table):
    groups = {}
    for case, row in zip(rows, table, strict=True):
        group = groups.setdefault(case['track'], dict(
            comparison='research_methods' if case['format'] == 'research' else 'cli_builds',
            models=0, changes={}, failures={}))
        group['models'] += 1
        if row['flags']:
            group['changes'][case['name']] = row['flags'].split('|')
        problems = {e: [s for s in row[e+'_statuses'].split('|') if s in FAILURES] for e in f.ENGINES}
        if any(problems.values()):
            group['failures'][case['name']] = problems
    if 'size_band' in rows[0]:
        for track, group in groups.items():
            group['by_size'] = by_size([r for r in table if r['track'] == track])
    return groups


def scorecard(summary):
    """Attach anonymous, per-area observations to a local copy of the proposer input."""
    card = decode((f.ROOT/'docs/scorecard/scorecard.json').read_bytes())
    areas = {}
    for track, group in summary['tracks'].items():
        flags = Counter(flag for changes in group['changes'].values() for flag in changes)
        failures = {e: dict(Counter(status for pair in group['failures'].values()
                                    for status in pair[e])) for e in f.ENGINES}
        areas[track] = dict(comparison=group['comparison'], models=group['models'],
                            cases_by_change=dict(flags), failed_attempts=failures)
        if 'by_size' in group:
            areas[track]['by_size'] = group['by_size']
    card['development_feedback'] = dict(development_only=True, publishable=False,
                                        scope=summary['meta']['scope'], tracks=areas,
                                        archive_sha256=summary['archive_sha256'])
    if 'panel' in summary['meta']:
        for key in ('panel', 'size_band', 'protocol_sha256'):
            card['development_feedback'][key] = summary['meta'][key]
    return card


def report(archive, root, args, env):
    with gzip.open(archive, 'rb') as stream:
        meta = decode(stream.readline())
        require(isinstance(meta, dict), 'Missing journal header')
        count = meta.get('panel', 38)
        require(type(count) is int and count in f.MANIFESTS
                and meta.get('protocol_sha256') == final_runner.file_sha(f.MANIFESTS[count])
                and ('panel' in meta) == (count == 120) and ('size_band' in meta) == (count == 120),
                'Protocol mismatch')
        rows = f.panel(meta.get('scope'), count, meta.get('size_band'))
        environment = meta.get('environment')
        require(isinstance(environment, dict) and environment.get('packages') == f.dependencies(rows)
                and all(isinstance(environment.get(k), str) and environment[k]
                        for k in ('python', 'system', 'machine')), 'Missing or invalid run environment')
        research = f.adapters(count)['research']
        binaries = f.files(args, rows)
        recorded = meta.get('binaries')
        expected = set(binaries) | ({'candidate'} if 'baseline' in binaries else set())
        require(isinstance(recorded, dict) and set(recorded) == expected
                and all(isinstance(v, str) and re.fullmatch('[0-9a-f]{64}', v) for v in recorded.values())
                and all(recorded.get(k) == v for k, v in f.fingerprints(binaries).items()),
                'Changed verifier or executable')
        if any(r['format'] == 'research' for r in rows):
            require(meta.get('research_sources') == f.research_sources(count), 'Research methods changed')
        if args.command == 'replay':
            f.stage(rows, root, count)
        pending = {}
        for line in stream:
            records = decode(line)
            require(isinstance(records, list) and len(records) == 2*f.REPEATS, 'Incomplete case')
            require(isinstance(records[0], dict) and isinstance(records[0].get('sha256'), str),
                    'Missing trial identity')
            key = records[0]['sha256']
            require(key not in pending, 'Duplicate case')
            pending[key] = records
        require(set(pending) == {r['sha256'] for r in rows}, 'Missing or unexpected cases')

    table = []
    with final_report.verifier(binaries.get('baseline')) as replay_mps:
        for index, case in enumerate(rows):
            path = f.source(case, root)
            records = pending[case['sha256']]
            for t, expected in zip(records, f.order(index), strict=True):
                check_record(t, case, expected, path, replay_mps, binaries, args.python, env, research)
            table.append(compare(case, records, research))
    csv_file = StringIO()
    writer = csv.DictWriter(csv_file, fieldnames=list(table[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(table)
    summary = dict(development_only=True, publishable=False, meta=meta, models=len(rows),
                   trials=len(rows)*2*f.REPEATS, archive_sha256=final_runner.file_sha(archive),
                   tracks=summarize(rows, table))
    return summary, csv_file.getvalue()
