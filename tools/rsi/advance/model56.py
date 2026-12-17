"""Read the original linear minimization MPS into ordered sparse rational rows.

Accept whitespace-separated free or aligned fields, one vector per section
and contiguous column entries. No sorting, coefficient threshold or presolve.
"""
from fractions import Fraction
from functools import lru_cache
from io import BytesIO
import re


_ZERO, _ONE = Fraction(0), Fraction(1)
_NUMBER = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eEdD][+-]?[0-9]{1,3})?')
_STAGES = ('NAME', 'OBJSENSE', 'OBJNAME', 'ROWS', 'COLUMNS', 'RHS', 'RANGES', 'BOUNDS', 'ENDATA')
_VALUED = {'UP', 'LO', 'UI', 'LI', 'FX'}
_FLAGS = {'MI', 'PL', 'FR', 'BV'}
_MAX_RECORD = 64 * 1024
_DIMENSION_ERROR = 'Sparse dimension or nonzero limit exceeded'


class SizeLimit(ValueError):
    """Stop building the model without retrying another MPS dialect."""


@lru_cache(maxsize=4096)
def _number(text):
    if len(text) > 80 or not _NUMBER.fullmatch(text):
        raise ValueError('Invalid MPS number')
    return Fraction(text.replace('D', 'E').replace('d', 'e'))


def parse(raw: bytes, *, limits=None) -> dict:
    """Parse MPS bytes. None denotes an infinite endpoint in the respective direction.

    Optional limits are (columns, constraints, constraint nonzeros). In bounded
    mode also cap record lengths and extra free rows, which do not appear in the
    output. The caller bounds the input byte length before invoking the reader.
    """
    if type(raw) is not bytes:
        raise ValueError('Expected MPS bytes')
    stream = BytesIO(raw)
    if limits is None:
        max_cols = max_rows = max_nnz = float('inf')
        records = stream
    else:
        if (type(limits) is not tuple or len(limits) != 3
                or any(type(x) is not int or x < 0 for x in limits)):
            raise ValueError('Invalid MPS limits')
        max_cols, max_rows, max_nnz = limits
        records = iter(lambda: stream.readline(_MAX_RECORD + 1), b'')
    constraints = free_rows = nnz = 0
    kinds, matrix, columns, vectors = {}, {}, {}, {}
    rhs, ranges, lo, hi = {}, {}, {}, {}
    integer = []
    stage = pending = objname = current = None
    marked = False
    seen = set()

    def require(ok, message):
        if not ok:
            raise ValueError(f'MPS line {line_no}: {message}')

    def vector(key):
        require(vectors.setdefault(stage, key) == key, f'Multiple {stage} vectors')

    for line_no, record in enumerate(records, 1):
        if limits is not None and len(record) > _MAX_RECORD:
            raise SizeLimit('MPS record exceeds 64 KiB')
        if record.startswith(b'*'):
            continue
        line = record.decode('ascii').rstrip('\n').removesuffix('\r')
        require(line.isprintable() or line.expandtabs(1).isprintable() or not line,
                'Nonprinting character')
        fields = line.split()
        if '$' in line:
            for pos, field in enumerate(fields):
                if field.startswith('$'):
                    fields = fields[:pos]
                    break
        if not fields:
            continue
        key = fields[0]
        if not pending and not line[0].isspace():
            require(key in _STAGES and not marked, 'Unknown section or unclosed marker')
            if not stage:
                require(key == 'NAME', 'Expected NAME')
            else:
                require(_STAGES.index(key) > _STAGES.index(stage), 'Repeated or unordered section')
            stage = key
            if key == 'NAME':
                require(len(fields) <= 2 or (len(fields) == 3 and fields[2] == 'FREE'), 'Bad NAME')
                continue
            if key in ('OBJSENSE', 'OBJNAME'):
                pending = key
                fields = fields[1:]
                if not fields:
                    continue
            else:
                require(len(fields) == 1, 'Unexpected section arguments')
                if key == 'COLUMNS':
                    if objname is None:
                        objname = next((name for name, kind in kinds.items() if kind == 'N'), None)
                    require(kinds.get(objname) == 'N', 'No objective row')
                continue
        if pending:
            require(len(fields) == 1, 'Invalid objective directive')
            if pending == 'OBJSENSE':
                require(fields[0].upper() in ('MIN', 'MINIMIZE'), 'Expected minimization')
            else:
                objname = fields[0]
            pending = None
        elif stage == 'ROWS':
            require(len(fields) == 2 and key in ('E', 'L', 'G', 'N'), 'Invalid row')
            row = fields[1]
            require(row not in kinds, 'Repeated row name')
            if key == 'N':
                free_rows += 1
                if free_rows > max_rows + 1:
                    raise SizeLimit(_DIMENSION_ERROR)
            else:
                constraints += 1
                if constraints > max_rows:
                    raise SizeLimit(_DIMENSION_ERROR)
            kinds[row] = key
            matrix[row] = {}
        elif stage == 'COLUMNS':
            require(len(fields) in (3, 5), 'Invalid column entry')
            if fields[1] in ("'MARKER'", '"MARKER"'):
                quote = fields[1][0]
                action = 'INTEND' if marked else 'INTORG'
                require(len(fields) == 3 and fields[2] == quote + action + quote, 'Invalid integer marker')
                marked = not marked
                current = None
                continue
            if key != current:
                require(key not in columns, 'Column reopened')
                if len(columns) >= max_cols:
                    raise SizeLimit(_DIMENSION_ERROR)
                current = key
                j = columns[key] = len(columns)
                integer.append(marked)
                seen.clear()
            # Most records have a pair of entries. Avoid per-record slices
            # and keep repeated zero coefficients subject to duplicate checks.
            for pos in ((1, 3) if len(fields) == 5 else (1,)):
                row, token = fields[pos], fields[pos+1]
                if row not in kinds or row in seen:
                    raise ValueError(f'MPS line {line_no}: Unknown or repeated coefficient')
                seen.add(row)
                value = _ONE if token == '1' else _number(token)
                if not value:
                    continue
                if kinds[row] != 'N':
                    nnz += 1
                    if nnz > max_nnz:
                        raise SizeLimit(_DIMENSION_ERROR)
                elif row != objname:
                    continue
                matrix[row][j] = value
        elif stage in ('RHS', 'RANGES'):
            require(2 <= len(fields) <= 5, 'Invalid row vector')
            start = len(fields) % 2
            vector(key if start else None)
            target = rhs if stage == 'RHS' else ranges
            for row, token in zip(fields[start::2], fields[start+1::2], strict=True):
                require(row in kinds and row not in target, 'Unknown or repeated vector entry')
                require(stage == 'RHS' or kinds[row] != 'N', 'Range on a free row')
                target[row] = _number(token)
        elif stage == 'BOUNDS':
            require(key in _VALUED or key in _FLAGS, 'Unsupported bound')
            # Some fixed-field writers include redundant numeric fields on
            # named free and binary bounds. Reject conflicting placeholders.
            if len(fields) == 4 and key in ('FR', 'BV'):
                require(_number(fields.pop()) == (_ZERO if key == 'FR' else _ONE),
                        'Invalid bound placeholder')
            count = 3 if key in _VALUED else 2
            require(len(fields) in (count, count+1), 'Invalid bound entry')
            vector(fields[1] if len(fields) == count+1 else None)
            name = fields[-2] if key in _VALUED else fields[-1]
            require(name in columns, 'Unknown column in BOUNDS')
            j = columns[name]
            value = _number(fields[-1]) if key in _VALUED else None
            if key in ('LI', 'UI', 'BV'):
                integer[j] = True
            if key in ('LO', 'LI', 'MI', 'FX', 'FR', 'BV'):
                require(j not in lo, 'Repeated lower bound')
                lo[j] = _ZERO if key == 'BV' else value
            if key in ('UP', 'UI', 'PL', 'FX', 'FR', 'BV'):
                require(j not in hi, 'Repeated upper bound')
                hi[j] = _ONE if key == 'BV' else value
        else:
            raise ValueError(f'MPS line {line_no}: stray data')

    if stage != 'ENDATA' or not columns:
        raise ValueError('Incomplete MPS')
    lower, upper = [], []
    for j, discrete in enumerate(integer):
        # A marked integer without a bound record defaults to binary. Even
        # an explicit LI 0 removes this implicit upper bound.
        a = lo.get(j, _ZERO)
        b = hi.get(j, _ONE if discrete and j not in lo else None)
        if a is not None and b is not None and a > b:
            raise ValueError('Inconsistent bounds')
        lower.append(a)
        upper.append(b)
    rows = []
    for row, kind in kinds.items():
        if kind == 'N':
            continue  # The first N (or OBJNAME) defines cost. Other N rows are free.
        bound = rhs.get(row, _ZERO)
        low, high = (None if kind == 'L' else bound), (None if kind == 'G' else bound)
        if row in ranges:
            width = ranges[row]
            if kind == 'L' or (kind == 'E' and width < 0):
                low = bound - abs(width)
            else:
                high = bound + abs(width)
        rows.append((low, matrix[row], high))
    return dict(names=list(columns), cost=[matrix[objname].get(j, _ZERO) for j in range(len(columns))],
                integer=integer, lower=lower, upper=upper, offset=-rhs.get(objname, _ZERO), rows=rows)
