"""One v12 run followed by two incumbent searches. Keep v12's proof intact."""
from fractions import Fraction
import json
from pathlib import Path
import runpy
import sys
from time import monotonic

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from milp.model import parse
from milp.verify import objective


def stage(search, p, incumbent, cost, lower, start, end):
    """Expose only checked, strictly better points. Record even unsuccessful searches."""
    events = []
    counts = dict(offered=0, rejected=0)

    def offer(x):
        nonlocal incumbent, cost
        counts['offered'] += 1
        try:
            value = objective(p, x)
        except ValueError:
            counts['rejected'] += 1
            return False
        if (cost is not None and value >= cost) or monotonic() >= end:
            return False
        incumbent, cost = list(map(Fraction, x)), value
        events.append(dict(seconds=monotonic()-start, objective=str(value),
                           point=list(map(str, incumbent))))
        return True

    if p is None:
        stop = 'unsupported'
    elif lower is not None and cost == lower:
        stop = 'proved'
    elif monotonic() >= end:
        stop = 'no_budget'
    else:
        search(p, None if incumbent is None else incumbent.copy(), end, offer)
        if monotonic() >= end:
            stop = 'time_limit'
        elif events:
            stop = 'improved'
        elif counts['offered'] == 0:
            stop = 'no_proposal'
        elif counts['offered'] == counts['rejected']:
            stop = 'rejected'
        else:
            stop = 'no_improvement'
    return incumbent, cost, dict(events=events, seconds=monotonic()-start, stop=stop, **counts)


def run(path, binary, start, deadline, polish_s, refine_s):
    sys.argv = [str(HERE/'worker.py'), 'v12', str(path), str(deadline), binary]
    runpy.run_path(sys.argv[0], run_name='__main__')
    record = json.loads(Path('result.json').read_bytes())
    result = dict(v12=dict(record=record, seconds=monotonic()-start))
    lower = Fraction(record['lower']) if 'lower' in record else None
    cost = Fraction(record['objective']) if 'objective' in record else None
    if record.get('claim') in ('exact_optimal', 'exact_integer_optimal'):
        lower = cost
    try:
        p = parse(path.read_bytes())
    except ValueError:
        p = None
    incumbent = None
    if p is not None and cost is not None:
        if record.get('route') == 'sparse':
            values = record['proof']['point']
        else:
            values = [record['point'][name] for name in p['names']]
        incumbent = list(map(Fraction, values))
        if objective(p, incumbent) != cost:
            raise ValueError('Mismatched v12 point')

    from milp import polish, refine
    for version, search, budget in [('v13', polish.improve, polish_s), ('v14', refine.improve, refine_s)]:
        end = min(deadline, monotonic() + budget)
        incumbent, cost, result[version] = stage(search, p, incumbent, cost, lower, start, end)
    Path('stages.json').write_text(json.dumps(result, allow_nan=False))


if __name__ == '__main__':
    run(Path(sys.argv[1]), sys.argv[2], *map(float, sys.argv[3:]))
