#!/usr/bin/env python3
"""Compare exact adaptive witness selection and proof extraction with Python.

The default cases are offline. --archive additionally replays all v43 tree
journals and requires the cached OR-Library and v42 MIPLIB source models.
"""
import argparse
from collections import Counter
from fractions import Fraction as F
import gzip
import hashlib
import json
from math import inf
from pathlib import Path
import subprocess
import sys
import tempfile

import tree_bound_smoke as trees
from advance import adaptive53, check, cuts, search43, tree43
from milp.verify import objective

ROOT = trees.ROOT

# Reuse exactly the v43 typed row decoder and postfix tree decoder.
DRIVER = trees.DRIVER.split('def answer (')[0].replace(
    'import OptimizeProofs.TreeBound', 'import OptimizeProofs.Portfolio') + """
open OptimizeProofs.Portfolio

abbrev Offer := Option (Option (List Q) × Option (List Line × List Node))
abbrev Schedule := Q × List Col × List Line × List Offer × Nat

def readOffer : Offer → Except String (Option Attempt)
  | none => pure none
  | some (x, none) => pure (some ⟨x.map (List.map readQ), none⟩)
  | some (x, some (cuts, nodes)) => do
    let some t := readTree nodes [] | throw "invalid test encoding"
    return some ⟨x.map (List.map readQ), some ⟨cuts.map row, t⟩⟩

def shape : Tree → List Nat
  | .stop y => [if y.isSome then 0 else 1]
  | .ray _ => [2]
  | .split y _ _ a b => (if y.isSome then 3 else 4) :: (shape a ++ shape b)

def answer (arg : Schedule) : Except String Json := do
  let (offset, cs, rs, events, fuel) := arg
  let p : PythonSparse.Problem := ⟨cs.map column, rs.map row, readQ offset⟩
  let attempts ← events.mapM readOffer
  let π : Policy := fun i _ => (attempts[i]?).join
  let state := run p π 0 start fuel
  let upper := state.upper.map fun (xs,u) =>
    ((u.num,u.den), xs.map fun (v : Rat) => (v.num,v.den))
  let some (w,r) := state.lower | return toJson (upper, "missing", ([] : List Nat))
  let t := compact (ResidualCover.added p w.cuts) r w.tree
  unless verify p w.cuts t == some r do throw "changed bound after extraction"
  let extra : List PythonSparse.Row := [⟨none, [], none⟩]
  unless verify p (w.cuts ++ extra) (extendTree extra t) == some r do
    throw "changed bound after appending a zero-priced row"
  return toJson (upper, match r with
    | .empty => "empty"
    | .finite v => toString v, shape t)

def main (args : List String) : IO Unit := do
  let input ← IO.FS.readFile args.head!
  let batch : List Schedule ← IO.ofExcept <| fromJson? (← IO.ofExcept (Json.parse input))
  IO.println (toJson (← IO.ofExcept (batch.mapM answer))).compress
"""


def extract(p, cert, value):
    """Rehydrate exact node prices and exercise the production extractor."""
    def build(box, t, inherited):
        node = search43.Node(box, inherited=inherited)
        if 'ray' in t:
            node.bound, node.witness = inf, t
        if 'price' in t:
            price = tree43.priced(box, t['price'])
            if price > inherited:
                node.bound, node.witness = price, {'price': t['price']}
        if 'split' in t:
            j, k, a, b = t['split']
            left, right = cuts.children(box, int(j), int(k))
            node.pair = int(j), int(k), build(left, a, node.bound), build(right, b, node.bound)
        return node

    def shape(t):
        if 'split' not in t:
            return [2 if 'ray' in t else 0 if 'price' in t else 1]
        _, _, a, b = t['split']
        return [3 if 'price' in t else 4] + shape(a) + shape(b)

    root = build(tree43.extend(p, cert['rows']), cert['root'], -inf)
    assert root.value() == (inf if value is None else value)
    short = root.extract(root.value())
    assert tree43.verify(p, dict(cert, root=short)) == value
    return shape(short)


def example(p, events, fuel):
    # A missing tree is distinct from a checked refutation. Compute both
    # endpoints independently so one rejected offer cannot erase the other.
    upper, winner, lower = None, None, -inf
    production = None
    wire = []
    stopped = False
    model = trees.encode(p, {'rows': [], 'root': {}})
    for i, event in enumerate(events):
        if event is None:
            wire.append(None)
            stopped = True
            continue
        xs, cert = event
        proposal = None if cert is None else trees.encode(p, cert)[1][1][1]
        wire.append([None if xs is None else list(map(trees.q, xs)), proposal])
        if stopped or i >= fuel:
            continue
        if xs is not None:
            try:
                u = objective(p, xs)
            except ValueError:
                xs = None  # The Python search validates a point before offering it.
            else:
                if upper is None or u < upper[0]:
                    upper = u, xs
        production = adaptive53.merge(p, production, xs, cert)
        if cert is not None:
            try:
                r = tree43.verify(p, cert)
            except ValueError:
                continue
            if lower is not None and (r is None or r > lower):
                winner, lower = cert, r
    # Compare both selected witnesses, including tie breaking. The Python
    # merger expects a prechecked point and validates the tree itself.
    assert (production or {}).get('point') == (None if upper is None else list(map(str, upper[1])))
    field = 'contradiction' if lower is None else 'cuts'
    assert (production or {}).get(field) == winner
    plan = None if upper is None else [trees.q(upper[0]), list(map(trees.q, upper[1]))]
    bound = 'missing' if winner is None else 'empty' if lower is None else str(lower)
    form = [] if winner is None else extract(p, winner, lower)
    model[1][1][1] = [wire, fuel]
    return model, [plan, [bound, form]]


def synthetic():
    def cert(t, rows=None):
        return dict(kind='branch_cut', rows=rows or [], root=t)

    for p, rows, t, _ in trees.tests():
        yield p, [(None, cert(t, rows))], 1

    p = dict(cost=[1, 0], offset=0, lower=[0, 0], upper=[1, 2], integer=[True, False],
             rows=[(None, {1: 1, 0: -10}, 0), (2, {1: 1}, None)])
    weak = cert(trees.leaf())
    y = trees.prices(0, F(1, 2), F(1, 2))
    strong = cert(trees.branch(0, 0, {'ray': y}, trees.leaf()), [['1']])
    for events in (
            [([1, 2], weak), ([0, 2], strong), (None, weak)],
            [([0, 2], strong), ([1, 2], cert({})), (None, weak)],
            [(None, weak), None, ([1, 2], strong)],
            [([1, 2], None), (None, strong), (None, cert({}))]):
        for n in range(len(events) + 2):
            yield p, events, n

    # Strict contradictions must cover both sides of one tree. Rejecting a
    # pair of complementary partial trees cannot establish infeasibility.
    p = dict(cost=[-2], offset=3, lower=[0], upper=[1], integer=[True],
             rows=[(F(1, 2), {0: 1}, F(1, 2))])
    l, r = {'ray': trees.prices(1)}, {'ray': trees.prices(-1)}
    events = [(None, cert(trees.branch(0, 0, l, {}))), (None, cert(trees.branch(0, 0, {}, r))),
              (None, cert(trees.leaf())), ([0], cert(trees.branch(0, 0, l, r, []))),
              (None, cert(trees.leaf()))]
    for n in range(len(events) + 1):
        yield p, events, n

    # An incumbent and a bound may come from different attempts. Equal-cost
    # plans keep the old witness. An early stop precludes the last offer.
    p = dict(cost=[1, 0], offset=F(1, 3), lower=[0, 0], upper=[3, 1],
             integer=[True, True], rows=[(F(1, 2), {0: 1}, None)])
    events = [([3, 1], cert(trees.leaf())), ([2, 1], cert(trees.leaf(1))),
              ([2, 0], None), ([1, 0], cert(trees.leaf(-1)))]
    for n in range(len(events) + 1):
        yield p, events, n


def archive():
    sys.path.insert(0, str(ROOT))
    from tools.benchmarks import depth43, package43 as pkg
    models = {m['sha256']: raw for _, m, raw in pkg.inputs(True)}

    def cases():
        for trials in pkg.frozen().values():
            for t in trials:
                yield 'frozen', t, t['proof']['evidence'].get('cuts'), t['result']['bound']
        for name, panel in [(pkg.JOURNAL, 'package'), (depth43.JOURNAL, 'depth')]:
            data = (pkg.ext.PUBLIC/name).read_bytes()
            summary = json.loads((pkg.ext.PUBLIC/f'{panel}.json').read_bytes())
            assert hashlib.sha256(data).hexdigest() == summary['sha256'][name]
            for line in gzip.decompress(data).splitlines():
                t = json.loads(line)
                if panel == 'depth':
                    yield panel, t, t['cert'], t['lower']
                else:
                    yield panel, t, t['proof']['evidence'].get('cuts'), t['endpoints'][1][-1]

    count = Counter()
    for panel, trial, cert, lower in cases():
        if not cert or cert.get('kind') != 'branch_cut':
            continue
        raw = models[trial['sha256']]
        assert hashlib.sha256(raw).hexdigest() == trial['sha256']
        p = check.read(raw)
        assert tree43.verify(p, cert) == F(lower)
        point = trial.get('proof', {}).get('evidence', {}).get('point')
        xs = None if point is None else list(map(F, point))
        yield p, [(xs, cert)], 1
        count[panel] += 1
    assert count == {'frozen': 30, 'package': 39, 'depth': 64}, count


def compare(tests):
    with tempfile.TemporaryDirectory() as folder:
        driver = Path(folder)/'PortfolioReplay.lean'
        path = Path(folder)/'batch.json'
        driver.write_text(DRIVER)
        batch, expected = [], []

        def execute():
            path.write_text('[' + ','.join(batch) + ']')
            run = subprocess.run(['lake', 'env', 'lean', '--run', driver, path],
                                 cwd=ROOT/'proofs', text=True, capture_output=True, timeout=240)
            if run.returncode:
                raise RuntimeError(run.stdout[:2200] + run.stderr[:800])
            for (idx, want), got in zip(expected, json.loads(run.stdout), strict=True):
                assert got == want, (idx, want, got)
            batch.clear()
            expected.clear()

        count = 0
        for count, test in enumerate(tests, 1):
            arg, want = example(*test)
            batch.append(json.dumps(arg, separators=(',', ':')))
            expected.append((count, want))
            if sum(map(len, batch)) > 800000 or len(batch) == 400:
                execute()
        if batch:
            execute()
        return count


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', action='store_true')
    args = parser.parse_args()
    print(f'PASS: {compare(synthetic())} decoded schedules and extracted certificates', flush=True)
    if args.archive:
        print(f'PASS: {compare(archive())} archived v43 trees and exact endpoints')
