"""Development-only check of two Netlib optimum denominators.

Run with python -m tools.benchmarks.diagnose60 after preparing the LP track.
Use a longer expansion in this process only. No CLI certificate, benchmark
trial or score is produced. The two names select inputs, never an algorithm.
"""
from fractions import Fraction as F
from math import lcm
import sys
from time import monotonic
from unittest.mock import patch

from . import lp as netlib
from .peers import require

sys.path.insert(0, str(netlib.ROOT/'tools/rsi'))
from advance import basis60, lp
from lp16.reader import read
from milp import verify


def objective(p, x, y):
    """Clear denominators before the historical verifier's sparse products.

    For X = a*x and Y = b*y use matrix d*A, cost d*b*c and row bounds
    d*a*r. Both objectives, excluding the offset, scale by d*a*b.
    """
    a = lcm(*(v.denominator for v in x))
    b = lcm(*(v.denominator for v in y))
    d = lcm(*(v.denominator for v in p['cost']))
    for _, row, _ in p['rows']:
        d = lcm(d, *(v.denominator for v in row.values()))

    def scale(v, k):
        return None if v is None else v*k

    scaled = dict(integer=p['integer'], offset=0, cost=[int(v*d)*b for v in p['cost']],
                  lower=[scale(v, a) for v in p['lower']], upper=[scale(v, a) for v in p['upper']],
                  rows=[(scale(lo, d*a), {j: int(v*d) for j, v in row.items()}, scale(hi, d*a))
                        for lo, row, hi in p['rows']])
    upper = verify.objective(scaled, [int(v*a) for v in x])
    lower = verify.bound(scaled, [int(v*b) for v in y])
    require(upper == lower, 'Primal and dual costs differ')
    return p['offset'] + F(upper, d*a*b)


def diagnose(raw):
    import highspy as h
    p = read(raw)
    model = lp.solve_lp(p, monotonic()+60)
    require(model is not None, 'Missing numerical optimum')
    basis = lp._refine(model, monotonic()+60)
    status, order = model.getBasicVariables()
    require(status == h.HighsStatus.kOk and basis.valid, 'Missing simplex basis')
    basic = order.tolist()
    rows, rhs, costs, point = basis60._system(p, basis, basic)
    transpose = [{} for _ in rows]
    for i, row in enumerate(rows):
        for j, v in row.items():
            transpose[j][i] = v
    # Only untrusted proposal generation uses these development parameters.
    # Do not serialize oversized fractions or relax the verifier's token limits.
    with patch.object(basis60, '_STEPS', 2500), patch.object(lp, '_MAX_BITS', 30_000):
        values = basis60._solve(rows, rhs, model.getBasisSolve, monotonic()+120)
        prices = basis60._solve(transpose, costs, model.getBasisTransposeSolve, monotonic()+120)
    require(values is not None and prices is not None, 'Basis reconstruction failed')
    for j, value in zip(basic, values, strict=True):
        if j >= 0:
            point[j] = value
    return objective(p, point, prices)


def main():
    paths = netlib.originals()
    for name in ('maros-r7', 'pilot87'):
        denominator = diagnose(paths[name].read_bytes()).denominator
        bits = denominator.bit_length()
        # An integer comparison gives the exact size without converting to text.
        digits = max(1, bits*30103//100000)
        while denominator >= 10**digits:
            digits += 1
        while denominator < 10**(digits-1):
            digits -= 1
        print(name, 'denominator bits', bits, 'decimal digits', digits,
              'exceeds 4096', digits > 4096, flush=True)


if __name__ == '__main__':
    main()
