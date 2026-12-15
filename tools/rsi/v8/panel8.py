"""Pre-specified packing holdout, old controls and MIPLIB regression schedule."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent/'v7')]
from v7 import design
from v7.generated import _instance, SIZES, SEEDS
from v7.design import CACHE, ROOT, WALL, RESERVE, digest, encode, read, require

PUBLIC = ROOT/'docs/rsi-v8'
ENGINES = ('v7', 'v8')
NEW_SEEDS = range(8101, 8105)
REPEATS = 4
MIN_GAIN = 4


def panels():
    return {
        'fresh': [f'packing-{n}-{s}' for n in SIZES for s in NEW_SEEDS],
        'regression': [f'packing-{n}-{s}' for n in SIZES for s in SEEDS],
        'controls': [f'{k}-{n}-{SEEDS.start}' for k in ('cover', 'residual') for n in SIZES],
        'public': sorted(design.sources()),
    }


def inputs(cache=CACHE, fetch=False, public=True):
    original = design.inputs(cache, fetch, public)
    design.frozen(original)
    data = {name:original[name] for key, names in panels().items() if key != 'fresh'
            for name in names if public or key != 'public'}
    for size in SIZES:
        for seed in NEW_SEEDS:
            data[f'packing-{size}-{seed}'] = _instance('packing', size, seed)
    return data


def schedule(models):
    """Change problem order per repetition and put each solver first twice."""
    for repeat in range(REPEATS):
        for name in sorted(models, key=lambda k: digest(f'v8-{repeat}-{k}'.encode())):
            reverse = (repeat + int(digest(name.encode())[:8], 16)) % 2
            for order, engine in enumerate(ENGINES[::-1] if reverse else ENGINES, 1):
                yield name, repeat+1, order, engine


def protocol(data):
    previous = read(design.PUBLIC/'protocol.json')['models']
    sources = design.sources()
    models = {}
    for panel, names in panels().items():
        for name in names:
            spec = (design.spec(name, data[name], sources) if panel == 'fresh' else previous[name])
            models[name] = dict(spec, panel=panel)
    hashes = {m['mps_sha256'] for m in models.values()}
    old = {m['mps_sha256'] for m in previous.values()}
    require(len(hashes) == len(models) == 56 and len(hashes - old) == 20, 'Overlapping panel')
    require(all(design.spec(k, raw, sources) == {f:x for f,x in models[k].items() if f != 'panel'}
                for k, raw in data.items()), 'Changed input')
    return dict(models=models, sources=sources, wall_s=WALL, reserve_s=RESERVE, threads=1,
                engines=list(ENGINES), repetitions=REPEATS, feasibility=1e-6,
                schedule_sha256=digest(encode(list(schedule(models)))),
                primary='Fresh packing only. At least four additional proven optima on 20 new cases.',
                min_gain=MIN_GAIN,
                regression='All 20 prior packing cases, one prior cover and residual per size and '
                           'the six MIPLIB development cases. No new commercial comparison.',
                gates='Across all 56 cases preserve each checked point, certified bound and exact '
                      'optimum. Do not worsen the worst objective or the weakest lower bound. '
                      'Count a result only if all four attempts pass. Replay all OA proofs.')


def frozen(data):
    config = read(PUBLIC/'protocol.json')
    require(encode(config) == encode(protocol(data)), 'Protocol changed')
    return config['models']


def source_hashes():
    paths = [HERE/f'{n}.py' for n in ('run', 'panel8', 'worker', 'search', 'verify')]
    paths.append(PUBLIC/'protocol.json')
    return {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in paths}


if __name__ == '__main__':
    payload = protocol(inputs())
    with (PUBLIC/'protocol.json').open('xb') as out:
        out.write(encode(payload)+b'\n')
