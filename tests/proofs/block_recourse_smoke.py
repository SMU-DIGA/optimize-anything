#!/usr/bin/env python3
"""Compare v41 Python and Lean decisions to finite oracles, independently of the CLI."""
from fractions import Fraction as F
from importlib.util import find_spec
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
from advance import block41

DRIVER = """
import Lean.Data.Json
import OptimizeProofs.BlockRecourse
open Lean OptimizeProofs.BlockRecourse

abbrev Q := Int × Nat
abbrev Test := Q × Q × Bool × Q × List (Q × Option Q × Option Q)
abbrev Moves := List (List (Int × List Nat))
def readQ (q : Q) : Rat := (q.1 : Rat) / (q.2 : Rat)

def endpoint (t : Test) : Option Q :=
  let (l, u, integral, c, rows) := t
  let rs := rows.flatMap fun (a, lo, hi) =>
    splitRow (readQ a) (lo.map readQ) (hi.map readQ)
  (choose ⟨⟨readQ l, readQ u⟩, integral, readQ c, rs⟩).map fun y => (y.num, y.den)

def paths (input : Moves × List Nat × List Nat) : List (List Nat × Int) :=
  let (moves, lo, hi) := input
  let layers : List (Layer (List Nat)) := moves.map fun step state =>
    step.map fun (c, shift) => ⟨state.zipWith Nat.add shift, (c : Rat), []⟩
  let all := run merge layers [⟨List.replicate lo.length 0, 0, []⟩]
  let kept := all.filter fun x =>
    (lo.zip x.key).all (fun (a,b) => a ≤ b) && (x.key.zip hi).all (fun (a,b) => a ≤ b)
  kept.map fun x => (x.key, x.cost.num)

def answers (input : String) : Except String String := do
  let tests : List Test × List (Moves × List Nat × List Nat) ← fromJson? (← Json.parse input)
  return (toJson (tests.1.map endpoint, tests.2.map paths)).compress
"""


def columns():
    for integer, c, a, l, u in product((False, True), (-3, 0, 2), (-4, -1, 0, 1, 3),
                                       (None, -6, -1, 0, 1, 3), (None, -2, 0, 1, 4, 7)):
        for extra in ([], [(F(-3, 4), F(-5, 4), F(8, 5)), (F(1), None, F(7, 6))]):
            yield F(-11, 4), F(16, 5), integer, F(c, 2), [(F(a, 3), l, u), *extra]


def oracle(lo, hi, integral, cost, rows):
    # A bounded linear objective attains its minimum on a boundary.
    candidates = (range(-3, 5) if integral else
                  [lo, hi, *(F(b, a) for a, l, u in rows if a for b in (l, u) if b is not None)])
    valid = (x for x in candidates if lo <= x <= hi and all(
        (l is None or l <= a*x) and (u is None or a*x <= u) for a, l, u in rows))
    return min(valid, key=lambda x: (cost*x, x), default=None)


def tables():
    for seed in range(36):
        # Colliding shifts, negative costs, tied minima and empty terminal boxes.
        moves = [[(((seed + 2*k + 3*j) % 11)-5, ((j+k) % 2, (k*j+seed) % 3))
                  for j in range(3)] for k in range(3+seed % 4)]
        yield moves, (seed % 4, seed % 5), (3+seed % 3, 4+seed % 4)


def activity(steps, path):
    chosen = [step[j] for step, j in zip(steps, path, strict=True)]
    return sum(c for c, _ in chosen), tuple(map(sum, zip(*(d for _, d in chosen), strict=True)))


def exhaustive(steps, lower, upper):
    result = {}
    for path in product(*(range(len(step)) for step in steps)):
        cost, key = activity(steps, path)
        if all(lo <= a <= hi for lo, a, hi in zip(lower, key, upper, strict=True)):
            result[key] = min(cost, result.get(key, cost))
    return result


def production(steps, lower, upper, dense):
    # Two inert axes force the standard-library sparse path in the offline job.
    pad = () if dense else (0, 0)
    padded = [[(c, d+pad) for c, d in step] for step in steps]
    result = {}
    for cost, path, state in block41._paths(
            padded, lower+pad, upper+pad, float('inf'), {'layers': 0}, True):
        assert activity(padded, path) == (cost, state)
        assert state[:2] not in result
        result[state[:2]] = cost
    return result


def wire(x):
    if x is None:
        return None
    return [x.numerator, x.denominator]


def main():
    tests, blocks = list(columns()), list(tables())
    # Lean nested products use a right-associated pair representation.
    packed = []
    for lo, hi, flag, cost, rows in tests:
        restrictions = [(wire(a), (wire(l), wire(u))) for a, l, u in rows]
        packed.append((wire(lo), (wire(hi), (flag, (wire(cost), restrictions)))))
    data = json.dumps([packed, [(m, (l, u)) for m, l, u in blocks]], separators=(',', ':'))
    program = DRIVER + f'#eval do IO.println (← IO.ofExcept (answers {json.dumps(data)}))\n'
    run = subprocess.run(['lake', 'env', 'lean', '--stdin'], cwd=ROOT / 'proofs',
                         text=True, input=program, stdout=subprocess.PIPE, timeout=60)
    if run.returncode:
        raise RuntimeError(run.stdout[:1500])
    responses, results = json.loads(run.stdout)
    for case, lean in zip(tests, responses, strict=True):
        python = block41.endpoint(*case)
        expected = oracle(*case)
        assert wire(python) == lean == wire(expected), (case, python, lean, expected)
    dense = find_spec('numpy') is not None
    states = 0
    for case, lean in zip(blocks, results, strict=True):
        exact = exhaustive(*case)
        assert len(lean) == len(exact)
        assert {tuple(k): v for k, v in lean} == exact == production(*case, False)
        if dense:
            assert exact == production(*case, True)
        states += len(exact)
    mode = 'sparse and dense' if dense else 'sparse'
    print(f'PASS: {len(tests)} endpoints and {states} states in {len(blocks)} {mode} tables')


if __name__ == '__main__':
    main()
