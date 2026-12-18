"""Cold, paired RSI diagnostics. The separate final_eval entry point owns all final results."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import gzip
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

from . import feedback_mps, feedback_native, feedback_research, final_runner
from .peers import ROOT, decode, encode, require

MANIFEST = ROOT / 'docs/benchmarks/feedback/protocol.json'
MANIFESTS = {38: MANIFEST, 120: MANIFEST.with_name('protocol-120.json')}
BANDS = ('small', 'medium', 'large')
SPLITS = {
    'lp': (3, 3, 3), 'milp': (4, 6, 8), 'knapsack': (3, 3, 3),
    'assignment': (2, 2, 2), 'facility': (2, 2, 2), 'set-cover': (2, 2, 2),
    'convex-qp': (3, 3, 3), 'nonconvex': (3, 3, 3), 'tsp': (3, 3, 3), 'cvrp': (3, 3, 3),
    'scheduling': (3, 6, 3), 'bbob': (6, 6, 6),
}
ENGINES = ('baseline', 'candidate')
WALL, REPEATS, QUEUES = 30, 2, 2


def adapters(count):
    if count == 38:
        return {'mps': feedback_mps, 'json': feedback_native, 'research': feedback_research}
    require(count == 120, 'Unknown feedback panel')
    from . import feedback_mps_v2, feedback_native_v2, feedback_research_v2
    return {'mps': feedback_mps_v2, 'json': feedback_native_v2, 'research': feedback_research_v2}


def check_split(cases):
    expected = {(track, band): n for track, counts in SPLITS.items()
                for band, n in zip(BANDS, counts, strict=True)}
    require(Counter((c['track'], c['size_band']) for c in cases) == expected,
            'Changed track or size allocation')
    for c in cases:
        require(c['difficulty'] in ('easy', 'medium', 'hard') and type(c['boundary']) is bool
                and c['size'] and c['reason'], 'Missing case rationale or size')
    require(all(any(c['track'] == t and c['size_band'] == b and not c['boundary']
                    for c in cases) for t, b in expected), 'Size group contains only limit probes')


def protocol(count=38):
    providers = adapters(count)
    research = providers['research']
    cases = [row for adapter in providers.values() for row in adapter.cases()]
    require(len({(c['suite'], c['name']) for c in cases}) == count == len(cases)
            == len({c['sha256'] for c in cases}), 'Duplicate or missing development input')
    if count == 120:
        check_split(cases)
    return dict(version='rsi-feedback-1' if count == 38 else 'rsi-feedback-2',
                development_only=True, publishable=False,
                wall_seconds=WALL, repeats=REPEATS, threads=1, queues=QUEUES,
                research_seeds=list(research.SEEDS), schedule_constructions=64,
                bbob_calls_per_dimension=100,
                research_methods={t: research.methods(t) for t in ('scheduling', 'bbob')},
                cases=cases)


def panel(scope, count=38, band=None):
    spec = protocol(count)
    require(encode(spec) == encode(decode(MANIFESTS[count].read_bytes())), 'Changed feedback protocol or inputs')
    rows = [c for c in spec['cases'] if scope in ('all', c['track'], c['format'])
            or (scope == 'cli' and c['format'] != 'research')]
    if band is not None:
        require(count == 120 and band in BANDS, 'Size selection requires the 120-case panel')
        rows = [c for c in rows if c['size_band'] == band]
    require(rows, 'Unknown or empty feedback scope')
    return rows


def prepare(count):
    from . import final_catalog
    rows = panel('all', count)
    providers = adapters(count)
    providers['mps'].prepare()
    if count == 120:
        providers['json'].prepare()
    final_catalog.verify('scheduling', download=True)
    with TemporaryDirectory() as tmp:
        stage(rows, Path(tmp), count)
    print(f'Checked {len(rows)} development inputs.')


def source(case, root):
    return root / (case['sha256'] + '.' + case['format'])


def stage(rows, root, count=38):
    for fmt, adapter in adapters(count).items():
        subset = [r for r in rows if r['format'] == fmt]
        if subset:
            adapter.stage(subset, root)
    for case in rows:
        require(final_runner.file_sha(source(case, root)) == case['sha256'],
                'Changed input ' + case['name'])


def order(index):
    for repeat in range(REPEATS):
        for engine in (ENGINES[::-1] if (index + repeat) % 2 else ENGINES):
            yield repeat, engine


def collect(index, case, root, binaries, python, env, research):
    """Give each trial its own directory. The solver sees no references or case labels."""
    fmt = case['format']
    raw = source(case, root).read_bytes()
    trials = []
    for repeat, engine in order(index):
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / ('input.' + fmt)
            path.write_bytes(raw)
            if fmt == 'mps':
                trial = final_runner.attempt('oa', path, binaries[engine], python, [], env, WALL)
            elif fmt == 'json':
                trial = feedback_native.attempt(binaries[engine], binaries['checker'], path, env, WALL)
            else:
                trial = research.attempt(engine, case, path, env, WALL, python, repeat)
            require(final_runner.file_sha(path) == case['sha256'], 'Solver modified its input')
        trials.append(dict(trial, engine=engine, repeat=repeat, suite=case['suite'],
                           name=case['name'], sha256=case['sha256']))
    return trials


def dependencies(rows):
    packages = {}
    if any(r['format'] == 'mps' for r in rows):
        packages.update(highspy='1.10.0', numpy='2.2.6')
    if any(r['track'] == 'bbob' for r in rows):
        packages.update({'coco-experiment': '2.8.2', 'numpy': '2.2.6'})
    return packages


def environment(rows, python):
    packages = dependencies(rows)
    script = ('from importlib.metadata import version; import json,sys; '
              'print(json.dumps([sys.version.split()[0], {p:version(p) for p in sys.argv[1:]}]))')
    version, found = decode(subprocess.check_output([python, '-I', '-c', script, *packages], timeout=30))
    require(found == packages, f'Expected {packages}, found {found}')
    return dict(python=version, packages=found, system=platform.system(), machine=platform.machine())


def files(args, rows):
    needed = set()
    if any(r['format'] != 'research' for r in rows):
        needed.update(ENGINES)
    if any(r['format'] == 'json' for r in rows):
        needed.add('checker')
    if args.command == 'replay':
        needed.discard('candidate')
    require('baseline' not in needed or args.baseline, 'Pass --baseline with a frozen OA executable')
    return {key: getattr(args, key).resolve(strict=True) for key in needed}


def fingerprints(paths):
    return {name: final_runner.file_sha(path) for name, path in paths.items()}


def research_sources(count=38):
    paths = {name: ROOT/'tools/rsi'/name for name in
             ('track_schedule.py', 'schedule_audit.py', 'track_blackbox.py')}
    if count == 120:
        paths['validation_bbob.py'] = ROOT/'tools/rsi/validation_bbob.py'
        for name in ('feedback_research.py', 'feedback_research_v2.py'):
            paths[name] = Path(__file__).with_name(name)
    return fingerprints(paths)


def run(args, root, env, start):
    count, band = getattr(args, 'panel', 38), getattr(args, 'size_band', None)
    rows = panel(args.scope, count, band)
    research = adapters(count)['research']
    binaries = files(args, rows)
    meta = dict(scope=args.scope, protocol_sha256=final_runner.file_sha(MANIFESTS[count]),
                binaries=fingerprints(binaries), environment=environment(rows, args.python))
    if count == 120:
        meta.update(panel=count, size_band=band)
    if any(r['format'] == 'research' for r in rows):
        meta['research_sources'] = research_sources(count)
    args.output.mkdir(parents=True, exist_ok=False)
    stage(rows, root, count)
    archive = args.output / 'trials.jsonl.gz'
    with gzip.open(archive, 'xb') as stream, ThreadPoolExecutor(QUEUES) as pool:
        stream.write(encode(meta) + b'\n')
        jobs = {pool.submit(collect, i, r, root, binaries, args.python, env, research): i
                for i, r in enumerate(rows)}
        for n, job in enumerate(as_completed(jobs), 1):
            records = job.result()
            stream.write(encode(records) + b'\n')
            stream.flush()
            print(f'{n}/{len(rows)} +{(monotonic_ns()-start)/1e9:.1f}s',
                  rows[jobs[job]]['name'], *(r['engine']+'='+r['status'] for r in records),
                  flush=True, file=sys.stderr)
    require(fingerprints(binaries) == meta['binaries'], 'Binary changed during the run')
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    check = commands.add_parser('check', help='Rebuild both frozen rosters offline')
    check.add_argument('--panel', type=int, choices=MANIFESTS)
    fetch = commands.add_parser('prepare', help='Fetch missing data and check input hashes')
    fetch.add_argument('--panel', type=int, choices=MANIFESTS, required=True)
    launch = commands.add_parser('run', help='Run the entire development set or one scope')
    launch.add_argument('--panel', type=int, choices=MANIFESTS, default=38,
                        help='38 for the original quick set or 120 for stratified feedback')
    launch.add_argument('--size-band', choices=BANDS, help='Restrict panel 120 to one relative size group')
    launch.add_argument('--scope', default='all', help='all, cli, mps, json, research or a track name')
    launch.add_argument('--output', required=True, type=Path)
    launch.add_argument('--candidate', type=Path, default=ROOT/'target/release/optimize-anything')
    replay = commands.add_parser('replay', help='Recheck original inputs and every recorded claim')
    replay.add_argument('--archive', required=True, type=Path)
    replay.add_argument('--output', type=Path, help='Rebuild diagnostics in a fresh directory')
    for cmd in (launch, replay):
        cmd.add_argument('--baseline', type=Path, help='Frozen OA CLI, also used for MPS proof helpers')
        cmd.add_argument('--checker', type=Path, default=ROOT/'target/release/oa-check-all')
        cmd.add_argument('--python', type=Path, default=Path(sys.executable))
    args = parser.parse_args()
    try:
        if args.command == 'check':
            for n in ([args.panel] if args.panel else MANIFESTS):
                rows = panel('all', n)
                print(f"Development only: {len(rows)} cases, {len(set(c['track'] for c in rows))} tracks")
            return
        if args.command == 'prepare':
            prepare(args.panel)
            return
        start = monotonic_ns()
        args.python = args.python.absolute()
        env = dict(os.environ, OA_MPS_PYTHON=str(args.python), **{k: '1' for k in final_runner.THREADS})
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = run(args, root, env, start) if args.command == 'run' else args.archive
            from .feedback_report import report, scorecard
            summary, table = report(archive, root, args, env)
        if args.command == 'run':
            summary['wall_seconds'] = round((monotonic_ns()-start) / 1e9, 3)
        elif args.output:
            args.output.mkdir(parents=True, exist_ok=False)
        if args.output:
            (args.output / 'results.csv').write_text(table, encoding='utf-8')
            for name, data in [('summary', summary), ('scorecard', scorecard(summary))]:
                (args.output / (name+'.json')).write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(summary, indent=2))
    except (ValueError, OSError, EOFError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
