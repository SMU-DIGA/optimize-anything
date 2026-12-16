"""A 250-item negative control outside the v55 batch kernel. No acceptance gate."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import gzip
from pathlib import Path
import platform
import subprocess
import sys

from . import external54 as old
from .peers import ROOT, digest, decode, encode, require

PUBLIC, CACHE = ROOT/'docs/rsi-v55', ROOT/'artifacts/v55/stress'
MANIFEST, JOURNAL = 'stress-protocol.json', 'stress-trials.jsonl.gz'
SUMMARY, RESULTS = 'stress.json', 'stress.csv'
SOURCE = '2b415ee9234415c2fe79af0cd0c445bed143e48982a995a6a1c020bb17810dbf'
URL = old.prev.URL+'files/mknapcb5.txt'
SEED = 'oa-v55-size-control/'
BINARIES = dict(v54=old.CANDIDATE, v55='4fc1da377e00ab2f4e33dbfc5558e6a3eebe1bdcf493b9160c4e1acfb6f096ca',
                highs=None)
ENGINES = tuple(BINARIES)


def prior():
    for panel in (old.prev.old.frozen(), old.prev.frozen(), old.frozen(),
                  decode((PUBLIC/old.MANIFEST).read_bytes())):
        yield from panel['models']


def selection():
    used = {m['name'] for m in prior()}
    for start, ratio in zip((1, 11, 21), ('0.25', '0.50', '0.75')):
        names = {f'mknapcb5-{i}' for i in range(start, start+10)}-used
        for name in sorted(names, key=lambda s: digest((SEED+s).encode()))[:2]:
            yield name, ratio


def generate(download=False):
    source = CACHE/'source/mknapcb5.txt'
    if download and not source.exists():
        raw = subprocess.check_output(['curl', '-fsSL', '--proto', '=https', '--max-time', '30',
                                       '--max-filesize', '1000000', URL])
        require(digest(raw) == SOURCE, 'Changed mknapcb5')
        source.parent.mkdir(parents=True, exist_ok=True)
        with source.open('xb') as stream:
            stream.write(raw)
    raw = source.read_bytes()
    require(digest(raw) == SOURCE, 'Wrong mknapcb5')
    cases = list(old.prev.old.convert('mknap', raw.decode('ascii')))
    refs = dict(line.split() for line in old.source(CACHE, 'mkcbres', download).splitlines()[12:282])
    require(len(cases) == 30 and len(refs) == 270, 'Wrong OR-Library data')
    for name, ratio in selection():
        index = int(name.split('-')[1])-1
        cost, n, rows, ref = cases[index]
        require(n == 250 and len(rows) == 10 and ref == 0 and all(c < 0 for c in cost)
                and all(len(row) == n and all(a > 0 for _, a in row)
                        and abs(Fraction(cap)-Fraction(ratio)*sum(Fraction(a) for _, a in row)) <= 1
                        for _, row, cap in rows), 'Unexpected dimensions or tightness')
        model, data = old.prev.model(name, 'mknap', cost, n, rows, -int(refs[f'10.250-{index:02d}']))
        yield dict(model, group='m10', tightness=ratio), data


def protocol(models):
    require(len({m['sha256'] for m in models}-{m['sha256'] for m in prior()}) == len(models) == 6
            and [(m['name'], m['tightness']) for m in models] == list(selection()), 'Panel overlap')
    return dict(version='v55', models=models, seed=SEED, cli_sha256=BINARIES, cli_options=['--adaptive'],
                source_urls=dict(mknapcb5=URL, mkcbres=old.prev.URL+'files/mkcbres.txt'),
                source_sha256=dict(mknapcb5=SOURCE, mkcbres=old.SOURCES['mkcbres']),
                selection='Exclude the previous external panels. Take two names per consecutive '
                'block of ten by ascending SHA256(seed+name) with one-based file numbers.',
                purpose='Negative control. 250 binary items exceed the batch kernel limit of 128. '
                'Retain every trial and compare fallbacks independently of acceptance.',
                references='First table of mkcbres, zero-based. Feasible profits only. '
                'Minimize negative profit. No reference or model name is passed to a solver.',
                schedule_sha256=digest(encode(list(old.schedule(models)))),
                collector_sha256=digest(Path(__file__).read_bytes().split(b'\n# END COLLECTOR\n')[0]),
                v54_protocol=old.FROZEN, v55_protocol=digest((PUBLIC/old.MANIFEST).read_bytes()),
                **{k: old.frozen()[k] for k in ('wall_seconds', 'worker_reserve', 'queues', 'threads',
                                               'repeats', 'highs', 'peer_tolerance', 'scoring')})


def frozen():
    raw = (PUBLIC/MANIFEST).read_bytes()
    models = decode(raw)['models']
    require(digest(raw) == FROZEN and raw == old.prior.formatted(protocol(models)), 'Changed protocol')
    return models


def inputs():
    pairs = list(generate())
    require([m for m, _ in pairs] == frozen(), 'Changed input conversion')
    return {m['name']: raw for m, raw in pairs}


def collect():
    raw = inputs()
    order = list(old.schedule(frozen()))
    old.base.peers.installed('highs')
    for engine in ENGINES:
        binary = None
        if engine != 'highs':
            path = 'v54/frozen-package' if engine == 'v54' else 'v55/package'
            binary = (ROOT/'artifacts'/path/'optimize-anything').resolve(strict=True)
            require(digest(binary.read_bytes()) == BINARIES[engine], 'Wrong binary')
        folder = CACHE/engine
        folder.mkdir()
        meta = dict(engine=engine, binary_sha256=BINARIES[engine], protocol_sha256=FROZEN,
                    machine=platform.machine(), system=platform.system(), python=platform.python_version())
        (folder/'run.json').write_bytes(encode(meta))

        def queue(index):
            with (folder/f'q{index}.jsonl').open('xb') as stream:
                for task in order[index::old.base.QUEUES]:
                    data = raw[task['name']]
                    require(task['queue'] == index and digest(data) == task['sha256'], 'Wrong task')
                    run = old.prev.attempt('highs' if engine == 'highs' else 'v53', binary, data)
                    row = dict(task, engine=engine, result=run['result'], proof=run['proof'])
                    stream.write(encode(row)+b'\n')
                    stream.flush()
                    print(engine, task['name'], task['repeat'], run['result']['status'], flush=True)

        reserve = old.base.peers.RESERVE
        try:
            old.base.peers.RESERVE = old.base.RESERVE
            with ThreadPoolExecutor(max_workers=old.base.QUEUES) as pool:
                list(pool.map(queue, range(old.base.QUEUES)))
        finally:
            old.base.peers.RESERVE = reserve
        if binary:
            require(digest(binary.read_bytes()) == BINARIES[engine], 'Changed binary')


# END COLLECTOR
FROZEN = '704692a14177ca86dd68c53f160152b113ad3d91e388cd41d806089463adbfe3'
ARCHIVE = 'd18e4f2540b325b9037394430e0a82276569725abde6c19fff1aafb845a44328'


def archive():
    order = list(old.schedule(frozen()))
    runs, lines = {}, []
    for engine in ENGINES:
        folder = CACHE/engine
        runs[engine] = decode((folder/'run.json').read_bytes())
        queues = [(folder/f'q{i}.jsonl').read_bytes().splitlines() for i in range(old.base.QUEUES)]
        require(all(len(q)*old.base.QUEUES == len(order) for q in queues), 'Incomplete queue')
        lines.extend(queues[t['queue']][i//old.base.QUEUES] for i, t in enumerate(order))
    return gzip.compress(b'\n'.join([encode(runs), *lines])+b'\n', mtime=0)


def audit(blob, replay=False):
    panel = frozen()
    order = list(old.schedule(panel))
    lines = gzip.decompress(blob).splitlines()
    require(len(lines) == 1+len(ENGINES)*len(order), 'Missing trials')
    runs = decode(lines[0])
    require(set(runs) == set(ENGINES) and encode(runs) == lines[0], 'Wrong metadata')
    hosts = set()
    for engine, run in runs.items():
        require(run == dict(engine=engine, binary_sha256=BINARIES[engine], protocol_sha256=FROZEN,
                            machine=run['machine'], system=run['system'], python=run['python']),
                'Wrong executable or protocol')
        hosts.add((run['machine'], run['system'], run['python']))
    require(len(hosts) == 1, 'Different host metadata')
    models = {m['name']: m for m in panel}
    if replay:
        sys.path.insert(0, str(ROOT/'tools/rsi'))
        from advance import batch55, check
        raw = inputs()
        require(not any(batch55.eligible(check.read(data)) for data in raw.values()), 'Eligible control')
    samples, claims = defaultdict(list), {}
    kinds = {e: defaultdict(int) for e in ENGINES[:2]}
    for i, line in enumerate(lines[1:]):
        engine, task = ENGINES[i//len(order)], order[i % len(order)]
        trial = decode(line)
        proof = trial['proof']
        require(encode(dict(task, engine=engine, proof=proof, result=trial['result'])) == line,
                'Wrong model, queue or repeat')
        name = task['name']
        result = old.base.normalized(models[name], trial)
        samples[name, engine].append(result)
        if proof is not None:
            kind = (proof['evidence'].get('cuts') or {}).get('kind', 'other')
            require(kind != 'batch_core', 'Batch proof on an ineligible model')
            kinds[engine][kind] += 1
            claim = result['status'], result['objective'], result['bound']
            key = digest(encode(proof))
            if replay and key not in claims:
                old.base.replay(raw[name], proof, *claim)
            require(claims.setdefault(key, claim) == claim, 'Conflicting proof claims')
    return panel, samples, runs, len(claims), kinds


def score(panel, samples):
    paired = {(m['name'], a): samples[m['name'], b] for m in panel
              for a, b in zip(old.ENGINES, ENGINES, strict=True)}
    rows = old.score(panel, paired)
    require(not any(r['conflict'] for r in rows), 'Conflicting endpoints')
    return rows


def report(blob, replay=False):
    panel, samples, runs, proofs, kinds = audit(blob, replay)
    rows = score(panel, samples)
    table = []
    for row in rows:
        r = old.prior.translate(row, old.ENGINES, ENGINES)
        flat = {k: v for k, v in r.items() if k not in ENGINES}
        for e in ENGINES:
            flat.update({e+'_'+k: int(v) if isinstance(v, bool) else v for k, v in r[e].items()})
        table.append(flat)
    results = old.fresh39.csv_bytes(table)
    summary = old.summarize(rows)
    for k in ('paired_timing', 'shared_vs_highs'):
        summary[k] = old.prior.translate(summary[k], old.ENGINES, ENGINES)
    summary = old.prior.translate(summary, old.ENGINES, ENGINES)
    common = [r for r in rows if all(r[e]['point'] and r[e]['bounded'] for e in old.ENGINES)]
    summary.update(version='v55', runs=runs, proofs=proofs, proof_kinds=kinds,
                   shared=[r['name'] for r in common], eligible=0,
                   shared_mean_gap_pct={b: old.base.pct(sum(old.prior.gap(r[a]) for r in common)/len(common))
                                        if common else None for a, b in zip(old.ENGINES, ENGINES, strict=True)},
                   sha256={MANIFEST: FROZEN, JOURNAL: digest(blob), RESULTS: digest(results)},
                   note='Negative control outside the 128-item limit. Independent of acceptance. '
                        'All trials retained. Each endpoint requires both runs. Lower profits and '
                        'higher profit ceilings count. Compare gaps on the common set only. '
                        'Per-engine gap statistics use every model with both stable endpoints for '
                        'that engine. HiGHS results are numerical. Feasible references are not optima.')
    return {SUMMARY: old.prior.formatted(summary), RESULTS: results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for name in ('download', 'crosscheck', 'collect', 'publish', 'check', 'replay'):
        group.add_argument('--'+name, action='store_true')
    args = parser.parse_args()
    if args.download:
        require([m for m, _ in generate(True)] == frozen(), 'Changed source conversion')
        print('Verified six stress inputs.')
        return
    if args.crosscheck:
        sys.path.insert(0, str(ROOT/'tools/rsi'))
        from milp.crosscheck import check_model
        for data in inputs().values():
            check_model(data)
        print('Cross-checked six MPS inputs with HiGHS.')
        return
    if args.collect:
        return collect()
    if args.publish:
        blob = archive()
        outputs = dict(report(blob, replay=True), **{JOURNAL: blob})
        for name, data in outputs.items():
            path = PUBLIC/name
            require(not path.exists() or path.read_bytes() == data, 'Refusing to replace '+name)
        for name, data in outputs.items():
            (PUBLIC/name).write_bytes(data)
        print('Archive SHA256', digest(blob))
    else:
        blob = (PUBLIC/JOURNAL).read_bytes()
        require(digest(blob) == ARCHIVE, 'Changed stress journal')
        for name, data in report(blob, args.replay).items():
            require((PUBLIC/name).read_bytes() == data, 'Changed '+name)
    print('Verified 36 stress trials on six 250-item models.')


if __name__ == '__main__':
    main()
