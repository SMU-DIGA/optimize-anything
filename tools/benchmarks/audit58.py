"""Account for every MIPLIB outcome of v58 relative to v57 at the 30-second limit.

Both runs are complete, pinned archives of the standard tier. HiGHS ran beside
each of them, so its own run-to-run changes are listed as a noise reference.
This derives diagnostics from the published reports, without solving.

The v58 run is not published yet. Until its archive is pinned, this stops.
"""
import argparse
from fractions import Fraction
import json

from . import audit56, final_catalog as c, final_report as report, final_runner as runner
from .peers import require

OUT = c.ROOT/'docs/rsi-v58'
BASE, CURRENT = 'miplib-v57-30s', 'miplib-v58-30s'
METRICS = ('feasible', 'near_reference', 'reference_10pct', 'bounded', 'optimal', 'infeasible')
SKIPPED = {'rejected', 'unsupported_size'}


def load(name, rows):
    require(name in report.STANDARD, 'Unpublished run '+name)
    data = json.loads((c.PUBLIC/(name+'.json')).read_bytes())
    track, sha = report.STANDARD[name]
    require(track == 'milp' and data['archive_sha256'] == sha == runner.file_sha(c.PUBLIC/(name+'.jsonl.xz'))
            and data['protocol'] == c.VERSION and data['models'] == len(rows)
            and data['trials'] == 4*len(rows) and not data['review_required']
            and data['meta']['tier'] == 'standard' and not data['meta']['cli_flags'],
            'Unverified run '+name)
    return data, audit56.read_table(c.PUBLIC/(name+'.csv'), rows)


def moved(old, new, engine, key):
    a, b = ({r['name'] for r in table if r[engine+'_'+key] == 'True'} for table in (old, new))
    return dict(both=len(a & b), gained=sorted(b-a), lost=sorted(a-b))


def spent(table, wall):
    """How many accepted models stopped early in both attempts."""
    ran = [r for r in table if not {r['oa_status_1'], r['oa_status_2']} <= SKIPPED]
    slow = [max(int(r['oa_elapsed_ns_1']), int(r['oa_elapsed_ns_2'])) for r in ran]
    return dict(accepted=len(ran), within_half=sum(t <= wall*10**9//2 for t in slow))


def analyze():
    rows = c.catalog('milp')
    (before, old), (after, new) = (load(name, rows) for name in (BASE, CURRENT))
    a, b = (data['meta'].copy() for data in (before, after))
    binaries = dict(v57=a.pop('binary_sha256'), v58=b.pop('binary_sha256'))
    require(a == b and binaries['v57'] != binaries['v58'], 'Expected two packages under one protocol')
    common = {key: dict(improved=[], worse=[], tied=0) for key in ('objective', 'bound')}
    for x, y in zip(old, new, strict=True):
        for key, sign in (('objective', -1), ('bound', 1)):
            if x['oa_'+key] and y['oa_'+key]:
                gain = (Fraction(y['oa_'+key]) - Fraction(x['oa_'+key])) * sign
                if gain:
                    common[key]['improved' if gain > 0 else 'worse'].append(x['name'])
                else:
                    common[key]['tied'] += 1
    totals = {label: {m: data['results'][engine][m] for m in (*METRICS, 'unresolved')}
              for label, data, engine in (('v57', before, 'oa'), ('v58', after, 'oa'),
                                          ('highs_with_v57', before, 'highs'),
                                          ('highs_with_v58', after, 'highs'))}
    certificates = {label: sum(v for k, v in data['results']['oa']['trial_status'].items()
                               if k.startswith(('exact_', 'certified_')))
                    for label, data in (('v57', before), ('v58', after))}
    wall = b['wall_seconds']
    return dict(protocol=c.VERSION, version='v58', baseline=BASE, wall_seconds=wall, models=len(rows),
                archives={BASE: before['archive_sha256'], CURRENT: after['archive_sha256']},
                binary_sha256=binaries, certificates=certificates, totals=totals,
                changes={m: moved(old, new, 'oa', m) for m in METRICS},
                # The same HiGHS build on the same models, in two separate runs.
                peer_noise={m: moved(old, new, 'highs', m) for m in ('feasible', 'optimal')},
                common=common, objectives=after['objectives'],
                time=dict(v57=spent(old, wall), v58=spent(new, wall)),
                shifted_geomean_ms={label: data['results'][engine]['shifted_geomean_ms']
                                    for label, data, engine in (('v57', before, 'oa'), ('v58', after, 'oa'),
                                                                ('highs_with_v58', after, 'highs'))})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    report.check_archive()
    summary = c.formatted(analyze())
    path = OUT/'summary.json'
    if args.write:
        OUT.mkdir(exist_ok=True)
        path.write_bytes(summary)
    require(path.read_bytes() == summary, 'Stale v58 diagnosis')
    print('Verified v58 transitions on every model against the pinned v57 run at the same limit.')


if __name__ == '__main__':
    main()
