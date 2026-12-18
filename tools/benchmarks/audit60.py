"""Audit the complete, standard-tier Netlib LP comparison for RSI v60.

The offline check reproduces the comparison from the pinned journals.
Publishing with --write requires --replay to check both sets of certificates
against the original models with the independent LP reader and rational verifier.
"""
import argparse
import csv
from fractions import Fraction
from io import StringIO

from . import audit59, final_catalog as c, final_report as report, final_runner as runner
from .peers import decode, digest, require

OUT = c.ROOT/'docs/rsi-v60'
BASE, CURRENT = 'v59', 'v60'
PIN = '56ef646299c3f4897210e892841a4d80f80bdfd5516eea0508db906e915a59a6'


def expected():
    raw = (OUT/'protocol.json').read_bytes()
    require(digest(raw) == PIN, 'Changed v60 protocol')
    plan = decode(raw)
    require(plan['track'] == 'lp' and plan['version'] == CURRENT and plan['protocol'] == c.VERSION
            and plan['baseline'] == f'netlib-{BASE}-30s'
            and set(plan['metrics']) == {*audit59.METRICS, 'unresolved'}, 'Incorrect v60 scope')
    candidate = dict(plan['candidate'], track='lp', population_sha256=plan['population_sha256'])
    baseline = dict(candidate, binary_sha256=plan['baseline_binary_sha256'])
    require(baseline == audit59.expected()[BASE] and baseline != candidate,
            'Only the executable may differ from the frozen v59 run')
    return {BASE: baseline, CURRENT: candidate}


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


def compare(old, new):
    """Keep v59's exact endpoint tests. Count each strictly improved model once."""
    study = audit59.compare(old, new)
    common = study['common']
    improved = set(study['changes']['optimal']['gained'])
    improved.update(common['objective']['improved'], common['bound']['improved'])
    study['strictly_improved'] = sorted(improved)
    acceptance = study['acceptance']
    criteria = acceptance['criteria']
    del criteria['gained_optimum']
    criteria['strict_improvement'] = bool(improved)
    acceptance['numerical_criteria_met'] = all(criteria.values())

    # Report relative gaps separately. Acceptance is based on the exact endpoints.
    gaps = dict(improved=[], worse=[], tied=0)
    for a, b in zip(old, new, strict=True):
        if a['oa_gap'] and b['oa_gap']:
            change = Fraction(b['oa_gap']) - Fraction(a['oa_gap'])
            if change:
                gaps['improved' if change < 0 else 'worse'].append(b['name'])
            else:
                gaps['tied'] += 1
    common['gap'] = gaps
    return study


def analyze(*, replay_proofs=False):
    tables, certificates, archives, binaries, totals = {}, {}, {}, {}, {}
    for version in (BASE, CURRENT):
        archive, data, tables[version] = load(version)
        archives[version] = data['archive_sha256']
        binaries[version] = data['meta']['binary_sha256']
        statuses = data['results']['oa']['trial_status']
        certificates[version] = sum(n for k, n in statuses.items() if k in report.PROOFS)
        if replay_proofs:
            require(audit59.replay(archive, data) == certificates[version], 'Incomplete replay ' + version)
        for engine, label in (('oa', version), ('highs', 'highs_with_'+version)):
            totals[label] = {k: data['results'][engine][k] for k in
                             (*audit59.METRICS, 'unresolved', 'near_reference', 'reference_10pct',
                              'reference_values', 'shifted_geomean_ms', 'solved_within_ms')}
    study = compare(tables[BASE], tables[CURRENT])
    study.update(protocol=c.VERSION, protocol_sha256=PIN, version=CURRENT, baseline=BASE,
                 wall_seconds=runner.WALL, models=len(tables[CURRENT]), archives=archives,
                 binary_sha256=binaries, certificates=certificates, totals=totals)
    return study


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='check the committed summary (default)')
    mode.add_argument('--write', action='store_true', help='regenerate the summary after replay')
    parser.add_argument('--replay', action='store_true', help='verify both runs on cached originals')
    args = parser.parse_args(argv)
    if args.write and not args.replay:
        parser.error('--write requires --replay')
    result = analyze(replay_proofs=args.replay)
    summary = c.formatted(result)
    path = OUT/'summary.json'
    if args.write:
        path.write_bytes(summary)
    require(path.read_bytes() == summary, 'Stale v60 diagnosis')
    print('Checked both complete Netlib journals and the v60 comparison.')
    if args.replay:
        for version, count in result['certificates'].items():
            print(f'Replayed all {count} OA certificates for {version} with milp.verify.')
        passed = result['acceptance']['numerical_criteria_met']
        print('v60 acceptance criteria met.' if passed else 'v60 acceptance criteria not met.')


if __name__ == '__main__':
    main()
