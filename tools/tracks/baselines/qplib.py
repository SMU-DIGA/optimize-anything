"""External solvers for QPLIB models: SCIP, HiGHS and CP-SAT, one thread each.

The parser is the one of the checker. Points are rounded to integers and clamped
to the bounds before they are printed. For SCIP the rows that this breaks are repaired by
least squares, nothing else is. Bounds of these
solvers come without evidence, so they only appear in `stats`.
"""
import argparse
from fractions import Fraction as F
from math import gcd, inf, lcm
from pathlib import Path
import time

from . import BEST, quiet, watch_scip

START = time.monotonic()
KEEP = []
# Building the model, interpreter exit and output are not under the solver's own limit.
RESERVE = 0.15


def left(seconds):
    return max(0.05, seconds - RESERVE - (time.monotonic() - START))


def load(path):
    from ..check.qplib import Model
    return Model(path.read_bytes())


def number(v):
    return float(v[0]*10**v[1]) if v[1] >= 0 else v[0]/10**-v[1]


def floats(p):
    """The model with floats. Products carry their full coefficient, open sides are infinite."""
    side = lambda v, open_: open_ if v is None else float(v)
    return dict(
        c=[number(v) for v in p.c], constant=number(p.constant),
        quad=[(i, j, number(v)/2) for i, j, v in p.objective_quad],
        linear=[(r, j, number(v)) for r, j, v in p.row_linear],
        row_quad=[(r, i, j, number(v)/2) for r, i, j, v in p.row_quad],
        lo=[side(v, -inf) for v in p.lo], hi=[side(v, inf) for v in p.hi],
        lb=[side(v, -inf) for v in p.lb], ub=[side(v, inf) for v in p.ub])


def tidy(p, values):
    out = []
    for j, v in enumerate(values):
        v = round(v) if p.integer[j] else float(v)
        low, high = p.lb[j], p.ub[j]
        # Bounds of integers are rounded inwards here, bounds of the others are floats of the input text.
        if low is not None and v < low:
            v = int(-(-low//1)) if p.integer[j] else float(low)
        if high is not None and v > high:
            v = int(high//1) if p.integer[j] else float(high)
        out.append(v)
    return out


def restore(p, f, x):
    """Least change of the continuous values that repairs rows broken by the clamping of `tidy`. Gauss-Newton steps.

    SCIP accepts bounds within its tolerance, the checker does not. A flow of -9e-8 set to zero
    can break a balance with coefficients of 1000.
    """
    import numpy as np
    if p.n*p.m > 4_000_000 or not p.m:
        return x
    x = np.array(x, float)
    low, high, lo, hi = (np.array(f[k]) for k in ('lb', 'ub', 'lo', 'hi'))
    weight = np.maximum(1, np.minimum(np.where(np.isfinite(lo), abs(lo), inf), np.where(np.isfinite(hi), abs(hi), inf)))
    fixed = np.array(p.integer)
    best, least = x, inf
    for _ in range(6):
        rows, slope = np.zeros(p.m), np.zeros((p.m, p.n))
        for r, j, v in f['linear']:
            rows[r] += v*x[j]
            slope[r, j] += v
        for r, i, j, v in f['row_quad']:
            rows[r] += v*x[i]*x[j]
            slope[r, i] += v*x[j]
            slope[r, j] += v*x[i]
        miss = np.maximum(lo - rows, 0) - np.maximum(rows - hi, 0)
        worst = max(abs(miss)/weight)
        if worst < least:
            best, least = x, worst
        if worst < 2e-7 or worst > 1e-2:
            break
        # Rows at a side stay there, values at a bound stay as well.
        active = (abs(rows - lo) < 1e-5*weight) | (abs(rows - hi) < 1e-5*weight) | (miss != 0)
        free = ~fixed & (x > low) & (x < high)
        step = np.linalg.lstsq(slope[np.ix_(active, free)], miss[active], rcond=1e-12)[0]
        x = x.copy()
        x[free] = np.clip(x[free] + step, low[free], high[free])
    return [int(v) if i else float(v) for v, i in zip(best, p.integer)]


def scip(path, seconds, seed):
    """PySCIPOpt. A quadratic objective moves into a row with one free cost variable."""
    from pyscipopt import Model as Scip
    from pyscipopt.scip import Expr, Term
    p = load(path)
    f = floats(p)
    m = Scip()
    m.hideOutput()
    m.setParam('parallel/maxnthreads', 1)
    m.setParam('lp/threads', 1)
    m.setParam('randomization/randomseedshift', seed % 2**31)
    # The checker works with 1e-6 on the original rows. SCIP scales and presolves them, so it gets less.
    m.setParam('numerics/feastol', 1e-7)
    kind = ['C' if not i else 'B' if l == 0 and u == 1 else 'I' for i, l, u in zip(p.integer, f['lb'], f['ub'])]
    x = [m.addVar(vtype=k, lb=None if l == -inf else l, ub=None if u == inf else u)
         for k, l, u in zip(kind, f['lb'], f['ub'])]
    rows = [{} for _ in range(p.m)]

    def add(terms, key, value):
        terms[key] = terms.get(key, 0) + value

    for r, j, v in f['linear']:
        add(rows[r], Term(x[j]), v)
    for r, i, j, v in f['row_quad']:
        add(rows[r], Term(x[i], x[j]), v)
    if time.monotonic() - START > seconds:
        raise SystemExit('No time left after building the model')
    for terms, lo, hi in zip(rows, f['lo'], f['hi']):
        if lo == -inf and hi == inf:
            continue
        if not terms:
            if lo > 0 or hi < 0:
                raise SystemExit('An empty row is infeasible')
            continue
        e = Expr(terms)
        m.addCons(e == lo if lo == hi else e <= hi if lo == -inf else e >= lo if hi == inf else (lo <= (e <= hi)))
    terms = {Term(x[j]): v for j, v in enumerate(f['c']) if v}
    sense = 'minimize' if p.sense == 'min' else 'maximize'
    if f['quad']:
        z = m.addVar(lb=None, ub=None)
        for i, j, v in f['quad']:
            add(terms, Term(x[i], x[j]), v)
        m.addCons(Expr(terms) - z <= 0 if p.sense == 'min' else Expr(terms) - z >= 0)
        m.setObjective(z + f['constant'], sense)
    else:
        m.setObjective(Expr(terms) + f['constant'], sense)
    point = lambda s: restore(p, f, tidy(p, [s[v] for v in x]))
    watch_scip(m, point)
    m.setParam('limits/time', left(seconds))
    m.optimizeNogil()
    KEEP.append(m)
    found = m.getNSols() > 0
    s = m.getBestSol() if found else None
    bound = m.getDualbound()
    return dict(objective=m.getObjVal() if found else None, solution=point(s) if found else None, trace=[],
                stats=dict(status=m.getStatus(), version=m.version(), unchecked_bound=bound if abs(bound) < 1e20 else None))


def highs(path, seconds, seed):
    """HiGHS on linear models and on convex quadratic objectives over continuous variables with linear rows."""
    import highspy
    import numpy as np
    p = load(path)
    if p.row_quad:
        raise SystemExit('HiGHS does not support quadratic rows')
    if p.objective_quad and any(p.integer):
        raise SystemExit('HiGHS does not support a quadratic objective with integer variables')
    if p.code[0] == 'Q':
        raise SystemExit('HiGHS does not support nonconvex quadratic objectives')
    f = floats(p)
    model = highspy.HighsModel()
    lp = model.lp_
    lp.num_col_, lp.num_row_ = p.n, p.m
    lp.col_cost_, lp.offset_ = np.array(f['c']), f['constant']
    lp.sense_ = highspy.ObjSense.kMinimize if p.sense == 'min' else highspy.ObjSense.kMaximize
    lp.col_lower_, lp.col_upper_ = np.array(f['lb']), np.array(f['ub'])
    lp.row_lower_, lp.row_upper_ = np.array(f['lo']), np.array(f['hi'])
    entries = sorted((j, r, v) for r, j, v in f['linear'])
    starts = np.zeros(p.n + 1, dtype=np.int64)
    for j, _, _ in entries:
        starts[j + 1] += 1
    lp.a_matrix_.format_ = highspy.MatrixFormat.kColwise
    lp.a_matrix_.start_ = np.cumsum(starts).astype(np.int32)
    lp.a_matrix_.index_ = np.array([r for _, r, _ in entries], dtype=np.int32)
    lp.a_matrix_.value_ = np.array([v for _, _, v in entries], dtype=float)
    if any(p.integer):
        lp.integrality_ = [highspy.HighsVarType.kInteger if i else highspy.HighsVarType.kContinuous for i in p.integer]
    if f['quad']:
        # HiGHS adds 1/2 x'Qx with a mirrored lower triangle.
        lower = sorted((min(i, j), max(i, j), 2*v if i == j else v) for i, j, v in f['quad'])
        starts = np.zeros(p.n + 1, dtype=np.int64)
        for j, _, _ in lower:
            starts[j + 1] += 1
        h = model.hessian_
        h.dim_, h.format_ = p.n, highspy.HessianFormat.kTriangular
        h.start_ = np.cumsum(starts).astype(np.int32)
        h.index_ = np.array([i for _, i, _ in lower], dtype=np.int32)
        h.value_ = np.array([v for _, _, v in lower], dtype=float)
    s = highspy.Highs()
    for key, value in dict(output_flag=False, threads=1, random_seed=seed % 2**31, primal_feasibility_tolerance=1e-9,
                           time_limit=left(seconds)).items():
        s.setOptionValue(key, value)
    if s.passModel(model) == highspy.HighsStatus.kError:
        raise SystemExit('HiGHS refused the model')
    s.run()
    info = s.getInfo()
    found = info.primal_solution_status == 2
    return dict(objective=info.objective_function_value if found else None,
                solution=tidy(p, list(s.getSolution().col_value)) if found else None, trace=[],
                stats=dict(status=s.modelStatusToString(s.getModelStatus()), version=s.version()))


def cpsat(path, seconds, seed):
    """OR-Tools CP-SAT on pure integer models whose rows scale to 64-bit integers."""
    from ortools.sat.python import cp_model
    p = load(path)
    if not all(p.integer):
        raise SystemExit('CP-SAT needs a pure integer model')
    if any(v is None for v in p.lb + p.ub):
        raise SystemExit('CP-SAT needs finite bounds')
    exact = lambda v: F(v[0]*10**v[1]) if v[1] >= 0 else F(v[0], 10**-v[1])
    m = cp_model.CpModel()
    box = [(int(-(-a//1)), int(b//1)) for a, b in zip(p.lb, p.ub)]
    x = [m.new_int_var(a, b, '') for a, b in box]
    size = [max(abs(a), abs(b)) for a, b in box]
    products = {}

    def product(i, j):
        """Variable for a product and the largest size of its value."""
        if i == j and box[i][0] >= 0 and box[i][1] <= 1:
            return x[i], size[i]
        key = min(i, j), max(i, j)
        if key not in products:
            (a, b), (c, d) = box[key[0]], box[key[1]]
            u, v = x[key[0]], x[key[1]]
            if min(a, c) >= 0 and max(b, d) <= 1:
                z = m.new_bool_var('')
                m.add_implication(z, u)
                m.add_implication(z, v)
                m.add_bool_or([z, u.negated(), v.negated()])
            else:
                ends = [a*c, a*d, b*c, b*d]
                z = m.new_int_var(min(ends), max(ends), '')
                m.add_multiplication_equality(z, [u, v])
            products[key] = z
        return products[key], size[i]*size[j]

    def scaled(linear, quad, sides=()):
        """Integer coefficients over linear and product variables, and their factor."""
        terms = [(x[j], size[j], v) for j, v in linear] + [(*product(i, j), v) for i, j, v in quad]
        terms = [t for t in terms if t[2]]
        k = lcm(*(v.denominator for _, _, v in terms), *(s.denominator for s in sides if s is not None))
        g = gcd(*(int(v*k) for _, _, v in terms)) or 1
        terms = [(z, s, int(v*k)//g) for z, s, v in terms]
        if sum(abs(v)*s for _, s, v in terms) >= 2**62:
            raise SystemExit('A row does not fit 64-bit integers')
        return cp_model.LinearExpr.weighted_sum([z for z, _, _ in terms], [v for _, _, v in terms]), F(k, g)

    linear = [[] for _ in range(p.m)]
    quad = [[] for _ in range(p.m)]
    for r, j, v in p.row_linear:
        linear[r].append((j, exact(v)))
    for r, i, j, v in p.row_quad:
        quad[r].append((i, j, exact(v)/2))
    for r in range(p.m):
        e, k = scaled(linear[r], quad[r], (p.lo[r], p.hi[r]))
        a = cp_model.INT_MIN if p.lo[r] is None else int(-(-p.lo[r]*k//1))
        b = cp_model.INT_MAX if p.hi[r] is None else int(p.hi[r]*k//1)
        m.add_linear_constraint(e, a, b)
    e, k = scaled([(j, exact(v)) for j, v in enumerate(p.c)], [(i, j, exact(v)/2) for i, j, v in p.objective_quad])
    (m.minimize if p.sense == 'min' else m.maximize)(e)
    base = number(p.constant)
    trace = []

    class Log(cp_model.CpSolverSolutionCallback):
        def on_solution_callback(self):
            trace.append((time.monotonic() - START, self.objective_value/float(k) + base))

    s = cp_model.CpSolver()
    s.parameters.num_workers = 1
    s.parameters.interleave_search = True  # One worker alone would use a single strategy and no large neighbourhoods.
    s.parameters.random_seed = seed % 2**31
    s.parameters.max_time_in_seconds = left(seconds)
    status = s.solve(m, Log())
    found = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    bound = s.best_objective_bound/float(k) + base
    return dict(objective=s.objective_value/float(k) + base if found else None,
                solution=[s.value(v) for v in x] if found else None, trace=trace,
                stats=dict(status=s.status_name(status), unchecked_bound=bound if abs(bound) < inf else None))


METHODS = {'scip': scip, 'highs': highs, 'cpsat': cpsat}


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
