#!/usr/bin/env python3
"""Compare exact cover in Lean, Python, exhaustive search and optionally OA_BIN."""
from fractions import Fraction as F
from itertools import product
import json
from math import lcm
import os
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
from advance import cover56

DRIVER = """
import Lean.Data.Json
import OptimizeProofs.Cover56
open Lean OptimizeProofs.Cover56

abbrev Q := Int × Int

structure Test where
  supports : List Nat
  costs : List Q
  prices : List Q
  offset : Q
  targets : List Q
  deriving FromJson

def rat (q : Q) := Rat.divInt q.1 q.2
def pair (q : Rat) := (q.num, q.den)

def answer (t : Test) : Json :=
  let y : Prices := fun i => rat (t.prices[i]?.getD (0, 1))
  let p : Problem := {
    rows := t.prices.length, cols := t.costs.length
    a := fun i j => (t.supports[j]?.getD 0).testBit i
    c := fun j => rat (t.costs[j]?.getD (0, 1))
    offset := rat t.offset
  }
  let residuals := (List.range p.cols).map fun j => pair (reduced p y j)
  let results := t.targets.map fun target => certify p y (p.offset + rat target) (first p)
  Json.mkObj [("lower", toJson (pair (lower p y))), ("residuals", toJson residuals),
              ("excluded", toJson results)]

def main (args : List String) : IO Unit := do
  let raw ← IO.FS.readFile args.head!
  let ts : List Test ← IO.ofExcept <| fromJson? (← IO.ofExcept (Json.parse raw))
  IO.println (toJson (ts.map answer)).compress
"""


def instances():
    # Zero charges do not imply zero cost above the base. One negative
    # residual on these mutually exclusive columns must remain unrealized.
    yield [1, 1], [-2, -3], [0]
    yield [1, 1], [-(1 << 62)]*2, [0]
    yield [1, 2, 3, 3], [F(-5, 2), F(1, 3), F(-3, 2), F(-7, 3)], [F(-3, 2), F(1, 2)]
    # Strict budget ties, incompatible overlapping columns, wide path cost.
    yield [1, 2, 3, 3], [1, 2, 3, 3], [0, 0]
    yield [3, 5, 6], [0, 0, 0], [0, 0, 0]
    yield [1, 2], [1 << 62]*2, [0, 0]
    # Exercise both bit 127 and the complete unsigned 128-bit mask.
    high = 1 << 127
    yield [high-1, high, 2*high-1], [1, 2, 4], [0]*128
    yield [high-1, high, 2*high-1], [1, 2, -1], [-1] + [0]*126 + [2]
    rng = Random(56)
    for _ in range(90):
        n, m = rng.randint(1, 9), rng.randint(1, 6)
        masks = [rng.randrange(1, 1 << m) for _ in range(n)]
        for i in range(m):
            masks[rng.randrange(n)] |= 1 << i

        def values(k):
            return [F(rng.randint(-17, 17), rng.randint(1, 5)) for _ in range(k)]

        yield masks, values(n), values(m)


def pair(q):
    return [q.numerator, q.denominator]


def check_cli(binary, data, covers, best):
    # The Rust helper proposes a point. Even on a completed traversal its
    # report is checked independently and never used as the exclusion oracle.
    request = dict(rows=data.m, supports=data.supports, charges=data.charge,
                   costs=data.cost, base=data.base, millis=2000)
    proc = subprocess.run([binary, '__oa_cover56'], input=json.dumps(request), text=True,
                          capture_output=True, timeout=10, check=True)
    report = json.loads(proc.stdout)
    assert report['completed'] is True and report['nodes'] > 0, (request, report)
    point = report['point']
    if best is None:
        assert point is None, (request, report)
    else:
        assert point is not None and all(type(j) is int for j in point), (request, best, report)
        assert covers.get(tuple(sorted(point))) == best, (request, best, report)


def independent(supports, costs, prices, binary):
    """Enumerate original assignments without pricing or branching."""
    m, n = len(prices), len(costs)
    rows = [(1, {j: 1 for j, s in enumerate(supports) if (s >> i) & 1}, 1) for i in range(m)]
    covers = {}
    for x in product((0, 1), repeat=n):
        if all(sum(x[j] for j in row) == 1 for _, row, _ in rows):
            chosen = tuple(j for j, bit in enumerate(x) if bit)
            covers[chosen] = sum(costs[j] for j in chosen)
    best = min(covers.values(), default=None)
    residuals = [c - sum(y for i, y in enumerate(prices) if (s >> i) & 1)
                 for s, c in zip(supports, costs, strict=True)]
    base = sum(prices) + sum(min(0, r) for r in residuals)
    assert best is None or base <= best
    scale = lcm(*(q.denominator for q in prices + costs))
    step = F(1, scale)
    targets = {base, base + step, sum(max(0, c) for c in costs) + step}
    if best is not None:
        targets.update((best - step, best, best + step))
    targets = sorted(targets)
    offset = F(-5, 7)
    p = dict(rows=rows, cost=costs, offset=offset, integer=[True]*n, lower=[0]*n, upper=[1]*n)
    data = cover56.Instance(p, prices)
    assert data.scale == scale and data.base == base*scale and data.supports == supports
    assert data.cost == [scale*c for c in costs]
    assert data.charge == [scale*max(0, r) for r in residuals]
    if binary:
        check_cli(binary, data, covers, best)
    excluded = []
    for t in targets:
        absent = best is None or best >= t
        point, _, _ = cover56.exclude(data, int(scale*t))
        assert (point is None) == absent, (p, prices, t, best, point)
        if point is not None:
            assert covers[tuple(sorted(point))] < t, (p, prices, t, point)
        excluded.append(absent)
    case = dict(supports=supports, costs=list(map(pair, costs)), prices=list(map(pair, prices)),
                offset=pair(offset), targets=list(map(pair, targets)))
    expected = dict(lower=pair(offset + base), residuals=list(map(pair, residuals)), excluded=excluded)
    return case, expected


def main():
    binary = os.environ.get('OA_BIN')
    if binary:
        binary = str(Path(binary).resolve(strict=True))
    pairs = [independent(*args, binary) for args in instances()]
    with TemporaryDirectory() as folder:
        driver, inputs = Path(folder)/'CoverReplay.lean', Path(folder)/'cases.json'
        driver.write_text(DRIVER)
        inputs.write_text(json.dumps([case for case, _ in pairs]))
        run = subprocess.run(['lake', 'env', 'lean', '--run', driver, inputs], cwd=ROOT/'proofs',
                             capture_output=True, text=True, timeout=120)
        if run.returncode:
            raise RuntimeError(run.stdout[:2000] + run.stderr[:800])
        results = json.loads(run.stdout)
    count = 0
    for (case, expected), actual in zip(pairs, results, strict=True):
        assert actual == expected, (case, expected, actual)
        count += len(case['targets'])
    mode = 'Lean, Python, enumeration' + (', Rust CLI' if binary else '')
    print(f'PASS: {len(pairs)} exact-cover models, {count} thresholds, up to 128 rows ({mode})')


if __name__ == '__main__':
    main()
