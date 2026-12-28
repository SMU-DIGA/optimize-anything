"""New VRPTW and PDPTW instances in the manner of Gehring and Homberger and of Li and Lim, for tests on unseen inputs.

    python3 -m tools.tracks.routing_random OUTPUT_FOLDER --kind PDPTW --seed 7 --count 24 --sizes 200 600

Positions are uniform, clustered or half of each. The horizon is short, with few customers per route, or long.
A share of the customers has a time window, of a width drawn per instance. Every customer or request can be
served by a route of its own, so a plan exists. This is an own recipe with an own random stream: it follows the
description of the published families and does not reproduce their files.
"""
import argparse
from math import ceil, hypot
from pathlib import Path
import random


def positions(n, grid, rng):
    """(depot, points, kind)."""
    kind, used = rng.choice(('uniform', 'clustered', 'mixed')), set()

    def free(draw):
        while True:
            p = draw()
            if p not in used and 0 <= p[0] <= grid and 0 <= p[1] <= grid:
                used.add(p)
                return p

    def anywhere():
        return rng.randint(0, grid), rng.randint(0, grid)
    depot = free(lambda: (grid//2, grid//2))
    points = [free(anywhere) for _ in range({'uniform': n, 'clustered': 0, 'mixed': n//2}[kind])]
    centres = [anywhere() for _ in range(max(3, n//rng.randint(12, 40)))]
    while len(points) < n:
        c = rng.choice(centres)
        points.append(free(lambda: (round(rng.gauss(c[0], grid/28)), round(rng.gauss(c[1], grid/28)))))
    rng.shuffle(points)
    return depot, points, kind


def generate(kind, n, rng):
    """(text of the file, description). `n` counts customers, for PDPTW it is rounded to an even number."""
    n += n % 2 if kind == 'PDPTW' else 0
    grid = round(10*(n/2)**.5) + 40
    depot, points, where = positions(n, grid, rng)
    long = rng.random() < .5
    service, capacity = rng.choice((10, 90)) if where != 'uniform' else 10, rng.choice((500, 700, 1000)) if long else 200
    horizon = round(grid*(rng.uniform(8, 16) if long else rng.uniform(2.2, 4))) + (20 if long else 6)*service
    share, width = rng.choice((.25, .5, .75, 1, 1)), rng.uniform(.03, .35)

    def d(a, b):
        return ceil(hypot(a[0] - b[0], a[1] - b[1])) + 1

    def window(low, high):
        """Times to begin a service, within the times that can be met at all."""
        if rng.random() >= share:
            return low, high
        half = max(5, round(width*horizon*rng.uniform(.5, 1.5)/2))
        centre = rng.randint(low, high)
        return max(low, centre - half), min(high, centre + half)
    rows = [(0, 0, horizon, 0, 0, 0)]
    if kind == 'VRPTW':
        for p in points:
            low, high = d(depot, p), horizon - d(p, depot) - service
            rows.append((rng.choice((10, 10, 20, 20, 30, 40)), *window(low, high), service, 0, 0))
    else:
        for k in range(0, n, 2):
            p, q = points[k:k + 2]
            load = rng.choice((10, 10, 20, 20, 30, 40))
            early, late = window(d(depot, p), horizon - d(q, depot) - d(p, q) - 2*service)
            low = early + service + d(p, q)
            first, last = window(low, horizon - d(q, depot) - service)
            # The pickup can always be followed by its delivery: only times that reach it are left.
            last = max(last, late + service + d(p, q))
            rows += [(load, early, late, service, 0, k + 3), (-load, first, last, service, k + 2, 0)]
    vehicles = n//2 if kind == 'PDPTW' else n
    nodes = list(enumerate([depot, *points], 1))
    text = [f'NAME : random\nTYPE : {kind}\nDIMENSION : {n + 1}\nVEHICLES : {vehicles}\nCAPACITY : {capacity}']
    if kind == 'VRPTW':
        text.append(f'SERVICE_TIME : {service}')
    text += ['EDGE_WEIGHT_TYPE : EUC_2D', 'NODE_COORD_SECTION', *(f'{v}\t{x}\t{y}' for v, (x, y) in nodes)]
    if kind == 'VRPTW':
        text += ['DEMAND_SECTION', *(f'{v}\t{r[0]}' for (v, _), r in zip(nodes, rows)),
                 'TIME_WINDOW_SECTION', *(f'{v}\t{r[1]}\t{r[2]}' for (v, _), r in zip(nodes, rows))]
    else:
        text += ['PICKUP_AND_DELIVERY_SECTION', *('\t'.join(map(str, (v, *r))) for (v, _), r in zip(nodes, rows))]
    about = f'{where}, {"long" if long else "short"} horizon, {share:.0%} windows of {width:.0%}, capacity {capacity}'
    return '\n'.join([*text, 'DEPOT_SECTION', '1', '-1', 'EOF', '']), about


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('output', type=Path)
    parser.add_argument('--kind', choices=('VRPTW', 'PDPTW'), required=True)
    parser.add_argument('--seed', type=int, required=True)
    parser.add_argument('--count', type=int, default=24)
    parser.add_argument('--sizes', type=int, nargs=2, default=(200, 600), help='least and greatest number of customers')
    a = parser.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    rng = random.Random(f'{a.kind}/{a.seed}')
    for i in range(a.count):
        text, about = generate(a.kind, rng.randint(*a.sizes), rng)
        name = f'{a.kind[0]}{a.seed}-{i:02}.vrp'
        (a.output/name).write_text(text)
        print(name, about)


if __name__ == '__main__':
    main()
