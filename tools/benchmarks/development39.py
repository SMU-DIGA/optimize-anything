"""Audit the 55 previously used MIPLIB development models, separate from the v39 test.

python3 -S -m tools.benchmarks.development39 --check   # published archive only
python3 -S -m tools.benchmarks.development39 --replay  # also verify every distinct CLI proof

Replay needs the original <name>.mps.gz files in artifacts/gap/holdout. Neither
mode starts a solver. --publish rebuilds the archive from the two local journals.
"""
import argparse
from collections import Counter
from fractions import Fraction
import gzip
import io
import json
import sys

from . import challenge39, fresh39, gap_audit, gap_witnesses
from .peers import ROOT, decode, digest, encode, require

PUBLIC = ROOT / 'docs/rsi-v39'
PREVIOUS = ROOT / 'artifacts/gap/holdout'
CURRENT = ROOT / 'artifacts/v39/development'
JOURNAL = 'development.jsonl.gz'
TABLE = 'development.csv'
SUMMARY = 'development.json'
PANEL = '5f976481687aa5cee9a454d7e802f5cbc787feafb3a6104c6b2044c193eca50e'
RERUN = 'c6c6cf3569e85da8d41f0735c9d9dcb3a122b14d712adf98c05d8e71e7fa280c'
BINARY = dict(v38=gap_witnesses.RELEASE['binary_sha256'],
              v39='dd7053d6fdd527d5e43905a16d24ed0c5246be4eba9b883c5656f895bd22c20c')
# Pin the uncompressed canonical journal independently of gzip versions.
DATA_SHA = 'dbb56f5dc61f3d4bcfaa037fc2a687190ebdc833f28546819cfd56f05a7a8339'
FIELDS = ('family', 'name', 'sha256', 'variables', 'constraints', 'binaries', 'integers',
          'continuous', 'group', 'suitable', 'reference', 'value')


def schedule(models):
    """Historical order, shared by the three queues of each engine."""
    for engine in challenge39.ENGINES:
        for repeat in range(3):
            order = sorted(models, key=lambda m: digest(encode([m['sha256'], repeat])))
            for i, m in enumerate(order):
                yield dict(m, engine=engine, repeat=repeat, queue=(repeat * len(models) + i) % 3)


def collect():
    """Reconstruct all 495 records with their original CLI certificates inline."""
    prior = decode(fresh39.checked((PREVIOUS / 'panel.json').read_bytes(), PANEL))
    current = decode(fresh39.checked((CURRENT / 'panel.json').read_bytes(), RERUN))
    require(prior['panel'] == current['panel'] and prior['binary'] == current['previous'] == BINARY['v38']
            and current['binary'] == BINARY['v39'] and current['previous_panel'] == PANEL,
            'Development panel or executable changed')
    source = fresh39.checked(fresh39.SOLUTION.read_bytes(), fresh39.SOLUTION_SHA)
    refs = {}
    for line in source.decode('ascii').splitlines():
        kind, name, *rhs = line.split()
        refs[name] = kind.strip('='), rhs[0] if rhs else ''
    models = []
    for m in prior['panel']:
        ref, value = refs[m['name']]
        require(ref in ('opt', 'inf') and bool(value) == (ref == 'opt'), 'Unresolved reference')
        models.append(dict(m, family='mip', reference=ref, value=value))

    lines = []
    for task in schedule(models):
        engine, name, repeat = task['engine'], task['name'], task['repeat']
        folder = CURRENT if engine == 'v39' else PREVIOUS
        key = 'highs' if engine == 'highs' else 'oa'
        path = folder / 'trials' / f'{key}-{name}-{repeat}.json.gz'
        record = decode(gzip.decompress(path.read_bytes()))
        result, proof = record.pop('result'), record.pop('proof')
        expected = dict(name=name, repeat=repeat, engine=key, queue=task['queue'], sha256=task['sha256'])
        if engine == 'v39':
            expected['binary'] = BINARY[engine]
        require(encode(record) == encode(expected), 'Changed historical trial')
        if engine != 'highs':
            result['reason'] = None
        lines.append(encode(dict(task, result=result, proof=proof)) + b'\n')
    return b''.join(lines)


def audit(raw, replay=False):
    """Check schedule, all statuses, and the model and claim bound to each proof."""
    if replay:
        sys.path.insert(0, str(ROOT / 'tools/rsi'))
        from advance import check as verifier
    lines = raw.splitlines(keepends=True)
    require(len(lines) == 495, 'Incomplete development journal')
    models = []
    for line in lines[:55]:
        row = decode(line)
        require(set(FIELDS) <= row.keys(), 'Incomplete model identity')
        models.append({k: row[k] for k in FIELDS})
    require(len({m['name'] for m in models}) == len({m['sha256'] for m in models}) == 55,
            'Duplicate development input')
    require(sum(m['reference'] == 'opt' for m in models) == 50, 'Changed reference count')
    models.sort(key=lambda m: m['name'])
    claims = {}
    trials = []
    for task, line in zip(schedule(models), lines, strict=True):
        trial = decode(line)
        result, proof = trial['result'], trial['proof']
        require(encode(dict(task, result=result, proof=proof)) + b'\n' == line,
                'Changed development trial order or input')
        name = trial['name']
        if trial['engine'] == 'highs':
            ref = Fraction(task['value']) if task['reference'] == 'opt' else None
            require(proof is None, 'Unexpected peer proof')
            gap_audit.check_result(task, 'highs', result, {('mip', name): ref})
        else:
            gap_witnesses.validate(task, result, proof)
            require(type(proof) is dict and set(proof) == {'format', 'sha256', 'evidence'}
                    and proof['format'] == 'oa-mps-1' and proof['sha256'] == task['sha256'],
                    'Missing or misassigned CLI proof')
            key = digest(encode(proof))
            claim = result['status'], result['objective'], result['bound']
            if key not in claims and replay:
                data = gzip.decompress((PREVIOUS / (name + '.mps.gz')).read_bytes())
                require(digest(data) == task['sha256'], 'Changed development MPS')
                verified = verifier.replay(data, proof)
                require(verified['accepted'] and
                        (verified['claim'], verified['objective'], verified['global_bound']) == claim,
                        'Replay failed for ' + name)
            require(claims.setdefault(key, claim) == claim, 'Inconsistent proof reuse')
        trials.append(dict(name=name, engine=trial['engine'], result=result))
    return models, trials, len(claims)


def report(blob, replay=False):
    raw = fresh39.checked(gzip.decompress(blob), DATA_SHA)
    models, trials, proofs = audit(raw, replay)
    rows = challenge39.score(models, trials)
    # Alongside the three-run flags expose how often each target was met.
    # A two-of-three improvement cannot change the robust comparison.
    refs = {m['name']: Fraction(m['value']) for m in models if m['reference'] == 'opt'}
    hits = Counter()
    for trial in trials:
        name, engine = trial['name'], trial['engine']
        if name in refs:
            ref = refs[name]
            for key, field in [('quality_runs', 'objective'), ('dual_runs', 'bound')]:
                value = trial['result'][field]
                if value is not None and 100 * abs(Fraction(str(value)) - ref) <= max(1, abs(ref)):
                    hits[name, engine, key] += 1
    for row in rows:
        for engine in challenge39.ENGINES:
            for key in ('quality_runs', 'dual_runs'):
                row[engine][key] = hits[row['name'], engine, key] if row['name'] in refs else None
    table = challenge39.export(rows)
    summary = challenge39.summarize(rows)
    summary.update(
        version='v39', revision=challenge39.FREEZE, development_only=True,
        scope='These 55 previously examined models were used for development and excluded from the independent test.',
        collection='v38 and HiGHS 1.10.0 reuse historical runs. v39 ran later on identical inputs in the '
                   'same queue order. Each cold CLI process read a temporary input.mps. '
                   'Elapsed times across campaigns are descriptive only.',
        scoring='All three runs must qualify. Quality requires absolute objective error at most '
                '0.01 times max(1, absolute reference value) on each known feasible model.',
        trials=len(trials), repeats=3, threads=1, queues=3, wall_seconds=10,
        proofs=proofs, cli_certificates=sum(t['engine'] != 'highs' for t in trials),
        binary_sha256=BINARY, reference_sha256=fresh39.SOLUTION_SHA,
        sha256={JOURNAL: digest(blob), TABLE: digest(table)},
    )
    return {TABLE: table, SUMMARY: json.dumps(summary, indent=2, sort_keys=True).encode() + b'\n'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    for mode in ('check', 'replay', 'publish'):
        modes.add_argument('--' + mode, action='store_true')
    args = parser.parse_args()
    if args.publish:
        buf = io.BytesIO()
        with gzip.GzipFile(filename='', fileobj=buf, mode='wb', mtime=0) as out:
            out.write(collect())
        blob = buf.getvalue()
        files = report(blob, replay=True)
        files[JOURNAL] = blob
        for name, data in files.items():
            (PUBLIC / name).write_bytes(data)
    else:
        files = report((PUBLIC / JOURNAL).read_bytes(), replay=args.replay)
        for name, data in files.items():
            require((PUBLIC / name).read_bytes() == data, 'Changed development output ' + name)
    print('Verified 495 development trials on 55 models.')


if __name__ == '__main__':
    main()
