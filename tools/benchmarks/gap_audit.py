"""Offline verification of the commercial-gap campaign's peer observations.

Run python3 -S tools/benchmarks/gap_audit.py at the repository root. No
solver packages or cached MPS files are needed. Objective checks are
floating-point consistency checks, not independent optimality certificates.
"""
from collections import Counter
from fractions import Fraction
from math import isfinite

if __package__:
    from . import gap_copt as frozen, gap_peers, peers
else:
    import gap_copt as frozen
    import gap_peers
    import peers

require = peers.require
OUTCOMES = {'time_limit', 'optimal', 'infeasible', 'other'}
ABORTS = {'error', 'wall_limit', 'import_error'}


def targets():
    """Use exact Netlib certificates where available, plus pinned MIPLIB references."""
    docs = frozen.ROOT / 'docs'
    anchors = {}
    for version, key, stage, good in [(16, 'engine', 'v16', 'proved'), (31, 'stage', 'v25', 'optimal')]:
        for row in peers.table(docs / f'rsi-v{version}/results.csv'):
            if row[key] == stage and row[good] == '1':
                obj = Fraction(row['objective'])
                name = ('lp', row['name'])
                require(anchors.setdefault(name, obj) == obj, 'Inconsistent LP target')
    base = [(r['name'], r['v38_status'], r['v38_value'])
            for r in peers.table(docs / 'rsi-v19/results.csv') if r['engine'] == 'v19']
    extra = [(r['name'], r['status'], r['value'])
             for r in peers.table(docs / 'rsi-v38/reference.csv')]
    for name, status, value in base + extra:
        require(status in ('opt', 'inf') and bool(value) == (status == 'opt')
                and ('mip', name) not in anchors, 'Bad MIP reference')
        anchors['mip', name] = Fraction(value) if value else None
    return anchors


def finite(x):
    return type(x) in (int, float) and isfinite(x)


def close_or_less(x, y):
    return x <= y + 1e-6 * max(1.0, abs(y))


def check_result(model, engine, result, anchors):
    family, name = model['family'], model['name']
    key = (family, name)
    require(set(result) == set(frozen.FIELDS), 'Unexpected result fields')
    status, elapsed = result['status'], result['elapsed_s']
    require(finite(elapsed) and elapsed > 0, 'Missing elapsed time')
    if status in ABORTS:
        require(status != 'wall_limit' or elapsed >= peers.WALL, 'Premature wall timeout')
        require(all(v is None for k, v in result.items() if k not in ('status', 'elapsed_s')),
                'Crashed process contains measurements')
        return
    require(elapsed <= peers.WALL, 'Late result')
    if status == 'time_limit' and result['cols'] is None:
        # The worker can run out of time before input and options are ready.
        require(elapsed >= peers.WALL - peers.RESERVE and
                all(v is None for k, v in result.items() if k not in ('status', 'elapsed_s')),
                'Bad early stop')
        return
    require(type(result['cols']) is int and type(result['rows']) is int and
            result['integer'] is (family == 'mip') and result['cols'] == model['variables']
            and result['rows'] == model['constraints'], 'Model dimensions differ')
    if status == 'license_limit':
        require(engine == 'copt' and all(result[k] is None for k in
                ('first_s', 'target_s', 'proof_s', 'nodes', 'objective', 'bound')),
                'Spurious solver result on a license refusal')
        return
    require(status in OUTCOMES, 'Unknown solve status')
    nodes = result['nodes']
    require((type(nodes) is int and nodes >= 0) if family == 'mip' else nodes is None,
            'Invalid node count')
    for k in ('first_s', 'target_s', 'proof_s'):
        v = result[k]
        require(v is None or (finite(v) and 0 <= v <= elapsed), 'Bad time ' + k)
    first, target, proof = (result[k] for k in ('first_s', 'target_s', 'proof_s'))
    require(target is None or (first is not None and target >= first), 'Target before first point')
    require((proof is not None) == (status == 'optimal'), 'Unexpected proof timestamp')
    upper, lower = result['objective'], result['bound']
    require(all(v is None or (finite(v) and abs(v) < 1e29) for v in (upper, lower)),
            'Non-finite or sentinel value')
    require(upper is None or first is not None, 'Solution timing missing')
    require(status != 'infeasible' or upper is None, 'Infeasible with witness')
    require(lower is None or upper is None or close_or_less(lower, upper), 'Inverted bounds')
    if upper is not None and lower is not None and upper - lower <= 0.01 * max(1.0, abs(upper)):
        require(target is not None, 'Missing 1% target timestamp')
    if status == 'optimal':
        require(upper is not None and lower is not None and close_or_less(upper, lower),
                'Optimal flag with open gap')
    if key in anchors:
        ref = anchors[key]
        if ref is None:
            require(upper is None, 'Witness on known infeasible case')
        else:
            require(status != 'infeasible', 'Contradiction on known feasible case')
            require(upper is None or close_or_less(float(ref), upper), 'Point beats known optimum')
            require(lower is None or close_or_less(lower, float(ref)), 'Bound beats known optimum')


def audit(engine, directory=frozen.PUBLIC, bounds=None):
    data = frozen.panel()
    anchors = targets()
    require(set(anchors) <= data.keys() and
            all(k in anchors for k in data if k[0] == 'mip'), 'Reference panel differs')
    schedule = [dict(t, engine=engine) for t in frozen.sequence(data)]
    protocol = frozen.protocol(data) if engine == 'copt' else gap_peers.protocol(data, schedule)
    meta = peers.decode((directory / (engine + '-run.json')).read_bytes())
    system = ('architecture', 'python', 'system')
    require(all(isinstance(meta.get(k), str) and meta[k] for k in system), 'Missing host data')
    protocol.update({k: meta[k] for k in system})
    require(peers.encode(meta) == peers.encode(protocol), 'Collector or protocol mismatch')
    lines = (directory / (engine + '.jsonl')).read_bytes().splitlines()
    require(len(lines) == len(schedule), 'Incomplete run')
    counts, refusals = Counter(), Counter()
    if bounds is None:
        bounds = {}
    for line, expected in zip(lines, schedule, strict=True):
        trial = peers.decode(line)
        result = trial.pop('result')
        require(peers.encode(trial) == peers.encode(expected), 'Changed trial order or input')
        key = trial['family'], trial['name']
        try:
            check_result(data[key], engine, result, anchors)
            # Even without a reference value, compare every recorded lower bound
            # against every incumbent, across repeats and solvers.
            lower, upper = bounds.get(key, (None, None))
            if result['bound'] is not None:
                lower = result['bound'] if lower is None else max(lower, result['bound'])
            if result['objective'] is not None:
                upper = result['objective'] if upper is None else min(upper, result['objective'])
            require(lower is None or upper is None or close_or_less(lower, upper),
                    'Contradictory bounds across trials')
            bounds[key] = lower, upper
        except ValueError as error:
            raise ValueError(f'{engine} {key} repeat {trial["repeat"]}: {error}') from error
        counts[result['status']] += 1
        if result['status'] == 'license_limit':
            refusals[key] += 1
    require(all(n == peers.REPEATS[key[0]] for key, n in refusals.items()),
            'Inconsistent license coverage between repetitions')
    print(engine, len(data), 'models,', len(lines), 'trials,', len(refusals),
          'license-limited models,', dict(counts))
    return meta


if __name__ == '__main__':
    bounds = {}
    runs = [audit(e, bounds=bounds) for e in peers.ENGINES]
    for field in ('architecture', 'python', 'system', 'panel_sha256', 'wall_seconds', 'repeats'):
        require(runs[0][field] == runs[1][field], 'Runs differ in ' + field)
