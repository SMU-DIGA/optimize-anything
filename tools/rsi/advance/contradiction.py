"""Bounded infeasibility certificates for signed integer systems and spatial packing."""
from collections import defaultdict
from fractions import Fraction as F
from math import ceil, floor
from time import monotonic

from milp.verify import require


def _binary(p, j):
    return p['integer'][j] and p['lower'][j] == 0 and p['upper'][j] == 1


def _groups(p, evidence, field, limit, width):
    require(type(evidence) is dict and set(evidence) == {'kind', field}, 'Unexpected proof fields')
    groups = evidence[field]
    require(type(groups) is list and 1 <= len(groups) <= limit, 'Invalid group count')
    used, result = set(), []
    for group in groups:
        require(type(group) is list and 1 <= len(group) <= width, 'Invalid group width')
        indices = []
        for s in group:
            require(type(s) is str and 1 <= len(s) <= 4 and s.isascii() and s.isdecimal()
                    and str(int(s)) == s and int(s) < len(p['cost']) and s not in used,
                    'Invalid or repeated variable')
            used.add(s)
            indices.append(int(s))
        result.append(indices)
    return result


def _gates(p):
    """x <= M*s, y <= N*t and s+t <= 1 imply that x and y cannot both be positive."""
    gates, exclusive = defaultdict(set), set()
    for lo, row, hi in p['rows']:
        if len(row) != 2 or lo is not None:
            continue
        i, j = row
        if hi == 1 and row[i] == row[j] == 1 and _binary(p, i) and _binary(p, j):
            exclusive.add(tuple(sorted((i, j))))
        if hi == 0:
            if row[i] < 0:
                i, j = j, i
            if (row[i] > 0 > row[j] and _binary(p, j) and p['integer'][i]
                    and p['lower'][i] == 0 and p['upper'][i] is not None
                    and 0 <= p['upper'][i] <= 255):
                gates[i].add(j)
    return gates, exclusive


def _kernel(p, pairs):
    """Every nonzero signed difference must violate an equation modulo a fixed prime."""
    gates, exclusive = _gates(p)
    cols = {j for pair in pairs for j in pair}
    require(any(set(row) <= cols and ((hi is not None and hi < 0) or (lo is not None and lo > 0))
                for lo, row, hi in p['rows']), 'A zero assignment is not excluded')
    for pair in pairs:
        require(len(pair) == 2, 'Expected signed pairs')
        i, j = pair
        require(len(gates[i]) == len(gates[j]) == 1
                and tuple(sorted(gates[i] | gates[j])) in exclusive, 'Missing exclusive gates')

    # Row operations in Z/qZ are exact. We only use homogeneous equations
    # with opposite columns, so each equation involves z[k] = x[i] - x[j].
    q, n, basis, work = 65537, len(pairs), {}, 1_000_000
    for lo, row, hi in p['rows']:
        if lo != 0 or hi != 0 or not row or not set(row) <= cols:
            continue
        if any(row.get(i, 0) != -row.get(j, 0) for i, j in pairs):
            continue
        if any(v.denominator != 1 for v in row.values()):
            continue
        a = [int(row.get(i, 0)) % q for i, _ in pairs]
        for k in range(n):
            if a[k] == 0:
                continue
            if k not in basis:
                inv = pow(a[k], -1, q)
                basis[k] = [(v*inv) % q for v in a]
                break
            work -= n
            require(work >= 0, 'Modular elimination limit')
            a = [(v-a[k]*b) % q for v, b in zip(a, basis[k])]
        if len(basis) == n:
            return
    require(len(basis) >= n-1, 'Too many free differences')
    free = next(k for k in range(n) if k not in basis)
    direction = [0]*n
    direction[free] = 1
    for k in sorted(basis, reverse=True):
        direction[k] = -sum(a*b for a, b in zip(basis[k], direction)) % q

    # Every feasible z is a multiple of this vector modulo q. The original
    # boxes give a small exhaustive range for the free coordinate. For t=0
    # every difference is zero (all magnitudes < q), hence all gated
    # variables are zero, which the checked mandatory row excludes.
    limits = [(floor(p['upper'][i]), floor(p['upper'][j])) for i, j in pairs]
    pos, neg = limits[free]
    for t in range(-neg, pos+1):
        if t:
            require(any(a < t*factor % q < q-b for (a, b), factor in zip(limits, direction)),
                    'Nonzero residue survives the variable bounds')


def _geometry(p):
    """Find clauses where at least one binary switch must be zero.

    For each such switch recover a necessary coordinate separation from a
    lower-bounded row, maximizing every other term over its original box.
    """
    lo, hi = p['lower'].copy(), p['upper'].copy()
    require(all(a is not None and b is not None for a, b in zip(lo, hi)), 'Unbounded box')
    # Two-term inequalities can fix orientations and then restrict positions.
    for _ in range(2):
        for _, row, rhs in p['rows']:
            if len(row) != 2 or rhs is None:
                continue
            a, b = row
            for i, j in ((a, b), (b, a)):
                residual = rhs - min(row[j]*lo[j], row[j]*hi[j])
                limit = F(residual) / row[i]
                require(max(limit.numerator.bit_length(), limit.denominator.bit_length()) <= 384,
                        'Coordinate arithmetic limit')
                if row[i] > 0:
                    hi[i] = min(hi[i], floor(limit) if p['integer'][i] else limit)
                else:
                    lo[i] = max(lo[i], ceil(limit) if p['integer'][i] else limit)
                require(lo[i] <= hi[i], 'Empty coordinate range')

    clauses = [tuple(row) for _, row, rhs in p['rows']
               if 2 <= len(row) <= 12 and rhs == len(row)-1
               and all(a == 1 and _binary(p, j) for j, a in row.items())]
    switches = {j for clause in clauses for j in clause}
    implications = {}
    for rhs, row, _ in p['rows']:
        if rhs is None or not 3 <= len(row) <= 8:
            continue
        coords = [j for j in row if not p['integer'][j]]
        if len(coords) != 2:
            continue
        i, j = coords
        if row[i] < 0:
            i, j = j, i
        if row[i] != 1 or row[j] != -1:
            continue
        for s in switches.intersection(row):
            gap = rhs - sum(max(v*lo[k], v*hi[k]) for k, v in row.items() if k not in (s, i, j))
            if gap > 0:
                implications[s] = (i, j, gap)
    return lo, hi, [tuple(implications[s] for s in clause) for clause in clauses
                    if all(s in implications for s in clause)]


def _cells(geometry, objects):
    """Any two objects must occupy different cells in the same finite grid."""
    lo, hi, clauses = geometry
    dims = len(objects[0])
    require(all(len(o) == dims for o in objects), 'Different coordinate dimensions')
    lookup = {j: (item, axis) for item, obj in enumerate(objects) for axis, j in enumerate(obj)}
    require(len(lookup) == len(objects)*dims, 'Duplicate coordinate')
    steps, separated = {}, set()
    for clause in clauses:
        pair = None
        for i, j, d in clause:
            if i not in lookup or j not in lookup:
                break
            a, axis = lookup[i]
            b, other = lookup[j]
            key = tuple(sorted((a, b)))
            if axis != other or a == b or pair not in (None, key):
                break
            pair = key
        else:
            separated.add(pair)
            for i, _, d in clause:
                axis = lookup[i][1]
                steps[axis] = min(steps.get(axis, d), d)
    n = len(objects)
    require(len(separated) == n*(n-1)//2, 'Missing pairwise disjunction')
    count = 1
    for axis, step in steps.items():
        span = max(hi[o[axis]] for o in objects) - min(lo[o[axis]] for o in objects)
        # floor((coordinate - global_min)/step) differs on any separated axis.
        count *= 1 + span // step
    require(count < n, 'Too many cells to prove a contradiction')


def _small(p):
    def small(v):
        return v is None or max(v.numerator.bit_length(), v.denominator.bit_length()) <= 128

    return (len(p['cost']) <= 1024 and len(p['rows']) <= 1536
            and sum(len(row) for _, row, _ in p['rows']) <= 12_000
            and all(map(small, p['lower'])) and all(map(small, p['upper']))
            and all(small(lo) and small(hi) and all(map(small, row.values()))
                    for lo, row, hi in p['rows']))


def verify(p, evidence):
    """Check a contradiction against the rational input, with no optimizer or search."""
    require(_small(p) and type(evidence) is dict, 'Unsupported contradiction proof')
    if evidence.get('kind') == 'integer_kernel':
        _kernel(p, _groups(p, evidence, 'pairs', 64, 2))
    elif evidence.get('kind') == 'packing_cells':
        objects = _groups(p, evidence, 'objects', 48, 6)
        _cells(_geometry(p), objects)
    else:
        raise ValueError('Unknown contradiction proof')
    return True


def _pairs(p):
    gates, exclusive = _gates(p)
    source = defaultdict(list)
    for j, controls in gates.items():
        if len(controls) == 1:
            source[next(iter(controls))].append(j)
    return [[source[a][0], source[b][0]] for a, b in sorted(exclusive)
            if len(source[a]) == len(source[b]) == 1]


def _candidates(geometry):
    # Coordinates of the same item occur in the same pairwise clauses.
    lo, hi, clauses = geometry
    appearances = defaultdict(set)
    for k, clause in enumerate(clauses):
        for i, j, _ in clause:
            appearances[i].add(k)
            appearances[j].add(k)
    by_item, classes = defaultdict(list), defaultdict(list)
    for j, ids in appearances.items():
        by_item[tuple(sorted(ids))].append(j)
    for cols in by_item.values():
        if 1 <= len(cols) <= 6:
            cols.sort(key=lambda j: (lo[j], hi[j], j))
            classes[tuple((lo[j], hi[j]) for j in cols)].append(cols)
    return sorted(classes.values(), key=len, reverse=True)


def propose(p, end):
    if monotonic() >= end or not _small(p) or not any(p['integer']):
        return None
    try:
        if all(p['integer']):
            groups, kind, field = [_pairs(p)], 'integer_kernel', 'pairs'
        else:
            groups, kind, field = _candidates(_geometry(p)), 'packing_cells', 'objects'
        for group in groups[:4]:
            if monotonic() >= end:
                break
            if len(group) < 2:
                continue
            proof = {'kind': kind, field: [list(map(str, record)) for record in group]}
            try:
                if verify(p, proof) and monotonic() < end:
                    return proof
            except ValueError:
                continue
    except ValueError:
        return None
    return None
