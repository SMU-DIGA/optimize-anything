"""Compare the original Netlib MPS to our sparse representation, without solving."""
import math

from milp.crosscheck import _check_number as number
from milp.verify import require


def check(path, problem):
    import highspy
    reader = highspy.Highs()
    reader.setOptionValue('output_flag', False)
    require(reader.readModel(str(path)) == highspy.HighsStatus.kOk, 'HiGHS read failed')
    lp = reader.getLp()
    names = lp.col_names_
    require(names == problem['names'] or ['f'+name.encode().hex() for name in names] == problem['names'],
            'Column labels or order changed')
    rows = problem['rows']
    require(lp.num_col_ == len(names) and lp.num_row_ == len(rows)
            and not lp.integrality_ and lp.sense_ == highspy.ObjSense.kMinimize
            and reader.getHessianNumNz() == 0, 'Model type or dimensions changed')
    number('offset', lp.offset_, problem['offset'])
    for key, values, infinity in [('lower',lp.col_lower_,-math.inf),
                                  ('upper',lp.col_upper_,math.inf), ('cost',lp.col_cost_,None)]:
        for j,(actual, expected) in enumerate(zip(values, problem[key], strict=True)):
            number(f'{key} {j}', actual, expected, infinity)
    for i,(a,b,(lo,_,hi)) in enumerate(zip(lp.row_lower_, lp.row_upper_, rows, strict=True)):
        number(f'row {i} lower',a,lo,-math.inf)
        number(f'row {i} upper',b,hi,math.inf)
    matrix = lp.a_matrix_
    require(matrix.format_ == highspy.MatrixFormat.kColwise, 'Unexpected matrix format')
    starts, idx, values = matrix.start_, matrix.index_, matrix.value_
    require(len(starts) == len(names)+1 and starts[0] == 0
            and starts[-1] == len(idx) == len(values) == sum(len(r) for _,r,_ in rows),
            'Changed matrix sparsity')
    for j in range(len(names)):
        seen = set()
        for k in range(starts[j], starts[j+1]):
            i = idx[k]
            require(i not in seen and 0 <= i < len(rows) and j in rows[i][1], 'Changed matrix position')
            seen.add(i)
            number(f'entry {i},{j}', values[k], rows[i][1][j])
