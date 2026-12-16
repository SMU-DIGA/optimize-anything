"""Binary local search. Every proposal is checked on the original exact model."""
from fractions import Fraction
from math import gcd, lcm
from random import Random
from time import monotonic

from milp.verify import objective


def _project(p, end):
    """Eliminate fixed columns and continuous variables defined by private equalities."""
    bits, aux, fixed = set(), set(), {}
    for j, integral in enumerate(p['integer']):
        lo, hi = p['lower'][j], p['upper'][j]
        if lo == hi and lo is not None:
            if integral and lo.denominator != 1:
                return
            fixed[j] = lo
        elif integral:
            if lo != 0 or hi != 1:
                return
            bits.add(j)
        else:
            aux.add(j)
    if not bits or len(aux) > len(p['rows']):
        return
    costs = list(map(Fraction, p['cost']))
    rows, definitions = [], {}
    for lo, row, hi in p['rows']:
        if monotonic() >= end:
            return
        offset = sum(row[j] * fixed[j] for j in fixed.keys() & row.keys())
        if lo is not None:
            lo -= offset
        if hi is not None:
            hi -= offset
        other = aux.intersection(row)
        a = {j: v for j, v in row.items() if j in bits and v}
        if other:
            if len(other) > 1 or lo is None or lo != hi:
                return
            j = other.pop()
            if j in definitions or not row[j]:
                return
            k = Fraction(row[j])
            definitions[j] = lo, a, k
            for i, v in a.items():
                costs[i] -= costs[j] * v / k
            lower, upper = p['lower'][j], p['upper'][j]
            if k < 0:
                lower, upper = upper, lower
            lo, hi = (None if b is None else lo - k * b for b in (upper, lower))
        if lo is None and hi is None:
            continue
        if not a:
            if (lo is not None and lo > 0) or (hi is not None and hi < 0):
                return
            continue
        # Exact integer activities even for decimal data. Skip very costly scales.
        scale = 1
        for v in (*a.values(), lo, hi):
            if v is not None:
                scale = lcm(scale, v.denominator)
                if scale.bit_length() > 100:
                    return
        coeff = {j: int(v * scale) for j, v in a.items()}
        d = gcd(*coeff.values())
        minimum = sum(v for v in coeff.values() if v < 0) // d
        maximum = sum(v for v in coeff.values() if v > 0) // d
        low = max(minimum, -(-int(lo * scale) // d)) if lo is not None else minimum
        high = min(maximum, int(hi * scale) // d) if hi is not None else maximum
        if low > high:
            return
        if low == minimum and high == maximum:
            continue
        if max(maximum, -minimum).bit_length() > 256:
            return
        rows.append((low, {j: v // d for j, v in coeff.items()}, high))
    if definitions.keys() != aux:
        return

    def recover(x):
        y = list(map(Fraction, x))
        for j, v in fixed.items():
            y[j] = Fraction(v)
        for j, (b, a, k) in definitions.items():
            y[j] = (b - sum(v * x[i] for i, v in a.items())) / k
        return y

    return sorted(bits), costs, rows, recover


def _cover(x, bits, rows, end):
    """Unweighted set cover. Maintain the gain or loss of each possible flip."""
    rng = Random(39)
    cols = [[] for _ in x]
    for i, row in enumerate(rows):
        for j in row:
            cols[j].append(i)
    active = {j for j in bits if x[j]}
    count = [0] * len(rows)
    owner = [0] * len(rows)
    for j in active:
        for i in cols[j]:
            count[i] += 1
            owner[i] ^= j
    weight = [1] * len(rows)
    score = [0] * len(x)
    bad = set()
    for i, n in enumerate(count):
        if n == 0:
            bad.add(i)
            for j in rows[i]:
                score[j] += 1
        elif n == 1:
            score[owner[i]] += 1

    def flip(j, delta):
        for i in cols[j]:
            w = weight[i]
            if count[i] == 1:
                score[owner[i]] -= w
            elif count[i] == 0:
                bad.remove(i)
                for k in rows[i]:
                    score[k] -= w
            count[i] += delta
            owner[i] ^= j
            if count[i] == 1:
                score[owner[i]] += w
            elif count[i] == 0:
                bad.add(i)
                for k in rows[i]:
                    score[k] += w

    best, answer = len(bits) + 1, None
    last = None
    while monotonic() < end:
        if not bad and len(active) < best:
            best, answer = len(active), active.copy()
            if best <= 1:
                break
        if bad and len(active) < best - 1:
            # The first cover can start from all zeroes.
            add = max(bits, key=score.__getitem__)
            if add in active:
                add = max(rows[next(iter(bad))], key=score.__getitem__)
        else:
            if not active:
                break
            candidates = list(active)
            if len(candidates) > 64 and bad:
                candidates = rng.sample(candidates, 64)
            else:
                rng.shuffle(candidates)
            drop = min(
                (j for j in candidates if j != last), key=score.__getitem__, default=candidates[0]
            )
            active.remove(drop)
            flip(drop, -1)
            if not bad or len(active) >= best - 1:
                continue
            row = rows[rng.choice(tuple(bad))]
            add = max((j for j in row if j != drop), key=score.__getitem__, default=drop)
        active.add(add)
        flip(add, 1)
        last = add
        if best <= len(bits):
            for i in bad:
                weight[i] += 1
                for j in rows[i]:
                    score[j] += 1
    if answer is not None:
        return [int(j in answer) for j in range(len(x))]


def _search(x, bits, costs, rows, end):
    """Alternate objective descent with tabu repairs in a random violated row."""
    rng = Random(39)
    n = len(x)
    scale = max(abs(costs[j]) for j in bits) or 1
    c = [0.0] * n
    for j in bits:
        c[j] = float(costs[j] / scale)
    cols = [[] for _ in x]
    low, high, value, weight, choices = [], [], [], [], []
    bad = set()
    for i, (lo, row, hi) in enumerate(rows):
        if monotonic() >= end:
            return
        v = sum(a * x[j] for j, a in row.items())
        low.append(lo)
        high.append(hi)
        value.append(v)
        choices.append(list(row))
        if not lo <= v <= hi:
            bad.add(i)
        weight.append(1.0 / max(map(abs, row.values())))
        for j, a in row.items():
            cols[j].append((i, a))
    tabu = [0] * n
    best, answer = None, None
    goal = sum(min(0, costs[j]) for j in bits)
    obj = sum(costs[j] for j in bits if x[j])
    eligible = {j for j in bits if c[j] * (1 - 2 * x[j]) < 0}
    step = 0
    while monotonic() < end:
        step += 1
        if bad:
            conflict = rng.choice(tuple(bad))
            pool = choices[conflict]
        else:
            if best is None or obj < best:
                best, answer = obj, x.copy()
            if obj == goal or not eligible:
                break
            pool = list(eligible)
        if len(pool) > 64:
            pool = rng.sample(pool, 64)
        pick, least = None, float('inf')
        for j in pool:
            sign = 1 - 2 * x[j]
            if bad:
                a = rows[conflict][1][j] * sign
                if (a > 0) != (value[conflict] < low[conflict]):
                    continue
            score = 0.35 * sign * c[j] + rng.random() * 0.05
            if tabu[j] > step:
                score += 1e5
            for i, a in cols[j]:
                v = value[i]
                u = v + a * sign
                score += weight[i] * (
                    max(low[i] - u, u - high[i], 0) - max(low[i] - v, v - high[i], 0)
                )
            if score < least:
                pick, least = j, score
        if pick is None:
            continue
        if bad and least >= 0:
            weight[conflict] = min(1e3, weight[conflict] * 1.05)
        sign = 1 - 2 * x[pick]
        x[pick] ^= 1
        obj += costs[pick] * sign
        tabu[pick] = step + rng.randint(3, 8)
        if c[pick] * sign > 0:
            eligible.add(pick)
        else:
            eligible.discard(pick)
        for i, a in cols[pick]:
            value[i] += a * sign
            if low[i] <= value[i] <= high[i]:
                bad.discard(i)
            else:
                bad.add(i)
    return answer


def improve(p, point, end):
    """Return a strict, exactly verified improvement, or an initial feasible point."""
    if monotonic() >= end:
        return
    # Leave time for recovering the private columns and replaying the rows.
    end -= 0.000002 * sum(len(row) for _, row, _ in p['rows'])
    data = _project(p, end)
    if data is None:
        return
    bits, costs, rows, recover = data
    x = [0] * len(costs)
    if point is not None:
        for j in bits:
            x[j] = int(point[j])
    if (
        rows
        and costs[bits[0]] > 0
        and all(costs[j] == costs[bits[0]] for j in bits)
        and all(
            lo == 1 and hi >= len(row) and all(a == 1 for a in row.values()) for lo, row, hi in rows
        )
    ):
        answer = _cover(x, bits, [row for _, row, _ in rows], end)
    else:
        answer = _search(x, bits, costs, rows, end)
    if answer is not None:
        if point is not None and all(answer[j] == point[j] for j in bits):
            return
        y = recover(answer)
        try:
            value = objective(p, y)
        except ValueError:
            return
        if point is None or value < p['offset'] + sum(
            c * v for c, v in zip(p['cost'], point, strict=True)
        ):
            return y
