"""Round 39. Freeze a group-disjoint MIPLIB panel, then measure cold HiGHS.

python3 -S tools/benchmarks/fresh39.py --check         # public files only
python3 -S tools/benchmarks/fresh39.py --history       # full git history through f3a545c
python3 -S tools/benchmarks/fresh39.py --fetch         # obtain the 42 public MPS files
python3 -S tools/benchmarks/fresh39.py --verify-cache  # also check the collection and v38
python3 -S tools/benchmarks/fresh39.py --run artifacts/v39/repeat-highs

The default cache is artifacts/v39/blind. For --verify-cache, put the original
tag_collection.html in artifacts/gap/holdout/set.html and miplib2017-v38.solu
in artifacts/benchmarks/mip. --freeze DIR rebuilds inputs.csv and the compact
catalog from those sources and cached models. The live website can change.
Only --run requires highspy 1.10.0 in artifacts/architecture/highspy.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from fractions import Fraction
import gzip
import html
import io
from pathlib import Path
import platform
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.request import urlopen

if __package__:
    from . import gap_audit, gap_copt, peers
else:
    import gap_audit
    import gap_copt
    import peers

ROOT = peers.ROOT
PUBLIC = ROOT / 'docs/rsi-v39'
CACHE = ROOT / 'artifacts/v39/blind'
COLLECTION = ROOT / 'artifacts/gap/holdout/set.html'
SOLUTION = peers.CACHE / 'mip/miplib2017-v38.solu'
HOST = 'https://miplib.zib.de/'
COLLECTION_SHA = '63d9093a5b86fb23f57dc17bd297f43493334f1910a2a2389360c13dde5181eb'
SOLUTION_SHA = '10d8707da8d8ed9935af8ed94cb90fe62e038cc28aa7c653309470b9e8703ea7'
BENCH_SHA = '85ad89c56e041e2dce87c7f7a7dd63a2234ede10e860f2ca91072598359ccb4c'
CATALOG_SHA = '69d07c7e80316884befdf5f0e8bf0dc8916a9792eae19222e5f179c9462f54c3'
INPUTS_SHA = 'ffb91174a5dbb7563d67ba064b1d6628d599e3d82f54af7d6f8436da4e3011eb'
REV = 'f3a545c75ffbcff8b1bc88f3e705436ae7b72b06'
CONTROL = 'markshare1'
REPEATS = QUEUES = 3
SOURCES = (*peers.SOURCES, 'tools/benchmarks/gap_copt.py', 'tools/benchmarks/fresh39.py')
require, digest, encode = peers.require, peers.digest, peers.encode


def checked(raw, expected):
    require(digest(raw) == expected, 'Frozen source changed')
    return raw


def csv_bytes(records):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(records[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(records)
    return out.getvalue().encode()


def collection(source, solution):
    """Keep size, suitability, group and availability for all rows. Never use live objective cells."""
    refs = {}
    for line in checked(solution, SOLUTION_SHA).decode('ascii').splitlines():
        key, name, *values = line.split()
        require(name not in refs, 'Duplicate reference')
        refs[name] = key.strip('='), values[0] if values else ''
    rows = {}
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>', source.decode(), re.S):
        cells = [html.unescape(re.sub('<.*?>', '', cell, flags=re.S)).strip()
                 for cell in re.findall(r'<td\b[^>]*>(.*?)</td>', row, re.S)]
        if not cells:
            continue
        name = cells[0]
        require(len(cells) == 12 and name not in rows, 'Invalid MIPLIB collection')
        rows[name] = dict(name=name, variables=int(float(cells[2])), constraints=int(float(cells[6])),
                          group=cells[9], suitable=int('benchmark_suitable' in cells[11]),
                          known=int(refs[name][0] in ('opt', 'inf')))
    require(len(rows) == 1065 and rows.keys() == refs.keys(), 'Unexpected collection roster')
    return csv_bytes([rows[n] for n in sorted(rows)]), refs


def select(catalog):
    """Reconstruct the 95 benchmark cases and the prior 55 solely from dimensions and tags."""
    benchmark = peers.BENCH / 'mip.csv'
    checked(benchmark.read_bytes(), BENCH_SHA)
    bench = {r['name']: r for r in peers.table(benchmark)}
    panel = {}
    for row in csv.DictReader(io.StringIO(catalog.decode())):
        name = row['name']
        require(re.fullmatch(r'[a-zA-Z0-9._+-]+', name) and name not in panel, 'Invalid name')
        panel[name] = dict(name=name, variables=int(row['variables']), constraints=int(row['constraints']),
                           group=row['group'], suitable=row['suitable'] == '1', known=row['known'] == '1')

    def fits(r, n, m):
        return r['variables'] <= n and r['constraints'] <= m

    require(len(panel) == 1065 and len(bench) == 240 and bench.keys() <= panel.keys(), 'Changed catalog')
    measured = {n for n in bench if fits(panel[n], 8192, 16384)}
    previous = {n for n, r in panel.items() if r['suitable'] and fits(r, 2000, 2000)} - bench.keys() - {CONTROL}
    require(len(measured) == 95 and len(previous) == 55, 'Incorrect exclusion sets')
    groups = {panel[n]['group'] for n in measured | previous} | {'–', '-', ''}
    selected = []
    for n in sorted(panel.keys() - bench.keys() - previous - {CONTROL}):
        r = panel[n]
        if (fits(r, 8192, 16384) and r['known'] and r['suitable'] and r['group'] not in groups):
            selected.append(dict(family='mip', name=n, sha256='', variables=r['variables'],
                                 constraints=r['constraints'], group=r['group'],
                                 scale='base' if fits(r, 3072, 6144) else 'large',
                                 source=HOST + 'WebData/instances/' + n + '.mps.gz'))
    require(len(selected) == 42 and len({r['group'] for r in selected}) == 30
            and sum(r['scale'] == 'base' for r in selected) == 17, 'Changed selection')
    return selected


def original(cache, item):
    raw = gzip.decompress((cache / (item['name'] + '.mps.gz')).read_bytes())
    return checked(raw, item['sha256']) if item['sha256'] else raw


def reconstruct(cache, source, solution):
    catalog, refs = collection(source, solution)
    selected = select(catalog)
    for item in selected:
        kind, value = refs[item['name']]
        item.update(sha256=digest(original(cache, item)), reference=kind, value=value)
    return catalog, csv_bytes(selected)


def models(directory=PUBLIC):
    catalog = checked(gzip.decompress((directory / 'catalog.csv.gz').read_bytes()), CATALOG_SHA)
    expected = select(catalog)
    raw = checked((directory / 'inputs.csv').read_bytes(), INPUTS_SHA)
    rows = list(csv.DictReader(io.StringIO(raw.decode())))
    require(len({r['sha256'] for r in rows}) == len(rows) == len(expected), 'Invalid model count')
    for row, model in zip(rows, expected):
        row.update(variables=int(row['variables']), constraints=int(row['constraints']))
        require(row['reference'] in ('opt', 'inf') and bool(row['value']) == (row['reference'] == 'opt')
                and row == dict(model, sha256=row['sha256'], reference=row['reference'], value=row['value']),
                'Panel differs from selection')
    return rows


def schedule(data):
    for repeat in range(REPEATS):
        for i, model in enumerate(sorted(data, key=lambda r: digest(encode([r['sha256'], repeat])))):
            yield dict(name=model['name'], repeat=repeat, queue=(repeat * len(data) + i) % QUEUES,
                       sha256=model['sha256'])


def fetch(cache):
    cache.mkdir(parents=True, exist_ok=True)
    for item in models():
        dest = cache / (item['name'] + '.mps.gz')
        if not dest.exists():
            with urlopen(item['source'], timeout=120) as response:
                body = response.read(30_000_001)
            require(len(body) <= 30_000_000, 'Oversize download')
            checked(gzip.decompress(body), item['sha256'])
            with dest.open('xb') as out:
                out.write(body)
        original(cache, item)


def protocol(data):
    return dict(engine='highs', version=peers.PACKAGES['highs'][1], queues=QUEUES, repeats=REPEATS,
                threads=1, wall_seconds=peers.WALL, reserve_seconds=peers.RESERVE,
                source={p: digest((ROOT / p).read_bytes()) for p in SOURCES},
                catalog_sha256=CATALOG_SHA, inputs_sha256=INPUTS_SHA, history_revision=REV,
                benchmark_sha256=BENCH_SHA, collection=HOST + 'tag_collection.html',
                collection_sha256=COLLECTION_SHA, solution=HOST + 'downloads/' + SOLUTION.name,
                solution_sha256=SOLUTION_SHA, attempts=len(data) * REPEATS,
                schedule_sha256=digest(encode(list(schedule(data)))),
                settings='Cold process per attempt. Primal and MIP feasibility tolerance 1e-6. '
                         'Absolute and relative MIP gap zero. References withheld from workers.')


def run(directory, cache):
    data = models()
    peers.installed('highs')
    directory.mkdir(parents=True)
    meta = dict(protocol(data), python=platform.python_version(), platform=platform.platform())
    (directory / 'protocol.json').write_bytes(encode(meta) + b'\n')
    order = list(schedule(data))

    def queue(q):
        with (directory / f'queue-{q}.jsonl').open('xb') as out:
            for item in order[q::QUEUES]:
                require(item['queue'] == q, 'Queue mismatch')
                raw = original(cache, item)
                with TemporaryDirectory(dir=directory) as tmp:
                    scratch = Path(tmp).resolve()
                    model = scratch / 'input.mps'
                    model.write_bytes(raw)
                    answer = peers.attempt('highs', model, scratch)
                    require(model.read_bytes() == raw, 'Input changed during measurement')
                result = {field: answer.get(field) for field in gap_copt.FIELDS}
                out.write(encode(dict(item, engine='highs', result=result)) + b'\n')
                out.flush()

    with ThreadPoolExecutor(max_workers=QUEUES) as pool:
        list(pool.map(queue, range(QUEUES)))
    streams = [iter((directory / f'queue-{q}.jsonl').read_bytes().splitlines(keepends=True))
               for q in range(QUEUES)]
    raw = b''.join(next(streams[item['queue']]) for item in order)
    require(all(next(s, None) is None for s in streams), 'Unexpected trailing attempts')
    (directory / 'highs.jsonl').write_bytes(raw)
    meta.update(journal_sha256=digest(raw))
    (directory / 'highs-run.json').write_bytes(encode(meta) + b'\n')
    archive(directory)


def archive(directory=PUBLIC):
    data = models()
    raw = (directory / 'highs.jsonl').read_bytes()
    meta = peers.decode((directory / 'highs-run.json').read_bytes())
    for key in ('python', 'platform'):
        require(isinstance(meta.get(key), str) and meta.pop(key), 'Missing runtime metadata')
    require(encode(meta) == encode(dict(protocol(data), journal_sha256=digest(raw))), 'Changed run')
    trials = [peers.decode(line) for line in raw.splitlines()]
    expected = list(schedule(data))
    require(len(trials) == len(expected), 'Incomplete journal')
    panel = {row['name']: row for row in data}
    anchors = {('mip', n): Fraction(r['value']) if r['value'] else None for n, r in panel.items()}
    for trial, item in zip(trials, expected):
        require(encode(trial) == encode(dict(item, engine='highs', result=trial['result'])),
                'Unexpected trial')
        gap_audit.check_result(panel[item['name']], 'highs', trial['result'], anchors)
    return data, trials


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    for flag in ('check', 'history', 'fetch', 'verify-cache'):
        action.add_argument('--' + flag, action='store_true')
    action.add_argument('--freeze', type=Path)
    action.add_argument('--run', type=Path)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--collection', type=Path, default=COLLECTION)
    parser.add_argument('--solution', type=Path, default=SOLUTION)
    args = parser.parse_args()
    if args.freeze or args.verify_cache:
        source = args.collection.read_bytes()
        catalog, inputs = reconstruct(args.cache, source, args.solution.read_bytes())
        checked(catalog, CATALOG_SHA)
        checked(inputs, INPUTS_SHA)
        if args.freeze:
            checked(source, COLLECTION_SHA)
            args.freeze.mkdir(parents=True)
            (args.freeze / 'catalog.csv.gz').write_bytes(gzip.compress(catalog, mtime=0))
            (args.freeze / 'inputs.csv').write_bytes(inputs)
        elif digest(source) != COLLECTION_SHA:
            print('Live HTML differs. The normalized selection data and v38 references match.')
        models(args.freeze or PUBLIC)
    elif args.fetch:
        fetch(args.cache)
    elif args.history:
        if __package__:
            from .fresh39_history import check
        else:
            from fresh39_history import check
        check(models(), REV)
    elif args.run:
        run(args.run.resolve(), args.cache)
    else:
        archive()
    print('Round 39 validation complete')


if __name__ == '__main__':
    main()
