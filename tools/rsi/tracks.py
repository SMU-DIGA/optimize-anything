#!/usr/bin/env python3
"""Isolated multi-track experiment. No changes to the product or to its claim types."""
import argparse
import csv
from fractions import Fraction as F
from hashlib import sha256
from importlib.metadata import version
import io
import json
import os
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen

import public_benchmarks as public
import run
import track_blackbox
import track_combinatorial
import track_control
import track_convex
import track_linear
import track_nonconvex
import track_schedule
import track_sources
from registry import require
from track_policy import SPLITS, compare, decisions

ROOT = track_sources.ROOT
ART = ROOT / 'artifacts/rsi'
BUILD = ART / 'r4/buildB'
PUBLISHED = ROOT / 'docs/rsi-tracks'
COMBO = ART / 'tracks-combo'
SCHEDULE = ART / 'tracks-schedule'
MODULES = dict(linear=track_linear, convex=track_convex, nonconvex=track_nonconvex,
               combinatorial=track_combinatorial, schedule=track_schedule, blackbox=track_blackbox)
METHODS = dict(schedule=('serial', 'lns'), blackbox=('random', 'de', 'cma'))
TIMEOUT = 10
PANEL_SHA256 = '6cbec4c6f59bd03d091a6238472e816ba0a7e8d81f6194977416d5495a4effa3'
PUBLISHED_SHA256 = 'ba79a6cb4e1a2780ea30e32c005df35ae0fbda2dead4fd77d11dde9a78cea6f8'


def fetch():
    list(public.mps_cases(public.CACHE, fetch=True))
    track_sources.originals(track_sources.CACHE, fetch=True)
    track_schedule.download(SCHEDULE)
    COMBO.mkdir(parents=True, exist_ok=True)
    for _, _, _, url, digest in track_combinatorial.LIBRARY:
        path = COMBO / url.rsplit('/', 1)[1]
        if not path.exists():
            from hashlib import sha256
            with urlopen(url, timeout=30) as response:
                raw = response.read(100_000)
            require(sha256(raw).hexdigest() == digest, f'Download mismatch for {url}')
            path.write_bytes(raw)
    track_combinatorial.library_cases(COMBO)


def panel():
    groups = dict(linear=track_linear.cases(public.CACHE), convex=track_convex.cases(),
                  nonconvex=track_nonconvex.cases() + list(track_sources.nonlinear_cases()),
                  combinatorial=track_combinatorial.cases() + track_combinatorial.library_cases(COMBO),
                  schedule=track_schedule.cases() + track_schedule.library_cases(SCHEDULE),
                  blackbox=track_blackbox.cases() + track_blackbox.bbob_cases())
    # Include the entire v4 regression suite in the side-by-side trial. Its
    # published control replay is a separate check on the baseline itself.
    existing = {c['name']: c['model'] for group in groups.values() for c in group}
    for split, cases in run.corpus(ROOT).items():
        for name, model in cases:
            if name in existing:
                require(existing[name] == model, 'mismatched control input')
                continue
            route = {None: 'linear', 'quadratic': 'convex', 'polynomial': 'nonconvex',
                     'combinatorial': 'combinatorial'}[model.get('kind')]
            groups[route].append(dict(name=name, model=model, split=split, family=run.family(model),
                                      sense=run.objective_sense(model), source='tools/rsi/corpus.py'))
    result = []
    for route, group in groups.items():
        for case in group:
            model = case['model']
            track = 'combinatorial' if route == 'schedule' else route
            methods = METHODS.get(route, ('v4', 'specialist'))
            extra = dict(budget=model['budget']) if route == 'blackbox' else {}
            if route == 'combinatorial':
                body = model['model']
                if any(len(body.get(k, [])) > limit for k, limit in
                       [('items', 64), ('jobs', 8), ('workers', 8), ('cities', 7)]):
                    methods = ('size', 'specialist')
            if route not in METHODS:
                require(run.objective_sense(model) == case['sense'], 'wrong sense')
                extra['specialist'] = MODULES[route].algorithm(model)
            result.append(dict(case, track=track, route=route, methods=list(methods),
                               model_sha256=run.manifest_digest(model), **extra))
    require(len({c['name'] for c in result}) == len(result) == 211, 'incomplete panel')
    require(all(c['split'] in SPLITS for c in result), 'split missing')
    ordered = sorted(result, key=lambda r: SPLITS.index(r['split']))
    require(run.manifest_digest([{k: v for k, v in c.items() if k != 'model'} for c in ordered])
            == PANEL_SHA256, 'changed panel')
    return ordered


def solve(route, method, model, build):
    """Only model data goes into the worker. References and split labels stay outside."""
    module = MODULES[route]
    if route in METHODS:
        require(method in METHODS[route], 'method does not belong to route')
        return module.solve(model, method)
    require(method == 'specialist', 'expected specialist')
    proof = module.solve(model)
    if route != 'linear' or proof is None or 'farkas' in proof or proof['point'] is not None:
        return proof
    # The relaxation left integer variables fractional. Charge a fresh v4 MIP
    # search against this same outer deadline. Never use the comparison row.
    with TemporaryDirectory() as directory:
        path = Path(directory) / 'problem.json'
        path.write_text(json.dumps(model))
        cmd = [str(build / track_control.SOLVER), '--rule', 'dantzig', 'solve', str(path), '--json']
        code, envelope, _ = run.invoke(cmd, cwd=directory, timeout=TIMEOUT)
        require(code in (0, 1), 'v4 incumbent search failed')
        if envelope['result']['status'] == 'optimal_candidate':
            return {'v4': envelope['bundle']}
        proof['point'] = envelope['result'].get('solution')
    return proof if proof['point'] is not None else None


def verify(route, method, model, proof, build):
    require(isinstance(proof, dict), 'expected an evidence object')
    require(method in METHODS.get(route, ('specialist',)), 'method does not belong to route')
    if route == 'blackbox':
        require(method == proof.get('method'), 'unexpected black-box method')
    if route == 'linear' and set(proof) == {'v4'}:
        bundle = proof['v4']
        require(run.original_problem(bundle) == model, 'wrong fallback model')
        with TemporaryDirectory() as directory:
            code, checked, _ = run.invoke([str(build / track_control.CHECKER), '-'],
                                          input_value=bundle, cwd=directory, timeout=TIMEOUT)
        require(code == 0 and checked['accepted'] is True and checked['claim'] == 'exact_integer_optimal',
                'invalid v4 fallback')
        return dict(objective=checked['objective'], bound=checked['objective'])
    return MODULES[route].verify(model, proof)


def empty(status):
    return dict(status=status, objective=None, bound=None)


def outcome(objective, bound, infeasible=False, **other):
    if infeasible:
        return empty('infeasible')
    status = 'point' if bound is None else 'exact' if F(bound) == F(objective) else 'bounded'
    return dict(status=status, objective=str(objective), bound=bound, **other)


def baseline(model, directory, build):
    path = directory / 'input.json'
    path.write_text(json.dumps(model))
    cmd = [str(build / track_control.SOLVER), '--rule', 'dantzig']
    score = run.evaluate(dict(command=cmd, files={}), [dict(name='input', path=path, model=model)],
                         build / track_control.CHECKER, {}, directory, argparse.Namespace(repeats=1, timeout=TIMEOUT))
    if not score['eligible']:
        if score['rejection'] == f'input: timeout after {TIMEOUT}s':
            return empty('timeout'), TIMEOUT
        raise ValueError(score['rejection'])
    data = score['cases'][0]
    value, claim = data['checked_objective'], data['claim']
    if claim == 'no_claim':
        return empty('no_point'), data['median_seconds']
    if 'infeasible' in claim:
        return empty('infeasible'), data['median_seconds']
    require(value is not None, 'unexpected infeasibility')
    bound = value if claim in run.PROVEN else None
    if claim == run.GAP:
        delta = F(data['absolute_gap']) * (1 if data['sense'] == 'min' else -1)
        bound = str(F(value) - delta)
    return outcome(value, bound), data['median_seconds']


def trial(case, method, build):
    model, route = case['model'], case['route']
    if method == 'size':
        return empty('size'), None, None
    with TemporaryDirectory() as directory:
        if method == 'v4':
            result, seconds = baseline(model, Path(directory), build)
            return result, seconds, None
        cmd = [sys.executable, str(Path(__file__).resolve()), '_worker', route,
               '--method', method, '--build', str(build)]
        try:
            code, proof, seconds = run.invoke(cmd, cwd=directory, timeout=TIMEOUT, input_value=model)
        except ValueError as error:
            if str(error) == f'timeout after {TIMEOUT}s':
                return empty('timeout'), TIMEOUT, None
            raise
    require(code == 0, f'failed worker for {case["name"]}')
    if proof is None:
        return empty('no_point'), seconds, None
    return outcome(**verify(route, method, model, proof, build)), seconds, proof


def evaluate(case, repeats, build):
    samples = {method: [] for method in case['methods']}
    observations = {}
    for i in range(repeats):
        for method in case['methods'][::1 if i % 2 == 0 else -1]:
            result, seconds, proof = trial(case, method, build)
            require(observations.setdefault(method, (result, proof)) == (result, proof),
                    f'non-reproducible result for {case["name"]}/{method}')
            samples[method].append(seconds)
    return {m: dict(result=r, evidence=e, seconds=samples[m]) for m, (r, e) in observations.items()}


def rows_for(case, observations):
    meta = {k: v for k, v in case.items() if k not in ('methods', 'model')}
    base, *candidates = case['methods']
    for method in candidates:
        label = case['specialist'] if method == 'specialist' else method
        if case['route'] == 'linear' and case['family'] == 'mixed_integer_linear':
            label += ' + v4 fallback'
        row = dict(meta, baseline_method=base, algorithm=label, method=method,
                   entry=method if case['track'] == 'blackbox' else 'specialist',
                   baseline=observations[base]['result'], candidate=observations[method]['result'])
        yield dict(row, comparison=compare(row))


def table(rows):
    f = io.StringIO()
    writer = csv.writer(f, lineterminator='\n')
    scalar = ('track', 'route', 'split', 'family', 'name', 'sense', 'baseline_method', 'algorithm',
              'comparison', 'budget', 'reference', 'tolerance', 'objective_offset')
    fields = ('status', 'objective', 'bound', 'evaluations')
    keys = ('baseline', 'candidate')
    writer.writerow([*scalar, *(k + '_' + a for k in keys for a in fields), 'model_sha256', 'source'])
    for row in rows:
        writer.writerow([*(row.get(k) for k in scalar), *(row[k].get(a) for k in keys for a in fields),
                         row['model_sha256'], row['source']])
    return f.getvalue()


def code_inventory():
    here = Path(__file__).parent
    paths = list(here.glob('track*.py')) + [track_sources.INDEX, ROOT / 'tools/scaling/cases.py']
    paths += [here / (m + '.py') for m in ('corpus', 'benchmark_functions', 'benchmark_mps', 'direct',
              'registry', 'sos_propose', 'protocol', 'public_benchmarks', 'run', 'process_control')]
    return {str(p.relative_to(ROOT)): run.digest(p) for p in sorted(paths)}


def read_records(directory):
    return [run.decode_json(line) for line in (directory / 'evidence.jsonl').read_bytes().splitlines()]


def derive(records, repeats):
    require(len(records) == len({r['case']['name'] for r in records}) == 211, 'missing or duplicated case')
    require(run.manifest_digest([r['case'] for r in records]) == PANEL_SHA256, 'changed panel')
    rows = []
    for record in records:
        case, observations = record['case'], record['observations']
        require(list(observations) == case['methods'], 'changed experiment methods')
        for method, data in observations.items():
            samples = data['seconds']
            require(len(samples) == repeats and all(t is None if method == 'size' else t > 0 for t in samples),
                    'incomplete timing samples')
            if method != 'v4':
                require((data['evidence'] is None) == (data['result']['status'] in ('size', 'no_point', 'timeout')),
                        'missing witness')
        rows.extend(rows_for(case, observations))
    return rows


def regression(rows, control):
    shared = {r['name']: r for r in rows if r['baseline_method'] == 'v4'}
    regressions = []
    for old in control['rows']:
        row = shared[old['name']]
        status = ('infeasible' if 'infeasible' in old['claim'] else 'exact' if old['claim'] in run.PROVEN else
                  'point' if old['claim'] == 'exact_feasible' else 'bounded' if old['claim'] == run.GAP else 'no_point')
        require(row['split'] == old['split'] and row['baseline']['objective'] == old['checked_objective']
                and row['baseline']['status'] == status and row['sense'] == old['sense'],
                'inconsistent v4 baseline')
        if compare(row) == 'loss':
            regressions.append(old['name'])
    return dict(total=len(control['rows']), losses=regressions)


def save(directory, records, metadata):
    rows = derive(records, metadata['repeats'])
    (directory / 'results.csv').write_text(table(rows))
    report = dict(metadata, cases=len(records), comparisons=len(rows), decisions=decisions(rows),
                  regression=regression(rows, metadata['control']),
                  evidence_sha256=run.digest(directory / 'evidence.jsonl'))
    (directory / 'summary.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    return report


def audit(directory, build, replay=False):
    raw = (directory / 'summary.json').read_bytes()
    report = run.decode_json(raw)
    track_control.verify_control(report['control'])
    expected = report['files']
    # Preserve the original inventory. Only the published 211-case archive
    # can use the reviewed CLI and offline audit changes. Pin this file's
    # digest outside the audited sources to avoid a self-reference.
    published = sha256(raw).hexdigest() == PUBLISHED_SHA256
    if directory.resolve() == PUBLISHED.resolve():
        require(published, 'published experiment summary changed')
    if published:
        reviewed = run.decode_json(Path(__file__).with_name('tracks-replay.json').read_bytes())
        require(set(reviewed) == {'tools/rsi/run.py', 'tools/rsi/tracks.py'}, 'wrong replay inventory')
        expected = {**expected, **reviewed}
    require(expected == code_inventory(), 'experiment code changed')
    require(report['timeout'] == TIMEOUT and report['repeats'] >= 2, 'wrong trial settings')
    require(report['evidence_sha256'] == run.digest(directory / 'evidence.jsonl'), 'changed evidence')
    records = read_records(directory)
    rows = derive(records, report['repeats'])
    require(report['regression'] == regression(rows, report['control']) and
            report['cases'] == len(records) and report['comparisons'] == len(rows) and
            decisions(rows) == report['decisions'] and table(rows) == (directory / 'results.csv').read_text(),
            'inconsistent summary or CSV')
    if replay:
        track_sources.originals(track_sources.CACHE)
        track_control.run_control(build, public.CACHE)
        for case, record in zip(panel(), records, strict=True):
            model = case.pop('model')
            require(case == record['case'], 'changed model or metadata')
            for method, data in record['observations'].items():
                if method == 'v4':
                    with TemporaryDirectory() as tmp:
                        result, _ = baseline(model, Path(tmp), build)
                elif case['route'] in METHODS:
                    # A checked point alone cannot establish which algorithm
                    # generated it or whether it respected the prescribed budget.
                    result, _, proof = trial(dict(case, model=model), method, build)
                    require(proof == data['evidence'], f"changed search trace on {case['name']}/{method}")
                elif data['evidence'] is not None:
                    result = outcome(**verify(case['route'], method, model, data['evidence'], build))
                else:
                    result, _, _ = trial(dict(case, model=model), method, build)
                require(result == data['result'], f"failed replay on {case['name']}/{method}")
    return report


def experiment(output, build, repeats):
    require(repeats >= 2, 'at least two repeats with alternating order')
    metadata = dict(files=code_inventory(), timeout=TIMEOUT, repeats=repeats,
                    python=platform.python_version(), machine=platform.machine(), system=platform.system(),
                    packages={p: version(p) for p in ('numpy', 'scipy', 'coco-experiment')})
    track_sources.originals(track_sources.CACHE)
    cases = panel()
    metadata['control'] = track_control.run_control(build, public.CACHE)
    inputs = {c['name']: c['model'] for c in cases}
    for row in metadata['control']['rows']:
        require(run.model_scope(inputs[row['name']])[1] == row['semantic_sha256'], 'wrong control input')
    print('v4 control matched all 45 cases', flush=True)
    output.mkdir(parents=True, exist_ok=False)
    with (output / 'evidence.jsonl').open('x') as f:
        for index, case in enumerate(cases):
            if index == 0 or case['route'] != cases[index-1]['route']:
                print(index + 1, case['split'], case['route'], flush=True)
            data = evaluate(case, repeats, build)
            record = dict(case={k: v for k, v in case.items() if k != 'model'}, observations=data)
            f.write(json.dumps(record, separators=(',', ':')) + '\n')
            f.flush()
    require(metadata['files'] == code_inventory(), 'experiment code changed during run')
    run.assert_unchanged({str(build / k): v for k, v in metadata['control']['binaries'].items()})
    return save(output, read_records(output), metadata)


def main():
    for variable in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
        os.environ[variable] = '1'
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('fetch')
    for name in ('run', 'audit', 'solve', 'verify', '_worker'):
        p = commands.add_parser(name)
        p.add_argument('--build', type=Path, default=BUILD)
        if name == 'run':
            p.add_argument('--output', type=Path, required=True)
            p.add_argument('--repeats', type=int, default=2)
        elif name == 'audit':
            p.add_argument('--output', type=Path, default=PUBLISHED)
            p.add_argument('--replay', action='store_true')
        else:
            p.add_argument('route', choices=MODULES)
            p.add_argument('--method')
            if name != '_worker':
                p.add_argument('problem', type=Path)
            if name == 'verify':
                p.add_argument('evidence', type=Path)
    args = parser.parse_args()
    if args.command == 'fetch':
        fetch()
        return
    build = args.build.resolve()
    if args.command in ('run', 'audit'):
        report = (experiment(args.output, build, args.repeats) if args.command == 'run' else
                  audit(args.output, build, args.replay))
        for track, info in report['decisions'].items():
            print(track, info['decision'], info['retained'] or '')
        return
    route = args.route
    method = args.method or METHODS.get(route, ('specialist',))[-1]
    if args.command == '_worker':
        model = run.decode_json(sys.stdin.buffer.read(run.MAX_OUTPUT + 1))
    else:
        model = run.decode_json(args.problem.read_bytes())
    if args.command == 'verify':
        result = verify(route, method, model, run.decode_json(args.evidence.read_bytes()), build)
    else:
        result = solve(route, method, model, build)
        if result is not None and args.command != '_worker':
            verify(route, method, model, result, build)
    print(json.dumps(result, allow_nan=False))


if __name__ == '__main__':
    main()
