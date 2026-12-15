"""Exploratory post-hoc stress panel. This cannot change the v10 primary result."""
import argparse
import gzip
import json
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v10 import audit
from v10.panel10 import (HERE, OA, PUBLIC as PRIMARY, REPEATS, RESERVE, ROOT, WALL,
                         _entry, design, digest, encode, read, require, schedule, source_hashes)

PUBLIC = PRIMARY/'stress'
SIZES = (24, 32, 40, 56, 72)
SEEDS = range(10201, 10205)


def instance(n, seed):
    """Sample width-six rows, conditioned on every column appearing."""
    rng = Random(f'v10-stress-{n}-{seed}')
    columns = range(n+8)
    while True:
        rows = [set(rng.sample(columns, 6)) for _ in range(n)]
        if len(set.union(*rows)) == len(columns):
            break
    lines = ['NAME          TEST', 'ROWS', ' N  COST']
    lines.extend(f' G  R{i}' for i in range(n))
    lines.extend(['COLUMNS', "    MARK0000  'MARKER'                 'INTORG'"])
    for j in columns:
        if j == n:
            lines.append("    MARK0001  'MARKER'                 'INTEND'")
        lines.append(_entry(f'X{j}', 'COST', 1))
        for i, support in enumerate(rows):
            if j in support:
                lines.append(_entry(f'X{j}', f'R{i}', 1))
    lines.append('RHS')
    lines.extend(_entry('B', f'R{i}', 2) for i in range(n))
    lines.append('BOUNDS')
    lines.extend(' UP ' + _entry('BND', f'X{j}', 1)[4:] for j in columns)
    return ('\n'.join([*lines, 'ENDATA', ''])).encode('ascii')


def inputs():
    return {f'sparse-{n}-{seed}':instance(n, seed) for n in SIZES for seed in SEEDS}


def protocol(data):
    models = {n:dict(design.spec(n, raw, {}), panel='stress') for n,raw in data.items()}
    previous = read(PRIMARY/'protocol.json')['models']
    hashes = {m['mps_sha256'] for m in models.values()}
    require(len(hashes) == len(models) == 20 and hashes.isdisjoint(
            m['mps_sha256'] for m in previous.values()), 'Repeated cases')
    return dict(models=models, engines=list(OA), repetitions=REPEATS, threads=1, feasibility=1e-6,
                wall_s=WALL, reserve_s=RESERVE, schedule_sha256=digest(encode(list(schedule(models)))),
                v10=source_hashes(), post_hoc=True,
                design='After observing primary saturation. Separate exploratory data only. '
                       'Eight continuous columns, n binary, all in [0,1], unit costs. '
                       'n uniform width-six multicover rows with demand two. Resample complete '
                       'matrices until every column occurs. No tuning on these seeds.',
                scoring='All four attempts for proof credit, largest checked objective and weakest '
                        'verified lower bound. PAR-2 charges 20 seconds per unproved attempt. '
                        'No new pass threshold. No change to the primary gate.')


def frozen(data):
    config = read(PUBLIC/'protocol.json')
    require(encode(config) == encode(protocol(data)), 'Stress protocol changed')
    return config['models']


def hashes():
    paths = [HERE/'stress.py', HERE/'audit.py', PUBLIC/'protocol.json']
    return {str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in paths}


def run(args):
    from v10 import run as runner
    data = inputs()
    models = frozen(data)
    build = args.build.resolve()
    info = dict(runner.identity(build), stress=hashes())
    dest = args.output
    dest.mkdir(exist_ok=False, parents=True)
    (dest/'run.json').write_bytes(encode(info)+b'\n')
    seen = set()
    with gzip.GzipFile(str(dest/'proofs.jsonl.gz'), mode='xb', mtime=0) as archive, \
            gzip.GzipFile(str(dest/'trials.jsonl.gz'), mode='xb', mtime=0) as log:
        for i, (name, repeat, position, engine) in enumerate(schedule(models), 1):
            with TemporaryDirectory() as tmp:
                path = Path(tmp).resolve()/'model.mps'
                path.write_bytes(data[name])
                record = runner.attempt(engine, path, build)
                require(path.read_bytes() == data[name], 'Changed input')
                runner.validate(record, engine, models[name], path, build, archive, seen)
                log.write(encode(dict(name=name, repeat=repeat, position=position, engine=engine,
                                      mps_sha256=models[name]['mps_sha256'], **record))+b'\n')
            if i%16 == 0:
                log.flush()
                print(i, 'attempts', len(seen), 'distinct proofs', flush=True)
    require(dict(runner.identity(build), stress=hashes()) == info, 'Changed run sources')


def replay(directory, models, data, checker=None, points=False):
    require(read(directory/'run.json')['stress'] == hashes(), 'Changed stress sources')
    require(models == frozen(data), 'Stress model substitution')
    return audit.replay(directory, models, data, checker, points)


def score(models, groups):
    result, table = audit.paired(models, groups, {'stress':SIZES})
    block = result['stress']
    gain = block['v10']['proved'] - block['v8']['proved']
    return dict(result, post_hoc=True, additional=dict(proved=gain)), table


def check(args):
    data = inputs()
    models = frozen(data)
    result, table = score(models, replay(args.directory, models, data, args.checker, args.points))
    result['files'] = {f:digest((args.directory/f).read_bytes()) for f in audit.FILES}
    summary = (json.dumps(result, sort_keys=True, indent=2)+'\n').encode()
    for name, body in [('summary.json', summary), ('results.csv', table)]:
        path = args.directory/name
        if args.write:
            with path.open('xb') as out:
                out.write(body)
        else:
            require(path.read_bytes() == body, 'Stale score '+name)
    print('Post-hoc only. Additional optima:', result['additional']['proved'])
    print('Full replay:', bool(args.checker and args.points))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='action', required=True)
    modes.add_parser('freeze')
    p = modes.add_parser('run')
    p.add_argument('--build', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p = modes.add_parser('audit')
    p.add_argument('--directory', type=Path, default=PUBLIC)
    p.add_argument('--checker', type=Path)
    p.add_argument('--points', action='store_true')
    p.add_argument('--write', action='store_true')
    args = parser.parse_args()
    if args.action == 'freeze':
        payload = protocol(inputs())
        with (PUBLIC/'protocol.json').open('xb') as out:
            out.write(encode(payload)+b'\n')
    elif args.action == 'run':
        run(args)
    else:
        check(args)


if __name__ == '__main__':
    main()
