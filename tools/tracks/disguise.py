"""Copies of routing instances that hide which published instance they are and keep every plan and its cost.

    python3 -m tools.tracks.disguise OUTPUT --seed 7 INPUT.vrp ...

Customers get new numbers in random order, the plane is mirrored, turned by a multiple of 90 degrees and moved
by integers, and the name and all comments go. Distances stay the same, so the published cost still applies. A program that knows an instance by its name, its numbers or its coordinates loses
that knowledge. A method that was tuned on the instance keeps its advantage: that needs new instances.

Every copy is checked: the renumbered published plan has to have the published cost.
"""
import argparse
from decimal import Decimal
import importlib
from pathlib import Path
import random
import re


def disguise(text, rng):
    """(new text, new number of every old number). The depot keeps its number, as some readers want it first."""
    head, sections, section = [], {}, None
    for line in text.splitlines():
        if not line.strip() or line.strip() == 'EOF':
            continue
        if re.match(r'\s*[A-Za-z]', line):
            key, _, value = line.partition(':')
            section = None if value else key.strip()
            if section:
                sections[section] = []
            elif key.strip() not in ('NAME', 'COMMENT'):
                head.append(f'{key.strip()} : {value.strip()}')
        else:
            sections[section].append(line.split())
    depots = [int(r[0]) for r in sections.get('DEPOT_SECTION', [['1']]) if int(r[0]) > 0]
    old = [int(r[0]) for r in sections['NODE_COORD_SECTION']]
    movable = [v for v in old if v not in depots]
    number = dict(zip(movable, rng.sample(movable, len(movable)))) | {d: d for d in depots}
    points = {int(v): (Decimal(x), Decimal(y)) for v, x, y in sections['NODE_COORD_SECTION']}
    swap, (sx, sy) = rng.random() < .5, (rng.choice((-1, 1)), rng.choice((-1, 1)))
    turned = {v: (sx*p[swap], sy*p[not swap]) for v, p in points.items()}
    dx, dy = (rng.randint(1, 500) - int(min(p[k] for p in turned.values())) for k in (0, 1))
    out = ['NAME : unnamed', *head]
    per_node = {'NODE_COORD_SECTION', 'DEMAND_SECTION', 'TIME_WINDOW_SECTION', 'SERVICE_TIME_SECTION', 'BACKHAUL_SECTION',
                'PICKUP_AND_DELIVERY_SECTION', 'RELEASE_TIME_SECTION', 'PRIZE_SECTION'}
    for key, rows in sections.items():
        out.append(key)
        if key in per_node:
            rows = [[str(number[int(r[0])]), *r[1:]] for r in rows]
            if key == 'NODE_COORD_SECTION':
                rows = [[str(number[v]), str(x + dx), str(y + dy)] for v, (x, y) in turned.items()]
            if key == 'PICKUP_AND_DELIVERY_SECTION':
                # Pickup and delivery partners are node numbers, with zero for none.
                rows = [[*r[:5], *(str(number.get(int(v), 0)) for v in r[5:7])] for r in rows]
            rows.sort(key=lambda r: int(r[0]))
        elif key == 'VEHICLES_ALLOWED_CLIENTS_SECTION':
            rows = [[r[0], *(str(number.get(int(v), int(v))) for v in r[1:])] for r in rows]
        elif key not in ('DEPOT_SECTION', 'CAPACITY_SECTION', 'VEHICLES_DEPOT_SECTION', 'VEHICLES_FIXED_COST_SECTION',
                         'VEHICLES_UNIT_DISTANCE_COST_SECTION', 'VEHICLES_MAX_DISTANCE_SECTION', 'VEHICLES_MAX_DURATION_SECTION'):
            raise ValueError(f'Unknown section {key}')
        out += ['\t'.join(r) for r in rows]
    return '\n'.join([*out, 'EOF', '']), number


def routes(text, number=None):
    """[line number, nodes] of the routes of a published plan, which counts nodes from zero, with new numbers if given."""
    rows = [(int(k), [int(v) + 1 for v in r.split()]) for k, r in re.findall(r'Route #(\d+):(.*)', text)]
    return [[k, [number[v] if number else v for v in r]] for k, r in rows if r]


def plan(text, number):
    """The published plan with new numbers."""
    lines = [f'Route #{k}: {" ".join(str(v - 1) for v in r)}' for k, r in routes(text, number)]
    return '\n'.join([*lines, *(line for line in text.splitlines() if line.lower().startswith('cost')), ''])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('output', type=Path)
    parser.add_argument('inputs', type=Path, nargs='+')
    parser.add_argument('--seed', type=int, required=True)
    args = parser.parse_args()
    for k, path in enumerate(args.inputs):
        text, number = disguise(path.read_text(), random.Random(f'{args.seed}/{k}'))
        kind = re.search(r'TYPE\s*:\s*(\w+)', text)[1]
        scenario = {'CVRP': 'cvrp', 'PDPTW': 'pdptw'}.get(kind, 'vrp')
        checker = importlib.import_module(f'tools.tracks.check.{scenario}')
        args.output.mkdir(parents=True, exist_ok=True)
        target = args.output/f'{k:03}.vrp'
        target.write_text(text)
        published = path.with_suffix('.sol').read_text()
        costs = []
        for raw, names in ((path.read_bytes(), None), (text.encode(), number)):
            rows = routes(published, names)
            solution = rows if scenario == 'vrp' else [r for _, r in rows]
            costs.append(checker.check(raw, dict(solution=solution, evidence=None))['objective'])
        if costs[0] != costs[1]:
            raise SystemExit(f'{path}: the published plan does not carry over')
        target.with_suffix('.sol').write_text(plan(published, number))
        print(target.name, path.as_posix(), costs[0])


if __name__ == '__main__':
    main()
