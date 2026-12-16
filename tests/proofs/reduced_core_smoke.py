#!/usr/bin/env python3
"""Compare Lean, production bit masks and exact enumeration on tiny packings."""
from bisect import bisect_right
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/rsi'))
from advance import core54

DRIVER = """
import Lean.Data.Json
import OptimizeProofs.ReducedCore
open Lean OptimizeProofs.ReducedCore

structure Test where
  columns : List (Int × List Int)
  capacities : List Int
  prices : List Int
  scale : Int
  target : Int
  width : Nat
  deriving FromJson

def vector (xs : List Int) : Vector := fun i => xs[i]?.getD 0

def answer (t : Test) : Json :=
  let p : Prices := ⟨t.capacities.length, vector t.capacities, vector t.prices, t.scale⟩
  let items : List Item := t.columns.map fun x => ⟨x.1, vector x.2⟩
  let sorted := orderedItems p items
  let core := sorted.take t.width
  let tail := sorted.drop t.width
  let choices := tails p tail (budget p core tail t.target)
  let ranks := ((assignments core.length).map List.reverse).mergeSort
    (fun a b => decide (profit core b ≤ profit core a))
  let tests := choices.map (fun ys =>
    (ys, (loss p tail ys, query p core tail ranks t.target ys)))
  let enough := certify p items t.target t.width choices.length
  let short := certify p items t.target t.width (choices.length - 1)
  Json.mkObj [("ceiling", toJson (ceiling p items)), ("ranks", toJson ranks),
              ("tests", toJson tests), ("accept", toJson [enough, short])]

def main (args : List String) : IO Unit := do
  let raw ← IO.FS.readFile args.head!
  let ts : List Test ← IO.ofExcept <| fromJson? (← IO.ofExcept (Json.parse raw))
  IO.println (toJson (ts.map answer)).compress
"""


def instances():
    # Zero budget, all penalties zero, equal ranks, and a fractional price
    # on either side of an integral boundary.
    scale = core54.SCALE
    for price in (0, scale-1, scale, scale+1):
        for width in (1, 3, 7):
            yield [(1,[1])]*7, [3], [price], width
    yield [(10**9,[10**9,0]), (0,[0,0]), (10**9,[1,10**9])], [10**9,0], [10**15,10**15], 1
    rng = Random(54)
    for _ in range(120):
        n, m = rng.randint(1,7), rng.randint(1,4)
        yield ([(rng.randrange(12), [rng.randrange(7) for _ in range(m)]) for _ in range(n)],
               [rng.randrange(3*n+1) for _ in range(m)],
               [rng.choice([0, scale, rng.randrange(2*scale)]) for _ in range(m)], rng.randint(1,n))


def independent(columns, cap, prices, width):
    """Compute all profits and feasibility without using the two checkers."""
    n = len(columns)
    rows = range(len(cap))
    best = 0
    for x in product((False, True), repeat=n):
        selected = [col for col, take in zip(columns,x) if take]
        if all(sum(a[i] for _,a in selected) <= cap[i] for i in rows):
            best = max(best, sum(c for c,_ in selected))
    p = dict(cost=[-c for c,_ in columns], offset=Fraction(-5,7),
             lower=[0]*n, upper=[1]*n, integer=[True]*n,
             rows=[(None, {j:a[i] for j,(_,a) in enumerate(columns) if a[i]}, cap[i]) for i in rows])
    scale = core54.SCALE
    reduced = [scale*c-sum(prices[i]*a[i] for i in rows) for c,a in columns]
    upper = sum(cap[i]*prices[i] for i in rows)+sum(max(r,0) for r in reduced)
    order = sorted(range(n), key=lambda j: abs(reduced[j]))
    core, tail = order[:width], order[width:]
    check_upper, check_core, profits, weights, *_ = core54.partition(p, prices, width)
    assert upper == check_upper and core == check_core
    masks = core54.Masks(profits, weights)

    def totals(ids, xs):
        on = [columns[j] for j,x in zip(ids,xs,strict=True) if x]
        return sum(c for c,_ in on), [sum(a[i] for _,a in on) for i in rows]

    assignments = [list(reversed(x)) for x in product((False, True), repeat=width)]
    parts = [totals(core, xs) for xs in assignments]
    ranks = sorted(range(len(parts)), key=lambda k: -parts[k][0])
    assert masks.order == ranks
    for target in sorted({max(1,best), best+1, best+2}):
        tests = []
        for xs in product((False,True), repeat=n-width):
            loss = sum(abs(reduced[j]) for j,take in zip(tail,xs) if take != (reduced[j]>0))
            if loss > upper-scale*target:
                continue
            gain, used = totals(tail,xs)
            needed, slack = target-gain, [cap[i]-used[i] for i in rows]
            bits = sum(1 << rank for rank,k in enumerate(ranks)
                       if parts[k][0] >= needed and all(parts[k][1][i] <= slack[i] for i in rows))
            actual = (1 << bisect_right(masks.cost, -needed))-1
            for (limits, table), available in zip(masks.limits, slack, strict=True):
                actual &= table[bisect_right(limits, available)]
            assert bits == actual
            k = ranks[(bits & -bits).bit_length()-1] if bits else None
            assert masks.best(slack, needed) == (None if k is None else (parts[k][0], k))
            tests.append([list(xs), [loss,bits]])

        cert = dict(kind='binary_core',weights=list(map(str, prices)),width=str(width),target=str(target))
        accept = []
        for limit in (len(tests), max(0,len(tests)-1)):
            expected = best < target and limit >= len(tests)
            with patch.object(core54, 'MAX_VISITS', limit):
                try:
                    bound = core54.verify(p,cert)
                except ValueError:
                    assert not expected
                else:
                    assert expected and bound == p['offset'] - (target-1)
            accept.append(expected)
        yield (dict(columns=columns, capacities=cap, prices=prices, scale=scale,
                    target=target, width=width),
               dict(ceiling=upper, ranks=[assignments[k] for k in ranks], tests=tests, accept=accept))


def main():
    pairs = [case for args in instances() for case in independent(*args)]
    with TemporaryDirectory() as folder:
        script = Path(folder)/'ReducedCoreReplay.lean'
        script.write_text(DRIVER)
        inputs = Path(folder)/'cases.json'
        inputs.write_text(json.dumps([t for t,_ in pairs]))
        run = subprocess.run(['lake','env','lean','--run',script,inputs], text=True,
                             cwd=ROOT/'proofs', capture_output=True, timeout=120)
        if run.returncode:
            raise RuntimeError(run.stdout[:2000] + run.stderr[:800])
        outputs = json.loads(run.stdout)
    masks = 0
    for (case,expected), actual in zip(pairs,outputs,strict=True):
        # Branch orders can differ. Compare every tail exactly once.
        actual['tests'].sort()
        assert expected == actual, (case,expected,actual)
        masks += len(actual['tests'])
    print(f'PASS: {len(pairs)} binary packing targets, {masks} exact completion masks, '
          'full and short visit limits')


if __name__ == '__main__':
    main()
