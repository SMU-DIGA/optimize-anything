"""Random instances by the published generators of the four structured tracks, as MPS files.

    python3 -m tools.tracks.structured_random FOLDER --seed 20261226 --count 12

- Knapsacks: Chu and Beasley 1998. Weights from 0 to 1000, capacity is a share of the sum, the
  profit of an item is its mean weight plus up to 500.
- Assignment: Martello and Toth, Chu and Beasley. Types a to d, where cost and weight are independent (a, b, c)
  or opposed (d), and the capacity gets tighter.
- Set cover: Balas and Ho 1980. Random columns of a given density, costs from 1 to 100. Every row has two columns.
- Warehouses: like the large files of Beasley 1988, with places on a square and costs by distance and demand.
"""
import argparse
from math import hypot
from pathlib import Path
import random

SIZES = {
    'knapsack': [(5, 100), (5, 250), (10, 100), (10, 250), (30, 100), (5, 500)],
    'assignment': [('a', 10, 100), ('b', 10, 100), ('b', 20, 100), ('c', 10, 100), ('c', 20, 100), ('c', 20, 200), ('d', 5, 100), ('d', 10, 100)],
    'set-cover': [(200, 1000, .02), (200, 2000, .02), (300, 3000, .02), (300, 3000, .05), (400, 4000, .02), (400, 4000, .05)],
    'facility': [(16, 50), (25, 50), (50, 50), (50, 200), (100, 500), (100, 1000)],
}


def mps(rows, cost, shares=()):
    """MPS text of min cost x over [0, 1] with rows (kind, {column: value}, side). `shares` are continuous."""
    columns = [[] for _ in cost]
    for i, (_, row, _) in enumerate(rows):
        for j, v in row.items():
            if v:
                columns[j].append((i, v))
    text = ['NAME RANDOM', 'ROWS', ' N COST', *(f' {k} R{i}' for i, (k, _, _) in enumerate(rows)), 'COLUMNS']
    for whole in (True, False):
        group = [j for j in range(len(cost)) if (j not in shares) == whole]
        if whole:
            text.append("    M0 'MARKER' 'INTORG'")
        for j in group:
            text += [f'    X{j} COST {cost[j]}', *(f'    X{j} R{i} {v}' for i, v in columns[j])]
        if whole:
            text.append("    M1 'MARKER' 'INTEND'")
    text += ['RHS', *(f'    RHS1 R{i} {b}' for i, (_, _, b) in enumerate(rows)), 'BOUNDS']
    return '\n'.join([*text, *(f' UP LIMIT X{j} 1' for j in range(len(cost))), 'ENDATA', ''])


def knapsack(rng, m, n):
    weight = [[rng.randint(0, 1000) for _ in range(n)] for _ in range(m)]
    share = rng.choice((.25, .5, .75))
    profit = [int(sum(w[j] for w in weight)/m + 500*rng.random()) for j in range(n)]
    return [('L', dict(enumerate(w)), int(share*sum(w))) for w in weight], [-p for p in profit]


def assignment(rng, kind, agents, jobs):
    weight = [[rng.randint(5, 25) for _ in range(jobs)] for _ in range(agents)]
    cost = [[rng.randint(10, 50) for _ in range(jobs)] for _ in range(agents)]
    if kind == 'd':
        weight = [[rng.randint(1, 100) for _ in range(jobs)] for _ in range(agents)]
        cost = [[111 - w + rng.randint(-10, 10) for w in row] for row in weight]
    if kind in 'ab':
        cheapest = [min(range(agents), key=lambda i: (cost[i][j], i)) for j in range(jobs)]
        load = max(sum(weight[i][j] for j in range(jobs) if cheapest[j] == i) for i in range(agents))
        room = [int((.7 if kind == 'b' else 1)*(9*jobs/agents + .4*load))]*agents
        # The capacity has to hold the lightest options with something to spare.
        room = [max(r, -(-sum(min(weight[i][j] for i in range(agents)) for j in range(jobs))*11//(10*agents))) for r in room]
    else:
        room = [int(.8*sum(row)/agents) for row in weight]
    at = lambda i, j: i*jobs + j  # noqa: E731
    rows = [('E', {at(i, j): 1 for i in range(agents)}, 1) for j in range(jobs)]
    rows += [('L', {at(i, j): weight[i][j] for j in range(jobs)}, room[i]) for i in range(agents)]
    return rows, [c for row in cost for c in row]


def cover(rng, m, n, density):
    rows = [set() for _ in range(m)]
    for j in range(n):
        for i in rng.sample(range(m), max(1, round(density*m*rng.uniform(.5, 1.5)))):
            rows[i].add(j)
    for row in rows:
        while len(row) < 2:
            row.add(rng.randrange(n))
    return [('G', dict.fromkeys(sorted(row), 1), 1) for row in rows], [rng.randint(1, 100) for _ in range(n)]


def facility(rng, sites, people):
    place = [(rng.uniform(0, 1000), rng.uniform(0, 1000)) for _ in range(sites + people)]
    demand = [rng.randint(1, 100) for _ in range(people)]
    size = int(sum(demand)/sites*rng.uniform(3, 8))
    open_cost = rng.uniform(.5, 2)*sum(demand)/sites*300
    cost = [round(open_cost*rng.uniform(.8, 1.2), 2) for _ in range(sites)]
    at = lambda i, j: sites + j*sites + i  # noqa: E731
    for j in range(people):
        x, y = place[sites + j]
        cost += [round(demand[j]*hypot(x - a, y - b)*rng.uniform(1, 1.25), 2) for a, b in place[:sites]]
    rows = [('E', {at(i, j): 1 for i in range(sites)}, 1) for j in range(people)]
    rows += [('L', {i: -size, **{at(i, j): demand[j] for j in range(people)}}, 0) for i in range(sites)]
    return rows, cost, set(range(sites, len(cost)))


MAKE = {'knapsack': knapsack, 'assignment': assignment, 'set-cover': cover, 'facility': facility}


def generate(track, seed, index):
    """Name and MPS text of one instance. The sizes take turns."""
    size = SIZES[track][index % len(SIZES[track])]
    rng = random.Random(f'{track} {seed} {index}')
    return f'{track}-{index:03}-' + '-'.join(map(str, size)), mps(*MAKE[track](rng, *size))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--seed', required=True)
    parser.add_argument('--count', type=int, default=6)
    parser.add_argument('--tracks', nargs='+', default=sorted(MAKE), choices=sorted(MAKE))
    args = parser.parse_args(argv)
    for track in args.tracks:
        (args.folder/track).mkdir(parents=True, exist_ok=True)
        for k in range(args.count):
            name, text = generate(track, args.seed, k)
            (args.folder/track/f'{name}.mps').write_text(text)


if __name__ == '__main__':
    main()
