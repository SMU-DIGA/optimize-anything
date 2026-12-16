"""Short odd circuits and zero-half cuts expressed as ordinary MIR witnesses."""
from collections import defaultdict, deque
from time import monotonic


def _cycles(edges, end):
    # Find short paths from v to the other copy of v in the bipartite
    # double cover. Do not reuse a row in the exported sum.
    for start in edges:
        seen = {(start, 0)}
        pending = deque([(start, ())])
        while pending:
            if monotonic() >= end:
                return
            v, path = pending.popleft()
            parity = (len(path)+1) % 2
            for w, i in edges[v]:
                if (w, parity) in seen or i in path:
                    continue
                if w == start:
                    yield tuple(sorted(path+(i,)))
                    pending.clear()
                    break
                if len(path) < 6:
                    seen.add((w, parity))
                    pending.append((w, path+(i,)))


def _dependencies(rows, end):
    # GF(2) elimination with row provenance. XOR cancels duplicate rows.
    # The eventual arithmetic sum uses each surviving row exactly once.
    pivots = {}
    for _, bits, side, i in rows:
        if monotonic() >= end:
            return
        ids = {i}
        while bits:
            j = bits.bit_length()-1
            if j not in pivots:
                pivots[j] = bits, side, ids
                break
            vector, rhs, sources = pivots[j]
            bits ^= vector
            side ^= rhs
            ids ^= sources
            if len(ids) > 24:
                break
        else:
            if side and 0 < len(ids) <= 8:
                yield tuple(sorted(ids))


def separate(basis, x, end, general):
    edges, rows = defaultdict(list), []
    p = basis.p
    for i, (lo, a, hi) in enumerate(p['rows'], 1):
        if monotonic() >= end:
            return
        if (len(a) > (96 if general else 2) or
                any(not p['integer'][j] or v.denominator != 1 for j,v in a.items())):
            continue
        value = sum(float(v)*x[j] for j,v in a.items())
        sides = [(s*(value-float(b)), s*i, int(b)%2) for s,b in ((1,lo),(-1,hi))
                 if b is not None and b.denominator == 1]
        if not sides:
            continue
        slack, source, odd = min(sides)
        if slack >= 1-1e-7:
            continue
        bits = sum(1 << j for j,v in a.items() if v.numerator%2)
        if odd and len(a) == 2 and bits.bit_count() == 2:
            u,v = a
            edges[u].append((v, source))
            edges[v].append((u, source))
        if general:
            rows.append((slack, bits, odd, source))
    seen = set()
    for origin, groups in [('cycles', _cycles(edges, end)),
                           ('parity', _dependencies(sorted(rows), end))]:
        for ids in groups:
            if monotonic() >= end or len(seen) >= 128:
                return
            if ids in seen:
                continue
            seen.add(ids)
            spec = [list(map(str,ids)), [], [], [], '2']
            lo, a, _ = basis.derive(spec)
            violation = float(lo)-sum(float(v)*x[j] for j,v in a.items())
            if violation > 1e-7:
                yield origin, violation/max(1,len(a)), spec
