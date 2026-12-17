#!/usr/bin/env python3
"""Compare v57 projections and marginal scores with exhaustive selection."""
from itertools import product
import json
import os
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
from advance import project57

DRIVER = """
import Lean.Data.Json
import OptimizeProofs.Project57
open Lean OptimizeProofs.Cover56 OptimizeProofs.Project57

structure Extra where
  base : Int
  lo : Int
  hi : Int
  terms : List Int
  deriving FromJson, Inhabited

structure Example where
  rows : List (List Nat)
  conflicts : List (List Nat)
  costs : List Int
  side : List Extra
  deriving FromJson

def incidence (rows : List (List Nat)) (i j : Nat) :=
  (rows[i]?.getD []).contains j

def answer (t : Example) : Json :=
  let p : Problem := {
    rows := t.rows.length, cols := t.costs.length, a := incidence t.rows
    c := fun j => (t.costs[j]?.getD 0 : Rat), offset := 0
  }
  let c : Conflicts := ⟨t.conflicts.length, incidence t.conflicts⟩
  let extra := fun (i : Nat) => t.side[i]?.getD default
  let b : Side := {
    rows := t.side.length, base := fun i => (extra i).base
    terms := fun i j => ((extra i).terms[j]?.getD 0 : Rat)
    loss := fun i v => if v < (extra i).lo ∨ v > (extra i).hi then 1 else 0
  }
  let points := (enumerate p c (first p)).map fun x =>
    let indices := (List.range p.cols).filter x
    Json.mkObj [("point", toJson indices), ("score", toJson (objective p x).num),
                ("violations", toJson (penalty p b x).num),
                ("marginal", toJson (baseline b + activity p x (delta b)).num)]
  Json.mkObj [("points", toJson points),
              ("delta", toJson ((List.range p.cols).map (fun j => (delta b j).num)))]

def main (args : List String) : IO Unit := do
  let raw ← IO.FS.readFile args.head!
  let ts : List Example ← IO.ofExcept <| fromJson? (← IO.ofExcept (Json.parse raw))
  IO.println (toJson (ts.map answer)).compress
"""


def cases(rng):
    # Parallel edges, disconnected components and a non-bipartite triangle.
    yield [[0, 1, 2], [0, 1, 2]], [], True
    yield [[0, 1], [2], [0, 1], [2]], [], True
    yield [[0, 1], [1, 2], [0, 2]], [], False
    # The two selected columns individually fit an upper limit of one.
    # Together they violate it. Marginals alone must never accept this point.
    yield [[0], [1]], [], False
    yield [[0, 1], [2, 3]], [[0, 2], [0, 3]], False
    for _ in range(48):
        m = rng.randrange(1, 5)
        pairs = [(i, i) for i in range(m)]
        for _ in range(rng.randrange(11 - m)):
            pairs.append((rng.randrange(m), rng.randrange(m)))
        rows = [[j for j, e in enumerate(pairs) if e[k] == i] for k in (0, 1) for i in range(m)]
        yield rows, [], True
    for _ in range(48):
        n = rng.randrange(2, 11)
        masks = [rng.randrange(1, 1 << rng.randrange(1, 7)) for _ in range(n)]
        rows = [[j for j, mask in enumerate(masks) if mask >> i & 1] for i in range(6)]
        conflicts = [rng.sample(range(n), rng.randint(2, n)) for _ in range(rng.randrange(1, 4))]
        yield [row for row in rows if row], conflicts, False


def evaluate(rng, rows, conflicts, matching, binary):
    n = 1 + max(map(max, rows))
    side = []
    for _ in range(6):
        members = rng.choice(rows)
        terms = [rng.randrange(-3, 4) if j in members else 0 for j in range(n)]
        side.append(dict(base=rng.randrange(-3, 4), lo=-1, hi=1, terms=terms))
    overlap = rows == [[0], [1]]
    if overlap:
        side.append(dict(base=0, lo=0, hi=1, terms=[1, 1]))

    def loss(point):
        return sum(not r['lo'] <= r['base'] + sum(r['terms'][j] for j in point) <= r['hi']
                   for r in side)

    base = loss([])
    delta = [loss([j]) - base for j in range(n)]
    tie = [rng.randrange(-1, 2) for _ in range(n)]
    prices = [(2 * len(rows) * 10**6 + 1) * d + 10**6 * v for d, v in zip(delta, tie, strict=True)]
    # An extra binary is forced to zero by a negative singleton. Another
    # omitted binary occurs in conflict rows. The constant coordinate is real.
    original = [(1, dict.fromkeys(row, 1), 1) for row in rows]
    original[0][1][n] = 1
    original.append((0, {n: -1}, None))
    original.extend((None, dict.fromkeys([*r, n+1], 1), 1) for r in conflicts)
    for r in side:
        entries = {j: a for j, a in enumerate(r['terms']) if a}
        entries[n+2] = 1
        original.append((r['lo']-r['base']+1, entries, r['hi']-r['base']+1))
    model = dict(integer=[True]*(n+2)+[False], cost=tie+[0]*3, lower=[0]*(n+2)+[1],
                 upper=[1]*(n+3), rows=original, offset=0)
    cols, groups, projection = project57.structure(model)
    assert cols == list(range(n)) and projection == dict(rows=rows, conflicts=conflicts)
    scores = project57._scores(model, cols, groups, [0]*(n+2)+[1], monotonic()+2)
    assert scores == prices, (model, scores, prices)
    points = []
    for x in product((0, 1), repeat=n):
        if any(sum(x[j] for j in r) != 1 for r in rows):
            continue
        if any(sum(x[j] for j in r) > 1 for r in conflicts):
            continue
        selected = [j for j, bit in enumerate(x) if bit]
        actual = loss(selected)
        marginal = base + sum(delta[j] for j in selected)
        assert (actual != marginal) == overlap
        points.append(dict(point=selected, score=sum(prices[j] for j in selected),
                           violations=actual, marginal=marginal))
    if binary:
        proc = subprocess.run([binary, '__oa_project57'],
                              input=json.dumps(dict(**projection, costs=prices, millis=2000)),
                              text=True, capture_output=True, timeout=10, check=True)
        report = json.loads(proc.stdout)
        assert report['method'] == ('matching' if matching else 'cover'), (projection, report)
        point = report['point']
        assert (point is None) == (not points), (projection, points, report)
        if point is not None:
            found = next(p for p in points if p['point'] == sorted(point))
            if matching:
                assert found['score'] == min(p['score'] for p in points)
                assert found['violations'] == min(p['violations'] for p in points)
    return dict(**projection, costs=prices, side=side), dict(points=points, delta=delta)


def main():
    binary = os.environ.get('OA_BIN')
    if binary:
        binary = str(Path(binary).resolve(strict=True))
    rng = Random(57)
    data = [evaluate(rng, *case, binary) for case in cases(rng)]
    with TemporaryDirectory() as folder:
        source = Path(folder)/'ProjectReplay.lean'
        examples = Path(folder)/'cases.json'
        source.write_text(DRIVER)
        examples.write_text(json.dumps([t for t, _ in data]))
        proc = subprocess.run(['lake', 'env', 'lean', '--run', source, examples], cwd=ROOT/'proofs',
                              text=True, capture_output=True, timeout=120)
        if proc.returncode:
            raise RuntimeError(proc.stdout[:2500] + proc.stderr[:800])
        results = json.loads(proc.stdout)
    count = 0
    for (case, expected), actual in zip(data, results, strict=True):
        for response in (expected, actual):
            response['points'].sort(key=lambda e: e['point'])
        assert actual == expected, (case, actual, expected)
        count += len(actual['points'])
    mode = 'Lean, Python, enumeration' + (', Rust CLI' if binary else '')
    print(f'PASS: {len(data)} local projections, {count} covers ({mode})')


if __name__ == '__main__':
    main()
