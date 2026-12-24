"""The Lean model of the dynamic program over routes finds the same least cost as the Python checker.

    python3 -S tests/proofs/route_pricing_smoke.py

Random prices around the level where routes become too cheap, with cuts, triples, splits and small
neighbourhoods. The least reduced cost has to agree, whether it is below zero or not, and Lean has to
accept exactly the evidence that Python accepts. Every value is also compared with all real routes.
"""
from itertools import permutations
from pathlib import Path
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/'tests/proofs')]
from route_bound_smoke import case, collected, members  # noqa: E402
from tools.tracks.check import cvrp  # noqa: E402

CASES = 80


class Recorded(cvrp.Pricing):
    found = None

    def least(self):
        Recorded.found = super().least()
        return Recorded.found


def priced(rng):
    capacity, points, demand, customers, path, e, _ = case(rng)
    if rng.random() < .3:
        demand, capacity = {v: 2*d for v, d in demand.items()}, 2*capacity + rng.randrange(2)
    level = rng.choice((.6, .9, 1.1, 1.4))*e['scale']
    pi = {v: round(level*rng.randint(10, 60)) for v in customers}
    e['pi'] = [[v, x] for v, x in pi.items()]
    e['near'] = [[v, rng.sample([u for u in customers if u != v], rng.randrange(len(customers)))] for v in customers]
    e['triples'] = [[s, m, y*rng.randint(1, 12)] for s, m, y in e['triples']]
    return capacity, points, demand, customers, path, e


def lean(data):
    capacity, points, demand, customers, path, e = data

    def table(rows):
        return '(fun v => ' + ' '.join(f'if v = {v} then {x} else' for v, x in rows) + ' {})'
    cuts = ', '.join(f'⟨{members(s)}, {-(-sum(demand[v] for v in s)//capacity)}, {y}⟩' for s, y in e['cuts'])
    triples = ', '.join(f'⟨{members(s)}, {members(m)}, 3, {y}⟩' for s, m, y in e['triples'])
    sides = ', '.join(f'⟨{members(s)}, {k}, {str(most).lower()}⟩' for s, k, most in path)
    evidence = f'(⟨{e["scale"]}, {table(e["pi"]).format(0)}, [{cuts}], [{triples}], {[y for _, y in e["branches"]]}⟩ : Evidence)'
    near = table([(v, members(us)) for v, us in e['near']]).format('fun _ => false')
    loads = table([(v, demand[v]) for v in customers]).format(0)
    back = table([(v, cvrp.distance(points[1], points[v])) for v in customers]).format(0)
    dist = table([(a, table([(b, cvrp.distance(points[a], points[b])) for b in customers]).format(0)) for a in customers]).format('fun _ => 0')
    given = f'{customers} {loads} {capacity} {dist} {back} {evidence} {near} [{sides}]'
    return f'#eval ((pricesOf {given}).least, leafCheck {given})\n'


def real(data):
    """Least reduced cost of all routes that visit no customer twice, or zero."""
    capacity, points, demand, customers, path, e = data
    low = 0
    for size in range(1, len(customers) + 1):
        for r in permutations(customers, size):
            if sum(demand[v] for v in r) <= capacity:
                stops = [1, *r, 1]
                length = sum(cvrp.distance(points[a], points[b]) for a, b in zip(stops, stops[1:]))
                low = min(low, e['scale']*length - collected((None, None, None, None, path, e, r)))
    return low


def main():
    rng = random.Random(5)
    data = [priced(rng) for _ in range(CASES)]
    source = 'import OptimizeProofs.RoutePricing\nopen OptimizeProofs.RouteBound OptimizeProofs.RoutePricing\n' + ''.join(map(lean, data))
    lake = shutil.which('lake') or str(Path.home()/'.elan/bin/lake')
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder)/'Smoke.lean'
        file.write_text(source)
        done = subprocess.run([lake, 'env', 'lean', str(file)], cwd=ROOT/'proofs', env=os.environ, capture_output=True, text=True)
    rows = [(int(a), b == 'true') for a, b in re.findall(r'\((-?\d+), (true|false)\)', done.stdout)]
    if done.returncode or len(rows) != CASES:
        raise SystemExit(done.stdout + done.stderr)
    cvrp.Pricing = Recorded
    accepted = wider = 0
    for d, (least, ok) in zip(data, rows):
        capacity, points, demand, _, path, e = d
        sides = tuple((s, 2*k if most else 2*k + 2, -1 if most else 1) for s, k, most in path)
        try:
            cvrp.route_bound(capacity, 1, points, demand, e, sides)
            passed = True
        except ValueError:
            passed = False
        if (least, ok) != (Recorded.found, passed):
            raise SystemExit(f'Lean finds {least}, {ok} and Python {Recorded.found}, {passed}: {d}')
        if least > real(d):
            raise SystemExit(f'A real route costs less than {least}: {d}')
        accepted += passed
        wider += least < real(d)
    if min(accepted, CASES - accepted, wider) < 5:
        raise SystemExit(f'Too little variety: {accepted} accepted, {wider} with a cheaper route that is not real')
    print(f'PASS: {CASES} least costs agree, {accepted} accepted, {wider} below all real routes')


if __name__ == '__main__':
    main()
