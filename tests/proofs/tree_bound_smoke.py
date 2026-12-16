#!/usr/bin/env python3
"""Compare v43 decoded tree replay with Python and small-domain enumeration."""
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
from advance import tree43
from milp.verify import objective

DRIVER = """
import Lean.Data.Json
import OptimizeProofs.TreeBound
open Lean OptimizeProofs OptimizeProofs.TreeBound

abbrev Q := Int × Nat
abbrev Col := Q × Option Q × Option Q × Bool
abbrev Line := Option Q × List (Nat × Q) × Option Q
abbrev Node := Nat × Option (List Q) × Nat × Int
abbrev Input := Q × List Col × List Line × List Line × List Node

def readQ (q : Q) : Rat := (q.1 : Rat) / (q.2 : Rat)
def column : Col → PythonSparse.Column
  | (c,l,u,d) => ⟨readQ c, l.map readQ, u.map readQ, d⟩
def row : Line → PythonSparse.Row
  | (l,ts,u) => ⟨l.map readQ, ts.map (fun e => (e.1,readQ e.2)), u.map readQ⟩

def readTree : List Node → List Tree → Option Tree
  | [], [t] => some t
  | (0, y, _, _)::tail, st => readTree tail (.stop (y.map (List.map readQ))::st)
  | (1, some y, _, _)::tail, st => readTree tail (.ray (y.map readQ)::st)
  | (2, y, j, k)::tail, right::left::st =>
    readTree tail (.split (y.map (List.map readQ)) j k left right::st)
  | _, _ => none

def answer (arg : Input) : Except String (String × Option Q) := do
  let (offset, cs, rs, cuts, nodes) := arg
  let some t := readTree nodes [] | throw "invalid test encoding"
  let p : PythonSparse.Problem := ⟨cs.map column, rs.map row, readQ offset⟩
  return match verify p (cuts.map row) t with
  | none => ("reject", none)
  | some .empty => ("empty", none)
  | some (.finite v) => ("finite", some (v.num, v.den))

def answers (input : String) : Except String String := do
  let tests : List Input ← fromJson? (← Json.parse input)
  return (toJson (← tests.mapM answer)).compress
"""


def q(v):
    return None if v is None else [v.numerator, v.denominator]


def encode(p, cert):
    def row(line):
        lo, terms, hi = line
        return [q(lo), [[[j, q(a)] for j, a in terms.items()], q(hi)]]

    def nodes(node):
        y = node.get('price', node.get('ray'))
        if y is not None:
            values = [0]*len(extended)
            for j, price in y:
                values[int(j)] = F(price)
            y = list(map(q, values))
        if 'split' in node:
            j, k, left, right = node['split']
            yield from nodes(left)
            yield from nodes(right)
            yield [2, [y, [int(j), int(k)]]]
        else:
            yield [int('ray' in node), [y, [0, 0]]]

    cols = [[q(c), [q(l), [q(u), flag]]] for c, l, u, flag in
            zip(p['cost'], p['lower'], p['upper'], p['integer'], strict=True)]
    extended = tree43.extend(p, cert['rows'])['rows']
    rows = list(map(row, p['rows']))
    cuts = list(map(row, extended[len(rows):]))
    return [q(p['offset']), [cols, [rows, [cuts, list(nodes(cert['root']))]]]]


def prices(*values):
    return [[str(j), str(v)] for j, v in enumerate(values) if v]


def branch(j, k, left, right, y=None):
    node = {'split': [str(j), str(k), left, right]}
    if y is not None:
        node.update(price=y)
    return node


def leaf(*values):
    return {'price': prices(*values)}


def tests():
    for d, e in product((F(1, 3), 1, F(7, 2)), repeat=2):
        # Two binary switches, each contributing at least max(x,1-x).
        p = dict(cost=[0, 0, 1, 1], offset=0, lower=[0]*4, upper=[1, 1, None, None],
                 integer=[True, True, False, False],
                 rows=[(0, {2: 1, 0: -d}, None), (d, {2: 1, 0: d}, None),
                       (0, {3: 1, 1: -e}, None), (e, {3: 1, 1: e}, None)])
        h = F(1, 2)
        root = prices(h, h, h, h)
        a, b = prices(0, 1, h, h), prices(1, 0, h, h)
        l = branch(1, 0, leaf(0, 1, 0, 1), leaf(0, 1, 1, 0), a)
        r = branch(1, 0, leaf(1, 0, 0, 1), leaf(1, 0, 1, 0), b)
        for node, want in [({'price': root}, h*(d+e)),
                           (branch(0, 0, {'price': a}, {'price': b}, root), d+h*e),
                           (branch(0, 0, l, r, root), d+e),
                           (branch(0, 0, l, r), d+e),
                           (branch(0, 0, l, {}, root), h*(d+e)),
                           (branch(0, 0, l, leaf(), root), h*(d+e)),
                           (branch(0, 0, l, {}), 'reject'),
                           (branch(2, 0, l, r, root), 'reject'),
                           (branch(1, -1, l, r, root), 'reject'),
                           (branch(1, 1, l, r, root), 'reject'),
                           (leaf(-1), 'reject'), (leaf(2), 'reject')]:
            yield p, [], node, want

    # A valid v42 global cut caps x by 2y in both boxes.
    p = dict(cost=[1, 0], offset=0, lower=[0, 0], upper=[1, 2], integer=[True, False],
             rows=[(None, {1: 1, 0: -10}, 0), (2, {1: 1}, None)])
    for cuts, y in [([], prices(-F(1, 10), F(1, 10))),
                    ([['1']], prices(0, F(1, 2), F(1, 2)))]:
        yield p, cuts, branch(0, 0, {'ray': y}, leaf()), 1
        yield p, cuts, branch(0, 0, leaf(), {'ray': y}), 'reject'

    # Fractional lower and upper endpoints with integer x. Strictly
    # positive dual rays eliminate only their own boxes.
    for lo, hi in [(F(1, 2), F(1, 2)), (0, F(1, 2)), (F(1, 2), 1), (0, 1)]:
        p = dict(cost=[-2], offset=3, lower=[0], upper=[1], integer=[True],
                 rows=[(lo, {0: 1}, hi)])
        l, r = {'ray': prices(1)}, {'ray': prices(-1)}
        yield p, [], branch(0, 0, l, r), None if lo > 0 and hi < 1 else 'reject'
        yield p, [], branch(0, 0, l, leaf()), 1 if lo > 0 else 'reject'
        yield p, [], branch(0, 0, leaf(), r), 3 if hi < 1 else 'reject'
        yield p, [], {'ray': []}, 'reject'

    # Signed prices and offsets, lattice rounding, repeated splits of a
    # single column and valuations on child boxes.
    for c, offset, a, b, y in product((F(-3, 2), 0, F(2, 3)), (-1, F(1, 3)),
                                       (-2, 1), (0, 1), (-2, F(-1, 3), 0, F(1, 2), 1)):
        p = dict(cost=[c, -1], offset=offset, lower=[-1, 0], upper=[1, 1],
                 integer=[True, True], rows=[(F(-1, 3), {0: a, 1: b}, F(2, 3))])
        left = branch(0, -1, leaf(y), leaf(-y))
        right = branch(1, 0, leaf(y), {}, prices(y))
        yield p, [], branch(0, 0, left, right, prices(-y)), 'enumerate'
        yield p, [], branch(0, 0, left, left, prices(y)), 'reject'


def main():
    cases = []
    assignments = 0
    for p, cuts, node, expected in tests():
        cert = dict(kind='branch_cut', rows=cuts, root=node)
        try:
            v = tree43.verify(p, cert)
        except ValueError:
            v = 'reject'
        if expected == 'enumerate':
            assert v not in ('reject', None)
            for xs in product(range(-1, 2), range(2)):
                assignments += 1
                try:
                    cost = objective(p, list(xs))
                except ValueError:
                    continue
                assert v <= cost
        else:
            assert v == expected, (p, node, v, expected)
        want = ['reject', None] if v == 'reject' else ['empty', None] if v is None else ['finite', q(v)]
        cases.append((encode(p, cert), want))
    payload = json.dumps([arg for arg, _ in cases], separators=(',', ':'))
    command = DRIVER + f'#eval do IO.println (← IO.ofExcept (answers {json.dumps(payload)}))\n'
    run = subprocess.run(['lake', 'env', 'lean', '--stdin'], cwd=ROOT / 'proofs', input=command,
                         text=True, stdout=subprocess.PIPE, timeout=90)
    if run.returncode:
        raise RuntimeError(run.stdout[:2200])
    for (arg, want), got in zip(cases, json.loads(run.stdout), strict=True):
        assert got == want, (arg, want, got)
    print(f'PASS: {len(cases)} decoded trees, {assignments} integer assignments')


if __name__ == '__main__':
    main()
