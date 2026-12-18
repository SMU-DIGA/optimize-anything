"""Untrusted proposals for binary exact covers and expanded sparse inputs."""
from contextlib import suppress
from fractions import Fraction
from itertools import chain
import json
from math import isfinite
from pathlib import Path
import subprocess
from time import monotonic

from advance import batch55, check, clock, cover56, exact56


def expanded(p):
    """Previously out-of-range matrices bypass the small-model portfolio."""
    return (len(p['cost']) > (8192 if any(p['integer']) else 16384)
            or len(p['rows']) > 16384
            or sum(len(row) for _, row, _ in p['rows']) > 500_000)


def _prices(p, end):
    import highspy as h
    import numpy as np

    # In a nonempty exact-cover column, any incident row already implies
    # x_j <= 1. Removing the redundant upper bound improves reduced costs.
    model = h.Highs()
    for key, val in [('output_flag', False), ('threads', 1), ('parallel', 'off'),
                     ('solver', 'simplex'), ('presolve', 'off')]:
        if model.setOptionValue(key, val) != h.HighsStatus.kOk:
            return
    lp = h.HighsLp()
    n, m = len(p['cost']), len(p['rows'])
    lp.num_col_, lp.num_row_ = n, m
    lp.col_cost_ = list(map(float, p['cost']))
    lp.col_lower_, lp.col_upper_ = np.zeros(n), np.full(n, h.kHighsInf)
    lp.row_lower_, lp.row_upper_ = np.ones(m), np.ones(m)
    rows = [row for _, row, _ in p['rows']]
    matrix = lp.a_matrix_
    matrix.format_ = h.MatrixFormat.kRowwise
    starts = np.cumsum([0] + list(map(len, rows)), dtype=np.int32)
    matrix.start_ = starts
    matrix.index_ = np.fromiter(chain.from_iterable(rows), dtype=np.int32, count=starts[-1])
    matrix.value_ = np.ones(starts[-1])
    if model.passModel(lp) == h.HighsStatus.kError:
        return
    remaining = end - monotonic()
    if remaining <= 0 or model.setOptionValue('time_limit', remaining) != h.HighsStatus.kOk:
        return
    if model.run() == h.HighsStatus.kError:
        return
    prices = model.getSolution().row_dual
    if len(prices) == m and all(map(isfinite, prices)):
        return [Fraction(round(y * 10**10), 10**10) for y in prices]


def _search(data, end):
    executable = batch55.EXECUTABLE
    if executable is None or not Path(executable).is_absolute():
        return
    left = min(4.0, end - monotonic())
    if left <= 0:
        return
    request = dict(rows=data.m, supports=data.supports, charges=data.charge, costs=data.cost,
                   base=data.base, millis=int(clock.real(left) * 1000))
    proc = subprocess.run([executable, '__oa_cover56'], input=json.dumps(request).encode(),
                          capture_output=True, timeout=clock.real(left)+0.3)
    if proc.returncode == 0:
        return json.loads(proc.stdout)


def _cover(p, end, stats):
    """Return only independently checked claims. A timeout leaves the LP bound."""
    if len(p['rows']) > 128 or not cover56.eligible(p):
        return
    prices = _prices(p, min(monotonic() + 3.0, end))
    if prices is None:
        return
    data = cover56.Instance(p, prices)
    result = _search(data, end - 0.6)
    if not result or not result.get('point'):
        return
    stats.update(ran=True, method='exact_cover', nodes=result['nodes'], exclusion=False)
    indices = result['point']
    if not all(type(j) is int and 0 <= j < len(data.cost) for j in indices):
        return
    x = ['0'] * len(data.cost)
    for j in indices:
        x[j] = '1'
    proof = dict(point=x, prices=list(map(str, prices)))
    target = sum(data.cost[j] for j in indices)

    def tick():
        if monotonic() >= end:
            raise cover56.WorkLimit('Cover replay timed out')

    # The Rust completion flag is just a scheduling hint. Python rebuilds
    # the full exclusion independently before exporting any stronger bound.
    if result['completed'] and target > data.base and monotonic() < end:
        proposal = dict(proof, cover56=str(Fraction(target, data.scale)))
        with suppress(ValueError):
            checked = check.report(p, proposal, tick=tick)
            stats['exclusion'] = True
            return proposal, checked
    return proof, check.report(p, proof)


def solve(p, end, stats, hybrid, hybrid_result, *, initial=None):
    """Fall back to the existing portfolio on ordinary matrices."""
    big = expanded(p)
    if not any(p['integer']) and p['rows'] and monotonic() < end:
        from advance import equitable60
        with suppress(ValueError, RuntimeError, ArithmeticError):
            proof = equitable60.solve(p, min(end - 0.5, monotonic() + 4.0))
            if proof is not None:
                stats.update(ran=True, method='equitable_partition')
                return proof, None
    if any(p['integer']) and monotonic() < end:
        with suppress(ValueError, RuntimeError, ArithmeticError, OSError, subprocess.TimeoutExpired):
            result = _cover(p, end, stats)
            if result is None and monotonic() + 0.15 < end:
                from advance import project57
                result = project57.supported(p, end, stats)
            if result is not None:
                if not hybrid or result[1]['absolute_gap'] == '0':
                    return result
                return _hybrid(p, result[0], end, hybrid_result)
    seed = None
    if any(p['integer']) and monotonic() + 0.1 < end:
        from advance import construct61, start61
        with suppress(ValueError, RuntimeError, ArithmeticError):
            info = {}
            seed = construct61.point(p, min(end, monotonic()+0.55/clock.SCALE), info)
            if seed is not None and 'pattern_prices' in info:
                cert = dict(kind='pattern_prices', weights=info['pattern_prices'])
                proof = dict(point=list(map(str, seed)), prices=None, cuts=cert)
                checked = check.report(p, proof)
                if checked['absolute_gap'] == '0':
                    stats.update(ran=True, method='pattern_prices')
                    return proof, checked
        if not all(p['integer']):
            from advance import blocks61
            for method, propose, budget in (
                ('difference_constraints', start61.differences, 1.0),
                ('repeated_blocks', blocks61.propose, 1.8),
            ):
                if monotonic()+0.1 >= end:
                    break
                with suppress(ValueError, RuntimeError, ArithmeticError, ImportError):
                    pair = propose(p, min(end, monotonic()+budget))
                    if pair is not None:
                        point, prices = pair
                        proof = dict(point=list(map(str, point)), prices=list(map(str, prices)))
                        checked = check.report(p, proof)
                        if checked['absolute_gap'] == '0':
                            stats.update(ran=True, method=method)
                            return proof, checked
    if not big:
        if seed is not None and initial is not None:
            initial.append(seed)
        return
    from advance import sparse56
    stats.update(method='sparse_lp')
    proof = sparse56.solve(p, end - (2.0 if hybrid else 0), stats, seed=seed)
    if hybrid and any(p['integer']):
        return _hybrid(p, proof, end, hybrid_result)
    return proof, None


def _hybrid(p, proof, end, stats):
    from advance import hybrid
    incumbent = proof and proof['point']
    point = list(map(Fraction, incumbent)) if incumbent else None
    with suppress(ValueError, RuntimeError, ArithmeticError):
        candidate = hybrid.improve(p, point, end, stats=stats)
        if candidate is not None:
            cost = exact56.objective(p, candidate)
            if point is None or cost < exact56.objective(p, point):
                tokens = list(map(str, candidate))
                if max(map(len, tokens)) <= 2048:
                    proof = dict(proof or {'prices': None}, point=tokens)
    return proof, None
