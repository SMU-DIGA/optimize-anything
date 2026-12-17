"""Deterministic development cases. Only the MPS bytes go to the solver.

Run with an optional directory to export .mps files. The private witness in
each cases() tuple is for feasibility checks only. It need not be optimal.
"""

import argparse
import random
from itertools import combinations, product
from pathlib import Path


class Instance:
    """Keep an exact feasible point as we build each linear constraint.

    Data are integral, except for half-integral recourse values. All arithmetic
    in these small feasibility checks is exact in binary floating point.
    """

    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.values = []
        self.bounds = []
        self.rows = []

    def variable(self, value, upper=None):
        # An omitted upper bound denotes a binary variable.
        if upper is None:
            assert value in (0, 1)
        else:
            assert 0 <= value <= upper
        self.values.append(value)
        self.bounds.append(upper)
        return len(self.values) - 1

    def activity(self, terms):
        return sum(self.values[v] * c for v, c in terms.items())

    def row(self, sense, terms, rhs):
        lhs = self.activity(terms)
        assert terms and all(terms.values())
        assert {"L": lhs <= rhs, "E": lhs == rhs, "G": lhs >= rhs}[sense]
        self.rows.append((sense, terms, rhs))

    def choose_one(self, size):
        chosen = self.rng.randrange(size)
        group = [self.variable(int(i == chosen)) for i in range(size)]
        self.row("E", dict.fromkeys(group, 1), 1)
        return group

    def export(self):
        order = list(range(len(self.values)))
        self.rng.shuffle(order)
        self.rng.shuffle(self.rows)
        columns = [[] for _ in order]
        lines = ["NAME MODEL", "ROWS", " N COST"]
        rhs = []
        for i, (sense, terms, b) in enumerate(self.rows):
            lines.append(f" {sense} R{i}")
            rhs.append(f" D R{i} {b}")
            for v, c in terms.items():
                columns[v].append((i, c))

        lines.append("COLUMNS")
        witness = {}
        bounds = []
        for i, v in enumerate(order):
            name = f"X{i}"
            witness[name] = self.values[v]
            lines.append(f" {name} COST {self.rng.randint(1, 25)}")
            for row, c in columns[v]:
                lines.append(f" {name} R{row} {c}")
            upper = self.bounds[v]
            bounds.append(f" BV B {name}" if upper is None else f" UP B {name} {upper}")

        lines.extend(["RHS", *rhs, "BOUNDS", *bounds, "ENDATA", ""])
        return "\n".join(lines).encode("ascii"), witness


def resource(m, n):
    """One mode per job with overlapping capacities and minimum outputs."""
    rng = m.rng
    jobs = [m.choose_one(rng.randint(3, 6)) for _ in range(n)]
    for i in range(n + 2):
        subset = rng.sample(jobs, rng.randint(n // 2 + 1, n))
        terms = {v: rng.randint(1, 12) for job in subset for v in job}
        slack = rng.randint(0, 2)
        if i % 3 == 0:
            m.row("G", terms, m.activity(terms) - slack)
        else:
            m.row("L", terms, m.activity(terms) + slack)


def matching(m, n):
    """Sparse perfect matching with conflicts across disjoint edges."""
    rng = m.rng
    target = rng.sample(range(n), n)
    left = []
    for i in range(n):
        # Include a second permutation, so no vertex starts with degree one.
        base = [target[i], target[(i + 1) % n]]
        others = [j for j in range(n) if j not in base]
        choices = base + rng.sample(others, rng.randint(1, 3))
        edges = {j: m.variable(int(j == target[i])) for j in choices}
        left.append(edges)
        m.row("E", dict.fromkeys(edges.values(), 1), 1)
    for j in range(n):
        m.row("E", {edges[j]: 1 for edges in left if j in edges}, 1)

    for i, k in rng.sample(list(combinations(range(n), 2)), 2 * n):
        pairs = [(v, w) for j, v in left[i].items() for h, w in left[k].items()
                 if j != h and not (j == target[i] and h == target[k])]
        for v, w in rng.sample(pairs, rng.randint(2, 4)):
            m.row("L", {v: 1, w: 1}, 1)


def network(m, n):
    """Fixed-charge flow on a layered network with two planted paths."""
    rng = m.rng
    layers = [[-1]]
    remaining = n
    while remaining:
        width = rng.choice([w for w in (2, 3) if remaining - w != 1 and w <= remaining])
        layers.append(list(range(remaining - width, remaining)))
        remaining -= width
    layers.append([n])

    half = rng.randint(3, 7)
    demand = 2 * half + 1
    paths = [layers[0] * 2] + [rng.sample(layer, 2) for layer in layers[1:-1]]
    paths.append(layers[-1] * 2)
    balances = {i: {} for i in range(-1, n + 1)}
    budget = {}
    for k, (src, dst) in enumerate(zip(layers, layers[1:])):
        used = dict(zip(zip(paths[k], paths[k + 1]), [half, half + 1]))
        for arc in product(src, dst):
            u, v = arc
            cap = rng.randint(half + 1, demand - 1)
            switch = m.variable(int(arc in used))
            flow = m.variable(used.get(arc, 0), upper=cap)
            m.row("L", {flow: 1, switch: -cap}, 0)
            balances[u][flow] = 1
            balances[v][flow] = -1
            budget[switch] = rng.randint(2, 8)
    for i, terms in balances.items():
        m.row("E", terms, {-1: demand, n: -demand}.get(i, 0))
    m.row("L", budget, m.activity(budget) + rng.randrange(3))
    m.row("L", dict.fromkeys(budget, 1), 2 * (len(layers) - 1) + rng.randrange(2))


def recourse(m, n):
    """Choose production modes and cover fractional demand from shared reserves."""
    rng = m.rng
    energy = {}
    reserves = []
    for _ in range(n):
        units = rng.randint(5, 10)
        modes = m.choose_one(rng.randint(3, 5))
        outputs = rng.sample(range(1, units + 1), len(modes))
        terms = {v: 2 * q for v, q in zip(modes, outputs)}
        demand = 2 * units + 1
        reserve = m.variable((demand - m.activity(terms)) / 2, upper=units)
        reserves.append(reserve)
        terms[reserve] = 2
        m.row("E", terms, demand)
        energy.update({v: q + rng.randrange(3) for v, q in zip(modes, outputs)})

    m.row("L", energy, m.activity(energy) + rng.randrange(3))
    for i in range(n - 2):
        terms = {v: 2 * rng.randint(1, 3) for v in reserves[i:i + 3]}
        m.row("L", terms, int(m.activity(terms)) + rng.randrange(3))


SIZES = (6, 8, 10, 12, 16, 20)
FAMILIES = ((resource, 72301), (matching, 81421), (network, 92731), (recourse, 16381))


def cases():
    """Yield (case ID, free-format MPS bytes, complete feasible point by name)."""
    for family, first_seed in FAMILIES:
        for seed, n in enumerate(SIZES, first_seed):
            m = Instance(seed)
            family(m, n)
            yield f"{family.__name__}_{n}_{seed}", *m.export()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path)
    args = parser.parse_args()
    if args.directory:
        args.directory.mkdir(parents=True, exist_ok=True)
    for case_id, data, point in cases():
        if args.directory:
            (args.directory / f"{case_id}.mps").write_bytes(data)
        print(case_id, len(point), "variables")
