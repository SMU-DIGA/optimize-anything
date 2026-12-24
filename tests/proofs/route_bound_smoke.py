"""The Lean definitions of route evidence give the same numbers as the Python checker.

    python3 -S tests/proofs/route_bound_smoke.py

Random evidence with cuts, triples and splits. Lean evaluates what a leaf claims and what a route
collects. Python compares the claim with `route_bound`, and the collected prices with an own count.
"""
from pathlib import Path
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.tracks.check.cvrp import route_bound  # noqa: E402

CASES = 60


def members(group):
    return f'(fun v => [{", ".join(map(str, group))}].contains v)'


def case(rng):
    n, capacity = rng.randint(4, 7), rng.randint(12, 20)
    points = {v: (rng.randrange(60), rng.randrange(60)) for v in range(1, n + 2)}
    customers = list(range(2, n + 2))
    demand = {1: 0, **{v: rng.randint(1, 9) for v in customers}}

    def group(low, high):
        return rng.sample(customers, rng.randint(low, high))
    path = [(group(1, 3), rng.randint(1, 2), rng.random() < .5) for _ in range(rng.randrange(3))]
    triples = [(group(3, 3), rng.sample(customers, rng.randrange(n)), rng.randint(0, 5)) for _ in range(rng.randrange(3))]
    evidence = dict(kind='ng-routes', scale=rng.randint(1, 4), pi=[[v, rng.randint(-5, 6)] for v in customers],
                    cuts=[[group(1, n), rng.randint(0, 3)] for _ in range(rng.randrange(4))],
                    near=[[v, [u for u in customers if u != v]] for v in customers],
                    triples=[[s, sorted({*s, *m}), y] for s, m, y in triples], branches=[[i, rng.randint(0, 3)] for i in range(len(path))])
    return capacity, points, demand, customers, path, evidence, rng.sample(customers, rng.randint(1, n))


def lean(data):
    capacity, _, demand, customers, path, e, route = data
    cuts = ', '.join(f'⟨{members(s)}, {-(-sum(demand[v] for v in s)//capacity)}, {y}⟩' for s, y in e['cuts'])
    triples = ', '.join(f'⟨{members(s)}, {members(m)}, 3, {y}⟩' for s, m, y in e['triples'])
    price = ' '.join(f'if v = {v} then {x} else' for v, x in e['pi'])
    sides = ', '.join(f'⟨{members(s)}, {k}, {str(most).lower()}⟩' for s, k, most in path)
    evidence = f'(⟨{e["scale"]}, fun v => {price} 0, [{cuts}], [{triples}], {[y for _, y in e["branches"]]}⟩ : Evidence)'
    return f'#eval ((Tree.leaf {evidence}).bound {customers} [{sides}], Evidence.pay {evidence} [{sides}] {route})\n'


def collected(data):
    _, _, _, _, path, e, route = data

    def crossings(group):
        stops = [False, *(v in group for v in route), False]
        return sum(a != b for a, b in zip(stops, stops[1:]))
    price = dict(e['pi'])
    value = sum(price[v] for v in route) + sum(y*crossings(s) for s, y in e['cuts'])
    value += sum((-y if most else y)*crossings(s) for (s, _, most), (_, y) in zip(path, e['branches']))
    for s, memory, y in e['triples']:
        # Visits between two departures from the memory count in pairs.
        part = 0
        for v in route:
            part = part if v in memory else 0
            part += v in s
            if v in s and part % 2 == 0:
                value -= y
    return value


def main():
    rng = random.Random(4)
    data = [case(rng) for _ in range(CASES)]
    source = 'import OptimizeProofs.RouteBound\nopen OptimizeProofs.RouteBound\n' + ''.join(map(lean, data))
    lake = shutil.which('lake') or str(Path.home()/'.elan/bin/lake')
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder)/'Smoke.lean'
        file.write_text(source)
        done = subprocess.run([lake, 'env', 'lean', str(file)], cwd=ROOT/'proofs', env=os.environ, capture_output=True, text=True)
    rows = [tuple(map(int, m)) for m in re.findall(r'\((-?\d+), (-?\d+)\)', done.stdout)]
    if done.returncode or len(rows) != CASES:
        raise SystemExit(done.stdout + done.stderr)
    accepted = 0
    for d, (bound, pay) in zip(data, rows):
        capacity, points, demand, _, path, evidence, _ = d
        if pay != collected(d):
            raise SystemExit(f'A route collects {pay} in Lean and {collected(d)} in Python: {d}')
        # The checker takes the sides as (customers, crossings, sign).
        sides = tuple((s, 2*k if most else 2*k + 2, -1 if most else 1) for s, k, most in path)
        try:
            checked = route_bound(capacity, 1, points, demand, evidence, sides)
        except ValueError:
            continue
        if checked != bound:
            raise SystemExit(f'The bound is {bound} in Lean and {checked} in Python: {d}')
        accepted += 1
    if accepted < CASES//3:
        raise SystemExit(f'Only {accepted} cases passed the checker')
    print(f'PASS: {CASES} routes and {accepted} bounds agree')


if __name__ == '__main__':
    main()
