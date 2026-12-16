"""Revisit every v54 model left open and ablate price and slack pruning.

    python3 -S -m tools.benchmarks.ablation55 --check
    python3 -S -m tools.benchmarks.external54 --download
    OA_BIN=/absolute/path/to/optimize-anything python3 -S -m tools.benchmarks.ablation55 --replay

Collection uses OA_MPS_PYTHON with the solver dependencies. The v54 and HiGHS
measurements come from the immutable v54 journal. No new peer timing is implied.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import os
from pathlib import Path
import platform
import sys
from time import monotonic_ns

from . import external54 as old
from .peers import ROOT, decode, digest, encode, require

PUBLIC = ROOT/'docs/rsi-v55'
CACHE = ROOT/'artifacts/v55/ablation'
BINARY = ROOT/'artifacts/v55/package/optimize-anything'
JOURNAL, SUMMARY = 'ablation-trials.jsonl.gz', 'ablation.json'
RESULTS, COUNTS = 'ablation.csv', 'ablation-counts.csv'
ENGINES = ('v54', 'v55', 'highs')
MODES = ('full', 'no_prices', 'no_slack')
CANDIDATE = '4fc1da377e00ab2f4e33dbfc5558e6a3eebe1bdcf493b9160c4e1acfb6f096ca'
ARCHIVE = '64573a7869816e881cc371dedbe6d86a4084a5d2c639a127c6a3f1a36a7b0599'


def baseline():
    blob = (old.PUBLIC/old.JOURNAL).read_bytes()
    require(digest(blob) == old.ARCHIVE, 'Changed v54 trial archive')
    panel, samples, runs, _ = old.audit(blob)
    names = {r['name'] for r in old.score(panel, samples) if not r['v54']['optimal']}
    models = [m for m in panel if m['name'] in names]
    require(len(models) == 6 and all(m['group'] == 'm10' for m in models), 'Wrong development set')
    proofs = []
    for line in gzip.decompress(blob).splitlines()[1:]:
        trial = decode(line)
        if trial['engine'] == 'v54' and trial['name'] in names:
            proofs.append(trial)
    return models, samples, runs['v54'], proofs


def collect(binary):
    models, _, _, _ = baseline()
    binary = binary.resolve(strict=True)
    require(digest(binary.read_bytes()) == CANDIDATE, 'Wrong v55 binary')
    data, order = old.inputs(old.CACHE), list(old.schedule(models))
    CACHE.mkdir(parents=True)
    meta = dict(machine=platform.machine(), system=platform.system(), python=platform.python_version(),
                engine='v55', binary_sha256=CANDIDATE, baseline_archive=old.ARCHIVE)
    (CACHE/'run.json').write_bytes(encode(meta))

    def queue(index):
        with (CACHE/f'q{index}.jsonl').open('xb') as stream:
            for task in order[index::old.base.QUEUES]:
                raw = data[task['name']]
                require(digest(raw) == task['sha256'] and task['queue'] == index, 'Wrong queue or input')
                # Same --adaptive invocation and 10 s wall clock as the v54 run.
                run = old.prev.attempt('v53', binary, raw)
                row = dict(task, engine='v55', result=run['result'], proof=run['proof'])
                stream.write(encode(row)+b'\n')
                stream.flush()
                print(task['name'], task['repeat'], run['result']['status'], flush=True)

    with ThreadPoolExecutor(max_workers=old.base.QUEUES) as pool:
        list(pool.map(queue, range(old.base.QUEUES)))
    require(digest(binary.read_bytes()) == CANDIDATE, 'Changed v55 binary')


def read_runs():
    order = list(old.schedule(baseline()[0]))
    queues = [(CACHE/f'q{i}.jsonl').read_bytes().splitlines() for i in range(old.base.QUEUES)]
    require(all(len(q)*old.base.QUEUES == len(order) for q in queues), 'Incomplete v55 run')
    return [(CACHE/'run.json').read_bytes(),
            *(queues[t['queue']][i//old.base.QUEUES] for i, t in enumerate(order))]


def audit(lines, replay=False):
    models, samples, host, trials = baseline()
    order = list(old.schedule(models))
    require(len(lines) == len(order)+1, 'Wrong trial count')
    expected = dict(machine=host['machine'], system=host['system'], python=host['python'],
                    engine='v55', binary_sha256=CANDIDATE, baseline_archive=old.ARCHIVE)
    require(lines[0] == encode(expected), 'Changed binary or host metadata')
    by_name = {m['name']: m for m in models}
    recipes = {}
    for task, line in zip(order, lines[1:], strict=True):
        trial = decode(line)
        require(line == encode(dict(task, engine='v55', result=trial['result'], proof=trial['proof'])),
                'Changed trial or schedule')
        name = task['name']
        samples[name, 'v55'].append(old.base.normalized(by_name[name], trial))
        trials.append(trial)
        cuts = ((trial['proof'] or {}).get('evidence', {}).get('cuts') or {})
        if cuts.get('kind') == 'batch_core':
            recipes.setdefault((name, digest(encode(cuts))), cuts)
    # Preserve all v54 endpoint conflict checks and pair both repeats.
    paired = {(name, a): samples[name, b] for name in by_name
              for a, b in zip(old.ENGINES, ENGINES, strict=True)}
    rows = old.score(models, paired)
    require(not any(r['conflict'] for r in rows), 'Conflicting endpoints')
    claims = {}
    if replay:
        sys.path.insert(0, str(ROOT/'tools/rsi'))
        from advance import batch55
        require(os.environ.get('OA_BIN'), 'Set OA_BIN to the CLI for offline batch replay')
        batch55.EXECUTABLE = str(Path(os.environ['OA_BIN']).resolve(strict=True))
        raw = old.inputs(old.CACHE)
    for t in trials:
        if t['proof'] is None:
            continue
        claim = tuple(t['result'][k] for k in ('status', 'objective', 'bound'))
        key = digest(encode(t['proof']))
        require(claims.setdefault(key, claim) == claim, 'Conflicting claims')
        if replay:
            old.base.replay(raw[t['name']], t['proof'], *claim)
    return rows, recipes, len(claims)


def measure(recipes):
    from advance import batch55, check
    data = old.inputs(old.CACHE)
    records = []
    for (name, key), cert in recipes.items():
        p = check.read(data[name])
        for mode in MODES:
            variant = dict(cert, prices=[]) if mode == 'no_prices' else cert
            start = monotonic_ns()
            result = batch55.inspect(p, variant, slack=mode != 'no_slack')
            duration = monotonic_ns()-start
            counts = {k: result[k] for k in ('visits', 'nodes', 'singles', 'filtered')}
            records.append(dict(name=name, recipe=key, mode=mode, counts=counts, elapsed_ns=duration))
    return records


def ablation_rows(recipes, records, repeat=None):
    require(len(records) == len(recipes)*len(MODES), 'Missing ablation')
    table = []
    for (name, key), cert in recipes.items():
        reference = records[len(table)]['counts']
        for mode in MODES:
            i = len(table)
            record = records[i]
            counts = record['counts']
            require(record == dict(name=name, recipe=key, mode=mode, elapsed_ns=record['elapsed_ns'],
                                   counts=counts), 'Changed ablation or recipe')
            require(type(record['elapsed_ns']) is int and record['elapsed_ns'] > 0, 'Invalid elapsed time')
            require(set(counts) == {'visits', 'nodes', 'singles', 'filtered'}
                    and all(type(v) is int and v >= 0 for v in counts.values()), 'Invalid replay counts')
            require(mode != 'no_prices' or counts['filtered'] == 0, 'Filters active without prices')
            require(counts['filtered'] <= counts['visits'] == reference['visits']
                    and counts['nodes'] >= reference['nodes'] and counts['singles'] >= reference['singles']
                    and (mode == 'no_prices' or counts['filtered'] == reference['filtered']),
                    'Inconsistent ablation')
            if repeat is not None:
                require(counts == repeat[i]['counts'], 'Changed replay counts')
            width = int(cert['width'])
            table.append(dict(name=name, recipe=key, mode=mode, target=cert['target'], width=width,
                              prices=0 if mode == 'no_prices' else len(cert.get('prices', [])),
                              **counts, cartesian_pairs=counts['visits']*(1 << width),
                              replay_ms=round(record['elapsed_ns']/10**6, 3)))
    return table


def report(blob, replay=False):
    lines = gzip.decompress(blob).splitlines()
    records = decode(lines.pop())
    rows, recipes, proofs = audit(lines, replay)
    measurements = ablation_rows(recipes, records, measure(recipes) if replay else None)
    require(measurements, 'No batch recipes')
    flat = []
    for row in rows:
        r = old.prior.translate(row, old.ENGINES, ENGINES)
        entry = {k: v for k, v in r.items() if k not in ENGINES}
        for e in ENGINES:
            entry.update({e+'_'+k: int(v) if isinstance(v, bool) else v for k, v in r[e].items()})
        flat.append(entry)
    summary = old.summarize(rows)
    for k in ('paired_timing', 'shared_vs_highs'):
        summary[k] = old.prior.translate(summary[k], old.ENGINES, ENGINES)
    summary = old.prior.translate(summary, old.ENGINES, ENGINES)
    totals = {mode: {k: sum(row[k] for row in measurements if row['mode'] == mode)
                     for k in ('visits', 'nodes', 'singles', 'filtered', 'cartesian_pairs')} for mode in MODES}
    results, counts = old.fresh39.csv_bytes(flat), old.fresh39.csv_bytes(measurements)
    summary.update(version='v55', names=[r['name'] for r in rows], proofs=proofs, recipes=len(recipes),
                   trials=len(rows)*2*len(ENGINES), totals=totals, baseline_archive=old.ARCHIVE,
                   repeats=2, wall_seconds=10, queues=old.base.QUEUES, options=['--adaptive'],
                   cli_sha256=CANDIDATE, sha256={JOURNAL: digest(blob), RESULTS: digest(results),
                                                 COUNTS: digest(counts)},
                   note='Development set selected by v54 failure to prove optimality on both runs. '
                        'Two cold runs per engine, 10 seconds each. v54 and numerical HiGHS results '
                        'are archived, so times across sessions are indicative. Each distinct v55 '
                        'batch recipe runs once per mode at the same target. Disable one test at '
                        'a time. Disabling both exceeded the checker limit during development. '
                        'Cartesian pairs count '
                        'all core assignments per visited tail before filtering. They are a theoretical '
                        'comparison. Exact replay checks counts independently of timing.',
                   counters=dict(visits='Tail assignments enumerated under the root price budget.',
                                 filtered='Visited tails rejected by an additional price.',
                                 nodes='Core index boxes queried after tail filtering.',
                                 singles='Core assignments examined in opened leaves.'))
    return {SUMMARY: old.prior.formatted(summary), RESULTS: results, COUNTS: counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for mode in ('collect', 'publish', 'check', 'replay'):
        group.add_argument('--'+mode, action='store_true')
    parser.add_argument('--binary', type=Path, default=BINARY)
    args = parser.parse_args()
    if args.collect:
        return collect(args.binary)
    if args.publish:
        lines = read_runs()
        _, recipes, _ = audit(lines, replay=True)
        blob = gzip.compress(b'\n'.join([*lines, encode(measure(recipes))])+b'\n', mtime=0)
        outputs = dict(report(blob), **{JOURNAL: blob})
        for name, raw in outputs.items():
            path = PUBLIC/name
            require(not path.exists() or path.read_bytes() == raw, 'Refusing to replace '+name)
        for name, raw in outputs.items():
            (PUBLIC/name).write_bytes(raw)
        print('Archive SHA256', digest(blob))
    else:
        blob = (PUBLIC/JOURNAL).read_bytes()
        require(digest(blob) == ARCHIVE, 'Changed v55 development archive')
        for name, raw in report(blob, args.replay).items():
            require((PUBLIC/name).read_bytes() == raw, 'Changed '+name)
    print('Verified 36 development trials on the six open v54 models.')


if __name__ == '__main__':
    main()
