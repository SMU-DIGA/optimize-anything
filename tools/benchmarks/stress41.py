"""Diagnostic follow-up to the frozen v41 panel. No new acceptance decision.

    python3 -S -m tools.benchmarks.stress41 --check
    python3 -S -m tools.benchmarks.stress41 --replay
    python3 -S -m tools.benchmarks.stress41 --export NEW_DIRECTORY
    python3 -m tools.benchmarks.stress41 --collect v40 --binary FILE
    python3 -m tools.benchmarks.stress41 --collect v41 --binary FILE
    python3 -m tools.benchmarks.stress41 --collect highs
    python3 -S -m tools.benchmarks.stress41 --publish

The two families were added after both binaries and the original 20 outcomes
were known. Diagnostic results stay separate even when they favor a candidate.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
import io
import json
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory

from . import transfer41 as base
from .peers import ROOT, digest, encode, decode, require

PUBLIC = base.PUBLIC
CACHE = ROOT/'artifacts/v41/stress'
MANIFEST = 'stress-protocol.json'
JOURNAL = 'stress-trials.jsonl.gz'
SUMMARY = 'stress.json'
RESULTS = 'stress.csv'
BINARIES = dict(v40=base.BASELINE, v41=base.CANDIDATE, highs=None)


def lots(m, k, slack, limit):
    """Multi-period production in indivisible lots, continuous carry and emergency supply."""
    draw = m.draw
    periods = range(4+k//2)
    hours = defaultdict(list)
    storage = defaultdict(list)
    for _ in range(5+k):
        units, time = 4+draw(9), 2+draw(6)
        cost, fee = 18+draw(26), 75+draw(190)
        max_stock = 2*units*limit
        for t in periods:
            chosen = draw(limit//2+1) + 1
            supply = 1+draw(units-1)
            demand = units*chosen+supply
            batches = m.var(cost+draw(11), chosen, limit)
            setup = m.var(fee+draw(40), 1)
            outside = m.var(30+draw(40), supply, demand, False)
            stock = m.var(1+draw(5), 0, max_stock, False)
            m.row('L', [(batches, 1), (setup, -limit)], 0)
            balance = [(batches, units), (outside, 1), (stock, -1)]
            if t:
                balance.append((previous, 1))
            m.row('E', balance, demand)
            hours[t].extend([(batches, time), (setup, 2+draw(9))])
            storage[t].append((stock, 1))
            previous = stock
    for t in periods:
        use = sum(a*m.variables[j][1] for j, a in hours[t])
        overtime = m.var(10+draw(15), 0, use//4, False)
        m.row('L', hours[t]+[(overtime, -1)], use*(100+slack)//100)
        m.row('L', storage[t], (5+k)*(4+slack))


def salvage(m, k, slack, limit):
    """Dismantle returned devices at depots to jointly supply several component types."""
    draw = m.draw
    parts = range(5+k//2)
    depots = range(3+k//3)
    demands, labor, scrap = defaultdict(list), defaultdict(list), defaultdict(list)
    for _ in range(12+2*k):
        # Each return type supplies several distinct parts simultaneously.
        yields = [(p, 1+draw(5)) for p in draw.shuffle(parts)[:2+draw(3)]]
        stock = []
        for site in depots:
            chosen = 1+draw(limit//2) if draw(3) == 0 else 0
            qty = m.var(8+draw(24), chosen, limit)
            line = m.var(30+draw(120), int(chosen > 0))
            m.row('L', [(qty, 1), (line, -limit)], 0)
            stock.append((qty, 1))
            labor[site].extend([(qty, 1+draw(7)), (line, 2+draw(8))])
            for part, count in yields:
                demands[site, part].append((qty, count))
        used = sum(m.variables[j][1] for j, _ in stock)
        m.row('L', stock, used+1+slack//5)
    for site in depots:
        for part in parts:
            terms = demands[site, part]
            available = sum(a*m.variables[j][1] for j, a in terms)
            need = 1+draw(7)
            buy = m.var(28+draw(36), need, available+need, False)
            unwanted = m.var(1+draw(6), 0, max(20, available), False)
            scrap[site].append((unwanted, 1))
            m.row('E', terms+[(buy, 1), (unwanted, -1)], available+need)
        used = sum(a*m.variables[j][1] for j, a in labor[site])
        m.row('L', labor[site], used*(100+slack)//100)
        m.row('L', scrap[site], (5+slack)*len(parts))


def generate():
    for family in (lots, salvage):
        for k, (slack, limit) in enumerate(((20, 4), (5, 8), (0, 5), (12, 6), (2, 10), (0, 12))):
            seed = f'oa-v41-diagnostic-{family.__name__}-{k}'
            m = base.Model(seed)
            family(m, k, slack, limit)
            raw = m.mps()
            yield dict(family='mip', group=family.__name__, name=f'{family.__name__}-{k}', seed=seed,
                       slack_pct=slack, integer_cap=limit, variables=len(m.variables), constraints=len(m.rows),
                       continuous=sum(not v[3] for v in m.variables),
                       constructed_cost=sum(c*x for c, x, _, _ in m.variables), sha256=digest(raw)), raw, m.witness


def protocol():
    prior = base.frozen()
    panel = [m for m, _, _ in generate()]
    original = {m['sha256'] for m in prior['models']}
    require(len({m['sha256'] for m in panel} - original) == len(panel) == 12, 'Panel changed')
    return dict(version='v41', diagnostic_only=True, models=panel, binaries=BINARIES,
                purpose='After the 20-case result, probe larger cost overruns with production planning '
                        'and component recovery. Keep all inputs. No acceptance decision or pooled scores.',
                schedule_sha256=digest(encode(list(base.schedule(panel)))),
                sessions='Two queues per engine. Finish each engine before starting the next.',
                prior_protocol_sha256=base.FROZEN, transfer_code_sha256=digest(Path(base.__file__).read_bytes()),
                generator_sha256=digest(Path(__file__).read_bytes().split(b'\n# END OF PROTOCOL\n')[0]),
                **{key: prior[key] for key in ('wall_seconds', 'worker_reserve', 'repeats', 'queues', 'threads',
                                              'engines', 'highs', 'peer_tolerance', 'inputs', 'scoring')})

# END OF PROTOCOL

FROZEN = 'cb094b284eec92930b55286e0eedaf63dc38e7bfd97631c5d784dc8ec7e62fd8'


def frozen():
    spec = protocol()
    raw = (PUBLIC / MANIFEST).read_bytes()
    require(digest(raw) == FROZEN and raw == (json.dumps(spec, indent=2, sort_keys=True)+'\n').encode(),
            'Changed diagnostic protocol, inputs or dependencies')
    return spec


def collect(engine, binary, cache):
    spec = frozen()
    if engine == 'highs':
        base.peers.installed('highs')
    else:
        require(binary is not None and digest(binary.read_bytes()) == BINARIES[engine], 'Wrong CLI')
        binary = binary.resolve()
    folder = cache / engine
    folder.mkdir(parents=True)
    order = list(base.schedule(spec['models']))
    inputs = {m['name']: raw for m, raw, _ in generate()}
    info = dict(engine=engine, binary_sha256=BINARIES[engine], machine=platform.machine(), system=platform.system(),
                python=platform.python_version(), protocol_sha256=FROZEN,
                collector_sha256=digest(Path(__file__).read_bytes().split(b'\n# END OF COLLECTOR\n')[0]))
    (folder/'run.json').write_bytes(encode(info))

    def run_queue(queue):
        with (folder/f'q{queue}.jsonl').open('xb') as stream:
            for task in order[queue::base.QUEUES]:
                raw = inputs[task['name']]
                require(digest(raw) == task['sha256'] and task['queue'] == queue, 'Changed input or queue')
                with TemporaryDirectory() as td:
                    scratch = Path(td).resolve()
                    model = scratch/'input.mps'
                    model.write_bytes(raw)
                    proof = None
                    if engine == 'highs':
                        result = base.peers.attempt('highs', model, scratch)
                    else:
                        state, elapsed, proof, ends = base.gap_cli.attempt(binary, model, scratch/'proof.json')
                        upper, lower = ends if proof else (None, None)
                        result = dict(status=state, elapsed_s=elapsed, objective=upper, bound=lower,
                                      reason='rejected' if state == 'rejected' else None)
                    require(model.read_bytes() == raw, 'Model changed')
                stream.write(encode(dict(task, engine=engine, result=result, proof=proof)) + b'\n')
                stream.flush()

    old = base.peers.RESERVE
    try:
        base.peers.RESERVE = base.RESERVE
        with ThreadPoolExecutor(max_workers=base.QUEUES) as pool:
            list(pool.map(run_queue, range(base.QUEUES)))
    finally:
        base.peers.RESERVE = old
    if engine != 'highs':
        require(digest(binary.read_bytes()) == BINARIES[engine], 'CLI changed')
    print(f'{engine} completed {len(order)} trials')


# END OF COLLECTOR

def archive(cache):
    tasks = list(base.schedule(frozen()['models']))
    entries, runs = [], {}
    for engine in base.ENGINES:
        folder = cache/engine
        runs[engine] = decode((folder/'run.json').read_bytes())
        queues = [(folder/f'q{i}.jsonl').read_bytes().splitlines() for i in range(base.QUEUES)]
        require(all(len(q) == len(tasks)//base.QUEUES for q in queues), 'Incomplete queue')
        entries.extend(queues[task['queue']][i//base.QUEUES] for i, task in enumerate(tasks))
    data = b'\n'.join([encode(runs), *entries]) + b'\n'
    return gzip.compress(data, mtime=0)


def report(blob, verify):
    panel = frozen()['models']
    tasks = list(base.schedule(panel))
    records = gzip.decompress(blob).splitlines()
    require(len(records) == 1 + len(tasks)*len(BINARIES), 'Missing stress trials')
    runs = decode(records[0])
    require(encode(runs) == records[0] and set(runs) == set(BINARIES), 'Invalid metadata')
    collector = digest(Path(__file__).read_bytes().split(b'\n# END OF COLLECTOR\n')[0])
    machines = set()
    for engine, mark in BINARIES.items():
        run = runs[engine]
        require(run == dict(engine=engine, binary_sha256=mark, protocol_sha256=FROZEN,
                            collector_sha256=collector, machine=run['machine'], system=run['system'],
                            python=run['python']), 'Wrong stress binary or collector')
        machines.add((run['machine'], run['system'], run['python']))
    require(len(machines) == 1, 'Machine metadata differs')
    sys.path.insert(0, str(ROOT/'tools/rsi'))
    inputs = {}
    for model, raw, point in generate():
        inputs[model['name']] = (model, raw)
        if verify:
            proof = dict(format='oa-mps-1', sha256=model['sha256'], evidence=dict(point=point, prices=None))
            base.replay(raw, proof, 'exact_feasible', str(model['constructed_cost']), None)
    samples = defaultdict(list)
    proofs = set()
    for i, line in enumerate(records[1:]):
        engine = base.ENGINES[i//len(tasks)]
        task = tasks[i % len(tasks)]
        trial = decode(line)
        proof = trial['proof']
        expected = dict(task, engine=engine, result=trial['result'], proof=proof)
        require(line == encode(expected), 'Changed stress schedule or payload')
        model, raw = inputs[task['name']]
        result = base.normalized(model, trial)
        samples[task['name'], engine].append(result)
        if proof is not None:
            if verify:
                base.replay(raw, proof, result['status'], result['objective'], result['bound'])
            proofs.add(digest(encode(proof)))
    rows = base.score(panel, samples)
    buffer = io.StringIO()
    writer = None
    for row in rows:
        flat = {key: value for key, value in row.items() if key not in BINARIES}
        for engine in base.ENGINES:
            flat.update({engine+'_'+key: int(value) if isinstance(value, bool) else value
                         for key, value in row[engine].items()})
        if writer is None:
            writer = csv.DictWriter(buffer, fieldnames=list(flat), lineterminator='\n')
            writer.writeheader()
        writer.writerow(flat)
    raw = buffer.getvalue().encode()
    groups = sorted({r['group'] for r in rows})
    summary = dict(base.summarize(rows), version='v41', diagnostic_only=True, proofs=len(proofs),
                   by_group={g: base.summarize([r for r in rows if r['group'] == g]) for g in groups},
                   sha256={MANIFEST: FROZEN, JOURNAL: digest(blob), RESULTS: digest(raw)},
                   runs=runs, note='Diagnostic follow-up after observing the 20-case panel. No selection of '
                   'results or candidate changes. Report separately. Compare the worse of two feasible costs '
                   'and weaker of two bounds. Negative cost differences favor v41. Numerical HiGHS reports '
                   'have no exact certificate. Median of model medians in milliseconds. Timings are descriptive.')
    return {RESULTS: raw, SUMMARY: (json.dumps(summary, indent=2, sort_keys=True)+'\n').encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--collect', choices=base.ENGINES)
    mode.add_argument('--export', type=Path)
    for action in ('publish', 'check', 'replay'):
        mode.add_argument('--'+action, action='store_true')
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--cache', type=Path, default=CACHE)
    args = parser.parse_args()
    if args.collect:
        collect(args.collect, args.binary, args.cache)
        return
    if args.export:
        frozen()
        args.export.mkdir(parents=True)
        for model, raw, _ in generate():
            (args.export/(model['name']+'.mps')).write_bytes(raw)
        return
    if args.publish:
        blob = archive(args.cache)
        outputs = dict(report(blob, True), **{JOURNAL: blob})
        for name, raw in outputs.items():
            target = PUBLIC/name
            require(not target.exists() or target.read_bytes() == raw, 'Refusing to replace '+name)
        for name, raw in outputs.items():
            (PUBLIC/name).write_bytes(raw)
    else:
        for name, raw in report((PUBLIC/JOURNAL).read_bytes(), args.replay).items():
            require((PUBLIC/name).read_bytes() == raw, 'Stale '+name)
    print('Verified 72 diagnostic trials across 12 mixed-integer models.')


if __name__ == '__main__':
    main()
