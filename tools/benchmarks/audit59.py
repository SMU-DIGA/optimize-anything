"""Compare both complete standard-tier Netlib runs.

The default check rebuilds the published tables from pinned journals offline.
With --replay, also check every OA witness from both runs on the original
MPS using the historical LP reader and Fraction arithmetic in milp.verify.
"""
import argparse
import csv
from fractions import Fraction
from io import StringIO
import lzma
import sys

from . import final_catalog as c, final_report as report, final_runner as runner
from .peers import decode, digest, require

OUT = c.ROOT/'docs/rsi-v59'
BASE, CURRENT = 'v57', 'v59'
PIN = '78219e19eeff7e679d9654e786237af12c32c8d8cb0e847cbaf499d90190cedb'
METRICS = ('feasible', 'bounded', 'within_1pct', 'optimal', 'infeasible')


def expected():
    """Only the executable may differ between the two frozen LP campaigns."""
    raw = (OUT/'protocol.json').read_bytes()
    require(digest(raw) == PIN, 'Changed v59 protocol')
    plan = decode(raw)
    require(plan['track'] == 'lp' and plan['version'] == CURRENT and plan['protocol'] == c.VERSION
            and plan['baseline'] == f'netlib-{BASE}-30s'
            and set(plan['metrics']) == {*METRICS, 'unresolved'}, 'Incorrect v59 scope')
    new = dict(plan['candidate'], track='lp', population_sha256=plan['population_sha256'])
    old = dict(new, binary_sha256=plan['baseline_binary_sha256'])
    require(old != new, 'Expected distinct packages')
    return {BASE: old, CURRENT: new}


def load(version):
    stem = f'netlib-{version}-30s'
    require(stem in report.STANDARD, 'Unpublished run ' + stem)
    archive = c.PUBLIC/(stem+'.jsonl.xz')
    data, table = report.report('lp', archive, replay=False)
    require(report.STANDARD[stem] == ('lp', data['archive_sha256']) and data['meta'] == expected()[version]
            and not data['review_required']
            and (c.PUBLIC/(stem+'.json')).read_bytes() == c.formatted(data)
            and (c.PUBLIC/(stem+'.csv')).read_bytes() == table, 'Stale report ' + stem)
    return archive, data, list(csv.DictReader(StringIO(table.decode())))


def verify_lp(p, proof):
    """Recompute the exact endpoints and claim without the current CLI checker."""
    from tools.rsi.milp import verify
    evidence = proof['evidence']
    require(type(evidence) is dict and set(evidence) == {'point', 'prices'}, 'Unexpected LP evidence')

    def vector(tokens, n):
        require(type(tokens) is list and len(tokens) == n and
                all(type(t) is str and len(t) <= 8192 for t in tokens), 'Invalid LP vector')
        return [report.value(t, 'oa') for t in tokens]

    point, prices = evidence['point'], evidence['prices']
    require(point is not None or prices is not None, 'Empty LP evidence')
    u = l = None
    if point is not None:
        u = verify.objective(p, vector(point, len(p['cost'])))
    if prices is not None:
        l = verify.bound(p, vector(prices, len(p['rows'])))
        require(l is not None and (u is None or l <= u), 'Invalid LP bound')
    claim = ('certified_lower_bound' if u is None else 'exact_feasible' if l is None
             else 'exact_optimal' if u == l else 'certified_global_gap')
    return dict(accepted=True, claim=claim, objective=None if u is None else str(u),
                global_bound=None if l is None else str(l))


def replay(archive, data):
    sys.path.insert(0, str(c.ROOT/'tools/rsi'))
    try:
        from lp16.reader import read
    finally:
        sys.path.pop(0)
    count = 0
    rows = c.catalog('lp')
    with lzma.open(archive, 'rb') as stream:
        meta = report.record(stream)
        require(meta == data['meta'], 'Changed journal header')
        cap, kept = report.header(meta, 'lp', rows, published=True)
        for i, (row, (source_row, source)) in enumerate(zip(rows, c.sources('lp'), strict=True)):
            require(row == source_row, 'Reordered Netlib source')
            p = read(report.model_bytes(source, row))
            for rep, engine in runner.order(i):
                trial = report.record(stream)
                report.trial(trial, row, rep, engine, lambda proof: verify_lp(p, proof), cap, kept)
                count += trial['proof'] is not None
        require(not stream.read(1), 'Trailing trials')
    require(runner.file_sha(archive) == data['archive_sha256'], 'Changed journal')
    return count


def compare(old, new):
    changes = {}
    for key in METRICS:
        a, b = ({r['name'] for r in table if r['oa_'+key] == 'True'} for table in (old, new))
        changes[key] = dict(both=len(a & b), gained=sorted(b-a), lost=sorted(a-b),
                            neither=len(new)-len(a | b))
    common = {key: dict(improved=[], worse=[], tied=0) for key in ('objective', 'bound')}
    unresolved = []
    for x, y in zip(old, new, strict=True):
        require((x['name'], x['sha256']) == (y['name'], y['sha256']), 'Changed LP identity')
        for key, sign in (('objective', -1), ('bound', 1)):
            a, b = x['oa_'+key], y['oa_'+key]
            if a and b:
                gain = sign * (Fraction(b) - Fraction(a))
                if gain:
                    common[key]['improved' if gain > 0 else 'worse'].append(y['name'])
                else:
                    common[key]['tied'] += 1
        if y['oa_optimal'] == y['oa_infeasible'] == 'False':
            unresolved.append(dict(name=y['name'], **{k: y['oa_'+k] or None for k in
                                   ('status_1', 'status_2', 'objective', 'bound', 'gap')}))
    criteria = dict(gained_optimum=bool(changes['optimal']['gained']),
                    retained_optima=not changes['optimal']['lost'],
                    retained_points=not changes['feasible']['lost'],
                    retained_bounds=not changes['bounded']['lost'],
                    no_worse_objective=not common['objective']['worse'],
                    no_weaker_bound=not common['bound']['worse'])
    acceptance = dict(criteria=criteria, numerical_criteria_met=all(criteria.values()),
                      independent_replay_required=True)
    return dict(changes=changes, common=common, unresolved=unresolved, acceptance=acceptance)


def analyze(*, replay_proofs=False):
    runs = {v: load(v) for v in (BASE, CURRENT)}
    certificates, archives, binaries, totals = {}, {}, {}, {}
    for version, (archive, data, _) in runs.items():
        archives[version] = data['archive_sha256']
        binaries[version] = data['meta']['binary_sha256']
        statuses = data['results']['oa']['trial_status']
        certificates[version] = sum(n for k, n in statuses.items() if k in report.PROOFS)
        if replay_proofs:
            require(replay(archive, data) == certificates[version], 'Incomplete replay ' + version)
        for engine, label in (('oa', version), ('highs', 'highs_with_'+version)):
            totals[label] = {k: data['results'][engine][k] for k in
                             (*METRICS, 'unresolved', 'near_reference', 'reference_10pct',
                              'reference_values', 'shifted_geomean_ms')}
    result = compare(runs[BASE][2], runs[CURRENT][2])
    result.update(protocol=c.VERSION, protocol_sha256=PIN, version=CURRENT, baseline=BASE,
                  wall_seconds=runner.WALL,
                  models=runs[CURRENT][1]['models'], archives=archives, binary_sha256=binaries,
                  certificates=certificates, totals=totals)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='check the committed summary (default)')
    mode.add_argument('--write', action='store_true', help='regenerate the summary')
    parser.add_argument('--replay', action='store_true', help='also verify both runs on cached originals')
    args = parser.parse_args()
    result = analyze(replay_proofs=args.replay)
    summary = c.formatted(result)
    path = OUT/'summary.json'
    if args.write:
        OUT.mkdir(exist_ok=True)
        path.write_bytes(summary)
    require(path.read_bytes() == summary, 'Stale v59 diagnosis')
    print('Checked both complete Netlib journals and the v59 comparison.')
    if args.replay:
        for version, count in result['certificates'].items():
            print(f'Replayed all {count} OA certificates for {version} with milp.verify.')
        passed = result['acceptance']['numerical_criteria_met']
        print('v59 acceptance criteria met.' if passed else 'v59 acceptance criteria not met.')


if __name__ == '__main__':
    main()
