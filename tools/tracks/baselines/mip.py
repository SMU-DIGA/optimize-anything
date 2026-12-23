"""External solvers for mixed-integer programs in MPS form. One thread, same limit.

Points are reported as the solver returns them, except that integer columns are
rounded and values are clipped to their bounds, which only helps the solver. Bounds
come without evidence that the checker can repeat, so they are only statistics.
"""
import argparse
from fractions import Fraction as F
from math import gcd, inf, isfinite, lcm, nextafter
from pathlib import Path
import time

from . import BEST, quiet, watch_scip

START = time.monotonic()
KEEP = []


def left(seconds, reserve=0.1):
    return max(0.01, seconds - (time.monotonic() - START) - reserve)


def inside(bound, towards):
    """The nearest double of a long decimal can lie outside the bound by less than one step."""
    digits = repr(abs(bound)).split('e')[0].replace('.', '').strip('0')
    return nextafter(bound, towards) if isfinite(bound) and len(digits) >= 12 else bound


def tidy(values, integer, lower, upper):
    lower = [a if a == b else inside(a, inf) for a, b in zip(lower, upper)]
    upper = [b if a == b else inside(b, -inf) for a, b in zip(lower, upper)]
    return [int(round(v)) if whole and isfinite(v) else min(max(v, low), high)
            for v, whole, low, high in zip(values, integer, lower, upper, strict=True)]


def highs(path, seconds, seed):
    """HiGHS branch and cut."""
    import highspy
    h = highspy.Highs()
    for key, value in dict(output_flag=False, threads=1, random_seed=seed, mip_rel_gap=0.0).items():
        h.setOptionValue(key, value)
    if h.readModel(str(path)) == highspy.HighsStatus.kError:
        raise SystemExit('HiGHS cannot read the model')
    h.setOptionValue('time_limit', left(seconds))
    trace = []
    lp = h.getLp()
    kinds = [k == highspy.HighsVarType.kInteger for k in lp.integrality_] or [False]*lp.num_col_
    lower, upper = list(lp.col_lower_), list(lp.col_upper_)

    def improved(e):
        trace.append((time.monotonic() - START, e.data_out.objective_function_value))
        x = e.data_out.mip_solution  # A bare pointer that does not know its length.
        BEST.offer(objective=trace[-1][1], solution=tidy([x[j] for j in range(len(kinds))], kinds, lower, upper), trace=trace)
    h.cbMipImprovingSolution += improved
    h.run()
    info = h.getInfo()
    found = info.primal_solution_status == highspy.SolutionStatus.kSolutionStatusFeasible
    return dict(objective=info.objective_function_value if found else None,
                solution=tidy(h.getSolution().col_value, kinds, lower, upper) if found else None,
                trace=trace, stats=dict(status=h.modelStatusToString(h.getModelStatus()), version=h.version(),
                                        unchecked_bound=info.mip_dual_bound if isfinite(info.mip_dual_bound) else None))


def scip(path, seconds, seed):
    """SCIP branch and cut."""
    from pyscipopt import Model
    m = Model()
    m.hideOutput()
    m.readProblem(str(path))
    for key, value in {'randomization/randomseedshift': seed, 'lp/threads': 1, 'parallel/maxnthreads': 1,
                       'limits/time': left(seconds), 'limits/gap': 0.0, 'timing/clocktype': 2}.items():
        m.setParam(key, value)
    # The reader drops no column, but its order is by creation. The checker needs the order of the file.
    known = {v.name: v for v in m.getVars()}
    x = [known[name] for name in columns(path)]
    kinds = [v.vtype() != 'CONTINUOUS' for v in x]
    lower, upper = [v.getLbOriginal() for v in x], [v.getUbOriginal() for v in x]

    def collect(s):
        return tidy([s[v] for v in x], kinds, lower, upper)
    watch_scip(m, collect)
    m.setParam('limits/time', left(seconds))
    m.optimizeNogil()
    KEEP.append(m)
    found = m.getNSols() > 0
    bound = m.getDualbound()
    return dict(objective=m.getObjVal() if found else None,
                solution=collect(m.getBestSol()) if found else None, trace=[],
                stats=dict(status=m.getStatus(), version=m.version(),
                           unchecked_bound=bound if abs(bound) < 1e20 else None))


def columns(path):
    """Column names in file order."""
    names, inside = [], False
    with open(path, encoding='ascii') as f:
        for line in f:
            if not line[:1].isspace():
                if inside and line[:1] not in ('*', '\n', ''):
                    break
                inside = inside or line.startswith('COLUMNS')
            elif inside:
                words = line.split()
                if len(words) > 1 and words[1].strip('\'"') != 'MARKER' and (not names or names[-1] != words[0]):
                    names.append(words[0])
    return names


def cpsat(path, seconds, seed, mixed=True):
    """OR-Tools CP-SAT on pure integer models whose rows scale to 64-bit integers.

    Columns without a finite bound are cut at 2^31 in size, which can only lose points.
    """
    from ortools.sat.python import cp_model
    from ..check.mip import parse
    p = parse(path.read_bytes())
    if not all(p['integer']):
        raise SystemExit('CP-SAT needs a pure integer model')
    big = 2**31
    m = cp_model.CpModel()
    box = [(int(-big if a is None else -(-a//1)), int(big if b is None else b//1)) for a, b in zip(p['lower'], p['upper'])]
    x = [m.new_int_var(a, b, '') for a, b in box]

    def scaled(entries, sides=()):
        k = lcm(*(v.denominator for _, v in entries), *(s.denominator for s in sides if s is not None)) if entries else 1
        whole = [(j, int(v*k)) for j, v in entries]
        g = gcd(*(v for _, v in whole)) or 1
        whole = [(j, v//g) for j, v in whole]
        if sum(abs(v)*max(map(abs, box[j])) for j, v in whole) >= 2**62:
            raise SystemExit('A row does not fit 64-bit integers')
        return whole, F(k, g)

    for low, row, high in p['rows']:
        entries, k = scaled(list(row.items()), (low, high))
        a = cp_model.INT_MIN if low is None else int(-(-low*k//1))
        b = cp_model.INT_MAX if high is None else int(high*k//1)
        m.add_linear_constraint(cp_model.LinearExpr.weighted_sum([x[j] for j, _ in entries], [v for _, v in entries]), a, b)
    entries, k = scaled([(j, c) for j, c in enumerate(p['cost']) if c])
    m.minimize(cp_model.LinearExpr.weighted_sum([x[j] for j, _ in entries], [v for _, v in entries]))
    trace = []

    class Log(cp_model.CpSolverSolutionCallback):
        def on_solution_callback(self):
            trace.append((time.monotonic() - START, self.objective_value/float(k) + float(p['offset'])))

    s = cp_model.CpSolver()
    s.parameters.num_workers = 1
    # One worker alone uses a single strategy and no large neighbourhoods. Neither way is always better.
    s.parameters.interleave_search = mixed
    s.parameters.random_seed = seed
    s.parameters.max_time_in_seconds = left(seconds)
    status = s.solve(m, Log())
    found = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    bound = s.best_objective_bound/float(k) + float(p['offset'])
    return dict(objective=s.objective_value/float(k) + float(p['offset']) if found else None,
                solution=[s.value(v) for v in x] if found else None, trace=trace,
                stats=dict(status=s.status_name(status), unchecked_bound=bound if abs(bound) < inf else None))


METHODS = {'highs': highs, 'scip': scip, 'cpsat': cpsat,
           'cpsat-single': lambda *a: cpsat(*a, mixed=False)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('method', choices=METHODS)
    parser.add_argument('input', type=Path)
    parser.add_argument('--time', type=float, default=30)
    parser.add_argument('--seed', type=int, default=1)
    args = parser.parse_args()
    answer = quiet()
    base = dict(method=args.method, bound=None, evidence=None)
    BEST.guard(answer, args.time - (time.monotonic() - START) + 0.2, **base)
    BEST.emit(answer, base | METHODS[args.method](args.input, args.time, args.seed))


if __name__ == '__main__':
    main()
