"""Frozen mixed-variable holdouts, two packing controls and the v7 public screen."""
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from v8 import panel8
from v7 import design
from v7.design import CACHE, ROOT, WALL, RESERVE, digest, encode, read, require
from v7.generated import _entry

PUBLIC = ROOT/'docs/rsi-v10'
SIZES = {'fresh': (12, 16, 20, 24, 28), 'residual': (36, 48, 60)}
SEEDS = range(10101, 10105)
CONTROLS = ('packing-12-3101', 'packing-28-8103')
OA = ('v8', 'v10')
PEERS = ('copt', 'highs')
ENGINES = (OA[0], PEERS[0], OA[1], PEERS[1])
REPEATS = 4
MIN_GAIN = 4


def instance(panel, n, seed):
    """Generate a feasible mixed MPS without an objective target."""
    rng = Random(f'v10-{panel}-{n}-{seed}')
    rows = []
    if panel == 'fresh':
        costs = [1]*(n+4)
        for _ in range(n):
            k = rng.randint(3, len(costs)//2+1)
            support = rng.sample(range(len(costs)), k)
            rows.append(('G', [int(j in support) for j in range(len(costs))],
                         rng.randint(1, min(3, k-1))))
        # Force all four continuous variables to matter to at least one row.
        for j in range(len(costs)):
            if not any(a[j] for _, a, _ in rows):
                rng.choice(rows)[1][j] = 1
    elif panel == 'residual':
        costs = [0]*n + [1]*6
        selected = rng.sample(range(n), n//2)
        for i in range(6):
            a = [rng.randint(1, 99) for _ in range(n)] + [int(i == k) for k in range(6)]
            rows.append(('E', a, sum(a[j] for j in selected) + rng.randint(0, 20)))
    else:
        raise ValueError('Unknown panel')
    lines = ['NAME          TEST', 'ROWS', ' N  COST']
    lines.extend(f' {kind}  R{i}' for i, (kind, _, _) in enumerate(rows))
    lines.extend(['COLUMNS', "    MARK0000  'MARKER'                 'INTORG'"])
    for j, c in enumerate(costs):
        if j == n:
            lines.append("    MARK0001  'MARKER'                 'INTEND'")
        if c:
            lines.append(_entry(f'X{j}', 'COST', c))
        for i, (_, a, _) in enumerate(rows):
            if a[j]:
                lines.append(_entry(f'X{j}', f'R{i}', a[j]))
    lines.append('RHS')
    lines.extend(_entry('B', f'R{i}', b) for i, (_, _, b) in enumerate(rows))
    lines.append('BOUNDS')
    boxed = len(costs) if panel == 'fresh' else n
    lines.extend(' UP ' + _entry('BND', f'X{j}', 1)[4:] for j in range(boxed))
    return ('\n'.join([*lines, 'ENDATA', ''])).encode('ascii')


def generated():
    for panel, sizes in SIZES.items():
        family = 'multicover' if panel == 'fresh' else panel
        for n in sizes:
            for seed in SEEDS:
                yield panel, f'{family}-{n}-{seed}', n, seed


def inputs(cache=CACHE, fetch=False, public=True):
    old = panel8.inputs(cache, fetch, public)
    data = {name: old[name] for name in CONTROLS}
    if public:
        data.update({name: old[name] for name in design.sources()})
    data.update({name: instance(panel, n, seed) for panel, name, n, seed in generated()})
    return data


def schedule(models):
    """Balanced rotations by case. The model order also changes on each repetition."""
    for repeat in range(REPEATS):
        for name in sorted(models, key=lambda n: digest(f'v10-{repeat}-{n}'.encode())):
            group = ENGINES if models[name]['panel'] == 'public' else OA
            offset = (repeat + int(digest(name.encode())[:8], 16)) % len(group)
            for order, engine in enumerate(group[offset:] + group[:offset], 1):
                yield name, repeat+1, order, engine


def protocol(data):
    previous = read(panel8.PUBLIC/'protocol.json')['models']
    sources = design.sources()
    models = {n: dict(previous[n], panel='public' if n in sources else 'controls')
              for n in (*sources, *CONTROLS)}
    for panel, name, _, _ in generated():
        models[name] = dict(design.spec(name, data[name], sources), panel=panel)
    old = {m['mps_sha256'] for m in previous.values()}
    old.update(m['mps_sha256'] for m in read(design.PUBLIC/'protocol.json')['models'].values())
    hashes = {m['mps_sha256'] for m in models.values()}
    require(len(hashes) == len(models) == 40 and len(hashes-old) == 32, 'Overlapping panel')
    require(set(data) in (set(models), set(models)-set(sources)), 'Incomplete input set')
    require(all(design.spec(k, raw, sources) == {f:x for f,x in models[k].items() if f != 'panel'}
                for k, raw in data.items()), 'Changed input')
    return dict(models=models, sources=sources, wall_s=WALL, reserve_s=RESERVE, threads=1,
                engines=list(ENGINES), repetitions=REPEATS, feasibility=1e-6, mip_gap=0,
                schedule_sha256=digest(encode(list(schedule(models)))),
                primary='At least four additional proved optima on 20 fresh mixed multicover cases.',
                min_gain=MIN_GAIN,
                secondary='Report 12 fresh equality residual cases separately. Two prior packing controls.',
                public='All six v7 MIPLIB development cases. Require at least one strictly improved '
                       'worst objective or stronger weakest verified lower bound vs v8.',
                peers='Public only. Compare largest objective across four checked minimization runs, '
                      'absolute tolerance 1e-6. Label unpaired cases. Report numerical status separately.',
                gates='Require all four attempts for each endpoint. No loss of checked feasibility, '
                      'proof or lower bound, weaker minimum lower bound or higher maximum objective '
                      'vs v8 on any panel. Replay every OA proof.')


def frozen(data):
    config = read(PUBLIC/'protocol.json')
    require(encode(config) == encode(protocol(data)), 'Protocol changed')
    return config['models']


def source_hashes():
    names = ('run', 'panel10', 'worker', 'tree', 'verify', 'neighborhood')
    paths = [HERE/f'{n}.py' for n in names] + [PUBLIC/'protocol.json']
    return {str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in paths}


if __name__ == '__main__':
    payload = protocol(inputs())
    with (PUBLIC/'protocol.json').open('xb') as out:
        out.write(encode(payload)+b'\n')
