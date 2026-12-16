"""Rebuild the preselected, synthetic v41 application panel. No public MPS downloads.

    python3 -S -m tools.benchmarks.transfer41 --check
    python3 -S -m tools.benchmarks.transfer41 --replay
    python3 -S -m tools.benchmarks.transfer41 --export NEW_DIR
    python3 -S -m tools.benchmarks.transfer41 --collect v40 --binary FILE --cache NEW_DIR
    python3 -S -m tools.benchmarks.transfer41 --collect highs --cache NEW_DIR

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
from pathlib import Path
import platform
from statistics import median
import sys
from tempfile import TemporaryDirectory

if __package__:
    from . import gap_cli, peers
    from .transfer40 import Model, schedule, normalized, replay, assess, pair
else:
    import gap_cli
    from transfer40 import Model, schedule, normalized, replay, assess, pair
    import peers

digest, encode, decode, require = peers.digest, peers.encode, peers.decode, peers.require
PUBLIC = peers.ROOT / 'docs/rsi-v41'
CACHE = peers.ROOT / 'artifacts/v41/transfer'
ENGINES = ('v40', 'v41', 'highs')
REPEATS, QUEUES, RESERVE = 2, 2, 1.3
BASELINE = '05a9e84bf41fd02ea57c6e0b31f8d04ab3c99e04579f4ee8dffa403acc57fb47'
MANIFEST = 'transfer-protocol.json'
JOURNAL = 'transfer-trials.jsonl.gz'
SUMMARY = 'transfer.json'
RESULTS = 'transfer.csv'


def dispatch(m, k):
    """Dispatch generators with on/off decisions, ramp limits, startup fees and reserve."""
    draw = m.draw
    n, periods = 4+k, 8+k
    reserve = [[] for _ in range(periods)]
    energy = [[] for _ in range(periods)]
    for _ in range(n):
        cap, minimum = 42+draw(43), 5+draw(9)
        fuel, idle, setup = 4+draw(14), 35+draw(110), 200+draw(400)
        ramp = 17+draw(8)
        for t in range(periods):
            level = cap//2 + draw(15)-7
            on = m.var(idle, 1)
            mw = m.var(fuel+draw(3), level, cap, False)
            startup = m.var(setup, int(t == 0))
            m.row('L', [(mw, 1), (on, -cap)], 0)
            m.row('L', [(on, minimum), (mw, -1)], 0)
            m.row('L', [(on, 1), (startup, -1)] + ([(prev_on, -1)] if t else []), 0)
            if t:
                m.row('L', [(mw, 1), (prev_mw, -1)], ramp)
                m.row('L', [(prev_mw, 1), (mw, -1)], ramp)
            reserve[t].append((on, -cap))
            energy[t].append((mw, 1))
            prev_on, prev_mw = on, mw
    for t in range(periods):
        demand = sum(m.variables[j][1] for j, _ in energy[t])
        m.row('E', energy[t], demand)
        m.row('L', reserve[t], -((demand*115+99)//100))


def backbone(m, k):
    """Activate a shared directed data network for two divisible traffic classes."""
    draw = m.draw
    n = 12+3*k
    # A directed ring supports both classes even if no express arc opens.
    # The construction routes six separately drawn requests for each class.
    ring = [(v, (v+1) % n) for v in range(n)]
    arcs = ring.copy()
    for u in range(n):
        destinations = draw.shuffle([v for v in range(n) if v not in (u, (u+1) % n)])
        arcs.extend((u, v) for v in destinations[:2])
    loads = Counter()
    for h in range(2):
        for _ in range(6+k):
            start = draw(n)
            units, hops = 4+draw(8), 2+draw(n//2)
            for i in range(hops):
                loads[h, (start+i) % n] += units
    balances = defaultdict(list)
    for u, v in arcs:
        used = [loads[h, u] if v == (u+1) % n else 0 for h in range(2)]
        limit = max(sum(used), 24+draw(24)) + draw(8)
        opened = m.var(60+draw(310), int(sum(used) > 0))
        capacity = [(opened, -limit)]
        for h in range(2):
            bw = m.var(1+draw(9), used[h], limit, False)
            capacity.append((bw, 1))
            balances[h, u].append((bw, 1))
            balances[h, v].append((bw, -1))
        m.row('L', capacity, 0)
    for h in range(2):
        for u in range(n):
            m.row('E', balances[h, u], loads[h, u]-loads[h, (u-1) % n])


def irrigation(m, k):
    """Select crops and allocate land under regional water budgets and minimum harvests."""
    draw = m.draw
    plots, crops = range(9+2*k), range(5+k)
    harvest, water = defaultdict(list), defaultdict(list)
    for i in plots:
        land, choices = [], []
        size = 18+draw(17)
        for c in crops:
            selected = int(c in (i % len(crops), (i+1) % len(crops)))
            acres = selected * (size//3+draw(3))
            plant = m.var(80+draw(320), selected)
            area = m.var(5+draw(18), acres, size, False)
            m.row('L', [(plant, 4), (area, -1)], 0)
            m.row('L', [(plant, -size), (area, 1)], 0)
            land.append((area, 1))
            choices.append((plant, 1))
            harvest[c].append((area, -(4+draw(13))))
            water[i % 3].append((area, 1+draw(6)))
        m.row('L', land, size)
        m.row('L', choices, 2)
    for terms in harvest.values():
        production = -sum(a*m.variables[j][1] for j, a in terms)
        m.row('L', terms, -(production*91//100))
    for terms in water.values():
        use = sum(a*m.variables[j][1] for j, a in terms)
        m.row('L', terms, use+draw(30))


def campaign(m, k):
    """Purchase media contracts and indivisible spots plus continuous audience boosts."""
    draw = m.draw
    audiences = range(7+2*k)
    reach, categories = defaultdict(list), defaultdict(list)
    for i in range(30+6*k):
        active = int(i % 3 == 0)
        limit = 4+draw(7)
        clips = active*(2+draw(limit-1))
        deal = m.var(90+draw(360), active)
        spots = m.var(20+draw(85), clips, limit)
        boost = m.var(3+draw(21), active*draw(2*clips+1), 3*limit, False)
        m.row('L', [(spots, 1), (deal, -limit)], 0)
        m.row('L', [(boost, 1), (spots, -3)], 0)
        categories[i//6].append((deal, 1))
        for a in audiences:
            if (i//3) % len(audiences) == a or draw(4) == 0:
                reach[a].extend([(spots, -(4+draw(15))), (boost, -(1+draw(6)))])
    for terms in reach.values():
        audience = -sum(a*m.variables[j][1] for j, a in terms)
        m.row('L', terms, -(audience*95//100))
    for terms in categories.values():
        m.row('L', terms, 3)


def generate():
    for family in (dispatch, backbone, irrigation, campaign):
        for k in range(5):
            seed = f'oa-v41-independent-{family.__name__}-{k}'
            m = Model(seed)
            family(m, k)
            raw = m.mps()
            meta = dict(family='mip', group=family.__name__, name=f'{family.__name__}-{k}', seed=seed,
                        variables=len(m.variables), constraints=len(m.rows),
                        continuous=sum(not v[3] for v in m.variables),
                        constructed_cost=sum(c*x for c, x, _, _ in m.variables), sha256=digest(raw))
            yield meta, raw, m.witness


def acceptance(rows):
    """Paired decision on the full held-out panel. Never compensate a lost plan with a new one."""
    costs = Counter(r['v40_cost'] for r in rows)
    gains = sorted({r['group'] for r in rows if r['v40_cost'] == 'win'})
    lost = {key: [r['name'] for r in rows if r['v40'][key] and not r['v41'][key]]
            for key in ('point', 'bounded', 'tight', 'optimal')}
    changes = {r['name']: relative(r['v41']['upper'], r['v40']['upper']) for r in rows
               if r['v40_cost'] in ('win', 'loss', 'tie')}
    bad = [name for name, value in changes.items() if value > 1]
    ok = (not any(lost.values()) and len(gains) >= 2 and costs['win'] > costs['loss']
          and bool(changes) and median(changes.values()) <= 0 and not bad)
    return dict(accepted=ok, improved_groups=gains, lost=lost, regressions_over_one_pct=bad)


def relative(x, y):
    return 100*(x-y)/max(1, abs(y))


def protocol():
    panel = [m for m, _, _ in generate()]
    require(len({m['sha256'] for m in panel}) == len(panel) == 20, 'Duplicate or missing input')
    return dict(version='v41', purpose='Independent synthetic transfer test. No tuning or exclusions.',
                models=panel, wall_seconds=10, worker_reserve=RESERVE, repeats=REPEATS,
                queues=QUEUES, threads=1, engines=ENGINES, baseline_sha256=BASELINE,
                highs='1.10.0', peer_tolerance='1e-6 primal and MIP feasibility. Zero relative and absolute MIP gap.',
                inputs='Cold process. Input bytes only, no warm start. Includes startup, solve, export, shutdown. '
                       'CLI uses a second verify process outside timing. A late response scores no endpoints.',
                scoring='Require both runs. Count feasible models. Compare worst shared costs. '
                        'For CLI pairs ties are exact. For numerical HiGHS use 1e-6 * max(1, abs(peer cost)). '
                        'Cost differences in percent are 100*(candidate-peer)/max(1, abs(peer)). '
                        'Compare weakest bounds separately. Tight combines worst cost and weakest lower bound '
                        'within 1% of the cost using max(1, abs(cost)). The construction supplies no optimum.',
                acceptance='Relative to v40, retain each model with a plan, bound, tight gap or optimum on both '
                           'runs for each respective metric. Improve worst costs on shared successes in at least '
                           'two families. Require more wins than losses, a nonpositive median paired percentage '
                           'difference and no cost increase above 1%. HiGHS scores are diagnostic only.',
                schedule_sha256=digest(encode(list(schedule(panel)))),
                generator_sha256=digest(Path(__file__).read_bytes().split(b'\n# END OF FROZEN GENERATOR\n')[0]),
                sources={p: digest((peers.ROOT/p).read_bytes())
                         for p in (*peers.SOURCES, 'tools/benchmarks/gap_cli.py', 'tools/benchmarks/transfer40.py')})

# END OF FROZEN GENERATOR

FROZEN = '3edcb26ba90ab89165315ccd91680335b8b38ff9a63609d23c6d3301f27f6dc8'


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
        if engine == 'v40':
            require(binary_hash == BASELINE, 'Changed v40 baseline')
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

CANDIDATE = '1d589f5e170c7b33a600517da177db95d368a0745cd0ec52d40fc4295a0903b9'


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
        elif engine == 'v40':
            require(binary == BASELINE, 'Baseline executable changed')
        else:
            require(type(binary) is str and len(binary) == 64 and bytes.fromhex(binary).hex() == binary
                    and binary == CANDIDATE and binary != BASELINE, 'Wrong candidate executable')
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
        for rival in ('v40', 'highs'):
            candidate, peer = row['v41'], row[rival]
            row[rival+'_cost'] = pair(candidate['upper'], peer['upper'], rival == 'highs')
            if candidate['point'] and peer['point']:
                delta = relative(candidate['upper'], peer['upper'])
            else:
                delta = None
            row[rival+'_delta_pct'] = pct(delta)
            row[rival+'_bound'] = pair(*(-r['lower'] if r['bounded'] else None
                                           for r in (candidate, peer)), rival == 'highs')
        rows.append(row)
    return rows


def pct(value):
    """Round only for display. Acceptance and wins use the original rational endpoints."""
    if value is None:
        return None
    return round(float(value), 6) or 0.0


def changes(rows, rival):
    values = sorted((relative(r['v41']['upper'], r[rival]['upper']), r['name'])
                    for r in rows if r['v41']['point'] and r[rival]['point'])
    if not values:
        return dict(shared=0, median_pct=None, best_pct=None, best_model=None,
                    worst_pct=None, worst_model=None)
    return dict(shared=len(values), median_pct=pct(median(x for x, _ in values)),
                best_pct=pct(values[0][0]), best_model=values[0][1],
                worst_pct=pct(values[-1][0]), worst_model=values[-1][1])


def summarize(rows):
    out = dict(models=len(rows), trials=len(rows)*len(ENGINES)*REPEATS)
    for engine in ENGINES:
        entries = [row[engine] for row in rows]
        counts = {key: sum(r[key] for r in entries) for key in
                  ('point', 'optimal', 'bounded', 'tight', 'wall_limits', 'time_limits')}
        out[engine] = dict(counts, median_ms=round(median(r['median_ms'] for r in entries), 3))
    for rival in ('v40', 'highs'):
        for field in ('_cost', '_bound'):
            counts = Counter(row[rival+field] for row in rows)
            out[rival+field] = {k: counts[k] for k in ('win', 'tie', 'loss', 'oa_only', 'peer_only', 'neither')}
        out[rival+'_delta'] = changes(rows, rival)
    # Hold coverage fixed when reporting changes in the cost tail relative to HiGHS.
    common = [row for row in rows if all(row[e]['point'] for e in ENGINES)]
    comparison = dict(shared=len(common))
    for engine in ('v40', 'v41'):
        premiums = [relative(row[engine]['upper'], row['highs']['upper']) for row in common]
        comparison[engine] = dict(median_pct=pct(median(premiums)) if common else None,
                                  worst_pct=pct(max(premiums)) if common else None,
                                  within_one_pct=sum(abs(p) <= 1 for p in premiums))
    out['shared_vs_highs'] = comparison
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
    summary = dict(summarize(rows), **acceptance(rows), version='v41', proofs=proofs,
                   by_group={g: summarize([r for r in rows if r['group'] == g]) for g in groups},
                   sha256={MANIFEST: FROZEN, JOURNAL: digest(blob), RESULTS: digest(raw)},
                   runs=meta['runs'], note='Synthetic models with feasible constructions. No external optima. '
                   'Tight requires the worst objective and weakest lower bound within 1% of the former '
                   'using max(1, absolute objective). CLI endpoints are exact and HiGHS is numerical. '
                   'Deltas compare costs on shared successes. Negative is cheaper. Higher lower bounds win. '
                   'The acceptance gate concerns v40 only. Shared_vs_highs keeps three-way coverage fixed. '
                   'Median of model medians in milliseconds. Separate sessions and concurrent queues '
                   'make timings indicative only.')
    return {RESULTS: raw, SUMMARY: (json.dumps(summary, indent=2, sort_keys=True)+'\n').encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--collect', choices=ENGINES)
    mode.add_argument('--export', type=Path)
    mode.add_argument('--crosscheck', action='store_true',
                      help='Compare the parsed sparse matrices with HiGHS using an installed highspy')
    for action in ('publish', 'check', 'replay'):
        mode.add_argument('--'+action, action='store_true')
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--output', type=Path, default=PUBLIC)
    args = parser.parse_args()
    if args.collect:
        collect(args.collect, args.binary, args.cache)
        return
    if args.crosscheck:
        sys.path.insert(0, str(peers.ROOT/'tools/rsi'))
        from milp.crosscheck import check_model
        frozen()
        for _, raw, _ in generate():
            check_model(raw)
        print('Checked model dimensions, integrality, costs, bounds and all sparse entries against HiGHS.')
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
