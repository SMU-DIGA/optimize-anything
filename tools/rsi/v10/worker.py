"""MILP research worker. A failed proposal leaves the verified v8 result intact."""
from fractions import Fraction
import json
from pathlib import Path
import sys
from time import monotonic

RSI = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RSI/'v7'), str(RSI)]
from v7.worker import improve, oa, remaining
from v7.mps import parse
from v7.verify import verify as root_verify
from v8.worker import refine
from v8.verify import supported as packing
from v10.neighborhood import propose
from v10.verify import verify


def extend(p, prior, end):
    if (prior.get('route') != 'lp' or prior.get('claim') != 'certified_interval'
            or packing(p) or monotonic() >= end-1):
        return prior
    old = prior['proof']
    if any(k == 'E' for k, _, _ in p['rows']):
        point = propose(p, old['point'], end-1)
        if point is None:
            return prior
        proof, check = dict(old, point=point), root_verify
    else:
        from v10.tree import search
        proof, check = search(p, old, end-1), verify
        if proof is None:
            return prior
    try:
        objective, lower = check(p, proof)
    except ValueError:
        # For example a rationalized price can leave negative reduced
        # cost on a variable with no finite upper endpoint.
        return prior
    if objective > Fraction(prior['objective']) or lower < Fraction(prior['lower']):
        return prior
    return dict(prior, route=proof['rule'], proof=proof, objective=str(objective),
                lower=str(lower), point=dict(zip(p['names'], proof['point'], strict=True)),
                claim='exact_optimal' if lower == objective else 'certified_interval')


if __name__ == '__main__':
    _, method, filename, deadline, binary = sys.argv
    if method != 'v10':
        raise ValueError('Expected v10')
    path, end = Path(filename), float(deadline)
    try:
        baseline = dict(oa(path, binary, end, positive_cost_box=True), route='unsupported')
        remaining(end)
        record = improve(path, baseline)
        if record.get('route') == 'lp':
            problem = parse(path.read_bytes())
            record = extend(problem, refine(problem, record, end), end)
        remaining(end)
    except TimeoutError:
        record = dict(status='time_limit')
    Path('result.json').write_text(json.dumps(record, allow_nan=False))
