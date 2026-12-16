#!/usr/bin/env python3
"""Compare executable v42 Lean formulas with the rational certificate checker."""
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
from advance.cover42 import Basis, mir


DRIVER = """
import Lean.Data.Json
import OptimizeProofs.ResidualCover
open Lean OptimizeProofs OptimizeProofs.ResidualCover

abbrev Q := Int × Nat
abbrev Input := Q × Q × List (Q × Bool × Nat)
def readQ (q : Q) : Rat := (q.1 : Rat) / (q.2 : Rat)
def writeQ (v : Rat) : Q := (v.num, v.den)

def transform (input : Input) : Option (Q × List Q) := do
  let (step, d, gates) := input
  let δ := readQ step
  let n := gates.length
  let g : Nat → Orientation := fun i =>
    let (_, b, u) := gates[i]?.getD ((0, 1), false, 0)
    ⟨b, u⟩
  let t : Nat → ResidualCover.Term := fun i =>
    let (a, _, _) := gates[i]?.getD ((0, 1), false, 0)
    ⟨0, readQ a, 0, 0⟩
  let D := demand n g t (readQ d)
  guard (0 < δ && 0 < residue δ D)
  let row := fun i => expanded (g i) (t i) δ (residue δ D)
  let R := rhs δ D - qsum n (fun i => (row i).2)
  return (writeQ R, (List.range n).map (fun i => writeQ (row i).1))

def answers (input : String) : Except String String := do
  let tests : List Input ← fromJson? (← Json.parse input)
  return (toJson (tests.map transform)).compress
"""


def wire(x):
    return [x.numerator, x.denominator]


def problem(delta, d, a, caps=(), reflected=()):
    return [wire(delta), [wire(d), [[wire(c), [j in reflected, caps[j] if caps else 0]]
                                  for j, c in enumerate(a)]]]


def plain():
    # Steps include invalid divisors, exact multiples, and rational residues.
    for delta, i, j in product((F(-1), F(0), F(1, 2), F(1), F(5, 4), F(7, 3), F(9)),
                               range(-8, 9), range(-6, 7)):
        d = F(i, 3)
        a = [F(j, 2), F(2*j+1, 3), F(5-j, 4)]
        try:
            cut, b = mir(dict(enumerate(a)), d, delta)
        except ValueError:
            yield problem(delta, d, a), None
            continue
        # At fixed integer choices the smallest admissible continuous slack
        # is the hardest test of the inequality. All larger slacks follow.
        for y in product(range(3), repeat=3):
            slack = max(0, d - sum(c*v for c, v in zip(a, y, strict=True)))
            assert b <= slack + sum(c*y[k] for k, c in cut.items())
        yield problem(delta, d, a), [wire(b), [wire(cut.get(k, 0)) for k in range(3)]]


def linked():
    # Two gates, two linked flows (one with a tighter fixed cap), a flow
    # taken at its cap, and one free nonnegative contribution. The last
    # two rows aggregate with opposite signs to recover the original row.
    for c, e, f, flip, step, i in product((-3, 2), (-2, 3), (-1, 1),
                                          ([], [0], [1], [0, 1]),
                                          (F(2, 3), F(7, 4), F(3)), range(1, 6)):
        d, u = F(i, 3), F(5, 2)
        m, n = F(5, 3), F(1)
        p = dict(cost=[1]*6, integer=[True, True] + [False]*4,
                 lower=[0]*6, upper=[F(7, 2), F(9, 2), None, n, u, None],
                 rows=[(None, {2: 3, 0: -5}, 0), (None, {3: 3, 1: -4}, 0),
                       (d+1, {0: 1, 1: -1, 2: c, 3: e, 4: f, 5: 3}, None),
                       (None, {5: 1}, 1)])
        basis = Basis(p)
        gates = [1+c*m, -1+e*n]
        payload = problem(step, d-f*u, gates, (3, 4), flip)
        try:
            rhs, row, _ = basis.derive([['-4', '3'], ['2', '3'], ['4'], list(map(str, flip)),
                                        str(step)])
        except ValueError:
            yield payload, None
            continue
        # Remove the independent linear slack so Lean can check the gate
        # coefficients and RHS after both reflections in isolation.
        assert [row.get(k, 0) for k in range(2, 6)] == [min(c, 0), min(e, 0), min(f, 0), 2]
        coeffs = [row.get(0, 0) + min(0, c)*m, row.get(1, 0) + min(0, e)*n]
        yield payload, [wire(rhs - min(0, f)*u), list(map(wire, coeffs))]


def main():
    raw, projected = list(plain()), list(linked())
    cases = raw + projected
    inputs = json.dumps([t for t, _ in cases], separators=(',', ':'))
    driver = DRIVER + f'#eval do IO.println (← IO.ofExcept (answers {json.dumps(inputs)}))\n'
    run = subprocess.run(['lake', 'env', 'lean', '--stdin'], cwd=ROOT / 'proofs',
                         text=True, input=driver, stdout=subprocess.PIPE, timeout=60)
    if run.returncode:
        raise RuntimeError(run.stdout[:2000])
    for (case, python), lean in zip(cases, json.loads(run.stdout), strict=True):
        assert python == lean, (case, python, lean)
    valid = sum(out is not None for _, out in cases)
    assignments = 27 * sum(out is not None for _, out in raw)
    print(f'PASS: {len(raw)} MIR and {len(projected)} projected rows, '
          f'{valid} cuts, {assignments} integer assignments')


if __name__ == '__main__':
    main()
