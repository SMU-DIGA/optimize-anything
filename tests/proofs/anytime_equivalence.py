#!/usr/bin/env python3
"""Compare the v38 solve callbacks' stored witnesses and values after every call."""
from fractions import Fraction as F
import inspect
import json
from pathlib import Path
import random
import subprocess
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
from advance import large


DRIVER = """
import Lean.Data.Json
import OptimizeProofs.PythonEquivalence

open Lean OptimizeProofs OptimizeProofs.PythonSparse

abbrev Q := Int × Int
abbrev Endpoint := Option (List Q × Q)

structure Probe where
  isPrice : Bool
  live : Bool
  width : Nat
  vector : List Q
  upper : Endpoint
  lower : Endpoint
  deriving FromJson

structure Trace where
  cols : List (Q × Option Q × Option Q × Bool)
  rows : List (Option Q × List (Nat × Q) × Option Q)
  offset : Q
  probes : List Probe
  deriving FromJson

def rat (x : Q) := Rat.divInt x.1 x.2

def decode (e : Endpoint) := e.map fun (w, v) => (w.map rat, rat v)

def checkAll (input : String) : Except String Unit := do
  let traces : List Trace ← fromJson? (← Json.parse input)
  for t in traces, i in [:traces.length] do
    let p : Problem := {
      cols := t.cols.map fun (c, l, h, d) => ⟨rat c, l.map rat, h.map rat, d⟩
      rows := t.rows.map fun (l, a, h) =>
        ⟨l.map rat, a.map (fun (j, v) => (j, rat v)), h.map rat⟩
      offset := rat t.offset
    }
    let mut s : FromPython.Endpoints := Anytime.empty
    for e in t.probes, j in [:t.probes.length] do
      let v := e.vector.map rat
      if e.isPrice && v.length != p.rows.length then throw "bad price dimension"
      s := if e.isPrice then FromPython.price p s v e.width
           else FromPython.offer p s v e.live e.width
      unless s.upper == decode e.upper && s.lower == decode e.lower do
        throw s!"endpoint mismatch in trace {i} after call {j}"
"""


def q(x):
    return None if x is None else (x.numerator, x.denominator)


def endpoint(tokens, value):
    if tokens is None:
        assert value is None
        return None
    assert value is not None
    return [q(F(t)) for t in tokens], q(value)


def trace(p, calls):
    # The zero corner violates a row and neither box endpoint can be offered.
    # Thus at the first LP call only the initial zero prices have been processed.
    assert all(None in box or not any(box) for box in (p['lower'], p['upper']))
    now, end = 0, 1
    probes = []

    def drive(*args):
        nonlocal now
        # Intercept only the numerical candidate generator. The real solve frame
        # owns the two callbacks, their shared state, and the serialized result.
        frame = sys._getframe(1)
        assert frame.f_code is large.solve.__code__
        offer, price = frame.f_locals['offer'], frame.f_locals['price']
        result = frame.f_locals['result']

        def record(is_price, vector):
            primal = inspect.getclosurevars(offer).nonlocals
            dual = inspect.getclosurevars(price).nonlocals
            point = primal['point']
            assert result['point'] == (None if point is None else list(map(str, point)))
            probes.append(dict(isPrice=is_price, live=vector is not None and now < end,
                               width=max((len(str(v)) for v in vector or []), default=0),
                               vector=list(map(q, vector or [])),
                               upper=endpoint(result['point'], primal['cost']),
                               lower=endpoint(result['prices'], dual['lower'])))

        assert result['point'] is None
        record(True, [0] * len(p['rows']))
        for op, v in calls:
            if op == 'expired':
                now = end
            if op == 'price':
                assert len(v) == len(p['rows'])
                price(v)
            else:
                assert op in ('offer', 'expired')
                offer(v)
            record(op == 'price', v)
        now = end  # Stop before the second LP call or the repair pass.

    with patch.object(large, 'monotonic', lambda: now), patch.object(large.dual, 'solve_lp', drive):
        large.solve(p, end)
    assert len(probes) == len(calls) + 1
    cols = [(q(c), (q(lo), (q(hi), discrete))) for c, lo, hi, discrete in
            zip(p['cost'], p['lower'], p['upper'], p['integer'], strict=True)]
    rows = [(q(lo), ([(j, q(a)) for j, a in row.items()], q(hi))) for lo, row, hi in p['rows']]
    return dict(cols=cols, rows=rows, offset=q(p['offset']), probes=probes)


def cases():
    p = dict(cost=[1, 0], lower=[0, None], upper=[None, None], integer=[False, True],
             offset=F(-2, 7), rows=[(1, {0: 1}, None), (1, {0: 1}, None)])
    # Improving witnesses at 2049 and 2048 characters. Equal scores must
    # preserve the first witness, and only offer checks the clock.
    yield trace(p, [
        ('offer', None), ('offer', []), ('offer', [1]), ('offer', [-1, 0]),
        ('offer', [0, 0]), ('offer', [1, F(1, 2)]),
        ('offer', [3, 10**2048]), ('offer', [3, 10**2047]), ('offer', [3, 0]),
        ('offer', [4, 0]), ('offer', [F(3, 2), -2]),
        ('price', [F(1, 10**2046), 0]), ('price', [F(1, 10**2045), 0]),
        ('price', [F(1, 3), 0]), ('price', [0, F(1, 3)]),
        ('price', [-1, 0]), ('price', [2, 0]), ('price', [0, 0]),
        ('expired', [1, 0]), ('price', [0, 1]),
    ])
    # With a free first column the box supplies no finite lower endpoint.
    yield trace(dict(p, lower=[None, None]), [
        ('price', [0, F(1, 2)]), ('offer', [2, 4]), ('price', [1, 0]),
        ('offer', [1, 2]), ('price', [0, 1]), ('offer', [1, -2]),
    ])
    rng = random.Random(3815)
    for i in range(64):
        sign = (-1, 1)[i % 2]
        cost = sign * F(rng.randint(1, 9), rng.randint(1, 7))
        row = (F(1, 2), {0: 1}, None) if sign > 0 else (None, {0: 1}, F(-1, 2))
        model = dict(p, cost=[cost, 0], integer=[i % 4 < 2, True], rows=[row, row],
                     lower=[0 if sign > 0 else None, None],
                     upper=[0 if sign < 0 else None, None])
        calls = [('offer', [sign * F(k, 2), i]) for k in range(1, 9)]
        calls += [('price', [cost * F(k, 4), 0]) for k in range(-1, 6)]
        rng.shuffle(calls)
        yield trace(model, calls)


def main():
    traces = list(cases())
    data = json.dumps(traces, separators=(',', ':'))
    program = DRIVER + f'#eval IO.ofExcept (checkAll {json.dumps(data)})\n'
    subprocess.run(['lake', 'env', 'lean', '--stdin'], cwd=ROOT / 'proofs',
                   text=True, input=program, check=True, timeout=60)
    count = sum(len(t['probes']) for t in traces)
    print(f'PASS: {count} production endpoint states in {len(traces)} v38 traces match Lean')


if __name__ == '__main__':
    main()
