"""Check solver incumbents against the original MPS without running HiGHS."""
from fractions import Fraction
from math import inf, isfinite

TOLERANCE = Fraction(1, 1_000_000)


def _number(value):
    # Use round-trip decimal text for floating-point values and preserve the
    # product's rational strings. Compare at the tolerance boundary exactly.
    try:
        result = Fraction(str(value))
        if isfinite(float(result)):
            return result
    except (ValueError, ZeroDivisionError, OverflowError):
        pass
    raise ValueError(f'Invalid or nonfinite number {value!r}')


def _violation(value, lower, upper):
    return max(_number(lower) - value if lower != -inf else 0,
               value - _number(upper) if upper != inf else 0, 0)


def check_point(path, point, objective, reference):
    """Apply the same absolute 1e-6 test to every solver's unrounded values.

    The maximum violation includes objective consistency. The difference from
    the published minimum is a separate quality measure, never a proof.
    """
    import highspy

    reader = highspy.Highs()
    reader.setOptionValue('output_flag', False)
    if reader.readModel(str(path)) != highspy.HighsStatus.kOk:
        raise ValueError('Cannot read original MPS')
    lp = reader.getLp()
    matrix = lp.a_matrix_
    if (lp.sense_ != highspy.ObjSense.kMinimize or reader.getHessianNumNz()
            or matrix.format_ != highspy.MatrixFormat.kColwise):
        raise ValueError('Expected a linear minimization model')
    if (not isinstance(point, dict) or len(point) != lp.num_col_
            or set(point) != set(lp.col_names_)):
        raise ValueError('Expected exactly one value per original MPS column')

    activity = [Fraction(0)] * lp.num_row_
    cost = _number(lp.offset_)
    worst = 0
    types = lp.integrality_ or [highspy.HighsVarType.kContinuous] * lp.num_col_
    starts, indices, values = matrix.start_, matrix.index_, matrix.value_
    for k, (name, kind) in enumerate(zip(lp.col_names_, types, strict=True)):
        x = _number(point[name])
        worst = max(worst, _violation(x, lp.col_lower_[k], lp.col_upper_[k]))
        if kind == highspy.HighsVarType.kInteger:
            worst = max(worst, abs(x - round(x)))
        elif kind != highspy.HighsVarType.kContinuous:
            raise ValueError(f'Unsupported MPS variable type for {name}')
        cost += _number(lp.col_cost_[k]) * x
        for j in range(starts[k], starts[k + 1]):
            activity[indices[j]] += _number(values[j]) * x

    for value, lo, hi in zip(activity, lp.row_lower_, lp.row_upper_, strict=True):
        worst = max(worst, _violation(value, lo, hi))
    worst = max(worst, abs(cost - _number(objective)))
    if worst > TOLERANCE:
        raise ValueError(f'MPS point or objective violation exceeds 1e-6 ({worst})')
    return dict(checked_objective=float(cost), reference_hit=abs(cost - _number(reference)) <= TOLERANCE,
                max_violation=float(worst))
