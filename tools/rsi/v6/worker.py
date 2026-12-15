"""One timed invocation. No reference objectives, cached bases or generated witnesses."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'scaling'))
from matched_worker import copt, highs, oa, remaining


def run(engine, path, end, binary):
    if engine == 'copt':
        return copt(path, end)
    if engine == 'highs':
        return highs(path, end)
    route = 'v5'
    if engine == 'v6':
        from model import parse
        try:
            lp = parse(path.read_bytes())
        except ValueError:
            route = 'unsupported'
        else:
            from basis import solve
            remaining(end)
            proof = solve(lp)
            remaining(end)
            if proof:
                iterations = proof.pop('iterations')
                return dict(route='basis', status='optimal_candidate', claim='exact_optimal',
                            iterations=iterations, objective=proof['objective'], proof=proof)
            route = 'no_basis'
    return dict(oa(path, binary, end, positive_cost_box=True), route=route)


if __name__ == '__main__':
    _, method, model_file, deadline, solver = sys.argv
    try:
        record = run(method, Path(model_file), float(deadline), solver)
    except TimeoutError:
        record = dict(status='time_limit')
    Path('result.json').write_text(json.dumps(record, allow_nan=False))
