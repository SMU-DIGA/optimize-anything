"""Compare the peer journal with references and the latest research versions, after timing.

Peer objectives and bounds are reported floating-point values. Only the research versions carry
exact proofs, so a peer `optimal` here means the solver's own status on every repeat.
"""
import argparse
import csv
from fractions import Fraction as F
from io import StringIO
import json
from pathlib import Path
from statistics import median, quantiles
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from peers import ENGINES, OURS, PUBLIC, REPEATS, ROOT, SIZES, archive, digest, require, table

# A refused model was never attempted. Timeouts, crashes and import errors are attempts that failed.
REFUSED = 'license_limit'
NEAR, SAME = 0.01, 1e-6
FIELDS = ('family', 'name', 'variables', 'constraints', 'engine', 'status', 'ran', 'solved', 'optimal',
          'objective', 'bound', 'gap', 'median_ms', 'first_ms', 'target_ms', 'proof_ms',
          'reference', 'scaled_error', 'within_1pct', 'matched', 'below_reference')


def ours():
    return {(family, r['name']): r for family, (version, path) in OURS.items()
            for r in table(ROOT/path) if r['engine'] == version}


def reference(family, row):
    """The exact v16 optimum for an LP, or the MIPLIB optimum recorded by v19."""
    if family == 'lp':
        return float(F(row['objective'])) if row['objective'] else None
    return float(row['v38_value']) if row['v38_status'] == 'opt' else None


def ms(values):
    return round(1000 * median(values), 3) if None not in values else ''


def rows(data, trials, latest):
    groups = {}
    for trial in trials:
        groups.setdefault((trial['family'], trial['name'], trial['engine']), []).append(trial['result'])
    for (family, name), model in data.items():
        target = reference(family, latest[family, name])
        for engine in ENGINES:
            attempts = groups[family, name, engine]
            require(len(attempts) == REPEATS[family], 'Incomplete peer repeats')
            statuses = [r['status'] for r in attempts]
            upper = [r.get('objective') for r in attempts]
            lower = [r.get('bound') for r in attempts]
            solved = None not in upper
            row = dict(family=family, name=name, variables=model['variables'], constraints=model['constraints'],
                       engine=engine, status='|'.join(statuses), ran=int(REFUSED not in statuses),
                       solved=int(solved), optimal=int(all(s == 'optimal' for s in statuses)),
                       objective='', bound='', gap='', reference='', scaled_error='',
                       within_1pct=0, matched=0, below_reference=0,
                       median_ms=ms([r['elapsed_s'] for r in attempts]),
                       **{key + '_ms': ms([r.get(key + '_s') for r in attempts])
                          for key in ('first', 'target', 'proof')})
            if None not in lower:
                row['bound'] = repr(min(lower))
            if solved:
                worst = max(upper)
                row['objective'] = repr(worst)
                if None not in lower:
                    row['gap'] = repr(max(0.0, worst - min(lower)) / max(1.0, abs(worst)))
                if target is not None:
                    error = abs(worst - target) / max(1.0, abs(target))
                    row.update(reference=repr(target), scaled_error=repr(error),
                               within_1pct=int(error <= NEAR), matched=int(error <= SAME),
                               below_reference=int(min(upper) < target - SAME * max(1.0, abs(target))))
            yield row


def split(mine, theirs):
    return dict(both=sum(a and b for a, b in zip(mine, theirs)),
                peer_only=sum(b and not a for a, b in zip(mine, theirs)),
                ours_only=sum(a and not b for a, b in zip(mine, theirs)),
                neither=sum(not a and not b for a, b in zip(mine, theirs)))


def pace(pairs):
    """Median and 90th percentile over models where both sides have the moment."""
    pairs = [(float(a), float(b)) for a, b in pairs if a != '' and b != '']
    if not pairs:
        return dict(models=0)
    def p90(values):
        return round(quantiles(values, n=10, method='inclusive')[-1], 3) if len(values) > 1 else values[0]
    mine, theirs = zip(*pairs)
    return dict(models=len(pairs), ours_median_ms=round(median(mine), 3), peer_median_ms=round(median(theirs), 3),
                ours_p90_ms=p90(mine), peer_p90_ms=p90(theirs),
                median_ratio=round(median(a / b for a, b in pairs), 3))


def versus(family, items, latest):
    """Head to head on the models this peer could run."""
    items = [r for r in items if r['ran']]
    mine = [latest[family, r['name']] for r in items]
    if family == 'lp':
        proved = [m['fresh'] == '1' for m in mine]
        solved = [bool(r['optimal']) for r in items]
        both = [(m['median_ms'], r['proof_ms']) for m, r, a, b in zip(mine, items, proved, solved) if a and b]
        return dict(models=len(items), proof=split(proved, solved), proof_time=pace(both))
    feasible = [m['feasible'] == '1' for m in mine]
    solved = [bool(r['solved']) for r in items]
    better = dict(ours_better=0, tie=0, peer_better=0)
    for m, r, a, b in zip(mine, items, feasible, solved):
        if a and b:
            cost, peer = float(F(m['cost'])), float(r['objective'])
            margin = SAME * max(1.0, abs(peer))
            better['ours_better' if cost < peer - margin else 'peer_better' if cost > peer + margin else 'tie'] += 1
    known = [(m, r) for m, r in zip(mine, items) if m['v38_status'] == 'opt']
    return dict(models=len(items), solution=split(feasible, solved),
                within_1pct=dict(models=len(known),
                                 **split([m['within_1pct'] == '1' for m, _ in known],
                                         [bool(r['within_1pct']) for _, r in known])),
                proof=split([m['optimal'] == '1' for m in mine], [bool(r['optimal']) for r in items]),
                objective=better,
                first_solution_time=pace([(m['first_ms'], r['first_ms']) for m, r, a, b
                                          in zip(mine, items, feasible, solved) if a and b]))


def summary(items, latest):
    out = {}
    for family, (version, _) in OURS.items():
        block = dict(version=version, models=SIZES[family], repeats=REPEATS[family], engines={}, versus={})
        for engine in ENGINES:
            group = [r for r in items if r['family'] == family and r['engine'] == engine]
            ran = [r for r in group if r['ran']]
            block['engines'][engine] = dict(
                ran=len(ran), license_limit=sum('license_limit' in r['status'].split('|') for r in group),
                solved=sum(r['solved'] for r in ran), optimal=sum(r['optimal'] for r in ran),
                infeasible=sum(set(r['status'].split('|')) == {'infeasible'} for r in ran),
                within_1pct=sum(r['within_1pct'] for r in ran), matched=sum(r['matched'] for r in ran),
                below_reference=sum(r['below_reference'] for r in ran),
                target_reached=sum(r['target_ms'] != '' for r in ran),
                optimal_under_1s=sum(r['proof_ms'] != '' and r['proof_ms'] <= 1000 for r in ran),
                median_ms=round(median(r['median_ms'] for r in ran), 3) if ran else None)
            block['versus'][engine] = versus(family, group, latest)
        names = {r['name'] for r in items if r['family'] == family and r['ran']}
        block['covered'] = len(names)
        out[family] = block
    return out


def render():
    data, trials = archive()
    latest = ours()
    items = list(rows(data, trials, latest))
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator='\n')
    writer.writeheader()
    writer.writerows(items)
    results = stream.getvalue().encode()
    report = dict(families=summary(items, latest), attempts=len(trials),
                  files={name: digest((PUBLIC/name).read_bytes())
                         for name in ('protocol.json', 'run.json', 'trials.jsonl.gz')} | {'results.csv': digest(results)})
    return {'results.csv': results,
            'summary.json': json.dumps(report, indent=2, sort_keys=True, allow_nan=False).encode() + b'\n'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    for name, payload in render().items():
        if args.check:
            require((PUBLIC/name).read_bytes() == payload, f'Stale peer {name}. Run python3 tools/benchmarks/peers_report.py')
        else:
            (PUBLIC/name).write_bytes(payload)
    print('Peer results and summary are in sync.')
