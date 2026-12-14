#!/usr/bin/env python3
"""Run the frozen knapsack proof experiment. Use two clean build_search --version v5 builds."""
from argparse import ArgumentParser, Namespace
import csv
from fractions import Fraction
import gzip
from itertools import groupby
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

from agent_propose import inventory
from build_search import STAGES
from registry import require
import run
import track_control
from v5_panel import CHECK_MS, ENGINES, SOLVE_MS, design, frozen, models, oracle
from validation_scale import digest, encode, timed

SOLVERS = dict(v4='baseline', v5='candidate')
CHECKER = 'oa-check-all'
OPT = 'exact_integer_optimal'
FIELDS = ('build', 'family', 'n', 'seed', 'repeat', 'position', 'engine', 'reference',
          'model_sha256', 'outcome', 'objective', 'nodes', 'pivots', 'solve_us', 'check_us', 'proof_sha256')


def identify(path):
    m = run.decode_json((path/'manifest.json').read_bytes())
    require(m['version'] == 'v5', 'Expected an experimental v5 build')
    for v, field in enumerate(('v1_patch', 'v2_patch', 'v3_patch', 'baseline_patch', 'patch'), 1):
        require(m[field+'_sha256'] == run.digest(STAGES[f'v{v}'][0]), f'Mismatched patch v{v}')
    require(inventory(path/'source') == m['candidate'], 'Source inventory changed')
    changed = {f for f in m['candidate'] if m['candidate'][f] != m['baseline'][f]}
    require(changed == STAGES['v5'][1], 'Unexpected v5 diff')
    observed = {k: run.digest(path/k) for k in (*SOLVERS.values(), CHECKER)}
    require(len(set(observed.values())) == 3 and observed == m['binaries'], 'Binary mismatch')
    return dict(binaries=observed, sources={k: digest(encode(m[k])) for k in ('original', 'baseline', 'candidate')})


def control(path):
    """Evaluate the original 45 cases for quality only, checking all claims again."""
    args = Namespace(corpus='combined', cases_per_split=None, benchmark_cache=run.CACHE,
                     repeats=1, timeout=30)
    cases, manifest = run.select_cases(args)
    require(run.manifest_digest(manifest) == track_control.CORPUS, 'Control corpus changed')
    inputs = cases['train']+cases['holdout']
    protected = {str(path/k): run.digest(path/k) for k in (*SOLVERS.values(), CHECKER)}
    results = {}
    with TemporaryDirectory() as d:
        work = Path(d).resolve()
        run.freeze_split(work/'cases', inputs, protected)
        for engine, filename in SOLVERS.items():
            solver = dict(command=[str(path/filename), '--rule', 'dantzig'], files={})
            batch = run.evaluate(solver, inputs, path/CHECKER, protected, work, args)
            run.assert_unchanged(protected)
            require(batch['eligible'], f'Invalid control: {batch.get("rejection")}')
            results[engine] = [
                dict(split=spec['split'], semantic_sha256=spec['semantic_sha256'],
                     name=r['name'], family=r['family'], claim=r['claim'], sense=r['sense'],
                     checked_objective=r['checked_objective'], absolute_gap=r['absolute_gap'],
                     reference_minimum=r.get('reference_minimum'), reference_error=r.get('reference_error'),
                     reported_termination=r['reported_termination'][0])
                for spec, r in zip(manifest, batch['cases'], strict=True)]
    require(results['v4'] == track_control._published(), 'v4 differs from archived control')
    return results


def attempt(path, engine, file, model, optimum, archive, seen):
    elapsed, proc = timed([path/SOLVERS[engine], '--rule', 'dantzig', 'solve', file, '--json'], SOLVE_MS)
    if proc is None:
        return 'timeout', '', '', '', elapsed, 0, ''
    require(proc.returncode in (0, 1), f'Abnormal solver exit: {proc.stderr[:120]}')
    envelope = run.decode_json(proc.stdout)
    r, bundle = envelope['result'], envelope.get('bundle')
    require(r['algorithm'] == ('exact_branch_and_bound' if engine == 'v4'
                              else 'exact_knapsack_branch_and_bound'), 'Unexpected dispatch')
    nodes, pivots = r['nodes_explored'], r['lp_iterations']
    require(0 < nodes <= 512 and 0 <= pivots <= 20000, 'Work exceeded')
    if bundle is None:
        require(r['status'] in run.LIMITS and all(r.get(f) is None for f in
                ('solution', 'objective', 'global_bound', 'absolute_gap')), 'Unsupported claim')
        return r['status'], '', nodes, pivots, elapsed, 0, ''
    require(proc.returncode == 0 and run.original_problem(bundle) == model, 'Substituted model')
    raw = encode(bundle)
    key = digest(raw)
    if archive and key not in seen:
        archive.write(raw+b'\n')
        seen.add(key)
    check_us, replay = timed([path/CHECKER, '-'], CHECK_MS, raw)
    if replay is None:
        return 'check_timeout', '', nodes, pivots, elapsed, check_us, key
    require(replay.returncode == 0, 'Checker rejected evidence')
    verdict = run.decode_json(replay.stdout)
    claim = verdict['claim']
    require(verdict['accepted'] is True and claim in (OPT, 'exact_feasible'), 'Unexpected claim')
    checked = run.validate_result(envelope, model, claim)
    require(Fraction(checked) == Fraction(verdict['objective']) <= optimum, 'Objective contradiction')
    if claim == OPT:
        require(Fraction(checked) == optimum == Fraction(r['global_bound']) and Fraction(r['absolute_gap']) == 0,
                'False proof of optimality')
    else:
        require(r.get('global_bound') is None and r.get('absolute_gap') is None, 'Unverified bound')
    return claim, checked, nodes, pivots, elapsed, check_us, key


def measure(paths, out):
    protocol = frozen()
    require(paths[0] != paths[1], 'Use separate rebuilds')
    builds = [identify(p) for p in paths]
    require(builds[0]['sources'] == builds[1]['sources'], 'Rebuild differs')
    meta = dict(protocol=digest(encode(protocol)), builds=builds,
                platform=platform.platform(), python=platform.python_version(),
                patch=run.digest(STAGES['v5'][0]), runner=run.digest(__file__))
    panel = models()
    references = {k: oracle(m) for k, m in panel.items()}
    out.mkdir(exist_ok=False, parents=True)
    (out/'run.json').write_bytes(encode(meta)+b'\n')
    controls = [control(path) for path in paths]
    (out/'control.json').write_bytes(encode(controls)+b'\n')
    seen = set()
    with (out/'paired.csv').open('w', newline='') as stream, TemporaryDirectory() as d, \
            gzip.GzipFile(filename=str(out/'proofs.jsonl.gz'), mode='xb', mtime=0) as archive:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(FIELDS)
        file = Path(d)/'model.json'
        for block, slots in groupby(design(panel), key=lambda item: item[0]):
            path = paths[block-1]
            warm = ('regression', 8, 701)
            file.write_bytes(encode(panel[warm]))
            for engine in ENGINES:
                attempt(path, engine, file, panel[warm], references[warm], None, seen)
            for i, (_, k, rep, pos, engine) in enumerate(slots, 1):
                raw = encode(panel[k])
                file.write_bytes(raw)
                record = attempt(path, engine, file, panel[k], references[k], archive, seen)
                writer.writerow((block, *k, rep, pos, engine, references[k], digest(raw), *record))
                stream.flush()
                if i % 120 == 0:
                    print('Build', block, 'attempt', i, flush=True)
    require([identify(p) for p in paths] == builds, 'Build changed during measurement')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--builds', type=Path, nargs=2, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    measure([p.resolve() for p in args.builds], args.output)
