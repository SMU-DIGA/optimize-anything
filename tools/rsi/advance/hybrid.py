"""Optional additional MIP incumbent. Neither a status nor a floating bound is evidence."""
from fractions import Fraction as F
from math import isfinite
from time import monotonic
from milp.dual import _relaxation, solve_lp
from milp.primal import _recover
from milp.verify import objective


def improve(p, point, end, *, stats=None):
    import highspy as h
    if end - monotonic() < 0.2:
        return
    try:
        lp = _relaxation(p, None)
        lp.integrality_ = [h.HighsVarType.kInteger if flag else h.HighsVarType.kContinuous
                           for flag in p['integer']]
        m = h.Highs()
        for key, v in [('output_flag', False), ('threads', 1), ('parallel', 'off'),
                       ('mip_abs_gap', 0.0), ('mip_rel_gap', 0.0)]:
            if m.setOptionValue(key, v) != h.HighsStatus.kOk:
                return
        if m.passModel(lp) == h.HighsStatus.kError:
            return
        reserve = 0.08 if all(p['integer']) else 0.35
        # Bound this phase even on easy instances with a rapidly found incumbent.
        left = min(3.8, end - monotonic() - reserve)
        if left <= 0 or m.setOptionValue('time_limit', left) != h.HighsStatus.kOk:
            return
        if stats is not None:
            stats['ran'] = True
        if m.run() == h.HighsStatus.kError:
            return
        s = m.getSolution()
        if not s.value_valid or not all(map(isfinite, s.col_value)):
            return
        values = s.col_value
        fixed = {j: round(x) for j,x in enumerate(values) if p['integer'][j]}
        if len(fixed) == len(values):
            return [F(fixed[j]) for j in range(len(values))]
        if point and m.getObjectiveValue() > float(objective(p, point)) + 1e-6:
            return
        fit = [F(fixed[j]) if j in fixed else F(x).limit_denominator(1000000)
               for j,x in enumerate(values)]
        try:
            objective(p, fit)
            return fit
        except ValueError:
            continuous = solve_lp(p, end, fixed)
            if continuous is not None:
                return _recover(p, continuous, end)
    except (OverflowError, ValueError, RuntimeError):
        return
