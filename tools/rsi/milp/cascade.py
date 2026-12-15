"""Run the frozen v14 process and extend its checked endpoints in the same budget."""
from fractions import Fraction as F
import json
from pathlib import Path
import sys
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from milp import improve
from milp.model import parse
from milp.verify import objective


def incumbent(p, result):
    """Take the latest accepted event, or the original v12 point."""
    record = result['v12']['record']
    for key in ('v14', 'v13'):
        if result[key]['events']:
            event = result[key]['events'][-1]
            return list(map(F, event['point'])), F(event['objective'])
    if 'objective' not in record:
        return None, None
    values = (record['proof']['point'] if record.get('route') == 'sparse'
              else [record['point'][name] for name in p['names']])
    return list(map(F, values)), F(record['objective'])


def strengthen(p, lower, cost, start, end):
    from milp import bounds17, check17

    if p is None:
        reason = 'unsupported'
    elif lower is not None and lower == cost:
        reason = 'proved'
    elif monotonic() >= end:
        reason = 'no_budget'
    else:
        proof = bounds17.propose(p, lower, end)
        reason = 'time_limit' if monotonic() >= end else 'no_proposal'
        if proof is not None and monotonic() < end:
            try:
                value = check17.verify(p, proof)
            except ValueError:
                reason = 'rejected'
            else:
                if monotonic() >= end:
                    reason = 'time_limit'
                elif cost is not None and value > cost:
                    raise ValueError('Bound contradicts a checked point')
                elif lower is None or value > lower:
                    return value, dict(stop='improved', lower=str(value), certificate=proof,
                                       seconds=monotonic()-start)
                else:
                    reason = 'no_improvement'
    return lower, dict(stop=reason, seconds=monotonic()-start)


def run(path, binary, start, deadline, polish, refine, bound_s, repair_s, neighborhood_s):
    improve.run(path, binary, start, deadline, polish, refine)
    out = Path('stages.json')
    result = json.loads(out.read_bytes())
    record = result['v12']['record']
    lower = F(record['lower']) if 'lower' in record else None
    if record.get('claim') in ('exact_optimal', 'exact_integer_optimal'):
        lower = F(record['objective'])
    if monotonic() >= deadline or record['status'] == 'unsupported':
        stop = 'no_budget' if monotonic() >= deadline else 'unsupported'
        result['v17'] = dict(stop=stop, seconds=monotonic()-start)
        for version in ('v18', 'v19'):
            result[version] = dict(stop=stop, seconds=monotonic()-start, offered=0, rejected=0, events=[])
    else:
        p = parse(path.read_bytes())
        point, cost = incumbent(p, result)
        if point is not None and objective(p, point) != cost:
            raise ValueError('v14 point mismatch')
        lower, result['v17'] = strengthen(p, lower, cost, start, min(deadline, monotonic()+bound_s))

        from milp import repair18, neighborhood19
        for version, search, budget in [('v18', repair18.improve, repair_s),
                                        ('v19', neighborhood19.improve, neighborhood_s)]:
            end = min(deadline, monotonic()+budget)
            point, cost, result[version] = improve.stage(search, p, point, cost, lower, start, end)
            if lower is not None and cost is not None and lower > cost:
                raise ValueError('Inconsistent verified interval')
    out.write_text(json.dumps(result, allow_nan=False))


if __name__ == '__main__':
    run(Path(sys.argv[1]), sys.argv[2], *map(float, sys.argv[3:]))
