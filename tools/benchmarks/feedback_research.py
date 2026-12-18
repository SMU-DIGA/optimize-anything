"""Paired research methods for RSI feedback, independent of the two CLI builds."""
from importlib.metadata import version
from pathlib import Path
import subprocess
import sys
from time import monotonic_ns

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.benchmarks import final_bbob, final_catalog, final_schedule
from tools.benchmarks.peers import decode, digest, encode, require

SEEDS = (19, 43)
PANEL = {
    'scheduling': {
        'j301_1': 'Small project with a known optimum above the critical path.',
        'j6015_2': 'Dense resource demands with a tight critical path bound.',
        'j9025_3': 'Resource contention with a feasible reference far above the critical path.',
        'j12049_4': 'Long priority orders and a feasible reference without an optimality proof.',
    },
    'bbob': {
        'bbob_f003_i01_d02': 'Separable Rastrigin landscape with many local minima.',
        'bbob_f009_i01_d05': 'Rotated Rosenbrock valley with interacting variables.',
        'bbob_f016_i01_d05': 'Rough multiscale Weierstrass landscape.',
        'bbob_f021_i01_d02': 'Gallagher landscape with 101 peaks.',
    },
}


def methods(track):
    return {'scheduling': dict(baseline='restart', candidate='lns'),
            'bbob': dict(baseline='de', candidate='cma')}[track]


def cases():
    result = []
    for track, choices in PANEL.items():
        rows = {r['name']: r for r in final_catalog.catalog(track)}
        for name, reason in choices.items():
            r = rows[name]
            result.append(dict(track=track, suite=r['suite'], name=name, sha256=r['sha256'],
                               reason=reason, sense='min', reference_kind=r['reference_kind'],
                               reference=r['reference'], format='research'))
    return result


def stage(rows, directory):
    _stage(rows, directory, cases())


def _stage(rows, directory, roster):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    pending = {r['sha256']: r for r in rows}
    require(len(rows) == len(pending) and all(r in roster for r in rows),
            'Unknown, repeated or modified research case')
    suites = {r['suite'] for r in rows if r['track'] == 'scheduling'}
    for source in (final_schedule.iter_models(suites=suites), final_bbob.descriptors()):
        for row, raw in source:
            case = pending.pop(row['sha256'], None)
            if case:
                require(case['name'] == row['name'] and digest(raw) == case['sha256'], 'Changed input')
                (directory / (case['sha256'] + '.research')).write_bytes(raw)
    require(not pending, 'Missing research input')


def _schedule(raw, seed):
    # The final PSPLIB loader has checked each .sm record. Keep both dummy jobs.
    lines = raw.decode('ascii').splitlines()
    n = int(lines[5].split()[-1])
    parents = [[] for _ in range(n)]
    durations, demands = [], []
    for j in range(n):
        for successor in map(int, lines[18+j].split()[3:]):
            parents[successor-1].append(j)
        duration, *loads = map(int, lines[n+22+j].split()[2:])
        durations.append(duration)
        demands.append(loads)
    return dict(parents=parents, durations=durations, demands=demands,
                capacities=list(map(int, lines[-2].split())), seed=seed)


def _worker(track, method, seed, raw, proof):
    sys.path.insert(0, str(final_catalog.ROOT / 'tools/rsi'))
    if track == 'scheduling':
        import track_schedule as ps
        import schedule_audit
        model = _schedule(raw, seed)
        require(ps.LNS_BUDGET == 64, 'Changed schedule budget')
        if proof is not None:
            return ps.verify(model, proof)
        return {'restart': schedule_audit.restarts, 'lns': ps.solve}[method](model)
    if track == 'bbob-v2':
        from tools.benchmarks.feedback_research_v2 import bbob_trial
        return bbob_trial(method, seed, raw, proof)
    import track_blackbox as bb
    row = decode(raw)
    require(version('coco-experiment') == row['coco_experiment'], 'Changed COCO version')
    model = bb._case('bbob', row['function'], row['dimension'], row['instance'], seed, 'feedback')['model']
    require(model['budget'] == 100 * model['dimension'], 'Changed BBOB budget')
    if proof is not None:
        require(proof['method'] == method, 'Wrong black-box method')
        return bb.verify(model, proof)
    return bb.solve(model, method)


def _call(case, path, python, method, seed, env, timeout, proof=None):
    raw = path.read_bytes()
    require(digest(raw) == case['sha256'], 'Changed research input')
    track = case['track']
    if track == 'bbob' and 'size_band' in case:
        require(decode(raw)['id'] == case['name'], 'Changed BBOB identity')
        track = 'bbob-v2'
    return subprocess.run([python, '-I', Path(__file__).resolve(), track, method, str(seed)],
                          input=encode([raw.decode('ascii'), proof]), capture_output=True,
                          env=env, timeout=timeout)


def verify(case, path, proof, python, *, engine=None, repeat=None, env=None):
    """Rebuild the original model in a fresh process, outside the search budget."""
    pair = methods(case['track'])
    require(isinstance(proof, dict) and set(proof) == {'sha256', 'method', 'seed', 'evidence'}
            and proof['sha256'] == case['sha256'] and isinstance(proof['evidence'], dict)
            and proof['method'] in pair.values() and (engine is None or pair[engine] == proof['method'])
            and proof['seed'] in SEEDS and (repeat is None or SEEDS[repeat] == proof['seed']),
            'Wrong research evidence')
    proc = _call(case, path, python, proof['method'], proof['seed'], env, 60, proof['evidence'])
    require(proc.returncode == 0, 'Research replay failed')
    checked = decode(proc.stdout)
    return dict(objective=checked['objective'], bound=checked['bound'])


def attempt(engine, case, path, env, wall, python, repeat=0):
    method, seed = methods(case['track'])[engine], SEEDS[repeat]
    failed = dict(status='error', objective=None, bound=None, proof=None)
    start = monotonic_ns()
    try:
        proc = _call(case, path, python, method, seed, env, wall)
    except subprocess.TimeoutExpired:
        proc = None
    elapsed = monotonic_ns() - start
    failed['elapsed_ns'] = elapsed
    if proc is None or elapsed > wall * 10**9:
        return dict(failed, status='wall_limit')
    if proc.returncode:
        return failed
    try:
        proof = dict(method=method, seed=seed, sha256=case['sha256'], evidence=decode(proc.stdout))
        values = verify(case, path, proof, python, engine=engine, repeat=repeat, env=env)
        return dict(status='verified_point', proof=proof, elapsed_ns=elapsed, **values)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
        return dict(failed, status='invalid_proof')


if __name__ == '__main__':
    raw, proof = decode(sys.stdin.buffer.read())
    sys.stdout.buffer.write(encode(_worker(sys.argv[1], sys.argv[2], int(sys.argv[3]),
                                           raw.encode('ascii'), proof)))
