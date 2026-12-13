#!/usr/bin/env python3
"""Paired v3/v4 MPS runs on the frozen matched panel, or offline journal audit.

--check needs only the JSONL. Adding --mips and --netlib also repeats each
conversion and point check without solving. Elapsed times and certificate
bundles cannot be reconstructed from a journal of hashes and primal points.
"""
import argparse
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory

if __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from matched import (RESERVE, WALL, WORKER, attempt, benchmark_mps, encode,
                     fixtures, inputs, verify)
from matched_check import TOLERANCE, check_point
from matched_replay import (RAW_DIGEST, audit_record, digest, finite,
                            matches_reference, require, unique)


ENGINES = ('v3', 'v4')
SETTINGS = dict(threads=1, wall_s=WALL, reserve_s=RESERVE, feasibility=float(TOLERANCE), mip_gap=0)
OPTIONS = {'v3': False, 'v4': True}
CODE = dict(worker=WORKER, runner=Path(__file__), importer=Path(benchmark_mps.__file__),
            point_check=WORKER.with_name('matched_check.py'), matched=WORKER.with_name('matched.py'))


def schedule(names):
    # Each version runs first twice on every model, with adjacent pairs.
    for repeat in range(4):
        for index, name in enumerate(names):
            engines = ENGINES if (repeat + index) % 2 == 0 else ENGINES[::-1]
            for order, engine in enumerate(engines, 1):
                yield name, repeat + 1, order, engine


def metadata(meta):
    require(all(finite(meta[k]) and meta[k] == v for k, v in SETTINGS.items()), 'Unexpected test settings')
    require(meta['positive_cost_box'] == OPTIONS and
            all(type(v) is bool for v in meta['positive_cost_box'].values()), 'Wrong importer settings')
    require(set(meta['solvers']) == {'highspy'} and
            all(isinstance(s, str) and s.strip() for s in (meta['platform'], meta['python'],
                                                          meta['solvers']['highspy'])), 'Missing versions')
    hashes = meta['sha256']
    require(set(hashes) == {*ENGINES, 'checker', *CODE} and all(map(digest, hashes.values())) and
            len(set(hashes.values())) == len(hashes), 'Invalid hashes')
    models = meta['models']
    raw = {}
    for name, _, n, m, ref, tol, source in fixtures(Path(), Path()):
        model = models[name]
        raw[name] = model['mps_sha256']
        require(model == dict(cols=n, rows=m, reference=ref, reference_tolerance=tol,
                              source_sha256=source, mps_sha256=raw[name]), f'Wrong fixture for {name}')
    require(list(models) == list(raw) and sha256(encode(raw)).hexdigest() == RAW_DIGEST,
            'Unexpected model set or raw MPS hashes')
    return schedule(raw)


def replay(records, models, raw):
    """Repeat both import paths, including failed imports, and recheck raw points."""
    with TemporaryDirectory() as tmp:
        for name, data in raw.items():
            path = Path(tmp) / (name + '.mps')
            path.write_bytes(data)
            model = models[name]
            for engine in ENGINES:
                try:
                    converted = benchmark_mps.load_mps(data, name, expanded_lp=name.startswith('netlib-'),
                                                       positive_cost_box=OPTIONS[engine])
                    input_hash = sha256(encode(converted)).hexdigest()
                    error = None
                except ValueError as exc:
                    input_hash, error = None, str(exc)
                for r in records:
                    if (r['name'], r['engine']) != (name, engine):
                        continue
                    if 'converted_sha256' in r:
                        require(r['converted_sha256'] == input_hash, f'{engine} input changed for {name}')
                    if r['status'] == 'import_error':
                        require(r['reason'] == error, f'{engine} import failure changed for {name}')
                    if 'point' not in r:
                        continue
                    try:
                        check = check_point(path, r['point'], r['objective'], model['reference'])
                    except ValueError as exc:
                        require(r.get('rejected') == str(exc), f'Unexpected rejection for {name}: {exc}')
                        continue
                    if model['reference_tolerance'] > float(TOLERANCE):
                        check['reference_hit'] = matches_reference(check['checked_objective'], model)
                    require(all(r.get(k) == v for k, v in check.items()), f'Point replay mismatch for {name}')


def validate(path, mips=None, netlib=None):
    require((mips is None) == (netlib is None), 'Provide both original input directories')
    line = 1
    try:
        with Path(path).open(encoding='utf-8') as f:
            meta = json.loads(f.readline(), object_pairs_hook=unique)
            expected = metadata(meta)
            records, converted = [], {e: {} for e in ENGINES}
            for line, (text, slot) in enumerate(zip(f, expected, strict=True), 2):
                r = json.loads(text, object_pairs_hook=unique)
                require((r['name'], r['repeat'], r['order'], r['engine']) == slot
                        and type(r['repeat']) is int and type(r['order']) is int, 'Out of sequence')
                # Both use the OA evidence contract. Conversion consistency is per version.
                audit_record(r, meta['models'][r['name']], converted[r['engine']],
                             allow_arithmetic_incumbent=r['engine'] == 'v4')
                records.append(r)
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError) as exc:
        raise ValueError(f'Invalid round 4 journal at line {line}: {exc}') from exc
    if mips is not None:
        raw, models = inputs(Path(mips), Path(netlib))
        require(models == meta['models'], 'Raw input hashes differ')
        replay(records, models, raw)
    return meta, records


def run(args):
    build = args.build.resolve()
    binaries = {engine: build / (engine + '-oa') for engine in ENGINES}
    binaries['checker'] = build / 'oa-check-all'

    def hashes():
        return {k: sha256(p.read_bytes()).hexdigest() for k, p in {**binaries, **CODE}.items()}

    frozen = hashes()
    manifest = json.loads((build / 'manifest.json').read_text(), object_pairs_hook=unique)
    expected = {**manifest.get('defaults', {}), **manifest['binaries']}
    require(manifest['version'] == 'v4' and
            all(frozen[k] == expected.get(p.name) for k, p in binaries.items()),
            'Need a verified v4 --with-defaults build')
    data, models = inputs(args.mips, args.netlib)
    meta = dict(**SETTINGS, positive_cost_box=OPTIONS, solvers={'highspy': version('highspy')},
                sha256=frozen, platform=platform.platform(), python=platform.python_version(), models=models)
    slots = metadata(meta)
    with args.output.open('x', encoding='utf-8') as f:
        print(json.dumps(meta), file=f, flush=True)
        for name, repeat, order, engine in slots:
            with TemporaryDirectory() as tmp:
                path = Path(tmp).resolve() / (name + '.mps')
                path.write_bytes(data[name])
                record = dict(name=name, repeat=repeat, order=order, engine=engine,
                              **attempt(path, engine, binaries))
                require(path.read_bytes() == data[name], 'Source model was modified')
                verify(record, models[name], path, binaries['checker'])
                print(json.dumps(record, allow_nan=False), file=f, flush=True)
                print(name, repeat, engine, record['status'], record.get('checked_objective', '-'),
                      round(record['elapsed_s'], 3), record.get('rejected', ''), flush=True)
        require(hashes() == frozen, 'Executable or benchmark code changed during measurement')
    validate(args.output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', type=Path, metavar='JOURNAL')
    mode.add_argument('--build', type=Path)
    for arg in ('mips', 'netlib', 'output'):
        parser.add_argument('--' + arg, type=Path)
    args = parser.parse_args()
    if args.check:
        if args.output or (args.mips is None) != (args.netlib is None):
            parser.error('--check accepts only an optional --mips and --netlib pair')
        _, rows = validate(args.check, args.mips, args.netlib)
        print(f'Checked {len(rows)} attempts.')
        if args.mips:
            print("Replayed", sum('point' in r for r in rows), "points including",
                  sum('rejected' in r for r in rows), "rejections.")
    else:
        if not (args.mips and args.netlib and args.output):
            parser.error('--build requires --mips, --netlib and --output')
        run(args)
