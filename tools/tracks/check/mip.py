"""Exact check of a proposal for a mixed-integer program in MPS form.

`solution` lists one value per column in input order. A JSON number stands for the
decimal that was printed, a string for an exact decimal or a fraction such as `3/7`. `evidence.row_prices` lists
one price per row in input order and proves the Lagrangian bound over the box.
`evidence.tree` is a priced search tree and proves a better one, see `tree.py`.
`LAZYCONS` holds ordinary rows. A row of `INDICATORS` counts only while its 0-1 column has
the given value, and evidence for a bound is refused for models with such rows.
"""
from fractions import Fraction as F
from functools import lru_cache
from math import ceil, gcd, lcm
from pathlib import Path
import re
import sys

RSI = str(Path(__file__).resolve().parents[2]/'rsi')
if RSI not in sys.path:
    sys.path.insert(0, RSI)
from milp.model import parse  # noqa: E402

from . import tree  # noqa: E402

TOLERANCE = F(1, 10**6)
DECIMAL = re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,3})?|\d+/0*[1-9]\d*')
FLAG = re.compile(rb'(?m)^([ \t]+(?:FR|BV|MI|PL)[ \t]+\S+[ \t]+\S+)[ \t]+[-+.0-9eEdD]+[ \t]*(\r?)$')


SWITCHES = re.compile(rb'(?m)^INDICATORS[ \t]*\r?\n((?:[ \t*].*\n|[ \t\r]*\n)*)')
LAZY = re.compile(rb'(?m)^LAZYCONS[ \t]*\r?\n')


def switches(m, raw, lines):
    """`{row: (column, value)}` for rows that count only while the column has the value."""
    rows = [line.split()[1].decode() for line in re.search(rb'(?ms)^ROWS[^\n]*\n(.*?)^COLUMNS', raw)[1].splitlines()
            if not line.startswith(b'*') and len(line.split()) == 2 and line.split()[0] != b'N']
    if len(rows) != len(m['rows']):
        raise ValueError('Indicators need plain row names')
    rows, columns, out = {n: i for i, n in enumerate(rows)}, {n: j for j, n in enumerate(m['names'])}, {}
    for line in lines.decode().splitlines():
        if line.startswith('*') or not line.strip():
            continue
        try:
            word, row, column, value = line.split()
            i, j, value = rows[row], columns[column], F(value)
        except (KeyError, ValueError):
            raise ValueError(f'Invalid indicator {line.strip()[:60]}') from None
        low, high = m['lower'][j], m['upper'][j]
        if word != 'IF' or value not in (0, 1) or i in out:
            raise ValueError(f'Invalid indicator {line.strip()[:60]}')
        if not m['integer'][j] or low is None or low < 0 or high is None or high > 1:
            raise ValueError(f'The indicator {column} is not a 0-1 column')
        out[i] = j, value
    return out


@lru_cache(maxsize=2)
def model(raw):
    """Some writers put a number after a bound type that takes none. It has no meaning and the parser refuses it."""
    raw = LAZY.sub(b'', raw)
    found = SWITCHES.findall(raw)
    if len(found) > 1:
        raise ValueError('Two sections of indicators')
    head, mark, tail = SWITCHES.sub(b'', raw).partition(b'\nBOUNDS')
    m = parse(head + mark + FLAG.sub(rb'\1\2', tail))
    return {**m, 'switches': switches(m, raw, found[0]) if found else {}}


def exact(value):
    if type(value) in (int, float):
        value = repr(value)
    if type(value) is not str or len(value) > 400 or not DECIMAL.fullmatch(value):
        raise ValueError(f'Invalid number {str(value)[:40]}')
    return F(value)


def numbers(values, count, what):
    if type(values) is not list or len(values) != count:
        raise ValueError(f'{what} needs {count} values')
    return [exact(v) for v in values]


def point(m, x):
    """Objective and the largest row violation. Bounds and integrality have no tolerance."""
    for name, v, low, high, whole in zip(m['names'], x, m['lower'], m['upper'], m['integer'], strict=True):
        if (low is not None and v < low) or (high is not None and v > high):
            raise ValueError(f'Column {name} violates its bounds')
        if whole and v.denominator != 1:
            raise ValueError(f'Column {name} is not integral')
    worst = F(0)
    for i, (low, row, high) in enumerate(m['rows']):
        switch = m['switches'].get(i)
        if switch and x[switch[0]] != switch[1]:
            continue
        activity = sum((a*x[j] for j, a in row.items() if x[j]), F(0))
        for side, away in ((low, None if low is None else low - activity),
                           (high, None if high is None else activity - high)):
            if away is not None and away > 0:
                if away > TOLERANCE*max(1, abs(side)):
                    raise ValueError(f'Row {i} is violated by {float(away):.3g}')
                worst = max(worst, away)
    return m['offset'] + sum((c*v for c, v in zip(m['cost'], x, strict=True) if c and v), F(0)), worst


def lagrangian(m, y):
    """min over the box of cx + y(s - Ax) with every row activity s inside its sides, or None if unbounded."""
    reduced, total = list(m['cost']), m['offset']
    for price, (low, row, high) in zip(y, m['rows'], strict=True):
        if not price:
            continue
        side = low if price > 0 else high
        if side is None:
            return None
        total += price*side
        for j, a in row.items():
            reduced[j] -= price*a
    for d, low, high in zip(reduced, m['lower'], m['upper'], strict=True):
        if d:
            side = low if d > 0 else high
            if side is None:
                return None
            total += d*side
    return total


def lifted(m, bound):
    """The least possible objective at or above `bound`, if only integer columns have a cost."""
    costs = [c for c in m['cost'] if c]
    if not costs or any(c and not whole for c, whole in zip(m['cost'], m['integer'], strict=True)):
        return bound
    below = lcm(*(c.denominator for c in costs))
    step = F(gcd(*(int(c*below) for c in costs)), below)
    return m['offset'] + step*ceil((bound - m['offset'])/step)


def check(raw: bytes, result: dict) -> dict:
    m = model(raw)
    out = dict(objective=None, bound=None, bound_kind=None, exact_feasible=None, violation=None)
    if result.get('solution') is not None:
        value, worst = point(m, numbers(result['solution'], len(m['cost']), 'A solution'))
        out.update(objective=value, exact_feasible=worst == 0, violation=float(worst))
    evidence = result.get('evidence') or {}
    if m['switches'] and (evidence.get('row_prices') is not None or evidence.get('tree') is not None):
        raise ValueError('Evidence proves nothing for a model with indicator rows')
    prices = evidence.get('row_prices')
    if prices is not None:
        bound = lagrangian(m, numbers(prices, len(m['rows']), 'Row prices'))
        if bound is not None:
            bound = lifted(m, bound)
        out.update(bound=bound, bound_kind=None if bound is None else 'lagrangian')
    if evidence.get('tree') is not None:
        bound = lifted(m, tree.bound(m, evidence['tree']))
        if out['bound'] is None or bound > out['bound']:
            out.update(bound=bound, bound_kind='tree')
    if out['bound'] is not None and out['objective'] is not None and out['exact_feasible'] and out['bound'] > out['objective']:
        raise ValueError('The bound exceeds the objective of an exactly feasible point')
    return out
