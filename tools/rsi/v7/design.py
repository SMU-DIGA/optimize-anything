"""Frozen MIPLIB screen, new integer scaling families and balanced serial schedule."""
import gzip
from hashlib import sha256
import json
from pathlib import Path
import urllib.request
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PUBLIC = ROOT/'docs/rsi-v7'
CACHE = ROOT/'artifacts/rsi/v7-inputs'
sys.path.insert(0, str(HERE.parent))
from v7.generated import cases, FAMILIES, SIZES
from v7.mps import parse, require

ENGINES = ('v6','copt','v7','highs')
OA = ('v6','v7')
WALL, RESERVE = 10, .25
EXTRA = {
    'markshare2': '8b1ea0bee5d89f3247cfbf6fd5fbd1234ea48e1d7081a8b7fbd827602b4b8914',
    'pk1': '6c64530538b254a8ae648f8f8f188847366ae52da560fdec0ad290c642973ba0',
}


def digest(data):
    return sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), 'Duplicate field')
    return result


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def sources():
    return {**{k:s['source_sha256'] for k,s in read(ROOT/'docs/rsi-v6/protocol.json')['models'].items()
               if s['panel'] == 'mip4'}, **EXTRA}


def inputs(cache=CACHE, fetch=False, public=True):
    data = dict(cases())
    for name, sha in sources().items() if public else []:
        path = cache/(name+'.mps.gz')
        if not path.is_file() and fetch:
            with urllib.request.urlopen('https://miplib.zib.de/WebData/instances/'+path.name, timeout=30) as f:
                raw = f.read(2**20)
            require(digest(raw)==sha, 'Download hash mismatch')
            cache.mkdir(exist_ok=True, parents=True)
            with path.open('xb') as out:
                out.write(raw)
        raw = path.read_bytes()
        require(digest(raw)==sha, 'MIPLIB input mismatch')
        data[name] = gzip.decompress(raw)
    return data


def schedule(models):
    for repeat in range(4):
        for name in sorted(models, key=lambda n: digest(f'v7-{repeat}-{n}'.encode())):
            group = ENGINES if models[name]['family']=='public' else OA
            offset = (repeat+int(digest(name.encode())[:8],16)) % len(group)
            for order,engine in enumerate(group[offset:]+group[:offset], 1):
                yield name, repeat+1, order, engine


def spec(name, raw, src):
    p = parse(raw)
    return dict(family='public' if name in src else name.split('-')[0], cols=len(p['names']),
                rows=len(p['rows']), discrete=sum(p['integer']), mps_sha256=digest(raw))


def protocol(models):
    return dict(models=models, sources=sources(), wall_s=WALL, reserve_s=RESERVE, threads=1,
                feasibility=1e-6, mip_gap=0, repetitions=4,
                schedule_sha256=digest(encode(list(schedule(models)))),
                public='All MIPLIB 2017 benchmark cases with at most 128 columns and 256 rows. Development only.',
                primary='On 60 generated cases add at least 8 exact optima and 20 finite verified intervals including optima.',
                gates='All four attempts must pass. No lost stable OA point, exact optimum or worse worst-case OA objective. '
                      'On six public cases improve at least two existing objectives and prove one optimum. Replay all OA proofs.')


def frozen(data):
    config = read(PUBLIC/'protocol.json')
    models = config['models']
    require(config == protocol(models), 'Protocol changed')
    src = sources()
    require(len(src)==6 and set(models)==set(src)|{k for k,_ in cases()}
            and len({m['mps_sha256'] for m in models.values()}) == len(models) == 66, 'Panel changed')
    require(all(spec(k,v,src) == models[k] for k,v in data.items()), 'Input mismatch')
    return models


if __name__ == '__main__':
    src = sources()
    payload = protocol({k:spec(k,v,src) for k,v in inputs().items()})
    with (PUBLIC/'protocol.json').open('xb') as out:
        out.write(encode(payload)+b'\n')
