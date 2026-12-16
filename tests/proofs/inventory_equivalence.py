#!/usr/bin/env python3
"""Run the shipped v35 path relaxation and replay against their Lean model."""
from __future__ import annotations

import inspect
import json
from pathlib import Path
import random
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
from advance import stockbound

# Data enters at the same boundary as the Lean theorems, after route extraction.
DRIVER = """
open Lean OptimizeProofs.Inventory OptimizeProofs.PythonInventory

structure Test where
  routes : List (List (Nat × Int × List Int))
  blocked : List Nat
  pairs : List (Nat × Nat)
  value : Option Int
  ids : List Nat
  replayed : Option Int
  charged : Nat
  deriving FromJson

def route (raw : List (Nat × Int × List Int)) : Route :=
  ⟨raw.map Prod.fst, raw.length,
   ⟨fun j => ((raw.lookup j).getD (0, [])).1,
    fun j t => ((raw.lookup j).getD (0, [])).2[t]?.getD 0⟩⟩

def tree : List (Nat × Nat) → Tree (fun _ => 0)
  | [] => .leaf
  | (a, b) :: more =>
    if h : a ≠ b then .split a b h rfl (tree more) .leaf else .leaf

def checkAll (input : String) : Except String Unit := do
  let tests : List Test ← fromJson? (← Json.parse input)
  for t in tests, i in [:tests.length] do
    let rs := t.routes.map route
    let ids := rs.flatMap Route.sources
    let answer := relaxation rs t.blocked
    unless answer == (t.value, t.ids) do throw s!"relaxation disagreement in case {i}"
    unless listRelaxation t.blocked rs == answer do throw s!"schedule disagreement in case {i}"
    let root := tree t.pairs
    unless replayStack rs ids root == t.replayed do throw s!"replay disagreement in case {i}"
    if t.replayed.isSome then
      unless work rs root [] == t.charged do throw s!"work disagreement in case {i}"
      unless stackLoop rs ids 1001 t.charged [(root, [])] [] == t.replayed do
        throw s!"exact budget disagreement in case {i}"
      unless (stackLoop rs ids 1001 (t.charged-1) [(root, [])] []).isNone do
        throw s!"excess work accepted in case {i}"
"""


def case(rng, index):
    sizes = [2] if index < 4 else [rng.randint(2, 6) for _ in range(rng.randint(1, 3))]
    n = sum(sizes)
    gates = rng.sample(range(n, n + 400), n)
    if index == 0:
        gates = [3, 2]  # With equal prices Python chooses the smaller bit mask.
    private = dict(enumerate(gates))
    prices = [0] * (n + 400)
    for j in (*range(n), *gates):
        prices[j] = 0 if index == 0 else rng.randrange(8)
    if index == 3:
        prices[0] = 10**20
    demand = {j: rng.randint(1, 30) for j in range(n)}
    start, edges = 0, {}
    for size in sizes:
        for j in range(start, start + size - 1):
            for e in ((j, j + 1), (j + 1, j)):
                edges[e] = len(prices)
                prices.append(0 if index == 0 else rng.randrange(5))
        start += size
    net = (1, prices, demand, private, {}, edges, [(1, dict.fromkeys(gates, 1))])
    _, evaluate = stockbound._paths(net, stockbound._budget())
    routes = inspect.getclosurevars(evaluate).nonlocals['routes']
    blocked = ([] if index == 0 else gates if index == 1 else
               rng.sample(gates, rng.randrange(n + 1)))
    value, ids = evaluate(set(blocked))
    pairs = list(zip(gates[::2], gates[1::2]))[:index % 4]
    if index == 2:
        pairs *= 2  # A blocked source cannot be used at a descendant split.
    if index == 3:
        pairs = [(999, gates[0])]
    node = []
    for a, b in reversed(pairs):
        node = [str(a), str(b), node, []]
    charged = 0
    budget = stockbound._budget()

    def spend(count):
        nonlocal charged
        budget(count)
        charged += count

    try:
        replayed = stockbound._replay(net, node, spend)
    except ValueError:
        replayed = None
    routes = [[(j, (fee, prices)) for j, fee, prices in path] for path in routes]
    return dict(routes=routes, blocked=blocked, pairs=pairs, value=value, ids=ids,
                replayed=replayed, charged=charged)


def main():
    rng = random.Random(3582)
    cases = [case(rng, i) for i in range(96)]
    assert cases[0]['ids'] == [2] and cases[1]['value'] is None
    assert cases[2]['replayed'] is None and cases[3]['replayed'] is None
    data = json.dumps(cases, separators=(',', ':'))
    program = 'import Lean.Data.Json\nimport OptimizeProofs.PythonInventory\n' + DRIVER
    program += f'#eval IO.ofExcept (checkAll {json.dumps(data)})\n'
    subprocess.run(['lake', 'env', 'lean', '--stdin'], cwd=ROOT / 'proofs',
                   text=True, input=program, check=True, timeout=60)
    print(f'PASS: {len(cases)} production inventory relaxations, picks, work charges and conflict replays match Lean')


if __name__ == '__main__':
    main()
