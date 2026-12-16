"""Equal LP-work restarts on the previously observed v41 diagnostic cases.

--freeze NEW_DIR generates the common inputs and the protocol before search.
--collect NEW_DIR uses frozen inputs and records every final vector.
--check reconstructs all scores without numerical packages.
--repeat compares numerical reruns from the archived inputs.
"""
import argparse
from contextlib import contextmanager
from fractions import Fraction
import gzip
import json
from pathlib import Path
from statistics import median
import sys
from time import monotonic
from unittest.mock import patch

from . import fresh39, stress41
from .peers import ROOT, decode, digest, encode, require

sys.path.insert(0, str(ROOT / 'tools/rsi'))
from advance import check, dive39, mip, primal, search40
from milp import dual, neighborhood19
from milp.verify import objective

PUBLIC = ROOT / 'docs/rsi-v42'
POOL = 'starts-pool.json.gz'
SPEC = 'starts-protocol.json'
TRIALS = 'starts-trials.json.gz'
SLOTS = (42, 43)
CALLS = 2300
ROLES = ('best', 'diverse')
# Each configuration uses both seeds exactly once. Never pick the better order.
PAIRS = dict(single=('best', 'best'), mixed=('best', 'diverse'), swapped=('diverse', 'best'))


def choose(p, points):
    """Input is a strictly improving list. Break score ties in favor of lower cost."""
    best = len(points) - 1
    idx = [i for i, flag in enumerate(p['integer']) if flag]
    def rank(i):
        changes = sum(points[i][j] != points[best][j] for j in idx)
        return (i + 1) * changes, i
    return dict(best=best, diverse=max(range(len(points)), key=rank))


@contextmanager
def count_runs():
    """Count actual calls, including root solves, errors and infeasible nodes."""
    import highspy as h
    calls = []
    original = h.Highs.run
    def run(model):
        calls.append(1)
        return original(model)
    with patch.object(h.Highs, 'run', run):
        yield calls


def bank(p):
    """Generate one shared pool. No construction witnesses or competitor solutions."""
    deadline = monotonic() + 60
    points, values = [], []
    def offer(x):
        value = objective(p, x)
        if values and value >= values[-1]:
            return False
        points.append(x.copy())
        values.append(value)
        return True

    v27 = mip.solve(p, deadline, 27)['point']
    if v27 is not None:
        offer(list(map(Fraction, v27)))
    for search in (neighborhood19.improve, primal.branch):
        search(p, points[-1] if points else None, deadline, offer)
    require(points and monotonic() < deadline, 'Missing initial plan or interrupted pool')
    return [list(map(str, x)) for x in points]


def search(p, point, seed, calls=CALLS):
    """Use one LP solve per popped node after one root call. Never pad unused calls."""
    import highspy as h
    import numpy as np
    end = monotonic() + 60
    model = dual.solve_lp(p, end)
    require(model is not None and calls > 0, 'Missing relaxation')
    idx = np.flatnonzero(p['integer']).astype(np.int32)
    n = len(idx)
    lp = model.getLp()
    lb = np.ceil(np.asarray(lp.col_lower_)[idx])
    ub = np.floor(np.asarray(lp.col_upper_)[idx])
    root = np.asarray(model.getSolution().col_value)[idx]
    best = objective(p, point)
    center = np.asarray(point, dtype=float)[idx]
    neighbors = dive39._links(p, idx)
    rng = np.random.default_rng(seed)
    stack, cycle, depth = [], 0, 0
    for _ in range(calls - 1):
        # As in v39, reopen a connected set of decisions, then explore a
        # small tree. Restart at the best point found within this slot.
        if not stack or depth == 26:
            width = min(n, (8, 16, 32, 12, 24, 48)[cycle % 6])
            score = rng.random(n) * (0.15 + np.minimum(1, abs(root - center)))
            first = int(score.argmax())
            chosen, todo = {first}, [first]
            while todo and len(chosen) < width:
                candidates = [j for j in neighbors(todo.pop()) if j not in chosen]
                rng.shuffle(candidates)
                new = candidates[:min(8, width - len(chosen))]
                chosen.update(new)
                todo.extend(new)
            if len(chosen) < width:
                for j in np.argsort(-score):
                    chosen.add(int(j))
                    if len(chosen) == width:
                        break
            free = sorted(chosen)
            lo, hi = center.copy(), center.copy()
            lo[free], hi[free] = lb[free], ub[free]
            stack, depth = [(lo, hi)], 0
            cycle += 1
        lo, hi = stack.pop()
        depth += 1
        require(monotonic() < end and model.changeColsBounds(n, idx, lo, hi) == h.HighsStatus.kOk,
                'Search interrupted or invalid bounds')
        require(model.run() == h.HighsStatus.kOk, 'LP failed')
        status = model.getModelStatus()
        if status == h.HighsModelStatus.kInfeasible:
            continue
        require(status == h.HighsModelStatus.kOptimal, 'Unresolved LP')
        if model.getObjectiveValue() >= float(best) - 1e-8:
            continue
        x = np.asarray(model.getSolution().col_value)[idx]
        gap = abs(x - np.rint(x))
        frac = np.flatnonzero((gap > 1e-7) & (lo < x) & (x < hi))
        if not len(frac):
            trial = search40.recover(p, model, end)
            if trial is not None:
                value = objective(p, trial)
                if value < best:
                    point, best = trial, value
                    center = np.asarray(trial, dtype=float)[idx]
            continue
        j = frac[np.argmax(gap[frac] + 0.15 * rng.random(len(frac)))]
        down, up = hi.copy(), lo.copy()
        down[j], up[j] = np.floor(x[j]), np.ceil(x[j])
        children = [(lo, down), (up, hi)]
        if x[j] - down[j] < 0.5:
            children.reverse()
        stack.extend(children)

    require(monotonic() < end, 'Search interrupted')
    return list(map(str, point))


def pool_records():
    for meta, raw, _ in stress41.generate():
        p = check.read(raw)
        with count_runs() as calls:
            points = bank(p)
        yield dict(name=meta['name'], sha256=digest(raw), pool_calls=len(calls), points=points)


def cases(data):
    stress41.frozen()
    for record, (meta, raw, _) in zip(data, stress41.generate(), strict=True):
        p = check.read(raw)
        points, calls = record['points'], record['pool_calls']
        require(record == dict(name=meta['name'], sha256=digest(raw), pool_calls=calls, points=points)
                and points and type(calls) is int and calls > 0, 'Wrong pool record')
        values = [check.canonical(p, dict(point=x, prices=None))[0] for x in points]
        require(None not in values and all(a > b for a, b in zip(values, values[1:])),
                'Pool must improve strictly')
        yield record, p, choose(p, points), values


def trials(pool):
    for row, p, starts, _ in cases(pool):
        for role in ROLES:
            i = starts[role]
            for seed in SLOTS:
                with count_runs() as calls:
                    result = search(p, list(map(Fraction, row['points'][i])), seed)
                require(len(calls) == CALLS, 'LP budget mismatch')
                yield dict(name=row['name'], role=role, start=i, seed=seed, calls=len(calls), point=result)


def manifest(data):
    return dict(diagnostic_only=True, version='v42', panel=stress41.FROZEN, models=12,
                selection='Strictly improving pool in arrival order. Best is last. '
                          'Second maximizes 1-based index times Hamming distance to best '
                          'on integer columns. Prefer later indices on ties.',
                scoring='Min of two final costs per configuration. Compare mixed to single. '
                        'Swapped order is a separate sensitivity check. No best-of-orders.',
                slots=SLOTS, calls_per_slot=CALLS, roles=PAIRS, pool_sha256=digest(data),
                work='Count one root and 2299 popped LP nodes per slot, including infeasible solves. '
                     'The pool is shared by all configurations and accounted for separately.',
                sources={Path(m.__file__).name: digest(Path(m.__file__).read_bytes())
                         for m in (sys.modules[__name__], mip, primal, neighborhood19, dive39, dual, search40)})


def pretty(data):
    return (json.dumps(data, sort_keys=True, indent=2) + '\n').encode()


def freeze(out):
    data = encode(list(pool_records()))
    list(cases(decode(data)))
    out.mkdir(parents=True, exist_ok=False)
    (out / POOL).write_bytes(gzip.compress(data, mtime=0))
    (out / SPEC).write_bytes(pretty(manifest(data)))


def frozen():
    data = gzip.decompress((PUBLIC / POOL).read_bytes())
    require((PUBLIC / SPEC).read_bytes() == pretty(manifest(data)), 'Changed protocol or pool')
    return decode(data)


def report(pool, results):
    rows, trial = [], iter(results)
    for row, p, starts, values in cases(pool):
        costs = {}
        for role in ROLES:
            for seed in SLOTS:
                entry = next(trial, None)
                require(entry is not None, 'Missing slot')
                point = entry['point']
                require(encode(entry) == encode(dict(name=row['name'], role=role, start=starts[role],
                                                     seed=seed, calls=CALLS, point=point)), 'Changed slot')
                cost = check.canonical(p, dict(point=point, prices=None))[0]
                require(cost is not None and cost <= values[starts[role]], 'Lost incumbent')
                costs[role, seed] = cost
        scores = {name: min(costs[r, s] for r, s in zip(pair, SLOTS, strict=True))
                  for name, pair in PAIRS.items()}
        rows.append(dict(name=row['name'], pool_size=len(values), pool_calls=row['pool_calls'],
                         alternative_position=1+starts['diverse'], best_start=values[-1],
                         diverse_start=values[starts['diverse']], calls_per_strategy=2*CALLS,
                         **{f'{r}_{s}': v for (r, s), v in costs.items()}, **scores))
    require(next(trial, False) is False and len(results) == len(rows)*len(SLOTS)*len(ROLES),
            'Extra slot')
    summary = dict(diagnostic_only=True, models=len(rows), pool_calls=sum(r['pool_calls'] for r in rows),
                   pool_points=sum(r['pool_size'] for r in rows), slots=len(results),
                   distinct=sum(r['best_start'] != r['diverse_start'] for r in rows),
                   calls_per_strategy=2*CALLS*len(rows), results_sha256=digest(encode(results)),
                   protocol_sha256=digest((PUBLIC / SPEC).read_bytes()))
    for name in ('mixed', 'swapped'):
        delta = [100*(r[name]-r['single']) / max(1, abs(r['single'])) for r in rows]
        summary[name] = dict(wins=sum(x < 0 for x in delta), losses=sum(x > 0 for x in delta),
                             ties=delta.count(0), median_pct=float(median(delta)),
                             min_pct=float(min(delta)), max_pct=float(max(delta)))
    return {'starts.csv': fresh39.csv_bytes(rows), 'starts.json': pretty(summary)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--freeze', type=Path)
    mode.add_argument('--collect', type=Path)
    mode.add_argument('--repeat', action='store_true')
    mode.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if args.freeze:
        freeze(args.freeze)
        return
    pool = frozen()
    if args.collect:
        results = list(trials(pool))
        files = report(pool, results)
        args.collect.mkdir(parents=True, exist_ok=False)
        for name, raw in files.items():
            (args.collect / name).write_bytes(raw)
        (args.collect / TRIALS).write_bytes(gzip.compress(encode(results), mtime=0))
    else:
        results = decode(gzip.decompress((PUBLIC / TRIALS).read_bytes()))
        for name, raw in report(pool, results).items():
            require((PUBLIC / name).read_bytes() == raw, 'Changed ' + name)
        if args.repeat:
            require(results == list(trials(pool)), 'Different continuation')
        print('Verified all v42 restart slots and paired scores on 12 earlier models')


if __name__ == '__main__':
    main()
