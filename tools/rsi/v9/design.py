"""Freeze the v9 bounded LP trial before benchmarking."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT, PUBLIC = HERE.parents[2], HERE.parents[2] / 'docs/rsi-v9'
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / 'v6'))
from v6 import panel
from panel import CACHE, WALL, RESERVE, digest, encode, read, require
from v9.generated import cases

OA = ('v6', 'v9')
ENGINES = ('v6', 'copt', 'v9', 'highs')


def schedule(models):
    for repeat in range(4):
        for name in sorted(models, key=lambda n: digest(f'{repeat}:{n}'.encode())):
            engines = ENGINES if name.startswith('netlib-') else OA
            offset = (int(digest(name.encode())[:8], 16) + repeat) % len(engines)
            for pos, engine in enumerate(engines[offset:] + engines[:offset], 1):
                yield name, repeat + 1, pos, engine


def design():
    models = {n: m for n, m in panel.frozen().items() if n.startswith('netlib-')}
    require(len(models) == 27, 'Expected v6 LP panel')
    for name, family, n, raw, target in cases():
        models[name] = dict(panel=family, cols=n, rows=n, mps_sha256=digest(raw),
                            reference=str(target), reference_tolerance=0)
    require(len({m['mps_sha256'] for m in models.values()}) == len(models) == 87, 'Wrong panel')
    return dict(models=models, revision=panel.REVISION, selection='All 27 v6 Netlib LPs. All are regression cases.',
                primary='At least 42 of 60 new LPs proved, at least 12 more than v6, at least 16 per family.',
                regression='At least four more Netlib proofs. Retain all 18 historical v6 Netlib proofs.',
                gates='No lost stable proofs, points or worse checked objectives. All certificates must replay.',
                stable='Four of four. A failed import or timeout with no point earns zero.',
                wall_s=WALL, reserve_s=RESERVE, threads=1, repetitions=4, feasibility=1e-6,
                engines=dict(netlib=ENGINES, generated=OA),
                schedule_sha256=digest(encode(list(schedule(models)))))


def source_hashes():
    files = [HERE/(s+'.py') for s in ('run', 'worker', 'design', 'generated', 'bounded', 'check')]
    files.extend((PUBLIC/'protocol.json', ROOT/'tools/scaling/matched.py'))
    return {str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in files}


def frozen():
    protocol = read(PUBLIC / 'protocol.json')
    require(encode(protocol) == encode(design()), 'Protocol mismatch')
    return protocol['models']


def inputs(models, cache, fetch=False, public=True):
    data = {k: v for k, v in panel.inputs({n:m for n,m in models.items() if n.startswith('netlib-')},
                                         cache, fetch, public).items() if k in models}
    for name, _, _, raw, _ in cases():
        require(digest(raw) == models[name]['mps_sha256'], 'Wrong generated model')
        data[name] = raw
    return data


if __name__ == '__main__':
    import json
    with (PUBLIC / 'protocol.json').open('x') as stream:
        stream.write(json.dumps(design(), indent=2, sort_keys=True) + '\n')
