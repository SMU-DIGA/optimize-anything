"""Independent v42 mixed-integer panel with a lower-bound acceptance test.

    python3 -S -m tools.benchmarks.transfer42 --export NEW_DIR
    python3 -m tools.benchmarks.transfer42 --crosscheck
    python3 -m tools.benchmarks.transfer42 --collect v41 --binary BASELINE
    python3 -m tools.benchmarks.transfer42 --collect highs
    python3 -m tools.benchmarks.transfer42 --collect v42 --binary CANDIDATE
    python3 -S -m tools.benchmarks.transfer42 --publish
    python3 -S -m tools.benchmarks.transfer42 --replay

Collection requires OA_MPS_PYTHON for the CLI and the pinned peer environment.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import platform
from statistics import median
import sys
from tempfile import TemporaryDirectory

from . import fresh39, transfer41 as base
from .peers import ROOT, digest, encode, decode, require

PUBLIC = ROOT/'docs/rsi-v42'
CACHE = ROOT/'artifacts/v42/transfer'
ENGINES = ('v41', 'v42', 'highs')
BASELINE = '3777b855fca4bb8e1cb6cb33954723f4da0dc548cbe69e775860441347d72e02'
MANIFEST, JOURNAL = base.MANIFEST, base.JOURNAL
SUMMARY, RESULTS = base.SUMMARY, base.RESULTS


def charging(m, k):
    """Charge a depot fleet during individual stays, paying a connection fee and a shared peak tariff."""
    draw = m.draw
    slots = range(7+k)
    power, plugs = defaultdict(list), defaultdict(list)
    prices = [2+draw(9) for _ in slots]
    for _ in range(8+2*k):
        length = 4+draw(3)
        first = draw(len(slots)-length+1)
        stay = range(first, first+length)
        charge = set(draw.shuffle(stay)[:2+draw(2)])
        max_rate = 10+draw(10)
        battery = []
        for t in stay:
            amount = 4+draw(max_rate-4) if t in charge else 0
            on = m.var(35+draw(90), int(amount > 0))
            kw = m.var(prices[t]+draw(4), amount, max_rate, False)
            m.row('L', [(kw, 1), (on, -max_rate)], 0)
            m.row('L', [(kw, -1), (on, 3)], 0)
            power[t].append((kw, 1))
            plugs[t].append((on, 1))
            battery.append((kw, 1))
        m.row('E', battery, sum(m.variables[j][1] for j, _ in battery))
    peak_load = max(sum(m.variables[j][1] for j, _ in row) for row in power.values())
    peak = m.var(9+draw(15), peak_load, peak_load+25, False)
    for t in power:
        m.row('L', power[t]+[(peak, -1)], 0)
        m.row('L', plugs[t], 1+sum(m.variables[j][1] for j, _ in plugs[t]))


def filtration(m, k):
    """Open treatment lines in raw water intakes to meet several contaminant limits simultaneously."""
    draw = m.draw
    lines, intakes = 3+draw(2), range(8+2*k)
    impurities = [[] for _ in range(3+k)]
    volumes, labor = [], []
    for i in intakes:
        chosen = draw(lines)
        local, switches = [], []
        for f in range(lines):
            active = int(f == chosen and i % 4 != 3)
            rate = 21+draw(20)
            qty = active*(8+draw(rate-7))
            line = m.var(90+draw(400), active)
            flow = m.var(1+draw(14), qty, rate, False)
            m.row('L', [(flow, 1), (line, -rate)], 0)
            local.append((flow, 1))
            switches.append((line, 1))
            labor.extend([(line, 5+draw(16)), (flow, 1+draw(3))])
            for category in impurities:
                category.append((flow, 1+draw(18)))
        volumes.extend(local)
        m.row('L', switches, 1)
    def value(terms):
        return sum(c*m.variables[j][1] for j, c in terms)
    m.row('E', volumes, value(volumes))
    m.row('L', labor, value(labor)+draw(60))
    for terms in impurities:
        m.row('L', terms, value(terms)+draw(40))


def leases(m, k):
    """Place erasure-coded volumes under single-region outages and shared cloud vendor contracts."""
    draw = m.draw
    regions = range(5+k)
    jobs = range(7+k)
    slices = defaultdict(list)
    for i in jobs:
        size = 13+draw(15)
        chosen = set(draw.shuffle(regions)[:3])
        for r in regions:
            stored = size*int(r in chosen)
            qty = m.var(1+draw(8), stored, 2*size, False)
            slices[r].append(qty)
        for failed in regions:
            m.row('L', [(slices[r][-1], -1) for r in regions if r != failed], -2*size)
    for r in regions:
        used = sum(m.variables[j][1] for j in slices[r])
        cap = max(used+draw(40), 60)
        contract = m.var(150+draw(420), int(used > 0))
        m.row('L', [(j, 1) for j in slices[r]]+[(contract, -cap)], 0)
        if r % 2 == 0:
            for j in slices[r]:
                m.row('L', [(j, 1), (contract, -m.variables[j][2])], 0)


def relief(m, k):
    """Select delivery routes, reserve whole trucks and split two cargoes under depot and truck limits."""
    draw = m.draw
    origins, towns = range(3+k//2), range(5+k)
    demand, fleet, stock = defaultdict(list), defaultdict(list), defaultdict(list)
    for t in towns:
        routes = draw.shuffle(origins)
        for j, i in enumerate(routes):
            active = int(j < 2)
            count = active*(1+draw(2))
            route = m.var(50+draw(130), active)
            trucks = m.var(40+draw(90), count, 4)
            m.row('L', [(trucks, 1), (route, -4)], 0)
            fleet[i].append((trucks, 1))
            weight, space = [], []
            for c in range(2):
                amount = count*(2+draw(4))
                load = m.var(1+draw(12), amount, 60, False)
                weight.append((load, c+1))
                space.append((load, 2-c))
                demand[t, c].append((load, 1))
                stock[i, c].append((load, 1))
            m.row('L', weight+[(trucks, -(15+draw(6)))], 0)
            m.row('L', space+[(trucks, -(15+draw(6)))], 0)
    for terms in demand.values():
        m.row('E', terms, sum(m.variables[j][1] for j, _ in terms))
    for table in (fleet, stock):
        for terms in table.values():
            m.row('L', terms, sum(m.variables[j][1] for j, _ in terms)+1+draw(4))


def generate():
    for family in (charging, filtration, leases, relief):
        for k in range(5):
            name = f'{family.__name__}-{k}'
            seed = 'oa-v42-transfer-'+name
            m = base.Model(seed)
            family(m, k)
            raw = m.mps()
            yield dict(name=name, group=family.__name__, family='mip', seed=seed, sha256=digest(raw),
                       variables=len(m.variables), constraints=len(m.rows),
                       continuous=sum(not v[3] for v in m.variables),
                       constructed_cost=sum(c*x for c, x, _, _ in m.variables)), raw, m.witness


def gap(result):
    return abs(base.relative(result['lower'], result['upper']))


def acceptance(rows):
    lost = {metric: [r['name'] for r in rows if r['v41'][metric] and not r['v42'][metric]]
            for metric in ('point', 'bounded', 'tight', 'optimal')}
    regressions = [r['name'] for r in rows if r['v41']['point'] and r['v42']['point']
                   and base.relative(r['v42']['upper'], r['v41']['upper']) > 1]
    bounds = Counter(r['v41_bound'] for r in rows)
    gains = sorted({r['group'] for r in rows if r['v41_bound'] == 'win'})
    common = [r for r in rows if all(r[e]['point'] and r[e]['bounded'] for e in ENGINES[:2])]
    gaps = {e: median(gap(r[e]) for r in common) if common else None for e in ENGINES[:2]}
    ok = (not any(lost.values()) and not regressions and len(gains) >= 2 and bounds['win'] > bounds['loss']
          and bool(common) and gaps['v42'] < gaps['v41'])
    return dict(accepted=ok, shared_gaps=len(common), improved_groups=gains, lost=lost,
                regressions_over_one_pct=regressions, median_gap_pct={k: base.pct(x) for k, x in gaps.items()})


def protocol():
    prior = base.frozen()
    panel = [model for model, _, _ in generate()]
    original = {m['sha256'] for m in prior['models']}
    require(len({m['sha256'] for m in panel}-original) == len(panel) == 20, 'Missing or duplicate input')
    return dict(version='v42', purpose='Unseen fixed-charge applications. No tuning or exclusions.',
                models=panel, engines=ENGINES, baseline_sha256=BASELINE,
                acceptance='Retain every v41 success per metric (plan, bound, own gap at most 1%, optimum). '
                           'On paired bounds, improve the weakest bound on more models than regress and in '
                           'at least two families. Require strictly lower median certified gap on the same '
                           'models with stable plans and bounds in both versions. Gap = abs(U-L)/max(1,abs(U)) '
                           'with worse cost U and weaker bound L. No shared worst cost may rise by over 1%. '
                           'Use exact endpoints for all gates. HiGHS is a separate numerical comparison.',
                schedule_sha256=digest(encode(list(base.schedule(panel)))),
                prior_protocol_sha256=base.FROZEN, transfer_code_sha256=digest(Path(base.__file__).read_bytes()),
                implementation_sha256=digest(Path(__file__).read_bytes().split(b'\n# FROZEN PROTOCOL\n')[0]),
                **{key: prior[key] for key in ('wall_seconds', 'worker_reserve', 'repeats', 'queues',
                                              'threads', 'highs', 'peer_tolerance', 'inputs', 'scoring')})

def frozen():
    spec = protocol()
    raw = (PUBLIC/MANIFEST).read_bytes()
    require(digest(raw) == FROZEN and raw == formatted(spec), 'Changed transfer test')
    return spec


def formatted(data):
    return (json.dumps(data, indent=2, sort_keys=True)+'\n').encode()


def attempt(engine, binary, raw):
    with TemporaryDirectory() as td:
        path = Path(td).resolve()/'input.mps'
        path.write_bytes(raw)
        if engine == 'highs':
            result, proof = base.peers.attempt('highs', path, path.parent), None
        else:
            state, elapsed, proof, ends = base.gap_cli.attempt(binary, path, path.with_suffix('.json'))
            upper, lower = ends if proof else (None, None)
            result = dict(status=state, elapsed_s=elapsed, objective=upper, bound=lower,
                          reason='rejected' if state == 'rejected' else None)
        require(path.read_bytes() == raw, 'Modified input')
        return dict(engine=engine, result=result, proof=proof)


def collect(engine, binary, cache):
    spec = frozen()
    if engine == 'highs':
        base.peers.installed('highs')
    else:
        require(binary and digest(binary.read_bytes()) == BINARIES[engine], 'Wrong CLI')
        binary = binary.resolve()
    folder = cache/engine
    folder.mkdir(parents=True)
    order = list(base.schedule(spec['models']))
    inputs = {m['name']: raw for m, raw, _ in generate()}
    meta = dict(engine=engine, binary_sha256=BINARIES[engine], protocol_sha256=FROZEN,
                machine=platform.machine(), system=platform.system(), python=platform.python_version())
    (folder/'run.json').write_bytes(encode(meta))

    def queue(index):
        with (folder/f'q{index}.jsonl').open('xb') as stream:
            for task in order[index::base.QUEUES]:
                raw = inputs[task['name']]
                require(digest(raw) == task['sha256'] and task['queue'] == index, 'Bad queue')
                row = dict(task, **attempt(engine, binary, raw))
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


def audit(blob, verify):
    panel = frozen()['models']
    order = list(base.schedule(panel))
    lines = gzip.decompress(blob).splitlines()
    require(len(lines) == 1+len(ENGINES)*len(order), 'Missing trials')
    runs = decode(lines[0])
    require(set(runs) == set(ENGINES) and encode(runs) == lines[0], 'Invalid run metadata')
    machines = set()
    for engine, run in runs.items():
        require(run == dict(engine=engine, binary_sha256=BINARIES[engine], protocol_sha256=FROZEN,
                            machine=run['machine'], system=run['system'], python=run['python']), 'Wrong run')
        machines.add((run['machine'], run['system'], run['python']))
    require(len(machines) == 1, 'Machine metadata changed')
    sys.path.insert(0, str(ROOT/'tools/rsi'))
    inputs = {}
    for m, raw, point in generate():
        inputs[m['name']] = (m, raw)
        if verify:
            proof = dict(format='oa-mps-1', sha256=m['sha256'], evidence=dict(point=point, prices=None))
            base.replay(raw, proof, 'exact_feasible', str(m['constructed_cost']), None)
    samples, proofs = defaultdict(list), set()
    for i, line in enumerate(lines[1:]):
        engine, task = ENGINES[i//len(order)], order[i % len(order)]
        trial = decode(line)
        proof = trial['proof']
        require(encode(dict(task, engine=engine, proof=proof, result=trial['result'])) == line, 'Bad trial')
        model, raw = inputs[task['name']]
        result = base.normalized(model, trial)
        samples[task['name'], engine].append(result)
        if proof is not None:
            if verify:
                base.replay(raw, proof, result['status'], result['objective'], result['bound'])
            proofs.add(digest(encode(proof)))
    return panel, samples, runs, len(proofs)


# The frozen v41 scorer names its baseline v40 and its challenger v41.
# Translate only the engine keys at the interface. Preserve all measured values.
def translate(row, source, target):
    roles = dict(zip(source, target, strict=True))
    out = {}
    for key, value in row.items():
        engine, sep, suffix = key.partition('_')
        out[roles.get(engine, engine)+sep+suffix] = value
    return out


def score(models, samples):
    paired = {(name, old): samples[name, new] for name in (m['name'] for m in models)
              for old, new in zip(base.ENGINES, ENGINES, strict=True)}
    return [translate(row, base.ENGINES, ENGINES) for row in base.score(models, paired)]


def summarize(rows):
    result = base.summarize([translate(row, ENGINES, base.ENGINES) for row in rows])
    result['shared_vs_highs'] = translate(result['shared_vs_highs'], base.ENGINES, ENGINES)
    result = translate(result, base.ENGINES, ENGINES)
    for e in ENGINES:
        gaps = [gap(r[e]) for r in rows if r[e]['point'] and r[e]['bounded']]
        result[e].update(gaps=len(gaps), median_gap_pct=base.pct(median(gaps)) if gaps else None)
    return result


def report(blob, verify=False):
    panel, samples, runs, proofs = audit(blob, verify)
    rows = score(panel, samples)
    table = []
    for row in rows:
        flat = {k: v for k, v in row.items() if k not in ENGINES}
        for engine in ENGINES:
            flat.update({engine+'_'+k: int(v) if isinstance(v, bool) else v for k, v in row[engine].items()})
        table.append(flat)
    raw = fresh39.csv_bytes(table)
    groups = {r['group'] for r in rows}
    summary = dict(summarize(rows), **acceptance(rows), version='v42', proofs=proofs, runs=runs,
                   by_group={g: summarize([r for r in rows if r['group'] == g]) for g in groups},
                   sha256={MANIFEST: FROZEN, JOURNAL: digest(blob), RESULTS: digest(raw)},
                   note='Both cold runs must qualify. CLI claims replay exactly, HiGHS reports numerically. '
                        'Median gap gate uses shared endpoints. Engine breakdown uses each own coverage. '
                        'Separate timed batches under different load. No speed inference.')
    return {RESULTS: raw, SUMMARY: formatted(summary)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--collect', choices=ENGINES)
    mode.add_argument('--export', type=Path)
    for action in ('crosscheck', 'publish', 'check', 'replay'):
        mode.add_argument('--'+action, action='store_true')
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--cache', type=Path, default=CACHE)
    args = parser.parse_args()
    if args.collect:
        return collect(args.collect, args.binary, args.cache)
    if args.export or args.crosscheck:
        frozen()
        if args.export:
            args.export.mkdir(parents=True)
        else:
            sys.path.insert(0, str(ROOT/'tools/rsi'))
            from milp.crosscheck import check_model
        for m, raw, _ in generate():
            if args.export:
                (args.export/(m['name']+'.mps')).write_bytes(raw)
            else:
                check_model(raw)
        return
    if args.publish:
        blob = archive(args.cache)
        outputs = dict(report(blob, True), **{JOURNAL: blob})
        for name, raw in outputs.items():
            path = PUBLIC/name
            require(not path.exists() or path.read_bytes() == raw, 'Refusing to replace '+name)
        for name, raw in outputs.items():
            (PUBLIC/name).write_bytes(raw)
    else:
        for name, raw in report((PUBLIC/JOURNAL).read_bytes(), args.replay).items():
            require((PUBLIC/name).read_bytes() == raw, 'Changed '+name)
    print('Verified 120 v42 trials across 20 mixed-integer models.')


# FROZEN PROTOCOL

FROZEN = 'e33375bcf536d85e3ac9ceb81c35fb80942c2185519f42d052d53069f408f46f'
CANDIDATE = '5a517054de82d40c03788c7098ad11e9e64802963027f58701ea7bc94c1878b0'
BINARIES = dict(v41=BASELINE, v42=CANDIDATE, highs=None)


if __name__ == '__main__':
    main()
