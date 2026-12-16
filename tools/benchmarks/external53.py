"""OR-Library public MILPs for v53. Source data remains in a private cache.

    python3 -S -m tools.benchmarks.external53 --download
    python3 -m tools.benchmarks.external53 --crosscheck
    python3 -S -m tools.benchmarks.external53 --replay

Collection uses OA_MPS_PYTHON and the v43 numerical environment.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as F
import gzip
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from statistics import mean, median
from time import monotonic

from . import external43 as old, fresh39, transfer42 as prior
from .peers import ROOT, digest, encode, decode, require

base = prior.base
PUBLIC = ROOT/'docs/rsi-v53'
CACHE = ROOT/'artifacts/v53/external'
ENGINES = ('v43', 'v53', 'highs')
MANIFEST, JOURNAL = 'external-protocol.json', 'external-trials.jsonl.gz'
SUMMARY, RESULTS = 'external.json', 'external.csv'
URL = 'https://people.brunel.ac.uk/~mastjjb/jeb/orlib/'
BASELINE = '33ea5748c746c85d55ba358b41c7e2f4ae55897e66af78e2fd142197599d134a'
SEED = 'oa-v53-public/'
OPTIONS = {'v43': [], 'v53': ['--adaptive']}
SOURCES = {
    'cap51': '519deaa93fa8000e73a5d0f06149ef157b5b6a96d2711690178693f2547735ea',
    'cap61': '25242994e36e377b16fb9f943bb201641ee03682e84842764db6ab66d931214c',
    'cap62': '73d2f244040e44068da5a8b4d2fbbe2fbdd7d672a73dd182439f2fcfbc8ff39f',
    'cap63': '6692ce849999847180ab50813cf6b7d2241fc4ab39d480da86b26845032ff1dc',
    'cap64': 'b2fa37305a456768560c5706cca36d84eaff86d16dc7bc9d1afb96d55fb4110d',
    'capopt': '62a1ebca1a102f3fe5a43ebef3262a5350534c7dcd4d0e60578cc5016f3193ca',
    'gap3': '1f3e510ed64f51d66ae937da92c47f129296de910134832ec68e3d088c0ca1b2',
    'gap6': 'ee8a4a3cec50bde1b8544ba8d2908b0e00266b32630fa0ed2a04ef363656a784',
    'mkcbres': 'b7965362550910ce93220f0522a0f5dbd7e6e3ea30640576ba1359a4ddfe9607',
    'mknapcb1': '53011406c49617c8fe0bd783cf4bd3f0552657a70d56529c926304f750d995c3',
    'scp410': 'd10d8531380a005299a4dce4c08a77c11568cdbd484a0ccf1da3a3e7c65b5187',
    'scp42': '08094a5dda03cdc4975e5750978131f45462645ff1f44abd0816c05cf706edd7',
    'scp46': '465c0a82beed8789cf0ae6104c035925d4539b6967956428cd8fbafe65a1c316',
    'scp47': '74bcc2f3544a37c4ef0f18cce72285a665137e9b509fb48e8ab1be581c10a9db',
}
GAP_OPT = {'gap3': [580, 564, 573, 570, 564], 'gap6': [761, 759, 758, 752, 747]}
SCP_OPT = {'scp42': 512, 'scp46': 560, 'scp47': 430, 'scp410': 514}


def source(cache, name, download=False):
    path = cache/'source'/(name+'.txt')
    if download and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = subprocess.check_output(['curl', '-fsSL', '--proto', '=https', '--max-time', '30',
                                       '--max-filesize', '1000000', URL+'files/'+path.name])
        require(digest(raw) == SOURCES[name], 'Changed OR-Library file '+name)
        with path.open('xb') as stream:
            stream.write(raw)
    raw = path.read_bytes()
    require(digest(raw) == SOURCES[name], 'Wrong source '+name)
    return raw.decode('ascii')


def select(names, count):
    return sorted(names, key=lambda name: digest((SEED+name).encode()))[:count]


def covering(text):
    tokens = iter(map(int, text.split()))
    m, n = next(tokens), next(tokens)
    costs = [next(tokens) for _ in range(n)]
    rows = []
    for _ in range(m):
        ids = [next(tokens)-1 for _ in range(next(tokens))]
        require(ids and len(ids) == len(set(ids)) and min(ids) >= 0 and max(ids) < n,
                'Invalid set covering row')
        rows.append(('G', [(i, 1) for i in ids], 1))
    require(next(tokens, None) is None, 'Unconsumed input')
    return costs, n, rows


def model(name, group, cost, n, rows, reference):
    raw = old.write_mps(cost, n, rows)
    kind = {'mknap': 'feasible', 'cap': 'rounded_optimum'}.get(group, 'optimum')
    return dict(name=name, group=group, family='mip', sha256=digest(raw),
                variables=len(cost), constraints=len(rows), continuous=len(cost)-n,
                nonzeros=sum(len(terms) for _, terms, _ in rows), reference=str(reference),
                reference_kind=kind), raw


def generate(cache):
    caps = dict(row.split() for row in source(cache, 'capopt').splitlines()[1:10])
    for name in ('cap51', 'cap61', 'cap62', 'cap63', 'cap64'):
        case, = old.convert('cap', source(cache, name), [caps[name]])
        yield model(name, 'cap', *case)
    for file, values in GAP_OPT.items():
        for i, case in enumerate(old.convert('gap', source(cache, file), values), 1):
            yield model(f'{file}-{i}', 'gap', *case)
    # Use only the first (feasible) table. File labels number from zero.
    refs = dict(line.split() for line in source(cache, 'mkcbres').splitlines()[12:42])
    chosen = {name for j in (1, 11, 21)
              for name in select([f'mknapcb1-{i}' for i in range(j, j+10)], 2)}
    for i, (cost, n, rows, placeholder) in enumerate(old.convert('mknap', source(cache, 'mknapcb1')), 1):
        require(placeholder == 0, 'Unexpected knapsack reference')
        name = f'mknapcb1-{i}'
        if name in chosen:
            yield model(name, 'mknap', cost, n, rows, -int(refs[f'5.100-{i-1:02d}']))
    for name in select([f'scp4{i}' for i in range(1, 11)], 4):
        yield model(name, 'scp', *covering(source(cache, name)), SCP_OPT[name])


def schedule(models):
    # Round robin across the full two repeats, even when a repeat is odd-sized.
    for i, task in enumerate(base.schedule(models)):
        yield dict(task, queue=i % base.QUEUES)


def protocol(models):
    previous = old.frozen()
    known = {m['sha256'] for m in previous['models']}
    require(len({m['sha256'] for m in models}-known) == len(models) == 25, 'Duplicate or missing model')
    return dict(version='v53', models=models, baseline_sha256=BASELINE, cli_options=OPTIONS,
                source=previous['source'], source_urls={k: URL+'files/'+k+'.txt' for k in SOURCES},
                source_sha256=SOURCES, formats={k: URL+k+'info.html' for k in ('cap', 'gap', 'mknap', 'scp')},
                seed=SEED, selection='All CAP sets V and VI, all GAP3 and GAP6. Ascending SHA256 of seed+name '
                'selects two from each consecutive block of ten mknapcb1-1 to mknapcb1-30 and four '
                'from scp41 to scp410. Distinct MPS bytes from v43. Related families can share parameters. '
                'All retained. No tuning on this panel.',
                conversion='CAP fractional assignments with binary openings. GAP maximizes assignment '
                'profit. MKNAP maximizes item profit. Negate both maximizations. SCP minimizes covering '
                'column cost, at least one per row. Use source decimals unchanged.',
                references='capopt optima within 0.0005, gapinfo optima, mkcbres first-table feasible '
                'values (upper bounds only after negation), SCP optima in Nan Li, table 1.3, '
                'https://knight.cis.temple.edu/~latecki/Dissertations/DissertationNanLi.pdf#page=30',
                engines=ENGINES, scoring=previous['scoring'],
                acceptance='Retain every v43 success on each model (point, bound, tight, optimum). '
                'Count a model once as improved for any strictly lower paired worst cost or higher '
                'paired weakest bound, once as regressed for any reverse change, possibly both. '
                'Require more improved models than regressed and improvements in at least two groups. '
                'No paired worst cost rise above 1%. Require strictly lower mean gap on the nonempty '
                'intersection with stable points and bounds in both versions. Report median on the same '
                'pairs. Gap = 100*abs(U-L)/max(1,abs(U)). Keep every failure. Replay every CLI claim. '
                'Any reference or endpoint conflict blocks acceptance. Only numerical comparisons '
                'allow 1e-6 times max(1,abs(cost)) beyond reference rounding.',
                schedule_sha256=digest(encode(list(schedule(models)))),
                implementation_sha256=digest(Path(__file__).read_bytes().split(b'\n# FROZEN PROTOCOL\n')[0]),
                prior_protocol_sha256=old.FROZEN,
                **{k: previous[k] for k in ('wall_seconds', 'worker_reserve', 'repeats', 'queues',
                                             'threads', 'highs', 'peer_tolerance', 'inputs')})


def score(models, samples):
    rows = []
    for model_info in models:
        row = model_info.copy()
        ref = F(row['reference'])
        tolerance = F(1, 2000) if row['reference_kind'] == 'rounded_optimum' else 0
        points = [(ref+tolerance, False)]
        bounds = [] if row['reference_kind'] == 'feasible' else [(ref-tolerance, False)]
        for engine in ENGINES:
            runs = samples[row['name'], engine]
            for run in runs:
                for key, values in (('objective', points), ('bound', bounds)):
                    if run[key] is not None:
                        values.append((F(str(run[key])), engine == 'highs'))
            summary = row[engine] = base.assess(runs)
            eps = tolerance + (max(1, abs(ref))*F(1, 10**6) if engine == 'highs' else 0)
            summary['matches_reference'] = summary['point'] and abs(summary['upper']-ref) <= eps
            summary['gap_pct'] = base.pct(prior.gap(summary)) if summary['point'] and summary['bounded'] else None
        row['conflict'] = any(lower > upper + (max(1, abs(upper))*F(1, 10**6) if peer or num else 0)
                              for upper, num in points for lower, peer in bounds)
        for rival in ('v43', 'highs'):
            candidate, peer = row['v53'], row[rival]
            row[rival+'_cost'] = base.pair(candidate['upper'], peer['upper'], rival == 'highs')
            delta = (base.relative(candidate['upper'], peer['upper'])
                     if candidate['point'] and peer['point'] else None)
            row[rival+'_delta_pct'] = base.pct(delta)
            row[rival+'_bound'] = base.pair(*(-r['lower'] if r['bounded'] else None
                                                for r in (candidate, peer)), rival == 'highs')
        rows.append(row)
    return rows


def acceptance(rows):
    lost = {metric: [r['name'] for r in rows if r['v43'][metric] and not r['v53'][metric]]
            for metric in ('point', 'bounded', 'tight', 'optimal')}
    bad = [r['name'] for r in rows if r['v43']['point'] and r['v53']['point']
           and base.relative(r['v53']['upper'], r['v43']['upper']) > 1]
    conflicts = [r['name'] for r in rows if r['conflict']]
    wins = [r for r in rows if 'win' in (r['v43_cost'], r['v43_bound'])]
    losses = [r['name'] for r in rows if 'loss' in (r['v43_cost'], r['v43_bound'])]
    groups = sorted({r['group'] for r in wins})
    common = [r for r in rows if all(r[e]['point'] and r[e]['bounded'] for e in ENGINES[:2])]
    gaps = {e: [prior.gap(r[e]) for r in common] for e in ENGINES[:2]}
    ok = (not conflicts and not any(lost.values()) and not bad and len(groups) >= 2
          and len(wins) > len(losses) and bool(common) and mean(gaps['v53']) < mean(gaps['v43']))
    return dict(accepted=ok, shared_gaps=len(common), unpaired_gaps=[r['name'] for r in rows if r not in common],
                improved_groups=groups, improved=[r['name'] for r in wins], regressed=losses, lost=lost,
                regressions_over_one_pct=bad, conflicts=conflicts,
                mean_gap_pct={e: base.pct(mean(v)) if v else None for e, v in gaps.items()},
                median_gap_pct={e: base.pct(median(v)) if v else None for e, v in gaps.items()})


def frozen():
    raw = (PUBLIC/MANIFEST).read_bytes()
    spec = protocol(decode(raw)['models'])
    require(digest(raw) == FROZEN and raw == prior.formatted(spec), 'Changed external protocol')
    return spec


def inputs(cache):
    pairs = list(generate(cache))
    require([m for m, _ in pairs] == frozen()['models'], 'Conversion changed')
    return {m['name']: raw for m, raw in pairs}


def attempt(engine, binary, raw):
    if engine == 'highs':
        return prior.attempt(engine, binary, raw)
    with TemporaryDirectory() as td:
        model = Path(td).resolve()/'input.mps'
        model.write_bytes(raw)
        cert = model.with_suffix('.json')
        start = monotonic()
        try:
            proc = subprocess.run([binary, 'solve', model, *OPTIONS[engine], '--json', '--output', cert],
                                  capture_output=True, cwd=model.parent, timeout=10)
        except subprocess.TimeoutExpired:
            proc = None
        elapsed = monotonic()-start
        upper = lower = proof = None
        if proc is None or elapsed > 10:
            state = 'wall_limit'
        elif not proc.stdout and proc.returncode == 1:
            state = 'rejected'
        else:
            data = decode(proc.stdout)
            proof = data['bundle']
            if proof:
                require(proc.returncode == 0 and data['verification']['accepted']
                        and decode(cert.read_bytes()) == proof, 'Inconsistent export')
                replay = decode(subprocess.check_output(
                    [binary, 'verify', cert, '--model', model, '--json'], cwd=model.parent, timeout=60))
                state = replay['claim']
                require(replay['accepted'] and state == data['verification']['claim']
                        and all(replay[k] == data['result'][k] for k in
                                ('objective', 'global_bound', 'absolute_gap', 'solution', 'columns')),
                        'Inconsistent verification')
                upper, lower = replay['objective'], replay['global_bound']
            else:
                require(proc.returncode == 1 and not data['verification']['accepted'], 'Invalid empty result')
                state = 'no_claim'
        require(model.read_bytes() == raw, 'Input changed')
        result = dict(status=state, elapsed_s=elapsed, objective=upper, bound=lower,
                      reason='rejected' if state == 'rejected' else None)
        return dict(engine=engine, result=result, proof=proof)


def collect(engine, binary, cache):
    spec = frozen()
    if engine == 'highs':
        base.peers.installed('highs')
    else:
        require(binary and digest(binary.read_bytes()) == BINARIES[engine], 'Wrong CLI')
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
                row = dict(task, **attempt(engine, binary, data))
                stream.write(encode(row)+b'\n')
                stream.flush()

    old = base.peers.RESERVE
    try:
        base.peers.RESERVE = base.RESERVE
        with ThreadPoolExecutor(max_workers=base.QUEUES) as pool:
            list(pool.map(queue, range(base.QUEUES)))
    finally:
        base.peers.RESERVE = old
    if engine != 'highs':
        require(digest(binary.read_bytes()) == BINARIES[engine], 'Changed CLI')
    print(engine, len(order), 'cold runs')


# FROZEN PROTOCOL
FROZEN = 'fc10237bbfb0410f813af6ad2c6b4c49094239584955f171fb1779c3ad488eed'
CANDIDATE = 'fdc6bb500692dabfa04eaf9bd099b7e98eb27c98a9250f15a3fa7e5b98b05050'
ARCHIVE = '2da48ec62457d36fd775e22656f9e7dfdb60c0bfc870bf4de14838e60b59ed45'
BINARIES = dict(v43=BASELINE, v53=CANDIDATE, highs=None)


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


def summarize(rows):
    # Keep the v42 fixed-coverage comparison against HiGHS.
    result = prior.summarize([prior.translate(r, ENGINES, prior.ENGINES) for r in rows])
    result['shared_vs_highs'] = prior.translate(result['shared_vs_highs'], prior.ENGINES, ENGINES)
    result = prior.translate(result, prior.ENGINES, ENGINES)
    # A ratio of two panel medians can hide how often the candidate is slower.
    result['paired_timing'] = {}
    for peer in ('v43', 'highs'):
        ratios = [r['v53']['median_ms']/r[peer]['median_ms'] for r in rows]
        result['paired_timing'][peer] = dict(faster=sum(x < 1 for x in ratios),
                                             slower=sum(x > 1 for x in ratios),
                                             tied=sum(x == 1 for x in ratios),
                                             median_ratio=round(median(ratios), 6))
    for engine in ENGINES:
        entries = [r[engine] for r in rows]
        gaps = [prior.gap(r) for r in entries if r['point'] and r['bounded']]
        opt = [r[engine] for r in rows if r['reference_kind'] != 'feasible']
        result[engine].update(
            mean_gap_pct=base.pct(mean(gaps)) if gaps else None,
            worst_gap_pct=base.pct(max(gaps)) if gaps else None,
            matches_reference=sum(r['matches_reference'] for r in entries),
            optimum_references=len(opt), matches_published_optimum=sum(r['matches_reference'] for r in opt),
            missing_points=[r['name'] for r in rows if not r[engine]['point']],
            missing_bounds=[r['name'] for r in rows if not r[engine]['bounded']])
    return result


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
    # Provide context for the frozen group requirement without weakening it.
    open_rows = [r for r in rows if not r['v43']['optimal']]
    summary = dict(summarize(rows), **acceptance(rows), version='v53', proofs=proofs, runs=runs,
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
    print('Verified 150 trials on 25 public v53 models.')


if __name__ == '__main__':
    main()
