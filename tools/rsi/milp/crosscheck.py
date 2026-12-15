"""Independently read the original MPS with HiGHS. No solve or presolve."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from .model import parse


def _check_number(label, actual, expected, infinity=None):
    if expected is None:
        if infinity is not None and actual == infinity:
            return
    else:
        try:
            rounded = float(expected)
        except OverflowError as exc:
            raise ValueError(f'{label} overflows binary64') from exc
        # No absolute tolerance, including at zero. Do not allow a tiny
        # nonzero coefficient to disappear in conversion to binary64.
        if (math.isfinite(rounded) and (rounded or not expected)
                and math.isclose(actual, rounded, rel_tol=1e-13, abs_tol=0)):
            return
    raise ValueError(f'HiGHS disagrees on {label}')


def check_model(raw: bytes) -> None:
    """Raise ValueError if HiGHS reads a different sparse minimization model."""
    import highspy

    model = parse(raw)
    reader = highspy.Highs()
    reader.setOptionValue('output_flag', False)
    with TemporaryDirectory() as directory:
        path = Path(directory) / 'original.mps'
        path.write_bytes(raw)
        if reader.readModel(str(path)) != highspy.HighsStatus.kOk:
            raise ValueError('HiGHS could not read MPS cleanly')
    lp = reader.getLp()
    rows = model['rows']
    n = len(model['names'])
    if lp.num_col_ != n or lp.num_row_ != len(rows):
        raise ValueError('HiGHS disagrees on dimensions')
    if lp.col_names_ != model['names'] or lp.sense_ != highspy.ObjSense.kMinimize:
        raise ValueError('HiGHS disagrees on column order or objective sense')
    _check_number('offset', lp.offset_, model['offset'])

    types = highspy.HighsVarType
    integrality = lp.integrality_ or [types.kContinuous] * n
    for j, (kind, integer) in enumerate(zip(integrality, model['integer'], strict=True)):
        if kind != (types.kInteger if integer else types.kContinuous):
            raise ValueError(f'HiGHS disagrees on integrality at column {j}')
    for key, values, infinity in [('cost', lp.col_cost_, None),
                                  ('lower', lp.col_lower_, -math.inf),
                                  ('upper', lp.col_upper_, math.inf)]:
        for j, (actual, expected) in enumerate(zip(values, model[key], strict=True)):
            _check_number(f'column {j} {key}', actual, expected, infinity)
    for i, (lo, hi, (lower, _, upper)) in enumerate(zip(lp.row_lower_, lp.row_upper_, rows, strict=True)):
        _check_number(f'row {i} lower', lo, lower, -math.inf)
        _check_number(f'row {i} upper', hi, upper, math.inf)

    matrix = lp.a_matrix_
    starts, indices, values = matrix.start_, matrix.index_, matrix.value_
    if (matrix.format_ != highspy.MatrixFormat.kColwise or len(starts) != n + 1
            or starts[0] != 0 or starts[-1] != len(indices) or len(indices) != len(values)
            or len(values) != sum(len(row) for _, row, _ in rows)):
        raise ValueError('HiGHS disagrees on sparse matrix structure')
    for j in range(n):
        if not starts[j] <= starts[j + 1] <= len(indices):
            raise ValueError('Invalid HiGHS column offsets')
        for k in range(starts[j], starts[j + 1]):
            i = indices[k]
            # Consume the private parse once so a repeated index cannot
            # conceal a missing entry, even if the nonzero counts match.
            if not 0 <= i < len(rows) or j not in rows[i][1]:
                raise ValueError(f'HiGHS disagrees on matrix position ({i}, {j})')
            _check_number(f'matrix ({i}, {j})', values[k], rows[i][1].pop(j))
