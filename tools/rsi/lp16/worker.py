"""Two cumulative proof attempts. The only worker inputs are the MPS and time budget."""
from fractions import Fraction
import json
from pathlib import Path
import sys
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lp16.reader import read
from lp16.recover import approximate, certified, reconstruct
from milp.dual import solve_lp
from milp.verify import objective


def solve(raw, start, end, lp_limit):
    result = {}

    def checkpoint(stage, reason):
        result[stage] = dict(status=reason, seconds=monotonic()-start)

    def finish(stage, proof):
        result['proof'] = proof
        result['objective'] = str(objective(p, list(map(Fraction, proof['point']))))
        checkpoint(stage, 'proved')
        if stage == 'v15':
            result['v16'] = result['v15'].copy()
        return result

    try:
        p = read(raw)
    except ValueError:
        checkpoint('v15', 'reader')
        checkpoint('v16', 'reader')
        return result
    model = solve_lp(p, min(monotonic()+lp_limit, end))
    if model is None:
        checkpoint('v15', 'no_basis')
        checkpoint('v16', 'no_basis')
        return result

    import highspy
    proof = approximate(p, model)
    if proof is not None:
        return finish('v15', proof)
    checkpoint('v15', 'fit_failed')
    basis = model.getBasis()
    left = end-monotonic()
    if left > 0:
        for key, value in [('dual_feasibility_tolerance', 1e-10),
                           ('primal_feasibility_tolerance', 1e-10), ('time_limit', min(left, lp_limit))]:
            if model.setOptionValue(key, value) != highspy.HighsStatus.kOk:
                raise ValueError('Unexpected simplex option')
        if (model.run() != highspy.HighsStatus.kError and
                model.getModelStatus() == highspy.HighsModelStatus.kOptimal):
            basis = model.getBasis()
    pair = reconstruct(p, basis, end)
    proof = certified(p, pair)
    if proof is not None:
        return finish('v16', proof)
    reason = 'factor_limit_or_singular' if pair is None else 'certificate_failed'
    checkpoint('v16', 'time_limit' if monotonic() >= end else reason)
    return result


if __name__ == '__main__':
    record = solve(Path('model.mps').read_bytes(), *map(float, sys.argv[1:]))
    Path('result.json').write_text(json.dumps(record, allow_nan=False))
