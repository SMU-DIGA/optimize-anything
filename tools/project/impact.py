"""Check the historical benchmark data linked from the bilingual reports."""
import csv
import json

from rsi.reports import history_path
from rsi.reports.direct_summary import V4_STAGES, cli_changes, load


def check_archive(docs):
    commercial = docs / 'scaling/commercial'
    check_mips(commercial)
    check_linear(docs / 'scaling/expanded')
    check_rounds(docs)


def check_linear(folder):
    with (folder / 'summary.csv').open(newline='') as stream:
        rows = [r for r in csv.DictReader(stream) if r['seed'] in ('41', '73')]
    if len(rows) != 78 or len({r['input_sha256'] for r in rows}) != 78:
        raise ValueError('Expected 78 distinct evaluation inputs')
    structured = ('path', 'blocks', 'transport', 'unbalanced')
    for family in (*structured, 'sparse', 'dense', 'boundary'):
        subset = [r for r in rows if r['family'] == family]
        if len(subset) != (6 if family == 'boundary' else 12):
            raise ValueError(f'Unexpected case count for {family}')
        if family in structured:
            samples = [r for r in subset if r['n'] == '1024']
            if sorted(r['seed'] for r in samples) != ['41', '73'] or any(r['candidate_proofs'] != '5' for r in samples):
                raise ValueError('Review the 1,024-variable findings')


def check_mips(folder):
    path = folder / 'asu-milp.csv'
    with path.open(newline='') as f:
        rows = list(csv.DictReader(f))
    if [(r['solver'], r['version'], r['solved']) for r in rows] != [
            ('COPT', '9.0.0', '225'), ('OptVerse', '2.0.1', '210')] or any(
            (r['date'], r['threads'], r['limit_s'], r['total']) != ('2026-11-20', '12', '7200', '240')
            for r in rows):
        raise ValueError('Update the commercial benchmark commentary for this snapshot')

    with (folder / 'milp-limits.csv').open(newline='') as stream:
        rows = [tuple(map(int, r)) for r in list(csv.reader(stream))[1:]]
    if (len(rows) != 13 or rows[0] != (64, 128, 4, 240)
            or rows[4][2] != 28 or rows[-1][2] != 227):
        raise ValueError('Review the comparison text before changing the dimension screen')
    for i, (n, m, count, total) in enumerate(rows):
        if (n, m, total) != (64 << i, 128 << i, 240) or count > total or (i and count < rows[i-1][2]):
            raise ValueError('Unexpected MIPLIB size data')

    cases = {}
    names = ('gen-ip002', 'gen-ip054', 'markshare_4_0', 'neos5')
    for stage in ('current', 'v2', 'v3'):
        with (folder / f'miplib2017-{stage}.csv').open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        if tuple(r['name'] for r in rows) != names:
            raise ValueError(f'Unexpected MIPLIB inputs for {stage}')
        for r in rows:
            name = r['name']
            identity = ('source_sha256', 'mps_sha256', 'input_sha256', 'importer_sha256',
                        'n', 'm', 'reference', 'checker_sha256')
            others = cases.setdefault(name, [])
            if others and any(r[k] != others[0][k] for k in identity):
                raise ValueError(f'Inconsistent MIPLIB input or checker for {name}')
            others.append(r)
            if name == 'gen-ip054':
                if (not r['import_status'].startswith('cannot derive finite upper bounds')
                        or r['solve_status'] != 'not_run' or r['claim'] or r['objective']):
                    raise ValueError('Revisit the unbounded domain')
                continue
            if r['import_status'] != 'ok' or not r['input_sha256']:
                raise ValueError(f'Unexpected import failure on {name}')
            if name == 'gen-ip002':
                if (r['solve_status'], r['claim'], r['lp_iterations'], r['objective']) != (
                        'arithmetic_limit', 'no_claim', '2', ''):
                    raise ValueError('Revisit arithmetic limits')
                continue
            if (r['claim'], r['replay'], r['mps_point_check']) != (
                    'exact_feasible', 'accepted', 'passed (HiGHS 1.10.0 reader)'):
                raise ValueError(f'Missing feasibility checks on {name}')
            expected = ('16', 'iteration_limit', '164', '20000')
            if name == 'markshare_4_0':
                expected = (('1', 'iteration_limit', '367', '20000') if stage == 'v3' else
                            ('63', 'node_limit', '512', '16358' if stage == 'current' else '15967'))
            if (r['objective'], r['solve_status'], r['nodes_explored'], r['lp_iterations']) != expected:
                raise ValueError(f'Review the MIPLIB comparison for {stage} on {name}')

    audit = json.loads((folder / 'markshare-audit.json').read_text())
    v3 = cases['markshare_4_0'][-1]
    if (audit['instance'] != v3['name'] or audit['checker_claim'] != v3['claim']
            or any(audit[k] != v3[k] for k in ('source_sha256', 'mps_sha256', 'input_sha256',
                                               'checker_sha256', 'solver_sha256', 'bundle_sha256'))):
        raise ValueError('Independent argument and solver evidence differ')
    proof = audit['independent_audit']
    if tuple(proof[k] for k in ('bits', 'equalities', 'left_subsets', 'right_subsets', 'zero_cost_hits',
                                'lower_bound', 'feasible_cost', 'optimal_value')) != (30, 4, 32768, 32768, 0, 1, 1, 1):
        raise ValueError('Review the residual-sum proof')


def check_rounds(directory):
    """Separate checked feasibility, published objectives and actual proofs."""
    with history_path(directory, 'rsi-search-v1.csv').open(newline='') as f:
        rows = [r for r in csv.DictReader(f) if r['run'] == '1' and r['reference_minimum']]
    before, after = [{r['name']: r for r in rows if r['solver'] == stage}
                     for stage in ('baseline', 'candidate')]
    gained = {'miplib3-stein27', 'sfu-rosenbrock-2d', 'sfu-beale', 'sfu-booth'}
    hits = [{n for n, r in stage.items() if r['reference_error'] == '0'} for stage in (before, after)]
    if (len(rows) != 26 or before.keys() != after.keys() or len(before) != 13
            or [len(h) for h in hits] != [6, 10] or hits[1] - hits[0] != gained
            or sum(r['claim'].endswith('_optimal') for r in after.values()) != 4
            or any(before[n]['claim'] != r['claim'] for n, r in after.items())):
        raise ValueError('Review round-one gains on the 13 public cases')
    with history_path(directory, 'rsi-defaults-v4.csv').open(newline='') as f:
        for r in csv.DictReader(f):
            stage = before if r['stage'] == 'product' else after
            if r['name'] in stage and any(r[k] != stage[r['name']][k]
                                          for k in ('split', 'reference_error', 'claim', 'checked_objective')):
                raise ValueError('Revisit public objectives across RSI and CLI experiments')
    for name in gained:
        b = after[name]
        if b['claim'] != 'exact_feasible' or b['checked_objective'] != b['reference_minimum']:
            raise ValueError(f'Review the new reference match on {name}')

    times, cases = load(history_path(directory, 'rsi-defaults-v4.csv'), V4_STAGES)
    changes = cli_changes(times, cases, candidate='v4')
    if [round(times[build, 'oa', stage, 'miplib3-stein27']) for build in ('1', '2')
            for stage in ('product', 'v4')] != [527, 91, 513, 92]:
        raise ValueError('Update the STEIN27 example')
    shares = [p.saved / total.saved for p, total in zip(changes['miplib3'], changes['all'])]
    if any(abs(s - .96) > .01 for s in shares) or any(abs(r.reduction - .55) > .02 for r in changes['all']):
        raise ValueError('Review the rounded RSI headlines')
