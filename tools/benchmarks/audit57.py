"""Account for every MIPLIB outcome in v57 relative to both v56 runs.

The packaged rerun is the fixed primary baseline. The first v56 run is
retained as a sensitivity check, never substituted on a per-model basis.
This derives diagnostics from the pinned complete reports, without solving.
"""
import argparse
import json

from . import audit56, final_catalog as c, final_report as report, final_runner as runner, reader56
from .peers import require

OUT = c.ROOT/'docs/rsi-v57'
BASE = 'v56-package'
CURRENT = 'v57'
RUNS = ('v56', BASE, CURRENT)


def analyze():
    rows = c.catalog('milp')
    tables, archives, certs, binaries = {}, {}, {}, {}
    shared = None
    for key in RUNS:
        stem = c.PUBLIC/('miplib-'+key)
        data = json.loads(stem.with_suffix('.json').read_bytes())
        sha = runner.file_sha(stem.with_suffix('.jsonl.xz'))
        require(sha == data['archive_sha256'] == report.MIPLIB_ARCHIVES[key], 'Stale journal')
        archives[key] = sha
        meta = data['meta'].copy()
        binaries[key] = meta.pop('binary_sha256')
        if shared is None:
            shared = meta
        require(meta == shared and not meta['cli_flags'] and data['protocol'] == c.VERSION
                and data['models'] == len(rows) and data['trials'] == 4*len(rows)
                and not data['review_required'], 'Unverified or incomparable '+key+' run')
        statuses = data['results']['oa']['trial_status']
        certs[key] = sum(v for k, v in statuses.items() if k.startswith(('exact_', 'certified_')))
        tables[key] = audit56.read_table(stem.with_suffix('.csv'), rows)
    require(len(set(binaries.values())) == len(RUNS), 'Expected three distinct packages')
    reader56.published()
    reader = audit56.read_table(reader56.TABLE, rows)
    result = audit56.compare(rows, tables, reader, (BASE, CURRENT))
    first = audit56.compare(rows, tables, reader, ('v56', CURRENT))
    result['vs_first'] = first['changes']
    result.update(protocol=c.VERSION, version=CURRENT, baseline=BASE, archives=archives,
                  binary_sha256=binaries, certificates=certs, reader_sha256=reader56.PIN)
    # Track the same cohort selected *before* v57 development, including
    # unreadable inputs. This is a diagnosis, not a held-out test.
    persistent, only_bound, finished = [], [], dict(both=0, oa_only=[], highs_only=[], neither=0)
    for a, b, now in zip(*(tables[k] for k in RUNS), strict=True):
        name = now['name']
        if all(x['oa_feasible']=='False' and x['highs_feasible']=='True' for x in (a,b)):
            persistent.append((name, now['oa_feasible']=='True'))
        if now['oa_bounded']=='True' and now['oa_feasible']=='False':
            only_bound.append(name)
        oa, highs = (any(now[e+'_'+k]=='True' for k in ('optimal','infeasible'))
                     for e in ('oa','highs'))
        if oa == highs:
            finished['both' if oa else 'neither'] += 1
        else:
            finished['oa_only' if oa else 'highs_only'].append(name)
    result['prior_peer_only'] = dict(models=len(persistent),
                                     recovered=[name for name, ok in persistent if ok],
                                     still_missing=[name for name, ok in persistent if not ok])
    result['bound_only'] = only_bound
    result['finished'] = finished
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    report.check_archive()
    summary = c.formatted(analyze())
    path = OUT/'summary.json'
    if args.write:
        path.write_bytes(summary)
    require(path.read_bytes() == summary, 'Stale v57 diagnosis')
    print('Verified v57 transitions on every model against both pinned v56 runs.')


if __name__ == '__main__':
    main()
