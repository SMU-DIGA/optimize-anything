"""Untrusted matching proposals with conditional support on the opposite choices.

Each binary variable covers one position and one item. Parallel edges encode
different choices for the same pair. A side row x_j <= sum(x_k) makes j
conditional on a set of choices at a single other position. The caller checks
the full point on the original matrix. Failure never certifies infeasibility.
"""
from time import monotonic

MAX_GROUPS = 512
MAX_WIDTH = 1024
MAX_COLUMNS = 32768
MAX_RULES = 65536
MAX_SUPPORT = 800000
MAX_NODES = 8192


def _compile(p, groups, n, end):
    """Orient the two covers by unambiguous targets of implication rows."""
    sides = [set() for _ in range(n)]
    for i, row in enumerate(groups):
        if not row or len(row) > MAX_WIDTH:
            return
        for j, a in row.items():
            if a != 1 or len(sides[j]) >= 2:
                return
            sides[j].add(i)
    if any(len(s) != 2 for s in sides):
        return
    cover = {id(row) for row in groups}
    targets = set()
    rules = []
    work = 0
    for i, (lo, row, hi) in enumerate(p['rows']):
        if i % 256 == 0 and monotonic() >= end:
            return
        if id(row) in cover:
            if lo != 1 or hi != 1:
                return
            continue
        work += len(row)
        if lo is not None or hi != 0 or len(row) > 4096 or work > MAX_SUPPORT:
            return
        source = None
        for j, a in row.items():
            if a == 1 and source is None:
                source = j
            elif a != -1:
                return
        if source is None:
            return
        # A support sharing either cover row with the source cannot coexist.
        rhs = [j for j in row if sides[j].isdisjoint(sides[source])]
        if rhs:
            common = sides[rhs[0]].copy()
            for j in rhs[1:]:
                common.intersection_update(sides[j])
            if not common:
                return
            if len(common) == 1:
                targets.update(common)
        rules.append((source, rhs))

    m = len(targets)
    if (len(rules) > MAX_RULES or 2*m != len(groups)
            or any(len(s & targets) != 1 for s in sides) or monotonic() >= end):
        return
    index = {t: i for i, t in enumerate(sorted(targets))}
    domains = [0] * m
    position, item, masks = [], [], []
    columns = [[] for _ in range(m)]
    occupied = [{} for _ in groups]
    for j, s in enumerate(sides):
        pos = index[next(iter(s & targets))]
        piece = next(iter(s - targets))
        mask = 1 << len(columns[pos])
        position.append(pos)
        item.append(piece)
        masks.append(mask)
        columns[pos].append(j)
        domains[pos] |= mask
        occupied[piece][pos] = occupied[piece].get(pos, 0) | mask

    # Each domain uses local column indices. Coalesce equal supports before
    # propagation, so one intersection test can reject several sources.
    arcs = [{} for _ in range(m)]
    for i, (j, rhs) in enumerate(rules):
        if i % 512 == 0 and monotonic() >= end:
            return
        pos = position[j]
        if not rhs:
            domains[pos] &= ~masks[j]
            continue
        target = position[rhs[0]]
        support = 0
        for k in rhs:
            if position[k] != target:
                return
            support |= masks[k]
        graph = arcs[target].setdefault(pos, {})
        graph[support] = graph.get(support, 0) | masks[j]
    links = [[(i, tuple(g.items())) for i, g in a.items()] for a in arcs]
    return domains, columns, item, occupied, links


def _search(domains, columns, item, occupied, links, end, stats):
    calls = 0

    def priority(d, i, bit):
        """Prefer choices that remove the smallest fraction of other domains."""
        j = columns[i][bit.bit_length()-1]
        score = 0
        for other, implications in links[i]:
            blocked = 0
            for support, remove in implications:
                if not support & bit:
                    blocked |= remove
            score += (d[other] & blocked).bit_count() / d[other].bit_count()
        for other, mask in occupied[item[j]].items():
            if other != i:
                score += (d[other] & mask).bit_count() / d[other].bit_count()
        return score

    def dfs(d, done, queue):
        nonlocal calls
        if monotonic() >= end or calls >= MAX_NODES:
            raise TimeoutError
        calls += 1
        queued = set(queue)
        while queue:
            if monotonic() >= end:
                raise TimeoutError
            i = queue.pop()
            queued.remove(i)
            if not d[i]:
                return
            # Even if orientations remain undecided, a forced item cannot be
            # used at another position. Apply this at most once per position.
            if i not in done:
                piece = item[columns[i][(d[i] & -d[i]).bit_length()-1]]
                if not d[i] & ~occupied[piece][i]:
                    done.add(i)
                    for other, mask in occupied[piece].items():
                        if other != i and d[other] & mask:
                            d[other] &= ~mask
                            if not d[other]:
                                return
                            if other not in queued:
                                queued.add(other)
                                queue.append(other)
            for other, implications in links[i]:
                keep = d[other]
                for support, remove in implications:
                    if not support & d[i]:
                        keep &= ~remove
                if keep != d[other]:
                    if not keep:
                        return
                    d[other] = keep
                    if other not in queued:
                        queued.add(other)
                        queue.append(other)
        pivot = min((i for i, bits in enumerate(d) if bits.bit_count() > 1),
                    key=lambda i: d[i].bit_count(), default=None)
        if pivot is None:
            return [columns[i][b.bit_length()-1] for i, b in enumerate(d)]
        vals, scores = d[pivot], []
        while vals:
            if monotonic() >= end:
                raise TimeoutError
            bit = vals & -vals
            vals -= bit
            scores.append((priority(d, pivot, bit), bit))
        for _, bit in sorted(scores):
            nxt = d.copy()
            nxt[pivot] = bit
            hit = dfs(nxt, done.copy(), [pivot])
            if hit is not None:
                return hit

    try:
        return dfs(domains, set(), list(range(len(domains))))
    except TimeoutError:
        return
    finally:
        stats['nodes'] = stats.get('nodes', 0) + calls


def propose(p, groups, columns, end, stats):
    """Suggest a full binary vector or decline on unsupported or limited input."""
    n = len(p['cost'])
    if (not groups or len(groups) % 2 or len(groups) > MAX_GROUPS
            or not 0 < len(p['rows']) - len(groups) <= MAX_RULES
            or n != len(columns) or n > MAX_COLUMNS or monotonic() >= end
            or any(j != k for k, j in enumerate(columns))
            or not all(p['integer']) or any(x != 0 for x in p['lower']) or any(x != 1 for x in p['upper'])):
        return
    data = _compile(p, groups, n, end)
    if data is None:
        return
    chosen = _search(*data, end, stats)
    if chosen is not None and monotonic() < end:
        result = [0] * n
        for j in chosen:
            result[j] = 1
        return result
