"""External solvers for convex quadratic and linear programs. One thread, same limit.

HiGHS reads the file and the other solvers get their matrices from its reader,
which counts as part of their time. Accuracy is set to about 1e-8 where the solver has
such an option. Points are clipped to the column bounds, which only helps the
solver. Row prices follow the checker: `Qx + c - A'y` are the reduced costs. A
solver without a time limit runs in a child that is stopped at the deadline.
"""
import argparse
import json
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from tools.tracks.check.convex import plain

from . import quiet

START = time.monotonic()
EPS = 1e-8


def left(seconds, reserve=0.1):
    return max(0.01, seconds - (time.monotonic() - START) - reserve)


def load(path, **options):
    import highspy
    h = highspy.Highs()
    for key, value in (dict(output_flag=False, threads=1, small_matrix_value=1e-12) | options).items():
        if h.setOptionValue(key, value) != highspy.HighsStatus.kOk:
            raise SystemExit(f'HiGHS has no option {key}')
    # The reader goes by the ending and does not know `.qps`. It hangs on blanks in names.
    with TemporaryDirectory() as folder:
        link, raw = Path(folder)/'input.mps', Path(path).read_bytes()
        rows = raw.partition(b'\nROWS')[2].partition(b'\nCOLUMNS')[0].splitlines()[1:]
        if any(len(line.split()) > 2 for line in rows if line[:1] == b' '):
            link.write_bytes(plain(raw, True))
        else:
            link.symlink_to(Path(path).resolve())
        if h.readModel(str(link)) == highspy.HighsStatus.kError:
            raise SystemExit('HiGHS cannot read the model')
    return h


def matrices(path):
    """P (full), c, A by columns, row sides and column bounds."""
    import numpy as np
    from scipy import sparse
    model = load(path).getModel()
    lp, q = model.lp_, model.hessian_
    n, m = lp.num_col_, lp.num_row_
    a = lp.a_matrix_
    kind = sparse.csc_matrix if 'Col' in str(a.format_) else sparse.csr_matrix
    A = kind((np.array(a.value_), np.array(a.index_), np.array(a.start_)), shape=(m, n)).tocsc()
    P = sparse.csc_matrix((n, n))
    if q.dim_:
        P = sparse.csc_matrix((np.array(q.value_), np.array(q.index_), np.array(q.start_)), shape=(n, n))
        if 'Triangular' in str(q.format_):
            P = P + sparse.tril(P, -1).T
        P = P.tocsc()
    return (P, np.array(lp.col_cost_), A, *map(np.array, (lp.row_lower_, lp.row_upper_, lp.col_lower_, lp.col_upper_)))


def answer(x, y, lower, upper, **stats):
    good = x is not None and all(map(isfinite, x))
    return dict(solution=[min(max(float(v), lo), hi) for v, lo, hi in zip(x, lower, upper, strict=True)] if good else None,
                evidence=dict(row_prices=[float(v) for v in y]) if good and all(map(isfinite, y)) else None, stats=stats)


def highs(path, seconds, seed, **options):
    """HiGHS: dual simplex for LP, active set for QP. Its tolerances are absolute.

    The active set method sometimes stops with an error at 1e-9 but not at the default 1e-7.
    """
    for tolerance in (1e-9, 1e-7):
        h = load(path, random_seed=seed, primal_feasibility_tolerance=tolerance, dual_feasibility_tolerance=tolerance, **options)
        h.setOptionValue('time_limit', left(seconds))
        h.run()
        if h.getSolution().value_valid or left(seconds) < 0.1:
            break
    lp, s = h.getLp(), h.getSolution()
    return answer(s.col_value if s.value_valid else None, s.row_dual, lp.col_lower_, lp.col_upper_,
                  status=h.modelStatusToString(h.getModelStatus()), tolerance=tolerance, version=h.version())


def highs_ipm(path, seconds, seed):
    """HiGHS interior point method with crossover. LP only, HiGHS ignores the choice for QP."""
    return highs(path, seconds, seed, solver='ipm')


def osqp(path, seconds, seed):
    """OSQP with polishing. The bounds are extra rows."""
    import numpy as np
    import osqp as o
    from scipy import sparse
    P, c, A, lo, hi, l, u = matrices(path)
    solver = o.OSQP()
    solver.setup(sparse.triu(P, format='csc'), c, sparse.vstack([A, sparse.identity(len(c))], format='csc'),
                 np.concatenate([lo, l]), np.concatenate([hi, u]), verbose=False, eps_abs=EPS, eps_rel=EPS,
                 max_iter=10**9, polishing=True, time_limit=left(seconds))
    r = solver.solve(raise_error=False)
    return answer(r.x, -r.y[:len(lo)], l, u, status=r.info.status, iterations=r.info.iter, version=o.__version__)


def clarabel(path, seconds, seed):
    """Clarabel with its own LDL' factorisation. Bounds and sides are cone rows."""
    import clarabel as cl
    import numpy as np
    from scipy import sparse
    P, c, A, lo, hi, l, u = matrices(path)
    m, eye = len(lo), sparse.identity(len(c), format='csr')
    A, equal = A.tocsr(), np.flatnonzero(lo == hi)
    up = np.flatnonzero((lo != hi) & np.isfinite(hi))
    low = np.flatnonzero((lo != hi) & np.isfinite(lo))
    xu, xl = np.flatnonzero(np.isfinite(u)), np.flatnonzero(np.isfinite(l))
    rows = sparse.vstack([A[equal], A[up], -A[low], eye[xu], -eye[xl]], format='csc')
    side = np.concatenate([lo[equal], hi[up], -lo[low], u[xu], -l[xl]])
    s = cl.DefaultSettings()
    s.verbose, s.max_threads, s.time_limit = False, 1, left(seconds)
    s.tol_gap_abs = s.tol_gap_rel = s.tol_feas = 1e-9
    r = cl.DefaultSolver(sparse.triu(P, format='csc'), c, rows, side,
                         [cl.ZeroConeT(len(equal)), cl.NonnegativeConeT(len(side) - len(equal))], s).solve()
    y, z, k = np.zeros(m), np.array(r.z), len(equal)
    y[equal] = -z[:k]
    y[up] -= z[k:k+len(up)]
    y[low] += z[k+len(up):k+len(up)+len(low)]
    return answer(r.x, y, l, u, status=str(r.status), iterations=r.iterations, version=cl.__version__)


def _piqp(path):
    import numpy as np
    import piqp as pq
    P, c, A, lo, hi, l, u = matrices(path)
    A, equal, other = A.tocsr(), np.flatnonzero(lo == hi), np.flatnonzero(lo != hi)
    s = pq.SparseSolver()
    s.settings.eps_abs = s.settings.eps_rel = s.settings.eps_duality_gap_abs = s.settings.eps_duality_gap_rel = 1e-9
    s.settings.max_iter, s.settings.num_threads = 1000, 1
    s.setup(P, c, A[equal].tocsc(), lo[equal], A[other].tocsc(), lo[other], hi[other], l, u)
    status, r, y = s.solve(), s.result, np.zeros(len(lo))
    y[equal], y[other] = -r.y, r.z_l - r.z_u
    return answer(r.x, y, l, u, status=str(status), iterations=r.info.iter, version=pq.__version__)


def piqp(path, seconds, seed):
    """PIQP, proximal interior point. It has no time limit and returns nothing when stopped."""
    from multiprocessing import get_context
    here, there = get_context('fork').Pipe(False)
    child = get_context('fork').Process(target=lambda: there.send(_piqp(path)), daemon=True)
    child.start()
    there.close()
    try:
        return here.recv() if here.poll(left(seconds)) else dict(solution=None, stats=dict(status='stopped at the limit'))
    except EOFError:
        return dict(solution=None, stats=dict(status='crashed'))
    finally:
        child.kill()


METHODS = {'highs': highs, 'highs-ipm': highs_ipm, 'osqp': osqp, 'clarabel': clarabel, 'piqp': piqp}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('method', choices=METHODS)
    parser.add_argument('input', type=Path)
    parser.add_argument('--time', type=float, default=30)
    parser.add_argument('--seed', type=int, default=1)
    args = parser.parse_args()
    answer = quiet()
    r = METHODS[args.method](args.input, args.time, args.seed)
    r['stats']['seconds'] = time.monotonic() - START
    print(json.dumps(dict(method=args.method, objective=None, bound=None, trace=[], evidence=None) | r), file=answer, flush=True)


if __name__ == '__main__':
    main()
