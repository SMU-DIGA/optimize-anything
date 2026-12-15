"""Peer solvers on every public model timed by the latest research versions.

HiGHS and COPT attempt the 98 Netlib LPs of round 16 and the 64 MIPLIB models of round 19 under
the same limits. Each attempt is one cold process. peers_report.py compares the answers with
references after timing.
"""
import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
from importlib.metadata import distributions
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from time import monotonic

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PUBLIC = ROOT/'docs/peers'
BENCH = ROOT/'docs/benchmarks'
CACHE = ROOT/'artifacts/benchmarks'
ENGINES = ('highs', 'copt')
PACKAGES = dict(highs=('highspy', '1.10.0'), copt=('coptpy', '9.0.1'))
LIBRARIES = dict(highs=ROOT/'artifacts/architecture/highspy', copt=ROOT/'artifacts/matched/libs')
OURS = dict(lp=('v16', 'docs/rsi-v16/results.csv'), mip=('v19', 'docs/rsi-v19/results.csv'))
REPEATS = dict(lp=2, mip=3)
SIZES = dict(lp=98, mip=64)
SOURCES = ('tools/benchmarks/peers.py', 'tools/benchmarks/peers_worker.py')
WALL, RESERVE = 10, 0.5


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def encode(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()


def decode(data):
    def unique(items):
        obj = dict(items)
        require(len(obj) == len(items), 'Duplicate JSON key')
        return obj
    return json.loads(data, object_pairs_hook=unique)


def table(path):
    with Path(path).open(newline='') as stream:
        return list(csv.DictReader(stream))


def models():
    """Exactly the models the latest versions timed, with the pinned input digests."""
    out = {}
    for family, (version, path) in OURS.items():
        catalog = {r['name']: r for r in table(BENCH/f'{family}.csv')}
        for row in table(ROOT/path):
            if row['engine'] != version:
                continue
            entry = catalog[row['name']]
            require(entry['sha256'] == row['sha256'] and (family, row['name']) not in out, 'Changed panel')
            out[family, row['name']] = dict(family=family, name=row['name'], sha256=entry['sha256'],
                                            variables=int(entry['variables']),
                                            constraints=int(entry['constraints']))
    require(Counter(family for family, _ in out) == SIZES, 'Unexpected panel size')
    return out


def schedule(data):
    for repeat in range(max(REPEATS.values())):
        keys = [key for key in data if repeat < REPEATS[key[0]]]
        for key in sorted(keys, key=lambda key: digest(encode([repeat, *key]))):
            flip = (int(digest(encode(list(key))), 16) + repeat) % 2
            for position, engine in enumerate(ENGINES[::-1] if flip else ENGINES):
                yield dict(family=key[0], name=key[1], repeat=repeat, position=position, engine=engine)


def protocol(data):
    sequence = list(schedule(data))
    return dict(
        purpose='Peer measurements for the evaluation scorecard. Not an official ranking and not an RSI round.',
        panel='All 98 pinned Netlib LPs timed by v16 and all 64 MIPLIB 2017 models timed by v19. No exclusions. '
              'Models refused by the size-limited COPT mode stay in the denominator as license_limit.',
        engines=dict(highs='highspy 1.10.0', copt='coptpy 9.0.1 without a license file, in its size-limited mode'),
        limits=dict(threads=1, wall_s=WALL, worker_reserve_s=RESERVE, repetitions=REPEATS),
        settings='Feasibility and integrality tolerances 1e-6. Relative and absolute MIP gap 0. Default '
                 'algorithms otherwise. No warm starts, reference values or tuning.',
        order='Serial cold processes. Repeat 0..2, then SHA-256 of compact JSON [repeat,family,name]. Engine '
              'order alternates with the model digest and the repeat. LPs have two repeats and MIPs three, '
              'as in v16 and v19.',
        timing='Seconds from process launch, including interpreter start and model reading. First solution is '
               'the first incumbent seen by a solver callback. Target is the first callback or the return '
               'where (U-L)/max(1,abs(U)) <= 1% on reported bounds. Proof is the return with an optimal '
               'status. Input staging is excluded. One 10 s cap includes shutdown. Callback overhead counts '
               'against the peer.',
        evidence='Objectives and bounds are reported floating-point values. Nothing is replayed exactly, so no '
                 'peer result is a certificate. References are compared after timing: the exact v16 objective '
                 'for LPs and the MIPLIB v38 status and value recorded by v19.',
        comparison='v16 and v19 were timed in their own earlier sessions. Peers ran later in a separate '
                   'session. Compare outcomes within the shared 10 s limit. Treat time ratios as indicative.',
        report='Every repeat is required. Take the worst objective, the weakest bound and the median time per '
               'model. Include every model in the denominator.',
        catalogs={family: digest((BENCH/f'{family}.csv').read_bytes()) for family in OURS},
        latest={version: digest((ROOT/path).read_bytes()) for version, path in OURS.values()},
        panel_sha256=digest(encode(list(data.values()))),
        schedule_sha256=digest(encode(sequence)), attempts=len(sequence),
        source={name: digest((ROOT/name).read_bytes()) for name in SOURCES})


def frozen():
    data = models()
    require(encode(protocol(data)) + b'\n' == (PUBLIC/'protocol.json').read_bytes(),
            'Peer protocol or its inputs have changed')
    return data


def installed(engine):
    package, expected = PACKAGES[engine]
    found = {d.metadata['Name']: d.version for d in distributions(path=[str(LIBRARIES[engine])])}
    require(found.get(package) == expected, f'Expected {package} {expected}')
    return expected


def stage(data, cache, directory):
    paths = {}
    for key, model in data.items():
        family, name = key
        raw = ((cache/'lp'/f'{name}.mps').read_bytes() if family == 'lp' else
               gzip.decompress((cache/'mip'/f'{name}.mps.gz').read_bytes()))
        require(digest(raw) == model['sha256'], f'Changed input {name}')
        paths[key] = directory/family/f'{name}.mps'
        paths[key].parent.mkdir(parents=True, exist_ok=True)
        paths[key].write_bytes(raw)
    return paths


def attempt(engine, path, scratch):
    out = scratch/'result.json'
    out.unlink(missing_ok=True)
    env = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'}
    env['PYTHONPATH'] = str(LIBRARIES[engine])
    start = monotonic()
    command = [sys.executable, str(HERE/'peers_worker.py'), engine, str(path), repr(start),
               repr(start + WALL - RESERVE), str(out)]
    try:
        code = subprocess.run(command, cwd=scratch, env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=WALL).returncode
    except subprocess.TimeoutExpired:
        return dict(status='wall_limit', elapsed_s=monotonic() - start)
    elapsed = monotonic() - start
    if code or not out.is_file():
        return dict(status='error', elapsed_s=elapsed)
    return dict(decode(out.read_bytes()), elapsed_s=elapsed)


def run(cache, directory):
    data = frozen()
    directory.mkdir(parents=True)
    meta = dict(platform=platform.platform(), python=platform.python_version(),
                packages={PACKAGES[e][0]: installed(e) for e in ENGINES},
                protocol=digest((PUBLIC/'protocol.json').read_bytes()),
                source={name: digest((ROOT/name).read_bytes()) for name in SOURCES})
    (directory/'run.json').write_bytes(encode(meta) + b'\n')
    paths = stage(data, cache, directory/'inputs')
    scratch = directory/'scratch'
    scratch.mkdir()
    sequence = list(schedule(data))
    with (directory/'trials.jsonl').open('xb') as journal:
        for index, item in enumerate(sequence, 1):
            key = item['family'], item['name']
            result = attempt(item['engine'], paths[key], scratch)
            journal.write(encode(dict(item, sha256=data[key]['sha256'], result=result)) + b'\n')
            journal.flush()
            if index % 50 == 0 or index == len(sequence):
                print(f'{index}/{len(sequence)}', flush=True)


def validate(trials, data):
    sequence = list(schedule(data))
    require(len(trials) == len(sequence), 'Incomplete peer journal')
    for trial, item in zip(trials, sequence):
        key = item['family'], item['name']
        require({k: trial[k] for k in item} == item and trial['sha256'] == data[key]['sha256']
                and isinstance(trial['result'].get('status'), str), 'Unexpected peer attempt')
    return trials


def archive():
    """Validated public journal for the report and the checks."""
    data = frozen()
    meta = decode((PUBLIC/'run.json').read_bytes())
    require(meta['protocol'] == digest((PUBLIC/'protocol.json').read_bytes())
            and meta['source'] == {name: digest((ROOT/name).read_bytes()) for name in SOURCES},
            'Peer run does not match the frozen protocol')
    lines = gzip.decompress((PUBLIC/'trials.jsonl.gz').read_bytes()).splitlines()
    return data, validate([decode(line) for line in lines], data)


def publish(directory):
    data = frozen()
    raw = (directory/'trials.jsonl').read_bytes()
    validate([decode(line) for line in raw.splitlines()], data)
    with (PUBLIC/'trials.jsonl.gz').open('wb') as stream:
        with gzip.GzipFile(filename='', mode='wb', fileobj=stream, mtime=0) as packed:
            packed.write(raw)
    (PUBLIC/'run.json').write_bytes((directory/'run.json').read_bytes())
    archive()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--freeze', action='store_true', help='Write the protocol before any attempt')
    group.add_argument('--run', type=Path, metavar='DIR', help='Time every attempt into a new directory')
    group.add_argument('--publish', type=Path, metavar='DIR', help='Copy a finished journal to docs/peers')
    group.add_argument('--check', action='store_true', help='Validate the public journal')
    parser.add_argument('--cache', type=Path, default=CACHE)
    args = parser.parse_args()
    if args.freeze:
        PUBLIC.mkdir(parents=True, exist_ok=True)
        with (PUBLIC/'protocol.json').open('xb') as out:
            out.write(encode(protocol(models())) + b'\n')
    elif args.run:
        run(args.cache, args.run.resolve())
    elif args.publish:
        publish(args.publish.resolve())
    else:
        print('Peer journal matches the frozen protocol:', len(archive()[1]), 'attempts')
