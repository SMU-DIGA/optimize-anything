"""Restricted lifting of pure numeric kernels, after exact vector decoding.

The loop schemas below are the supported subset, matched on the entire Python
AST of each selected function. Holes bind expressions and operators. An edit
outside those schemas is rejected before any Lean output can be refreshed.
"""
import ast
from textwrap import dedent


def function(module, path):
    node = module
    for name in path.split('.'):
        candidates = [f for f in node.body if isinstance(f, ast.FunctionDef) and f.name == name]
        if len(candidates) != 1:
            raise ValueError(f'Expected one {path}')
        node = candidates[0]
    if ast.get_docstring(node) is not None:
        node.body = node.body[1:]
    return node


def capture(module, path, template):
    """Match statements including returns, exceptions, guards and loop order."""
    bindings = {}

    def match(a, b):
        if isinstance(a, ast.Name) and a.id.startswith('__'):
            if a.id in bindings or not isinstance(b, ast.expr):
                raise ValueError(f'Bad expression hole {a.id}')
            if shape(ast.unparse(b)) != shape(SHAPES[a.id]):
                raise ValueError(f'{path}: unsupported expression for {a.id}')
            bindings[a.id] = b
        elif type(a) is not type(b):
            raise ValueError(f'{path}: expected {type(a).__name__}, got {type(b).__name__}')
        elif isinstance(a, list):
            if len(a) != len(b):
                raise ValueError(f'{path}: unexpected statement or argument count')
            for i, j in zip(a, b):
                match(i, j)
        elif isinstance(a, ast.AST):
            for key in a._fields:
                match(getattr(a, key), getattr(b, key))
        elif a != b:
            raise ValueError(f'{path}: expected {a!r}, got {b!r}')

    match(ast.parse(dedent(template)).body[0], function(module, path))
    return bindings


# A binding has a type-specific shape. Python division can create floats,
# and arbitrary subtraction on a Nat slot need not agree with Python int.
# Keep the operands fixed even where the operator itself is translated.
SHAPES = {
    '__lo': 'lo <= value', '__hi': 'value <= hi',
    '__integral': 'value.denominator == 1', '__term': 'a * x[j]', '__cost': 'c * v',
    '__n': '0', '__d': '1', '__gcd': 'gcd(numerator, c.numerator)',
    '__lcm': 'lcm(denominator, c.denominator)',
    '__round': "p['offset'] + step * ceil((lower - p['offset']) / step)",
    '__row': 'lo if y > 0 else hi',
    '__col': "p['lower'][j] if r > 0 else p['upper'][j]",
    '__y': 'y * end', '__r': 'r * end', '__reduction': 'y * a',
    '__start': 'best[0] + fee', '__bits': 'best[1] | (1 << j)',
    '__value': 'v + prices[t]', '__picked': 'best[1] & (1 << j)',
    '__discard': 'cost <= value', '__better': 'value > lower',
    '__tooLong': 'max(map(len, tokens)) > 2048', '__short': 'max(map(len, tokens)) <= 2048',
}


def shape(expr):
    # Choice of ordering relation is carried into Lean and must be proved.
    tree = ast.parse(expr, mode='eval')
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            node.ops = [ast.Lt() if isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE))
                        else op for op in node.ops]
    return ast.dump(tree)


ORDER = {ast.LtE: 'le', ast.Lt: 'lt', ast.Gt: 'gt', ast.GtE: 'ge'}
BINARY = {ast.Add: 'add', ast.Sub: 'sub', ast.Mult: 'mul',
          ast.LShift: 'shift', ast.BitOr: 'bitOr', ast.BitAnd: 'bitAnd'}


def tree(node, env, domain='rat'):
    """Serialize syntax only. Lean checks operand types and compiles the tree."""
    def go(x):
        return tree(x, env, domain)

    def binary(op, left, right):
        return f'(.bin {op} {go(left)} {go(right)})'

    key = ast.unparse(node)
    if key in env:
        return f'(.read {env[key]})'
    if isinstance(node, ast.Constant) and type(node.value) is int and node.value >= 0:
        return f'(.read {node.value})'
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Div):
            return f'(.div rfl {go(node.left)} {go(node.right)})'
        op = BINARY[type(node.op)]
        if domain == 'int' and op == 'add':
            op = 'iadd'
        if op == 'mul' and isinstance(node.right, ast.Call) and ast.unparse(node.right.func) == 'ceil':
            op = 'mulInt'
        return binary('.' + op, node.left, node.right)
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        cmp = node.ops[0]
        if isinstance(cmp, ast.Eq):
            op = '.equal'
        else:
            sort = {'nat': 'ncmp', 'rat': 'qcmp'}[domain]
            op = f'(.{sort} .{ORDER[type(cmp)]})'
        return binary(op, node.left, node.comparators[0])
    if isinstance(node, ast.IfExp):
        return f'(.branch {go(node.test)} {go(node.body)} {go(node.orelse)})'
    if isinstance(node, ast.Call) and not node.keywords:
        if ast.unparse(node.func) == 'ceil' and len(node.args) == 1:
            return f'(.ceil {go(node.args[0])})'
        if ast.unparse(node.func) in ('gcd', 'lcm') and len(node.args) == 2:
            return binary('.' + node.func.id, *node.args)
    raise ValueError(f'Unsupported Python expression {key}')


def lower(node, env, domain='rat'):
    # run can only receive an Expr false. Only the lattice uses division,
    # and has a separate checked translation and nonzero-denominator proof.
    return f'(run {tree(node, env, domain)})'


def sparse(verify):
    capture(verify, 'require', """
    def require(ok, why):
        if not ok:
            raise ValueError(why)
    """)
    capture(verify, 'vector', """
    def vector(values, n):
        require(len(values) == n and all(type(v) in (Fraction, int) for v in values),
                'Expected exact vector of model dimension')
    """)
    interval = capture(verify, 'inside', """
    def inside(value, lo, hi):
        return (lo is None or __lo) and (hi is None or __hi)
    """)
    lhs = lower(interval['__lo'], dict(lo='a', value='v'))
    rhs = lower(interval['__hi'], dict(hi='b', value='v'))
    point = capture(verify, 'objective', """
    def objective(p, x):
        vector(x, len(p['cost']))
        for j, value in enumerate(x):
            require(inside(value, p['lower'][j], p['upper'][j]), 'Outside domain')
            require(not p['integer'][j] or __integral, 'Fractional integer')
        for lo, row, hi in p['rows']:
            require(inside(sum(__term for j, a in row.items()), lo, hi), 'Row violation')
        return p['offset'] + sum(__cost for c, v in zip(p['cost'], x, strict=True))
    """)
    integer = lower(point['__integral'], {'value.denominator': '(val x j).den'})
    term = lower(point['__term'], {'a': 't.2', 'x[j]': '(x t.1)'})
    cost = lower(point['__cost'], dict(c='(costs p j)', v='(val x j)'))
    grid = capture(verify, 'lattice', """
    def lattice(p, lower):
        numerator, denominator = __n, __d
        for c, integer in zip(p['cost'], p['integer'], strict=True):
            if c:
                if not integer:
                    return lower
                numerator = __gcd
                denominator = __lcm
        if not numerator:
            return lower
        step = Fraction(numerator, denominator)
        return __round
    """)
    g = lower(grid['__gcd'], {'numerator': 'a', 'c.numerator': 'c.cost.num'})
    l = lower(grid['__lcm'], {'denominator': 'b', 'c.denominator': 'c.cost.den'})
    rounding = tree(grid['__round'], {"p['offset']": 'offset', 'lower': 'v', 'step': 'unit'})
    dual = capture(verify, 'bound', """
    def bound(p, prices):
        vector(prices, len(p['rows']))
        reduced = p['cost'].copy()
        lower = p['offset']
        for y, (lo, row, hi) in zip(prices, p['rows'], strict=True):
            if not y:
                continue
            end = __row
            if end is None:
                return None
            lower += __y
            for j, a in row.items():
                reduced[j] -= __reduction
        for j, r in enumerate(reduced):
            if r:
                end = __col
                if end is None:
                    return None
                lower += __r
        return lattice(p, lower)
    """)
    row_end = lower(dual['__row'], dict(y='v', lo='lo', hi='hi'))
    col_end = lower(dual['__col'], {'r': 'v', "p['lower'][j]": 'lo', "p['upper'][j]": 'hi'})
    row_pay = lower(dual['__y'], dict(y='v', end='a'))
    col_pay = lower(dual['__r'], dict(r='v', end='a'))
    delta = lower(dual['__reduction'], dict(y='y', a='a'))
    return f"""
open PythonSparse
open PythonTranslation (Expr run checked)

def inside (v : Rat) (lo hi : Option Rat) : Bool :=
  lo.all (fun a => {lhs}) &&
    hi.all (fun b => {rhs})

def rowSum (ts : Entries) (x : Vec) : Rat :=
  ts.foldl (fun s t => s + {term}) 0

def checkColumns (p : Problem) (x : List Rat) : List Nat → Option Failure
  | [] => none
  | j::js =>
    if !inside (val x j) (col p j).lo (col p j).hi then some .domain
    else if (col p j).discrete && !{integer} then some .fractional
    else checkColumns p x js

def objectiveResult (p : Problem) (x : List Rat) : Except Failure Rat :=
  if x.length ≠ p.cols.length then .error .vector
  else match checkColumns p x (List.range p.cols.length) with
    | some e => .error e
    | none =>
      if p.rows.all (fun r => inside (rowSum r.terms (val x)) r.lo r.hi) then
        .ok (p.offset + (List.range p.cols.length).foldl (fun s j => s + {cost}) 0)
      else .error .row

def objective (p : Problem) (x : List Rat) : Option Rat :=
  (objectiveResult p x).toOption

def grid : List Column → Nat → Nat → Option (Nat × Nat)
  | [], a, b => some (a, b)
  | c :: cs, a, b =>
    if c.cost = 0 then grid cs a b
    else if c.discrete then
      grid cs {g}
        {l}
    else none

def rounding (offset v unit : Rat) : Expr true Rat :=
  {rounding}

def lattice (p : Problem) (v : Rat) : Rat :=
  match grid p.cols {lower(grid['__n'], {})} {lower(grid['__d'], {})} with
  | none => v
  | some (a, b) =>
    if a = 0 then v else
      let unit := Rat.divInt a b
      (checked (rounding p.offset v unit)).getD v

def scatter (y : Rat) : Entries → Vec → Vec
  | [], c => c
  | (i, a) :: ts, c => scatter y ts (fun j => if j = i then c j - {delta} else c j)

def rowCharge (v : Rat) (lo hi : Option Rat) : Option Rat :=
  if v = 0 then some 0 else
    {row_end}.map
      (fun a => {row_pay})

def colCharge (v : Rat) (lo hi : Option Rat) : Option Rat :=
  if v = 0 then some 0 else
    {col_end}.map
      (fun a => {col_pay})

def rowsLoop : Priced → Rat → Vec → Option (Rat × Vec)
  | [], l, c => some (l,c)
  | (y,r) :: rs, l, c =>
    if y = 0 then rowsLoop rs l c
    else (rowCharge y r.lo r.hi).bind fun a =>
      rowsLoop rs (l+a) (scatter y r.terms c)

def colsLoop (p : Problem) (c : Vec) : List Nat → Rat → Option Rat
  | [], l => some l
  | j :: js, l =>
    if c j = 0 then colsLoop p c js l
    else (colCharge (c j) (col p j).lo (col p j).hi).bind fun a => colsLoop p c js (l+a)

def bound (p : Problem) (prices : List Rat) : Option Rat :=
  if prices.length ≠ p.rows.length then none else
    (rowsLoop (prices.zip p.rows) p.offset (costs p)).bind fun s =>
      (colsLoop p s.2 (List.range p.cols.length) s.1).map (lattice p)

def boundResult (p : Problem) (prices : List Rat) : Except Failure (Option Rat) :=
  if prices.length ≠ p.rows.length then .error .vector
  else .ok (bound p prices)
"""


def inventory(stock):
    dp = capture(stock, '_paths.relaxation', """
    def relaxation(blocked):
        total, picks = 0, []
        for route in routes:
            spend(len(route) ** 2)
            prev, best = {}, (0, 0)
            for t in range(len(route)):
                now = {}
                for j, fee, prices in route:
                    if j not in blocked:
                        new = (__start, __bits)
                        v, mask = min(new, prev.get(j, new))
                        now[j] = (__value, mask)
                if not now:
                    return None, []
                best = min(now.values())
                prev = now
            total += best[0]
            picks.extend(j for j, _, _ in route if __picked)
        return total, picks
    """)
    start = lower(dp['__start'], {'best[0]': 'b.1', 'fee': '(c.setup j)'}, 'int')
    bits = lower(dp['__bits'], {'best[1]': 'b.2', 'j': 'j'})
    value = lower(dp['__value'], {'v': 'pick.1', 'prices[t]': '(c.delivery j t)'}, 'int')
    picked = lower(dp['__picked'], {'best[1]': 'mask', 'j': 'j'})
    return f"""
open PythonInventory

def entry (c : Inventory.Costs) (t : Nat) (prev : Dict) (b : Pair) (j : Nat) : Pair :=
  let fresh := ({start}, {bits})
  let pick := lexMin fresh ((prev j).getD fresh)
  ({value}, pick.2)

def step (c : Inventory.Costs) (sources : List Nat) (t : Nat) (s : Frame) : Frame :=
  match s.best with
  | none => ⟨fun _ => none, none⟩
  | some b =>
    let next := entry c t s.prev b
    ⟨fun j => if j ∈ sources then some (next j) else none, minimum (sources.map next)⟩

def state (c : Inventory.Costs) (sources : List Nat) : Nat → Frame
  | 0 => empty
  | t+1 => step c sources t (state c sources t)

def picks (sources : List Nat) (mask : Nat) : List Nat :=
  sources.filter fun j => decide ({picked} ≠ 0)

def loop (blocked : List Nat) : List Inventory.Route → Int → List Nat → Option Int × List Nat
  | [], total, chosen => (some total, chosen)
  | r :: routes, total, chosen =>
    match (state r.prices (Inventory.allowed r.sources blocked) r.periods).best with
    | none => (none, [])
    | some (v, m) => loop blocked routes (total + v) (chosen ++ picks r.sources m)
"""


def callbacks(large):
    upper = capture(large, 'solve.offer', """
    def offer(x):
        nonlocal cost, point
        if x is None or monotonic() >= end:
            return False
        try:
            value = objective(p, x)
            if cost is not None and __discard:
                return False
            tokens = list(map(str, x))
            if __tooLong:
                return False
            point, cost = x, value
            result['point'] = tokens
            return True
        except ValueError:
            return False
    """)
    lower_bound = capture(large, 'solve.price', """
    def price(y):
        nonlocal lower
        value = bound(p, y)
        if value is not None and (lower is None or __better):
            tokens = list(map(str, y))
            if __short:
                lower = value
                result['prices'] = tokens
        return value
    """)
    discard = lower(upper['__discard'], dict(cost='w.2', value='v'))
    better = lower(lower_bound['__better'], dict(lower='w.2', value='v'))
    long = lower(upper['__tooLong'], {'max(map(len, tokens))': 'width'}, 'nat')
    short = lower(lower_bound['__short'], {'max(map(len, tokens))': 'width'}, 'nat')
    return f"""
abbrev Endpoints := Anytime.State (List Rat) (List Rat)

def offer (p : Problem) (s : Endpoints) (x : List Rat) (live : Bool) (width : Nat) : Endpoints :=
  if !live then s else
    match objective p x with
    | none => s
    | some v =>
      if s.upper.any (fun w => {discard}) then s
      else if {long} then s else {{ s with upper := some (x,v) }}

def price (p : Problem) (s : Endpoints) (y : List Rat) (width : Nat) : Endpoints :=
  match bound p y with
  | none => s
  | some v =>
    if s.lower.all (fun w => {better}) &&
        {short} then
      {{ s with lower := some (y,v) }}
    else s
"""


def extract(root):
    def module(path):
        return ast.parse((root / 'tools/rsi' / path).read_text(encoding='utf-8'))
    return ('-- Generated by scripts/equivalence/python_lean.py. Do not edit.\n'
            'import OptimizeProofs.PythonSparse\nimport OptimizeProofs.PythonInventory\n'
            'import OptimizeProofs.PythonTranslation\n\n'
            'namespace OptimizeProofs.FromPython\nset_option autoImplicit false\n'
            + sparse(module('milp/verify.py')) + inventory(module('advance/stockbound.py'))
            + callbacks(module('advance/large.py')) + '\nend OptimizeProofs.FromPython\n')
