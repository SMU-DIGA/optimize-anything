"""Quality gates for the experimental tracks. No speed score and no pooled vote."""
from collections import Counter
from fractions import Fraction as F

from registry import require

TRACKS = ('linear', 'convex', 'nonconvex', 'combinatorial', 'blackbox')
SPLITS = ('train', 'holdout')


def check(row, key):
    result = row[key]
    objective, bound = result['objective'], result['bound']
    if objective is None:
        require(bound is None and result['status'] in ('no_point', 'size', 'timeout', 'infeasible'), 'invalid miss')
        if result['status'] == 'infeasible':
            require('reference' not in row and row['track'] == 'linear', 'invalid infeasibility')
        return None, None
    sign = 1 if row['sense'] == 'min' else -1
    x = sign * F(objective)
    b = sign * F(bound) if bound is not None else None
    require(b is None or b <= x, 'inconsistent bound')
    expected = 'point' if b is None else 'exact' if b == x else 'bounded'
    require(result['status'] == expected, 'wrong proof label')
    if 'reference' in row:
        ref, tolerance = sign * F(row['reference']), F(row.get('tolerance', '0'))
        require(x >= ref - tolerance and (b is None or b <= ref + tolerance),
                f"{row['name']} contradicts reference")
    if row['track'] == 'blackbox':
        require(b is None and result.get('evaluations') == row['budget'], 'unequal budget')
    return x, b


def compare(row):
    """No incumbent, lower bound or proof may regress, in the original sense."""
    require(row['sense'] in ('min', 'max'), 'invalid direction')
    old, lower = check(row, 'baseline')
    new, bound = check(row, 'candidate')
    if row['baseline']['status'] == 'infeasible':
        require(new is None, 'point contradicts infeasibility')
        return 'tie' if row['candidate']['status'] == 'infeasible' else 'loss'
    if row['candidate']['status'] == 'infeasible':
        require(old is None, 'infeasibility contradicts checked point')
        return 'win'
    if row['baseline']['status'] == 'size':
        return 'extension' if new is not None else 'miss'
    if new is None:
        return 'loss' if old is not None or row['candidate']['status'] == 'timeout' else 'miss'
    if old is None:
        return 'win'
    require((lower is None or lower <= new) and (bound is None or bound <= old),
            'a checked point contradicts the other solver’s bound')
    if new > old or (lower is not None and (bound is None or bound < lower)):
        return 'loss'
    return 'win' if new < old or lower != bound else 'tie'


def summarize(rows):
    counts = Counter(compare(r) for r in rows)
    stats = {key: counts[key] for key in ('win', 'tie', 'loss', 'miss', 'extension')}
    stats['n'] = len(rows)
    for key in ('baseline', 'candidate'):
        statuses = Counter(r[key]['status'] for r in rows)
        stats[key] = dict(points=sum(statuses[s] for s in ('point', 'bounded', 'exact')),
                          exact=statuses['exact'], bounded=statuses['bounded'],
                          size=statuses['size'], timeout=statuses['timeout'], infeasible=statuses['infeasible'])
    return stats


def decisions(rows):
    """Choose on training only. A rejected choice never falls through to a runner-up."""
    result = {}
    for track in TRACKS:
        panel = [row for row in rows if row['track'] == track]
        methods = ('de', 'cma') if track == 'blackbox' else ('specialist',)
        by_method = {}
        for method in methods:
            sample = [r for r in panel if r['entry'] == method]
            groups = {split: [r for r in sample if r['split'] == split] for split in SPLITS}
            require(all(groups.values()), f'empty split for {track}/{method}')
            data = {split: summarize(group) for split, group in groups.items()}
            data['all'] = summarize(sample)
            if track == 'blackbox':
                for split, group in groups.items():
                    families = {r['family'] for r in group}
                    data[split]['families'] = {
                        f: summarize([r for r in group if r['family'] == f]) for f in sorted(families)}
            by_method[method] = data

        def passes(stats):
            if track != 'blackbox':
                return stats['loss'] == 0
            return (stats['win'] * 2 > stats['n'] and
                    stats['baseline']['points'] == stats['candidate']['points'] == stats['n'] and
                    all(s['win'] >= s['loss'] for s in stats['families'].values()))

        eligible = [m for m in methods if passes(by_method[m]['train']) and
                    by_method[m]['train']['win'] + by_method[m]['train']['extension'] > 0]
        selected = max(eligible, key=lambda m: by_method[m]['train']['win'], default=None)
        accepted = bool(selected and passes(by_method[selected]['holdout']))
        result[track] = dict(training_choice=selected, retained=selected if accepted else None,
                             decision='promote' if accepted else 'keep', methods=by_method)
    return result
