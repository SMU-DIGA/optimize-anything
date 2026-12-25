"""Exact replay of a priced search tree: no point of a mixed-integer program costs less than a target.

`evidence.tree` holds
- `scale`   S, a positive integer. All prices are integers and count as multiples of 1/S,
- `target`  t, an integer. Claim: S times the cost of every feasible point is at least t,
            Numbers beyond 64 bits are strings, since many readers of JSON would round them,
- `forms`   extra rows `[[column, coefficient], ...]` with integers over integer columns. They have no
            sides of their own and exist to split on them,
- `proof`   base64 of the steps, which are variable-length integers.

Bounds of continuous columns, rows and costs are first multiplied by the least power of ten that makes them
integral, and bounds of integer columns are rounded inwards. A node is a box,
sides for all rows, and one price per row, zero at the root. Its bound is

    S (cost of settled columns) + sum of price * side + sum over open columns of the least reduced cost in the box,

where a positive price pays for the lower side and a negative one for the upper side. Steps:

    0, d_1 .. d_m      add d_i to the price of every row
    1, k, (g, d) * k   add d to the price of k rows, g rows after the last one
    2, f, k            split on form f: first <= k, then >= k + 1
    3 + 2 p + s, [k]   split on the p-th open column: values from low up to low + k and those above. `k` is
                       written if the box holds more than two values and is 0 otherwise. s = 1 starts with the upper part

After new prices the node is closed when the bound reaches the target. Otherwise integer columns lose the
values whose reduced cost alone would reach it, and columns with one value left are settled.
"""
from base64 import b64decode
from math import ceil, floor
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

DEPTH = 100_000
LONG = re.compile(r'-?[0-9]{1,60}')


class Steps:
    def __init__(self, data):
        self.data, self.at = data, 0

    def natural(self):
        out = shift = 0
        while True:
            if self.at == len(self.data):
                raise ValueError('The proof ends early')
            b = self.data[self.at]
            self.at += 1
            out |= (b & 127) << shift
            if b < 128:
                return out
            shift += 7
            if shift > 700:
                raise ValueError('A number in the proof is too long')

    def integer(self):
        v = self.natural()
        return v//2 if v % 2 == 0 else -(v + 1)//2


def whole(values, what):
    """Least power of ten that makes all values integral."""
    for digits in range(13):
        if all((v*10**digits).denominator == 1 for v in values):
            return 10**digits
    raise ValueError(f'{what} has too many digits')


def problem(m, forms):
    """Integer data: (cost, sides, entries per column, box, integer) and the factor of the cost.

    A continuous column with decimals in its bounds is counted in parts of ten, a hundred and so on. The bounds of an
    integer column are rounded inwards."""
    n = len(m['cost'])
    box, part = [], []
    for j, (low, high, ints) in enumerate(zip(m['lower'], m['upper'], m['integer'], strict=True)):
        by = 1 if ints else whole([s for s in (low, high) if s is not None], f'The box of column {j}')
        box.append((None if low is None else ceil(low*by), None if high is None else floor(high*by)))
        part.append(by)
    costs = [c/by for c, by in zip(m['cost'], part, strict=True)]
    unit = whole(costs, 'The cost')
    cost = [int(c*unit) for c in costs]
    sides, entries = [], [[] for _ in range(n)]
    for i, (low, row, high) in enumerate(m['rows']):
        row = {j: a/part[j] for j, a in row.items()}
        by = whole([*row.values(), *(s for s in (low, high) if s is not None)], f'Row {i}')
        sides.append(tuple(None if s is None else int(s*by) for s in (low, high)))
        for j, a in row.items():
            if a:
                entries[j].append((i, int(a*by)))
    if type(forms) is not list:
        raise ValueError('Forms are a list')
    for f, form in enumerate(forms, len(sides)):
        sides.append((None, None))
        seen = set()
        for j, a in form:
            if type(j) is not int or type(a) is not int or not 0 <= j < n or j in seen:
                raise ValueError('A form needs integers and distinct columns')
            seen.add(j)
            entries[j].append((f, a))
    return cost, sides, entries, box, m['integer'], unit


def integral(data, f):
    """Whether row `f` takes integers only."""
    return all(w or all(i != f for i, _ in e) for w, e in zip(data[4], data[2], strict=True))


def learn(data, rows, lemma):
    """The data with the lower side that a lemma proves for one of the forms."""
    f, scale, target, proof = lemma
    cost, sides, entries, box, integer = data
    f += rows
    if not rows <= f < len(sides) or scale <= 0:
        raise ValueError('A lemma about a form that does not exist or without a positive scale')
    replay(([sum(a for i, a in e if i == f) for e in entries], sides, entries, box, integer), rows, scale, target, proof)
    if scale != 1 and not integral(data, f):
        raise ValueError('A lemma with a scale needs integral columns')
    low, high = sides[f]
    side = -(-target//scale)
    return cost, sides[:f] + [(side if low is None else max(side, low), high)] + sides[f + 1:], entries, box, integer


def replay(data, rows, scale, target, proof):
    """Raises ValueError unless every node is closed. Returns the number of price steps."""
    cost, sides, entries, box, integer = data
    steps = Steps(proof)
    count = len(sides)
    start = [(j, *box[j]) for j in range(len(cost))]
    # (open columns, sides, settled cost, prices)
    stack = [(start, sides, 0, [0]*count)]
    priced = 0
    while stack:
        free, sides, paid, prices = stack.pop()
        while True:
            code = steps.natural()
            if code < 2:
                prices = prices[:]
                if code == 0:
                    for i in range(count):
                        prices[i] += steps.integer()
                else:
                    i = -1
                    for _ in range(steps.natural()):
                        i += 1 + steps.natural()
                        if i >= count:
                            raise ValueError('A price for a row that does not exist')
                        prices[i] += steps.integer()
                priced += 1
                bound = scale*paid
                for y, (low, high) in zip(prices, sides, strict=True):
                    if y:
                        side = low if y > 0 else high
                        if side is None:
                            raise ValueError('A price on a side that does not exist')
                        bound += y*side
                reduced = []
                for j, low, high in free:
                    r = scale*cost[j]
                    for i, a in entries[j]:
                        r -= prices[i]*a
                    reduced.append(r)
                    if r:
                        at = low if r > 0 else high
                        if at is None:
                            raise ValueError('A reduced cost on an open side')
                        bound += r*at
                gap = target - bound
                if gap <= 0:
                    break
                kept, settled = [], []
                for (j, low, high), r in zip(free, reduced, strict=True):
                    if integer[j] and r:
                        room = (gap - 1)//abs(r)
                        if r > 0 and (high is None or high - low > room):
                            high = low + room
                        elif r < 0 and (low is None or high - low > room):
                            low = high - room
                    if low is not None and low == high:
                        settled.append((j, low))
                    else:
                        kept.append((j, low, high))
                free, (sides, paid) = kept, settle(cost, entries, sides, paid, settled)
                continue
            if code == 2:
                f, k = steps.natural(), steps.integer()
                f += rows
                if f >= count:
                    raise ValueError('A split on a form that does not exist')
                if not integral(data, f):
                    raise ValueError('A split on a form with a column that is not integral')
                # The settled columns are already out of the sides, so k counts the open ones only.
                low, high = sides[f]
                below = sides[:f] + [(low, k if high is None else min(k, high))] + sides[f + 1:]
                above = sides[:f] + [(k + 1 if low is None else max(k + 1, low), high)] + sides[f + 1:]
                stack.append((free, above, paid, prices))
                sides = below
                continue
            place, upper = divmod(code - 3, 2)
            if place >= len(free):
                raise ValueError('A split on a column that is not open')
            j, low, high = free[place]
            if not integer[j] or low is None or high is None:
                raise ValueError('A split needs an integer column with a finite box')
            k = low + (steps.natural() if high - low > 1 else 0)
            if k >= high:
                raise ValueError('A split without an upper part')
            parts = [(low, k), (k + 1, high)]
            second, first = (parts if upper else parts[::-1])
            for part in (second, first):
                rest = free[:place] + ([] if part[0] == part[1] else [(j, *part)]) + free[place + 1:]
                s, p = settle(cost, entries, sides, paid, [(j, part[0])] if part[0] == part[1] else [])
                if part is second:
                    stack.append((rest, s, p, prices))
                else:
                    free, sides, paid = rest, s, p
            if len(stack) > DEPTH:
                raise ValueError('The tree is too deep')
    if steps.at != len(proof):
        raise ValueError('The proof goes on after its end')
    return priced


def settle(cost, entries, sides, paid, columns):
    """Takes columns with a known value out of the rows."""
    if any(v for _, v in columns):
        sides = sides[:]
        for j, v in columns:
            if v:
                paid += cost[j]*v
                for i, a in entries[j]:
                    low, high = sides[i]
                    sides[i] = (None if low is None else low - a*v, None if high is None else high - a*v)
    return sides, paid


def written(data, rows, scale, target, lemmas=()):
    """The integer model as text, for the other two implementations: `tree-checker` and `proofs/RunPricedTree.lean`.

    First line: columns, rows with forms, rows of the model, scale, target. Then one line per row with its
    sides, one per column with cost, 1 if integral, low, high and pairs of row and coefficient, and one per
    lemma with form, scale, target and the length of its proof. The proofs follow each other in the second file.
    """
    cost, sides, entries, box, integer = data

    def end(v):
        return '-' if v is None else str(v)
    lines = [f'{len(cost)} {len(sides)} {rows} {scale} {target}']
    lines += [f'{end(low)} {end(high)}' for low, high in sides]
    lines += [' '.join([str(c), str(int(w)), end(low), end(high), *(f'{i} {a}' for i, a in e)])
              for c, w, (low, high), e in zip(cost, integer, box, entries, strict=True)]
    lines += [f'{f} {s} {t} {len(p)}' for f, s, t, p in lemmas]
    return '\n'.join(lines) + '\n'


def replayed(program, data, rows, scale, target, lemmas, proof):
    """Leaves the replay to another program."""
    with TemporaryDirectory() as folder:
        model, steps = Path(folder)/'model', Path(folder)/'proof'
        model.write_text(written(data, rows, scale, target, lemmas))
        steps.write_bytes(b''.join([*(l[3] for l in lemmas), proof]))
        done = subprocess.run([program, model, steps], capture_output=True, text=True)
    if done.returncode or done.stdout.split()[:1] != ['accepted']:
        raise ValueError('The tree is refused: ' + (done.stderr or done.stdout).strip()[-200:])


def bound(m, evidence):
    """The proved lower bound of the objective as a fraction. `OA_TREE_CHECKER` names a faster program for the replay."""
    from fractions import Fraction as F
    if type(evidence) is not dict or set(evidence) - {'lemmas'} != {'scale', 'target', 'forms', 'proof'}:
        raise ValueError('A tree needs scale, target, forms and proof')
    scale, target = (int(v) if type(v) is str and LONG.fullmatch(v) else v for v in (evidence['scale'], evidence['target']))
    if type(scale) is not int or type(target) is not int or scale <= 0:
        raise ValueError('Scale and target are integers')
    *data, unit = problem(m, evidence['forms'])
    proof = b64decode(evidence['proof'], validate=True)
    lemmas = []
    for f, s, t, p in evidence.get('lemmas') or []:
        if any(type(v) is not int for v in (f, s, t)) or f < 0:
            raise ValueError('A lemma needs integers')
        lemmas.append((f, s, t, b64decode(p, validate=True)))
    program = os.environ.get('OA_TREE_CHECKER')
    if program:
        replayed(program, data, len(m['rows']), scale, target, lemmas, proof)
    else:
        for lemma in lemmas:
            data = learn(data, len(m['rows']), lemma)
        replay(data, len(m['rows']), scale, target, proof)
    return m['offset'] + F(target, scale*unit)
