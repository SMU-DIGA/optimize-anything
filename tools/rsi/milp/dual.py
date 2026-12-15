"""Continuous LP proposals for exact MILP lower bounds. Only verify.bound scores a price."""
from fractions import Fraction
from math import inf, isfinite, lcm
from time import monotonic

from milp.verify import bound

MAX_BASIS_WORK = 100_000


def _relaxation(p, fixed):
    import highspy

    lp = highspy.HighsLp()
    lp.num_col_, lp.num_row_ = len(p['cost']), len(p['rows'])
    lp.offset_ = float(p['offset'])
    lp.col_cost_ = list(map(float, p['cost']))
    lo = [-inf if v is None else float(v) for v in p['lower']]
    hi = [inf if v is None else float(v) for v in p['upper']]
    for j, value in (fixed or {}).items():
        if not lo[j] <= float(value) <= hi[j]:
            return None
        lo[j] = hi[j] = float(value)
    lp.col_lower_, lp.col_upper_ = lo, hi

    lower, upper, starts, indices, values = [], [], [0], [], []
    for a, row, b in p['rows']:
        lower.append(-inf if a is None else float(a))
        upper.append(inf if b is None else float(b))
        indices.extend(row)
        values.extend(map(float, row.values()))
        starts.append(len(indices))
    lp.row_lower_, lp.row_upper_ = lower, upper
    lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
    lp.a_matrix_.start_, lp.a_matrix_.index_, lp.a_matrix_.value_ = starts, indices, values
    return lp


def solve_lp(p, end, fixed=None):
    """Build a fresh continuous relaxation, optionally fixing a subset of columns."""
    if monotonic() >= end:
        return None
    import highspy

    try:
        lp = _relaxation(p, fixed)
    except OverflowError:
        return None  # An exact coefficient lies outside the floating-point range.
    if lp is None or monotonic() >= end:
        return None
    model = highspy.Highs()
    for name, value in [('output_flag', False), ('threads', 1), ('parallel', 'off'),
                        ('solver', 'simplex')]:
        if model.setOptionValue(name, value) != highspy.HighsStatus.kOk:
            return None
    if model.passModel(lp) == highspy.HighsStatus.kError:
        return None
    remaining = end - monotonic()
    if remaining <= 0 or model.setOptionValue('time_limit', remaining) != highspy.HighsStatus.kOk:
        return None
    if model.run() == highspy.HighsStatus.kError:
        return None
    return model if model.getModelStatus() == highspy.HighsModelStatus.kOptimal else None


def _rationalize(rows, dual):
    """Recover simple ratios without accumulating unrelated large denominators."""
    prices, denominator = [], 1
    for (lo, _, hi), value in zip(rows, dual, strict=True):
        if (lo is None and value > 0) or (hi is None and value < 0):
            value = 0
        raw = Fraction(value)
        small = raw.limit_denominator(10**6)
        common = lcm(denominator, small.denominator)
        if common.bit_length() <= 128 and abs(float(small) - value) <= 1e-11:
            denominator = common
            prices.append(small)
        else:
            # Float denominators are powers of two, unlike unrelated decimal fits.
            prices.append(raw)
    return prices


def _basis_prices(p, basis, end):
    """Recover the dual by solving B^T y = c_B over the original rationals.

    Basic slacks force zero prices. Each basic structural column then gives
    one equation on the remaining prices. This removes even tiny residuals
    that otherwise invalidate a bound on an unbounded column.
    """
    from highspy import HighsBasisStatus
    basic = HighsBasisStatus.kBasic
    equations = {j: {} for j, state in enumerate(basis.col_status) if state == basic}
    rows = [i for i, state in enumerate(basis.row_status) if state != basic]
    if not basis.valid or len(rows) != len(equations):
        return None
    for i in rows:
        for j, value in p['rows'][i][1].items():
            if j in equations and value:
                equations[j][i] = value

    # Deterministic budget for pivot scans and rational updates. The absolute
    # deadline is a backstop for an unusually expensive arithmetic operation.
    work = MAX_BASIS_WORK
    pivots = {}
    for j, row in sorted(equations.items(), key=lambda item: len(item[1])):
        work -= len(pivots) + 2*len(row)
        if work < 0 or monotonic() >= end:
            return None
        rhs = p['cost'][j]
        for i, (terms, value) in pivots.items():
            coefficient = row.pop(i, None)
            if coefficient is None:
                continue
            work -= 4*(1+len(terms))
            if work < 0 or monotonic() >= end:
                return None
            rhs -= coefficient * value
            for k, a in terms.items():
                row[k] = row.get(k, 0) - coefficient * a
                if not row[k]:
                    del row[k]
        if not row:
            return None
        i = next(iter(row))
        divisor = Fraction(row.pop(i))
        pivots[i] = ({k: a/divisor for k, a in row.items()}, rhs/divisor)

    prices = [Fraction(0)] * len(p['rows'])
    for i, (terms, rhs) in reversed(pivots.items()):
        y = rhs - sum(a*prices[k] for k, a in terms.items())
        if monotonic() >= end or max(y.numerator.bit_length(), y.denominator.bit_length()) > 2048:
            return None
        prices[i] = y
    return prices


def _rescale(p, prices):
    """Find the nearest nonnegative scale to 1 allowed by the unbounded columns."""
    columns = {j: Fraction(0) for j, (lo, hi) in enumerate(zip(p['lower'], p['upper']))
               if lo is None or hi is None}
    for y, (_, row, _) in zip(prices, p['rows'], strict=True):
        if y:
            for j, a in row.items():
                if j in columns:
                    columns[j] += a*y
    low, high = Fraction(0), inf
    for j, value in columns.items():
        if not value:
            continue
        # Without an upper bound, c_j - scale*(A^T y)_j must be nonnegative.
        # Without a lower bound, it must be nonpositive. A free column needs both.
        ratio = p['cost'][j] / value
        if p['upper'][j] is None:
            if value > 0:
                high = min(high, ratio)
            else:
                low = max(low, ratio)
        if p['lower'][j] is None:
            if value > 0:
                low = max(low, ratio)
            else:
                high = min(high, ratio)
    scale = max(low, min(Fraction(1), high))
    if low > high or scale in (0, 1) or max(scale.numerator.bit_length(), scale.denominator.bit_length()) > 2048:
        return None
    return [scale*y for y in prices]


def propose(p, end):
    """Return exact row prices and a floating LP seed for the primal search."""
    model = solve_lp(p, end)
    if model is None:
        return None, None
    solution = model.getSolution()
    seed = solution.col_value if solution.value_valid and all(map(isfinite, solution.col_value)) else None
    if not solution.dual_valid or not all(map(isfinite, solution.row_dual)) or monotonic() >= end:
        return None, seed
    prices = _rationalize(p['rows'], solution.row_dual)
    lower = bound(p, prices)
    # The floating objective only decides whether to spend work on a repair.
    # All reported values and all comparisons between proposals are exact.
    if lower is None or lower < model.getObjectiveValue() - 1e-10:
        exact = _basis_prices(p, model.getBasis(), end)
        if exact is not None:
            candidate = bound(p, exact)
            if candidate is not None and (lower is None or candidate > lower):
                return exact, seed
    if lower is None:
        scaled = _rescale(p, prices) if monotonic() < end else None
        prices = scaled if scaled is not None and bound(p, scaled) is not None else None
    return prices, seed
