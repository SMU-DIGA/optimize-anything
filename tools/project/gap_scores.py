"""Score a frozen comparison from individual cold runs. No solver libraries required."""
from collections import Counter, defaultdict
import csv
from fractions import Fraction
from hashlib import sha256
import io
import json
from statistics import median

if __package__.startswith('tools.'):
    from ..benchmarks import gap_audit, gap_copt, gap_witnesses
else:
    from benchmarks import gap_audit, gap_copt, gap_witnesses

from . import gap_families

DATA = gap_copt.PUBLIC
ENGINES = ('oa', 'copt', 'highs')
AXES = ('lp_opt', 'lp_fast', 'point', 'quality', 'dual', 'closed')
FILES = ('cli.jsonl', 'highs.jsonl', 'copt.jsonl', 'cli-proofs.jsonl.gz',
         'cli-run.json', 'copt-run.json', 'highs-run.json')
OPT = {'optimal', 'exact_optimal', 'exact_integer_optimal'}
INF = {'exact_infeasible', 'infeasible'}


def distance(a, b):
    return abs(a - b) / max(1, abs(b))


def conclusion(runs, ref):
    """A missing endpoint in even one repeat means no robust endpoint."""
    states = [r['status'] for r in runs]
    times = [r['elapsed_s'] for r in runs]
    points = [Fraction(str(r['objective'])) for r in runs if r['objective'] is not None]
    bounds = [Fraction(str(r['bound'])) for r in runs if r['bound'] is not None]
    upper = max(points) if len(points) == len(runs) else None
    lower = min(bounds) if len(bounds) == len(runs) else None
    opt = all(s in OPT for s in states)
    inf = all(s in INF for s in states)
    error = distance(upper, ref) if upper is not None and ref is not None else None
    weak = distance(lower, ref) if lower is not None and ref is not None else None
    near = Fraction(1, 100)
    return dict(status='|'.join(states), reason='|'.join(sorted({r['reason'] for r in runs if r.get('reason')})),
                licensed='license_limit' not in states, median_ms=round(1000 * median(times), 3),
                fastest_ms=round(1000 * min(times), 3), slowest_ms=round(1000 * max(times), 3),
                optimal=opt, infeasible=inf, closed=opt or inf, fast=opt and max(times) <= 1,
                point=upper is not None, bounded=lower is not None, points=len(points),
                upper=upper, lower=lower, error=error, bound_error=weak,
                quality=error is not None and error <= near, dual=weak is not None and weak <= near,
                tight=upper is not None and lower is not None and distance(lower, upper) <= near,
                unstable=len(set(states)) > 1)


def stage(row):
    """Assign each case once by the first unmet outcome, without inferring a cause."""
    oa = row['oa']
    if oa['closed']:
        return 'closed'
    if oa['reason']:
        return 'input'
    if row['family'] == 'lp':
        return 'lp'
    if row['reference'] == 'inf':
        return 'infeasible'
    if not oa['point']:
        return 'point'
    if not oa['quality']:
        return 'quality'
    return 'proof' if oa['tight'] else 'bound'


def axis(row, name):
    if name.startswith('lp_'):
        return name[3:] if row['family'] == 'lp' else None
    if row['family'] == 'mip' and (name == 'closed' or row['reference'] == 'opt'):
        return name
    return None


def hit(row, key, engine):
    if engine == 'best':
        return any(hit(row, key, e) for e in ('copt', 'highs'))
    return row[engine]['optimal' if key == 'opt' else key]


def cost_result(row, peer):
    if row['family'] != 'mip' or row['reference'] != 'opt' or not row[peer]['licensed']:
        return ''
    a, b = (row[e]['upper'] for e in ('oa', peer))
    if a is None or b is None:
        return 'neither' if a is b else 'oa_only' if b is None else 'peer_only'
    return 'tie' if distance(a, b) <= Fraction(1, 10**6) else 'win' if a < b else 'loss'


def radar(rows, peer):
    selected = [r for r in rows if peer == 'highs' or r['copt']['licensed']]
    metrics = {}
    for name in AXES:
        group = [r for r in selected if axis(r, name)]
        key = axis(group[0], name)
        a = {r['name'] for r in group if hit(r, key, 'oa')}
        b = {r['name'] for r in group if hit(r, key, peer)}
        metrics[name] = dict(total=len(group), oa=len(a), peer=len(b), both=len(a & b),
                             behind=sorted(b - a), ahead=sorted(a - b),
                             delta_pp=round(100 * (len(a) - len(b)) / len(group), 1))
    lp = [r for r in selected if r['family'] == 'lp']
    mip = [r for r in selected if r['family'] == 'mip']
    report = dict(metrics=metrics, lp=len(lp), mip=len(mip))
    for e in ('oa', peer):
        report[e] = {k: sum(hit(r, k, e) for r in mip) for k in
                     ('optimal', 'infeasible', 'bounded', 'tight')}
    if peer != 'best':
        common = [r for r in lp if r['oa']['optimal'] and r[peer]['optimal']]
        report['timing_ms'] = {e: round(median(r[e]['median_ms'] for r in common), 1) for e in ('oa', peer)}
        report['lp_agree'] = sum(distance(r['oa']['upper'], r[peer]['upper']) <= Fraction(1, 10**6)
                                 for r in common)
        record = Counter(cost_result(r, peer) for r in mip)
        report['cost'] = {k: record[k] for k in ('win', 'tie', 'loss', 'oa_only', 'peer_only', 'neither')}
    return report


def scale(rows):
    def group(items):
        known = [r for r in items if r['reference'] == 'opt']
        result = dict(total=len(items), known=len(known))
        for engine in ('oa', 'highs'):
            values = dict(rejected=sum(bool(r[engine]['reason']) for r in items),
                          closed=sum(r[engine]['closed'] for r in items),
                          unstable=sum(r[engine]['unstable'] for r in items))
            for metric in ('point', 'quality', 'dual', 'bounded', 'tight'):
                values[metric] = sum(r[engine][metric] for r in known)
            values['partial'] = sum(r[engine]['points'] > 0 and not r[engine]['point'] for r in known)
            result[engine] = values
        return result

    mip = [r for r in rows if r['family'] == 'mip']
    return {k: group([r for r in mip if k == 'all' or r['cohort'] == k]) for k in ('base', 'expanded', 'all')}


def score():
    panel = gap_copt.panel()
    refs = gap_audit.targets()
    expanded = {r['name'] for r in gap_copt.peers.table(gap_copt.EXTRA)}
    trials = defaultdict(list)
    meta = json.loads((DATA / 'cli-run.json').read_text())
    versions = {'oa': meta['version']}
    bounds = {}
    for e in ENGINES:
        if e == 'oa':
            observations = gap_witnesses.check()
            # Include even partial OA results in the cross-engine consistency check.
            for item in observations:
                key = (item['family'], item['name'])
                lower, upper = bounds.get(key, (None, None))
                result = item['result']
                if result['bound'] is not None:
                    v = float(Fraction(result['bound']))
                    lower = v if lower is None else max(v, lower)
                if result['objective'] is not None:
                    v = float(Fraction(result['objective']))
                    upper = v if upper is None else min(v, upper)
                bounds[key] = (lower, upper)
        else:
            peer = gap_audit.audit(e, bounds=bounds)
            for k in ('architecture', 'system', 'panel_sha256', 'repeats', 'wall_seconds', 'attempts', 'threads'):
                if meta[k] != peer[k]:
                    raise ValueError(f'Campaign mismatch for {e} {k}')
            versions[e] = peer['version']
            observations = [json.loads(line) for line in (DATA / (e + '.jsonl')).read_text().splitlines()]
        for r in observations:
            trials[r['family'], r['name'], e].append(r['result'])

    rows = []
    for k, model in sorted(panel.items()):
        target = 'opt' if refs.get(k) is not None else 'inf' if k in refs else 'unknown'
        row = dict(**model, reference=target, value=refs.get(k),
                   cohort='lp' if k[0] == 'lp' else 'expanded' if k[1] in expanded else 'base')
        for e in ENGINES:
            runs = trials[k[0], k[1], e]
            if len(runs) != meta['repeats'][k[0]]:
                raise ValueError(f'Missing repeat {k} {e}')
            row[e] = conclusion(runs, refs.get(k))
            if (target == 'inf' and row[e]['points']) or (target == 'opt' and row[e]['infeasible']):
                raise ValueError(f'Conflicting reference {k} {e}')
            if target == 'opt' and row[e]['optimal'] and row[e]['error'] > Fraction(1, 10**6):
                raise ValueError(f'Optimal result disagrees with reference {k} {e}')
        row['stage'] = stage(row)
        for e in ('copt', 'highs'):
            row[e + '_cost'] = cost_result(row, e)
        rows.append(row)

    summary = dict(date='2026-12-16', git=meta['git'], versions=versions, trials=meta['attempts'] * len(ENGINES),
                   proofs=meta['proofs'], hashes={p: sha256((DATA / p).read_bytes()).hexdigest() for p in FILES},
                   comparisons={e: radar(rows, e) for e in ('copt', 'highs', 'best')},
                   scale=scale(rows), stages=dict(Counter(r['stage'] for r in rows)),
                   scope=gap_families.scope(), families=gap_families.measure())
    return summary, rows


def display(v):
    if isinstance(v, Fraction):
        return format(float(v), '.10g')
    return int(v) if isinstance(v, bool) else v


def export(rows):
    def flatten(row):
        data = {k: display(v) for k, v in row.items() if k not in ENGINES}
        for e in ENGINES:
            data.update({e + '_' + k: display(v) for k, v in row[e].items()})
        return data

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=flatten(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(map(flatten, rows))
    return buf.getvalue()
