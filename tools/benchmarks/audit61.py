"""Audit the stopped v61 development run, separate from the MIPLIB scoreboard.

Keep all completed models in catalog order, including failures. The offline
check validates both pinned inputs. --replay also checks the v61 certificates
on the original models using the full checker and historical rational reader.
"""
import argparse
from collections import Counter
import csv
from fractions import Fraction
from io import StringIO
from itertools import islice
import lzma
from math import ceil
import re

from . import final_catalog as c, final_report as report, final_runner as runner
from .peers import decode, digest, require

OUT = c.ROOT/'docs/rsi-v61'
PREFIX = 81
DEVELOPMENT = OUT/'development.jsonl.xz'
DEVELOPMENT_SHA = '9836a9317fbca3a1e597d22f7beee4369858cf0b7f8b7f0ad4f7117664dcf2e9'
BASE, CURRENT = 'v57', 'v61'
PIN = 'e15155a021af1ee4eab19664bc0c1aed2db958ba6cad4d277a765a9721a3ad5e'
METRICS = ('feasible', 'bounded', 'within_1pct', 'optimal', 'infeasible', 'unresolved')
REFERENCE = ('near_reference', 'reference_10pct')


def expected():
    raw = (OUT/'protocol.json').read_bytes()
    require(digest(raw) == PIN, 'Changed v61 protocol')
    plan = decode(raw)
    require(plan['track'] == 'milp' and plan['version'] == CURRENT and plan['protocol'] == c.VERSION
            and plan['baseline'] == f'miplib-{BASE}-30s' and set(plan['metrics']) == {*METRICS, *REFERENCE},
            'Incorrect v61 scope')
    new = dict(plan['candidate'], track='milp', population_sha256=plan['population_sha256'])
    old = dict(new, binary_sha256=plan['baseline_binary_sha256'])
    require(old != new, 'Expected distinct packages')
    return {BASE: old, CURRENT: new}


def load(version):
    stem = f'miplib-{version}-30s'
    require(stem in report.STANDARD, 'Unpublished run ' + stem)
    archive = c.PUBLIC/(stem+'.jsonl.xz')
    data, table = report.report('milp', archive, replay=False)
    require(report.STANDARD[stem] == ('milp', data['archive_sha256'])
            and data['meta']['tier'] == 'standard' and not data['meta']['cli_flags']
            and not data['review_required']
            and (c.PUBLIC/(stem+'.json')).read_bytes() == c.formatted(data)
            and (c.PUBLIC/(stem+'.csv')).read_bytes() == table, 'Stale report ' + stem)
    return archive, data, list(csv.DictReader(StringIO(table.decode())))


def historical_model(raw):
    """Allow only redundant zero FR and one BV placeholders in named bounds."""
    from tools.rsi.milp import model
    try:
        return model.parse(raw)
    except ValueError:
        head, marker, bounds = raw.rpartition(b'\nBOUNDS')
        if not marker:
            raise
        for kind, value in ((b'FR', rb'(?:0+|0*\.0+)'), (b'BV', rb'1(?:\.0+)?')):
            bounds = re.sub(rb'(?m)^([ \t]+' + kind + rb'[ \t]+\S+[ \t]+\S+)[ \t]+'
                            + value + rb'[ \t]*\r?$', rb'\1', bounds)
        return model.parse(head + marker + bounds)


def packing_bound(p, cert):
    """Check pattern prices independently by bounded knapsack dynamic programming."""
    from tools.rsi.milp import verify
    require(set(cert) == {'kind', 'weights'} and cert['kind'] == 'pattern_prices'
            and all(p['integer']) and all(v == 0 for v in p['lower']), 'Invalid packing model')
    demands = [(lo, row) for lo, row, hi in p['rows'] if lo == hi]
    weights = verify.decode(cert['weights'], len(demands))
    prices, total = {}, 0
    for (rhs, row), w in zip(demands, weights, strict=True):
        require(rhs is not None and rhs >= 0 and rhs.denominator == 1 and row,
                'Expected integer demand')
        total += rhs * w
        for j, a in row.items():
            require(j not in prices and a == 1 and p['cost'][j] == 0, 'Invalid packing column')
            prices[j] = w

    seen, bins = set(), set()
    for lo, row, hi in p['rows']:
        if lo == hi:
            continue
        gates = [j for j in row if p['cost'][j] == 1]
        require(lo is None and hi == 0 and len(gates) == 1 and len(row) >= 2 and seen.isdisjoint(row),
                'Expected independent bins')
        seen.update(row)
        gate, = gates
        capacity = -row[gate]
        require(capacity > 0 and p['upper'][gate] == 1, 'Invalid bin switch')
        items = []
        for j, size in row.items():
            if j != gate:
                require(j in prices and size > 0, 'Unpriced load')
                copies = capacity // size
                if p['upper'][j] is not None:
                    copies = min(copies, int(p['upper'][j]))
                items.append((size, prices[j], copies))
        bins.add((capacity, tuple(sorted(items))))
    require(len(seen) == len(p['cost']) and bins and demands, 'Incomplete packing partition')

    # Retain only the highest price for each reachable load after each column.
    work = 250_000
    for capacity, items in bins:
        best = {0: 0}
        for size, price, copies in items:
            updated = best.copy()
            for load, value in best.items():
                limit = min(copies, (capacity - load) // size)
                work -= limit
                require(work >= 0, 'Packing DP work limit')
                for n in range(1, limit + 1):
                    new_load, new_value = load + n * size, value + n * price
                    require(new_value <= 1, 'Overpriced load')
                    updated[new_load] = max(new_value, updated.get(new_load, new_value))
            best = updated
    return p['offset'] + ceil(total)


def cross_check(p, evidence, checked, price_bound):
    """Verify all original-model points and prices by exact Fraction arithmetic."""
    from tools.rsi.milp import verify
    x, y = evidence.get('point'), evidence.get('prices')
    if x is not None:
        upper = verify.objective(p, verify.decode(x, len(p['cost'])))
        require(str(upper) == checked['objective'], 'Historical objective differs')
    bounds = []
    if y is not None:
        lower = verify.bound(p, verify.decode(y, len(p['rows'])))
        require(lower is not None and str(lower) == price_bound, 'Historical price bound differs')
        bounds.append(lower)
    cuts = evidence.get('cuts')
    if cuts and cuts.get('kind') == 'pattern_prices':
        bounds.append(packing_bound(p, cuts))
        cuts = None
    # Other cuts, splits and cover exclusions are verified by the full checker.
    # The unstrengthened price bound must never exceed its conclusion.
    claimed = report.value(checked['global_bound'], 'oa')
    if cuts or evidence.get('bound17') is not None or 'cover56' in evidence:
        require(claimed is not None and all(b <= claimed for b in bounds), 'Weakened price bound')
    else:
        require(max(bounds, default=None) == claimed, 'Historical bound differs')


def replay(archive, data):
    counts = Counter()
    rows = c.catalog('milp')
    with lzma.open(archive, 'rb') as stream, report.verifier(None) as verify:
        meta = report.record(stream)
        require(meta == data['meta'], 'Changed journal header')
        cap, kept = report.header(meta, 'milp', rows, published=True)
        sources = c.sources('milp')
        if data['archive_sha256'] == DEVELOPMENT_SHA:
            # The original header describes the requested run. Only the complete
            # prefix is available. No partial run may enter the final scorer.
            rows, sources = rows[:PREFIX], islice(sources, PREFIX)
        for i, (row, (source_row, source)) in enumerate(zip(rows, sources, strict=True)):
            require(row == source_row, 'Reordered MIPLIB source')
            raw = p = None

            def check(proof):
                nonlocal raw, p
                if raw is None:
                    raw = report.model_bytes(source, row)
                checked = verify(raw, proof)
                evidence = proof['evidence']
                if 'contradiction' not in evidence:
                    if p is None:
                        p = historical_model(raw)
                    price_bound = checked['global_bound']
                    if evidence['prices'] is not None and any(evidence.get(k) is not None
                                                              for k in ('bound17', 'cuts', 'cover56')):
                        # Strip all strengthening before comparing the two price calculations.
                        plain = dict(point=None, prices=evidence['prices'])
                        price_bound = verify(raw, dict(proof, evidence=plain))['global_bound']
                    cross_check(p, evidence, checked, price_bound)
                    counts['points'] += evidence['point'] is not None
                    counts['prices'] += evidence['prices'] is not None
                    counts['packing'] += (evidence.get('cuts') or {}).get('kind') == 'pattern_prices'
                counts['certificates'] += 1
                return checked

            for rep, engine in runner.order(i):
                report.trial(report.record(stream), row, rep, engine, check, cap, kept)
        require(not stream.read(1), 'Trailing trials')
    require(runner.file_sha(archive) == data['archive_sha256'], 'Changed journal')
    return counts


def witnesses(archive):
    """Count available evidence offline. A cut-only bound may have no row prices."""
    counts = Counter(certificates=0, points=0, prices=0, packing=0)
    with lzma.open(archive, 'rb') as stream:
        report.record(stream)
        for line in stream:
            proof = decode(line)['proof']
            if proof is not None:
                evidence = proof['evidence']
                counts['certificates'] += 1
                counts['points'] += evidence.get('point') is not None
                counts['prices'] += evidence.get('prices') is not None
                counts['packing'] += (evidence.get('cuts') or {}).get('kind') == 'pattern_prices'
    return counts


def compare(old, new, engine='oa'):
    identity = ('suite', 'name', 'sha256', 'reference_kind', 'reference')
    names = set()
    for a, b in zip(old, new, strict=True):
        require(a['name'] not in names and all(a[k] == b[k] for k in identity),
                'Missing, duplicated or changed MIPLIB identity')
        names.add(a['name'])
    listed = {r['name'] for r in old if r['reference_kind'] in report.VALUES}
    prefix = engine + '_'

    def transition(left, right, population):
        require(left | right <= population, 'Result outside its denominator')
        return dict(denominator=len(population), both=len(left & right),
                    gained=sorted(right-left), lost=sorted(left-right),
                    neither=len(population - left - right))

    def flags(table, key):
        if key == 'unresolved':
            return names - flags(table, 'optimal') - flags(table, 'infeasible')
        return {r['name'] for r in table if r[prefix+key] == 'True'}

    changes = {k: transition(flags(old, k), flags(new, k), listed if k in REFERENCE else names)
               for k in (*METRICS, *REFERENCE)}
    common = {}
    for key in ('objective', 'bound', 'gap', 'reference_gap'):
        field = prefix+key
        a, b = ({r['name']: Fraction(r[field]) for r in rows if r[field]} for rows in (old, new))
        result = transition(a.keys(), b.keys(), listed if key == 'reference_gap' else names)
        result.update(improved=[], worse=[], tied=0)
        for name in sorted(a.keys() & b.keys()):
            delta = b[name] - a[name]
            if not delta:
                result['tied'] += 1
            else:
                better = delta > 0 if key == 'bound' else delta < 0
                result['improved' if better else 'worse'].append(name)
        common[key] = result
    return dict(changes=changes, common=common)


def diagnostic(*, replay_proofs=False):
    """Score only the completed prefix. Never decide full-track acceptance here."""
    meta = expected()
    _, old, table = load(BASE)
    require(old['meta'] == meta[BASE] and runner.file_sha(DEVELOPMENT) == DEVELOPMENT_SHA,
            'Changed MIPLIB archive')
    roster = c.catalog('milp')
    require(len(roster) == 240 and 0 < PREFIX < len(roster), 'Wrong diagnostic population')
    entries, flat = [], []
    with lzma.open(DEVELOPMENT, 'rb') as stream:
        header = report.record(stream)
        require(header == meta[CURRENT], 'Changed candidate')
        cap, kept = report.header(header, 'milp', roster, published=True)
        for i, row in enumerate(roster[:PREFIX]):
            pairs = {e: [] for e in report.ENGINES}
            for rep, engine in runner.order(i):
                t = report.record(stream)
                pairs[engine].append(report.trial(t, row, rep, engine, None, cap, kept))
            result = {e: report.summarize_pair(row, e, trials, cap) for e, trials in pairs.items()}
            oa, peer = result['oa'], result['highs']
            require(report.compare(oa, peer) != 'conflict' and
                    all(r['reference_check'] != 'state_conflict' for r in result.values()),
                    'Review inconsistent outcomes')
            fields = {k: row[k] for k in ('suite', 'name', 'sha256', 'reference_kind', 'reference')}
            fields['better_objective'] = report.better(oa, peer)
            entries.append(dict(fields, **result))
            for engine, record in result.items():
                fields.update({engine+'_'+k: '' if v is None else str(v) for k,v in record.items()})
            flat.append(fields)
        require(not stream.read(1), 'Trailing development trials')
    counts = witnesses(DEVELOPMENT)
    if replay_proofs:
        require(replay(DEVELOPMENT, dict(meta=header, archive_sha256=DEVELOPMENT_SHA)) == counts,
                'Incomplete replay of development certificates')
    base = table[:PREFIX]
    totals = report.totals(entries, cap)
    baseline = {k: sum(r['oa_'+k]=='True' for r in base)
                for k in (*METRICS, *REFERENCE) if k != 'unresolved'}
    baseline['unresolved'] = PREFIX - baseline['optimal'] - baseline['infeasible']
    study = dict(version=CURRENT, baseline=BASE, scope='development_prefix',
                 final_evaluation_complete=False, population=len(roster), models=PREFIX,
                 trials=PREFIX*runner.REPEATS*len(report.ENGINES), wall_seconds=runner.WALL,
                 protocol_sha256=PIN, archive_sha256=DEVELOPMENT_SHA, witnesses=dict(counts),
                 totals=dict(v57=baseline, v61=totals['oa'], highs=totals['highs']),
                 objectives=dict(Counter(r['better_objective'] for r in entries)),
                 **compare(base, flat))
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=list(flat[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(flat)
    return c.formatted(study), output.getvalue().encode()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='verify committed diagnostic files (default)')
    mode.add_argument('--write', action='store_true', help='regenerate diagnostic files after replay')
    parser.add_argument('--replay', action='store_true', help='check the development certificates on cached inputs')
    args = parser.parse_args(argv)
    if args.write and not args.replay:
        parser.error('--write requires --replay')
    summary, rows = diagnostic(replay_proofs=args.replay)
    for name, content in (('development.json', summary), ('development.csv', rows)):
        path = OUT/name
        if args.write:
            path.write_bytes(content)
        require(path.read_bytes() == content, 'Stale v61 diagnostic ' + name)
    print(f'Checked {PREFIX} development models. The 240-model final evaluation is incomplete.')


if __name__ == '__main__':
    main()
