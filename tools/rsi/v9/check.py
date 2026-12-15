"""Exact replay on original rows and columns, independent of the simplex reduction.

For any feasible x and row prices y, c.x = y.(Ax) + (c - Aᵀ y).x.
Bound each scalar product below using its own interval. If the required
endpoint is infinite the price is invalid. There are no epsilon tests.
"""
from fractions import Fraction

from v6.verify import _label, _MPS_NUMBER, _number, _require as require

ZERO = Fraction(0)


def _row_name(field):
    # Quoted row names are legal. A marker is never a matrix row.
    name = field.strip()
    if name.startswith("'") and name.endswith("'"):
        require(name.upper() != "'MARKER'", 'Integer marker')
        _label(name[1:-1])
        return name
    return _label(field)


def _entries(line):
    require(not (line[:4] + line[12:14] + line[22:24] + line[36:39]
                 + line[47:49] + line[61:]).strip(), 'Misaligned record')
    for offset in (14, 39):
        if offset == 39 and not line[39:].strip():
            break
        row = _row_name(line[offset:offset+8])
        value = line[offset+10:offset+22].strip()
        require(_MPS_NUMBER.fullmatch(value), 'Invalid decimal')
        yield row, Fraction(value)


def _interval(sense, b, width):
    if width is None:
        return (None if sense == 'L' else b, None if sense == 'G' else b)
    if sense == 'L' or (sense == 'E' and width < 0):
        return b - abs(width), b
    return b, b + abs(width)


def read_lp(raw):
    """Read one fixed-field continuous minimization LP and preserve both endpoints."""
    require(type(raw) is bytes and 0 < len(raw) <= 8*1024**2, 'Invalid MPS')
    rows, cols, rhs, ranges, bounds, vectors = {}, {}, {}, {}, {}, {}
    objective = current = stage = None
    expected = {None: ('NAME',), 'NAME': ('ROWS',), 'ROWS': ('COLUMNS',), 'COLUMNS': ('RHS',),
                'RHS': ('RANGES', 'BOUNDS', 'ENDATA'), 'RANGES': ('BOUNDS', 'ENDATA'),
                'BOUNDS': ('ENDATA',), 'ENDATA': ()}
    for line in raw.decode('ascii').replace('\r\n', '\n').split('\n'):
        require(line.isprintable(), 'Invalid control character')
        line = line.rstrip(' ')
        if not line or line.startswith('*'):
            continue
        if line[0] != ' ':
            key = 'NAME' if line.startswith('NAME ') else line
            require(key in expected[stage] and (key != 'NAME' or line[5:].strip()), 'Unexpected section')
            stage = key
            continue
        label = line[4:12].strip()
        if stage == 'ROWS':
            kind = line[1:3].strip()
            name = _row_name(label)
            require(kind in {'N','L','G','E'} and line[3:4] == ' ' and not line[12:] and
                    len(rows) < 2049 and name not in rows, 'Invalid row')
            if kind == 'N':
                require(objective is None, 'Repeated objective')
                objective = name
            rows[name] = kind
        elif stage == 'COLUMNS':
            name = _label(label)
            if current != name:
                require(name not in cols and len(cols) < 2048, 'Invalid column')
                cols[name] = {}
                current = name
            for row, value in _entries(line):
                require(row in rows and row not in cols[name], 'Invalid coefficient')
                cols[name][row] = value
        elif stage in ('RHS', 'RANGES', 'BOUNDS'):
            if label:
                _label(label)
            require(vectors.setdefault(stage, label) == label, 'More than one vector')
            if stage != 'BOUNDS':
                vector = rhs if stage == 'RHS' else ranges
                for row, value in _entries(line):
                    require(row in rows and row not in vector, 'Unknown or repeated RHS or range')
                    vector[row] = value
                continue
            kind = line[1:3]
            var = _label(line[14:22])
            require(var in cols and kind in ('LO','UP','FX','FR') and
                    not (line[3:4]+line[12:14]+line[22:24]+line[36:]).strip(), 'Invalid bound')
            value = line[24:36].strip()
            if kind == 'FR':
                require(not value, 'Value on free bound')
                amount = None
            else:
                require(_MPS_NUMBER.fullmatch(value), 'Expected bound value')
                amount = Fraction(value)
            entries = bounds.setdefault(var, {})
            for side in (('LO','UP') if kind in ('FX','FR') else (kind,)):
                require(side not in entries, 'Repeated bound')
                entries[side] = amount
        else:
            raise ValueError('Misplaced data')
    require(stage == 'ENDATA' and cols and len(rows) > 1 and objective is not None and
            objective not in ranges and not rhs.get(objective, 0), 'Missing LP or objective offset')
    del rows[objective]
    limits = {}
    for name in cols:
        entries = bounds.get(name, {})
        lo, hi = entries.get('LO', ZERO), entries.get('UP')
        require(lo is None or hi is None or lo <= hi, 'Empty or ambiguous column interval')
        limits[name] = lo, hi
    intervals = {r:_interval(kind, rhs.get(r, ZERO), ranges.get(r)) for r, kind in rows.items()}
    costs = {j:col.pop(objective, ZERO) for j, col in cols.items()}
    return cols, limits, intervals, costs


def _support(value, price, bounds):
    lo, hi = bounds
    require((lo is None or lo <= value) and (hi is None or value <= hi), 'Infeasible point')
    if not price:
        return ZERO
    endpoint = lo if price > 0 else hi
    require(endpoint is not None, 'Unbounded price term')
    return price * endpoint


def verify(raw, proof):
    """Require a complete rational certificate in the coordinates of raw MPS bytes."""
    require(type(proof) is dict and proof.keys() == {'point','dual','objective'}, 'Unexpected fields')
    cols, limits, rows, costs = read_lp(raw)
    for field, expected in [('point', cols), ('dual', rows)]:
        require(type(proof[field]) is dict and proof[field].keys() == expected.keys(), 'Wrong labels')
    dual = {r:_number(y) for r, y in proof['dual'].items()}
    activity = dict.fromkeys(rows, ZERO)
    primal = bound = ZERO
    for j, col in cols.items():
        x = _number(proof['point'][j])
        primal += costs[j] * x
        reduced = costs[j]
        for i, coefficient in col.items():
            activity[i] += coefficient * x
            reduced -= dual[i] * coefficient
        bound += _support(x, reduced, limits[j])
    for r, limits_i in rows.items():
        bound += _support(activity[r], dual[r], limits_i)
    require(primal == bound == _number(proof['objective']), 'Nonzero gap or wrong objective')
    return primal
