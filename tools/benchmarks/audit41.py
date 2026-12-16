"""Audit the three development panels separately from the new transfer study.

python3 -S -m tools.benchmarks.audit41 --check     # archived endpoints, schedules, proof hashes
python3 -S -m tools.benchmarks.audit41 --replay    # exact replay on original input bytes
python3 -S -m tools.benchmarks.audit41 --publish   # publish once after exact replay

MIPLIB replay needs the v40 model caches in artifacts/v39/blind and artifacts/gap/holdout.
Application inputs are regenerated from the frozen v40 generator.
"""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction as F
import gzip
import json
from statistics import median
import sys

from . import audit40, challenge39, fresh39, fresh39_conflict, gap_witnesses, regression41 as cli, transfer40
from .peers import ROOT, decode, digest, encode, require

CACHE = ROOT/'artifacts/v41/old'
TABLE, SUMMARY, JOURNAL = 'regression.csv', 'regression.json', 'regression.jsonl.gz'
BINARY = '1d589f5e170c7b33a600517da177db95d368a0745cd0ec52d40fc4295a0903b9'
RAW_SHA = '31eb9995be311d56473094d4d54ad2c0ca398408da21e72b0bb6f9555c21c9ec'
COLLECTOR_SHA = '2780b87e66eaddee4c48ad26213724a25c266a17dbb4e8473369d317d7bef44f'
RUNNER_SHA = 'db3443756112c46c10ea75b956c4b99820b17b7ed6edf6f4ee06c3aae80e2fdb'


def collect():
    lines = []
    for panel in cli.PANELS:
        folder = CACHE/panel
        _, order, spec = cli.plan(panel, BINARY)
        require((folder/'run.json').read_bytes() == encode(spec), 'Run settings changed')
        streams = [(folder/f'q{i}.jsonl').read_bytes().splitlines(keepends=True)
                   for i in range(spec['queues'])]
        require(sum(map(len, streams)) == len(order), 'Missing or extra trial')
        for i, task in enumerate(order):
            lines.append(streams[task['queue']][i//spec['queues']])
    return gzip.compress(b''.join(lines), mtime=0)


def check_trial(line, panel, task, replay=False):
    row = decode(line)
    result, proof, key = row['result'], row['proof'], row['proof_sha256']
    expected = dict(task, panel=panel, binary=BINARY, result=result, proof=proof, proof_sha256=key)
    require(line == encode(expected)+b'\n', 'Changed schedule, binary, or trial')
    gap_witnesses.validate(dict(family='mip'), result, proof)
    if proof is None:
        require(key is None, 'Dangling proof hash')
    else:
        require(type(proof) is dict and set(proof) == {'format', 'evidence', 'sha256'}
                and proof['format'] == 'oa-mps-1' and proof['sha256'] == task['sha256']
                and key == digest(encode(proof)), 'Proof hash or model mismatch')
    if replay:
        from advance import check
        raw = cli.original(panel, task)
        if task['sha256'] == fresh39_conflict.DIGEST and task['repeat'] == 0:
            require(fresh39_conflict.verify(raw), 'Changed conflict model')
        if proof is not None:
            transfer40.replay(raw, proof, result['status'], result['objective'], result['bound'])
        elif result['reason']:
            try:
                check.read(raw)
            except ValueError as exc:
                require(gap_witnesses.rejection(str(exc)) == result['reason'], 'Different rejection')
            else:
                raise ValueError('Unexpected model rejection')
    return result, key


def assess(panel, model, runs):
    if panel != 'apps20':
        return audit40.assess(model, runs)
    # A constructed feasible assignment gives a check on a proposed lower
    # bound. It does not supply a reference optimum or a search hint.
    require(all(r['status'] != 'exact_infeasible' for r in runs), 'Rejected feasible construction')
    stats = transfer40.assess(runs)
    return dict(stats, quality=None, dual=None, closed=stats['optimal'], infeasible=False,
                rejected=any(r['status'] == 'rejected' for r in runs),
                reason='|'.join(sorted({r['reason'] for r in runs if r.get('reason')})))


def compare(new, prior, *, maximize=False):
    """Exact comparison of robust endpoints. Positive delta is a numerical increase."""
    before = F(prior) if prior else None
    delta = new-before if new is not None and before is not None else None
    if maximize:
        new = -new if new is not None else None
        before = -before if before is not None else None
    return transfer40.pair(new, before, numerical=False), delta


def score(panel, models, samples):
    rows = []
    for model in models:
        runs = samples[model['name']]
        new = assess(panel, model, runs)
        row = dict(panel=panel, name=model['name'], sha256=model['sha256'], group=model['group'],
                   reference=model.get('reference', ''), value=model.get('value', ''),
                   reference_conflict=model.get('reference_conflict', 'False'))
        # Cross-check all v41 repeats, the historical robust endpoints, and
        # any attached construction. A valid primal cannot undercut any bound.
        upper = [F(r['objective']) for r in runs if r['objective'] is not None]
        lower = [F(r['bound']) for r in runs if r['bound'] is not None]
        upper.extend(F(model[k]) for k in ('v40_upper', 'constructed_cost') if model.get(k))
        if model['v40_lower']:
            lower.append(F(model['v40_lower']))
        require(not lower or not upper or max(lower) <= min(upper), 'Contradictory cost and bound')
        old = dict(model)
        if panel == 'apps20':
            old.update(v40_closed=old['v40_optimal'], v40_infeasible='0', v40_quality='',
                       v40_dual='', v40_rejected='0', v40_reason='')
        for key in audit40.FIELDS:
            row['v40_'+key] = old['v40_'+key]
            value = new[key]
            row['v41_'+key] = '' if value is None else str(int(value) if key in audit40.FLAGS else value)
        for metric, field in [('cost', 'upper'), ('bound', 'lower')]:
            result, delta = compare(new[field], model['v40_'+field], maximize=field == 'lower')
            row['v40_'+metric] = result if metric == 'bound' or row['reference'] != 'inf' else ''
            row[metric+'_change'] = '' if delta is None else str(delta)
        row['cost_change_pct'] = ('' if not row['cost_change'] else
                                  str(100*F(row['cost_change']) / max(1, abs(F(row['v40_upper'])))))
        # The application panel also has archived numerical HiGHS endpoints.
        # No peer is rerun here. Use exactly the v40 comparison tolerance.
        row.update(archived_highs_upper='', archived_highs_cost='', archived_highs_change_pct='')
        if panel == 'apps20':
            row['archived_highs_upper'] = model['highs_upper']
            peer = F(model['highs_upper']) if model['highs_upper'] else None
            row['archived_highs_cost'] = transfer40.pair(new['upper'], peer, numerical=True)
            if new['upper'] is not None and peer is not None:
                row['archived_highs_change_pct'] = str(100*(new['upper']-peer) / max(1, abs(peer)))
        rows.append(row)
    return rows


def summarize(rows, repeats):
    apps = rows[0]['panel'] == 'apps20'
    known = sum(r['reference'] == 'opt' for r in rows)
    out = dict(models=len(rows), known=known, trials=len(rows)*repeats, repeats=repeats,
               reference_conflicts=[r['name'] for r in rows if r['reference_conflict'] == 'True'])
    for engine in ('v40', 'v41'):
        counts = {k: None if apps and k in ('quality', 'dual') else sum(int(r[engine+'_'+k]) for r in rows)
                  for k in (*audit40.FLAGS, 'wall_limits')}
        counts['partial'] = sum(0 < int(r[engine+'_points']) < repeats for r in rows)
        counts['median_ms'] = round(median(float(r[engine+'_median_ms']) for r in rows), 3)
        out[engine] = counts
    for key in ('v40_cost', 'v40_bound'):
        outcomes = Counter(r[key] for r in rows)
        out[key] = {k: outcomes[k] for k in challenge39.PAIRS}
    paired = sorted((F(r['cost_change_pct']), r['name']) for r in rows if r['cost_change_pct'])
    if paired:
        out['cost_change_pct'] = dict(shared=len(paired), median=float(median(x for x, _ in paired)),
                                      min=float(paired[0][0]), min_name=paired[0][1],
                                      max=float(paired[-1][0]), max_name=paired[-1][1])
    if apps:
        against = Counter(r['archived_highs_cost'] for r in rows)
        comparison = {k: against[k] for k in challenge39.PAIRS}
        gaps = [(F(r['archived_highs_change_pct']), r['name']) for r in rows
                if r['archived_highs_change_pct']]
        comparison.update(source='docs/rsi-v40/transfer.csv', shared=len(gaps))
        if gaps:
            worst, name = max(gaps)
            comparison.update(median_pct=float(median(x for x, _ in gaps)), max_pct=float(worst), max_name=name)
        out['archived_highs'] = comparison
    for key in ('point', 'bounded', 'closed', 'tight', 'quality', 'dual'):
        new, old = ({r['name'] for r in rows if r[e+'_'+key] == '1'} for e in ('v41', 'v40'))
        out['v40_'+key] = (None if apps and key in ('quality', 'dual') else
                           dict(gained=sorted(new-old), lost=sorted(old-new), shared=len(old & new)))
    return out


def report(blob, replay=False):
    raw = gzip.decompress(blob)
    lines = raw.splitlines(keepends=True)
    require(len(lines) == 331, 'Incomplete regression journal')
    if replay:
        sys.path.insert(0, str(ROOT/'tools/rsi'))
    meta = dict(version='v41', models=sum(cli.PANELS.values()), trials=len(lines), wall_seconds=10, threads=1,
                runs={}, baseline_binary=audit40.collector.BINARY,
                method='Historical v40 vs v41. Every repeat must qualify. Compare maximum cost and minimum '
                       'bound as exact rationals. Cost counts exclude known infeasible instances. Bound '
                       'counts cover every model. Change is v41 minus v40. Cost percentage changes use '
                       'max(1, absolute v40 cost) as denominator. In both comparisons oa_only '
                       'means only v41, peer_only means only v40. Reference quality is within 1% of a '
                       'published optimum. Tight uses each solver’s own robust endpoints. The application '
                       'HiGHS column is historical from v40. Its percentages use max(1, absolute peer '
                       'cost). Its ties allow 1e-6 times that denominator. The disputed '
                       'reference stays in the denominator with no infeasibility credit. These are '
                       'development panels. Session loads differ. No speed ranking.')
    output, proofs = [], {}
    i = count = 0
    for panel in cli.PANELS:
        models, order, spec = cli.plan(panel, BINARY)
        require(spec['collector'] == COLLECTOR_SHA and spec['runner'] == RUNNER_SHA, 'Changed collector')
        meta['runs'][panel] = spec
        samples = defaultdict(list)
        for item in order:
            result, key = check_trial(lines[i], panel, item, replay)
            i += 1
            samples[item['name']].append(result)
            if key is not None:
                count += 1
                claim = result['status'], result['objective'], result['bound']
                require(proofs.setdefault(key, claim) == claim, 'Inconsistent certificate claim')
        rows = score(panel, models, samples)
        meta[panel] = summarize(rows, spec['repeats'])
        output.extend(rows)
    require(i == len(lines) and digest(raw) == RAW_SHA, 'Changed regression journal')
    csv = fresh39.csv_bytes(output)
    meta.update(cli_certificates=count, proofs=len(proofs), sha256={TABLE: digest(csv), JOURNAL: digest(blob)})
    return {TABLE: csv, SUMMARY: (json.dumps(meta, sort_keys=True, indent=2)+'\n').encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ('publish', 'check', 'replay'):
        mode.add_argument('--'+name, action='store_true')
    args = parser.parse_args()
    if args.publish:
        blob = collect()
        outputs = report(blob, replay=True)
        outputs[JOURNAL] = blob
        cli.PUBLIC.mkdir(parents=True, exist_ok=True)
        for name, data in outputs.items():
            path = cli.PUBLIC/name
            require(not path.exists() or path.read_bytes() == data, 'Refusing to replace '+name)
        for name, data in outputs.items():
            (cli.PUBLIC/name).write_bytes(data)
    else:
        for name, data in report((cli.PUBLIC/JOURNAL).read_bytes(), args.replay).items():
            require((cli.PUBLIC/name).read_bytes() == data, 'Stale '+name)
    print('Verified 331 v41 trials on three historical panels (117 models).')


if __name__ == '__main__':
    main()
