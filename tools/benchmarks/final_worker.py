"""One cold HiGHS process per final attempt, with incumbents kept across a hard stop.

HiGHS only tests its time limit between phases. A run that overshoots is
stopped by the collector, which used to discard every solution found before
the deadline. This worker records each incumbent as it is reported. Options
match peers_worker.highs. Reference values never enter this process.
"""
import json
from math import isfinite
import os
from pathlib import Path
import sys
from time import monotonic

HUGE = 1e29
REFRESH = 0.5


def finite(value):
    return value if type(value) in (int, float) and isfinite(value) and abs(value) < HUGE else None


def save(path, answer):
    """Replace atomically. A stopped process never leaves half a record."""
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(answer, allow_nan=False))
    os.replace(temp, path)


class Incumbent:
    """Best reported objective and bound, written only before the deadline."""

    def __init__(self, path, start, deadline):
        self.path, self.start, self.deadline = path, start, deadline
        self.objective = self.bound = None
        self.written = 0.0

    def see(self, objective, bound, force=False):
        objective, bound = finite(objective), finite(bound)
        now = monotonic()
        if now > self.deadline:
            return
        if objective is not None and (self.objective is None or objective < self.objective):
            self.objective, force = objective, True
        if bound is not None and self.objective is not None:
            self.bound = bound if self.bound is None else max(self.bound, bound)
        if self.objective is None or not (force or now - self.written >= REFRESH):
            return
        self.written = now
        save(self.path, dict(status='checkpoint', objective=self.objective, bound=self.bound,
                             at_s=now - self.start))


def solve(path, start, deadline, partial):
    import highspy as hp
    h = hp.Highs()
    h.setOptionValue('output_flag', False)
    if h.readModel(str(path)) == hp.HighsStatus.kError:
        return dict(status='import_error')
    lp = h.getLp()
    if lp.sense_ != hp.ObjSense.kMinimize:
        raise ValueError('Expected minimization')
    integer = bool(lp.integrality_)
    if integer:
        best = Incumbent(partial, start, deadline)
        h.cbMipImprovingSolution.subscribe(
            lambda e: best.see(e.data_out.objective_function_value, e.data_out.mip_dual_bound, True))
        h.cbMipInterrupt.subscribe(
            lambda e: best.see(e.data_out.mip_primal_bound, e.data_out.mip_dual_bound))
    left = deadline - monotonic()
    if left <= 0:
        return dict(status='time_limit')
    for key, value in [('threads', 1), ('primal_feasibility_tolerance', 1e-6),
                       ('mip_feasibility_tolerance', 1e-6), ('mip_rel_gap', 0.0),
                       ('mip_abs_gap', 0.0), ('time_limit', left)]:
        if h.setOptionValue(key, value) != hp.HighsStatus.kOk or h.getOptionValue(key)[1] != value:
            raise ValueError(f'HiGHS ignored {key}')
    h.run()
    names = {hp.HighsModelStatus.kOptimal: 'optimal', hp.HighsModelStatus.kTimeLimit: 'time_limit',
             hp.HighsModelStatus.kInfeasible: 'infeasible'}
    result = dict(status=names.get(h.getModelStatus(), 'other'))
    info = h.getInfo()
    if info.primal_solution_status == hp.SolutionStatus.kSolutionStatusFeasible:
        result['objective'] = h.getObjectiveValue()
    if integer:
        result['bound'] = info.mip_dual_bound
    elif result['status'] == 'optimal':
        result['bound'] = result['objective']
    return result


if __name__ == '__main__':
    _, filename, start, deadline, output = sys.argv
    output = Path(output)
    answer = solve(Path(filename), float(start), float(deadline), output.with_name(output.name + '.partial'))
    save(output, dict(status=answer['status'], objective=finite(answer.get('objective')),
                      bound=finite(answer.get('bound')), at_s=monotonic() - float(start)))
