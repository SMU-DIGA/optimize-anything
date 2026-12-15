"""Joint v11/v12 MIPLIB screen. Keep all exclusions and related families visible."""
from collections import Counter
import csv
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PUBLIC = ROOT/'docs/rsi-v12'
BENCH = ROOT/'docs/benchmarks'
sys.path[:0] = [str(ROOT/'tools/benchmarks'), str(HERE.parent)]
from protocol import CACHE, decode, digest, encode, inventory, require

PROTOCOL = '36218426691ed25b50f0c4318016a6d4b697f48a1bedb7b2890cab7019631c1e'
ENGINES = ('v10', 'v11', 'v12')
SPLITS = ('held_out', 'related', 'regression')
WALL, RESERVE, REPEATS = 10, 0.5, 3


def screen():
    data = (PUBLIC/'protocol.json').read_bytes()
    require(digest(data) == PROTOCOL, 'Changed protocol')
    rules = decode(data)
    catalog, old = BENCH/'mip.csv', BENCH/'mip-diagnostics.csv'
    require(rules['limits'] == dict(threads=1, seconds=WALL, worker_reserve_s=RESERVE,
                                   repetitions=REPEATS)
            and digest(catalog.read_bytes()) == rules['catalog_sha256']
            and digest(old.read_bytes()) == rules['regression_sha256'], 'Changed panel')
    with old.open() as f:
        regression = {r['name'] for r in csv.DictReader(f)}
    out = {}
    with catalog.open() as f:
        for row in csv.DictReader(f):
            name = row['name']
            n, m = int(row['variables']), int(row['constraints'])
            group = ('outside' if n > 1024 or m > 2048 else
                     'regression' if name in regression else
                     'related' if name.startswith('neos') else 'held_out')
            out[name] = dict(name=name, family='mip', variables=n, constraints=m,
                             sha256=row['sha256'], split=group)
    require(Counter(r['split'] for r in out.values()) ==
            dict(regression=13, related=4, held_out=11, outside=212), 'Wrong split')
    return out


def schedule(models):
    names = sorted(n for n in models if models[n]['split'] != 'outside')
    for i, name in enumerate(names):
        for repeat in range(REPEATS):
            for position in range(len(ENGINES)):
                engine = ENGINES[(i + repeat + position) % len(ENGINES)]
                yield dict(name=name, repeat=repeat, position=position, engine=engine,
                           sha256=models[name]['sha256'])


def frozen():
    files = ['panel.py', 'worker.py', 'model.py', 'dual.py', 'verify.py', 'primal.py',
             'experiment.py', 'crosscheck.py']
    deps = [HERE/name for name in files] + [ROOT/'tools/benchmarks'/name for name in
                                          ('evidence.py', 'protocol.py', 'run.py')]
    return dict(source={**inventory(), **{str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in deps}},
                protocol=PROTOCOL, schedule=digest(encode(list(schedule(screen())))))
