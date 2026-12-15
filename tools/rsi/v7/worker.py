"""v7 integer portfolio. Never read an objective target or solve with a peer."""
from fractions import Fraction
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'scaling'))
from matched_worker import oa, remaining


def improve(path, baseline):
    from mps import parse
    from residual import propose as residual
    from root import propose as relax
    from cover import improve as cover
    from verify import verify

    if baseline.get('claim') == 'exact_optimal':
        return baseline
    try:
        p = parse(path.read_bytes())
    except ValueError:
        return baseline
    x = [baseline['point'][j] for j in p['names']] if 'point' in baseline else None
    root = relax(p, x)
    if root is None:
        return baseline
    x = root['point']
    rule = 'lp'
    if (candidate := residual(p)) is not None:
        new, proved = candidate
        def value(v):
            return sum(c*Fraction(z) for c,z in zip(p['cost'],v,strict=True))
        if x is None or value(new) <= value(x):
            x = new
            if proved:
                rule = 'residual'
    elif (new := cover(p, x)) is not None:
        x = new
    if x is None:
        return baseline
    proof = dict(point=x, dual=root['dual'], rule=rule)
    objective, lower = verify(p, proof)
    if 'objective' in baseline and Fraction(baseline['objective']) < objective:
        return baseline
    if baseline.get('claim') not in (None,'exact_feasible') and objective != lower:
        return baseline
    return dict(status='verified_candidate', route=rule, proof=proof, objective=str(objective),
                lower=str(lower), point=dict(zip(p['names'], x, strict=True)),
                claim='exact_optimal' if lower == objective else 'certified_interval',
                initial_status=baseline['status'])


if __name__ == '__main__':
    _, method, filename, deadline, binary = sys.argv
    if method != 'v7':
        raise ValueError('Expected v7')
    end, path = float(deadline), Path(filename)
    try:
        # Every panel member is a MIP. v6 rejects the integer marker and uses this v5 path.
        baseline = dict(oa(path, binary, end, positive_cost_box=True), route='unsupported')
        remaining(end)
        record = improve(path, baseline)
        remaining(end)
    except TimeoutError:
        record = dict(status='time_limit')
    Path('result.json').write_text(json.dumps(record, allow_nan=False))
