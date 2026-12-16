"""Post-run audit of the decimal coefficients in the frozen neos-1223462 MPS.

This checks one contradiction directly from the text, independently of the
solver and its parser. It has no role in selecting or solving the models.
"""
from hashlib import sha256


DIGEST = '47f93d061784af1846c7c932876dafc6865dd0ad6dd48a8cb61ec68712d16290'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(raw):
    """Check 38 equality rows on the original uncompressed bytes."""
    require(sha256(raw).hexdigest() == DIGEST, 'Unexpected neos-1223462 input')
    equations = {f'R{4081 + 4*i}' for i in range(35)}
    totals = {'R4341', 'R4342', 'R4343'}
    rows = {r: {} for r in equations | totals}
    columns = {f'C{j}' for j in range(1926, 2066)}
    equalities, binary = set(), set()
    rhs = {}
    section, integral = '', False

    # This specific file has one (row, value) pair per line and one RHS.
    for line in raw.decode('ascii').splitlines():
        fields = line.split()
        if not line.startswith(' '):
            section = fields[0]
        elif section == 'ROWS':
            kind, row = fields
            if row in rows:
                require(kind == 'E' and row not in equalities, 'Expected an equality')
                equalities.add(row)
        elif section == 'COLUMNS':
            col, row, token = fields
            if row == "'MARKER'":
                expected = "'INTEND'" if integral else "'INTORG'"
                require(token == expected, 'Unbalanced integer markers')
                integral = not integral
            elif row in rows:
                require(integral and col not in rows[row], 'Expected unique integer column')
                rows[row][col] = token
        elif section == 'RHS':
            label, row, token = fields
            if row in rows:
                require(label == 'B' and row not in rhs, 'Unexpected RHS')
                rhs[row] = int(token)
        elif section == 'RANGES':
            require(fields[1] not in rows, 'Ranged equality')
        elif section == 'BOUNDS':
            kind, label, col, token = fields
            if col in columns:
                require((kind, label, token) == ('UP', 'BOUND', '1') and col not in binary,
                        'Expected a binary variable')
                binary.add(col)
    require(not integral and equalities == rows.keys() and binary == columns,
            'Missing equality, integer declaration or bound')

    # Sum R4081, R4085, ..., R4217. The three columns on the right run
    # through exactly the groups whose sums are fixed by R4341..R4343.
    starts = (1961, 1996, 2031)
    for i in range(35):
        row = f'R{4081 + 4*i}'
        expected = {f'C{j+i}': '-0.333333333' for j in starts}
        expected[f'C{1926+i}'] = '1'
        require(rows[row] == expected and rhs.get(row, 0) == 0, f'Unexpected {row}')
    for row, start in zip(sorted(totals), starts, strict=True):
        expected = {f'C{start+i}': '1' for i in range(35)}
        require(rows[row] == expected and rhs[row] == 2, f'Unexpected {row}')

    # The sum of C1926..C1960 must be integral, yet these rows force
    # 10^9 times that sum to equal 333333333 * (2 + 2 + 2) = 1999999998.
    numerator = 333333333 * sum(rhs[row] for row in totals)
    require(numerator % 10**9 != 0, 'No integrality contradiction')
    return True
