"""Keep every v10 certificate. Try the sparse route only when there is none."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from time import monotonic

RSI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RSI))


def extend(raw, primal, end):
    from milp.model import parse
    from milp.verify import bound, objective
    try:
        p = parse(raw)
    except ValueError as exc:
        return dict(status='unsupported', reason=str(exc))

    from milp.dual import propose
    prices, seed = propose(p, min(end - 1, monotonic() + 4))
    zeros = [0] * len(p['rows'])
    box = bound(p, zeros)
    lower = bound(p, prices) if prices is not None else None
    if box is not None and (lower is None or lower <= box):
        lower, prices = box, zeros

    point = upper = None
    if primal and monotonic() < end - 1:
        from milp.primal import propose as incumbent
        trial = incumbent(p, seed, end - 0.5)
        if trial is not None:
            try:
                upper = objective(p, trial)
                point = list(map(str, trial))
            except ValueError:
                pass  # A rejected point cannot invalidate a verified lower bound.
    if lower is None and upper is None:
        return dict(status='no_certificate')
    proof = dict(model=sha256(raw).hexdigest(), point=point,
                 prices=list(map(str, prices)) if lower is not None else None)
    result = dict(status='checked', proof=proof)
    if upper is not None:
        result['objective'] = str(upper)
    if lower is not None:
        result['lower'] = str(lower)
    if box is not None:
        result['box'] = str(box)
    return result


if __name__ == '__main__':
    _, engine, filename, deadline, binary = sys.argv
    if engine not in ('v10', 'v11', 'v12'):
        raise ValueError('Unknown version')
    sys.argv[1] = 'v10'
    runpy.run_path(str(RSI/'v10/worker.py'), run_name='__main__')
    path = Path('result.json')
    record = json.loads(path.read_bytes())
    if engine != 'v10' and 'proof' not in record and 'bundle' not in record:
        status = record['status']
        record = dict(extend(Path(filename).read_bytes(), engine == 'v12', float(deadline)),
                      route='sparse', initial_status=status)
        path.write_text(json.dumps(record, allow_nan=False))
