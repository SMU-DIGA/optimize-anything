"""Exact single-row support for search. This module cannot issue a certificate.

Each entry is a positive weight and an integer capacity after subtracting
minimum row activity. A negative binary coefficient reverses the two choices.
A resource limit always leaves the corresponding choice available.
"""
from collections import deque
from math import ceil, floor, gcd, lcm, log
from time import monotonic


def possible(counts, demand, level='full'):
    """Necessary support for sum(w*z) = demand, 0 <= z <= counts[w].

    Counts must be nonnegative integers and weights positive integers.
    Only a False answer eliminates a choice. In particular an excessive
    shift count does not allow an incomplete table to rule out a value.
    """
    cap = sum(w*u for w, u in counts.items())
    target = min(demand, cap - demand)
    if target < 0:
        return False
    if target == 0 or level == 'interval':
        return True
    weights = [w for w, u in counts.items() if u and w <= target]
    if not weights:
        return False
    step = gcd(*weights)
    if target % step:
        return False
    if len(weights) == 1:
        return target <= step * counts[step]
    if level == 'gcd' or target // step > 2048:
        return True
    target //= step
    mask, bits, left = (1 << (target+1)) - 1, 1, 256
    for w in weights:
        shift = w // step
        for _ in range(min(counts[w], target // shift)):
            if left == 0:
                return True
            left -= 1
            bits = (bits | (bits << shift)) & mask
            if bits >> target:
                return True
    return False


def compile_row(p, lo, row, hi):
    """Scale exact rationals and retain only bounded, purely integral equations."""
    if lo is None or lo != hi or not row or len(row) > 4096:
        return
    scale = lo.denominator
    for j, a in row.items():
        if (not p['integer'][j] or p['lower'][j] is None or p['upper'][j] is None
                or not a or abs(a.numerator).bit_length() > 256):
            return
        scale = lcm(scale, a.denominator)
        if scale.bit_length() > 256:
            return
    demand = int(lo * scale)
    terms = []
    for j, a in row.items():
        l, u = ceil(p['lower'][j]), floor(p['upper'][j])
        if l > u or max(l.bit_length(), u.bit_length()) > 128:
            return
        coeff = int(a * scale)
        demand -= coeff * (l if coeff > 0 else u)
        if l < u:
            # sign zero denotes a bounded term which participates in support
            # but is not itself a 0/1 branching decision.
            sign = int(coeff < 0) + 1 if (l, u) == (0, 1) else 0
            terms.append((j, abs(coeff), u-l, sign))
    return demand, terms


def filter_row(compiled, fixed, level='full'):
    """One pair of queries per distinct binary weight, including complements.

    Return forced (column, value) pairs, or None for a local contradiction.
    Equal weights have interchangeable unit slots even across opposite signs.
    """
    demand, terms = compiled
    counts, free = {}, []
    for j, w, width, sign in terms:
        if sign and j in fixed:
            demand -= w * (fixed[j] ^ (sign-1))
        else:
            counts[w] = counts.get(w, 0) + width
            if sign:
                free.append((j, w, sign-1))
    if not possible(counts, demand, level):
        return None
    if not free:
        return []
    # Avoid a quadratic scan on long rows of distinct coefficients.
    if len(counts) > 48:
        return []
    forced, checked = [], {}
    for j, w, complement in free:
        if w not in checked:
            counts[w] -= 1
            zero = possible(counts, demand, level)
            one = possible(counts, demand-w, level)
            counts[w] += 1
            if not zero and not one:
                return None
            checked[w] = None if zero and one else int(one)
        if checked[w] is not None:
            forced.append((j, checked[w] ^ complement))
    return forced


class System:
    """Sparse incidence queues. No pairwise graph even for large exactly-one rows."""

    def __init__(self, p, end):
        self.rows = []
        self.indices = []
        self.incident = [[] for _ in p['cost']]
        self.priority = [0.0] * len(p['cost'])
        for i_model, row in enumerate(p['rows']):
            if monotonic() >= end:
                break
            compiled = compile_row(p, *row)
            if compiled is None:
                continue
            rhs, terms = compiled
            i = len(self.rows)
            self.rows.append(compiled)
            self.indices.append(i_model)
            score = 1 / (1 + len(terms))**0.5
            if (terms and rhs == terms[0][1] and
                    all(s == 1 and w == rhs for _, w, _, s in terms)):
                score += log(len(terms))
            for j, _, _, sign in terms:
                self.priority[j] += score
                if sign:
                    self.incident[j].append(i)

    def close(self, fixed, seeds, end, level='full', stats=None, trail=None):
        """Mutate a private branch. False rejects only this branch.

        seeds=None initializes all rows. Otherwise only assignments newly
        added to the inherited state can trigger further filtering.
        """
        if level == 'off':
            return True
        todo = deque(range(len(self.rows)) if seeds is None else
                     dict.fromkeys(i for j in seeds for i in self.incident[j]))
        queued = set(todo)
        work = 160000
        while todo:
            i = todo.popleft()
            queued.remove(i)
            work -= 1 + len(self.rows[i][1])
            if work < 0 or monotonic() >= end:
                return True
            forced = filter_row(self.rows[i], fixed, level)
            if stats is not None:
                stats['scans'] += 1
            if forced is None:
                if stats is not None:
                    stats['conflicts'] += 1
                if trail is not None:
                    trail.append((i, None, None))
                return False
            for j, v in forced:
                fixed[j] = v
                if trail is not None:
                    trail.append((i, j, v))
                if stats is not None:
                    stats['implied'] += 1
                for k in self.incident[j]:
                    if k not in queued:
                        queued.add(k)
                        todo.append(k)
        return True

    def contradiction(self, end):
        """Only an empty root state may generate a proof proposal.

        Slice the trail backwards so unrelated branches of propagation do
        not inflate the witness. The independent verifier checks every step.
        """
        trail = []
        if self.close({}, None, end, trail=trail):
            return
        last, _, _ = trail.pop()
        needed = {j for j, _, _, sign in self.rows[last][1] if sign}
        steps = []
        work = 50000
        for i, j, v in reversed(trail):
            if j not in needed:
                continue
            work -= len(self.rows[i][1])
            if work < 0 or len(steps) == 512 or monotonic() >= end:
                return
            steps.append([str(self.indices[i]), str(j), str(v)])
            needed.update(k for k, _, _, sign in self.rows[i][1] if sign)
        return dict(kind='equality_support', trail=steps[::-1], row=str(self.indices[last]))
