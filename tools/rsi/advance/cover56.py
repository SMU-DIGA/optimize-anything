"""Bounded exact-cover exclusion over the original rational columns.

A certificate gives row prices and a strict cost threshold. Rebuild every
column, including those absent from the LP basis. The checker has no LP,
instance name, reference objective, clock, or trusted list of survivors.
"""
from bisect import bisect_left
from fractions import Fraction
from math import lcm

from milp.verify import decode, lattice, require

MAX_ROWS = 512
MAX_CORE = 100_000
MAX_NODES = 500_000
MAX_WORK = 250_000_000


def eligible(p):
    return (0 < len(p['rows']) <= MAX_ROWS and all(p['integer'])
            and all(x == 0 for x in p['lower']) and all(x == 1 for x in p['upper'])
            and all(lo == hi == 1 and row and all(a.numerator == a.denominator for a in row.values())
                    for lo, row, hi in p['rows']))


def bits(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


class Instance:
    def __init__(self, p, prices):
        require(eligible(p), 'Expected binary exact cover')
        self.m = len(p['rows'])
        scale = 1
        for values in (p['cost'], prices):
            for v in values:
                scale = lcm(scale, v.denominator)
                require(scale.bit_length() <= 160 and v.numerator.bit_length() <= 200,
                        'Excessive cover precision')
        self.scale = scale
        self.cost = [v.numerator * (scale // v.denominator) for v in p['cost']]
        supports = self.supports = [0] * len(self.cost)
        residual = self.cost.copy()
        baseline = 0
        for i, (y, (_, row, _)) in enumerate(zip(prices, p['rows'], strict=True)):
            weight = y.numerator * (scale // y.denominator)
            baseline += weight
            bit = 1 << i
            for j in row:
                supports[j] |= bit
                residual[j] -= weight
        require(all(supports), 'Empty column in exact cover')
        self.base = baseline + sum(v for v in residual if v < 0)
        self.charge = [max(0, v) for v in residual]


class WorkLimit(ValueError):
    """An incomplete traversal cannot establish an exclusion."""


def exclude(data, target, *, tick=None):
    """Return a cheaper cover, or None only after proving exclusion.

    For any exact cover x, c·x = sum(y) + r·x. Subtracting base leaves
    the positive charges of chosen columns plus the absolute negative
    residuals of omitted columns. Both terms are nonnegative.
    """
    budget = target - data.base
    columns = [j for j, v in enumerate(data.charge) if v < budget]
    require(len(columns) <= MAX_CORE, 'Too many surviving cover columns')
    columns.sort(key=data.charge.__getitem__)
    costs = [data.charge[j] for j in columns]
    # Mutable bytes avoid quadratic allocation when setting distant bits.
    width = (len(columns)+7)//8
    matrix = [bytearray(width) for _ in range(data.m)]
    for k, j in enumerate(columns):
        byte, bit = divmod(k, 8)
        mask = 1 << bit
        for i in bits(data.supports[j]):
            matrix[i][byte] |= mask
    incidence = [int.from_bytes(row, 'little') for row in matrix]
    conflicts = {}
    row_order = sorted(range(data.m), key=lambda i: incidence[i].bit_count())
    order = [(1 << i, incidence[i]) for i in row_order]
    # Limit the lazy conflict cache to about 96 MiB of column bitsets.
    cache_size = (96 << 20) // (width + 64)
    full = (1 << len(columns)) - 1
    nodes = work = 0

    def visit(rows, alive, left, spent):
        nonlocal nodes, work
        nodes += 1
        if nodes > MAX_NODES or work > MAX_WORK:
            raise WorkLimit('Cover search budget exhausted')
        if tick and nodes % 128 == 0:
            tick()
        if not rows:
            return [] if spent < target else None
        alive &= (1 << bisect_left(costs, left)) - 1
        width = len(columns) + 1
        # Every completion uses exactly one available column from the
        # selected uncovered row. Enumerate them all, even for tied costs.
        for bit, row in order:
            if not rows & bit:
                continue
            options = row & alive
            if not options:
                # Check a failing row first on sibling branches. The loop
                # never continues across a recursive call.
                order.remove((bit, row))
                order.insert(0, (bit, row))
                return None
            count = options.bit_count()
            work += 1 + (alive.bit_length() >> 8)
            if count < width:
                width, branch = count, options
                if width == 1:
                    break
        for k in bits(branch):
            j = columns[k]
            if k not in conflicts:
                conflict = 0
                for i in bits(data.supports[j]):
                    conflict |= incidence[i]
                if len(conflicts) >= cache_size:
                    conflicts.clear()
                conflicts[k] = full ^ conflict
            tail = visit(rows ^ data.supports[j], alive & conflicts[k],
                         left - costs[k], spent + data.cost[j])
            if tail is not None:
                tail.append(j)
                return tail
        return None

    result = visit((1 << data.m)-1, full, budget, 0)
    return result, nodes, len(columns)


def verify(p, prices, token, *, tick=None):
    # Threshold is expressed in original objective units, excluding offset.
    target, = decode([token], 1)
    data = Instance(p, prices)
    units = target * data.scale
    require(units.denominator == 1 and data.base < units and units.numerator.bit_length() <= 400,
            'Invalid exclusion threshold')
    point, _, _ = exclude(data, units.numerator, tick=tick)
    require(point is None, 'Cheaper cover exists')
    return lattice(p, p['offset'] + target)
