"""Evaluation scorecard: what the archived public results can tell the next RSI round.

Six problem families by ten feedback dimensions. A cell's state says how complete the measurement
is: `full` when the named research version has it for every timed public model of that family,
`part` when only a subset, an earlier method or a proxy was measured, and `none` otherwise. The
figure inside a cell is the result on that measurement, so a complete cell can still hold a low score.
"""
import csv
from fractions import Fraction as F
import gzip
import json
from pathlib import Path

from rsi.reports import release, routing
from benchmarks import final_catalog
from . import final_standard

DOCS = Path(__file__).resolve().parents[2] / 'docs'
OUTPUT = DOCS / 'scorecard/scorecard.json'
FAMILIES = ('lp', 'mip', 'convex', 'nonconvex', 'combinatorial', 'blackbox')
DIMENSIONS = ('panel', 'quality', 'proof', 'time', 'peers', 'unseen', 'diagnosis',
              'stability', 'soundness', 'scale')
# These two figures count how much was measured. Every other figure is a result.
COVERAGE = ('panel', 'diagnosis')
ENGINES = ('highs', 'copt')
SAME = 1e-6
# Proposed milestone: both measured families complete, plus a frozen public panel with
# solution quality for each of the other four.
TARGET = 2 * len(DIMENSIONS) + 2 * 4


def load(path):
    return json.loads((DOCS / path).read_bytes())


def table(path):
    with (DOCS / path).open(newline='') as stream:
        return list(csv.DictReader(stream))


def journal(path):
    with gzip.open(DOCS / path, 'rb') as stream:
        return [json.loads(line) for line in stream]


def require(ok, message):
    if not ok:
        raise ValueError(message + '. Review tools/project/scorecard.py and both plans')


def cell(state, done=None, total=None):
    return {'state': state, 'done': done, 'total': total}


def items(counts):
    return [{'key': key, 'models': models} for key, models in counts]


def sizes(rows, limits, score):
    """Results by number of variables. The last group has no upper limit when `limits` ends with None."""
    groups, low = [], 0
    for high in limits:
        group = [r for r in rows if low < int(r['variables']) and (high is None or int(r['variables']) <= high)]
        groups.append({'variables': f'{low + 1}–{high}' if high else f'{low + 1}+', 'models': len(group),
                       **{key: sum(test(r) for r in group) for key, test in score.items()}})
        low = high
    require(sum(g['models'] for g in groups) == len(rows), 'A model fell outside the size groups')
    return groups


def peers(family, names):
    """Peer rows by model, from the separate peer run under the same limits."""
    report = load('peers/summary.json')['families'][family]
    by = {}
    for row in table('peers/results.csv'):
        if row['family'] == family:
            by.setdefault(row['name'], {})[row['engine']] = row
    require(set(by) == set(names) and all(set(v) == set(ENGINES) for v in by.values()),
            'Peer panel differs from the timed models')
    covered = sum(any(r['ran'] == '1' for r in by[name].values()) for name in names)
    require(covered == report['covered'], 'Peer coverage disagrees')
    block = {'covered': covered,
             'engines': {e: {k: report['engines'][e][k] for k in
                             ('ran', 'license_limit', 'solved', 'optimal', 'within_1pct', 'below_reference')}
                         for e in ENGINES}}
    return by, block


def linear():
    catalog = table('benchmarks/lp.csv')
    rows = [r for r in table('rsi-v16/results.csv') if r['engine'] == 'v16']
    report = load('rsi-v16/summary.json')
    totals = report['total']['v16']
    require(len(rows) == len(catalog) == totals['n']
            and {r['name'] for r in rows} == {r['name'] for r in catalog}, 'Netlib population changed')
    counts = {k: sum(int(r[k]) for r in rows) for k in ('fresh', 'under_1s', 'proved', 'archived_only')}
    require(all(counts[k] == totals[k] for k in counts)
            and counts['fresh'] + counts['archived_only'] == counts['proved'], 'Netlib proof counts disagree')
    proved = counts['fresh']
    reasons = {}
    for r in rows:
        if r['fresh'] == '0':
            for status in set(r['status'].split('|')) - {'proved', ''}:
                reasons.setdefault(status, set()).add(r['name'])
    failed = len(rows) - proved
    diagnosed = len(set().union(*reasons.values()))
    require(diagnosed == failed, 'Netlib failures and reasons disagree')
    historical = load('benchmarks/summary.json')['families']['lp']['fresh']

    # Peers count as solving a model when the solver reports an optimum on both repeats.
    by, block = peers('lp', [r['name'] for r in rows])
    solved = {name: any(r['optimal'] == '1' for r in group.values()) for name, group in by.items()}
    behind = [r['name'] for r in rows if r['fresh'] == '0' and solved[r['name']]]
    ahead = [r['name'] for r in rows if r['fresh'] == '1' and not solved[r['name']]]
    block['proof_time'] = load('peers/summary.json')['families']['lp']['versus']['highs']['proof_time']

    # Stable means both cold runs ended in the same state with the same exact objective.
    runs = {}
    for trial in journal('rsi-v16/trials.jsonl.gz'):
        result = trial['result']
        runs.setdefault(trial['name'], set()).add((result['v16']['status'], result.get('objective')))
    require(set(runs) == set(solved), 'Netlib journal differs from the results')
    stable = sum(len(outcomes) == 1 for outcomes in runs.values())
    rejected = sum('certificate_failed' in r['status'].split('|') for r in rows)

    groups = sizes(rows, (512, 2048, None), {'proved': lambda r: r['fresh'] == '1',
                                             'under_1s': lambda r: r['under_1s'] == '1'})
    return {
        'version': 'v16', 'library': 'Netlib', 'catalog': len(catalog),
        'cells': {
            'panel': cell('full', len(rows), len(catalog)),
            'quality': cell('full', proved, len(rows)),
            'proof': cell('full', proved, len(rows)),
            # Checkpoints show proof times but no earlier feasible solutions.
            'time': cell('part', counts['under_1s'], len(rows)),
            'peers': cell('full' if block['covered'] == len(rows) else 'part', len(rows) - len(behind), len(rows)),
            'unseen': cell('part', historical['engines']['v9']['proved'], historical['total']),
            'diagnosis': cell('full', diagnosed, failed),
            'stability': cell('full', stable, len(rows)),
            'soundness': cell('full', proved - rejected, proved),
            # One wall limit with a one-second checkpoint. Memory is not recorded.
            'scale': cell('part', groups[-1]['proved'], groups[-1]['models']),
        },
        'feedback': items((key, len(names)) for key, names in sorted(reasons.items())),
        'versus': items([('peer_optimal_no_proof', len(behind)), ('proof_peer_failed', len(ahead))]),
        'peers': block, 'by_size': groups,
        'stages': [{'stage': v, 'median_ms': report['total'][v]['median_ms'],
                    'proved': report['total'][v]['fresh']} for v in ('v9', 'v15', 'v16')],
        'worklist': [{'name': r['name'], 'variables': int(r['variables']), 'constraints': int(r['constraints']),
                      'issues': sorted(set(r['status'].split('|')) - {'proved', ''}),
                      'peer_optimal': solved[r['name']]} for r in rows if r['fresh'] == '0'],
        'fresh': proved, 'archived_only': counts['archived_only'], 'archive_total': counts['proved'],
        'unseen_version': 'v9', 'peer_version': 'v16',
    }


def integer():
    catalog = table('benchmarks/mip.csv')
    rows = [r for r in table('rsi-v19/results.csv') if r['engine'] == 'v19']
    report = load('rsi-v19/summary.json')
    totals = report['total']['v19']
    require(len(rows) == len({r['name'] for r in rows}) == totals['n'], 'MIPLIB panel changed')
    solved = [r for r in rows if r['feasible'] == '1']
    compared = [r for r in solved if r['v38_status'] == 'opt']
    near = sum(r['within_1pct'] == '1' for r in compared)
    optimal = sum(r['optimal'] == '1' for r in rows)
    held_out = [r for r in rows if r['split'] == 'held_out']
    unsolved = [r for r in rows if r['feasible'] == '0']
    stops = sum(bool(r['stop']) for r in unsolved)
    bounded = sum(r['bounded'] == '1' for r in rows)
    certified = sum(bool(r['target_ms']) for r in rows)
    require((len(solved), near, optimal, bounded, certified) ==
            (totals['feasible'], totals['within_1pct'], totals['optimal'], totals['bounded'],
             totals['certified_1pct']), 'MIPLIB rows and summary disagree')

    # The best peer answer is the lower worst-case objective of the two solvers.
    by, block = peers('mip', [r['name'] for r in rows])
    standing, versus = {}, dict.fromkeys(('peer_solution_ours_none', 'peer_better_solution',
                                           'peer_within_1pct_ours_not', 'peer_optimal_ours_unproved',
                                           'peer_infeasible_ours_none', 'ours_better_solution',
                                           'ours_solution_peer_none'), 0)
    for r in rows:
        group = by[r['name']].values()
        answers = [float(p['objective']) for p in group if p['solved'] == '1']
        mine = float(F(r['cost'])) if r['feasible'] == '1' else None
        # v19 has no infeasibility proof, so a peer that reports infeasible on every run concludes more.
        refuted = any(set(p['status'].split('|')) == {'infeasible'} for p in group)
        if answers and mine is None:
            state, key = 'behind', 'peer_solution_ours_none'
        elif refuted and mine is None:
            state, key = 'behind', 'peer_infeasible_ours_none'
        elif mine is not None and not answers:
            state, key = 'ahead', 'ours_solution_peer_none'
        elif mine is None:
            state, key = 'level', None
        else:
            best = min(answers)
            margin = SAME * max(1.0, abs(best))
            state, key = (('behind', 'peer_better_solution') if mine > best + margin else
                          ('ahead', 'ours_better_solution') if mine < best - margin else ('level', None))
        standing[r['name']] = state
        if key:
            versus[key] += 1
        versus['peer_within_1pct_ours_not'] += (r['within_1pct'] == '0' and any(p['within_1pct'] == '1' for p in group))
        versus['peer_optimal_ours_unproved'] += (r['optimal'] == '0' and any(p['optimal'] == '1' for p in group))
    behind = sum(state == 'behind' for state in standing.values())
    block['first_solution_time'] = load('peers/summary.json')['families']['mip']['versus']['highs']['first_solution_time']

    # Stable means all three cold runs kept the same verified objective, or none found a solution.
    runs, offered, rejected = {}, {}, 0
    for trial in journal('rsi-v19/trials.jsonl.gz'):
        result = trial['result']
        require(result['status'] == 'ok', 'A MIPLIB process failed')
        cost = result['v12']['record'].get('objective')
        for stage in ('v13', 'v14', 'v18', 'v19'):
            rejected += result[stage]['rejected']
            offered[trial['name']] = offered.get(trial['name'], 0) + result[stage]['offered']
            for event in result[stage]['events']:
                cost = event['objective']
        runs.setdefault(trial['name'], []).append(cost)
    for r in rows:
        worst = max(map(F, runs[r['name']])) if None not in runs[r['name']] else None
        require(worst == (F(r['cost']) if r['cost'] else None), 'MIPLIB journal and results disagree')
    stable = sum(len(set(costs)) == 1 for costs in runs.values())
    # A model with no solution either never produced a candidate point or had every candidate rejected.
    silent = sum(not offered[r['name']] for r in unsolved)

    def issues(r):
        found = [] if r['optimal'] == '1' else ['no_proof']
        if r['feasible'] == '0':
            found.append('no_solution')
        elif r['v38_status'] == 'opt' and r['within_1pct'] == '0':
            found.append('far_from_reference')
        if r['bounded'] == '0':
            found.append('no_bound')
        if r['box_only'] == '1':
            found.append('box_bound_only')
        return found

    counts = {key: sum(key in issues(r) for r in rows) for key in
              ('no_proof', 'far_from_reference', 'no_solution', 'no_bound', 'box_bound_only')}
    require(counts['far_from_reference'] == len(compared) - near and counts['no_solution'] == len(unsolved),
            'MIPLIB issue counts disagree')
    errors = [float(r['scaled_error']) for r in compared]
    edges = (('matched', SAME), ('within_1pct', 0.01), ('within_10pct', 0.1), ('within_100pct', 1.0))
    gaps, low = [], -1.0
    for key, high in edges:
        gaps.append((key, sum(low < e <= high for e in errors)))
        low = high
    gaps += [('over_100pct', sum(e > 1.0 for e in errors)), ('no_solution', len(unsolved)),
             ('no_reference_optimum', len(solved) - len(compared))]
    require(sum(n for _, n in gaps) == len(rows) and gaps[0][1] + gaps[1][1] == near, 'Gap groups disagree')
    groups = sizes(rows, (512, 1024, 2048, 3072), {'solutions': lambda r: r['feasible'] == '1',
                                                   'within_1pct': lambda r: r['within_1pct'] == '1',
                                                   'optimal': lambda r: r['optimal'] == '1'})
    require(all(g['models'] == report['by_size'][g['variables'].replace('–', '-')]['v19']['n'] for g in groups),
            'Size groups differ from the round summary')
    known = [r for r in rows if r['split'] != 'held_out']
    return {
        'version': 'v19', 'library': 'MIPLIB 2017', 'catalog': len(catalog),
        'cells': {
            'panel': cell('part', len(rows), len(catalog)),
            'quality': cell('full' if len(compared) == len(solved) else 'part', near, len(rows)),
            'proof': cell('full' if bounded == len(rows) else 'part', optimal, len(rows)),
            # Events inside v12 are hidden. The first visible observation is its return.
            'time': cell('part', certified, len(rows)),
            'peers': cell('full' if block['covered'] == len(rows) else 'part', len(rows) - behind, len(rows)),
            'unseen': cell('full', sum(r['feasible'] == '1' for r in held_out), len(held_out)),
            'diagnosis': cell('part' if stops else 'none', stops, len(unsolved)),
            'stability': cell('full', stable, len(rows)),
            'soundness': cell('full', len(solved) + bounded, len(solved) + bounded),
            # One wall limit. Memory is not recorded.
            'scale': cell('part', groups[-1]['within_1pct'], groups[-1]['models']),
        },
        'feedback': items(counts.items()),
        'versus': items(versus.items()), 'reference_gap': items(gaps),
        'unsolved': items([('no_candidate_offered', silent), ('every_candidate_rejected', len(unsolved) - silent)]),
        'peers': block, 'by_size': groups,
        'stages': [{'stage': v, 'median_ms': report['total'][v]['median_ms'],
                    'solutions': report['total'][v]['feasible'],
                    'within_1pct': report['total'][v]['within_1pct']} for v in ('v14', 'v17', 'v18', 'v19')],
        # Held-out models appear only in the counts above.
        'worklist': [{'name': r['name'], 'variables': int(r['variables']), 'constraints': int(r['constraints']),
                      'issues': issues(r), 'peers': standing[r['name']]} for r in known if issues(r)],
        'held_out': {'models': len(held_out), 'behind_peers': sum(standing[r['name']] == 'behind' for r in held_out),
                     **{key: sum(key in issues(r) for r in held_out) for key in counts}},
        'peer_version': 'v19',
        'acceptance': {v: report[v]['passed'] for v in ('v17', 'v18', 'v19')},
        'solutions': len(solved),
        'finite_bounds': bounded,
        'rejected_candidates': rejected,
        'reference_infeasible': sum(r['v38_status'] == 'inf' for r in unsolved),
    }


def tsp_results():
    """Use TSPLIB as one application. Scheduling is a separate historical comparison."""
    report = load('rsi-v21/summary.json')
    population = table('rsi-v21/instances.csv')
    rows = [r for r in table('rsi-v21/results.csv') if r['engine'] == 'v21']
    stage = report['total']['v21']
    n = stage['n']
    require(n == len(rows) == len(population) == 40 and
            len({r['name'] for r in population}) == n and
            {(r['name'], r['cities'], r['split']) for r in population}
            == {(r['name'], r['cities'], r['split']) for r in rows} and
            report['attempts'] == 3 * n, 'Review the TSPLIB panel')
    for metric in ('optimal', 'matched', 'feasible', 'within_1pct', 'certified_1pct', 'stable'):
        require(stage[metric] == sum(int(r[metric]) for r in rows), 'TSPLIB totals disagree')
    held = report['by_split']['held_out']['v21']
    groups = []
    for cities in ('15-50', '51-100', '101-150'):
        size = report['by_size'][cities]['v21']
        groups.append({'cities': cities.replace('-', '–'), 'models': size['n'],
                       'matched': size['matched'], 'optimal': size['optimal']})
    require(sum(g['models'] for g in groups) == n and sum(g['optimal'] for g in groups) == stage['optimal'],
            'TSPLIB size groups disagree')
    scheduling = {int(r['n']) for r in table('rsi-validation/schedule-summary.csv')}
    require(len(scheduling) == 1, 'Scheduling panel changed')
    # Report aggregates only. Held-out instances and references stay out of proposer feedback.
    return {
        'version': 'v21', 'library': 'TSPLIB symmetric', 'catalog': 111, 'measured': n,
        'earlier': {'library': 'PSPLIB J30', 'measured': scheduling.pop()},
        'cells': {
            'panel': cell('part', n, 111),
            'quality': cell('part', stage['within_1pct'], n),
            'proof': cell('part', stage['optimal'], n),
            'time': cell('part', stage['certified_1pct'], n),
            'peers': cell('none'),
            'unseen': cell('part', held['optimal'], held['n']),
            'diagnosis': cell('none'),
            'stability': cell('part', stage['stable'], n),
            'soundness': cell('part', stage['feasible'], n),
            'scale': cell('part', groups[-1]['optimal'], groups[-1]['models']),
        },
        'feedback': items([('no_proof', n-stage['optimal']),
                           ('matched_without_proof', stage['matched']-stage['optimal']),
                           ('far_from_reference', stage['feasible']-stage['within_1pct'])]),
        'by_size': groups,
        'stages': [{'stage': v, **{k: report['total'][v][k] for k in ('matched', 'optimal', 'median_ms')}}
                   for v in ('base', 'v20', 'v21')],
        'acceptance': {v: report[v]['passed'] for v in ('v20', 'v21')},
        'held_out': {'models': held['n'], 'matched': held['matched'], 'optimal': held['optimal']},
    }


def combinatorial():
    """The current application is vehicle routing. Keep the earlier tour panel separate."""
    report, stages = routing.study()
    rows = stages['v23']
    peers = routing.compare(rows)
    paired = peers['by_split'].values()
    total = report['total']['v23']
    held = report['by_split']['held_out']['v23']
    n = total['n']
    groups = []
    for end in range(200, 1001, 200):
        start = max(100, end-199)
        sample = [r for r in rows.values() if start <= int(r['customers']) <= end]
        groups.append({'customers': f'{start}–{end}', 'models': len(sample),
                       'within_1pct': sum(int(r['within_1pct']) for r in sample),
                       'certified_1pct': sum(int(r['certified_1pct']) for r in sample)})
    require(sum(g['models'] for g in groups) == n, 'CVRPLIB size groups disagree')

    def progress(panel):
        return [{'stage': v, **{k: panel[v][k] for k in
                 ('n', 'improved', 'matched', 'optimal', 'median_ms', 'median_error_pct', 'median_gap_pct')}}
                for v in routing.STAGES]

    # X has 100 problems and XML100 has 10,000. Only a sample of XML100 was used.
    catalog = 100 + 10_000
    return {
        'version': 'v23', 'library': 'CVRPLIB X and XML100', 'catalog': catalog, 'measured': n,
        'tsp': tsp_results(),
        'cells': {
            'panel': cell('part', n, catalog),
            'quality': cell('part', total['within_1pct'], n),
            'proof': cell('part', total['optimal'], n),
            'time': cell('part', total['certified_1pct'], n),
            'peers': cell('part', sum(p['ours_better']+p['tie'] for p in paired), sum(p['both'] for p in paired)),
            'unseen': cell('part', held['within_1pct'], held['n']),
            'diagnosis': cell('none'),
            'stability': cell('part', total['stable'], n),
            'soundness': cell('part', total['feasible'], n),
            'scale': cell('part', groups[-1]['within_1pct'], groups[-1]['models']),
        },
        'peers': peers,
        'feedback': items([('no_proof', n-total['optimal']),
                           ('far_from_reference', total['feasible']-total['within_1pct']),
                           ('no_1pct_certificate', n-total['certified_1pct'])]),
        'by_size': groups,
        'by_split': {split: progress(panel) for split, panel in report['by_split'].items()},
        'stages': progress(report['total']),
        'acceptance': {v: report['gates'][v]['passed'] for v in ('v22', 'v23')},
        'held_out': {'models': held['n'], 'within_1pct': held['within_1pct'], 'optimal': held['optimal']},
    }


def exploratory():
    """Earlier experiments on convex, nonconvex and black-box problems."""
    tracks = table('rsi-tracks/results.csv')
    quadratic = [r for r in tracks if (r['track'], r['family']) == ('convex', 'Maros-Meszaros')]
    polynomial = [r for r in tracks if r['track'] == 'nonconvex' and r['family'] in ('MINLPLib', 'CUTEst')]
    screen = load('benchmarks/summary.json')['families']
    for key in ('convex', 'nonconvex'):
        require(not any(group['attempted'] for group in screen[key].values()), f'{key} models were timed')
    blackbox = load('rsi-validation/bbob-summary.json')
    half, empty = cell('part'), cell('none')
    # Those experiments ran each method twice and replayed stored witnesses, on other problems.
    common = dict(peers=empty, diagnosis=empty, stability=half, soundness=half, scale=empty)
    count = {key: sum(group['total'] for group in screen[key].values()) for key in ('convex', 'nonconvex')}
    return {
        'convex': {'library': 'Maros–Mészáros', 'catalog': count['convex'], 'measured': len(quadratic),
                   'cells': dict(panel=cell('part', len(quadratic), count['convex']), quality=half, proof=half,
                                 time=empty, unseen=empty, **common)},
        'nonconvex': {'library': 'QPLIB', 'catalog': count['nonconvex'], 'measured': len(polynomial),
                      'cells': dict(panel=cell('none', 0, count['nonconvex']), quality=half, proof=half,
                                    time=empty, unseen=empty, **common)},
        # Black-box search carries no optimality proof, so that cell does not apply.
        'blackbox': {'library': 'COCO BBOB', 'measured': sum(row['problems'] for row in blackbox['dimensions']),
                     'cells': dict(panel=half, quality=half, proof=cell('n/a'), time=empty, unseen=half, **common)},
    }


def measure():
    families = {'lp': linear(), 'mip': integer(), **exploratory(), 'combinatorial': combinatorial()}
    families = {key: families[key] for key in FAMILIES}
    states = [c['state'] for key in FAMILIES for c in (families[key]['cells'][d] for d in DIMENSIONS)]
    totals = {state: states.count(state) for state in ('full', 'part', 'none', 'n/a')}
    applicable = len(states) - totals['n/a']
    require(TARGET <= applicable, 'The scorecard target exceeds the number of applicable cells')
    cli = release.study()
    challenge = release.challenge()
    support = release.support()
    recourse = release.recourse()
    cover = release.cover()
    tree = release.tree()
    adaptive = release.adaptive()
    core = release.binary_core()
    batch = release.batch_core()
    full_mip = release.miplib('v56-package', 'v57')
    full_lp = release.netlib()
    v61 = release.server.acceptance()
    latest = max(int(panel['version'][1:]) for panel in (*families.values(), cli, challenge, support, recourse, cover, tree, adaptive, core, batch, full_mip, full_lp)
                 if 'version' in panel)
    return {'families': families, 'release': cli, 'challenge': challenge,
            'support': support, 'recourse': recourse, 'cover': cover, 'tree': tree, 'adaptive': adaptive, 'core': core, 'batch': batch,
            'miplib': full_mip, 'miplib_v56': release.miplib(), 'netlib': full_lp,
            'miplib_v61': {k: v61[k] for k in ('candidate', 'baseline', 'protocol', 'models', 'repeats', 'wall_seconds',
                                                'counts', 'comparison', 'objectives_vs_highs', 'acceptance')},
            'miplib_v61_development': final_standard.MIPLIB_V61_DEVELOPMENT.copy(),
            'netlib_v59': release.netlib59(), 'latest_round': max(latest, 61),
            'full': totals['full'], 'part': totals['part'], 'none': totals['none'],
            'applicable': applicable, 'target': TARGET}


def document():
    """Machine-readable copy for the next round's proposer. It names models and counts, never answers."""
    data = measure()
    standard = final_catalog.check()
    lp = load('benchmarks/final/netlib.json')
    require(lp['protocol']==standard['version'] and not lp['review_required'] and
            lp['meta']['population_sha256']==standard['tracks']['lp']['population_sha256'],
            'Stale final LP comparison')
    milp = load('benchmarks/final/miplib-v57.json')
    require(milp['meta']['population_sha256']==standard['tracks']['milp']['population_sha256']
            and not data['miplib']['review_required'],
            'Stale final MIPLIB comparison')
    runs = {'lp': lp, 'milp': milp}
    # The quick archives above compare versions. These are the runs at the final limit.
    full = {key: load(f'benchmarks/final/{name}.json')
            for key, name in (('lp', final_standard.REPORT.stem), ('milp', 'miplib-v57-30s'))}
    require(all(run['protocol']==standard['version'] and not run['review_required']
                and run['meta']['wall_seconds']==standard['mps']['wall_seconds']
                and run['meta']['population_sha256']==standard['tracks'][key]['population_sha256']
                for key, run in full.items()), 'Stale runs at the final limit')
    study = data['netlib']
    require(study[study['baseline']] == data['netlib_v59']['v59']
            and full['lp']['results'] == {'oa': study[study['version']], 'highs': study['highs']},
            'Netlib comparison differs from the standard-tier archives')
    final = dict(version=standard['version'], models=standard['models'], rules=standard['rules'],
                 tracks={key:dict(models=item['models'], suites=item['suites'],
                                  population_sha256=item['population_sha256'],
                                  results=runs[key]['results'] if key in runs else None)
                         for key,item in standard['tracks'].items()},
                 lp_trial=lp['meta'], milp_trial=milp['meta'], milp_baseline='v56-package',
                 milp_retest=load('benchmarks/final/miplib-v56-package.json'),
                 standard={key: {k: run[k] for k in ('meta', 'results', 'objectives', 'comparison')}
                           for key, run in full.items()})
    return json.dumps({
        'purpose': 'Development feedback for RSI. Only final_evaluation uses the frozen final populations. Null means unevaluated.',
        'development_panel': final_standard.development_panel(),
        'development_panel_v2': final_standard.development_panel(final_standard.FEEDBACK_V2),
        'final_evaluation': final,
        'states': {'full': 'named research version, every timed public model of the family',
                   'part': 'a subset, an earlier method or a proxy', 'none': 'not measured',
                   'n/a': 'does not apply'},
        'figures': {'coverage': list(COVERAGE), 'result': [d for d in DIMENSIONS if d not in COVERAGE],
                    'note': 'A state says how complete a measurement is. done/total is the result on it.'},
        'dimensions': list(DIMENSIONS), **data}, indent=2, ensure_ascii=False) + '\n'


def render(lang, plan, data):
    def t(en, zh):
        return en if lang == 'en' else zh

    families = data['families']
    lp, mip, routes = families['lp'], families['mip'], families['combinatorial']
    tsp = routes['tsp']
    silent = mip['unsolved'][0]['models']
    names = {
        'lp': t('Linear programming', '线性规划'), 'mip': t('Mixed-integer programming', '混合整数规划'),
        'convex': t('Convex optimization', '凸优化'), 'nonconvex': t('Nonconvex optimization', '非凸优化'),
        'combinatorial': t('Combinatorial optimization', '组合优化'), 'blackbox': t('Black-box optimization', '黑盒优化'),
    }
    scope = {
        'lp': t(f'{lp["version"]} · all {lp["catalog"]} Netlib models', f'{lp["version"]} · 全部 {lp["catalog"]} 道 Netlib 题'),
        'mip': t(f'{mip["version"]} · {mip["cells"]["panel"]["done"]} of {mip["catalog"]} MIPLIB models',
                 f'{mip["version"]} · {mip["catalog"]} 道 MIPLIB 题中的 {mip["cells"]["panel"]["done"]} 道'),
        'convex': t(f'Early test on {families["convex"]["measured"]} of {families["convex"]["catalog"]} Maros–Mészáros models',
                    f'早期测过 {families["convex"]["catalog"]} 道 Maros–Mészáros 题中的 {families["convex"]["measured"]} 道'),
        'nonconvex': t(f'All {families["nonconvex"]["catalog"]} QPLIB models exceed the size limit. Early test on {families["nonconvex"]["measured"]} small polynomial models',
                       f'{families["nonconvex"]["catalog"]} 道 QPLIB 题全部超出规模上限，早期测过 {families["nonconvex"]["measured"]} 道小型多项式题'),
        'combinatorial': t('v23 · vehicle routing, X and XML100', 'v23 · 车辆路径，X 和 XML100'),
        'blackbox': t(f'Early comparison on {families["blackbox"]["measured"]} COCO BBOB problems',
                      f'早期对照实验，{families["blackbox"]["measured"]} 道 COCO BBOB 题'),
    }
    columns = [
        ('panel', t('Public test set', '公开题库'), t('timed / in library', '已测 / 题库')),
        ('quality', t('Solution quality', '解的质量'), t('within 1% of reference', '距参考值 1% 以内')),
        ('proof', t('Bounds and proofs', '界与证明'), t('proved optimal', '证明最优')),
        ('time', t('Time to target', '达标时间'), t('target reached in time', '在时限内达标')),
        ('peers', t('Peer solvers', '求解器对照'), t('on par or ahead', '持平或领先')),
        ('unseen', t('Unseen models', '未见过的题'), t('solved among held-out', '留出题中解出')),
        ('diagnosis', t('Failure reasons', '失败原因'), t('failures with a reason', '有记录原因的失败')),
        ('stability', t('Stability', '稳定性'), t('same result every run', '每次运行结果相同')),
        ('soundness', t('Soundness', '可靠性'), t('claims passing replay', '通过独立复验的声明')),
        ('scale', t('Scale', '规模'), t('result on largest models', '最大一档题的成绩')),
    ]
    headers = {key: (title, caption) for key, title, caption in columns}
    words = {'full': t('complete', '完整'), 'part': t('partial', '部分'), 'none': t('not measured', '未测'),
             'n/a': t('does not apply', '不适用')}
    notes = {('lp', 'time'): '≤ 1 s', ('mip', 'time'): t('1% gap', '1% 差距'),
             ('combinatorial', 'time'): t('1% gap', '1% 差距'),
             ('combinatorial', 'peers'): 'PyVRP',
             ('combinatorial', 'unseen'): t('within 1%', '距参考值 ≤ 1%'),
             ('combinatorial', 'scale'): t('801–1,000 stops', '801–1,000 位客户'),
             ('lp', 'unseen'): lp['unseen_version'],
             ('lp', 'scale'): t(f'{lp["by_size"][-1]["variables"]} vars', f'{lp["by_size"][-1]["variables"]} 变量'),
             ('mip', 'scale'): t(f'{mip["by_size"][-1]["variables"]} vars', f'{mip["by_size"][-1]["variables"]} 变量')}

    def figure(key, dimension):
        entry = families[key]['cells'][dimension]
        state = entry['state']
        text = f'{entry["done"]} / {entry["total"]}' if entry['total'] else words[state] if state != 'full' else ''
        note = notes.get((key, dimension), '')
        title, caption = headers[dimension]
        label = f'{names[key]} · {title} · {words[state]}'
        if text != words[state]:
            label += f' · {text} {note}'.rstrip()
        if note:
            text += f'<small>{note}</small>'
        meter = ''
        if entry['total'] and dimension not in COVERAGE:
            meter = f'<u aria-hidden="true"><u style="width:{100 * entry["done"] / entry["total"]:.1f}%"></u></u>'
        return (f'<td class="oa-{state.replace("/", "")}" aria-label="{label}">'
                f'<div class="oa-dimension" aria-hidden="true">{title}<small>{caption}</small></div>'
                f'<i aria-hidden="true"></i><span>{text}</span>{meter}</td>')

    head = ''.join(f'<th scope="col">{title}<small>{caption}</small></th>' for _, title, caption in columns)
    body = ''.join(f'<tr><th scope="row">{names[key]}<small>{scope[key]}</small></th>'
                   + ''.join(figure(key, dimension) for dimension, _, _ in columns) + '</tr>' for key in FAMILIES)

    labels = {
        'factor_limit_or_singular': t('hit a factorization limit or a singular basis', '基分解超限或遇到奇异基'),
        'no_basis': t('returned no usable simplex basis', '没有得到可用的单纯形基'),
        'certificate_failed': t('failed exact verification', '未通过精确核验'),
        'reader': t('use MPS records the reader rejects', '含读取器不支持的 MPS 记录'),
        'time_limit': t('ran out of time for exact recovery', '精确还原未在时限内完成'),
        'no_bound': t('have no verified finite lower bound', '没有可核验的有限下界'),
        'no_proof': t('have no optimality proof', '没有最优性证明'),
        'matched_without_proof': t('match the reference without a proof', '达到参考值，仍缺最优证明'),
        'no_1pct_certificate': t('lack a certified gap of 1% or less', '还不能证明差距在 1% 以内'),
        'far_from_reference': t('have a solution more than 1% from the reference', '解距参考值超过 1%'),
        'no_solution': t(f'have no verified solution. MIPLIB lists {mip["reference_infeasible"]} of them as infeasible. '
                         f'On {silent} no stage ever proposed a candidate point',
                         f'没有可核验的解，其中 {mip["reference_infeasible"]} 题官方标为不可行。{silent} 题没有任何阶段提出过候选解'),
        'box_bound_only': t('have a bound no better than the variable ranges', '下界不比变量取值范围更强'),
        'peer_optimal_no_proof': t('LPs a peer solves where we have no proof', '道线性规划题对照求解器解出，我们没有证明'),
        'peer_solution_ours_none': t('integer programs where a peer has a solution and we have none', '道整数规划题对照有解，我们没有'),
        'peer_better_solution': t('integer programs where a peer has a better solution', '道整数规划题对照的解更好'),
        'peer_optimal_ours_unproved': t('integer programs a peer reports optimal where we have no proof', '道整数规划题对照报告最优，我们没有证明'),
        'peer_infeasible_ours_none': t('integer programs a peer reports infeasible where we conclude nothing', '道整数规划题对照报告不可行，我们没有结论'),
        'ours_better_solution': t('integer programs where our solution is better', '道整数规划题我们的解更好'),
        'matched': t('match the reference optimum', '命中参考最优值'),
        'within_1pct': t('within 1%', '差距在 1% 以内'),
        'within_10pct': t('between 1% and 10%', '差距 1%–10%'),
        'within_100pct': t('between 10% and 100%', '差距 10%–100%'),
        'over_100pct': t('more than 100% away', '差距超过 100%'),
    }
    labels['gap_no_solution'] = t('no verified solution', '没有可核验的解')

    def findings(title, entries, total, good=()):
        rows = ''.join(f'''<div class="oa-finding{' oa-good' if key in good else ''}"><b>{models}</b><span><i style="width:{100*models/total:.1f}%"></i></span>
            <em>{labels[key]}</em></div>''' for key, models in entries if models)
        return f'<div><h3>{title}</h3>{rows}</div>'

    def counts(family, field, keys=None):
        found = {item['key']: item['models'] for item in families[family][field]}
        return [(key, found[key]) for key in (keys or found)]

    lp_n, mip_n = lp['cells']['quality']['total'], mip['cells']['quality']['total']
    gaps = [('gap_no_solution' if key == 'no_solution' else key, models)
            for key, models in counts('mip', 'reference_gap') if key != 'no_reference_optimum']
    lists = (findings(t(f'Linear programs · {lp["version"]} on {lp["catalog"]} models',
                        f'线性规划 · {lp["version"]}，{lp["catalog"]} 道题'), counts('lp', 'feedback'), lp_n)
             + findings(t(f'Mixed-integer programs · {mip["version"]} on {mip_n} models',
                          f'混合整数规划 · {mip["version"]}，{mip_n} 道题'), counts('mip', 'feedback'), mip_n)
             + findings(t('Against COPT and HiGHS · same limits', '与 COPT、HiGHS 相比 · 同一时限'),
                        counts('lp', 'versus', ['peer_optimal_no_proof'])
                        + counts('mip', 'versus', ['peer_solution_ours_none', 'peer_better_solution',
                                                   'peer_optimal_ours_unproved', 'peer_infeasible_ours_none',
                                                   'ours_better_solution']),
                        mip_n, good=('ours_better_solution',))
             + findings(t(f'{mip["version"]} solutions against the reference optimum',
                          f'{mip["version"]} 的解离参考最优值多远'), gaps, mip_n, good=('matched', 'within_1pct'))
             + findings(f'TSPLIB · {tsp["version"]} · {tsp["measured"]}',
                        [(item['key'], item['models']) for item in tsp['feedback']], tsp['measured'])
             + findings(f'CVRPLIB · {routes["version"]} · {routes["measured"]}',
                        counts('combinatorial', 'feedback'), routes['measured']))
    archive = '../scorecard/scorecard.json'
    missed = [v for v, passed in mip['acceptance'].items() if not passed]
    decision = (t(f'The full pipeline includes {", ".join(missed)}, which missed acceptance.',
                  f'全流程保留了未通过验收的 {"、".join(missed)}。') if missed else
                t('All three integer stages passed their held-out tests.', '三个整数规划阶段都通过了留出题验收。'))
    quality = mip['cells']['quality']
    ran = {e: lp['peers']['engines'][e]['ran'] + mip['peers']['engines'][e]['ran'] for e in ENGINES}
    refused = {e: lp['peers']['engines'][e]['license_limit'] + mip['peers']['engines'][e]['license_limit'] for e in ENGINES}
    timed = lp_n + mip_n
    require(ran['highs'] == timed and quality['state'] == 'full', 'Review the scorecard introduction')
    return f'''<section id="scorecard" aria-labelledby="scorecard-title">
      <span class="oa-index">{t('02 / Evaluation', '02 / 评测')}</span>
      <h2 id="scorecard-title">{t('How complete is the feedback RSI gets?', 'RSI 得到的反馈有多全面？')}</h2>
      <p><a href="#final-eval">{t('See the full benchmark results', '查看全量基准评测')} →</a>
        {t('This table describes the evidence available during development. A complete cell covers the historical experiment.',
           '下表衡量开发阶段的反馈。格子标为完整，表示覆盖了该次历史实验的全部计时题。')}</p>
      <p>{t(f'RSI improves only what the evaluation measures. The scorecard covers six problem families across ten dimensions. Of {data["applicable"]} cells, '
            f'<strong>{data["full"]} are complete</strong> for the versions shown, {data["part"]} are partial and {data["none"]} are not measured.',
            f'RSI 只会朝评测量得出来的方向改进。记分卡覆盖六类问题、十个维度。'
            f'{data["applicable"]} 格中，表列版本有 <strong>{data["full"]} 格数据完整</strong>，{data["part"]} 格只有部分数据，{data["none"]} 格未测。')}</p>
      <p>{t('Rounds 24–37 tested the Release CLI on 93 LPs and 38 MILPs that COPT ran. We score the 31 additional v38 MILPs separately.',
          '第 24–37 轮在 COPT 实际运行的 93 道线性规划和 38 道混合整数规划题上测试 Release 命令行。v38 新增的 31 道混合整数规划题单独计分。')}
        <a href="#mps-comparison">{t('See the MPS comparison', '查看 MPS 同题对照')} →</a></p>
      <p>{t('v39 compared default search with HiGHS on 42 MIPLIB models. v40–v42 each tested 20 different applications. '
            f'v43 and v53 tested 16 and 25 OR-Library models respectively. v54 and v55 each tested 12 new knapsacks. Both v56 and v57 covered all 240 MIPLIB benchmarks. v58 remains a development experiment. Both v59 and v60 covered all {data["netlib"]["models"]} Netlib LPs.',
            'v39 在 42 道 MIPLIB 题上与 HiGHS 对照。v40–v42 每轮测试 20 道不同的应用题。'
            f'v43 和 v53 分别测试 16 道和 25 道 OR-Library 公开题，v54 和 v55 每轮测试 12 道新背包题。v56 和 v57 都跑完了 MIPLIB 全部 240 题。v58 仅作开发诊断，v59 和 v60 都跑完了 Netlib 线性规划全部 {data["netlib"]["models"]} 题。')}
        {t('v61 covered all 240 MIPLIB benchmarks on the shared server and was accepted against v57.',
           'v61 在共用服务器上跑完 MIPLIB 全部 240 题，以 v57 为基线通过验收。')}
        <a href="#progress">{t('Results by round', '查看逐轮结果')} →</a></p>
      <p>{t(f'The thick bar shows how complete a measurement is. The figure and the thin bar show the result. A complete cell can hold a low score: '
            f'solution quality for integer programs is fully measured, and {quality["done"]} of {quality["total"]} solutions are within 1% of the reference.',
            f'粗色条表示这一项测得全不全，数字和细条表示成绩。测全了不等于成绩好：混合整数规划的解质量已经测全，'
            f'{quality["total"]} 题中只有 {quality["done"]} 题距参考值 1% 以内。')}</p>
      <div class="oa-grid-scroll">
        <table class="oa-scorecard">
          <caption>{t('Research panels by version and feedback dimension', '各研究版本在公开题库上的评测覆盖与成绩')}</caption>
          <thead><tr><td></td>{head}</tr></thead>
          <tbody>{body}</tbody>
        </table>
      </div>
      <p class="oa-key"><span class="oa-full"><i></i>{t('Complete for all timed public models at the version shown', '完整表示表列版本测了该类全部计时公开题')}</span>
        <span class="oa-part"><i></i>{t('Partial: a subset, an earlier method or a proxy', '部分：只测了一部分，或用的是早期方法、替代指标')}</span>
        <span class="oa-none"><i></i>{t('Not measured', '未测')}</span>
        <span class="oa-meter"><u><u style="width:60%"></u></u>{t('Thin bar: the result, as a share of models', '细条：成绩，达标题数占比')}</span></p>
      <p class="oa-foot">{t(f'HiGHS ran all {timed} timed LPs and MILPs under the limits of v16 and v19. COPT ran {ran["copt"]} in its size-limited mode and refused {refused["copt"]}. '
          'The peers ran in a later session, so compare outcomes within the limit and treat times as indicative. Their answers are reported floating-point values with no exact replay.',
          f'HiGHS 按 v16、v19 的限制跑完了全部 {timed} 道计时的线性规划和整数规划题。COPT 未授权版有规模上限，跑了 {ran["copt"]} 道，拒绝了 {refused["copt"]} 道。'
          '对照求解器在另一个时段单独运行，只比较时限内的结果，耗时仅供参考。它们的结果是求解器自报的浮点值，没有经过精确复验。')}
          <a href="../peers/results.csv">{t('Peer results', '对照结果')}</a> · <a href="../peers/protocol.json">{t('protocol', '协议')}</a></p>
      <p class="oa-foot">{t(f'Netlib counts only proofs obtained in both v16 runs. The one-second count also requires both runs. Unseen results are from v9, because v16 ran only familiar models. '
          f'Stability compares cold runs of the same model. Soundness counts published claims that pass an exact replay on the original model. The checker rejected {mip["rejected_candidates"]} integer candidates before publication.',
          f'Netlib 仅统计 v16 两次都证明最优的题，1 秒内证明也要求两次都达标。未见题成绩来自 v9，v16 只测了旧题。'
          f'稳定性比较同一道题多次冷启动的结果。可靠性统计在原始模型上通过精确复验的已发布声明，核验器在发布前拒绝了 {mip["rejected_candidates"]} 个整数规划候选解。')}</p>
      <p class="oa-foot">{decision} {t(f'MIPLIB has {mip["solutions"]} verified solutions and {mip["finite_bounds"]} finite lower bounds. Timing starts at launch, with results first visible when v12 returns. Stage stops give a partial diagnosis.',
          f'MIPLIB 有 {mip["solutions"]} 个核验过的解和 {mip["finite_bounds"]} 个有限下界。从进程启动计时，最早可见的是 v12 交回的结果。停止原因只提供部分诊断。')}</p>
      <p class="oa-foot">{t(f'The combinatorial row covers all 100 X instances and {routes["held_out"]["models"]} held out from 10,000 XML100 instances. Quality, unseen and scale count routes within 1% of the reference. Time uses our own 1% guarantee. Stability requires identical costs and bounds for three seeds. We compare route length with PyVRP under different budgets.',
          f'组合优化一行统计车辆路径题，包括全部 100 道 X 组题和从 10,000 道 XML100 题中留出的 {routes["held_out"]["models"]} 道。解质量、留出题和规模三列统计距参考值 1% 以内的题数。达标时间采用我们自己的 1% 保证。稳定性要求三种种子的成本和下界一致。PyVRP 对照采用不同时间预算，只比较路线长度。')}
          <a href="{t('../rsi.en.html', '../rsi.html')}#round-22">{t('Routing results', '车辆路径实验')}</a></p>
      <p class="oa-foot">{t(f'We score the earlier {tsp["measured"]} TSPLIB tours and {tsp["earlier"]["measured"]} PSPLIB schedules separately. In {tsp["version"]}, {tsp["stages"][-1]["matched"]} tours matched the reference and {tsp["cells"]["proof"]["done"]} have independent proofs.',
          f'早期 {tsp["measured"]} 道 TSPLIB 旅行商题和 {tsp["earlier"]["measured"]} 道 PSPLIB 调度题分别计分。{tsp["version"]} 有 {tsp["stages"][-1]["matched"]} 道旅行商题达到参考值，{tsp["cells"]["proof"]["done"]} 道独立证明最优。')}
          <a href="{t('../rsi.en.html', '../rsi.html')}#round-20">{t('Tour results', '旅行商实验')}</a></p>
      <div class="oa-feedback">
        <div class="oa-feedback-intro">
          <h3>{t('What the evaluation tells the next round', '评测给下一轮的反馈')}</h3>
          <p>{t('Failures by cause, the gap to peer solvers and the distance from the reference show where a change would help most. A model can appear under more than one heading.',
                '按原因统计的失败、与对照求解器的差距、离参考值的距离，合起来能看出改哪里收益最大。同一道题可能计入多项。')}</p>
          <p>{t('The proposer receives the same data, with sizes, stage times and a model-by-model list for development models.',
                '提议程序收到的是同一份数据，另含按规模的分组、各阶段耗时和开发题的逐题清单。')}</p>
          <a href="{archive}">{t('Scorecard data', '记分卡数据')} ↓</a>
          <a href="../benchmarks/{final_standard.FEEDBACK_V2}" download>{t('120 RSI development cases', 'RSI 开发诊断 120 题')} JSON ↓</a>
          <a href="../benchmarks/{final_standard.FEEDBACK}" download>{t('Original 38 cases', '原 38 题清单')} JSON ↓</a>
          <a href="{plan}{t('#evaluation-scorecard', '#评测记分卡')}">{t('How each cell is defined', '每一格的定义')} ↗</a>
        </div>
        {lists}
      </div>
    </section>'''
