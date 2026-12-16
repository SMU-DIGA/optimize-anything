"""Recompute the v39 challenge from cold attempts. Run with -m tools.benchmarks.challenge39."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from . import challenge_cli as cli, fresh39, fresh39_conflict, fresh39_deadline, gap_witnesses
from .peers import ROOT, decode, digest, encode, require
from ..project.gap_scores import conclusion, cost_result, distance

PUBLIC = cli.PUBLIC
ENGINES = ('v38', 'v39', 'highs')
FREEZE = '5d8063b3a83a71686920727c1f490bd5ba876c74'
PROTOCOL = '192ace8463891c18b5c5874106c66918f5f1b8bb3adcd345441bda5f22c4b0a0'
JOURNAL, PROOFS = 'cli.jsonl', 'proofs.jsonl.gz'
PAIRS = ('win', 'tie', 'loss', 'oa_only', 'peer_only', 'neither')


def protocol():
    raw = fresh39.checked((PUBLIC / 'protocol.json').read_bytes(), PROTOCOL)
    return decode(raw)


def publish_cli(directory, tasks):
    """Keep exact bundles once across versions. Never publish local paths or stderr."""
    bundles = {}
    with (directory / JOURNAL).open('xb') as out:
        for engine, binary in protocol()['binary_sha256'].items():
            folder = cli.CACHE / engine
            spec = dict(binary=binary, collector=digest(Path(cli.__file__).read_bytes()),
                        schedule=digest(encode(tasks)))
            require((folder / 'run.json').read_bytes() == encode(spec), 'Changed collection settings')
            require(len(list(folder.glob('*.json.gz'))) == len(tasks), 'Incomplete trial cache')
            for i, item in enumerate(tasks):
                row = decode(gzip.decompress((folder / f'{i:03}.json.gz').read_bytes()))
                info, proof = row.pop('info'), row.pop('proof')
                result = dict(status=row.pop('status'), elapsed_s=row.pop('elapsed_s'),
                              objective=None, bound=None, reason=None)
                require(encode(row) == encode(dict(binary=binary, task=item)), 'Wrong binary or input')
                key = None
                if proof is not None:
                    require(type(info) is list and len(info) == 2, 'Missing endpoints')
                    result['objective'], result['bound'] = info
                    raw = encode(proof)
                    key = digest(raw)
                    bundles[key] = raw
                elif result['status'] == 'rejected':
                    result['reason'] = gap_witnesses.rejection(info)
                else:
                    require(info is None, 'Unexpected CLI diagnostic')
                out.write(encode(dict(item, engine=engine, result=result, proof=key)) + b'\n')
    with (directory / PROOFS).open('xb') as f:
        with gzip.GzipFile(fileobj=f, filename='', mode='wb', mtime=0) as out:
            for payload in bundles.values():
                out.write(payload + b'\n')


def audit_cli(directory, tasks, replay=False):
    if replay:
        sys.path.insert(0, str(ROOT / 'tools/rsi'))
        from advance import check as verifier
        # Also verify the hashes of inputs without an exported witness.
        for item in tasks:
            if item['repeat'] == 0:
                cli.read(item)
    lines = (directory / JOURNAL).read_bytes().splitlines()
    require(len(lines) == 2 * len(tasks), 'Incomplete CLI journal')
    trials, claims = [], {}
    for i, line in enumerate(lines):
        engine, item = ENGINES[i // len(tasks)], tasks[i % len(tasks)]
        row = decode(line)
        result, key = row['result'], row['proof']
        require(line == encode(dict(item, engine=engine, proof=key, result=result)), 'Changed CLI order')
        gap_witnesses.validate(dict(family='mip'), result, key)
        if key is not None:
            claim = (item['sha256'], result['status'], result['objective'], result['bound'])
            require(claims.setdefault(key, (claim, item))[0] == claim, 'Inconsistent proof reuse')
        elif replay and result['reason']:
            try:
                verifier.read(cli.read(item))
            except ValueError as exc:
                require(gap_witnesses.rejection(str(exc)) == result['reason'], 'Wrong rejection')
            else:
                raise ValueError('Accepted a rejected input')
        trials.append(row)
    count = len(claims)
    with gzip.open(directory / PROOFS, 'rb') as source:
        for line in source:
            key = digest(line[:-1])
            proof = decode(line)
            require(key in claims and line == encode(proof) + b'\n', 'Unexpected proof')
            (sha, status, upper, lower), item = claims.pop(key)
            require(set(proof) == {'format', 'sha256', 'evidence'} and proof['format'] == 'oa-mps-1'
                    and proof['sha256'] == sha, 'Proof does not belong to this input')
            if replay:
                report = verifier.replay(cli.read(item), proof)
                require(report['accepted'] and (report['claim'], report['objective'], report['global_bound'])
                        == (status, upper, lower), 'Exact CLI replay failed for ' + item['name'])
    require(not claims, 'Missing proofs')
    return trials, count


def assess(runs, ref):
    """Every run must qualify. Check even endpoints absent from the three-run summary."""
    require(len(runs) == 3, 'Missing repeat')
    eps = Fraction(1, 10**6)
    for r in runs:
        upper, lower = (Fraction(str(r[k])) if r[k] is not None else None for k in ('objective', 'bound'))
        if ref is None:
            require(upper is None and r['status'] not in ('optimal', 'exact_integer_optimal'),
                    'Point on a known infeasible model')
        else:
            tol = eps * max(1, abs(ref))
            require(r['status'] not in ('infeasible', 'exact_infeasible')
                    and (upper is None or upper >= ref - tol) and (lower is None or lower <= ref + tol),
                    'Reference contradiction')
            if r['status'] in ('optimal', 'exact_integer_optimal'):
                require(upper is not None and distance(upper, ref) <= eps, 'Wrong optimal result')
    metrics = conclusion(runs, ref)
    metrics['wall_limits'] = sum(r['status'] == 'wall_limit' for r in runs)
    metrics['time_limits'] = sum(r['status'] == 'time_limit' for r in runs)
    metrics['rejected'] = any(r['status'] == 'rejected' for r in runs)
    return metrics


def score(models, trials, *, diagnostic=False):
    by_model = defaultdict(list)
    for trial in trials:
        by_model[trial['name'], trial['engine']].append(trial['result'])
    rows = []
    for model in models:
        row = model.copy()
        ref = Fraction(model['value']) if model['reference'] == 'opt' else None
        row['reference_conflict'] = False
        for engine in ENGINES:
            sample = by_model.pop((model['name'], engine))
            if diagnostic and model['sha256'] == fresh39_conflict.DIGEST and engine != 'highs':
                # The strict protocol stops at this disagreement. In the
                # separate diagnostic table keep the model, raw statuses and
                # denominator, giving no credit for a disputed conclusion.
                require(ref is not None and any(r['status'] == 'exact_infeasible' for r in sample)
                        and all(r['objective'] is None for r in sample), 'Changed conflict')
                neutral = [dict(r, status='reference_conflict') if r['status'] == 'exact_infeasible'
                           else r for r in sample]
                row[engine] = dict(assess(neutral, ref), status='|'.join(r['status'] for r in sample))
                row['reference_conflict'] = True
            else:
                row[engine] = assess(sample, ref)
        for peer in ('v38', 'highs'):
            row[peer + '_cost'] = cost_result(dict(row, oa=row['v39']), peer)
        rows.append(row)
    require(not by_model, 'Unexpected trial')
    return rows


def summarize(rows):
    known = [r for r in rows if r['reference'] == 'opt']
    data = dict(models=len(rows), groups=len({r['group'] for r in rows}), known=len(known))
    for engine in ENGINES:
        # A finite dual endpoint alone need not imply feasibility.
        data[engine] = {k: sum(r[engine][k] for r in rows) for k in
                        ('optimal', 'infeasible', 'closed', 'bounded', 'wall_limits', 'time_limits', 'rejected')}
        data[engine].update({k: sum(r[engine][k] for r in known)
                             for k in ('point', 'quality', 'dual', 'tight')})
        data[engine]['partial'] = sum(0 < r[engine]['points'] < 3 for r in known)
    for peer in ('v38', 'highs'):
        pairs = Counter(r[peer + '_cost'] for r in known)
        data[peer + '_cost'] = {k: pairs[k] for k in PAIRS}
        for field in ('point', 'quality'):
            a, b = ({r['name'] for r in known if r[e][field]} for e in ('v39', peer))
            data[peer + '_' + field] = dict(gained=sorted(a-b), lost=sorted(b-a), shared=len(a & b))
    return data


def export(rows):
    def flatten(row):
        out = {k: v for k, v in row.items() if k not in ENGINES}
        for e in ENGINES:
            for k, value in row[e].items():
                # Preserve rationals exactly, including near the 1% cutoff.
                if k not in ('licensed', 'fast', 'fastest_ms', 'slowest_ms'):
                    out[e + '_' + k] = int(value) if type(value) is bool else value
        return out
    return fresh39.csv_bytes(list(map(flatten, rows)))


def passes(data):
    return (data['v39']['quality'] > data['highs']['quality']
            and data['v39']['point'] >= data['highs']['point'])


def report(directory, replay=False):
    models, peers = fresh39_deadline.archive()
    protocol()
    trials, proofs = audit_cli(directory, list(fresh39.schedule(models)), replay)
    rows = score(models, trials + peers, diagnostic=True)
    conflicts = [r for r in rows if r['reference_conflict']]
    require(len(conflicts) == 1, 'Unexpected reference conflict count')
    if replay:
        require(fresh39_conflict.verify(cli.read(conflicts[0])), 'Unconfirmed decimal contradiction')
    results = export(rows)
    data = summarize(rows)
    data.update(version='v39', revision=FREEZE, accepted=not conflicts and passes(data),
                reference_conflicts=[r['name'] for r in conflicts], diagnostic_only=bool(conflicts),
                without_conflicts=summarize([r for r in rows if not r['reference_conflict']]),
                trials=len(trials + peers),
                proofs=proofs, by_size={size: summarize([r for r in rows if r['scale'] == size])
                                        for size in ('base', 'large')})
    files = [PUBLIC / p for p in ('inputs.csv', 'protocol.json', 'catalog.csv.gz', 'highs.jsonl',
                                  'highs-run.json', 'highs-deadline.json')] + [directory / p for p in (JOURNAL, PROOFS)]
    data['sha256'] = {p.name: digest(p.read_bytes()) for p in files}
    data['sha256']['results.csv'] = digest(results)
    data['collector'] = {p: digest((ROOT / p).read_bytes()) for p in
                         ('tools/benchmarks/gap_cli.py', 'tools/benchmarks/challenge_cli.py')}
    return {'results.csv': results, 'summary.json': (json.dumps(data, indent=2) + '\n').encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    for choice in ('publish', 'check', 'replay'):
        action.add_argument('--' + choice, action='store_true')
    args = parser.parse_args()
    if args.publish:
        with TemporaryDirectory(dir=cli.CACHE) as tmp:
            directory = Path(tmp)
            publish_cli(directory, list(fresh39.schedule(fresh39.models())))
            files = report(directory, replay=True)
            files.update({k: (directory / k).read_bytes() for k in (JOURNAL, PROOFS)})
            for name, raw in files.items():
                path = PUBLIC / name
                require(not path.exists() or path.read_bytes() == raw, 'Refusing to replace ' + name)
            for name, raw in files.items():
                (PUBLIC / name).write_bytes(raw)
    else:
        for name, raw in report(PUBLIC, args.replay).items():
            require((PUBLIC / name).read_bytes() == raw, 'Stale ' + name)
    print('v39 archive verified')


if __name__ == '__main__':
    main()
