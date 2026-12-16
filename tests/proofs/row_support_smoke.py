#!/usr/bin/env python3
"""Differential test of v40 row support and certificate replay, not a program proof."""
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
from advance import rowproof40, support40

DRIVER = """
import Lean.Data.Json
import OptimizeProofs.RowSupport
open Lean OptimizeProofs.RowSupport

def answers (input : String) : Except String String := do
  let tests : List (List (Nat × Nat) × Int) ← fromJson? (← Json.parse input)
  let results := tests.map fun (counts, d) =>
    let xs : List Item := counts.map fun (w, u) => ⟨w, u⟩
    let t := d.toNat
    let packed := d >= 0 && (bits t (pack t xs)).testBit t
    [possible false xs d, possible true xs d, packed]
  return (toJson results).compress
"""


def cases():
    # Signed rational rows with nonintegral bounds. Their normalized weights
    # are 4, 6 and either 8 or 9. Test both parities and every demand from
    # -1 through the largest capacity + 1, including zero-width domains.
    for u, v, w in product(range(6), range(6), (8, 9)):
        counts = {4: u, 6: v, w: 1}
        solutions = {}
        for x, y, z in product(range(-2, u-1), range(1, v+2), range(2)):
            solutions.setdefault(4*x - 6*y - w*z, set()).add(z)
        row = {0: F(1, 3), 1: F(-1, 2), 2: F(-w, 12)}
        for demand in range(-1, 61):
            rhs = min(solutions) + demand
            p = dict(integer=[True]*3, lower=[F(-7, 3), F(1, 2), F(-1, 4)],
                     upper=[u-F(5, 3), v+F(3, 2), F(5, 4)],
                     rows=[(F(rhs, 12), row, F(rhs, 12))])
            bits = solutions.get(rhs, set())
            forced = [(2, next(iter(bits)))] if len(bits) == 1 else []
            yield counts, demand, p, forced if bits else None

    # The missing residue in separation_family survives the gcd test.
    # Search merges equal weights while replay receives individual columns.
    for k in range(108):
        counts = {2: 1, 3: 2, 5: 2, 19: 2*k}
        demand = 9 + 19*k
        weights = [2, 3, 3, 5, 5] + [19]*(2*k)
        n = len(weights)
        p = dict(integer=[True]*n, lower=[0]*n, upper=[1]*n,
                 rows=[(demand, dict(enumerate(weights)), demand)])
        yield counts, demand, p, None


def main():
    tests = list(cases())
    data = json.dumps([(list(c.items()), d) for c, d, _, _ in tests], separators=(',', ':'))
    program = DRIVER + f'#eval do IO.println (← IO.ofExcept (answers {json.dumps(data)}))\n'
    result = subprocess.run(['lake', 'env', 'lean', '--stdin'], cwd=ROOT / 'proofs',
                            text=True, input=program, stdout=subprocess.PIPE, timeout=60)
    if result.returncode:
        raise RuntimeError(result.stdout)
    for (counts, d, p, expected), lean in zip(tests, json.loads(result.stdout), strict=True):
        # These inputs fit both budgets, so a full query must decide support.
        full = support40.possible(counts, d)
        gcd = support40.possible(counts, d, 'gcd')
        compiled = support40.compile_row(p, *p['rows'][0])
        filtered = support40.filter_row(compiled, {})
        try:
            excluded = rowproof40.verify(p, dict(kind='equality_support', trail=[], row='0'))
        except ValueError:
            excluded = False
        assert lean == [full, gcd, not excluded], (counts, d, lean, full, gcd, excluded)
        assert full == (expected is not None) == (not excluded), (counts, d, expected)
        assert filtered == expected, (counts, d, filtered, expected)
        if 19 in counts:
            assert gcd and support40.filter_row(compiled, {}, 'gcd') == [], (counts, d)
    print(f'PASS: {len(tests)} rows agree on Lean and Python support, gcd filtering and packed replay')


if __name__ == '__main__':
    main()
