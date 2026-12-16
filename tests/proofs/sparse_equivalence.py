#!/usr/bin/env python3
"""Differential regressions for the exact MPS routines and their Lean semantics.

Run after the proof build. Lean receives decoded exact rationals, separate
from the model parser and certificate wire format.
"""
from collections import Counter
from fractions import Fraction as F
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
PROOFS = ROOT / 'proofs'
sys.path.insert(0, str(ROOT / 'tools/rsi'))

from milp import verify


DRIVER = '''
open Lean OptimizeProofs.PythonSparse

abbrev Q := Int × Int

structure InputColumn where
  cost : Q
  lo : Option Q
  hi : Option Q
  discrete : Bool
  deriving FromJson

structure InputRow where
  lo : Option Q
  terms : List (Nat × Q)
  hi : Option Q
  deriving FromJson

structure Case where
  cols : List InputColumn
  rows : List InputRow
  offset : Q
  point : List Q
  prices : List Q
  lower : Q
  deriving FromJson

def rat (r : Q) := Rat.divInt r.1 r.2

def failure : Failure → String
  | .vector => "Expected exact vector of model dimension"
  | .domain => "Outside domain"
  | .fractional => "Fractional integer"
  | .row => "Row violation"

def exact (v : Rat) : String := s!"{v.num}/{v.den}"

def evaluate (s : Case) : List String :=
  let p : Problem := {
    cols := s.cols.map fun c => ⟨rat c.cost, c.lo.map rat, c.hi.map rat, c.discrete⟩
    rows := s.rows.map fun r =>
      ⟨r.lo.map rat, r.terms.map (fun t => (t.1, rat t.2)), r.hi.map rat⟩
    offset := rat s.offset
  }
  let point := match OptimizeProofs.FromPython.objectiveResult p (s.point.map rat) with
    | .error e => failure e
    | .ok v => exact v
  let price := match OptimizeProofs.FromPython.boundResult p (s.prices.map rat) with
    | .error e => failure e
    | .ok none => "None"
    | .ok (some v) => exact v
  [point, price, exact (OptimizeProofs.FromPython.lattice p (rat s.lower))]

def main : IO Unit := do
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    match Json.parse line >>= fromJson? (α := Case) with
    | .ok s => IO.println (toJson (evaluate s)).compress
    | .error e => throw (IO.userError e)
'''


def fraction(v):
    return None if v is None else (v.numerator, v.denominator)


def encode(p, x, prices, lower):
    cols = [dict(cost=fraction(c), lo=fraction(lo), hi=fraction(hi), discrete=d)
            for c, lo, hi, d in zip(p['cost'], p['lower'], p['upper'], p['integer'], strict=True)]
    rows = [dict(lo=fraction(lo), terms=[(j, fraction(v)) for j, v in row.items()],
                 hi=fraction(hi)) for lo, row, hi in p['rows']]
    return dict(cols=cols, rows=rows, offset=fraction(p['offset']),
                point=list(map(fraction, x)), prices=list(map(fraction, prices)),
                lower=fraction(lower))


def observe(function, p, witness):
    try:
        value = function(p, witness)
    except ValueError as e:
        return str(e)
    return 'None' if value is None else f'{value.numerator}/{value.denominator}'


def cases():
    # Zero price, sign-selected missing endpoints, exact cancellation, and
    # fractional lattice rounding with a nonzero offset.
    p = dict(cost=[F(2, 3), F(-4, 5)], integer=[True, True], offset=F(-7, 11),
             lower=[None, -1], upper=[3, None],
             rows=[(F(1, 2), {1: F(-4, 5), 0: F(2, 3)}, None)])
    for x in ([1, 0], [4, 0], [0, 0], [F(3, 2), -2], [1], []):
        for prices in ([], [0], [1], [-1], [2], [1, 1]):
            yield p, x, prices, F(-13, 17)
    p = dict(cost=[F(0)], integer=[False], offset=F(2**160, 37), lower=[None],
             upper=[None], rows=[(None, {}, None)])
    yield p, [F(1, 10**51)], [0], -1
    yield p, [0], [-1], 2**180

    rng = random.Random(15837)

    def q():
        n = rng.randint(-12, 12)
        return n if rng.randrange(4) == 0 else F(n, rng.randint(1, 7))

    for trial in range(320):
        n, m = rng.randrange(1, 11), rng.randrange(8)
        flags = [trial % 3 == 0 or rng.choice((True, False)) for _ in range(n)]
        point = [rng.randint(-5, 5) if d else q() for d in flags]

        def interval(v):
            return (None if rng.randrange(7) == 0 else v - abs(q()),
                    None if rng.randrange(7) == 0 else v + abs(q()))

        boxes = [interval(v) for v in point]
        rows = []
        for _ in range(m):
            row = {j: q() for j in rng.sample(range(n), k=rng.randrange(n + 1))}
            lo, hi = interval(sum(a * point[j] for j, a in row.items()))
            rows.append((lo, row, hi))
        p = dict(cost=[q() for _ in flags], lower=[b[0] for b in boxes],
                 upper=[b[1] for b in boxes], integer=flags, offset=q(), rows=rows)
        prices = [q() for _ in rows]
        yield p, point, prices, q()
        yield p, [q() for _ in flags], [0] * m, q()


def main():
    inputs, expected = [], []
    for p, x, y, lower in cases():
        inputs.append(encode(p, x, y, lower))
        expected.append([observe(verify.objective, p, x), observe(verify.bound, p, y),
                         observe(verify.lattice, p, lower)])
    with tempfile.TemporaryDirectory(prefix='oa-sparse-') as temporary:
        driver = Path(temporary, 'Sparse.lean')
        driver.write_text('import Lean.Data.Json\nimport OptimizeProofs.FromPython\n' + DRIVER)
        result = subprocess.run(['lake', 'env', 'lean', '--run', str(driver)], cwd=PROOFS,
                                check=True, text=True, stdout=subprocess.PIPE, timeout=90,
                                input=''.join(json.dumps(row) + '\n' for row in inputs))
    outputs = result.stdout.splitlines()
    assert len(outputs) == len(inputs), result.stdout[:500]
    for sample, want, line in zip(inputs, expected, outputs, strict=True):
        assert json.loads(line) == want, (sample, want, line)
    errors = Counter(v for r in expected for v in r if '/' not in v)
    assert set(errors) == {'None', 'Outside domain', 'Fractional integer',
                           'Expected exact vector of model dimension', 'Row violation'}
    print(f'PASS: {len(inputs)} exact sparse probes match Python, including {dict(errors)}')


if __name__ == '__main__':
    main()
