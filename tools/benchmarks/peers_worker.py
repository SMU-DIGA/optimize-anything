"""One cold process per peer attempt. Reference values never enter this process."""
import json
from math import isfinite
from pathlib import Path
import sys
from time import monotonic

TARGET = 0.01
HUGE = 1e29


class Clock:
    """Seconds since launch for the first solution and the first reported gap within the target."""

    def __init__(self, start):
        self.start, self.first, self.target = start, None, None

    def see(self, upper, lower):
        if upper is None or not isfinite(upper) or abs(upper) >= HUGE:
            return
        now = monotonic() - self.start
        if self.first is None:
            self.first = now
        if (self.target is None and lower is not None and isfinite(lower) and abs(lower) < HUGE
                and upper - lower <= TARGET * max(1.0, abs(upper))):
            self.target = now


def remaining(end):
    seconds = end - monotonic()
    if seconds <= 0:
        raise TimeoutError
    return seconds


def highs(path, end, clock):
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
        def watch(event):
            clock.see(event.data_out.mip_primal_bound, event.data_out.mip_dual_bound)
        h.cbMipImprovingSolution.subscribe(watch)
        h.cbMipInterrupt.subscribe(watch)
    for key, value in [('threads', 1), ('primal_feasibility_tolerance', 1e-6),
                       ('mip_feasibility_tolerance', 1e-6), ('mip_rel_gap', 0.0),
                       ('mip_abs_gap', 0.0), ('time_limit', remaining(end))]:
        if h.setOptionValue(key, value) != hp.HighsStatus.kOk or h.getOptionValue(key)[1] != value:
            raise ValueError(f'HiGHS ignored {key}')
    h.run()
    code = h.getModelStatus()
    names = {hp.HighsModelStatus.kOptimal: 'optimal', hp.HighsModelStatus.kTimeLimit: 'time_limit',
             hp.HighsModelStatus.kInfeasible: 'infeasible'}
    result = dict(status=names.get(code, 'other'), cols=h.getNumCol(), rows=h.getNumRow(), integer=integer)
    info = h.getInfo()
    if info.primal_solution_status == hp.SolutionStatus.kSolutionStatusFeasible:
        result['objective'] = h.getObjectiveValue()
    if integer:
        result.update(bound=info.mip_dual_bound, nodes=info.mip_node_count)
    elif result['status'] == 'optimal':
        result['bound'] = result['objective']
    return result


def copt(path, end, clock):
    import coptpy as cp
    env = cp.Envr()
    m = env.createModel()
    m.setParam('Logging', 0)
    m.read(str(path))
    if m.ObjSense != cp.COPT.MINIMIZE:
        raise ValueError('Expected minimization')
    integer = bool(m.IsMIP)
    result = dict(cols=m.Cols, rows=m.Rows, integer=integer)
    if integer:
        class Watch(cp.CallbackBase):
            def callback(self):
                clock.see(self.getInfo(cp.COPT.CBInfo.BestObj), self.getInfo(cp.COPT.CBInfo.BestBnd))
        m.setCallback(Watch(), cp.COPT.CBCONTEXT_MIPSOL | cp.COPT.CBCONTEXT_MIPNODE)
    for option, value in [('Threads', 1), ('FeasTol', 1e-6), ('IntTol', 1e-6),
                          ('RelGap', 0.0), ('AbsGap', 0.0), ('TimeLimit', remaining(end))]:
        m.setParam(option, value)
        if m.getParam(option) != value:
            raise ValueError(f'COPT ignored {option}')
    try:
        m.solve()
    except cp.CoptError as error:
        # The size-limited mode refuses models above its row and column limits.
        if error.retcode != 4:
            raise
        return dict(result, status='license_limit')
    names = {cp.COPT.OPTIMAL: 'optimal', cp.COPT.TIMEOUT: 'time_limit', cp.COPT.INFEASIBLE: 'infeasible'}
    result['status'] = names.get(m.Status, 'other')
    if integer:
        if m.HasMipSol:
            result['objective'] = m.BestObj
        result.update(bound=m.BestBnd, nodes=m.NodeCnt)
    elif result['status'] == 'optimal':
        result.update(objective=m.LpObjval, bound=m.LpObjval)
    return result


def finite(value):
    return value if type(value) in (int, float) and isfinite(value) and abs(value) < HUGE else None


if __name__ == '__main__':
    _, engine, filename, start, deadline, output = sys.argv
    clock = Clock(float(start))
    try:
        answer = {'copt': copt, 'highs': highs}[engine](Path(filename), float(deadline), clock)
    except TimeoutError:
        answer = dict(status='time_limit')
    done = monotonic() - clock.start
    for key in ('objective', 'bound'):
        answer[key] = finite(answer.get(key))
    clock.see(answer['objective'], answer['bound'])
    answer.update(first_s=clock.first, target_s=clock.target,
                  proof_s=done if answer['status'] == 'optimal' else None)
    Path(output).write_text(json.dumps(answer, allow_nan=False))
