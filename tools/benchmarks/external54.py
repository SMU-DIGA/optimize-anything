"""Independent v54 multidimensional knapsack panel. Keep public source data in a local cache.

    python3 -S -m tools.benchmarks.external54 --download
    "$OA_MPS_PYTHON" -m tools.benchmarks.external54 --crosscheck
    python3 -S -m tools.benchmarks.external54 --replay
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as F
import gzip
from pathlib import Path
import platform
import subprocess
import sys

from . import external53 as prev, fresh39, transfer42 as prior
from .peers import ROOT, digest, encode, decode, require

base = prev.base
schedule = prev.schedule
PUBLIC, CACHE = ROOT/'docs/rsi-v54', ROOT/'artifacts/v54/external'
MANIFEST, JOURNAL = prev.MANIFEST, prev.JOURNAL
SUMMARY, RESULTS = prev.SUMMARY, prev.RESULTS
ENGINES = ('v53', 'v54', 'highs')
BASELINE = '4d3a9a4e86baf74149f9890a6a4c03f81617c5e1a2a9de661f0c2571e31ace04'
OPTIONS = {e: ['--adaptive'] for e in ENGINES[:2]}
SEED = 'oa-v54-knapsack/'
FILES = {'mknapcb1': 5, 'mknapcb4': 10}
SOURCES = dict(mkcbres=prev.SOURCES['mkcbres'], mknapcb1=prev.SOURCES['mknapcb1'],
               mknapcb4='291183198f7842f52a40979283fac2f42e5cccbca500dada05d51fa36797a039')
GROUPS = ('m5', 'm10')


def source(cache, name, download=False):
    path = cache/'source'/(name+'.txt')
    if download and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = subprocess.check_output(['curl', '-fsSL', '--proto', '=https', '--max-time', '30',
                                       '--max-filesize', '1000000', prev.URL+'files/'+path.name])
        require(digest(raw) == SOURCES[name], 'Changed OR-Library file '+name)
        with path.open('xb') as stream:
            stream.write(raw)
    raw = path.read_bytes()
    require(digest(raw) == SOURCES[name], 'Wrong source '+name)
    return raw.decode('ascii')


def selection():
    used = {m['name'] for m in prev.frozen()['models']}
    for file, m in FILES.items():
        for start, ratio in [(1, '0.25'), (11, '0.50'), (21, '0.75')]:
            pool = [i for i in range(start, start+10) if f'{file}-{i}' not in used]
            for i in sorted(pool, key=lambda k: digest(f'{SEED}{file}-{k}'.encode()))[:2]:
                yield file, m, i, ratio


def generate(cache):
    # Only the first table gives feasible profits, the second gives LP bounds.
    refs = dict(line.split() for line in source(cache, 'mkcbres').splitlines()[12:282])
    require(len(refs) == 270, 'Wrong reference table')
    cases = {f: list(prev.old.convert('mknap', source(cache, f))) for f in FILES}
    for file, m, i, ratio in selection():
        cost, n, rows, ref = cases[file][i-1]
        require(len(cases[file]) == 30 and n == 100 and len(rows) == m and ref == 0,
                'Unexpected Chu–Beasley header')
        require(all(c < 0 for c in cost) and all(
            len(terms) == n and all(a > 0 for _, a in terms)
            and abs(F(rhs)-F(ratio)*sum(F(a) for _, a in terms)) <= 1 for _, terms, rhs in rows),
            'Unexpected weights or capacity ratio')
        name = f'{file}-{i}'
        meta, raw = prev.model(name, 'mknap', cost, n, rows, -int(refs[f'{m}.100-{i-1:02d}']))
        yield dict(meta, group=f'm{m}', tightness=ratio), raw


def protocol(models):
    previous = prev.frozen()
    known = {m['sha256'] for panel in (previous, prev.old.frozen()) for m in panel['models']}
    require(len({m['sha256'] for m in models}-known) == len(models) == 12, 'Missing or duplicate model')
    require([(m['name'], m['group'], m['tightness']) for m in models] ==
            [(f'{f}-{i}', f'm{m}', ratio) for f, m, i, ratio in selection()], 'Changed selection')
    helpers = ['external53', 'external43', 'transfer42', 'transfer40', 'peers', 'peers_worker']
    return dict(version='v54', models=models, baseline_sha256=BASELINE, cli_options=OPTIONS,
                source=previous['source'], source_urls={k: prev.URL+'files/'+k+'.txt' for k in SOURCES},
                source_sha256=SOURCES, formats={'mknap': prev.URL+'mknapinfo.html'}, seed=SEED,
                selection='Within each source file, remove v53 models. Sort the remaining names in '
                'each block of ten by SHA256(seed+name), one-based indices. Use the first two per '
                'block. Twelve distinct models in one family, six per resource count, no exclusions.',
                conversion='Minimize negative integer profit under original resource limits and '
                'binary decisions. No model name, reference or warm start is provided to the solver.',
                references='mkcbres first table, zero-based indices. Negated feasible profits are '
                'upper bounds only. Beating one is allowed. Reference matches do not certify optimality.',
                engines=ENGINES, scoring=previous['scoring'],
                acceptance='Retain every v53 plan, bound, tight and optimal success on every model. '
                'An improved model has a strictly lower paired worst cost or higher paired weakest '
                'bound. A model can also regress in the other metric. Require at least two improved '
                'models in EACH of m5 and m10 and more improvements than regressions overall. No '
                'cost regression greater than 1%. Require strictly lower mean gap on a nonempty '
                'shared set with both stable endpoints. Report median on those same pairs. '
                'Gap = 100*abs(U-L)/max(1,abs(U)). No conflicts between any upper and lower endpoint '
                'or with a published feasible profit. Only HiGHS comparisons allow relative 1e-6 '
                'tolerance. Replay all CLI claims. This panel does not change the CLI default.',
                schedule_sha256=digest(encode(list(schedule(models)))),
                implementation_sha256=digest(Path(__file__).read_bytes().split(b'\n# FROZEN PROTOCOL\n')[0]),
                helpers_sha256={f: digest(Path(__file__).with_name(f+'.py').read_bytes()) for f in helpers},
                prior_protocol_sha256=prev.FROZEN,
                **{k: previous[k] for k in ('wall_seconds', 'worker_reserve', 'repeats', 'queues',
                                             'threads', 'highs', 'peer_tolerance', 'inputs')})


def frozen():
    raw = (PUBLIC/MANIFEST).read_bytes()
    spec = protocol(decode(raw)['models'])
    require(digest(raw) == FROZEN and raw == prior.formatted(spec), 'Changed v54 external protocol')
    return spec


def inputs(cache):
    pairs = list(generate(cache))
    require([m for m, _ in pairs] == frozen()['models'], 'Conversion changed')
    return {m['name']: raw for m, raw in pairs}


def score(models, samples):
    """Reuse the v53 conflict tests, exact CLI comparisons and numerical peer tolerance."""
    old = {(name, then): samples[name, now] for name in (m['name'] for m in models)
           for then, now in zip(prev.ENGINES, ENGINES, strict=True)}
    return [prior.translate(row, prev.ENGINES, ENGINES) for row in prev.score(models, old)]


def acceptance(rows):
    require({r['group'] for r in rows} <= set(GROUPS), 'Unknown group')
    result = prev.acceptance([prior.translate(r, ENGINES, prev.ENGINES) for r in rows])
    for key in ('mean_gap_pct', 'median_gap_pct'):
        result[key] = prior.translate(result[key], prev.ENGINES, ENGINES)
    counts = Counter(r['group'] for r in rows if r['name'] in result['improved'])
    result['improved_by_group'] = {g: counts[g] for g in GROUPS}
    result['accepted'] &= all(counts[g] >= 2 for g in GROUPS)
    return result


def summarize(rows):
    result = prev.summarize([prior.translate(r, ENGINES, prev.ENGINES) for r in rows])
    for key in ('paired_timing', 'shared_vs_highs'):
        result[key] = prior.translate(result[key], prev.ENGINES, ENGINES)
    result = prior.translate(result, prev.ENGINES, ENGINES)
    for e in ENGINES:
        result[e]['reached_reference'] = sum(
            r[e]['point'] and r[e]['upper'] <= F(r['reference']) +
            (max(1,abs(F(r['reference'])))*F(1,10**6) if e == 'highs' else 0) for r in rows)
    return result


def collect(engine, binary, cache):
    spec = frozen()
    # Both CLI versions use the same invocation, timing and independent verifier.
    impl = 'highs' if engine == 'highs' else 'v53'
    if engine == 'highs':
        base.peers.installed('highs')
    else:
        require(OPTIONS[engine] == prev.OPTIONS[impl], 'Unexpected solver options')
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
                run = prev.attempt(impl, binary, data)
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
FROZEN = 'edd8cccb8754e406eaef288fdcc4a1b5033a94c610c4baa5e8bc74ca08df5410'
CANDIDATE = '59695864c557618e7099d34ebabc078b816cff3862f32eab3b9c3a33d690a50b'
ARCHIVE = '68d7b217d10c45bedeb552461cf9ed43c84edf25fc48df7b1047ab17faf589f0'
BINARIES = dict(v53=BASELINE, v54=CANDIDATE, highs=None)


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
    require(len(lines) == 1+len(ENGINES)*len(order), 'Missing trials')
    runs = decode(lines[0])
    require(set(runs) == set(ENGINES) and encode(runs) == lines[0], 'Invalid metadata')
    machines = set()
    for engine, run in runs.items():
        require(run == dict(engine=engine, binary_sha256=BINARIES[engine], protocol_sha256=FROZEN,
                            machine=run['machine'], system=run['system'], python=run['python']), 'Wrong run')
        machines.add((run['machine'], run['system'], run['python']))
    require(len(machines) == 1, 'Machine metadata changed')
    models = {m['name']: m for m in panel}
    if cache is not None:
        sys.path.insert(0, str(ROOT/'tools/rsi'))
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
    open_rows = [r for r in rows if not r['v53']['optimal']]
    summary = dict(summarize(rows), **acceptance(rows), version='v54', proofs=proofs, runs=runs,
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
    print('Verified 72 trials on 12 public v54 models.')


if __name__ == '__main__':
    main()
