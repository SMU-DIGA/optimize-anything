#!/usr/bin/env python3
"""Compare the production Rust libraries with their Lean computations.

Run after the proof build. Compare checked operations, the exact objective
after promotion and LP, mixed-integer and Farkas acceptance after canonicalization.
"""
from fractions import Fraction as F
import json
from pathlib import Path
import random
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PROOFS = ROOT / 'proofs'
MAX = 2**127 - 1
MIN = -2**127

# Rust emits the canonical model it used. The Lean evaluation receives the
# coefficients and parsed vectors, never the returned acceptance decisions.
RUST = r'''
use serde_json::{json, Value};
use solver_core::{Certificate, InfeasibilityCertificate, Model, Rational, ModelError,
                  parse_vector, sparse_model, dot};
use std::io::{self, BufRead};

fn pair(q: Rational) -> (String, String) {
    (q.numerator().to_string(), q.denominator().to_string())
}
fn rat(q: &Value) -> Option<Rational> {
    let part = |i: usize| q[i].as_str().unwrap().parse::<i128>().unwrap();
    Rational::new(part(0), part(1)).ok()
}
fn values(q: &Value) -> Vec<Rational> {
    q.as_array().unwrap().iter().map(|v| rat(v).unwrap()).collect()
}
fn arithmetic(input: &Value) -> Value {
    let a = rat(&input["a"]);
    let b = rat(&input["b"]);
    let op = |f: fn(Rational, Rational) -> Result<Rational, ModelError>|
        a.zip(b).and_then(|(x,y)| f(x,y).ok()).map(pair);
    let order = a.zip(b).and_then(|(x,y)| x.checked_cmp(y).ok())
        .map(|ord| format!("{ord:?}"));
    let xs = values(&input["xs"]);
    let ys = values(&input["ys"]);
    let tokens = |qs: &[Rational]| qs.iter().map(ToString::to_string).collect::<Vec<_>>();
    // exact_objective compares coefficient and solution lengths, including zero.
    let columns = (0..xs.len()).map(|j| json!({
        "name":format!("x{j}"), "lower":i128::MIN.saturating_add(1).to_string(),
        "upper":i128::MAX.to_string()
    })).collect::<Vec<_>>();
    let model: Model = serde_json::from_value(json!({
        "name":"dot", "sense":"max", "objective":tokens(&xs), "variables":columns, "constraints":[]
    })).unwrap();
    json!([a.map(pair), b.map(pair), a.and_then(|x| x.checked_neg().ok()).map(pair),
           op(Rational::checked_add), op(Rational::checked_sub), op(Rational::checked_mul),
           op(Rational::checked_div), order,
           a.and_then(|x| x.floor().ok()).map(|x| x.to_string()),
           a.and_then(|x| x.ceil().ok()).map(|x| x.to_string()),
           solver_checker::exact_objective(&model, &tokens(&ys)).ok(),
           dot(&xs, &ys).ok().map(pair)])
}
fn check(input: &Value) -> Value {
    let p: Model = serde_json::from_value(input["model"].clone()).unwrap();
    let c: Certificate = serde_json::from_value(input["cert"].clone()).unwrap();
    let f = InfeasibilityCertificate { version: c.version, dual: c.dual.clone() };
    let lp = solver_checker::verify_lp_relaxation(&p, &c).accepted;
    let mixed = solver_checker::verify(&p, &c).accepted;
    let kinds = p.variables.iter().map(|x| x.kind.as_str()).collect::<Vec<_>>();
    let infeasible = solver_checker::verify_infeasibility(&p, &f).accepted;
    let m = sparse_model(&p).unwrap();
    let vec = |v: Vec<Rational>| v.into_iter().map(pair).collect::<Vec<_>>();
    let rows = m.a.into_iter().map(|r|
        r.into_iter().map(|(j,a)| (j, pair(a))).collect::<Vec<_>>()).collect::<Vec<_>>();
    json!([{"kinds": kinds, "rows": rows, "rhs": vec(m.b), "objective": vec(m.objective),
            "version": c.version, "x": vec(parse_vector(&c.primal).unwrap()),
            "y": vec(parse_vector(&c.dual).unwrap())}, [lp, infeasible, mixed]])
}
fn main() {
    for line in io::stdin().lock().lines() {
        let item: Value = serde_json::from_str(&line.unwrap()).unwrap();
        println!("{}", if item.get("model").is_some() { check(&item) } else { arithmetic(&item) });
    }
}
'''

LEAN = '''
import Lean.Data.Json
import OptimizeProofs.FromRust
import OptimizeProofs.RustChecker

open Lean OptimizeProofs
abbrev Q := String × String
def pair (v : Rat) : Q := (toString v.num, toString v.den)
def rat (v : Q) := Rat.divInt v.1.toInt! v.2.toInt!
def make (v : Q) := FromRust.create v.1.toInt! v.2.toInt!

structure Arithmetic where
  a : Q
  b : Q
  xs : List Q
  ys : List Q
  deriving FromJson

def order : Ordering → String
  | .lt => "Less"
  | .eq => "Equal"
  | .gt => "Greater"

def exactText (n : RustPromotion.Number) : String :=
  let q := n.value
  if q.den = 1 then toString q.num else s!"{q.num}/{q.den}"

def arithmetic (s : Arithmetic) : Json :=
  let a := make s.a
  let b := make s.b
  let op := fun (f : Rat → Rat → Option Rat) =>
    toJson ((a.bind fun x => b.bind (f x)).map pair)
  .arr #[toJson (a.map pair), toJson (b.map pair), toJson ((a.bind FromRust.neg).map pair),
         op FromRust.add, op FromRust.sub, op FromRust.mul, op FromRust.div,
         toJson ((a.bind fun x => b.bind (FromRust.cmp x)).map order),
         toJson ((a.bind FromRust.floor).map toString),
         toJson ((a.bind FromRust.ceil).map toString),
         toJson ((FromRust.exactDot (s.xs.map rat) (s.ys.map rat)).map exactText),
         toJson ((FromRust.dot (s.xs.map rat) (s.ys.map rat)).map pair)]

structure Check where
  kinds : List String
  rows : List (List (Nat × Q))
  rhs : List Q
  objective : List Q
  version : Nat
  x : List Q
  y : List Q
  deriving FromJson

def check (s : Check) : Json :=
  let rows := s.rows.map fun row => row.map fun t => (t.1, rat t.2)
  let p : RustChecker.Model := ⟨rows, s.rhs.map rat, s.objective.map rat⟩
  let kinds : List VariableKind := s.kinds.map fun k =>
    if k = "continuous" then .continuous else if k = "integer" then .integer else .binary
  toJson [FromRust.verify p s.version (s.x.map rat) (s.y.map rat),
          FromRust.farkas p s.version (s.y.map rat),
          FromRust.mixed p kinds s.version (s.x.map rat) (s.y.map rat)]

def evaluate (line : String) : Except String Json := do
  let j ← Json.parse line
  if (j.getObjVal? "rows").isOk then return check (← fromJson? j)
  return arithmetic (← fromJson? j)

def main : IO Unit := do
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    match evaluate line with
    | .ok v => IO.println v.compress
    | .error e => throw (IO.userError e)
'''


def build_rust(tmp):
    """Link the actual locked workspace libraries, with isolated build artifacts."""
    # Let Cargo resolve all transitive libraries. Cargo's internal build
    # layout differs across toolchains and can be outside target/debug/deps.
    for name in ('Cargo.toml', 'Cargo.lock'):
        shutil.copyfile(ROOT / name, tmp / name)
    for name in ('crates', 'solver-tracks', 'tree-checker'):
        shutil.copytree(ROOT / name, tmp / name, ignore=shutil.ignore_patterns('target'))
    examples = tmp / 'crates/solver-checker/examples'
    examples.mkdir(exist_ok=True)
    (examples / 'equivalence_probe.rs').write_text(RUST)
    build = subprocess.run(
        ['cargo', 'build', '--locked', '-p', 'solver-checker', '--example', 'equivalence_probe',
         '--target-dir', str(tmp / 'target'), '--message-format=json-render-diagnostics'],
        cwd=tmp, stdout=subprocess.PIPE, text=True, check=True, timeout=240)
    for line in build.stdout.splitlines():
        artifact = json.loads(line)
        if (artifact['reason'] == 'compiler-artifact'
                and artifact['target']['name'] == 'equivalence_probe' and artifact['executable']):
            return Path(artifact['executable'])
    raise RuntimeError('Cargo did not produce the equivalence probe')


def arithmetic():
    # Cross-cancellation, rejected MIN, opposite signs, overflowing partial
    # sums that later cancel, zero divisors and unequal vector lengths.
    edge = [(MAX, 1), (-MAX, 1), (0, -3), (1, 1), (-1, 1), (1, MAX),
            (MAX, 3), (3, MAX), (-6, -8), (-1, 2), (MAX - 1, MAX)]
    invalid = [(MIN, 1), (1, MIN), (1, 0), (0, 0)]
    dots = [([], []), ([(1, 1)], []), ([(MAX, 1), (1, 1), (-1, 1)], [(1, 1)] * 3),
            ([(MAX, 1), (-1, 1), (1, 1)], [(1, 1)] * 3), ([(MAX, 3)], [(3, MAX)]),
            ([], [(1, 1)]), ([(MAX, 1)], [(2, 1)]), ([(-MAX, 1)], [(3, 2)]),
            ([(1, MAX)], [(1, MAX)]), ([(MAX, 3), (-MAX, 3)], [(4, 1)] * 2),
            ([(MAX, 3), (MAX, 3)], [(1, 1), (2, 1)]),
            ([(1, MAX), (1, MAX - 1), (-1, MAX)], [(1, 1)] * 3)]
    rng = random.Random(4708)

    def ratio():
        n = rng.choice([31, 63, 120, 127])
        return rng.randint(-(2**n - 1), 2**n - 1), rng.randint(1, 2**n - 1)

    def q(v):
        return tuple(map(str, v))

    pairs = [(a, b) for a in edge + invalid for b in edge + invalid]
    pairs += [(ratio(), ratio()) for _ in range(200)]
    for i, (a, b) in enumerate(pairs):
        if i < len(dots):
            xs, ys = dots[i]
        elif i >= len(pairs) - 64:
            # Independent denominators make some exact sums far wider than 256 bits.
            n = rng.randrange(2, 8)
            xs, ys = ([ratio() for _ in range(n)] for _ in range(2))
        else:
            n = rng.randrange(1, 8)
            xs, ys = (rng.choices(edge, k=n) for _ in range(2))
        yield dict(a=q(a), b=q(b), xs=list(map(q, xs)), ys=list(map(q, ys)))


def exact_dot(xs, ys):
    """Independent unbounded oracle, including dimension and canonical formatting."""
    def value(pair):
        return F(int(pair[0]), int(pair[1]))

    if len(xs) != len(ys):
        return None
    return str(sum((value(x) * value(y) for x, y in zip(xs, ys)), F(0)))


def continuous_cases():
    """Include positive controls and targeted mathematical and structural rejections."""
    def case(c, rows, x, y, version=1, sense='max', upper=4):
        model = dict(name='test', sense=sense, objective=list(map(str, c)),
                     variables=[dict(name=f'x{j}', lower='0', upper=str(upper)) for j in range(len(c))],
                     constraints=[dict(name=f'r{i}', coefficients=list(map(str, a)), relation=rel,
                                       rhs=str(rhs)) for i, (a, rel, rhs) in enumerate(rows)])
        cert = dict(version=version, primal=list(map(str, x)), dual=list(map(str, y)))
        return dict(model=model, cert=cert)

    for n in (1, 2, 5, 9):
        for j in range(n):
            unit = [int(i == j) for i in range(n)]
            rhs = F(2 * j + 1, n + 1)
            row = [(unit, 'le', rhs)]
            c = [F(2, 3) * a for a in unit]
            x = [rhs * a for a in unit]
            y = [F(2, 3)] + [0] * (2 * n)
            yield case(c, row, x, y), [True, False]
            yield case(c, row, x, y, version=2), [False, False]
            yield case(c, row, x[:-1], y), [False, False]
            yield case(c, row, x, y[:-1]), [False, False]
            yield case(c, row, x, [-1] + y[1:]), [False, False]
            yield case(c, row, [0] * n, y), [False, False]
            yield case(c, row, [4] * n, y), [False, False]
            yield case(c, row, x, [1] + y[1:]), [False, False]
            yield case(c, [(unit, 'ge', rhs)], x, y, sense='min'), [True, False]
            yield case(c, [(unit, 'eq', rhs)], x, y + [0]), [True, False]
            multipliers = [1] + [int(i == 2 * j + 1) for i in range(2 * n)]
            bad = [(unit, 'le', -rhs)]
            yield case(c, bad, x, multipliers), [False, True]
            yield case(c, bad, x, multipliers, version=2), [False, False]
            yield case(c, bad, x, multipliers[:-1]), [False, False]
            yield case(c, bad, x, [1] + [0] * (2 * n)), [False, False]
    # Primal row cancellation and comparisons whose cross-products overflow.
    for x, ok in [([2, 2], True), ([3, 2], False)]:
        yield case([0, 0], [([MAX, -MAX], 'le', 0)], x, [0] * 5), [ok, False]
    for k in [2, 4]:
        yield case([0], [([1], 'le', F(MAX, 3))], [F(MAX, k)], [0] * 3,
                   upper=MAX), [k == 4, False]
    # The old cap=2 witness is valid. Promotion must still distinguish
    # unequal wide objectives and retain signs under minimization.
    yield case([MAX], [], [2], [MAX, 0], upper=2), [True, False]
    yield case([MAX], [], [2], [MAX, 0], upper=3), [False, False]
    yield case([-MAX], [], [F(3, 2)], [MAX, 0], sense='min', upper=F(3, 2)), [True, False]
    yield case([-MAX], [], [F(3, 2)], [-MAX, 0], sense='min', upper=F(3, 2)), [False, False]
    # Large opposite contributions cancel before the last dual-column term.
    rows = [([MAX], 'le', 0), ([-MAX], 'le', 0), ([1], 'le', 0)]
    for last in [1, 2]:
        yield case([1], rows, [0], [2, 2, last, 0, 0]), [last == 1, False]
    # Farkas cancellation, wrong column, zero or positive contradiction,
    # negative multiplier and a strictly negative 1/MAX²-scale witness.
    rows = [([MAX], 'le', -1), ([MAX], 'ge', 0)]
    for y in [2, 3]:
        yield case([0], rows, [0], [2, y, 0, 0]), [False, y == 2]
    for rhs, y in [(-MAX, 2), (MAX, 2), (MAX, -2), (-F(1, MAX), F(1, MAX))]:
        yield case([0], [([1], 'le', rhs)], [0], [y, 0, y]), [False, rhs < 0 and y > 0]
    yield case([0], [([MAX], 'le', 0), ([MAX], 'ge', 0)], [0], [2, 2, 0, 0]), [True, False]


def checks():
    for example, pair in continuous_cases():
        yield example, pair + [pair[0]]
    for upper in (2, F(3, 2)):
        model = dict(name='wide integer', sense='max', objective=[str(MAX)],
                     variables=[dict(name='x', kind='integer', lower='0', upper=str(upper))],
                     constraints=[])
        cert = dict(version=1, primal=[str(upper)], dual=[str(MAX), '0'])
        yield dict(model=model, cert=cert), [True, False, upper == 2]
    for kind in ('integer', 'binary'):
        for rhs in (0, F(1, 2), 1):
            model = dict(name='discrete', sense='max', objective=['1'],
                         variables=[dict(name='x', kind=kind, lower='0', upper='1')],
                         constraints=[dict(name='r', coefficients=['1'], relation='le', rhs=str(rhs))])
            cert = dict(version=1, primal=[str(rhs)], dual=['1', '0', '0'])
            yield dict(model=model, cert=cert), [True, False, rhs in (0, 1)]


def run(command, inputs):
    result = subprocess.run(command, cwd=PROOFS, text=True, check=True, timeout=90,
                            input=''.join(json.dumps(row) + '\n' for row in inputs),
                            stdout=subprocess.PIPE)
    return [json.loads(line) for line in result.stdout.splitlines()]


def main():
    values = list(arithmetic())
    proofs, expected = zip(*checks())
    with tempfile.TemporaryDirectory(prefix='oa-rust-lean-') as directory:
        tmp = Path(directory)
        rust = run([str(build_rust(tmp))], values + list(proofs))
        # Equal mathematical totals, but only the second order keeps every partial sum in range.
        assert rust[2][-1] is None and rust[3][-1] == [str(MAX), '1']
        assert rust[4][-1] == ['1', '1']  # Cross-cancellation before multiplication.
        for i, value in enumerate(values):
            reference = exact_dot(value['xs'], value['ys'])
            assert rust[i][-2] == reference, (i, rust[i][-2], reference)
        canonical, decisions = zip(*rust[len(values):])
        assert decisions == expected, [(i, d, e) for i, (d, e) in enumerate(zip(decisions, expected)) if d != e]
        driver = tmp / 'Probe.lean'
        driver.write_text(LEAN)
        lean = run(['lake', 'env', 'lean', '--run', str(driver)], values + list(canonical))
    for i, (got, want) in enumerate(zip(lean, rust[:len(values)] + list(decisions), strict=True)):
        assert got == want, (i, got, want)
    print(f'PASS: {len(values)} checked arithmetic probes, {len(values)} exact objectives '
          f'and {len(proofs)} LP/Farkas/mixed triples match Rust')


if __name__ == '__main__':
    main()
