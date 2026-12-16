"""Audit the 56 traced release-package launches without rerunning searches.

--check verifies the pinned archive, input identities, paired comparisons and
frozen challenger agreement. --replay also needs the OR-Library and v42 MIPLIB
caches to recompute each endpoint from its original model and certificate.
"""
import argparse
from collections import Counter
from fractions import Fraction as F
import gzip
from pathlib import Path
from statistics import median

from . import cli42, external43 as ext, fresh39, transfer42
from .peers import decode, digest, encode, require
from advance import check

PANELS = ('public', 'synthetic', 'miplib')
BINARY = '33ea5748c746c85d55ba358b41c7e2f4ae55897e66af78e2fd142197599d134a'
SOURCE = '6a5c6bc3595382186c94060ec688ad199db5a0306da2dcf8fedeaba794d89144'
EXTERNAL = '2dd20c710f2d8150530e1458d22bf27db797c065015ef81f13020b8601f7fcd0'
JOURNAL = 'package-trials.jsonl.gz'
ARCHIVE = '3518b8b43eee13129120b1a3b4f3b2862d6f3f9487b3d6ac8dd200391de27b71'


def inputs(exact):
    data = ext.inputs(ext.CACHE) if exact else {}
    for model in ext.frozen()['models']:
        yield 'public', model, data.get(model['name'])
    for model, raw, _ in transfer42.generate():
        yield 'synthetic', model, raw
    for model, raw in cli42.selection(exact):
        yield 'miplib', model, raw


def bundles(t):
    final = t['proof']
    require(set(final) == {'format', 'sha256', 'evidence'} and final['format'] == check.SCHEMA
            and final['sha256'] == t['sha256'], 'Bad proof identity')
    before = final if t['before'] == 'final' else dict(final, evidence=t['before'])
    return before, final


def replay(raw, proof):
    result = check.replay(raw, proof)
    require(result['accepted'], 'Rejected bundle')
    return [result[k] for k in ('claim', 'objective', 'global_bound')]


def archive(folder):
    source = b''.join((folder/f'release-{p}.jsonl').read_bytes() for p in PANELS)
    require(digest(source) == SOURCE, 'Changed release logs')
    records = []
    for t, (_, _, raw) in zip(map(decode, source.splitlines()), inputs(True), strict=True):
        records.append(encode(dict(t, endpoints=[replay(raw, b) for b in bundles(t)])))
    return gzip.compress(b'\n'.join(records)+b'\n', mtime=0)


def frozen():
    blob = (ext.PUBLIC/ext.JOURNAL).read_bytes()
    require(digest(blob) == EXTERNAL, 'Changed challenger log')
    trials = [r for r in map(decode, gzip.decompress(blob).splitlines()[1:]) if r['engine'] == 'v43']
    return {m['name']: [r for r in trials if r['name'] == m['name']] for m in ext.frozen()['models']}


def prices_changed(a, b):
    """Only count differences restricted to rational values of matching sparse price entries."""
    if a == b:
        return 0
    if isinstance(a, list) and isinstance(b, list):
        return sum(prices_changed(x, y) for x, y in zip(a, b, strict=True))
    require(type(a) is type(b) is dict and a.keys() == b.keys(), 'Different witness structures')
    count = 0
    for k in a:
        if k == 'price':
            for (i, v), (j, w) in zip(a[k], b[k], strict=True):
                require(i == j, 'Changed price support')
                count += F(v) != F(w)
        else:
            count += prices_changed(a[k], b[k])
    return count


def paired(t, panel, model, raw, peers):
    require((t['panel'], t['name'], t['sha256'], t['binary']) ==
            (panel, model['name'], model['sha256'], BINARY), 'Wrong input, order or package')
    require(0 < t['elapsed'] <= 33 and (t['stats']['ran'] or t['before'] == 'final'), 'Bad trace')
    row = dict(panel=panel, name=t['name'], sha256=t['sha256'], elapsed_s=t['elapsed'],
               ran=int(t['stats']['ran']), stopped=t['stats'].get('stopped'), nodes=t['stats'].get('nodes'),
               frozen_bundle_equal=None, frozen_endpoints_equal=None, changed_prices=None)
    for label, proof, endpoint in zip(('before', 'after'), bundles(t), t['endpoints'], strict=True):
        if raw is not None:
            require(replay(raw, proof) == endpoint, 'Claim does not replay')
        status, cost, bound = endpoint
        u, l = (None if s is None else F(s) for s in (cost, bound))
        gap = None if u is None or l is None else 100*(u-l)/max(1, abs(u))
        require(gap is None or gap >= 0, 'Inverted bound')
        row.update({label+'_'+k: v for k, v in dict(status=status, cost=u, bound=l, gap_pct=gap).items()})
    for key, sense in [('cost', -1), ('bound', 1)]:
        a, b = row['before_'+key], row['after_'+key]
        require(a is None or (b is not None and sense*(b-a) >= 0), 'Regressed '+key)
        row[key+'_change'] = 'absent' if b is None else 'new' if a is None else 'tie' if a == b else 'win'
    if panel == 'public':
        records = peers[t['name']]
        require(len(records) == 2, 'Missing public repeat')
        row['frozen_bundle_equal'] = int(all(encode(t['proof']) == encode(r['proof']) for r in records))
        row['frozen_endpoints_equal'] = int(all(
            [r['result'][k] for k in ('status', 'objective', 'bound')] == t['endpoints'][1] for r in records))
        row['changed_prices'] = max(prices_changed(t['proof'], r['proof']) for r in records)
    return row


def summary(rows):
    paired = [r for r in rows if r['before_gap_pct'] is not None and r['after_gap_pct'] is not None]
    out = dict(models=len(rows), ran=sum(r['ran'] for r in rows), paired=len(paired),
               median_ms=round(1000*median(r['elapsed_s'] for r in rows), 3),
               max_s=max(r['elapsed_s'] for r in rows),
               over_10s=[r['name'] for r in rows if r['elapsed_s'] > 10],
               cost_change=Counter(r['cost_change'] for r in rows),
               bound_change=Counter(r['bound_change'] for r in rows))
    for label in ('before', 'after'):
        gaps = [r[label+'_gap_pct'] for r in paired]
        out[label] = dict(status=Counter(r[label+'_status'] for r in rows),
                          median_gap_pct=ext.base.pct(median(gaps)), tight=sum(g <= 1 for g in gaps),
                          optimal=gaps.count(0))
    return out


def report(blob, exact=False):
    data = gzip.decompress(blob)
    require(digest(data) == ARCHIVE, 'Changed package archive')
    peers = frozen()
    rows = [paired(decode(line), *args, peers) for line, args in zip(data.splitlines(), inputs(exact), strict=True)]
    table = fresh39.csv_bytes(rows)
    public = [r for r in rows if r['panel'] == 'public']
    comparison = dict(bundles_equal=sum(r['frozen_bundle_equal'] for r in public),
                      endpoints_equal=sum(r['frozen_endpoints_equal'] for r in public),
                      price_changes={r['name']: r['changed_prices'] for r in public if r['changed_prices']})
    info = dict(binary_sha256=BINARY, trials=len(rows), source_sha256=SOURCE, queues=2, timeout_s=33,
                public_vs_both_frozen_repeats=comparison, diagnostic_only=True,
                by_panel={p: summary([r for r in rows if r['panel'] == p]) for p in PANELS},
                sha256={JOURNAL: digest(blob), 'package.csv': digest(table), ext.JOURNAL: EXTERNAL},
                note='One launch per model, default solver with --rsi-trace. Before is the last stage '
                     'preceding 43 in the same invocation or the unchanged final evidence. '
                     'Timings include export and exclude separate verification. No ten-second scoring. '
                     'Public comparisons use canonical JSON and exact endpoints against both frozen runs.')
    return {'package.csv': table, 'package.json': ext.prior.formatted(info)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--replay', action='store_true')
    mode.add_argument('--archive', type=Path)
    args = parser.parse_args()
    if args.archive:
        blob = archive(args.archive)
        files = {JOURNAL: blob, **report(blob, True)}
        for name, data in files.items():
            with (ext.PUBLIC/name).open('xb') as stream:
                stream.write(data)
    else:
        for name, data in report((ext.PUBLIC/JOURNAL).read_bytes(), args.replay).items():
            require((ext.PUBLIC/name).read_bytes() == data, 'Changed '+name)
    print('Checked 56 release-package traces with paired before and after claims.')


if __name__ == '__main__':
    main()
