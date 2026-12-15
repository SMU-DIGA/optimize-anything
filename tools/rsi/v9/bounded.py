"""Reduce a bounded LP to nonnegative variables, then map prices back."""
from fractions import Fraction

from v6.basis import solve
from v9.check import read_lp, ZERO


def expand(raw):
    cols, limits, rows, cost = read_lp(raw)
    pending = {r:{} for r in rows}
    shift = dict.fromkeys(rows, ZERO)
    names, prices, caps, inverse = [], [], [], {}
    for j, column in cols.items():
        lo, hi = limits[j]
        base = lo if lo is not None else ZERO
        indexes = []
        for i, a in column.items():
            shift[i] += base * a
        if lo != hi or lo is None:
            if hi is not None:
                caps.append((('cap', j), 'L', {len(names):Fraction(1)}, hi-base))
            for sign in ((1,) if lo is not None else (1,-1)):
                names.append((j, sign))
                prices.append(sign*cost[j])
                indexes.append((j, sign))
                for i, a in column.items():
                    pending[i][len(names)-1] = sign*a
        inverse[j] = base, indexes
    constraints = []
    for i, (lo, hi) in rows.items():
        a = pending[i]
        if lo == hi:
            constraints.append((('E', i), 'E', a, lo-shift[i]))
            continue
        if lo is not None:
            constraints.append((('G', i), 'G', a, lo-shift[i]))
        if hi is not None:
            constraints.append((('L', i), 'L', a, hi-shift[i]))
    model = dict(names=names, cost=prices, rows=constraints+caps)
    return model, inverse, list(rows), cost


def propose(raw):
    model, inverse, rows, cost = expand(raw)
    if model['names']:
        result = solve(model)
        if result is None:
            return None
    else:
        if any((sense == 'L' and b < 0) or (sense == 'G' and b > 0) or (sense == 'E' and b)
               for _, sense, _, b in model['rows']):
            return None
        result = dict(point={}, dual={}, iterations=0)
    point = {j:base + sum(sign*Fraction(result['point'][j, sign]) for j, sign in terms)
             for j, (base, terms) in inverse.items()}
    dual = dict.fromkeys(rows, ZERO)
    for (side, i), price in result['dual'].items():
        if side != 'cap':
            dual[i] += Fraction(price)
    value = sum(cost[j]*x for j, x in point.items())
    return dict(point={j:str(x) for j, x in point.items()},
                dual={i:str(y) for i, y in dual.items()},
                objective=str(value)), result['iterations']
