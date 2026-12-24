"""The Lean model lists the same routes as the Python checker and proves the same bound from whole evidence.

    python3 -S tests/proofs/route_list_smoke.py [INPUT.vrp RESULT.json ...]

Random evidence on small grids, where many orders of a route have the same length: trees of splits whose
leaves have prices, or prices, a list of routes and steps among them. The lists have to agree set by set,
also in stored cases where orders of the same length have different reduced costs.
The bound has to agree, or both refuse. No bound may exceed the cost of the best plan.
Results of the solver for small inputs can be given as well.
"""
from itertools import permutations
from pathlib import Path
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/'tests/proofs')]
from route_bound_smoke import members  # noqa: E402
from tools.tracks.check import cvrp  # noqa: E402

CASES, TREES = 40, 120


class Recorded(cvrp.Pricing):
    lists = []

    def listed(self, *args):
        found = super().listed(*args)
        Recorded.lists.append(found)
        return found


def network(rng):
    n, grid = rng.randint(3, 5), rng.choice((3, 4, 9))
    points = {v: (rng.randint(0, grid), rng.randint(0, grid)) for v in range(1, n + 2)}
    customers = list(range(2, n + 2))
    demand = {1: 0, **{v: rng.choice((1, 1, 2)) for v in customers}}
    return rng.randint(3, 5), points, demand, customers


def best(capacity, points, demand, customers):
    """Cost of the best plan."""
    single = {}
    for size in range(1, len(customers) + 1):
        for r in permutations(customers, size):
            if sum(demand[v] for v in r) <= capacity:
                stops = [1, *r, 1]
                key = frozenset(r)
                single[key] = min(single.get(key, 10**9), sum(cvrp.distance(points[a], points[b]) for a, b in zip(stops, stops[1:])))
    costs = {frozenset(): 0}

    def cost(rest):
        if rest not in costs:
            first = min(rest)
            costs[rest] = min(c + cost(rest - s) for s, c in single.items() if first in s and s <= rest)
        return costs[rest]
    return cost(frozenset(customers))


def leaf(rng, customers, optimum, depth):
    scale, share = rng.randint(1, 2), optimum//len(customers)

    def around(unit):
        """Prices near an equal share of the best cost, so that some bounds are tight."""
        return [[v, max(0, unit*share + rng.randint(-unit, unit))] for v in customers]

    def group(low, high):
        return rng.sample(customers, rng.randint(low, min(high, len(customers))))
    e = dict(kind='ng-routes', scale=scale, pi=around(scale) if rng.random() < .5 else [[v, rng.randint(0, 2*scale)] for v in customers],
             cuts=[[group(1, 9), rng.randint(0, 1)] for _ in range(rng.randrange(2))], near=[[v, group(0, 9)] for v in customers],
             triples=[[s, sorted({*s, *group(0, 3)}), rng.randint(0, 3)] for s in [group(3, 3)] if rng.random() < .5],
             branches=[[i, rng.randint(0, 2)] for i in range(depth)])
    if rng.random() < .8:
        steps, unit = [], rng.randint(1, 2)
        cuts = [[group(1, 9)] for _ in range(rng.randrange(2))]
        for s in [group(2, 5) for _ in range(rng.randrange(2))]:
            cuts.append([s, [rng.randint(1, 3) for _ in s], rng.randint(2, 4)])

        def grow(level):
            number, step = len(steps), {}
            steps.append(step)
            if rng.random() < .8:
                step |= dict(pi=around(unit) if rng.random() < .5 else [[v, rng.randint(0, 2*unit)] for v in customers], cuts=[[i, rng.randint(0, 2)] for i in range(len(cuts))])
            if level and rng.random() < .6:
                if rng.random() < .7:
                    step['pair'] = rng.sample(customers, 2)
                    step['next'] = [grow(level - 1), grow(level - 1)]
                else:
                    step['next'] = [grow(level - 1)]
            return number
        grow(2)
        e |= dict(kind='listed-routes', upper=optimum + rng.randint(0, 2), pool=dict(scale=unit, cuts=cuts, steps=steps))
    return e


def tree(rng, customers, optimum):
    steps = []

    def grow(depth):
        number = len(steps)
        steps.append(None)
        if depth < 2 and rng.random() < .5:
            low = grow(depth + 1)
            steps[number] = dict(set=rng.sample(customers, rng.randint(1, len(customers))), routes=rng.randint(1, 2), next=[low, grow(depth + 1)])
        else:
            steps[number] = leaf(rng, customers, optimum, depth)
        return number
    grow(0)
    return dict(kind='branches', steps=steps)


def table(rows, other):
    return '(fun v => ' + ' '.join(f'if v = {v} then {x} else' for v, x in rows) + f' {other})'


def lean_prices(e, capacity, demand):
    def need(s):
        return -(-sum(demand[v] for v in s)//capacity)
    cuts = ', '.join(f'⟨{members(s)}, {need(s)}, {y}⟩' for s, y in e['cuts'])
    triples = ', '.join(f'⟨{members(s)}, {members(m)}, 3, {y}⟩' for s, m, y in e.get('triples', []))
    count = 1 + max((i for i, _ in e.get('branches', [])), default=-1)
    sides = [sum(y for i, y in e.get('branches', []) if i == k) for k in range(count)]
    return (f'(⟨{e["scale"]}, {table(e["pi"], 0)}, [{cuts}], [{triples}], {sides}⟩ : Evidence) '
            + table([(v, members(us)) for v, us in e['near']], 'fun _ => false'))


def lean_leaf(e, capacity, demand):
    prices = lean_prices(e, capacity, demand)
    if e['kind'] == 'ng-routes':
        return f'(Proof.leaf {prices})'
    pool = e['pool']

    def cut(c):
        if len(c) == 1:
            return f'PoolCut.enough {members(c[0])} {-(-sum(demand[v] for v in c[0])//capacity)}'
        return f'PoolCut.rounded {table(list(zip(c[0], c[1])), 0)} {c[2]}'

    def step(number):
        s = pool['steps'][number]
        rest = 'Pool.stop'
        if 'pair' in s:
            rest = f'(Pool.pair {s["pair"][0]} {s["pair"][1]} {step(s["next"][0])} {step(s["next"][1])})'
        elif s.get('next'):
            rest = step(s['next'][0])
        if 'pi' in s:
            cuts = ', '.join(f'({cut(pool["cuts"][i])}, {y})' for i, y in s['cuts'])
            rest = f'(Pool.prices ⟨{table(s["pi"], 0)}, [{cuts}]⟩ {rest})'
        return rest
    return f'(Proof.listed {prices} {e["upper"]} {pool["scale"]} {step(0)})'


def lean_tree(e, capacity, demand, number=0):
    if e['kind'] != 'branches':
        return lean_leaf(e, capacity, demand)
    s = e['steps'][number]
    if 'next' not in s:
        return lean_leaf(s, capacity, demand)
    low, high = (lean_tree(e, capacity, demand, k) for k in s['next'])
    return f'(Proof.split {members(s["set"])} {s["routes"]} {low} {high})'


def given(capacity, points, demand, customers, depot=1):
    back = table([(v, cvrp.distance(points[depot], points[v])) for v in customers], 0)
    dist = table([(a, table([(b, cvrp.distance(points[a], points[b])) for b in customers], 0)) for a in customers], 'fun _ => 0')
    return f'{customers} {table([(v, demand[v]) for v in customers], 0)} {capacity} {dist} {back}', f'{dist} {back}'


def evaluate(commands):
    source = 'import OptimizeProofs.RouteList\nopen OptimizeProofs.RouteBound OptimizeProofs.RoutePricing OptimizeProofs.RouteList\n' + '\n'.join(commands)
    lake = shutil.which('lake') or str(Path.home()/'.elan/bin/lake')
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder)/'Smoke.lean'
        file.write_text(source)
        done = subprocess.run([lake, 'env', 'lean', str(file)], cwd=ROOT/'proofs', env=os.environ, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(done.stdout + done.stderr)
    return re.findall(r'<<(.*?)>>', done.stdout, re.S)


def bound_of(network, evidence, depot=1):
    capacity, points, demand, _ = network
    try:
        return (cvrp.branch_bound if evidence['kind'] == 'branches' else cvrp.route_bound)(capacity, depot, points, demand, evidence)
    except ValueError:
        return None


def random_cases():
    rng, commands, lists, bounds = random.Random(7), [], [], []
    stored = json.loads((ROOT/'tests/tracks/cvrp-equal-lengths.json').read_text())
    while len(lists) < CASES:
        if stored:
            case = stored.pop()
            nodes = case['nodes']
            net = case['capacity'], {v: (x, y) for v, x, y, _ in nodes}, {v: q for v, _, _, q in nodes}, [v for v, *_ in nodes if v != 1]
            side, e = case['side'], case['evidence']
            capacity, points, demand, customers = net
            k = side[1]
        else:
            net = network(rng)
            capacity, points, demand, customers = net
            k = rng.randint(1, 2)
            side = (rng.sample(customers, rng.randint(1, len(customers))), k, rng.random() < .5)
            e = leaf(rng, customers, best(*net), 1)
        if e['kind'] != 'listed-routes':
            continue
        path = ((side[0], 2*k if side[2] else 2*k + 2, -1 if side[2] else 1),)
        Recorded.lists.clear()
        try:
            cvrp.route_bound(capacity, 1, points, demand, e, path)
        except ValueError:
            pass
        if not Recorded.lists:
            continue
        whole, lengths = given(*net)
        prices, sides = lean_prices(e, capacity, demand), f'[⟨{members(side[0])}, {k}, {str(side[2]).lower()}⟩]'
        gap = f'({e["scale"]} * ({e["upper"]} - 1) - ({prices.split(" : Evidence)")[0]} : Evidence)).worth {customers} {sides})'
        commands.append(f'#eval s!"<<{{(candidates (pricesOf {whole} {prices} {sides}) (plain {lengths}) {gap}).map fun r => (r, tour {lengths} r)}}>>"')
        lists.append({frozenset(customers[i] for i in cvrp_bits(m)): c for m, c in Recorded.lists[0].items()})
    while len(bounds) < TREES:
        net = network(rng)
        capacity, points, demand, customers = net
        optimum = best(*net)
        e = tree(rng, customers, optimum)
        checked = bound_of(net, e)
        if checked is None and rng.random() < .9:
            continue
        if checked is not None and checked > optimum:
            raise SystemExit(f'The bound {checked} exceeds the optimum {optimum}: {net} {e}')
        commands.append(f'#eval s!"<<{{(({lean_tree(e, capacity, demand)}).value {given(*net)[0]} [])}}>>"')
        bounds.append((checked, optimum, e))
    return commands, lists, bounds


def cvrp_bits(mask):
    return [i for i in range(mask.bit_length()) if mask >> i & 1]


def number(text):
    m = re.fullmatch(r'\(?some \(?(-?\d+)\)?\)?', text.strip())
    return int(m[1]) if m else None


def main():
    cvrp.Pricing = Recorded
    commands, lists, bounds = random_cases()
    files = sys.argv[1:]
    for file, result in zip(files[::2], files[1::2]):
        capacity, depot, points, demand = cvrp.read(Path(file).read_bytes())
        e = json.loads(Path(result).read_text())['evidence']
        net = capacity, points, demand, sorted(points.keys() - {depot})
        commands.append(f'#eval s!"<<{{(({lean_tree(e, capacity, demand)}).value {given(*net, depot)[0]} [])}}>>"')
        bounds.append((bound_of(net, e, depot), None, e))
    rows = evaluate(commands)
    if len(rows) != len(commands):
        raise SystemExit(f'{len(rows)} answers for {len(commands)} questions')
    routes = 0
    for expected, row in zip(lists, rows):
        found = {}
        for r, c in re.findall(r'\(\[([\d, ]*)\], (-?\d+)\)', row):
            key = frozenset(map(int, r.split(',')))
            found[key] = min(found.get(key, 10**9), int(c))
        if found != expected:
            raise SystemExit(f'Lean lists {found} and Python {expected}')
        routes += len(found)
    for (checked, _, e), row in zip(bounds, rows[len(lists):]):
        if number(row) != checked:
            raise SystemExit(f'Lean proves {row} and Python {checked}: {e}')
    accepted = [b for b in bounds if b[0] is not None]
    leaves = sum(s.get('kind') == 'listed-routes' for _, _, e in accepted for s in e.get('steps', [e]))
    tight = sum(c == o for c, o, _ in accepted)
    if routes < 100 or tight < 5 or leaves < 40 or len(accepted) == len(bounds):
        raise SystemExit(f'Too little variety: {routes} routes, {leaves} lists, {tight} tight bounds')
    print(f'PASS: {len(lists)} lists with {routes} routes agree, {len(accepted)} of {len(bounds)} bounds accepted by both, '
          f'{leaves} from lists, {tight} equal to the optimum')


if __name__ == '__main__':
    main()
