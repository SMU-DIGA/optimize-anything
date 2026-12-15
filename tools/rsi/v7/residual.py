"""Search nonnegative binary sums with one-sided or minimax deviation costs."""
from itertools import combinations_with_replacement


def _halves(vectors, start, size, m):
    sums = {(0,)*m: 0}
    for j in range(start, start+size):
        sums.update({tuple(x+y for x,y in zip(s, vectors[j])): mask | (1<<j)
                     for s, mask in sums.items()})
    return sums


def _exact(vectors, rhs):
    """Search costs 0, 1 and 2 in order. The checker independently excludes better costs."""
    n, m = len(vectors), len(rhs)
    a = _halves(vectors, 0, n//2, m)
    b = _halves(vectors, n//2, n-n//2, m)
    for cost in range(3):
        for indices in combinations_with_replacement(range(m), cost):
            target = [v-indices.count(i) for i,v in enumerate(rhs)]
            for x, mask in a.items():
                other = b.get(tuple(v-t for v,t in zip(target, x)))
                if other is not None:
                    return [((mask | other) >> j) & 1 for j in range(n)]
    return None


def _tabu(vectors, rhs, minimax):
    """A bit flip adjusts all residuals. Use several starts and penalize excess."""
    import numpy as np
    n, m = len(vectors), len(rhs)
    size = min(48, max(1, 40000//(n*m)))
    rng = np.random.default_rng(125)
    a, b = np.asarray(vectors), np.asarray(rhs)
    x = rng.integers(0, 2, (size, n))
    x[0] = 0
    tabu = np.zeros_like(x)
    ii = np.arange(size)
    value, best = np.inf, None
    for k in range(384):
        r = b - x @ a
        score = abs(r).max(1) if minimax else np.where((r >= 0).all(1), r.sum(1), np.inf)
        j = score.argmin()
        if score[j] < value:
            value, best = score[j], x[j].tolist()
            if not value:
                break
        trials = r[:,None,:] + (2*x - 1)[:,:,None] * a
        if minimax:
            penalty = np.sum(trials.astype(float)**4, axis=2)
        else:
            penalty = (trials.sum(2) + rng.uniform(3, 30, (size,1)) *
                       np.maximum(-trials, 0).sum(2))
        penalty[tabu > k] = np.inf
        move = penalty.argmin(1)
        tabu[ii,move] = k + rng.integers(2, max(4,n//4), size)
        x[ii,move] ^= 1
    return best


def propose(problem):
    """Recognize A z + s = b and A z + s⁺ − s⁻ = b with an epigraph."""
    u, c = problem['upper'], problem['cost']
    bits = [j for j,i in enumerate(problem['integer']) if i]
    cont = {j for j,i in enumerate(problem['integer']) if not i and u[j] != 0}
    eq = [(a,b) for k,a,b in problem['rows'] if k == 'E']
    other = [row for row in problem['rows'] if row[0] != 'E']
    m, n = len(eq), len(bits)
    if not (1 <= m <= 32 and 1 <= n <= 128 and cont and
            all(c[j] == 0 and u[j] == 1 for j in bits) and all(u[j] is None for j in cont)):
        return None
    pairs = []
    for a,b in eq:
        if not all(v.denominator == 1 and 0 <= v <= 10**7 for v in (b, *(a[j] for j in bits))):
            return None
        plus = [j for j in cont if a[j]==1]
        minus = [j for j in cont if a[j]==-1]
        if len(plus) != 1 or len(minus) != bool(other) or any(a[j] not in (-1,0,1) for j in cont):
            return None
        pairs.append(plus+minus)
    active = {j for pair in pairs for j in pair}
    if len(active) != m*(1+bool(other)):
        return None
    if other:
        if len(cont-active) != 1 or any(c[j] for j in active):
            return None
        cap, = cont-active
        if c[cap] <= 0 or any(k != 'G' or b or a[cap]!=1 or any(a[j] for j in bits)
                              or any(a[j] not in (0,-1) for j in active)
                              or sum(a[j] for j in active)!=-1 for k,a,b in other):
            return None
    elif cont != active or any(c[j]!=1 for j in active):
        return None
    vectors = [tuple(int(a[j]) for a,_ in eq) for j in bits]
    rhs = [int(b) for _,b in eq]
    exact = not other and n <= 32 and m <= 8 and len(cont)+n == len(u)
    z = _exact(vectors, rhs) if exact else None
    proved = z is not None
    if z is None:
        z = _tabu(vectors, rhs, bool(other))
    if z is None:
        return None
    x = [0]*len(u)
    for j,v in zip(bits, z):
        x[j] = v
    for (a,b),pair in zip(eq, pairs):
        r = int(b-sum(a[j]*x[j] for j in bits))
        if other:
            x[pair[0]], x[pair[1]] = max(r,0), max(-r,0)
            x[cap] = max(x[cap], abs(r))
        else:
            x[pair[0]] = r
    return list(map(str, x)), proved
