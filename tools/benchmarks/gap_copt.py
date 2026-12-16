"""Measure COPT locally on all Netlib and MIPLIB cases in the comparison.

Install coptpy 9.0.1 under artifacts/matched/libs, prepare the pinned MPS cache,
then run python3 tools/benchmarks/gap_copt.py --run artifacts/gap/copt.
Each queue runs a single cold solver process at a time. Only outcome counts
should be compared across campaigns, since system load can differ.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory

if __package__:
    from . import peers
else:
    import peers

ROOT = peers.ROOT
PUBLIC = ROOT / 'docs/comparison'
EXTRA = ROOT / 'docs/rsi-v38/expanded.csv'
QUEUES = 3
ENGINE = 'copt'
FIELDS = ('status', 'elapsed_s', 'first_s', 'target_s', 'proof_s', 'objective', 'bound',
          'cols', 'rows', 'integer', 'nodes')
SOURCES = (*peers.SOURCES, 'tools/benchmarks/gap_copt.py')


def panel():
    data = peers.models()
    base = {(r['family'], r['name']) for r in peers.table(peers.PUBLIC / 'results.csv')}
    peers.require(base == set(data), 'Unexpected base panel')
    extra = [r for r in peers.table(peers.BENCH / 'mip.csv') if ('mip', r['name']) not in data
             and int(r['variables']) <= 8192 and int(r['constraints']) <= 16384]
    expected = [{k: r[k] for k in ('name', 'variables', 'constraints', 'sha256')} for r in extra]
    peers.require(len(extra) == 31 and expected == peers.table(EXTRA), 'Changed extension panel')
    for r in extra:
        data['mip', r['name']] = dict(family='mip', name=r['name'], sha256=r['sha256'],
                                      variables=int(r['variables']), constraints=int(r['constraints']))
    return data


def sequence(data):
    # Rotate each model across queues, independent of past outcomes.
    positions = {key: i for i, key in enumerate(sorted(data))}
    for item in peers.schedule(data):
        if item['engine'] == ENGINE:
            key = item['family'], item['name']
            yield dict(family=key[0], name=key[1], engine=ENGINE, sha256=data[key]['sha256'],
                       repeat=item['repeat'], queue=(positions[key] + item['repeat']) % QUEUES)


def protocol(data):
    return dict(source={p: peers.digest((ROOT / p).read_bytes()) for p in SOURCES},
                engine=ENGINE, version=peers.PACKAGES[ENGINE][1], threads=1, queues=QUEUES,
                wall_seconds=peers.WALL, reserve_seconds=peers.RESERVE, repeats=peers.REPEATS,
                attempts=len(list(sequence(data))), models=dict(Counter(k[0] for k in data)),
                panel_sha256=peers.digest(peers.encode(list(data.values()))),
                schedule_sha256=peers.digest(peers.encode(list(sequence(data)))),
                settings='Cold local processes. FeasTol and IntTol 1e-6. RelGap and AbsGap zero. '
                         'Single solver thread. Parallel queues. Floating-point results as reported. '
                         'License limits are explicit solver refusals, never performance failures.')


def run(directory):
    data = panel()
    peers.installed(ENGINE)
    directory.mkdir(parents=True)
    meta = dict(protocol(data), python=platform.python_version(), architecture=platform.machine(),
                system=platform.system())
    (directory / 'copt-run.json').write_bytes(peers.encode(meta) + b'\n')

    def work(q):
        with (directory / f'queue-{q}.jsonl').open('xb') as stream:
            for i, item in enumerate(t for t in sequence(data) if t['queue'] == q):
                name = item['name']
                path = peers.CACHE / item['family'] / (name + '.mps')
                raw = path.read_bytes() if item['family'] == 'lp' else gzip.decompress(
                    path.with_suffix('.mps.gz').read_bytes())
                peers.require(peers.digest(raw) == item['sha256'], 'MPS mismatch ' + name)
                with TemporaryDirectory(dir=directory) as tmp:
                    scratch = Path(tmp).resolve()
                    model = scratch / 'input.mps'
                    model.write_bytes(raw)
                    answer = peers.attempt(ENGINE, model, scratch)
                result = {field: answer.get(field) for field in FIELDS}
                stream.write(peers.encode(dict(item, result=result)) + b'\n')
                stream.flush()
                print(q, i + 1, name, result['status'], round(result['elapsed_s'], 3), flush=True)
                if i == 2 and all(peers.decode(line)['result']['status'] == 'error'
                                  for line in (directory / f'queue-{q}.jsonl').read_bytes().splitlines()):
                    raise RuntimeError('COPT could not execute any of the first three models')
    with ThreadPoolExecutor(max_workers=QUEUES) as pool:
        list(pool.map(work, range(QUEUES)))


def publish(directory, output):
    data = panel()
    meta = (directory / 'copt-run.json').read_bytes()
    recorded = peers.decode(meta)
    peers.require(all(recorded.get(k) == v for k, v in protocol(data).items()), 'Run changed')
    queues = [iter((directory / f'queue-{q}.jsonl').read_bytes().splitlines()) for q in range(QUEUES)]
    lines = []
    for item in sequence(data):
        record = peers.decode(next(queues[item['queue']]))
        result = record.pop('result')
        peers.require(record == item and set(result) == set(FIELDS), 'Unexpected trial')
        lines.append(peers.encode(dict(item, result=result)) + b'\n')
    peers.require(all(next(q, None) is None for q in queues), 'Unexpected trailing records')
    output.mkdir(parents=True, exist_ok=True)
    with (output / 'copt.jsonl').open('xb') as stream:
        stream.writelines(lines)
    with (output / 'copt-run.json').open('xb') as stream:
        stream.write(meta)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument('--run', type=Path)
    actions.add_argument('--publish', type=Path)
    parser.add_argument('--output', type=Path, default=PUBLIC)
    args = parser.parse_args()
    if args.run:
        run(args.run)
    else:
        publish(args.publish, args.output)
