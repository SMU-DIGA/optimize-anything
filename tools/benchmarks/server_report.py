"""Score a complete rsi-final-4 journal. An incomplete or unfit session scores nothing.

Every OA certificate is replayed from the staged original input by the Python
checker, apart from the CLI verification made at collection. A claim counts
for a model only when it holds in every repeat. Rules: scoring in
docs/benchmarks/server/protocol.json.
"""
import argparse
from collections import Counter
import csv
from fractions import Fraction as F
from io import StringIO
from math import comb, exp, fsum, log
from pathlib import Path

from . import final_catalog as c, final_report as fr
from .final_corrections import corrected
from .final_runner import file_sha
from .peers import decode, require
from .server_runner import PROTOCOL, TIERS, Journal, population

METRICS = ('feasible', 'bounded', 'within_1pct', 'optimal', 'infeasible', 'near_reference', 'reference_10pct')
CLAIMS = ('feasible', 'bounded', 'optimal', 'infeasible')
PROOFS = ('optimal', 'infeasible')
STABLE = F(7, 10)
SPEED = 0.15
ALPHA = 0.05


def summarize(row, engine, runs, cap):
    """Worst objective and weakest bound over the repeats of one arm."""
    statuses, points, bounds, times = zip(*runs)
    u = max(points) if None not in points else None
    l = min(bounds) if None not in bounds else None
    tol = fr.TOL if engine == 'highs' else 0
    for x in points:
        if x is not None:
            require(not fr.INF.intersection(statuses) and
                    all(y is None or y <= x + tol*max(1, abs(x)) for y in bounds),
                    'Contradictory outcomes for ' + row['name'])
    optimal = all(s in fr.OPT for s in statuses)
    infeasible = all(s in fr.INF for s in statuses)
    gap = None if l is None or u is None else max(0, u - l)/max(1, abs(u))
    away = None
    if u is not None and row['reference_kind'] in fr.VALUES:
        ref = F(row['reference'])
        away = (u - ref)/max(1, abs(ref))
    finished = optimal or infeasible
    return dict(statuses=list(statuses), elapsed_ns=list(times), objective=u, bound=l, gap=gap,
                feasible=u is not None, bounded=l is not None,
                within_1pct=gap is not None and gap <= F(1, 100), optimal=optimal, infeasible=infeasible,
                near_reference=away is not None and away <= F(1, 100),
                reference_10pct=away is not None and away <= F(1, 10),
                # Stable: every repeat of a terminated claim ended within 70% of the limit.
                stable=finished and max(times) <= STABLE*cap,
                charged_ns=sum(ns if s in fr.OPT | fr.INF else cap for s, ns in zip(statuses, times)))


def sign_test(gained, lost):
    """Exact two-sided binomial test on the discordant models."""
    n, k = gained + lost, max(gained, lost)
    if not n:
        return 1.0
    tail = sum(comb(n, i) for i in range(k, n + 1))/2**n
    return min(1.0, 2*tail)


def geomean(entries, repeats, cap):
    mean = fsum(log((e['charged_ns']/repeats + fr.SHIFT)/1e9) for e in entries)/len(entries)
    return round((exp(mean)*1e9 - fr.SHIFT)/1e6)


def protocols(tier):
    """Digests of the protocol texts whose rules for this tier are the current ones.

    An amendment that names other tiers leaves this one unchanged, so a journal
    that follows the text before it can still be scored.
    """
    out = [file_sha(PROTOCOL)]
    for change in reversed(decode(PROTOCOL.read_bytes())['amended']):
        if tier in change.get('tiers', (tier,)):
            break
        out.append(change['previous_sha256'])
    return out


def load(journal_path, inputs, checker):
    journal = Journal(journal_path)
    records = journal.records
    require(records and records[0]['kind'] == 'session', 'Missing session record')
    head = records[0]
    registration = head['registration']
    require(registration['protocol_sha256'] in protocols(registration['tier']), 'Journal follows another protocol')
    require(records[-1]['kind'] == 'end' and records[-1]['verdict'] == 'complete',
            'Session is incomplete or unfit. Nothing is published.')
    tier = TIERS[registration['tier']]
    rows, panel = population(registration['track'], registration['tier'])
    models = corrected(rows + panel)
    cap = tier['wall']*10**9
    first = {}
    for record in records:
        if record['kind'] == 'block' and record['valid']:
            first.setdefault((record['model'], record['repeat']), record)
    require(len(first) == len(models)*tier['repeats'], 'Missing blocks')
    entries = []
    with fr.verifier(checker) as verify:
        for m, row in enumerate(models):
            data = None

            def replay(proof):
                nonlocal data
                if data is None:
                    data = (inputs/f'{m:05}.mps').read_bytes()
                    require(fr.digest(data) == row['sha256'], 'Stale staged input')
                return verify(data, proof)

            arms = {arm: [] for arm in tier['arms']}
            cores = []
            for r in range(tier['repeats']):
                record = first[m, r]
                require(record['sha256'] == row['sha256'] and sorted(record['order']) == sorted(tier['arms']),
                        'Misidentified block')
                cores.append(record['cpu'])
                for result in record['arms']:
                    run, engine = result['run'], result['engine']
                    if run['elapsed_ns'] is None:
                        # The arm wrapper failed. Charge it as an error at the limit.
                        arms[result['arm']].append(('error', None, None, cap))
                        continue
                    trial = dict(run, suite=row['suite'], name=row['name'], sha256=row['sha256'],
                                 engine=engine, repeat=r)
                    arms[result['arm']].append(fr.trial(trial, row, r, engine, replay, cap, True))
            require(len(set(cores)) == len(cores), 'Repeats shared a core')
            entry = dict(model=m, role=row['role'], suite=row['suite'], name=row['name'],
                         reference_kind=row['reference_kind'], reference=row['reference'])
            for arm, runs in arms.items():
                entry[arm] = summarize(row, 'highs' if arm == 'highs' else 'oa', runs, cap)
            entries.append(entry)
    return head, records, entries, tier, cap


def compare(entries, new, old, twin):
    """Counts, noise floor and discordant models of one arm against another."""
    out = {}
    for metric in METRICS:
        gained = [e['name'] for e in entries if e[new][metric] and not e[old][metric]]
        lost = [e['name'] for e in entries if e[old][metric] and not e[new][metric]]
        floor = sum(e[old][metric] != e[twin][metric] for e in entries) if twin else None
        net = len(gained) - len(lost)
        p = sign_test(len(gained), len(lost))
        out[metric] = dict(candidate=sum(e[new][metric] for e in entries),
                           baseline=sum(e[old][metric] for e in entries),
                           baseline_twin=sum(e[twin][metric] for e in entries) if twin else None,
                           gained=gained, lost=lost, net=net, noise_floor=floor, sign_test_p=p,
                           increase=twin is not None and net > floor,
                           significant=twin is not None and net > floor and p < ALPHA)
    return out


def regressions(entries, panel):
    """Claims of the baseline that the candidate lost.

    A proof is stable when every baseline repeat ended within 70% of the limit.
    On the panel a plan or bound is stable when the baseline and its twin both
    hold it in every repeat.
    """
    found = []
    for e in entries:
        for claim in CLAIMS:
            if e['baseline'][claim] and not e['candidate'][claim]:
                if claim in PROOFS:
                    stable = e['baseline']['stable']
                else:
                    stable = bool(e['baseline_twin'][claim])
                fails = stable and (claim in PROOFS or panel)
                found.append(dict(name=e['name'], suite=e['suite'], claim=claim, stable=stable,
                                  fails_acceptance=fails))
    return found


def objectives(entries, a, b):
    count = Counter()
    for e in entries:
        u, v = e[a]['objective'], e[b]['objective']
        if u is None or v is None:
            count['neither' if u is v else b + '_only' if u is None else a + '_only'] += 1
        else:
            count['tie' if abs(u - v) <= fr.TOL*max(1, abs(u), abs(v)) else a if u < v else b] += 1
    return dict(count)


def report(journal_path, inputs, checker):
    head, records, entries, tier, cap = load(journal_path, inputs, checker)
    registration = head['registration']
    track = [e for e in entries if e['role'] == 'track']
    panel = [e for e in entries if e['role'] == 'panel']
    blocks = [r for r in records if r['kind'] == 'block']
    summary = dict(protocol='rsi-final-4', registration_sha256=head['registration_sha256'],
                   journal_sha256=file_sha(journal_path), track=registration['track'], tier=registration['tier'],
                   candidate=registration['candidate'], baseline=registration['baseline'],
                   models=len(track), panel_models=len(panel), wall_seconds=tier['wall'],
                   repeats=tier['repeats'], pool=[core['cpu'] for core in head['pool']] +
                   [r['core']['cpu'] for r in records if r['kind'] == 'join'],
                   tolerance=registration['tolerance'],
                   blocks=dict(attempts=len(blocks), invalid=sum(not b['valid'] for b in blocks)))
    arms = tier['arms']
    summary['counts'] = {arm: dict({m: sum(e[arm][m] for e in track) for m in METRICS},
                                   unresolved=sum(not (e[arm]['optimal'] or e[arm]['infeasible']) for e in track),
                                   stable_proofs=sum(e[arm]['stable'] for e in track),
                                   shifted_geomean_ms=geomean([e[arm] for e in track], tier['repeats'], cap))
                         for arm in arms}
    if 'baseline' in arms:
        twin = 'baseline_twin'
        summary['comparison'] = compare(track, 'candidate', 'baseline', twin)
        summary['regressions'] = regressions(track, False)
        summary['panel_regressions'] = regressions(panel, True)
        summary['objectives_vs_baseline'] = objectives(
            [e for e in track], 'candidate', 'baseline')
        summary['objectives_twin_vs_baseline'] = objectives(track, 'baseline_twin', 'baseline')
        t = {arm: summary['counts'][arm]['shifted_geomean_ms'] for arm in arms}
        ratio = t['candidate']/t['baseline'] - 1
        noise = t['baseline_twin']/t['baseline'] - 1
        summary['time'] = dict(candidate_vs_baseline=ratio, twin_vs_baseline=noise,
                               claim=('faster' if ratio < 0 else 'slower')
                               if abs(ratio) >= SPEED and abs(ratio) > abs(noise) else 'none')
        primary = registration['primary_metrics']
        failures = [r for r in summary['regressions'] + summary['panel_regressions'] if r['fails_acceptance']]
        summary['acceptance'] = dict(
            primary={m: summary['comparison'][m]['increase'] for m in primary},
            failing_regressions=failures,
            accepted=not failures and all(summary['comparison'][m]['increase'] for m in primary))
    summary['objectives_vs_highs'] = objectives(track, 'candidate', 'highs')
    output = StringIO()
    writer = None
    for e in entries:
        flat = {k: e[k] for k in ('role', 'suite', 'name', 'reference_kind', 'reference')}
        for arm in arms:
            for key, value in e[arm].items():
                flat[f'{arm}_{key}'] = ' '.join(map(str, value)) if isinstance(value, list) else value
        if writer is None:
            writer = csv.DictWriter(output, list(flat), lineterminator='\n')
            writer.writeheader()
        writer.writerow(flat)
    return summary, output.getvalue().encode()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--journal', type=Path, required=True)
    parser.add_argument('--inputs', type=Path, required=True, help='Staged inputs of the session')
    parser.add_argument('--checker', type=Path, required=True, help='Trusted local OA CLI executable')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    summary, table = report(args.journal, args.inputs, args.checker)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, data in (('summary.json', c.formatted(summary)), ('results.csv', table)):
        (args.output/name).write_bytes(data)
    print(c.formatted({k: summary[k] for k in ('counts', 'acceptance', 'blocks') if k in summary}).decode(), end='')


if __name__ == '__main__':
    main()
