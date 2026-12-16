"""Run the frozen COPT campaign or the matched HiGHS campaign.

The COPT collector and its metadata were frozen before adding HiGHS. Both
campaigns reuse its schedule and the same cold peer worker. Examples:
python3 tools/benchmarks/gap_peers.py --engine highs --run artifacts/gap/highs
python3 tools/benchmarks/gap_peers.py --engine highs --publish artifacts/gap/highs
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

if __package__:
    from . import gap_copt as frozen, peers
else:
    import gap_copt as frozen
    import peers


def protocol(data, schedule):
    info = frozen.protocol(data)
    name = 'tools/benchmarks/gap_peers.py'
    info['source'][name] = peers.digest((frozen.ROOT / name).read_bytes())
    info.update(engine='highs', version=peers.PACKAGES['highs'][1],
                schedule_sha256=peers.digest(peers.encode(schedule)))
    return info


def highs(directory, output=None):
    data = frozen.panel()
    schedule = [dict(t, engine='highs') for t in frozen.sequence(data)]
    info = protocol(data, schedule)
    meta = directory / 'highs-run.json'
    queues = [directory / f'queue-{q}.jsonl' for q in range(frozen.QUEUES)]
    if output is not None:
        recorded = peers.decode(meta.read_bytes())
        peers.require(all(recorded.get(k) == v for k, v in info.items()), 'Changed campaign')
        streams = [iter(path.read_bytes().splitlines()) for path in queues]
        lines = []
        for t in schedule:
            row = peers.decode(next(streams[t['queue']]))
            answer = row.pop('result')
            peers.require(row == t and set(answer) == set(frozen.FIELDS), 'Changed attempt')
            lines.append(peers.encode(dict(t, result=answer)) + b'\n')
        peers.require(all(next(stream, None) is None for stream in streams), 'Unexpected trials')
        output.mkdir(parents=True, exist_ok=True)
        with (output / 'highs.jsonl').open('xb') as stream:
            stream.writelines(lines)
        with (output / meta.name).open('xb') as stream:
            stream.write(meta.read_bytes())
        return

    peers.installed('highs')
    directory.mkdir(parents=True)
    info.update(python=platform.python_version(), architecture=platform.machine(),
                system=platform.system())
    meta.write_bytes(peers.encode(info) + b'\n')

    def work(q):
        with queues[q].open('xb') as stream:
            for i, item in enumerate(t for t in schedule if t['queue'] == q):
                path = peers.CACHE / item['family'] / (item['name'] + '.mps')
                raw = path.read_bytes() if item['family'] == 'lp' else gzip.decompress(
                    path.with_suffix('.mps.gz').read_bytes())
                peers.require(peers.digest(raw) == item['sha256'], 'Unexpected MPS data')
                with TemporaryDirectory(dir=directory) as tmp:
                    scratch = Path(tmp).resolve()
                    model = scratch / 'input.mps'
                    model.write_bytes(raw)
                    answer = peers.attempt('highs', model, scratch)
                result = {field: answer.get(field) for field in frozen.FIELDS}
                stream.write(peers.encode(dict(item, result=result)) + b'\n')
                stream.flush()
                print(q, i + 1, item['name'], result['status'], round(result['elapsed_s'], 3), flush=True)

    with ThreadPoolExecutor(max_workers=frozen.QUEUES) as pool:
        list(pool.map(work, range(frozen.QUEUES)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', choices=peers.ENGINES, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--run', type=Path)
    action.add_argument('--publish', type=Path)
    parser.add_argument('--output', type=Path, default=frozen.PUBLIC)
    args = parser.parse_args()
    if args.engine == 'highs':
        highs(args.run or args.publish, args.output if args.publish else None)
    elif args.run:
        frozen.run(args.run)
    else:
        frozen.publish(args.publish, args.output)
