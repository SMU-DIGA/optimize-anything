#!/usr/bin/env python3
"""Check batched target exclusion in Lean, by enumeration and optionally via OA_BIN."""
from fractions import Fraction
from itertools import product
import json
import os
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
from advance import batch55, core54

SCALE = core54.SCALE
DRIVER = """
import Lean.Data.Json
import OptimizeProofs.BatchBound
open Lean OptimizeProofs.ReducedCore OptimizeProofs.BatchBound

structure Test where
  columns : List (Int × List Int)
  capacities : List Int
  weights : List Int
  prices : List (List Int)
  target : Int
  width : Nat
  depth : Nat
  scale : Int
  deriving FromJson

def vector (xs : List Int) : Vector := fun i => xs[i]?.getD 0

def answer (t : Test) : Json :=
  let p : Prices := ⟨t.capacities.length, vector t.capacities, vector t.weights, t.scale⟩
  let items : List Item := t.columns.map fun x => ⟨x.1, vector x.2⟩
  let extra := t.prices.map vector
  let sorted := orderedItems p items
  let core := sorted.take t.width
  let tail := sorted.drop t.width
  let tree := index core t.depth
  let tails := choices p core tail t.target
  let count := work p extra core tail t.target tree
  let tests := tails.map (fun ys =>
    let n := OptimizeProofs.BatchBound.visits p core tail t.target ys tree
    let replay := run p core tail t.target ys tree
    (ys, (skip p extra core tail t.target ys, (n, replay n == some 0))))
  let check := OptimizeProofs.BatchBound.certify p extra items t.target t.width t.depth
  let accept := [check tails.length count, check (tails.length-1) count,
                 check tails.length (count-1)]
  Json.mkObj [("tests", toJson tests), ("nodes", toJson count), ("accept", toJson accept)]

def main (args : List String) : IO Unit := do
  let raw ← IO.FS.readFile args.head!
  let ts : List Test ← IO.ofExcept <| fromJson? (← IO.ofExcept (Json.parse raw))
  IO.println (toJson (ts.map answer)).compress
"""


def instances():
    # Exact zero loss, multipliers straddling the scaled profit, and a fixed
    # tail rejected by one price despite a profitable completion on another.
    for y in (0, SCALE-1, SCALE, SCALE+1):
        for width, depth in ((1, 0), (4, 1), (7, 7)):
            yield [(1, [1])]*7, [3], [y], [[SCALE], [0]], width, depth
    yield [(3, [1]), (100, [10])], [1], [0], [[10*SCALE]], 1, 1
    yield [(10**9, [10**9, 0]), (0, [0, 0]), (10**9, [1, 10**9])], [10**9, 0], \
          [10**9, 10**9], [], 2, 2
    rng = Random(55)
    for _ in range(90):
        n, m = rng.randint(2, 8), rng.randint(1, 4)
        columns = [(rng.randrange(12), [rng.randrange(7) for _ in range(m)]) for _ in range(n)]
        capacities = [rng.randrange(3*n+1) for _ in range(m)]
        def prices():
            return [rng.choice([0, SCALE, rng.randrange(2*SCALE)]) for _ in range(m)]
        width = rng.randint(1, n)
        yield columns, capacities, prices(), [prices() for _ in range(rng.randrange(4))], \
              width, rng.randrange(width+1)


def dot(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


def independent(columns, capacities, weights, prices, width, depth, counts):
    """Enumerate the whole cube and derive the node counts independently."""
    rows = range(len(capacities))
    n = len(columns)

    def totals(ids, bits):
        selected = [columns[j] for j, b in zip(ids, bits, strict=True) if b]
        return sum(c for c, _ in selected), [sum(a[i] for _, a in selected) for i in rows]

    def feasible(load):
        return all(load[i] <= capacities[i] for i in rows)

    full = [totals(range(n), bits) for bits in product((False, True), repeat=n)]
    best = max(c for c, load in full if feasible(load))
    reduced = [SCALE*c-dot(weights, a) for c, a in columns]
    upper = dot(weights, capacities) + sum(max(0, r) for r in reduced)
    order = sorted(range(n), key=lambda j: abs(reduced[j]))
    core, tail = order[:width], order[width:]

    def loss(ids, bits):
        return sum(abs(reduced[j]) for j, b in zip(ids, bits, strict=True)
                   if b != (reduced[j] > 0))

    members = [(*totals(core, x), loss(core, x)) for x in product((False, True), repeat=width)]

    def nodes(group, d, remaining, needed, budget):
        low = [min(a[i] for _, a, _ in group) for i in rows]
        high = [max(a[i] for _, a, _ in group) for i in rows]
        minimum = min(p for _, _, p in group)
        slack = sum(weights[i] * max(0, remaining[i]-high[i]) for i in rows)
        if any(remaining[i] < low[i] for i in rows) or max(c for c, _, _ in group) < needed:
            return 1
        if minimum + slack > budget:
            if minimum <= budget and len(group) > 1:
                counts['slack'] += 1
            return 1
        if not d or len(group) == 1:
            return 1
        middle = len(group)//2
        return 1 + sum(nodes(part, d-1, remaining, needed, budget)
                       for part in (group[:middle], group[middle:]))

    for target in sorted({1, max(1, best), best+1, best+2}):
        tests = []
        work = 0
        for ys in product((False, True), repeat=len(tail)):
            budget = upper - SCALE*target - loss(tail, ys)
            if budget < 0:
                continue
            gain, load = totals(tail, ys)
            remaining = [capacities[i]-load[i] for i in rows]
            needed = target-gain
            absent = not any(c >= needed and all(a[i] <= remaining[i] for i in rows)
                             for c, a, _ in members)
            # Independently maximize each priced relaxation over the core.
            skip = any(max(SCALE*c - dot(y, a) for c, a, _ in members)
                       + dot(y, remaining) < SCALE*needed for y in prices)
            assert not skip or absent
            visits = nodes(members, depth, remaining, needed, budget)
            tests.append([list(ys), [skip, [visits, absent]]])
            counts['skips'] += skip
            work += 0 if skip else visits
        excluded = best < target
        assert excluded == all(test[1][1][1] for test in tests)
        case = dict(columns=columns, capacities=capacities, weights=weights, prices=prices,
                    target=target, width=width, depth=depth, scale=SCALE)
        expected = dict(tests=tests, nodes=work,
                        accept=[excluded, excluded and not tests, excluded and not work])
        if batch55.EXECUTABLE:
            check_cli(case, expected, best, totals, feasible)
        yield case, expected


def check_cli(t, expected, best, totals, feasible):
    columns, capacity = t['columns'], t['capacities']
    n = len(columns)
    model = dict(cost=[-c for c, _ in columns], offset=Fraction(-5, 7),
                 lower=[0]*n, upper=[1]*n, integer=[True]*n,
                 rows=[(None, {j: a[i] for j, (_, a) in enumerate(columns) if a[i]}, b)
                       for i, b in enumerate(capacity)])
    cert = dict(kind='batch_core', weights=list(map(str, t['weights'])),
                width=str(t['width']), target=str(t['target']))
    if t['prices']:
        cert['prices'] = [list(map(str, y)) for y in t['prices']]
    # Also require a real profitable witness on rejection, so an unavailable
    # binary or parse error cannot make the negative tests pass.
    report = batch55._run(model, t['weights'], t['prices'], t['width'], t['target'])
    assert report['visits'] == len(expected['tests']), (t, report)
    if t['target'] <= best:
        point = report['point']
        assert len(point) == n and all(x in (0, 1) for x in point)
        gain, load = totals(range(n), point)
        assert feasible(load) and gain == best and report['target'] == best+1
        try:
            batch55.verify(model, cert)
        except ValueError as exc:
            assert 'Profitable completion' in str(exc)
        else:
            raise AssertionError(f'accepted reachable target {t}')
    else:
        assert report['point'] is None and report['target'] == t['target']
        assert report['filtered'] == sum(test[1][0] for test in expected['tests'])
        # The CLI groups at most eight points per leaf and reorders larger
        # batches. Only a common single-leaf layout has identical node work.
        if t['width'] <= 3 and not t['depth']:
            assert report['nodes'] == expected['nodes']
        assert batch55.verify(model, cert) == model['offset'] - (t['target']-1)


def main():
    if os.environ.get('OA_BIN'):
        batch55.EXECUTABLE = str(Path(os.environ['OA_BIN']).resolve(strict=True))
    counts = {'skips': 0, 'slack': 0}
    pairs = [case for args in instances() for case in independent(*args, counts)]
    with TemporaryDirectory() as folder:
        script, inputs = Path(folder)/'BatchReplay.lean', Path(folder)/'cases.json'
        script.write_text(DRIVER)
        inputs.write_text(json.dumps([case for case, _ in pairs]))
        run = subprocess.run(['lake', 'env', 'lean', '--run', script, inputs], text=True,
                             cwd=ROOT/'proofs', capture_output=True, timeout=120)
        if run.returncode:
            raise RuntimeError(run.stdout[:2000] + run.stderr[:800])
        outputs = json.loads(run.stdout)
    tails = 0
    for (case, expected), actual in zip(pairs, outputs, strict=True):
        actual['tests'].sort()
        assert actual == expected, (case, expected, actual)
        tails += len(actual['tests'])
    assert counts['skips'] and counts['slack']
    mode = 'Lean, CLI, enumeration' if batch55.EXECUTABLE else 'Lean, enumeration'
    print(f"PASS: {len(pairs)} targets, {tails} tails, {counts['skips']} price exclusions, "
          f"{counts['slack']} slack exclusions, exact and short limits ({mode})")


if __name__ == '__main__':
    main()
