"""Run v7, then close eligible integer packing gaps with a separate proof rule."""
import json
from pathlib import Path
import sys
from time import monotonic

RSI = Path(__file__).resolve().parents[1]
# The archived v7 worker uses local absolute imports. Keep its modules first.
sys.path[:0] = [str(RSI/'v7'), str(RSI)]
from v7.worker import improve, oa, remaining
from v7.mps import parse
from v8.search import search
from v8.verify import supported, verify, WorkLimit


def refine(p, prior, end):
    if prior.get('route') != 'lp' or prior['claim'] != 'certified_interval' or not supported(p):
        return prior
    old = prior['proof']
    point, finished = search(p, old, deadline=end-2)
    proof = dict(old, point=list(map(str, point)))
    if finished and monotonic() < end-1:
        try:
            objective, lower = verify(p, dict(proof, rule='packing'))
        except WorkLimit:
            pass
        else:
            proof['rule'] = 'packing'
            return dict(prior, route='packing', proof=proof, claim='exact_optimal',
                        point=dict(zip(p['names'], proof['point'], strict=True)),
                        objective=str(objective), lower=str(lower))
    # The incomplete traversal is not evidence. Only an improved feasible
    # solution can be combined with the independently checked old LP bound.
    if proof['point'] == old['point']:
        return prior
    objective, lower = verify(p, proof)
    return dict(prior, point=dict(zip(p['names'], proof['point'], strict=True)),
                proof=proof, objective=str(objective), lower=str(lower),
                claim='exact_optimal' if objective == lower else 'certified_interval')


if __name__ == '__main__':
    _, method, filename, deadline, binary = sys.argv
    if method != 'v8':
        raise ValueError('Expected v8')
    path, end = Path(filename), float(deadline)
    try:
        baseline = dict(oa(path, binary, end, positive_cost_box=True), route='unsupported')
        remaining(end)
        record = improve(path, baseline)
        if record.get('route') == 'lp':
            record = refine(parse(path.read_bytes()), record, end)
        remaining(end)
    except TimeoutError:
        record = dict(status='time_limit')
    Path('result.json').write_text(json.dumps(record, allow_nan=False))
