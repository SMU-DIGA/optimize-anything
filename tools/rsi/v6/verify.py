"""Independent exact certificate replay for the v6 continuous LP panel.

The input is a minimization problem with x >= 0. For each feasible z,
yᵀb <= yᵀAz <= cᵀz follows from the signs of the row multipliers and
Aᵀy <= c. A feasible x attaining yᵀb is therefore globally optimal.
No basis, search trace, reference objective or rounded MPS reader is trusted.

The caller supplies original uncompressed MPS bytes and a decoded proof.
It must pin the source bytes and reject duplicate JSON keys before decoding
to a dictionary. All checks below use Python's standard library.
"""
from fractions import Fraction
import re


def _require(ok, why):
    if not ok:
        raise ValueError(why)


_DECIMAL = r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)'
_MPS_NUMBER = re.compile(_DECIMAL + r'(?:[Ee][+-]?[0-9]{1,2})?')
_RATIONAL = re.compile(_DECIMAL + r'|[+-]?[0-9]+/[1-9][0-9]*')


def _number(value):
    _require(type(value) is str and 1 <= len(value) <= 4096 and _RATIONAL.fullmatch(value),
             'Expected an exact rational string')
    return Fraction(value)


def _label(field):
    name = field.strip()
    _require(name and ' ' not in name and "'" not in name and not name.startswith('$'),
             'Expected a single fixed-field name')
    return name


def _entries(line):
    # Fixed MPS fields are one-based at columns 5, 15, 25, 40 and 50.
    _require(not (line[:4] + line[12:14] + line[22:24] + line[36:39]
                  + line[47:49] + line[61:]).strip(), 'Bad MPS field alignment')
    for start in (14, 39):
        if start == 39 and not line[39:].strip():
            break
        row = _label(line[start:start+8])
        value = line[start+10:start+22].strip()
        _require(_MPS_NUMBER.fullmatch(value), 'Invalid MPS decimal')
        yield row, Fraction(value)


def _parse(raw):
    """Read only the panel's fixed-field MPS subset, preserving exact decimals."""
    _require(type(raw) is bytes and 0 < len(raw) <= 8 * 1024**2, 'Expected bounded MPS bytes')
    lines = raw.decode('ascii').replace('\r\n', '\n').split('\n')
    headings = ('NAME', 'ROWS', 'COLUMNS', 'RHS', 'ENDATA')
    stage = 0
    rows, columns, rhs = {}, {}, {}
    objective = current = vector = None
    for line in lines:
        _require(line.isprintable(), 'Control character in MPS')
        line = line.rstrip(' ')
        if not line or line.startswith('*'):
            continue
        if not line.startswith(' '):
            if stage == 0:
                _require(line.startswith('NAME ') and line[5:].strip(), 'Missing MPS name')
            else:
                _require(stage < len(headings) and line == headings[stage], 'Unexpected MPS section')
            stage += 1
        elif stage == 2:
            kind = line[1:3].strip()
            _require(kind in {'N', 'L', 'G', 'E'} and line[3:4] == ' ' and not line[12:],
                     'Invalid MPS row')
            name = _label(line[4:12])
            _require(name not in rows and len(rows) < 2049, 'Repeated or excessive MPS row')
            if kind == 'N':
                _require(objective is None, 'Multiple objectives')
                objective = name
            rows[name] = kind
        elif stage in (3, 4):
            name = line[4:12].strip()
            if stage == 3:
                name = _label(name)
                if current != name:
                    _require(name not in columns and len(columns) < 1024, 'Repeated or excessive column')
                    columns[name] = {}
                    current = name
                entries = columns[name]
            else:
                if name:
                    _label(name)
                # The BLEND regression uses an unnamed RHS throughout.
                _require(vector is None or vector == name, 'Multiple RHS vectors')
                vector = name
                entries = rhs
            for row, value in _entries(line):
                _require(row in rows and row not in entries, 'Unknown or repeated MPS entry')
                entries[row] = value
        else:
            raise ValueError('Unexpected MPS data')
    _require(stage == len(headings) and columns and len(rows) > 1 and objective is not None,
             'Incomplete LP')
    _require(rhs.get(objective, 0) == 0, 'Unsupported objective offset')
    del rows[objective]
    return objective, rows, columns, rhs


def verify(raw: bytes, proof: dict) -> Fraction:
    """Return the common primal and dual objective or raise ValueError."""
    _require(type(proof) is dict and proof.keys() == {'point', 'dual', 'objective'},
             'Unexpected proof fields')
    objective, rows, columns, rhs = _parse(raw)
    for key, expected in [('point', columns), ('dual', rows)]:
        _require(type(proof[key]) is dict and proof[key].keys() == expected.keys(),
                 f'Expected exactly the original {key} labels')
    y = {name: _number(value) for name, value in proof['dual'].items()}
    for name, kind in rows.items():
        _require((kind != 'L' or y[name] <= 0) and (kind != 'G' or y[name] >= 0),
                 'Wrong multiplier sign')

    activity = dict.fromkeys(rows, Fraction(0))
    primal = Fraction(0)
    for name, column in columns.items():
        x = _number(proof['point'][name])
        _require(x >= 0, 'Negative primal variable')
        cost = column.get(objective, 0)
        primal += cost * x
        price = Fraction(0)
        for row, coefficient in column.items():
            if row != objective:
                activity[row] += coefficient * x
                price += coefficient * y[row]
        _require(price <= cost, 'Dual column violation')

    dual = Fraction(0)
    for name, kind in rows.items():
        b = rhs.get(name, 0)
        a = activity[name]
        _require(a == b or (kind == 'L' and a < b) or (kind == 'G' and a > b),
                 'Primal row violation')
        dual += b * y[name]
    _require(primal == dual == _number(proof['objective']), 'Nonzero gap or incorrect objective')
    return primal
