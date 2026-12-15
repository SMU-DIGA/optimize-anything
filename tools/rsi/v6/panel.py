"""Frozen v6 design. Only this parent process sees the reference values."""
from hashlib import sha256
from pathlib import Path
import gzip
import json
import urllib.request

from synthetic import cases

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PUBLIC = ROOT/'docs/rsi-v6'
MATCHED = ROOT/'docs/scaling/commercial/matched.jsonl'
REVISION = 'f1cc423067407d55d579c9c35fb01edf860dbc24'
CACHE = ROOT/'artifacts/rsi/v6-inputs'
ENGINES = ('v5', 'copt', 'v6', 'highs')
WALL, RESERVE = 10, .25


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), 'Duplicate JSON key')
    return obj


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def source(name):
    if name.startswith('netlib-'):
        return ('https://raw.githubusercontent.com/coin-or-tools/Data-Netlib/'
                + REVISION+'/'+name[7:]+'.mps.gz')
    return 'https://miplib.zib.de/WebData/instances/'+name+'.mps.gz'


def schedule(models):
    for repeat in range(4):
        # Rotate the order of models and balance first/last position within each model.
        for i, name in enumerate(sorted(models, key=lambda n: digest(f'{repeat}:{n}'.encode()))):
            group = models[name]['panel']
            engines = ('v5', 'v6') if group in ('sparse', 'dense') else ENGINES
            offset = (int(digest(name.encode())[:8], 16) + repeat) % len(engines)
            for position, engine in enumerate(engines[offset:]+engines[:offset], 1):
                yield name, repeat+1, position, engine


def design(public_inputs):
    with MATCHED.open() as f:
        old = json.loads(next(f))['models']
    models = {}
    for name, item in sorted(public_inputs.items()):
        netlib = name.startswith('netlib-')
        if name in old:
            reference = old[name]
            require(all(item[k] == reference[k] for k in item), f'Mismatched source {name}')
            models[name] = dict(reference, panel='netlib7' if netlib else 'mip4')
        else:
            require(netlib, 'Unknown public model')
            group = 'prior3' if name[7:] in ('afiro', 'sc50a', 'sc50b') else 'new17'
            models[name] = dict(item, panel=group)
    for name, n, raw, value in cases():
        models[name] = dict(cols=n, rows=n, panel=name.split('-')[0], mps_sha256=digest(raw),
                            reference=str(value), reference_tolerance=0)
    require(len(set(v['mps_sha256'] for v in models.values())) == len(models) == 91, 'Duplicate inputs')
    require(all(sum(m['panel'] == k for m in models.values()) == n for k, n in
                zip(('netlib7','mip4','prior3','new17','sparse','dense'), (7,4,3,17,30,30))), 'Wrong panel')
    return dict(models=models, revision=REVISION, compressed_bytes_at_most=12288,
                selection='All .mps.gz at or below 12 KiB in the pinned Netlib tree plus four prior MIPs.',
                primary='At least 4 additional exact optima on 17 additional Netlib LPs.',
                gates='At least 5 exact optima on the original 7 LPs. No lost stable proofs, checked points, '
                      'or worse worst-case OA objective. Every OA certificate must pass replay.',
                stable='All four runs per method. Count timeouts and import failures as unsolved.',
                wall_s=WALL, reserve_s=RESERVE, threads=1, feasibility=1e-6, mip_gap=0,
                repetitions=4, schedule_sha256=digest(encode(list(schedule(models)))))


def frozen():
    protocol = read(PUBLIC/'protocol.json')
    expected = {k:{f:v[f] for f in ('rows','cols','source_sha256','mps_sha256')}
                for k,v in protocol['models'].items() if 'source_sha256' in v}
    require(encode(design(expected)) == encode(protocol), 'Protocol mismatch')
    return protocol['models']


def inputs(models, cache, fetch=False, public=True):
    data = {name: raw for name, _, raw, _ in cases()}
    for name, meta in models.items():
        if name not in data:
            if not public:
                continue
            url = source(name)
            path = cache/url.rsplit('/',1)[1]
            if not path.exists() and fetch:
                with urllib.request.urlopen(url, timeout=30) as f:
                    compressed = f.read(2**21)
                require(digest(compressed) == meta['source_sha256'], f'Wrong download {name}')
                cache.mkdir(parents=True, exist_ok=True)
                with path.open('xb') as out:
                    out.write(compressed)
            compressed = path.read_bytes()
            require(digest(compressed) == meta['source_sha256'], f'Wrong source {name}')
            data[name] = gzip.decompress(compressed)
        require(digest(data[name]) == meta['mps_sha256'], f'Wrong model {name}')
    return data
