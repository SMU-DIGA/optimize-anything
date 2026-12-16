"""Cross-check the two CVRPLIB panels used in the report and the homepage."""
import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

DATA = Path(__file__).resolve().parents[3] / 'docs/rsi-v23'
PANELS = {'regression': 'X', 'held_out': 'XML100'}
STAGES = ('base', 'v22', 'v23')


def read_csv(path):
    with (DATA / path).open(newline='') as stream:
        return list(csv.DictReader(stream))


def study():
    def entries(group):
        return {(r['name'], r['customers'], r['reference']) for r in group}

    report = json.loads((DATA/'summary.json').read_bytes())
    rules = json.loads((DATA/'protocol.json').read_bytes())['gate']
    if (rules['median_factor'] != [1, 2]
            or rules['minimum_strict_wins'] != {'regression': 85, 'held_out': 38}):
        raise ValueError('Review the acceptance targets quoted for vehicle routing')
    stages = {v: {} for v in STAGES}
    rows = read_csv('results.csv')
    for r in rows:
        stages[r['engine']][r['name']] = r
    if (report['attempts'] != 3 * len(stages['base']) or len(rows) != len(STAGES) * len(stages['base'])
            or report['archive']['results.csv'] != sha256((DATA/'results.csv').read_bytes()).hexdigest()):
        raise ValueError('Review the number of CVRPLIB runs and records')
    for version in STAGES:
        results = list(stages[version].values())
        for split, path, expected in (('regression', '../benchmarks/cvrp/instances.csv', 100),
                                      ('held_out', 'heldout.csv', 54)):
            models = [r for r in results if r['split'] == split]
            if len(models) != expected or entries(models) != entries(read_csv(path)):
                raise ValueError('Review the CVRPLIB population and reference costs')
            check_counts(models, report['by_split'][split][version])
        check_counts(results, report['total'][version])
    return report, stages


def check_counts(rows, stats):
    if stats['n'] != len(rows) or any(sum(int(r[k]) for r in rows) != stats[k] for k in
            ('feasible', 'matched', 'within_1pct', 'optimal', 'certified_1pct', 'stable', 'improved')):
        raise ValueError('CVRPLIB summary differs from the checked results')


def compare(ours):
    """Compare checked costs only. Search budgets and timing conventions differ."""
    meta = json.loads((DATA/'peer.json').read_bytes())
    limits = json.loads((DATA/'protocol.json').read_bytes())['limits']
    if (meta['solver'] != 'PyVRP' or meta['budget_s'] != 0.5 or meta['trials'] != len(ours) * 3
            or len(meta['seeds']) != 3 or meta['seeds'] != limits['seeds'] or limits['wall_s'] != 10 or any(
                sha256((DATA/name).read_bytes()).hexdigest() != meta['sha256'][name]
                for name in ('peers.csv', 'peer-trials.jsonl.gz'))):
        raise ValueError('Review PyVRP time limits, repeats and archived results')
    rows = read_csv('peers.csv')
    peer = {r['name']: r for r in rows}
    if set(peer) != set(ours) or len(peer) != meta['models'] or len(peer) != len(rows):
        raise ValueError('CVRP solver comparison requires the same panel')
    pairs = {}
    for split in PANELS:
        group = [name for name, r in ours.items() if r['split'] == split]
        shared = [name for name in group if peer[name]['checked'] == '1' and ours[name]['feasible'] == '1']
        gaps = [int(ours[name]['cost']) - int(peer[name]['cost']) for name in shared]
        pairs[split] = {
            'models': len(group), 'both': len(shared),
            'ours_better': sum(d < 0 for d in gaps), 'tie': gaps.count(0),
            'peer_better': sum(d > 0 for d in gaps),
            'ours_median_ms': median(float(ours[name]['median_ms']) for name in shared),
            'peer_median_ms': median(float(peer[name]['median_ms']) for name in shared),
        }
    return {'solver': meta['solver'], 'version': meta['version'], 'budget_s': meta['budget_s'],
            'by_split': pairs}
