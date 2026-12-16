"""OR-Library public MILPs for v43. Source data remains in a private cache.

    python3 -S -m tools.benchmarks.external43 --download
    python3 -m tools.benchmarks.external43 --crosscheck
    python3 -S -m tools.benchmarks.external43 --replay

Collection uses OA_MPS_PYTHON and the v42 numerical environment.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from fractions import Fraction as F
import gzip
import json
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from . import fresh39, transfer42 as prior
from .peers import ROOT, digest, encode, decode, require

base = prior.base
PUBLIC = ROOT/'docs/rsi-v43'
CACHE = ROOT/'artifacts/v43/external'
ENGINES = ('v42', 'v43', 'highs')
MANIFEST, JOURNAL = 'external-protocol.json', 'external-trials.jsonl.gz'
SUMMARY, RESULTS = 'external.json', 'external.csv'
URL = 'https://people.brunel.ac.uk/~mastjjb/jeb/orlib/'
SOURCES = {
    'cap41': '31fa9f6ad3c684c66392f0ad5dfa3dcd0262a404ea02a79238f9a1200071358e',
    'cap42': 'fa065519070061e3eb897b5b91e22e053cc6a15e76297906294a56d90cfba27e',
    'cap43': 'a19afbd39576615f9ecc69f1a4667c80ddb77878c09a656db9500e39763a8e46',
    'cap44': 'd0ee030dbdc08e3d5f57cfc3337c546d85635b4ea9e14507bab91590696c3279',
    'capopt': '62a1ebca1a102f3fe5a43ebef3262a5350534c7dcd4d0e60578cc5016f3193ca',
    'gap1': '3395ba9f775d5a608ad107e946021a89688bc0d62b5a5c07585744ea98b1d706',
    'mknap1': '727c5f90b6acafa0896ce4b5b5559e2995303b735ee083a07e9b724738fac283',
}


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


def convert(group, text, references=()):
    """Unscaled decimal coefficients. All variables lie in [0,1]."""
    tokens = iter(text.split())

    def numbers(n):
        return [Decimal(next(tokens)) for _ in range(n)]

    count = 1 if group == 'cap' else int(next(tokens))
    for k in range(count):
        a, b = int(next(tokens)), int(next(tokens))
        if group == 'cap':
            # x_ij is the fraction of customer j's demand met at warehouse i.
            sites = [numbers(2) for _ in range(a)]
            demand = [numbers(a+1) for _ in range(b)]
            cost = [fixed for _, fixed in sites] + [c for _, *fees in demand for c in fees]
            rows = [('E', [(a+j*a+i, 1) for i in range(a)], 1) for j in range(b)]
            for i, (capacity, _) in enumerate(sites):
                rows.append(('L', [(i, -capacity)]+[(a+j*a+i, d[0]) for j, d in enumerate(demand)], 0))
            yield cost, a, rows, references[k]
        elif group == 'gap':
            cost = [-x for x in numbers(a*b)]
            usage = [numbers(b) for _ in range(a)]
            rows = [('E', [(i*b+j, 1) for i in range(a)], 1) for j in range(b)]
            for i, cap in enumerate(numbers(a)):
                rows.append(('L', [(i*b+j, x) for j, x in enumerate(usage[i]) if x], cap))
            yield cost, a*b, rows, -references[k]
        else:
            require(group == 'mknap', 'Unknown group')
            ref = Decimal(next(tokens))
            cost = [-x for x in numbers(a)]
            matrix = [numbers(a) for _ in range(b)]
            rows = [('L', [(j, x) for j, x in enumerate(row) if x], cap)
                    for row, cap in zip(matrix, numbers(b), strict=True)]
            yield cost, a, rows, -ref
    require(next(tokens, None) is None, 'Unconsumed input')


def write_mps(cost, integers, rows):
    cols = [[('COST', c)] for c in cost]
    lines = ['NAME          INPUT', 'ROWS', ' N  COST']
    for i, (sense, terms, _) in enumerate(rows):
        lines.append(f' {sense}  R{i}')
        for j, a in terms:
            cols[j].append((f'R{i}', a))
    lines.extend(['COLUMNS', "    M0        'MARKER'                 'INTORG'"])
    for j, col in enumerate(cols):
        if j == integers:
            lines.append("    M1        'MARKER'                 'INTEND'")
        for name, value in col:
            number = format(Decimal(value).normalize(), 'f')
            require(len(number) <= 12, 'MPS field overflow')
            lines.append(f'    {("X"+str(j)):<10}{name:<10}{number:>12}')
    if integers == len(cols):
        lines.append("    M1        'MARKER'                 'INTEND'")
    lines.append('RHS')
    for i, (_, _, rhs) in enumerate(rows):
        lines.append(f'    RHS1      {("R"+str(i)):<10}{rhs:>12}')
    lines.append('BOUNDS')
    for j in range(len(cols)):
        lines.append(f' UP LIMIT     {("X"+str(j)):<10}{1:>12}')
    return ('\n'.join(lines+['ENDATA', ''])).encode('ascii')


def generate(cache):
    caps = dict(row.split() for row in source(cache, 'capopt').splitlines()[1:5])
    for file in SOURCES:
        if file == 'capopt':
            continue
        group = file.rstrip('0123456789')
        refs = [caps[file]] if group == 'cap' else [336, 327, 339, 341, 326]
        for k, (cost, n, rows, ref) in enumerate(convert(group, source(cache, file), refs), 1):
            name = file if group == 'cap' else f'{file}-{k}'
            raw = write_mps(cost, n, rows)
            yield dict(name=name, group=group, family='mip', sha256=digest(raw),
                       variables=len(cost), constraints=len(rows), continuous=len(cost)-n,
                       nonzeros=sum(len(terms) for _, terms, _ in rows), reference=str(ref)), raw


def protocol(models):
    prior_spec = prior.frozen()
    require(len({m['sha256'] for m in models}) == len(models) == 16, 'Wrong panel size')
    return dict(version='v43', models=models, baseline_sha256=prior.CANDIDATE,
                source='J. E. Beasley, OR-Library, Brunel University. Download separately.',
                source_urls={k: URL+'files/'+k+'.txt' for k in SOURCES}, source_sha256=SOURCES,
                formats={k: URL+k+'info.html' for k in ('cap', 'gap', 'mknap')},
                selection='First complete listed group of capacitated warehouses (set IV), '
                          'generalised assignments (file 1) and multidimensional knapsacks (file 1). '
                          'All models retained. No prior use found in repository. No tuning.',
                conversion='CAP uses binary openings, fractional customer allocations summing to one and '
                           'capacity times opening. GAP assigns each job to one agent subject to budgets. '
                           'GAP and MKNAP maximize, negated for minimization. Source decimals unchanged. '
                           'Published values from capopt, gapinfo and mknap1 only used after timing.',
                engines=ENGINES, cli_options={'v42': [], 'v43': ['--tree']},
                acceptance='Retain every v42 success per metric (plan, bound, gap at most 1%, optimum). '
                           'Improve weakest bounds on more models than regress and in at least two groups. '
                           'Require strictly lower median certified gap on the same models with stable plans '
                           'and bounds in both versions. No shared worst cost may rise by over 1%. '
                           'All CLI claims must replay. Cross-engine endpoint contradictions block acceptance. '
                           'Allow 1e-6 times max(1,abs(cost)) only for numerical comparisons. '
                           'Keep all failures. A reference conflict also blocks promotion.',
                scoring=prior_spec['scoring'].split(' The construction')[0],
                schedule_sha256=digest(encode(list(base.schedule(models)))),
                implementation_sha256=digest(Path(__file__).read_bytes().split(b'\n# FROZEN PROTOCOL\n')[0]),
                prior_protocol_sha256=prior.FROZEN,
                **{k: prior_spec[k] for k in ('wall_seconds', 'worker_reserve', 'repeats', 'queues',
                                               'threads', 'highs', 'peer_tolerance', 'inputs')})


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
    if engine != 'v43':
        return prior.attempt(engine, binary, raw)
    with TemporaryDirectory() as td:
        model = Path(td).resolve()/'input.mps'
        model.write_bytes(raw)
        cert = model.with_suffix('.json')
        start = monotonic()
        try:
            proc = subprocess.run([binary, 'solve', model, '--tree', '--json', '--output', cert],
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
    order = list(base.schedule(spec['models']))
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
FROZEN = '6b94b163187eadd025a0f9da5d531449d46f82996833ba2317e976aee48cb57d'
CANDIDATE = 'cfc1940abc4799b081d7cc1f2071b3ce2d007650dc465f97305469223309da78'
BINARIES = dict(v42=prior.CANDIDATE, v43=CANDIDATE, highs=None)


def archive(cache):
    order = list(base.schedule(frozen()['models']))
    runs, lines = {}, []
    for engine in ENGINES:
        folder = cache/engine
        runs[engine] = decode((folder/'run.json').read_bytes())
        streams = [(folder/f'q{i}.jsonl').read_bytes().splitlines() for i in range(base.QUEUES)]
        require(all(len(s)*base.QUEUES == len(order) for s in streams), 'Incomplete queue')
        lines.extend(streams[t['queue']][i//base.QUEUES] for i, t in enumerate(order))
    return gzip.compress(b'\n'.join([encode(runs), *lines])+b'\n', mtime=0)


def shape(proof):
    """Count nodes in the exported proof only, including its root."""
    cuts = proof and proof['evidence'].get('cuts')
    if not cuts or cuts.get('kind') != 'branch_cut':
        return 0, 0, 0

    def visit(node, depth):
        if 'split' not in node:
            return 1, depth
        _, _, left, right = node['split']
        n, d = visit(left, depth+1)
        m, e = visit(right, depth+1)
        return 1+n+m, max(d, e)

    return *visit(cuts['root'], 0), len(cuts['rows'])


def audit(blob, cache=None):
    panel = frozen()['models']
    order = list(base.schedule(panel))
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
    samples, trees, claims = defaultdict(list), defaultdict(list), {}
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
        if engine == 'v43':
            trees[name].append(shape(proof))
    return panel, samples, runs, len(claims), trees


def score(models, samples):
    """Compare each repeated endpoint with its source reference and every other run."""
    rows = []
    for model in models:
        row = model.copy()
        ref = F(row['reference'])
        points, bounds = [(ref, False)], [(ref, False)]
        for engine in ENGINES:
            runs = samples[model['name'], engine]
            for run in runs:
                for key, values in (('objective', points), ('bound', bounds)):
                    if run[key] is not None:
                        values.append((F(str(run[key])), engine == 'highs'))
            row[engine] = base.assess(runs)
        row['conflict'] = any(lower > upper + (max(1, abs(upper))*F(1, 10**6) if peer or num else 0)
                              for upper, num in points for lower, peer in bounds)
        for rival in ('v42', 'highs'):
            candidate, peer = row['v43'], row[rival]
            row[rival+'_cost'] = base.pair(candidate['upper'], peer['upper'], rival == 'highs')
            delta = (base.relative(candidate['upper'], peer['upper'])
                     if candidate['point'] and peer['point'] else None)
            row[rival+'_delta_pct'] = base.pct(delta)
            row[rival+'_bound'] = base.pair(*(-r['lower'] if r['bounded'] else None
                                                for r in (candidate, peer)), rival == 'highs')
        rows.append(row)
    return rows


def acceptance(rows):
    # Reuse v42's paired gate with the new baseline and challenger.
    translated = [prior.translate(r, ENGINES, prior.ENGINES) for r in rows]
    result = prior.acceptance(translated)
    result['median_gap_pct'] = prior.translate(result['median_gap_pct'], prior.ENGINES, ENGINES)
    result['conflicts'] = [r['name'] for r in rows if r['conflict']]
    result['accepted'] = result['accepted'] and not result['conflicts']
    return result


def summarize(rows):
    result = prior.summarize([prior.translate(r, ENGINES, prior.ENGINES) for r in rows])
    result['shared_vs_highs'] = prior.translate(result['shared_vs_highs'], prior.ENGINES, ENGINES)
    result = prior.translate(result, prior.ENGINES, ENGINES)
    for engine in ENGINES:
        result[engine]['matches_reference'] = sum(
            base.pair(r[engine]['upper'], F(r['reference']), engine == 'highs') == 'tie' for r in rows)
    return result


def report(blob, cache=None):
    panel, samples, runs, proofs, trees = audit(blob, cache)
    rows = score(panel, samples)
    table = []
    for row in rows:
        flat = {k: v for k, v in row.items() if k not in ENGINES}
        for engine in ENGINES:
            flat.update({engine+'_'+k: int(v) if isinstance(v, bool) else v for k, v in row[engine].items()})
        for key, seq in zip(('nodes', 'depth', 'cuts'), zip(*trees[row['name']]), strict=True):
            flat['v43_proof_'+key] = '|'.join(map(str, seq))
        table.append(flat)
    raw = fresh39.csv_bytes(table)
    summary = dict(summarize(rows), **acceptance(rows), version='v43', proofs=proofs, runs=runs,
                   tree_trials=sum(n > 0 for shapes in trees.values() for n, _, _ in shapes),
                   multi_level_trials=sum(d >= 2 for shapes in trees.values() for _, d, _ in shapes),
                   max_proof_nodes=max(n for shapes in trees.values() for n, _, _ in shapes),
                   max_proof_depth=max(d for shapes in trees.values() for _, d, _ in shapes),
                   by_group={g: summarize([r for r in rows if r['group'] == g])
                             for g in {r['group'] for r in rows}},
                   sha256={MANIFEST: FROZEN, JOURNAL: digest(blob), RESULTS: digest(raw)},
                   note='Each model needs both runs. Worst cost and weakest bound. CLI claims replay '
                        'exactly. HiGHS reports numerical values. Timings from separate sessions are '
                        'descriptive. Exported tree sizes exclude explored nodes absent from the proof.')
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
        for name, raw in report((PUBLIC/JOURNAL).read_bytes(), cache if args.replay else None).items():
            require((PUBLIC/name).read_bytes() == raw, 'Changed '+name)
    print('Verified 96 trials on 16 public v43 models.')


if __name__ == '__main__':
    main()
