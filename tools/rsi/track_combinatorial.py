"""Offline, experimental combinatorial methods on the repository's native JSON.

The candidate supplies just a witness and, where applicable, dual potentials.
The verifier never uses an objective, a bound, or a stopping code from the
candidate. No product solver, checker or input limit is changed.
"""
from fractions import Fraction
from functools import lru_cache
import gzip
from hashlib import sha256
from itertools import permutations
from math import gcd, lcm
from pathlib import Path
from random import Random
import re


EXACT_CITIES = 14
MAX_CITIES = 96
MAX_ASSIGN = 128
MAX_ITEMS = 512
MAX_CAPACITY = 50_000
MAX_UPDATES = 1_000_000
TSP_STARTS = 6
TSP_PASSES = 24


def _require(ok, text):
    if not ok:
        raise ValueError(text)


def _number(raw, limit=160):
    _require(type(raw) is str and len(raw) <= limit, 'Expected a short rational string')
    text = raw.strip()
    _require(re.fullmatch(r'[+-]?(?:[0-9]+(?:\s*/\s*[+-]?[0-9]+)?|[0-9]*\.[0-9]+)', text),
             'Bad rational')
    if '/' not in text:
        return Fraction(text)
    a, b = map(int, text.split('/'))
    _require(b != 0, 'Zero denominator')
    return Fraction(a, b)


def _fields(obj, *fields):
    _require(type(obj) is dict and obj.keys() == set(fields), 'Unexpected fields')


def _labels(names, limit, minimum=1):
    _require(type(names) is list and minimum <= len(names) <= limit, 'Unsupported size')
    _require(all(type(s) is str and 1 <= len(s.encode()) <= 48 for s in names), 'Invalid label')


def _parse(problem):
    _fields(problem, 'kind', 'model')
    m = problem['model']
    _require(problem['kind'] == 'combinatorial' and type(m) is dict
             and type(m.get('name')) is str and len(m['name'].encode()) <= 200, 'Bad model')
    kind = m.get('type')
    if kind == 'knapsack':
        _fields(m, 'name', 'type', 'capacity', 'items')
        _require(type(m['items']) is list and 1 <= len(m['items']) <= MAX_ITEMS, 'Unsupported item count')
        for item in m['items']:
            _fields(item, 'name', 'value', 'weight')
        names = [item['name'] for item in m['items']]
        _labels(names, MAX_ITEMS)
        _require(len(set(names)) == len(names) and all(n.strip() for n in names), 'Bad item names')
        capacity = _number(m['capacity'])
        weights = [_number(item['weight']) for item in m['items']]
        values = [_number(item['value']) for item in m['items']]
        _require(capacity >= 0 and min(weights) >= 0, 'Negative capacity or weight')
        return kind, (weights, values, capacity)
    if kind == 'assignment':
        _fields(m, 'name', 'type', 'workers', 'jobs', 'costs')
        _labels(m['workers'], MAX_ASSIGN)
        _labels(m['jobs'], MAX_ASSIGN)
        n, k, matrix = len(m['workers']), len(m['jobs']), m['costs']
    elif kind == 'traveling_salesperson':
        _fields(m, 'name', 'type', 'cities', 'distances')
        _labels(m['cities'], MAX_CITIES, 2)
        n = k = len(m['cities'])
        matrix = m['distances']
    else:
        raise ValueError('Unsupported model')
    _require(type(matrix) is list and len(matrix) == n and
             all(type(row) is list and len(row) == k for row in matrix), 'Bad matrix')
    return kind, [list(map(_number, row)) for row in matrix]


def _scale(numbers):
    # Avoid constructing enormous common denominators even on small inputs.
    factor = 1
    for number in numbers:
        factor = lcm(factor, number.denominator)
        _require(factor.bit_length() <= 384, 'Denominator budget exceeded')
    return factor


def _costs(matrix):
    factor = _scale(x for row in matrix for x in row)
    return [[int(x * factor) for x in row] for row in matrix], factor


def _resources(weights, capacity):
    # Weights live on an integer lattice. Rounding only the capacity down to
    # that lattice preserves all subsets, including zero-weight items.
    factor = _scale(weights)
    units = [int(w * factor) for w in weights]
    step = gcd(*units) or 1
    units = [w // step for w in units]
    capacity = min(sum(units), capacity * factor // step)
    _require(capacity <= MAX_CAPACITY and (capacity + 1) * len(units) <= MAX_UPDATES,
             'Knapsack DP budget exceeded')
    return units, capacity


def _knapsack(weights, values, capacity):
    units, limit = _resources(weights, capacity)
    scale = _scale(values)
    dp = [(0, 0)] * (limit + 1)
    for i, (weight, value) in enumerate(zip(units, values)):
        value = int(value * scale)
        for cap in range(limit, weight - 1, -1):
            old, mask = dp[cap - weight]
            if old + value > dp[cap][0]:
                dp[cap] = (old + value, mask | (1 << i))
    mask = dp[limit][1]
    return {'selected': [i for i in range(len(values)) if mask & (1 << i)]}


def _frontier(weights, values, capacity):
    """Independent upper bound by dominance pruning exact (weight,value) pairs."""
    _resources(weights, capacity)  # Resource guard only. Keep original units here.
    frontier = {0: 0}
    for w, v in reversed(list(zip(weights, values))):
        if w.denominator == 1:
            w = w.numerator
        if v.denominator == 1:
            v = v.numerator
        possibilities = frontier.copy()
        for weight, value in frontier.items():
            new = weight + w
            if new <= capacity and (new not in possibilities or value + v > possibilities[new]):
                possibilities[new] = value + v
        frontier = {}
        best = None
        for weight, value in sorted(possibilities.items()):
            if best is None or value > best:
                frontier[weight] = best = value
    return best


def _hungarian(cost, forbid_self=False):
    """Rectangular shortest augmenting paths, with one dummy column."""
    n, m = len(cost), len(cost[0])
    u, v = [0] * (n + 1), [0] * (m + 1)
    owner, parent = [0] * (m + 1), [0] * (m + 1)
    for start in range(1, n + 1):
        owner[0] = start
        used, slack = set(), [None] * (m + 1)
        j = 0
        while owner[j]:
            used.add(j)
            i = owner[j]
            step = None
            for k in range(1, m + 1):
                if k in used:
                    continue
                if not forbid_self or i != k:
                    reduced = cost[i-1][k-1] - u[i] - v[k]
                    if slack[k] is None or reduced < slack[k]:
                        slack[k], parent[k] = reduced, j
                if slack[k] is not None and (step is None or slack[k] < step):
                    step, next_col = slack[k], k
            _require(step is not None, 'No augmenting path')
            for k in range(m + 1):
                if k in used:
                    u[owner[k]] += step
                    v[k] -= step
                elif slack[k] is not None:
                    slack[k] -= step
            j = next_col
        while j:
            owner[j] = owner[parent[j]]
            j = parent[j]
    jobs = [None] * n
    for j, i in enumerate(owner[1:]):
        if i:
            jobs[i-1] = j
    return jobs, u[1:], v[1:]


def _dual(matrix, evidence, forbid_self):
    # Rows are equalities. Column capacities require nonpositive potentials.
    # For a tour, all column sums equal 1, so the same inequality suffices.
    n, k = len(matrix), len(matrix[0])
    for field, size in (('row_dual', n), ('col_dual', k)):
        _require(type(evidence[field]) is list and len(evidence[field]) == size, 'Bad dual size')
    # Potentials can have a longer common denominator than input numbers.
    u = [_number(x, 512) for x in evidence['row_dual']]
    v = [_number(x, 512) for x in evidence['col_dual']]
    _require(max(v) <= 0 and all(u[i] + v[j] <= cost for i, row in enumerate(matrix)
                                 for j, cost in enumerate(row) if not forbid_self or i != j),
             'Infeasible dual')
    return sum(u) + sum(v)


def _held_karp(cost):
    """Paths from city zero. Retain the preceding city for reconstruction."""
    n = len(cost)
    full = (1 << (n - 1)) - 1
    paths = {}
    for group in range(1, full + 1):
        nodes = [i for i in range(1, n) if group & (1 << (i-1))]
        for end in nodes:
            prev = group ^ (1 << (end-1))
            paths[group, end] = min(((paths[prev, i][0] + cost[i][end], i)
                                     for i in nodes if i != end), default=(cost[0][end], 0))
    end = min(range(1, n), key=lambda i: paths[full, i][0] + cost[i][0])
    path = []
    while end:
        path.append(end)
        prev = paths[full, end][1]
        full ^= 1 << (end-1)
        end = prev
    return [0, *reversed(path)]


def _length(matrix, tour):
    return sum(matrix[tour[i-1]][j] for i, j in enumerate(tour))


def _tour_minimum(matrix):
    """Exhaust small tours. Otherwise recurse on suffixes ending at city 0."""
    cost, scale = _costs(matrix)
    n = len(cost)
    if n <= 8:
        return min(_length(matrix, (0, *order)) for order in permutations(range(1, n)))

    @lru_cache(maxsize=None)
    def suffix(start, remaining):
        if not remaining:
            return cost[start][0]
        return min(cost[start][j] + suffix(j, remaining[:k] + remaining[k+1:])
                   for k, j in enumerate(remaining))

    try:
        return Fraction(suffix(0, tuple(range(1, n))), scale)
    finally:
        suffix.cache_clear()


def _local_tour(cost):
    """Nearest-neighbor starts and strict best-improvement directed 2-opt."""
    n = len(cost)
    candidates = []
    for origin in range(TSP_STARTS):
        route = [origin]
        unused = set(range(n)) - {origin}
        while unused:
            j = min(unused, key=lambda j: (cost[route[-1]][j], j))
            route.append(j)
            unused.remove(j)
        for _ in range(TSP_PASSES):
            # A reversal flips all internal arcs as well as the two boundary
            # arcs. Prefix sums give O(1) deltas even on asymmetric matrices.
            reverse = [0]
            for i, j in zip(route, route[1:]):
                reverse.append(reverse[-1] + cost[j][i] - cost[i][j])
            best = 0
            for i in range(1, n-1):
                a, b = route[i-1], route[i]
                for j in range(i+1, n):
                    c, d = route[j], route[(j+1) % n]
                    change = cost[a][c] + cost[b][d] - cost[a][b] - cost[c][d]
                    change += reverse[j] - reverse[i]
                    if change < best:
                        best, move = change, (i, j)
            if not best:
                break
            i, j = move
            route[i:j+1] = reversed(route[i:j+1])
        at = route.index(0)
        candidates.append(route[at:] + route[:at])
    return min(candidates, key=lambda route: _length(cost, route))


def algorithm(model):
    kind, data = _parse(model)
    if kind == 'knapsack':
        return 'Capacity DP'
    if kind == 'assignment':
        return 'Hungarian'
    return 'Held–Karp' if len(data) <= EXACT_CITIES else 'Directed 2-opt + assignment bound'


def solve(model):
    kind, data = _parse(model)
    if kind == 'knapsack':
        return _knapsack(*data)
    cost, scale = _costs(data)
    tsp = kind == 'traveling_salesperson'
    if tsp and len(cost) <= EXACT_CITIES:
        return {'tour': _held_karp(cost)}
    if len(cost) > len(cost[0]):
        return None
    jobs, u, v = _hungarian(cost, forbid_self=tsp)
    evidence = {'tour': _local_tour(cost)} if tsp else {'jobs': jobs}
    evidence.update(row_dual=[str(Fraction(x, scale)) for x in u],
                    col_dual=[str(Fraction(x, scale)) for x in v])
    return evidence


def _indices(items, count, size=None):
    _require(type(items) is list and len(items) <= count and (size is None or len(items) == size)
             and all(type(i) is int and 0 <= i < count for i in items)
             and len(set(items)) == len(items), 'Invalid or repeated index')


def verify(model, evidence):
    """Recompute feasibility, objective and a certified bound using the input."""
    kind, data = _parse(model)
    if kind == 'knapsack':
        _fields(evidence, 'selected')
        weights, values, capacity = data
        selected = evidence['selected']
        _indices(selected, len(weights))
        _require(sum(weights[i] for i in selected) <= capacity, 'Over capacity')
        objective = sum(values[i] for i in selected)
        bound = _frontier(*data)
    elif kind == 'assignment':
        _fields(evidence, 'jobs', 'row_dual', 'col_dual')
        jobs = evidence['jobs']
        _indices(jobs, len(data[0]), len(data))
        objective = sum(data[i][j] for i, j in enumerate(jobs))
        bound = _dual(data, evidence, False)
    else:
        exact = len(data) <= EXACT_CITIES
        if exact:
            _fields(evidence, 'tour')
        else:
            _fields(evidence, 'tour', 'row_dual', 'col_dual')
        _indices(evidence['tour'], len(data), len(data))
        objective = _length(data, evidence['tour'])
        bound = _tour_minimum(data) if exact else _dual(data, evidence, True)
        if not exact:
            _require(bound <= objective, 'Invalid tour bound')
            return dict(objective=str(objective), bound=str(bound))
    _require(objective == bound, 'Failed to certify optimality')
    return dict(objective=str(objective), bound=str(bound))


# Numeric inputs from Google OR-Tools v9.12 teaching examples (Google LLC,
# Apache 2.0, https://www.apache.org/licenses/LICENSE-2.0). No solver code is
# imported. SHA-256 identifies each original source file, before conversion.
_OR = 'https://raw.githubusercontent.com/google/or-tools/v9.12/ortools/'
# https://developers.google.com/optimization/pack/knapsack
# https://developers.google.com/optimization/assignment/assignment_example
_EXAMPLE_REFERENCES = {'knapsack': '7534', 'assignment': '265'}
PUBLIC = {
    'knapsack': (_OR + 'algorithms/samples/knapsack.py',
                 'a63dedd3e04d9240261b30ea41011a4f690af5443fb178408bce067b56e4731c'),
    'assignment': (_OR + 'linear_solver/samples/assignment_mip.py',
                   '3d69603e3552bf54c69a029cf216f1f64979391edd269e1ca7ed49f3bf2bc76c'),
    'tsp': (_OR + 'constraint_solver/samples/tsp.py',
            '69348406a2443202053862e85eabf975e886832fb12f4ec10f051f1405a2cc55'),
}


def _items(weights, values, capacity):
    return dict(type='knapsack', capacity=str(capacity),
                items=[dict(name=f'i{i}', weight=str(w), value=str(v))
                       for i, (w, v) in enumerate(zip(weights, values, strict=True))])


def _matrix(rows, tsp):
    costs = [list(map(str, row)) for row in rows]
    if tsp:
        return dict(type='traveling_salesperson', cities=[f'c{i}' for i in range(len(costs))],
                    distances=costs)
    return dict(type='assignment', workers=[f'w{i}' for i in range(len(costs))],
                jobs=[f'j{i}' for i in range(len(costs[0]))], costs=costs)


def _examples():
    # OR-Tools covers each task exactly once. Here a row must be matched
    # exactly once, so transpose the published worker-by-task matrix.
    costs = [[90, 80, 75, 70], [35, 85, 55, 65], [125, 95, 90, 95],
             [45, 110, 95, 115], [50, 100, 90, 100]]
    blocks = [(4, 4), (2, 0), (8, 0), (0, 1), (1, 1), (5, 2), (7, 2),
              (3, 3), (6, 3), (5, 5), (8, 5), (1, 6), (2, 6), (3, 7),
              (6, 7), (0, 8), (7, 8)]
    distances = [[114 * abs(x-a) + 80 * abs(y-b) for a, b in blocks] for x, y in blocks]
    weights = [7, 0, 30, 22, 80, 94, 11, 81, 70, 64, 59, 18, 0, 36, 3, 8, 15, 42,
               9, 0, 42, 47, 52, 32, 26, 48, 55, 6, 29, 84, 2, 4, 18, 56, 7, 29,
               93, 44, 71, 3, 86, 66, 31, 65, 0, 79, 20, 65, 52, 13]
    values = [360, 83, 59, 130, 431, 67, 230, 52, 93, 125, 670, 892, 600, 38, 48,
              147, 78, 256, 63, 17, 120, 164, 432, 35, 92, 110, 22, 42, 50, 323,
              514, 28, 87, 73, 78, 15, 26, 78, 210, 36, 85, 189, 274, 43, 33, 10,
              19, 389, 276, 312]
    return {'knapsack': _items(weights, values, 850),
            'assignment': _matrix(zip(*costs), False), 'tsp': _matrix(distances, True)}


def cases():
    """20 fixed cases. Public examples are only used for training."""
    rows = []

    def add(family, name, model, source):
        model = dict(model, name=name)
        rows.append(dict(name=name, split=split, family=family,
                         sense='max' if family == 'knapsack' else 'min',
                         model=dict(kind='combinatorial', model=model), source=source))

    for split, seed in [('train', 66201), ('holdout', 89131)]:
        train = split == 'train'
        if train:
            for family, example in _examples().items():
                add(family, 'ortools-' + family, example, PUBLIC[family][0])
                if family in _EXAMPLE_REFERENCES:
                    rows[-1]['reference'] = _EXAMPLE_REFERENCES[family]
        rng = Random(seed)
        source = f'Synthetic, seed {seed}'
        for n in ([24, 128] if train else [32, 64, 160]):
            weights = [rng.randint(1, 50) for _ in range(n)]
            values = [rng.randint(1, 100) for _ in range(n)]
            add('knapsack', f'knapsack-{n}', _items(weights, values, sum(weights)//2), source)
        for n, m in ([(8, 8), (48, 64)] if train else [(6, 8), (24, 36), (96, 96)]):
            costs = [[rng.randint(-100, 1000) for j in range(m)] for i in range(n)]
            add('assignment', f'assignment-{n}x{m}', _matrix(costs, False), source)
        for n in ([6, 12, 32] if train else [7, 13, 24, 64]):
            costs = [[0 if i == j else rng.randint(1, 1000) for j in range(n)] for i in range(n)]
            add('tsp', f'tsp-directed-{n}', _matrix(costs, True), source)
    return rows


# Additional public instances beyond the OA product limits.
# References come from the data providers and are never passed to solve().
# https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/tsp/TSP-BEST.html
# https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/assignopt.txt
_TSPLIB = 'https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/tsp/'
_ORLIB = 'https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/'
LIBRARY = (
    ('gr17', 'train', '2085', _TSPLIB + 'gr17.tsp.gz',
     '3f277b1a294512e2349e626cccd15e666c20fb1afebe67a9b05c161bf5dbe4ea'),
    ('fri26', 'holdout', '937', _TSPLIB + 'fri26.tsp.gz',
     '7e6fa640e48ca0c891114c0135d80a9c92026c0a4debdcc8a2c94ea5ffd8ca24'),
    ('assign100', 'holdout', '305', _ORLIB + 'assign100.txt',
     '9e4cfb36e95b0dce6b71c25765e1291acb8b7d5413cc9966b9143c43cd0b1eca'),
)


def _tsplib(raw, name):
    """Strict TSPLIB95 symmetric EXPLICIT / LOWER_DIAG_ROW subset."""
    header, separator, payload = raw.decode('ascii').partition('EDGE_WEIGHT_SECTION')
    _require(separator, 'Missing explicit TSP edge weights')
    fields = {}
    for line in header.strip().splitlines():
        field, sep, value = line.partition(':')
        field = field.strip()
        _require(sep and field not in fields, 'Bad TSPLIB header')
        fields[field] = value.strip()
    _fields(fields, 'NAME', 'TYPE', 'COMMENT', 'DIMENSION', 'EDGE_WEIGHT_TYPE', 'EDGE_WEIGHT_FORMAT')
    n = int(fields['DIMENSION'])
    _require(fields['NAME'] == name and 2 <= n <= MAX_CITIES and fields['TYPE'] == 'TSP'
             and fields['EDGE_WEIGHT_TYPE'] == 'EXPLICIT'
             and fields['EDGE_WEIGHT_FORMAT'] == 'LOWER_DIAG_ROW', 'Unsupported TSPLIB data')
    tokens = payload.split()
    _require(len(tokens) == n * (n + 1) // 2 + 1 and tokens[-1] == 'EOF', 'Bad TSPLIB length')
    costs = [[0] * n for _ in range(n)]
    values = iter(map(int, tokens[:-1]))
    for i in range(n):
        for j in range(i + 1):
            costs[i][j] = costs[j][i] = next(values)
        _require(costs[i][i] == 0, 'Bad TSPLIB diagonal')
    return _matrix(costs, True)


def _orlib(raw):
    tokens = raw.decode('ascii').split()
    _require(tokens and tokens[0].isdecimal(), 'Bad OR-Library dimension')
    n = int(tokens[0])
    _require(1 <= n <= MAX_ASSIGN and len(tokens) == n*n + 1, 'Bad OR-Library length')
    return _matrix([list(map(int, tokens[i:i+n])) for i in range(1, len(tokens), n)], False)


def library_cases(directory):
    """Read all three pinned files. Never silently shrink the comparison."""
    rows = []
    for name, split, reference, url, digest in LIBRARY:
        path = Path(directory) / url.rsplit('/', 1)[1]
        _require(path.stat().st_size < 100_000, f'Unexpected size for {path.name}')
        raw = path.read_bytes()
        _require(sha256(raw).hexdigest() == digest, f'Wrong SHA-256 for {path.name}')
        if path.suffix == '.gz':
            family, data = 'tsp', _tsplib(gzip.decompress(raw), name)
        else:
            family, data = 'assignment', _orlib(raw)
        model = dict(kind='combinatorial', model=dict(data, name=name))
        rows.append(dict(name=name, split=split, family=family, sense='min',
                         model=model, source=url, reference=reference))
    return rows
