"""Reader for the v6 LP lab. Preserve implicit infinite upper bounds."""
from fractions import Fraction
import re


def check(test, message):
    if not test:
        raise ValueError(message)


def number(s):
    check(re.fullmatch(r'[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[Ee][+-]?[0-9]{1,2})?', s), 'Invalid coefficient')
    return Fraction(s)


def parse(raw):
    """Minimize cᵀx over nonnegative continuous columns, with L/G/E rows."""
    check(len(raw) <= 8*1024**2, 'MPS file too large')
    sections = {}
    expected = ['NAME', 'ROWS', 'COLUMNS', 'RHS', 'ENDATA']
    for line in raw.decode('ascii').splitlines():
        if not line.strip() or line.startswith('*'):
            continue
        if not line.startswith(' '):
            section = line.split()[0]
            check(expected and section == expected.pop(0) and
                  (section == 'NAME' or line.strip() == section), 'Unsupported MPS section')
            sections[section] = []
        else:
            check(sections and section in ('ROWS', 'COLUMNS', 'RHS'), 'Misplaced record')
            sections[section].append(line)
    check(not expected, 'Truncated MPS')

    kinds = {}
    for line in sections['ROWS']:
        kind, name = line.split()
        check(kind in ('L', 'G', 'E', 'N') and name not in kinds and line[4:12].strip() == name,
              'Invalid row')
        kinds[name] = kind
    objective, = (key for key in kinds if kinds[key] == 'N')
    check(1 < len(kinds) <= 2049, 'Invalid row count')
    matrix = {key: {} for key in kinds}
    rhs, columns, vectors = {}, {}, set()
    for field in ('COLUMNS', 'RHS'):
        for line in sections[field]:
            name = line[4:12].strip()
            pairs = line[12:].split()
            check(not line[:4].strip() and len(pairs) in (2, 4), 'Invalid record')
            if field == 'COLUMNS':
                check(len(name.split()) == 1, 'Missing column')
                index = columns.setdefault(name, len(columns))
            else:
                vectors.add(name)
                check(len(vectors) == 1, 'Multiple RHS vectors')
            for row, value in zip(pairs[::2], pairs[1::2], strict=True):
                check(row in kinds, 'Unknown row')
                if field == 'COLUMNS':
                    check(index not in matrix[row], 'Duplicate coefficient')
                    matrix[row][index] = number(value)
                else:
                    check(row not in rhs, 'Duplicate RHS')
                    rhs[row] = number(value)
    check(0 < len(columns) <= 1024 and not rhs.get(objective), 'Unsupported LP')
    zero = Fraction(0)
    return dict(names=list(columns), cost=[matrix[objective].get(j, zero) for j in range(len(columns))],
                rows=[(name, kind, matrix[name], rhs.get(name, zero))
                      for name, kind in kinds.items() if name != objective])
