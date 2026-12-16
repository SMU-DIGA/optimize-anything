"""Cardinality bounds for binary packings via short binary labels."""
from fractions import Fraction
from math import comb
from time import monotonic

from milp.verify import objective, require


def _packing(p):
    n = len(p['cost'])
    return (2 <= n <= 2048 and all(p['integer'])
            and all(lo == 0 for lo in p['lower']) and all(hi == 1 for hi in p['upper'])
            and p['cost'][0] < 0 and all(c == p['cost'][0] for c in p['cost']))


def _conflicts(p, end=None):
    """A retained row forbids every pair in its support, since all other terms are nonnegative."""
    masks = [1 << j for j in range(len(p['cost']))]
    for _, row, hi in p['rows']:
        if end is not None and monotonic() >= end:
            return None
        if hi is None or hi < 0 or len(row) < 2:
            continue
        half = Fraction(hi, 2)
        if all(a > half for a in row.values()):
            support = sum(1 << j for j in row)
            for j in row:
                masks[j] |= support
    return masks


def _decode(evidence, n):
    require(type(evidence) is dict and set(evidence) == {'kind', 'words'}
            and evidence['kind'] == 'binary_distance', 'Invalid distance evidence')
    words = evidence['words']
    require(type(words) is list and len(words) == n and type(words[0]) is str,
            'One binary label per column required')
    width = len(words[0])
    require(1 <= width <= 32 and all(type(s) is str and len(s) == width and set(s) <= {'0', '1'}
                                    for s in words), 'Invalid binary label')
    labels = [int(s, 2) for s in words]
    require(len(set(labels)) == n, 'Repeated binary label')
    return width, labels


def _limit(width, labels, forbidden, end=None):
    """Measure separation for every pair not excluded by a checked packing row."""
    d = width
    for j, word in enumerate(labels):
        if end is not None and monotonic() >= end:
            return None
        others = ((1 << j) - 1) & ~forbidden[j]
        while others:
            bit = others & -others
            dist = (word ^ labels[bit.bit_length()-1]).bit_count()
            if dist < d:
                d = dist
                require(2*d > width, 'Compatible words are too close for the Plotkin bound')
            others ^= bit
    # For M selected labels the sum of unordered pair distances is at least
    # d*M*(M-1)/2. Each coordinate contributes t*(M-t) <= M^2/4.
    return min(len(labels), (2*d) // (2*d - width))


def verify(p, evidence):
    """Replay without relying on the proposed coordinates having any geometric origin."""
    require(_packing(p), 'Expected a uniform negative cost on binary columns')
    width, labels = _decode(evidence, len(p['cost']))
    cardinality = _limit(width, labels, _conflicts(p))
    return Fraction(p['offset']) + cardinality*p['cost'][0]


def _coordinates(masks, width, end):
    """Recognize the even-weight cube from common conflict-neighborhood sizes.

    With the first column at the origin, its closest neighbors are coordinate
    pairs. Two of these pairs are close exactly when they share a coordinate.
    An adjacent pair has one star and one extra triangle edge in its common
    closed neighborhood. Keeping the star recovers one bit position.
    """
    origin = masks[0]
    scores = [(origin & m).bit_count() for m in masks]
    nearest = max(scores[1:])
    pairs = [i for i in range(1, len(masks)) if scores[i] == nearest]
    if len(pairs) != comb(width, 2):
        return None
    adj = {i: {j for j in pairs if i == j or (masks[i] & masks[j]).bit_count() == nearest}
           for i in pairs}
    if any(len(row) != 2*width-3 for row in adj.values()):
        return None
    stars = set()
    for i in pairs:
        for j in adj[i]:
            if i >= j:
                continue
            group = adj[i] & adj[j]
            star = tuple(sorted(k for k in group if len(adj[k] & group) >= width-1))
            if len(star) != width-1:
                return None
            stars.add(star)
    if len(stars) != width:
        return None
    codes = dict.fromkeys(pairs, 0)
    for bit, star in enumerate(sorted(stars)):
        for j in star:
            codes[j] |= 1 << bit
    if any(code.bit_count() != 2 for code in codes.values()):
        return None

    # A pair is closer to a word than the origin is iff both its bits are set.
    words = []
    for m, score in zip(masks, scores):
        if monotonic() >= end:
            return None
        word = 0
        for j, code in codes.items():
            if (m & masks[j]).bit_count() > score:
                word |= code
        words.append(word)
    return words if len(set(words)) == len(words) else None


def propose(p, end):
    """Try the natural column order, then reconstruct a permuted distance graph."""
    n = len(p['cost'])
    if monotonic() >= end or not _packing(p) or n < 16 or n & (n-1):
        return None
    masks = _conflicts(p, end)
    if masks is None or len({m.bit_count() for m in masks}) != 1:
        return None
    width = n.bit_length()
    for reconstruct in (False, True):
        words = (_coordinates(masks, width, end) if reconstruct else
                 [2*j + (j.bit_count() & 1) for j in range(n)])
        if words is None or monotonic() >= end:
            return None
        try:
            if _limit(width, words, masks, end) is not None and monotonic() < end:
                return dict(kind='binary_distance', words=[format(x, f'0{width}b') for x in words])
        except ValueError:
            continue
    return None


def point(p, evidence, end):
    """Try the Paley construction at prime lengths congruent to 3 modulo 4.

    Take a block comprising zero and all quadratic nonresidues. Its cyclic
    shifts together with the zero word give equidistant words. Check all constraints,
    including those ignored while computing conflicts.
    """
    if monotonic() >= end or not _packing(p):
        return None
    try:
        q, words = _decode(evidence, len(p['cost']))
    except ValueError:
        return None
    if q % 4 != 3 or any(q % a == 0 for a in range(2, q)):
        return None
    indices = {word: j for j, word in enumerate(words)}
    residues = {a*a % q for a in range(1, q)}
    support = set(range(q)) - residues
    orbit = [0] + [sum(1 << ((i + shift) % q) for i in support) for shift in range(q)]
    for offset in sorted(indices)[:8]:
        if monotonic() >= end:
            break
        selected = [offset ^ x for x in orbit]
        if not all(word in indices for word in selected):
            continue
        x = [0]*len(words)
        for word in selected:
            x[indices[word]] = 1
        try:
            objective(p, x)
        except ValueError:
            continue
        if monotonic() < end:
            return x
    return None
