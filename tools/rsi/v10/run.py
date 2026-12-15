"""Run v8 and v10 serially. Compare to COPT and HiGHS on the public cases."""
import argparse
import gzip
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v10.panel10 import (CACHE, OA, PEERS, digest, encode, frozen, inputs,
                         panel8, read, require, schedule, source_hashes)
from v8 import run as baseline
from v7 import run as matched
from v7.mps import parse


def identity(build):
    meta = baseline.identity(build)
    require(meta['v8'] == read(panel8.PUBLIC/'run.json')['v8'], 'Changed v8 baseline')
    return dict(meta, v10=source_hashes())


def attempt(engine, path, build):
    if engine in PEERS:
        return matched.attempt(engine, path, build)
    require(engine in OA, 'Unknown engine')
    return baseline.attempt(engine, path, build)


def validate(r, engine, spec, path, build, archive, seen):
    if r.get('route') != 'tree':
        # v8 and v10 share the original packing, LP and residual proof rules.
        return baseline.validate(r, 'v8' if engine in OA else engine,
                                 spec, path, build, archive, seen)
    from v10.verify import verify
    start = monotonic()
    proof = r.pop('proof')
    require(engine == 'v10' and proof['rule'] == 'tree' and 'bundle' not in r, 'Wrong tree route')
    p = parse(path.read_bytes())
    objective, lower = verify(p, proof)
    require(r['objective'] == str(objective) and r['lower'] == str(lower)
            and r['point'] == dict(zip(p['names'], proof['point'], strict=True))
            and r['claim'] == ('exact_optimal' if objective == lower else 'certified_interval'),
            'Inconsistent tree result')
    payload = encode(proof)
    sha = r['proof_sha256'] = digest(payload)
    if sha not in seen:
        archive.write(payload+b'\n')
        seen.add(sha)
    matched.v6.validate(r, spec, path, build, archive, seen)
    require('rejected' not in r, 'Rejected tree point')
    r['check_s'] = monotonic()-start


def run(args):
    data = inputs(args.cache, args.fetch)
    models = frozen(data)
    build = args.build.resolve()
    info = identity(build)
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
                record = attempt(engine, path, build)
                require(path.read_bytes() == data[name], 'Changed input')
                validate(record, engine, models[name], path, build, archive, seen)
                log.write(encode(dict(name=name, repeat=repeat, position=position, engine=engine,
                                      mps_sha256=models[name]['mps_sha256'], **record))+b'\n')
            if i%16 == 0:
                log.flush()
                print(i, 'attempts', len(seen), 'distinct proofs', flush=True)
    require(identity(build) == info, 'Changed run sources')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--fetch', action='store_true')
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args())
