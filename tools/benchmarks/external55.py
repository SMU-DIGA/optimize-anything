"""Independent v55 multidimensional knapsack panel. Keep public source data in a local cache.

    python3 -S -m tools.benchmarks.external55 --download
    "$OA_MPS_PYTHON" -m tools.benchmarks.external55 --crosscheck
    python3 -S -m tools.benchmarks.external55 --replay
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as F
import gzip
from pathlib import Path
import platform
import sys

from . import external53 as shared, external54 as prev, fresh39, transfer42 as prior
from .peers import ROOT, digest, encode, decode, require

base = prev.base
schedule = prev.schedule
PUBLIC, CACHE = ROOT/'docs/rsi-v55', ROOT/'artifacts/v55/external'
MANIFEST, JOURNAL = prev.MANIFEST, prev.JOURNAL
SUMMARY, RESULTS = prev.SUMMARY, prev.RESULTS
ENGINES = ('v54', 'v55', 'highs')
BASELINE = prev.CANDIDATE
OPTIONS = {e: ['--adaptive'] for e in ENGINES[:2]}
SEED = 'oa-v55-knapsack/'
SOURCES = {name: prev.SOURCES[name] for name in ('mknapcb4', 'mkcbres')}
GROUPS = {'0.25': 't25', '0.50': 't50', '0.75': 't75'}
source = prev.source


def selection():
    used = {m['name'] for m in prev.frozen()['models']}
    for start, ratio in zip((1, 11, 21), GROUPS, strict=True):
        pool = {f'mknapcb4-{i}' for i in range(start, start+10)} - used
        require(len(pool) == 8, 'Unexpected v54 exclusions')
        for name in sorted(pool, key=lambda k: digest((SEED+k).encode()))[:4]:
            yield name, ratio


def generate(cache):
    # Only the first table gives feasible profits, the second gives LP bounds.
    refs = dict(line.split() for line in source(cache, 'mkcbres').splitlines()[12:282])
    require(len(refs) == 270, 'Wrong reference table')
    cases = list(shared.old.convert('mknap', source(cache, 'mknapcb4')))
    require(len(cases) == 30, 'Wrong panel size')
    for name, ratio in selection():
        index = int(name.split('-')[1])-1
        cost, n, rows, ref = cases[index]
        require(n == len(cost) == 100 and len(rows) == 10 and ref == 0,
                'Unexpected Chu–Beasley header')
        require(all(c < 0 for c in cost) and all(
            len(terms) == n and all(a > 0 for _, a in terms)
            and abs(F(rhs)-F(ratio)*sum(F(a) for _, a in terms)) <= 1 for _, terms, rhs in rows),
            'Unexpected weights or capacity ratio')
        meta, raw = shared.model(name, 'mknap', cost, n, rows, -int(refs[f'10.100-{index:02d}']))
        yield dict(meta, group=GROUPS[ratio], tightness=ratio), raw


def protocol(models):
    previous = prev.frozen()
    known = {m['sha256'] for panel in (previous, shared.frozen(), shared.old.frozen())
             for m in panel['models']}
    require(len({m['sha256'] for m in models}-known) == len(models) == 12, 'Missing or duplicate model')
    require([(m['name'], m['group'], m['tightness']) for m in models] ==
            [(name, GROUPS[ratio], ratio) for name, ratio in selection()], 'Changed selection')
    helpers = ['external54', *previous['helpers_sha256']]
    return dict(version='v55', models=models, baseline_sha256=BASELINE, cli_options=OPTIONS,
                source=previous['source'], source_urls={k: previous['source_urls'][k] for k in SOURCES},
                source_sha256=SOURCES, formats=previous['formats'], seed=SEED,
                selection='Remove v54 cases from each block of ten mknapcb4 models. Sort the eight '
                'remaining one-based names per block by SHA256(seed+name). Use the first four of '
                'each. Twelve new models in one family, 100 binary variables and 10 resource limits '
                'each. Retain all results. No tuning on this panel.',
                conversion=previous['conversion'], references=previous['references'],
                engines=ENGINES, scoring=previous['scoring'],
                acceptance='Retain each v54 success per model for plan, bound, gap within 1% and '
                'optimality. A strictly lower worst cost or higher weakest bound counts once as a '
                'gain. Reverse changes count once as a loss. A model can count in both. Require '
                'at least six improved models, at least one in each capacity stratum and more '
                'gains than losses overall. No worst cost rise above 1%. Require strictly lower '
                'mean gap on a nonempty shared set with both stable endpoints. Report median on '
                'the same pairs. Gap = 100*abs(U-L)/max(1,abs(U)). Reject any conflict between '
                'endpoints or with a published feasible profit. Only HiGHS comparisons allow '
                'relative 1e-6 tolerance. Replay all CLI claims. Keep the CLI default unchanged.',
                schedule_sha256=digest(encode(list(schedule(models)))),
                implementation_sha256=digest(Path(__file__).read_bytes().split(b'\n# FROZEN PROTOCOL\n')[0]),
                helpers_sha256={f: digest(Path(__file__).with_name(f+'.py').read_bytes()) for f in helpers},
                prior_protocol_sha256=prev.FROZEN,
                **{k: previous[k] for k in ('wall_seconds', 'worker_reserve', 'repeats', 'queues',
                                             'threads', 'highs', 'peer_tolerance', 'inputs')})


def frozen():
    raw = (PUBLIC/MANIFEST).read_bytes()
    spec = protocol(decode(raw)['models'])
    require(digest(raw) == FROZEN and raw == prior.formatted(spec), 'Changed v55 external protocol')
    return spec


def inputs(cache):
    pairs = list(generate(cache))
    require([m for m, _ in pairs] == frozen()['models'], 'Conversion changed')
    return {m['name']: raw for m, raw in pairs}


def score(models, samples):
    """Reuse the v54 conflict tests, exact CLI comparisons and numerical peer tolerance."""
    old = {(name, then): samples[name, now] for name in (m['name'] for m in models)
           for then, now in zip(prev.ENGINES, ENGINES, strict=True)}
    return [prior.translate(row, prev.ENGINES, ENGINES) for row in prev.score(models, old)]


def acceptance(rows):
    require(len({r['name'] for r in rows}) == len(rows), 'Duplicate model')
    require({r['group'] for r in rows} <= set(GROUPS.values()), 'Unknown group')
    # The v53 gate covers retention, conflicts, paired gap and regression tests.
    result = shared.acceptance([prior.translate(r, ENGINES, shared.ENGINES) for r in rows])
    for key in ('mean_gap_pct', 'median_gap_pct'):
        result[key] = prior.translate(result[key], shared.ENGINES, ENGINES)
    counts = Counter(r['group'] for r in rows if r['name'] in result['improved'])
    result['improved_by_group'] = {g: counts[g] for g in GROUPS.values()}
    result['accepted'] &= len(result['improved']) >= 6 and all(result['improved_by_group'].values())
    return result


def summarize(rows):
    result = prev.summarize([prior.translate(r, ENGINES, prev.ENGINES) for r in rows])
    for key in ('paired_timing', 'shared_vs_highs'):
        result[key] = prior.translate(result[key], prev.ENGINES, ENGINES)
    return prior.translate(result, prev.ENGINES, ENGINES)


def collect(engine, binary, cache):
    spec = frozen()
    # Both CLI versions use the same invocation, timing and independent verifier.
    impl = 'highs' if engine == 'highs' else 'v53'
    if engine == 'highs':
        base.peers.installed('highs')
    else:
        require(OPTIONS[engine] == shared.OPTIONS[impl], 'Unexpected solver options')
        require(binary and BINARIES[engine] and digest(binary.read_bytes()) == BINARIES[engine], 'Wrong CLI')
        binary = binary.resolve()
    raw = inputs(cache)
    folder = cache/engine
    folder.mkdir(parents=True)
    order = list(schedule(spec['models']))
    meta = dict(engine=engine, binary_sha256=BINARIES[engine], protocol_sha256=FROZEN,
                machine=platform.machine(), system=platform.system(), python=platform.python_version())
    (folder/'run.json').write_bytes(encode(meta))

    def queue(index):
        with (folder/f'q{index}.jsonl').open('xb') as stream:
            for task in order[index::base.QUEUES]:
                data = raw[task['name']]
                require(digest(data) == task['sha256'] and task['queue'] == index, 'Bad queue')
                run = shared.attempt(impl, binary, data)
                row = dict(task, engine=engine, result=run['result'], proof=run['proof'])
                stream.write(encode(row)+b'\n')
                stream.flush()

    reserve = base.peers.RESERVE
    try:
        base.peers.RESERVE = base.RESERVE
        with ThreadPoolExecutor(max_workers=base.QUEUES) as pool:
            list(pool.map(queue, range(base.QUEUES)))
    finally:
        base.peers.RESERVE = reserve
    if engine != 'highs':
        require(digest(binary.read_bytes()) == BINARIES[engine], 'Changed CLI')
    print(engine, len(order), 'cold runs', flush=True)


# FROZEN PROTOCOL
FROZEN = 'b1e291a9b5d5421a6fc374eb6fb10e11e418db050b6742e34c493256ee2541db'
CANDIDATE = '4fc1da377e00ab2f4e33dbfc5558e6a3eebe1bdcf493b9160c4e1acfb6f096ca'
ARCHIVE = '5d1bc435e23931e0e0fca68625cdb1d86928c2d399dac79df3bd0ce225f7692a'
BINARIES = dict(v54=BASELINE, v55=CANDIDATE, highs=None)
# Baseline metadata and all 24 records in schedule order, pinned before v55 timing.
BASELINE_RUNS = {
    'v54': '5664bf7a1648026b765dbfbf20f417dd2e7e4b23dec5cea4006b9439a8e992c5',
    'highs': '31899a32b9ee703e687d1a615e35d3e1950b71b27a6e068b80490dde3e6ccb36',
}


def archive(cache):
    order = list(schedule(frozen()['models']))
    runs, lines = {}, []
    for engine in ENGINES:
        folder = cache/engine
        runs[engine] = decode((folder/'run.json').read_bytes())
        streams = [(folder/f'q{i}.jsonl').read_bytes().splitlines() for i in range(base.QUEUES)]
        require(all(len(s)*base.QUEUES == len(order) for s in streams), 'Incomplete queue')
        lines.extend(streams[t['queue']][i//base.QUEUES] for i, t in enumerate(order))
    return gzip.compress(b'\n'.join([encode(runs), *lines])+b'\n', mtime=0)


def audit(blob, cache=None):
    panel = frozen()['models']
    order = list(schedule(panel))
    lines = gzip.decompress(blob).splitlines()
    require(CANDIDATE and CANDIDATE != BASELINE, 'Missing candidate pin')
    require(len(lines) == 1+len(ENGINES)*len(order), 'Missing trials')
    runs = decode(lines[0])
    require(set(runs) == set(ENGINES) and encode(runs) == lines[0], 'Invalid metadata')
    for engine, expected in BASELINE_RUNS.items():
        start = 1+ENGINES.index(engine)*len(order)
        raw = b'\n'.join([encode(runs[engine]), *lines[start:start+len(order)]])+b'\n'
        require(digest(raw) == expected, 'Changed baseline trials')
    machines = set()
    for engine, run in runs.items():
        require(run == dict(engine=engine, binary_sha256=BINARIES[engine], protocol_sha256=FROZEN,
                            machine=run['machine'], system=run['system'], python=run['python']), 'Wrong run')
        machines.add((run['machine'], run['system'], run['python']))
    require(len(machines) == 1, 'Machine metadata changed')
    models = {m['name']: m for m in panel}
    if cache is not None:
        # Full proof replay may need the native exact bound checker. Offline
        # table checks are intentionally independent of the host executable.
        from os import environ
        sys.path.insert(0, str(ROOT/'tools/rsi'))
        from advance import batch55
        require(environ.get('OA_BIN'), 'Set OA_BIN to the CLI for exact proof replay')
        batch55.EXECUTABLE = str(Path(environ['OA_BIN']).resolve(strict=True))
        source_data = inputs(cache)
    samples, claims = defaultdict(list), {}
    for i, line in enumerate(lines[1:]):
        engine, task = ENGINES[i//len(order)], order[i % len(order)]
        trial = decode(line)
        proof = trial['proof']
        require(encode(dict(task, engine=engine, proof=proof, result=trial['result'])) == line, 'Bad trial')
        name = task['name']
        result = base.normalized(models[name], trial)
        samples[name, engine].append(result)
        if proof is not None:
            claim = result['status'], result['objective'], result['bound']
            key = digest(encode(proof))
            require(claims.setdefault(key, claim) == claim, 'Conflicting proof claims')
            if cache is not None:
                base.replay(source_data[name], proof, *claim)
    return panel, samples, runs, len(claims)


def report(blob, cache=None):
    panel, samples, runs, proofs = audit(blob, cache)
    rows = score(panel, samples)
    table = []
    for row in rows:
        flat = {k: v for k, v in row.items() if k not in ENGINES}
        for engine in ENGINES:
            flat.update({engine+'_'+k: int(v) if isinstance(v, bool) else v for k, v in row[engine].items()})
        table.append(flat)
    raw = fresh39.csv_bytes(table)
    # Report how much room for gains the stronger baseline left in each group.
    open_rows = [r for r in rows if not r['v54']['optimal']]
    summary = dict(summarize(rows), **acceptance(rows), version='v55', proofs=proofs, runs=runs,
                   baseline_open_models=[r['name'] for r in open_rows],
                   baseline_open_groups=sorted({r['group'] for r in open_rows}),
                   by_group={g: summarize([r for r in rows if r['group'] == g])
                             for g in {r['group'] for r in rows}},
                   sha256={MANIFEST: FROZEN, JOURNAL: digest(blob), RESULTS: digest(raw)},
                   note='Use the larger cost and smaller lower bound over both runs. Gate means and '
                        'medians use the same paired models. Individual summaries use all stable endpoints '
                        'for each engine. CLI claims replay exactly. HiGHS is numerical. Reference '
                        'matches do not certify optimality. Elapsed times from separate sessions are indicative.')
    return {RESULTS: raw, SUMMARY: prior.formatted(summary)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--collect', choices=ENGINES)
    mode.add_argument('--export', type=Path)
    for action in ('download', 'crosscheck', 'publish', 'check', 'replay'):
        mode.add_argument('--'+action, action='store_true')
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--cache', type=Path, default=CACHE)
    args = parser.parse_args()
    cache = args.cache
    if args.collect:
        return collect(args.collect, args.binary, cache)
    if args.download:
        for name in SOURCES:
            source(cache, name, download=True)
        print(len(inputs(cache)), 'verified inputs')
        return
    if args.export or args.crosscheck:
        if args.export:
            args.export.mkdir(parents=True)
        else:
            sys.path.insert(0, str(ROOT/'tools/rsi'))
            from milp.crosscheck import check_model
        for name, raw in inputs(cache).items():
            if args.export:
                (args.export/(name+'.mps')).write_bytes(raw)
            else:
                check_model(raw)
        return
    if args.publish:
        blob = archive(cache)
        outputs = dict(report(blob, cache), **{JOURNAL: blob})
        for name, raw in outputs.items():
            path = PUBLIC/name
            require(not path.exists() or path.read_bytes() == raw, 'Refusing to replace '+name)
        for name, raw in outputs.items():
            (PUBLIC/name).write_bytes(raw)
    else:
        blob = (PUBLIC/JOURNAL).read_bytes()
        require(digest(blob) == ARCHIVE, 'Changed trial archive')
        for name, raw in report(blob, cache if args.replay else None).items():
            require((PUBLIC/name).read_bytes() == raw, 'Changed '+name)
    print('Verified 72 trials on 12 public v55 models.')


if __name__ == '__main__':
    main()
