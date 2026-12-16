"""Rebuild the preselected, synthetic v40 application panel. No public MPS downloads.

    python3 -S -m tools.benchmarks.transfer40 --check
    python3 -S -m tools.benchmarks.transfer40 --replay
    python3 -S -m tools.benchmarks.transfer40 --export NEW_DIR
    python3 -S -m tools.benchmarks.transfer40 --collect v39 --binary FILE --cache NEW_DIR
    python3 -S -m tools.benchmarks.transfer40 --collect highs --cache NEW_DIR

Only collection launches optimizers. CLI collection needs OA_MPS_PYTHON set.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
from fractions import Fraction
import gzip
import io
import json
import os
from pathlib import Path
import platform
from statistics import median
import sys
from tempfile import TemporaryDirectory

if __package__:
    from . import gap_audit, gap_cli, gap_copt, gap_witnesses, peers
else:
    import gap_audit
    import gap_cli
    import gap_copt
    import gap_witnesses
    import peers

digest, encode, decode, require = peers.digest, peers.encode, peers.decode, peers.require
PUBLIC = peers.ROOT / 'docs/rsi-v40'
CACHE = peers.ROOT / 'artifacts/v40/transfer'
ENGINES = ('v39', 'v40', 'highs')
REPEATS, QUEUES, RESERVE = 2, 2, 1.3
BASELINE = 'dd7053d6fdd527d5e43905a16d24ed0c5246be4eba9b883c5656f895bd22c20c'
MANIFEST = 'transfer-protocol.json'
JOURNAL = 'transfer-trials.jsonl.gz'
SUMMARY = 'transfer.json'
RESULTS = 'transfer.csv'


class Draw:
    """Portable, deterministic integer draws. The counter starts at zero per model."""
    def __init__(self, seed):
        self.seed = seed
        self.i = 0

    def __call__(self, n):
        self.i += 1
        return int(digest(encode([self.seed, self.i])), 16) % n

    def shuffle(self, seq):
        out = list(seq)
        for j in range(len(out)-1, 0, -1):
            k = self(j+1)
            out[j], out[k] = out[k], out[j]
        return out


class Model:
    """Sparse cost minimization with an independently checked construction witness."""
    def __init__(self, seed):
        self.draw = Draw(seed)
        self.variables = []
        self.rows = []

    def var(self, cost, witness, upper=1, integral=True):
        require(0 <= witness <= upper and type(witness) is int, 'Bad construction variable')
        self.variables.append((cost, witness, upper, integral))
        return len(self.variables)-1

    def row(self, kind, terms, rhs):
        terms = list(terms)
        if not terms:
            require(rhs == 0 or (kind == 'L' and rhs > 0), 'Invalid empty row')
            return
        require(len(dict(terms)) == len(terms) and all(a for _, a in terms), 'Bad row terms')
        value = sum(a*self.variables[j][1] for j, a in terms)
        require((value == rhs if kind == 'E' else value <= rhs), 'Invalid construction point')
        self.rows.append((kind, terms, rhs))

    def mps(self):
        # Randomize column and row IDs. Costs and constraints are the only model data
        # transmitted. Neither the construction witness nor its cost is exported.
        columns = self.draw.shuffle(range(len(self.variables)))
        rows = self.draw.shuffle(self.rows)
        lines = ['NAME          INPUT', 'ROWS', ' N  COST']
        entries = defaultdict(list)
        for i, (kind, terms, _) in enumerate(rows):
            lines.append(f' {kind}  R{i}')
            for j, a in terms:
                entries[j].append((f'R{i}', a))
        lines.append('COLUMNS')
        bounds = ['BOUNDS']
        self.witness = []
        for index, integral in enumerate((True, False)):
            marker = 'INTORG' if integral else 'INTEND'
            lines.append(f"    M{index}        'MARKER'                 '{marker}'")
            for k, j in enumerate(columns):
                cost, x, hi, integer = self.variables[j]
                if integer != integral:
                    continue
                self.witness.append(str(x))
                name = f'X{k}'
                for row, a in [('COST', cost)] + entries[j]:
                    lines.append(f'    {name:<10}{row:<10}{a:>12}')
                bounds.append(f' UP LIMIT     {name:<10}{hi:>12}')
        lines.append('RHS')
        for i, (_, _, rhs) in enumerate(rows):
            lines.append(f'    RHS1      {("R"+str(i)):<10}{rhs:>12}')
        return ('\n'.join(lines + bounds + ['ENDATA', ''])).encode('ascii')


def roster(m, k):
    """Staff three shifts daily, each with a lead and a substitutable support team."""
    draw = m.draw
    size = (2, 2, 3, 3, 4)[k]
    people = range(5*size)
    qualified = {i for i in people if i % size == 0 or draw(5) == 0}
    premium = [draw(8) for _ in people]
    daily, by_shift = defaultdict(list), defaultdict(list)
    for day in range(7):
        for shift in range(3):
            first = ((day*3 + shift) % 5)*size
            for role, demand in enumerate((1, size-1)):
                team = []
                for person in people:
                    if role == 0 and person not in qualified:
                        continue
                    chosen = (person == first if role == 0 else first < person < first + size)
                    if not chosen and draw(100) < 12 + 3*k:
                        continue
                    rate = 15 + premium[person] + draw(17) + 8*shift
                    var = m.var(rate, int(chosen))
                    daily[person, day].append((var, 1))
                    by_shift[person, day, shift].append((var, 1))
                    team.append((var, 1))
                m.row('E', team, demand)
    for i in people:
        for d in range(7):
            m.row('L', daily[i, d], 1)
            if d:
                m.row('L', by_shift[i, d-1, 2] + by_shift[i, d, 0], 1)
        m.row('L', [term for d in range(7) for term in daily[i, d]], 5)


def factory(m, k):
    """Single-source orders with line activation, heterogeneous speeds and paid overtime."""
    draw = m.draw
    plants = range(5+k)
    orders = range(25+9*k)
    owner = draw.shuffle([j % len(plants) for j in orders])
    loads = defaultdict(list)
    for j in orders:
        units = 4 + draw(21)
        choices = []
        for i in plants:
            if owner[j] != i and draw(8) == 0:
                continue
            cost = units*(2+draw(8)) + draw(30)
            col = m.var(cost, int(owner[j] == i))
            loads[i].append((col, units*(2+draw(6))))
            choices.append((col, 1))
        m.row('E', choices, 1)
    for i in plants:
        load = sum(a*m.variables[j][1] for j, a in loads[i])
        regular = (load*(75+draw(23))) // 100
        excess = load-regular
        maximum = excess + 10 + draw(40)
        active = m.var(150 + draw(450), 1)
        extra = m.var(3 + draw(6), excess, maximum, False)
        m.row('L', loads[i] + [(active, -regular), (extra, -1)], 0)
        m.row('L', [(extra, 1), (active, -maximum)], 0)


def freight(m, k):
    """Pack incompatible parcels in heterogeneous containers with weight and volume limits."""
    draw = m.draw
    bins = range(7+2*k)
    items = range(4*len(bins))
    owner = draw.shuffle([j % len(bins) for j in items])
    weight = [3+draw(18) for _ in items]
    volume = [2+draw(28) for _ in items]
    x = {}
    for i in items:
        for j in bins:
            x[i, j] = m.var(1+draw(11), int(owner[i] == j))
        m.row('E', [(x[i, j], 1) for j in bins], 1)
    conflicts = [(a, b) for a in items for b in range(a) if owner[a] != owner[b] and draw(24) == 0]
    for j in bins:
        used = m.var(100+draw(60), 1)
        for sizes in (weight, volume):
            cap = sum(sizes[i] for i in items if owner[i] == j) + 3 + draw(14)
            m.row('L', [(x[i, j], sizes[i]) for i in items] + [(used, -cap)], 0)
        for a, b in conflicts:
            m.row('L', [(x[a, j], 1), (x[b, j], 1)], 1)


def blending(m, k):
    """Fill batches with indivisible ingredient packs, shared stock, and continuous water."""
    draw = m.draw
    ingredients, batches = range(21+3*k), range(4+k)
    mass = [2+draw(8) for _ in ingredients]
    potency = [1+draw(4) for _ in ingredients]
    prices = [4+draw(10) for _ in ingredients]
    stock = defaultdict(list)
    for batch in batches:
        weight, nutrient = 0, 0
        mix, assay = [], []
        for i in ingredients:
            quantity = 1+draw(4) if draw(4) == 0 else 0
            packs = m.var(prices[i] + draw(6), quantity, 6)
            mix.append((packs, mass[i]))
            assay.append((packs, mass[i]*potency[i]))
            stock[i].append((packs, 1))
            weight += quantity*mass[i]
            nutrient += quantity*mass[i]*potency[i]
        water = 5+draw(20)
        mix.append((m.var(1, water, water+15, False), 1))
        m.row('E', mix, weight+water)
        m.row('E', assay, nutrient)
    for i in ingredients:
        used = sum(m.variables[j][1] for j, _ in stock[i])
        setup = m.var(12+draw(50), int(used > 0))
        m.row('L', stock[i] + [(setup, -(used+1+draw(5)))], 0)


def generate():
    for family in (roster, factory, freight, blending):
        for k in range(5):
            seed = f'20261216-v40-{family.__name__}-{k}'
            m = Model(seed)
            family(m, k)
            raw = m.mps()
            meta = dict(family='mip', group=family.__name__, name=f'{family.__name__}-{k}', seed=seed,
                        variables=len(m.variables), constraints=len(m.rows),
                        continuous=sum(not v[3] for v in m.variables),
                        constructed_cost=sum(c*x for c, x, _, _ in m.variables), sha256=digest(raw))
            yield meta, raw, m.witness


def schedule(panel):
    for repeat in range(REPEATS):
        keys = sorted(panel, key=lambda m: digest(encode([m['sha256'], repeat])))
        for i, model in enumerate(keys):
            yield dict(name=model['name'], sha256=model['sha256'], repeat=repeat, queue=i % QUEUES)


def protocol():
    panel = [m for m, _, _ in generate()]
    require(len({m['sha256'] for m in panel}) == len(panel) == 20, 'Duplicate or missing input')
    return dict(version='v40', purpose='Independent synthetic transfer test. No tuning or exclusions.',
                models=panel, wall_seconds=10, worker_reserve=RESERVE, repeats=REPEATS,
                queues=QUEUES, threads=1, engines=ENGINES, baseline_sha256=BASELINE,
                highs='1.10.0', peer_tolerance='1e-6 primal and MIP feasibility. Zero relative and absolute MIP gap.',
                inputs='Cold process. Input bytes only, no warm start. Includes startup, solve, export, shutdown. '
                       'CLI uses a second verify process outside timing. A late response scores no endpoints.',
                scoring='Require both runs. Count feasible models. Compare worst shared costs. '
                        'For CLI pairs ties are exact. For numerical HiGHS use 1e-6 * max(1, abs(peer cost)). '
                        'Report bounds, optimal conclusions and median wall times separately. '
                        'No attempt to infer a reference optimum from the planted feasible solution.',
                schedule_sha256=digest(encode(list(schedule(panel)))),
                generator_sha256=digest(Path(__file__).read_bytes().split(b'\n# END OF FROZEN GENERATOR\n')[0]),
                sources={p: digest((peers.ROOT/p).read_bytes())
                         for p in (*peers.SOURCES, 'tools/benchmarks/gap_cli.py')})

# END OF FROZEN GENERATOR

FROZEN = '26ab5c71cf9ee89c05384f9e1ff23f45331bf5e0f6b1d42e19b45898ddb3e84c'


def frozen():
    spec = protocol()
    raw = (PUBLIC / MANIFEST).read_bytes()
    require(digest(raw) == FROZEN and raw == (json.dumps(spec, indent=2, sort_keys=True)+'\n').encode(),
            'Changed transfer protocol, model generator or collector dependency')
    return spec


def collect(engine, binary, cache):
    spec = frozen()
    if engine == 'highs':
        peers.installed('highs')
        binary_hash = None
    else:
        require(binary is not None, 'Provide --binary')
        binary = binary.resolve()
        binary_hash = digest(binary.read_bytes())
        if engine == 'v39':
            require(binary_hash == BASELINE, 'Changed v39 baseline')
    folder = cache / engine
    folder.mkdir(parents=True)
    order = list(schedule(spec['models']))
    inputs = {m['name']: raw for m, raw, _ in generate()}
    info = dict(engine=engine, binary_sha256=binary_hash, machine=platform.machine(), system=platform.system(),
                python=platform.python_version(), protocol_sha256=FROZEN,
                collector_sha256=digest(Path(__file__).read_bytes().split(b'\n# END OF COLLECTOR\n')[0]))
    (folder/'run.json').write_bytes(encode(info))

    def run_queue(queue):
        with (folder/f'q{queue}.jsonl').open('xb') as stream:
            for task in order[queue::QUEUES]:
                raw = inputs[task['name']]
                require(digest(raw) == task['sha256'] and task['queue'] == queue, 'Input or queue changed')
                with TemporaryDirectory() as td:
                    scratch = Path(td).resolve()
                    model = scratch/'input.mps'
                    model.write_bytes(raw)
                    proof = None
                    if engine == 'highs':
                        result = peers.attempt('highs', model, scratch)
                    else:
                        state, elapsed, proof, endpoints = gap_cli.attempt(binary, model, scratch/'proof.json')
                        upper, lower = endpoints if proof else (None, None)
                        result = dict(status=state, elapsed_s=elapsed, objective=upper, bound=lower,
                                      reason='rejected' if state == 'rejected' else None)
                    require(model.read_bytes() == raw, 'Model was modified during collection')
                stream.write(encode(dict(task, engine=engine, result=result, proof=proof)) + b'\n')
                stream.flush()

    old_reserve = peers.RESERVE
    try:
        peers.RESERVE = RESERVE
        with ThreadPoolExecutor(max_workers=QUEUES) as pool:
            list(pool.map(run_queue, range(QUEUES)))
    finally:
        peers.RESERVE = old_reserve
    if binary_hash:
        require(digest(binary.read_bytes()) == binary_hash, 'Binary changed during collection')
    print(f'{engine}: {len(order)} trials complete')

# END OF COLLECTOR


def read_trials(cache):
    spec = frozen()
    tasks = list(schedule(spec['models']))
    rows, runs = [], {}
    for engine in ENGINES:
        folder = cache/engine
        runs[engine] = decode((folder/'run.json').read_bytes())
        streams = [(folder/f'q{q}.jsonl').read_bytes().splitlines() for q in range(QUEUES)]
        require(sum(map(len, streams)) == len(tasks), 'Incomplete queues')
        for index, task in enumerate(tasks):
            rows.append(decode(streams[task['queue']][index//QUEUES]))
    return dict(runs=runs, protocol_sha256=FROZEN), rows


def archive(cache):
    meta, rows = read_trials(cache)
    raw = b''.join(encode(record) + b'\n' for record in [meta] + rows)
    return gzip.compress(raw, mtime=0)


def normalized(model, row):
    """Never count a late endpoint. A full raw record stays in the journal."""
    result, proof = row['result'], row['proof']
    if row['engine'] == 'highs':
        require(proof is None and set(result) <= set(gap_copt.FIELDS), 'Unexpected HiGHS fields')
        if result['elapsed_s'] > 10:
            result = dict(status='wall_limit', elapsed_s=result['elapsed_s'])
        result = {k: result.get(k) for k in gap_copt.FIELDS}
        gap_audit.check_result(model, 'highs', result, {})
    elif result['status'] == 'rejected':
        require(proof is None and result == dict(status='rejected', reason='rejected',
                elapsed_s=result['elapsed_s'], objective=None, bound=None)
                and 0 < result['elapsed_s'] <= 10, 'Bad rejection')
    else:
        gap_witnesses.validate(model, result, proof)
        if proof is not None:
            require(set(proof) == {'format', 'sha256', 'evidence'}
                    and proof['format'] == 'oa-mps-1' and proof['sha256'] == model['sha256'],
                    'Wrong proof or model')
    require(result['status'] not in ('infeasible', 'exact_infeasible', 'unbounded'),
            'Contradiction with the bounded construction')
    return result


def replay(raw, proof, claim, upper, lower):
    from advance import check
    report = check.replay(raw, proof)
    require(report['accepted'] and (report['claim'], report['objective'], report['global_bound'])
            == (claim, upper, lower), 'Exact proof mismatch')


def audit(blob, verify):
    spec = frozen()
    order = list(schedule(spec['models']))
    records = gzip.decompress(blob).splitlines(keepends=True)
    require(len(records) == 1 + len(order)*len(ENGINES), 'Missing transfer trials')
    meta = decode(records[0])
    require(records[0] == encode(dict(runs=meta['runs'], protocol_sha256=FROZEN)) + b'\n'
            and set(meta['runs']) == set(ENGINES), 'Transfer metadata mismatch')
    source = digest(Path(__file__).read_bytes().split(b'\n# END OF COLLECTOR\n')[0])
    machines = set()
    for engine in ENGINES:
        run = meta['runs'][engine]
        binary = run['binary_sha256']
        require(set(run) == {'engine', 'binary_sha256', 'machine', 'system', 'python',
                             'protocol_sha256', 'collector_sha256'}
                and run['engine'] == engine and run['protocol_sha256'] == FROZEN
                and run['collector_sha256'] == source, 'Changed transfer run')
        if engine == 'highs':
            require(binary is None, 'Unexpected CLI binary for HiGHS')
        elif engine == 'v39':
            require(binary == BASELINE, 'Baseline executable changed')
        else:
            require(type(binary) is str and len(binary) == 64 and bytes.fromhex(binary).hex() == binary
                    and binary != BASELINE, 'Invalid candidate digest')
        machines.add((run['machine'], run['system'], run['python']))
    require(len(machines) == 1, 'Machine metadata differs')
    panel = {m['name']: m for m in spec['models']}
    inputs = {}
    if verify:
        sys.path.insert(0, str(peers.ROOT/'tools/rsi'))
        for model, raw, point in generate():
            inputs[model['name']] = raw
            proof = dict(format='oa-mps-1', sha256=model['sha256'], evidence=dict(point=point, prices=None))
            replay(raw, proof, 'exact_feasible', str(model['constructed_cost']), None)
    claims = {}
    samples = defaultdict(list)
    for index, line in enumerate(records[1:]):
        trial = decode(line)
        engine, task = ENGINES[index//len(order)], order[index % len(order)]
        expected = dict(task, engine=engine, result=trial['result'], proof=trial['proof'])
        require(line == encode(expected) + b'\n', 'Wrong transfer order or payload')
        model = panel[task['name']]
        result = normalized(model, trial)
        samples[task['name'], engine].append(result)
        if trial['proof'] is not None:
            key = digest(encode(trial['proof']))
            claim = (result['status'], result['objective'], result['bound'])
            if verify and key not in claims:
                replay(inputs[model['name']], trial['proof'], *claim)
            require(claims.setdefault(key, claim) == claim, 'Conflicting claims for one proof')
    return spec['models'], samples, meta, len(claims)


def assess(runs):
    require(len(runs) == REPEATS, 'Missing transfer repeat')
    points = [Fraction(str(r['objective'])) for r in runs if r['objective'] is not None]
    bounds = [Fraction(str(r['bound'])) for r in runs if r['bound'] is not None]
    upper = max(points) if len(points) == REPEATS else None
    lower = min(bounds) if len(bounds) == REPEATS else None
    tight = (upper is not None and lower is not None
             and abs(upper-lower)*100 <= max(1, abs(upper)))
    return dict(status='|'.join(r['status'] for r in runs), points=len(points), point=upper is not None,
                upper=upper, lower=lower, bounded=lower is not None,
                optimal=all(r['status'] in ('optimal', 'exact_integer_optimal') for r in runs), tight=tight,
                wall_limits=sum(r['status'] == 'wall_limit' for r in runs),
                time_limits=sum(r['status'] == 'time_limit' for r in runs),
                median_ms=round(median(r['elapsed_s'] for r in runs)*1000, 3))


def pair(a, b, numerical):
    """Only compare objective values on models solved consistently by both engines."""
    if a is None or b is None:
        return 'neither' if a is b else 'peer_only' if a is None else 'oa_only'
    eps = max(1, abs(b))*Fraction(1, 10**6) if numerical else 0
    return 'tie' if abs(a-b) <= eps else 'win' if a < b else 'loss'


def score(models, samples):
    rows = []
    for model in models:
        row = model.copy()
        points, bounds = [(Fraction(model['constructed_cost']), False)], []
        for engine in ENGINES:
            runs = samples[model['name'], engine]
            for run in runs:
                for key, values in (('objective', points), ('bound', bounds)):
                    if run[key] is not None:
                        values.append((Fraction(str(run[key])), engine == 'highs'))
            row[engine] = assess(runs)
        for upper, numerical in points:
            for lower, peer in bounds:
                tolerance = max(1, abs(upper))*Fraction(1, 10**6) if numerical or peer else 0
                require(lower <= upper+tolerance, 'Bound contradicts a known feasible solution')
        for rival in ('v39', 'highs'):
            row[rival+'_cost'] = pair(row['v40']['upper'], row[rival]['upper'], rival == 'highs')
        rows.append(row)
    return rows


def summarize(rows):
    out = dict(models=len(rows), trials=len(rows)*len(ENGINES)*REPEATS)
    for engine in ENGINES:
        entries = [row[engine] for row in rows]
        counts = {key: sum(r[key] for r in entries) for key in
                  ('point', 'optimal', 'bounded', 'tight', 'wall_limits', 'time_limits')}
        out[engine] = dict(counts, median_ms=round(median(r['median_ms'] for r in entries), 3))
    for rival in ('v39', 'highs'):
        counts = Counter(row[rival+'_cost'] for row in rows)
        out[rival+'_cost'] = {k: counts[k] for k in ('win', 'tie', 'loss', 'oa_only', 'peer_only', 'neither')}
    return out


def report(blob, verify=False):
    models, samples, meta, proofs = audit(blob, verify)
    rows = score(models, samples)
    flat = []
    for row in rows:
        fields = {k: v for k, v in row.items() if k not in ENGINES}
        for engine in ENGINES:
            for key, value in row[engine].items():
                fields[engine+'_'+key] = int(value) if isinstance(value, bool) else value
        flat.append(fields)
    table = io.StringIO()
    writer = csv.DictWriter(table, fieldnames=list(flat[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(flat)
    raw = table.getvalue().encode()
    groups = sorted({m['group'] for m in models})
    summary = dict(summarize(rows), version='v40', proofs=proofs,
                   by_group={g: summarize([r for r in rows if r['group'] == g]) for g in groups},
                   sha256={MANIFEST: FROZEN, JOURNAL: digest(blob), RESULTS: digest(raw)},
                   runs=meta['runs'], note='Synthetic models with feasible constructions. No external optima. '
                   'Tight requires the worst objective and weakest lower bound within 1% of the former '
                   'using max(1, absolute objective). CLI endpoints are exact and HiGHS is numerical. '
                   'Median of model medians in milliseconds. Separate sessions and concurrent queues '
                   'make timings indicative only.')
    return {RESULTS: raw, SUMMARY: (json.dumps(summary, indent=2, sort_keys=True)+'\n').encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--collect', choices=ENGINES)
    mode.add_argument('--export', type=Path)
    for action in ('publish', 'check', 'replay'):
        mode.add_argument('--'+action, action='store_true')
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--output', type=Path, default=PUBLIC)
    args = parser.parse_args()
    if args.collect:
        collect(args.collect, args.binary, args.cache)
        return
    if args.export:
        frozen()
        args.export.mkdir(parents=True)
        for m, raw, _ in generate():
            (args.export/(m['name']+'.mps')).write_bytes(raw)
        return
    if args.publish:
        blob = archive(args.cache)
        outputs = dict(report(blob, verify=True), **{JOURNAL: blob})
        for name, raw in outputs.items():
            target = args.output/name
            require(not target.exists() or target.read_bytes() == raw, 'Refusing to replace '+name)
        args.output.mkdir(parents=True, exist_ok=True)
        for name, raw in outputs.items():
            (args.output/name).write_bytes(raw)
    else:
        for name, raw in report((args.output/JOURNAL).read_bytes(), args.replay).items():
            require((args.output/name).read_bytes() == raw, 'Changed transfer output '+name)
    print('Verified 120 transfer trials across 20 generated models.')


if __name__ == '__main__':
    main()
