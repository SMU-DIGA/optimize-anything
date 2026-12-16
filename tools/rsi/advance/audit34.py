"""Verify default and opt-in MPS runs independently on every MILP in the COPT panel."""
import argparse
import csv
from io import StringIO
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from advance import audit
from advance.panel import PUBLIC, digest
from milp.verify import require

DIRECTORY = PUBLIC.with_name('rsi-v34')
MODES = ('default', 'hybrid')


def summary(data, old):
    stages = {}
    for version in audit.stages('mip', 'default') + ['hybrid']:
        key = 'v' + version if version.isdigit() else version
        rs = [r for r in data if r['stage'] == key]
        require(len(rs) == 38, 'Missing results')
        stages[version] = dict(models=len(rs), **{k:sum(r[k] for r in rs)
            for k in ('feasible', 'optimal', 'near', 'improved', 'better_point', 'better_bound')})
    a, b, c, d, h = stages.values()
    a['accepted'] = a['feasible'] >= old['stages']['30']['feasible'] and a['near'] >= old['stages']['30']['near']
    b['accepted'] = b['feasible'] >= 31 and b['feasible'] >= a['feasible'] + 3
    c['accepted'] = c['better_point'] >= 3 and c['near'] >= b['near'] + 2
    ref = old['copt']
    goals = dict(lp_optimal=(9*ref['lp']['optimal']+9)//10,
                 mip_feasible=(9*ref['mip']['feasible']+9)//10,
                 mip_within_1pct=(9*ref['mip']['near']+9)//10)
    def passed(row):
        return (old['stages']['25']['optimal'] >= goals['lp_optimal']
                and row['feasible'] >= goals['mip_feasible']
                and row['near'] >= goals['mip_within_1pct'])
    d['accepted'] = d['optimal'] > c['optimal'] and passed(d)
    h['accepted'] = passed(h)
    return dict(version='v34', stages=stages, copt=ref, near_copt=goals,
                reached={'default':passed(d),'hybrid':passed(h)},
                v31_summary_sha256=digest((PUBLIC/'summary.json').read_bytes()))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--directory', type=Path, default=DIRECTORY)
    ap.add_argument('--archive', type=Path, help='Directory of raw default/ and hybrid/ run logs')
    ap.add_argument('--full', action='store_true')
    ap.add_argument('--cross', action='store_true')
    args = ap.parse_args()
    out = args.directory
    data, binaries, files = [], set(), ['protocol.json', 'results.csv']
    total = timeouts = 0
    for mode in MODES:
        work = out/mode
        if args.archive:
            work.mkdir()
            audit.archive(args.archive/mode, work, mode)
        records, binary = audit.verify_records(work, args.full, args.cross and mode=='default', mode)
        data.extend(audit.aggregate(records, PUBLIC, mode))
        total += len(records)
        binaries.add(binary)
        timeouts += sum(t['state']=='timeout' for t in records.values())
        files.extend(mode+'/'+f for f in ('trials.jsonl.gz', 'proofs.jsonl.gz'))
    require(len(binaries)==1 and total==228, 'Expected 228 attempts on one binary')
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(data[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(data)
    result = buf.getvalue().encode()
    if args.archive:
        with (out/'results.csv').open('xb') as f:
            f.write(result)
    stats = summary(data, json.loads((PUBLIC/'summary.json').read_bytes()))
    protocol = json.loads((out/'protocol.json').read_bytes())
    require(protocol['near_copt']==stats['near_copt'], 'Thresholds changed')
    stats.update(trials=total, timeouts=timeouts, binary_sha256=binaries.pop(),
                 sha256={f:digest((out/f).read_bytes()) for f in files})
    if args.archive:
        with (out/'summary.json').open('x') as f:
            json.dump(stats, f, indent=2)
            f.write('\n')
    require((out/'results.csv').read_bytes()==result and
            json.loads((out/'summary.json').read_bytes())==stats, 'Changed scores')
    print(total, 'attempts,', timeouts, 'timeouts', stats['reached'])
    for k, v in stats['stages'].items():
        print(k, v)


if __name__ == '__main__':
    main()
