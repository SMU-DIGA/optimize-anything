"""Publish and audit the frozen release CLI campaign.

--publish artifacts/gap/cli strips stderr and deduplicates exact JSON bundles.
--check verifies the published archive using only repository data and Python's
standard library. --replay also needs the original Netlib and MIPLIB caches.
Neither check launches the solver. Each distinct proof is replayed once, and
every trial that cites it must report exactly the same claim and endpoints.
"""
import argparse
from collections import Counter
from fractions import Fraction
import gzip
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __package__:
    from . import gap_cli as cli, gap_copt, peers
else:
    import gap_cli as cli
    import gap_copt
    import peers

PUBLIC = cli.ROOT / 'docs/comparison'
RUN, TRIALS, PROOFS = 'cli-run.json', 'cli.jsonl', 'cli-proofs.jsonl.gz'
# Environment of the recorded solve processes, independent of the machine
# publishing these files. The collector included the binary SHA in each trial.
RELEASE = dict(engine='oa', version='0.1.0', git='8cb26f0ddbdabe4dca4158e734569f0fdbefba34',
               binary_sha256='3d3b561992477e86ed67224444c55515b68738f50583f6df34721d5099d7f45d',
               python='3.10.10', highspy='1.10.0', numpy='2.2.6', system='Darwin', architecture='arm64')
REASONS = {'16 MiB': 'file_limit', 'Invalid bound entry': 'unsupported_bound',
           'Sparse dimension or nonzero limit exceeded': 'dimension_limit'}


def rejection(message):
    # The file-size error includes a private temporary path. Publish only a code.
    for marker, reason in REASONS.items():
        if marker in message:
            return reason
    raise ValueError('Unclassified rejection. Inspect the local trial log.')


def schedule(panel):
    models = cli.models()
    peers.require(models == {k: row['sha256'] for k, row in panel.items()}, 'Different peer inputs')
    tasks = [(rep, fam, name) for fam, name in models for rep in range(cli.REPEATS[fam])]
    tasks.sort(key=lambda t: (t[0], cli.digest(cli.encode(t))))
    return [dict(family=fam, name=name, sha256=models[fam, name], engine='oa', repeat=rep,
                 queue=i % cli.QUEUES) for i, (rep, fam, name) in enumerate(tasks)]


def metadata(directory, panel, tasks, proofs):
    collector = 'tools/benchmarks/gap_cli.py'
    return dict(**RELEASE, source={collector: cli.digest((cli.ROOT / collector).read_bytes())},
                threads=1, queues=cli.QUEUES, wall_seconds=10, repeats=cli.REPEATS,
                attempts=len(tasks), proofs=proofs, models=dict(Counter(k[0] for k in panel)),
                panel_sha256=cli.digest(cli.encode(list(panel.values()))),
                schedule_sha256=cli.digest(cli.encode(tasks)),
                sha256={name: cli.digest((directory / name).read_bytes()) for name in (TRIALS, PROOFS)},
                settings='Cold release CLI processes. One HiGHS thread. Solve wall time includes export. '
                         'A separate CLI verification is outside that time. Each proof digest covers '
                         'the compact sorted-key JSON bundle excluding the newline.')


def extract(directory, tasks, target):
    names = [f"{t['family']}-{t['name']}-{t['repeat']}.json.gz" for t in tasks]
    peers.require({p.name for p in directory.glob('*.json.gz')} == set(names),
                  'Missing or unexpected CLI attempts')
    seen = set()
    with (target / TRIALS).open('xb') as trials, (target / PROOFS).open('xb') as raw, \
            gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as proofs:
        for t, name in zip(tasks, names):
            row = peers.decode(gzip.decompress((directory / name).read_bytes()))
            status, elapsed = row.pop('status'), row.pop('elapsed_s')
            bundle, info = row.pop('proof'), row.pop('info')
            expected = dict(t, binary=RELEASE['binary_sha256'])
            del expected['engine']
            peers.require(cli.encode(row) == cli.encode(expected), 'Changed trial ' + name)
            objective = bound = reason = proof = None
            if bundle is not None:
                payload = cli.encode(bundle)
                proof = cli.digest(payload)
                if proof not in seen:
                    proofs.write(payload + b'\n')
                    seen.add(proof)
                peers.require(type(info) is list and len(info) == 2, 'Missing endpoints ' + name)
                objective, bound = info
            elif status == 'rejected':
                reason = rejection(info)
            else:
                peers.require(info is None, 'Unexpected diagnostics ' + name)
            result = dict(status=status, objective=objective, bound=bound, elapsed_s=elapsed, reason=reason)
            trials.write(cli.encode(dict(t, result=result, proof=proof)) + b'\n')
    return len(seen)


def validate(task, result, proof):
    peers.require(set(result) == {'status', 'objective', 'bound', 'elapsed_s', 'reason'}, 'Result fields')
    status, elapsed, reason = result['status'], result['elapsed_s'], result['reason']
    upper, lower = result['objective'], result['bound']
    peers.require(type(elapsed) in (int, float) and math.isfinite(elapsed)
                  and (elapsed >= 10 if status == 'wall_limit' else 0 < elapsed <= 10), 'Invalid wall time')
    peers.require(reason in REASONS.values() if status == 'rejected' else reason is None,
                  'Unexpected rejection reason')
    if proof is None:
        peers.require(status in ('rejected', 'no_claim', 'wall_limit') and upper is lower is None,
                      'Claim without proof')
        return
    for v in (upper, lower):
        if v is not None:
            peers.require(type(v) is str and str(Fraction(v)) == v, 'Invalid rational')
    if upper is None and lower is None:
        peers.require(task['family'] == 'mip', 'Unexpected continuous infeasibility claim')
        claim = 'exact_infeasible'
    elif upper is None:
        claim = 'certified_lower_bound'
    elif lower is None:
        claim = 'exact_feasible'
    elif upper == lower:
        claim = 'exact_optimal' if task['family'] == 'lp' else 'exact_integer_optimal'
    else:
        peers.require(Fraction(lower) < Fraction(upper), 'Inconsistent endpoints')
        claim = 'certified_global_gap'
    peers.require(status == claim, 'Claim and endpoints disagree')


def check(output=PUBLIC, replay=False):
    if replay:
        sys.path.insert(0, str(cli.ROOT / 'tools/rsi'))
        from advance import check as verifier
    panel = gap_copt.panel()
    tasks = schedule(panel)
    lines = (output / TRIALS).read_bytes().splitlines()
    peers.require(len(lines) == len(tasks), 'Wrong number of attempts')
    rows, claims, unproved = [], {}, set()
    for task, line in zip(tasks, lines):
        row = peers.decode(line)
        result, proof = row['result'], row['proof']
        peers.require(line == cli.encode(dict(task, result=result, proof=proof)), 'Changed trial or schedule')
        validate(task, result, proof)
        model = task['family'], task['name'], task['sha256']
        if proof is not None:
            claim = (model, result['status'], result['objective'], result['bound'])
            peers.require(claims.setdefault(proof, claim) == claim, 'Conflicting reports for a shared proof')
        else:
            unproved.add((model, result['reason']))
        rows.append(row)

    meta = metadata(output, panel, tasks, len(claims))
    peers.require((output / RUN).read_bytes() == cli.encode(meta) + b'\n', 'Run metadata or digest mismatch')
    with gzip.open(output / PROOFS, 'rb') as stream:
        for line in stream:
            bundle = peers.decode(line)
            key = cli.digest(line[:-1])
            peers.require(key in claims and line == cli.encode(bundle) + b'\n', 'Duplicate or unknown proof')
            model, status, objective, bound = claims.pop(key)
            peers.require(set(bundle) == {'format', 'sha256', 'evidence'} and bundle['format'] == 'oa-mps-1'
                          and bundle['sha256'] == model[2], 'Wrong proof format or model')
            if replay:
                report = verifier.replay(cli.read_model(*model), bundle)
                peers.require(report['accepted'] and (report['claim'], report['objective'], report['global_bound'])
                              == (status, objective, bound), 'Replay mismatch for ' + model[1])
    peers.require(not claims, 'Missing proof')
    if replay:
        for model, reason in unproved:
            raw = cli.read_model(*model)
            if reason is not None:
                try:
                    verifier.read(raw)
                except ValueError as error:
                    peers.require(rejection(str(error)) == reason, 'Rejection mismatch for ' + model[1])
                else:
                    raise ValueError('Unexpected parser acceptance for ' + model[1])
    return rows


def publish(directory, output=PUBLIC):
    panel = gap_copt.panel()
    tasks = schedule(panel)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as tmp:
        target = Path(tmp)
        proofs = extract(directory, tasks, target)
        (target / RUN).write_bytes(cli.encode(metadata(target, panel, tasks, proofs)) + b'\n')
        rows = check(target)
        for name in (TRIALS, PROOFS, RUN):
            path = output / name
            if path.exists() and path.read_bytes() != (target / name).read_bytes():
                raise ValueError('Refusing to overwrite ' + name)
        for name in (TRIALS, PROOFS, RUN):
            if not (output / name).exists():
                (target / name).rename(output / name)
        return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument('--publish', type=Path)
    actions.add_argument('--check', action='store_true')
    actions.add_argument('--replay', action='store_true')
    parser.add_argument('--output', type=Path, default=PUBLIC)
    args = parser.parse_args()
    results = publish(args.publish, args.output) if args.publish else check(args.output, args.replay)
    print(len(results), 'attempts,', len({r['proof'] for r in results if r['proof']}), 'unique proofs,',
          'replayed against original MPS' if args.replay else 'archive checked')
