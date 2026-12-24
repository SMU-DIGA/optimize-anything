"""New CVRP instances by the recipe of the X set (Uchoa et al. 2017), for tests on unseen inputs.

    python3 -m tools.tracks.cvrp_random OUTPUT_FOLDER --seed 7 --count 24 --sizes 100 200

The depot, the kind of positions, the kind of demands and the average customers per route are drawn
at random. This is an own implementation with an own random stream, so it does not reproduce the
published files.
"""
import argparse
from math import ceil, exp, hypot
from pathlib import Path
import random

GRID = 1000
# Least and greatest demand. `quadrant` depends on the position, `many` has few large ones.
DEMANDS = {'unit': (1, 1), 'small-even': (1, 10), 'small-close': (5, 10), 'large-even': (1, 100), 'large-close': (50, 100), 'quadrant': None, 'many': None}


def generate(n, rng):
    """(text of the file, description) for n customers."""
    used = set()

    def free(draw):
        while True:
            p = draw()
            if p not in used and 0 <= p[0] <= GRID and 0 <= p[1] <= GRID:
                used.add(p)
                return p

    def anywhere():
        return rng.randint(0, GRID), rng.randint(0, GRID)
    where = rng.choice(('centre', 'corner', 'random'))
    depot = free(lambda: {'centre': (GRID//2, GRID//2), 'corner': (0, 0)}.get(where) or anywhere())
    kind = rng.choice(('random', 'clustered', 'half'))
    points = [free(anywhere) for _ in range({'random': n, 'clustered': 0, 'half': n//2}[kind])]
    if len(points) < n:
        seeds = [free(anywhere) for _ in range(min(rng.randint(3, 8), n - len(points)))]
        points += seeds
        while len(points) < n:
            # A point is kept with a probability that falls with the distances to the seeds.
            p = anywhere()
            if p not in used and rng.random() < sum(exp(-hypot(p[0] - s[0], p[1] - s[1])/40) for s in seeds):
                used.add(p)
                points.append(p)
    demands = rng.choice(list(DEMANDS))
    if demands == 'quadrant':
        load = [rng.randint(51, 100) if (x < GRID/2) == (y < GRID/2) else rng.randint(1, 50) for x, y in points]
    elif demands == 'many':
        share = rng.uniform(.7, .95)
        load = [rng.randint(1, 10) if rng.random() < share else rng.randint(50, 100) for _ in points]
    else:
        load = [rng.randint(*DEMANDS[demands]) for _ in points]
    size = rng.triangular(3, 25, 6)
    capacity = max(ceil(size*sum(load)/n), max(load))
    rows = ''.join(f'{i}\t{x}\t{y}\n' for i, (x, y) in enumerate([depot, *points], 1))
    loads = ''.join(f'{i}\t{q}\n' for i, q in enumerate([0, *load], 1))
    about = f'depot {where}, positions {kind}, demands {demands}, {size:.1f} customers per route'
    return (f'NAME : random\nCOMMENT : {about}\nTYPE : CVRP\nDIMENSION : {n + 1}\nEDGE_WEIGHT_TYPE : EUC_2D\nCAPACITY : {capacity}\n'
            f'NODE_COORD_SECTION\n{rows}DEMAND_SECTION\n{loads}DEPOT_SECTION\n1\n-1\nEOF\n'), about


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('output', type=Path)
    parser.add_argument('--seed', type=int, required=True)
    parser.add_argument('--count', type=int, default=24)
    parser.add_argument('--sizes', type=int, nargs=2, default=(100, 200), help='least and greatest number of customers')
    a = parser.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    rng = random.Random(a.seed)
    for i in range(a.count):
        n = rng.randint(*a.sizes)
        text, about = generate(n, rng)
        name = f'R{a.seed}-{i:02}-n{n + 1}.vrp'
        (a.output/name).write_text(text)
        print(name, about)


if __name__ == '__main__':
    main()
