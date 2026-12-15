"""Original MPS for v7 replay. No OA boxing, presolve, or inferred upper bound."""
from fractions import Fraction
import re

NUMBER = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,2})?')


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def number(s):
    require(len(s) <= 64 and NUMBER.fullmatch(s), 'Invalid number')
    return Fraction(s)


def parse(raw):
    """One objective, minimization, x >= 0 and explicit LI 0 or upper bounds for integers."""
    require(type(raw) is bytes and len(raw) <= 4*1024**2, 'Bad file')
    stages = ['NAME', 'ROWS', 'COLUMNS', 'RHS', 'BOUNDS', 'ENDATA']
    at, objective, marker = -1, None, False
    kinds, cols, rhs, vectors = {}, {}, {}, {}
    highs, lows, integers = {}, set(), set()
    for line in raw.decode('ascii').splitlines():
        if not line.strip() or line.startswith('*'):
            continue
        fields = line.split()
        k = fields[0]
        if not line[0].isspace():
            at += 1
            require(at < len(stages) and k == stages[at] and not marker and
                    (len(fields) == 1 or (k == 'NAME' and len(fields) == 2)), 'Bad MPS section')
        elif at == 1:
            require(len(fields) == 2 and k in ('N','L','G','E') and fields[1] not in kinds, 'Bad row')
            if k == 'N':
                require(objective is None, 'Multiple objectives')
                objective = fields[1]
            kinds[fields[1]] = k
        elif at in (2, 3):
            require(len(fields) in (3, 5), 'Bad entry')
            if at == 2:
                if fields[1] == "'MARKER'":
                    require(len(fields) == 3 and fields[2] == ("'INTEND'" if marker else "'INTORG'"),
                            'Mismatched marker')
                    marker = not marker
                    continue
                if k in cols:
                    require(k == next(reversed(cols)) and marker == (k in integers), 'Column reopened')
                if marker:
                    integers.add(k)
                target = cols.setdefault(k, {})
            else:
                require(k == vectors.setdefault(at, k), 'Multiple RHS vectors')
                target = rhs
            for row, value in zip(fields[1::2], fields[2::2], strict=True):
                require(row in kinds and row not in target and (at == 2 or row != objective),
                        'Repeated or unknown entry or objective offset')
                target[row] = number(value)
        elif at == 4:
            require(len(fields) == 4 and k in ('LI','UI','UP','LO','FX'), 'Bad bound')
            _, vector, name, token = fields
            require(name in cols and vector == vectors.setdefault(at, vector), 'Bad bound vector')
            v = number(token)
            if k in ('LI','UI'):
                integers.add(name)
            if k == 'FX':
                require(v == 0 and name not in highs and name not in lows, 'Expected fixed zero')
                highs[name] = v
                lows.add(name)
            elif k in ('LI','LO'):
                require(name not in lows and v == 0 and (k == 'LI' or name not in integers),
                        'Expected explicit LI 0 or continuous LO 0')
                lows.add(name)
            else:
                require(name not in highs and v >= 0, 'Bad upper bound')
                highs[name] = v
        else:
            raise ValueError('Stray data')
    require(at == 5 and objective is not None and integers and
            0 < len(cols) <= 256 and 1 < len(kinds) <= 513, 'Incomplete or oversized integer model')
    require(all((j in highs and highs[j].denominator == 1) or (j not in highs and j in lows)
                for j in integers), 'Ambiguous integer bounds')

    def row_values(i):
        return [c.get(i, Fraction(0)) for c in cols.values()]

    return dict(names=list(cols), cost=row_values(objective), integer=[j in integers for j in cols],
                upper=[highs.get(j) for j in cols],
                rows=[(kind, row_values(i), rhs.get(i,Fraction(0))) for i,kind in kinds.items()
                      if kind != 'N'])
