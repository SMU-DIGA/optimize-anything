"""A bounded primal search for two classes of binary residual MILPs.

The search may cross infeasible states. Only a strict improvement in the
original objective is returned for independent rational verification.
"""
from fractions import Fraction
from time import monotonic


def _structure(p):
    """Recognize Az + s = b, or Az + s⁺ − s⁻ = b with a common epigraph."""
    c, u = p['cost'], p['upper']
    bits = [j for j, integer in enumerate(p['integer']) if integer]
    free = {j for j, integer in enumerate(p['integer']) if not integer and u[j] != 0}
    eq = [(a, b) for k, a, b in p['rows'] if k == 'E']
    other = [row for row in p['rows'] if row[0] != 'E']
    if not (24 <= len(bits) <= 128 and 1 <= len(eq) <= 32
            and all(u[j] == 1 and not c[j] for j in bits)
            and all(u[j] is None for j in free)):
        return None

    pairs = []
    for a, b in eq:
        if any(v < 0 or v.denominator != 1 for v in (b, *(a[j] for j in bits))):
            return None
        plus = [j for j in free if a[j] == 1]
        minus = [j for j in free if a[j] == -1]
        if (len(plus) != 1 or len(minus) != bool(other)
                or any(a[j] not in (-1, 0, 1) for j in free)):
            return None
        pairs.append(plus + minus)
    slacks = {j for pair in pairs for j in pair}
    if len(slacks) != sum(map(len, pairs)):
        return None
    cap = None
    if other:
        if len(free - slacks) != 1 or any(c[j] for j in slacks):
            return None
        cap, = free - slacks
        if c[cap] <= 0:
            return None
        required = set(slacks)
        for k, a, b in other:
            active = [j for j in slacks if a[j]]
            if (k != 'G' or b or a[cap] != 1 or any(a[j] for j in bits)
                    or len(active) != 1 or a[active[0]] != -1):
                return None
            required.discard(active[0])
        if required:
            return None
    elif free != slacks or any(c[j] != 1 for j in slacks):
        return None
    vectors = [[int(a[j]) for a, _ in eq] for j in bits]
    return bits, vectors, [int(b) for _, b in eq], pairs, cap


def _search(vectors, rhs, minimax, best, deadline):
    import numpy as np

    n, m = len(vectors), len(rhs)
    peak = max(map(max, vectors))
    # For one-sided residuals move the centre slightly inside the feasible
    # orthant. The true sum/max objective below remains unshifted.
    shift = 0 if minimax else (peak + 16) // 32
    radius = max(max(rhs), n * peak) + shift
    # Bound each single-flip score plus its pair interaction by 2^27, so
    # even two tabu penalties and a cross term fit in signed int32.
    if not peak or m * peak * (2 * radius + 3 * peak) >= 2**27:
        return None

    starts = 24
    steps = min(5120, 450_000_000 // (starts * n * n))
    rng = np.random.default_rng(42)
    x = rng.integers(0, 2, (starts, n)).astype(np.int32)
    x[0] = 0
    idx, diag = np.arange(starts), np.arange(n)
    a = np.array(vectors, dtype=np.int32)
    residual = np.array(rhs, dtype=np.int32) - x @ a
    tabu = np.zeros_like(x)
    gram = a @ a.T
    sign = 2 * x - 1
    cross = 2 * sign[:, :, None] * sign[:, None, :] * gram
    winner = None
    for k in range(steps + 1):
        if minimax:
            value = abs(residual).max(1)
        else:
            value = np.where((residual >= 0).all(1), residual.sum(1), 2**60)
        t = value.argmin()
        if value[t] < best:
            best, winner = int(value[t]), x[t].tolist()
            if not best:
                break
        if k == steps or (k % 32 == 0 and monotonic() >= deadline):
            break

        # Flipping i adds sign_i * a_i to the residual. For a pair, the
        # squared-distance change is the sum of the two individual changes
        # plus 2 sign_i sign_j <a_i,a_j>. The diagonal means a single flip.
        single = 2 * ((residual - shift) @ a.T) * sign + gram.diagonal()
        single[tabu > k] = 2**28
        score = cross + single[:, :, None]
        score += single[:, None, :]
        score[:, diag, diag] = single
        i, j = divmod(score.reshape(starts, -1).argmin(1), n)
        until = k + rng.integers(4, 12, starts)
        different = i != j
        for rows, moves in ((idx, i), (idx[different], j[different])):
            residual[rows] += sign[rows, moves, None] * a[moves]
            x[rows, moves] ^= 1
            sign[rows, moves] *= -1
            cross[rows, moves, :] *= -1
            cross[rows, :, moves] *= -1
            tabu[rows, moves] = until[rows]
    return winner


def propose(p, incumbent, deadline):
    """Return a better feasible point or None. No bound follows from failure."""
    if monotonic() >= deadline or (data := _structure(p)) is None:
        return None
    bits, vectors, rhs, pairs, cap = data
    value = sum(c * Fraction(v) for c, v in zip(p['cost'], incumbent, strict=True))
    if cap is not None:
        value /= p['cost'][cap]
    if value <= 0:
        return None
    z = _search(vectors, rhs, cap is not None, value, deadline)
    if z is None:
        return None
    x = [0] * len(incumbent)
    for j, choice in zip(bits, z, strict=True):
        x[j] = choice
    for i, pair in enumerate(pairs):
        r = rhs[i] - sum(row[i] for row, chosen in zip(vectors, z, strict=True) if chosen)
        x[pair[0]] = max(r, 0)
        if cap is not None:
            x[pair[1]] = max(-r, 0)
            x[cap] = max(x[cap], abs(r))
    return list(map(str, x))
