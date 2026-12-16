//! Recognize the loops and short-circuit checks on *decoded*, canonical rows.
//! No diagnostic text is part of the acceptance observation.
use super::tokens;
use std::collections::BTreeMap;
use syn::visit_mut::{self, VisitMut};
use syn::{parse_quote, Block, ExprCall, Item};

struct Records(Vec<syn::Expr>);

impl VisitMut for Records {
    fn visit_expr_call_mut(&mut self, node: &mut ExprCall) {
        if tokens(&node.func) != "record" {
            return visit_mut::visit_expr_call_mut(self, node);
        }
        assert_eq!(node.args.len(), 4);
        assert_eq!(tokens(&node.args[0]), "checks");
        self.0.push(node.args[2].clone());
        node.args.clear();
    }
}

fn same(block: &Block, pattern: &str) {
    let template: Block = syn::parse_str(pattern).unwrap();
    assert_eq!(tokens(block), tokens(&template), "unsupported control flow");
}

fn predicates(block: &Block, schema: &str, conditions: &[&str]) {
    let mut normalized = block.clone();
    let mut records = Records(vec![]);
    records.visit_block_mut(&mut normalized);
    same(&normalized, schema);
    assert_eq!(records.0.len(), conditions.len());
    for (actual, condition) in records.0.iter().zip(conditions) {
        let guard: syn::Expr = syn::parse_str(condition).unwrap();
        assert_eq!(tokens(actual), tokens(&guard), "unsupported check");
    }
}

pub fn check(file: syn::File) {
    let mut bodies = BTreeMap::new();
    for item in file.items {
        if let Item::Fn(f) = item {
            assert!(bodies.insert(f.sig.ident.to_string(), f.block).is_none());
        }
    }
    same(
        &bodies["record"],
        "{
        checks.push(Check {name: name.into(), passed, detail: detail.clone(),});
        if passed { Ok(()) } else { Err(ModelError::unsupported(detail)) }
    }",
    );
    same(
        &bodies["row_value"],
        "{
        row.iter().try_fold(Rational::ZERO, |sum, &(j,a)| {
            sum.checked_add(a.checked_mul(x[j])?)
        })
    }",
    );
    same(
        &bodies["transpose_product"],
        "{
        let mut sums = vec![Rational::ZERO; n];
        for (row, &multiplier) in rows.iter().zip(y) {
            if !multiplier.is_zero() {
                for &(j,a) in row {
                    sums[j] = sums[j].checked_add(a.checked_mul(multiplier)?)?;
                }
            }
        }
        Ok(sums)
    }",
    );
    predicates(
        &bodies["verify_inner"],
        "{
        record()?;
        let canonical = sparse_model(model)?;
        let n = canonical.objective.len();
        let m = canonical.b.len();
        record()?;
        let primal = parse_vector(&certificate.primal)?;
        let dual = parse_vector(&certificate.dual)?;
        for (i,(row,rhs)) in canonical.a.iter().zip(&canonical.b).enumerate() {
            let value = row_value(row, &primal)?;
            record()?;
        }
        for (i,value) in dual.iter().enumerate() { record()?; }
        for (j,value) in transpose_product(&canonical.a, &dual, n)?.into_iter().enumerate() {
            record()?;
        }
        let primal_objective = dot(&canonical.objective, &primal)?;
        let dual_objective = dot(&canonical.b, &dual)?;
        record()?;
        Ok(())
    }",
        &[
            "certificate.version == 1",
            "certificate.primal.len() == n && certificate.dual.len() == m",
            "!value.checked_cmp(*rhs)?.is_gt()",
            "!value.is_negative()",
            "value == canonical.objective[j]",
            "primal_objective == dual_objective",
        ],
    );
    predicates(
        &bodies["check_farkas"],
        "{
        let canonical = sparse_model(model)?;
        record()?;
        record()?;
        let dual = parse_vector(&certificate.dual)?;
        for (i,value) in dual.iter().enumerate() { record()?; }
        for (j,sum) in transpose_product(&canonical.a, &dual, canonical.objective.len())?
            .into_iter().enumerate() { record()?; }
        let contradiction = dot(&canonical.b, &dual)?;
        record()
    }",
        &[
            "certificate.version == 1",
            "certificate.dual.len() == canonical.b.len()",
            "!value.is_negative()",
            "sum.is_zero()",
            "contradiction.is_negative()",
        ],
    );
    predicates(
        &bodies["check_integrality"],
        r#"{
        for (i,(var,value)) in model.variables.iter().zip(primal).enumerate() {
            if var.kind != "continuous" {
                let valid = value.is_integer() && (var.kind != "binary" || *value == Rational::ZERO || *value == Rational::ONE);
                record()?;
            }
        }
        Ok(())
        }"#,
        &["valid"],
    );
    same(
        &bodies["finish"],
        r#"{
        match result {
            Ok(()) => Verification { accepted:true, claim:claim.into(), message:message.into(), checks, kernel_formally_verified:false, },
            Err(error) => Verification { accepted:false, claim:"unverified".into(), message:error.to_string(), checks, kernel_formally_verified:false, },
        }
    }"#,
    );
    for (name, call) in [
        ("verify_lp_relaxation", "verify_inner"),
        ("verify_infeasibility", "check_farkas"),
        ("verify", "verify_inner"),
    ] {
        let mut wrapper = *bodies[name].clone();
        assert_eq!(wrapper.stmts.len(), 3);
        let Some(syn::Stmt::Expr(syn::Expr::Call(finish), None)) = wrapper.stmts.pop() else {
            panic!()
        };
        assert_eq!(tokens(&finish.func), "finish");
        assert_eq!(tokens(&finish.args[0]), "result");
        assert_eq!(tokens(&finish.args[1]), "checks");
        if name != "verify" {
            same(&wrapper, &format!("{{let mut checks=Vec::new();let result={call}(model,certificate,&mut checks);}}"));
        }
    }
    let mut verify = *bodies["verify"].clone();
    assert_eq!(verify.stmts.len(), 3);
    verify.stmts.truncate(2);
    same(&verify,"{
        let mut checks = Vec::new();
        let result = verify_inner(model,certificate,&mut checks)
            .and_then(|()| check_integrality(model,&parse_vector(&certificate.primal)?,&mut checks));
    }");
    // Translate recognized iteration schemas using the arithmetic definitions
    // lifted from solver-core. RustChecker contains the independent reference.
    println!(
        r#"
open RustChecker
open PythonSparse (Vec val)

def row (r : Row) (x : List Rat) : Option Rat :=
  r.foldlM (fun s ja => do add s (← mul ja.2 (val x ja.1))) 0

def scatterRow (s : Vec) (r : Row) (v : Rat) : Option Vec :=
  r.foldlM (fun z ja => do
    let u ← mul ja.2 v
    let w ← add (z ja.1) u
    return fun k => if ja.1 = k then w else z k) s

def transpose (rows : List Row) (y : List Rat) (_n : Nat) : Option Vec :=
  (rows.zip y).foldlM (fun s rv =>
    if rv.2.num = 0 then some s else scatterRow s rv.1 rv.2) (fun _ => 0)

def passesRow (p : Model) (x : List Rat) (i : Nat) : Bool :=
  match row (p.rows.getD i []) x with
  | none => false
  | some v => match cmp v (val p.rhs i) with
    | none | some .gt => false
    | _ => true

def passesColumns (p : Model) (y : List Rat) (c : Vec) : Bool :=
  match transpose p.rows y p.n with
  | none => false
  | some v => decide (∀ j : Fin p.n, v j = c j)

def verify (p : Model) (version : Nat) (x y : List Rat) : Bool :=
  decide (version = 1 ∧ x.length = p.n ∧ y.length = p.m) &&
  decide (∀ i : Fin p.m, passesRow p x i = true) &&
  y.all (fun v => decide (0 ≤ v.num)) && passesColumns p y (val p.objective) &&
  match dot p.objective x, dot p.rhs y with
  | some u, some v => decide (u = v)
  | _, _ => false

def integral (k : VariableKind) (v : Rat) : Bool :=
  if k ≠ .continuous then decide (v.den = 1 ∧ (k ≠ .binary ∨ v = 0 ∨ v = 1)) else true

def mixed (p : Model) (kinds : List VariableKind) (version : Nat) (x y : List Rat) : Bool :=
  verify p version x y && (kinds.zip x).all (fun kv => integral kv.1 kv.2)

def farkas (p : Model) (version : Nat) (y : List Rat) : Bool :=
  decide (version = 1 ∧ y.length = p.m) && y.all (fun v => decide (0 ≤ v.num)) &&
  passesColumns p y (fun _ => 0) &&
  match dot p.rhs y with
  | some v => decide (v.num < 0)
  | none => false
"#
    );
}

struct Split(usize);

impl VisitMut for Split {
    fn visit_arm_mut(&mut self, arm: &mut syn::Arm) {
        if tokens(&arm.pat).starts_with("MipNode :: Split ") {
            let pat: syn::Pat = parse_quote!(MipNode::Split {
                variable,
                floor,
                left,
                right,
            });
            assert_eq!(tokens(&arm.pat), tokens(&pat));
            assert!(arm.guard.is_none());
            let syn::Expr::Block(body) = &*arm.body else {
                panic!()
            };
            // The observation is the decoded pair of child domains. Traversal,
            // depth accounting and re-parsing the printed bounds are separate.
            predicates(
                &body.block,
                r#"{
                if *variable >= model.variables.len() || model.variables[*variable].kind == "continuous" {
                    return Err(ModelError::unsupported("分支必须选择合法的整数或二元变量。",));
                }
                if left == right {
                    return Err(ModelError::unsupported("左右子分支不得引用同一节点。"));
                }
                let split: Rational = floor.parse()?;
                if !split.is_integer() {
                    return Err(ModelError::unsupported("分支切点必须为精确整数。"));
                }
                let successor = split.checked_add(Rational::ONE)?;
                let lower: Rational = bounds[*variable].0.parse()?;
                let upper: Rational = bounds[*variable].1.parse()?;
                let mut left_bounds = bounds.clone();
                let mut right_bounds = bounds;
                if split.checked_cmp(upper)?.is_lt() {left_bounds[*variable].1 = split.to_string();}
                if successor.checked_cmp(lower)?.is_gt() {right_bounds[*variable].0 = successor.to_string();}
                record()?;
                stack.push((*right, right_bounds, depth + 1));
                stack.push((*left, left_bounds, depth + 1));
            }"#,
                &["true"],
            );
            self.0 += 1;
        }
        visit_mut::visit_arm_mut(self, arm);
    }
}

pub fn split(mut file: syn::File) {
    let mut found = Split(0);
    found.visit_file_mut(&mut file);
    assert_eq!(found.0, 1);
    println!(
        r#"def split (k lo hi : Rat) : Option ((Rat × Rat) × (Rat × Rat)) := do
  if k.den ≠ 1 then return ← none
  let next ← add k 1
  let u ← cmp k hi
  let l ← cmp next lo
  return ((lo, if u = .lt then k else hi), (if l = .gt then next else lo, hi))

def dispatch (n : Nat) (kinds : Nat → VariableKind) (j left right : Nat) (s : Rat)
    (b : RustSplit.Box) : Option (RustSplit.Box × RustSplit.Box) := do
  if j ≥ n ∨ kinds j = .continuous then return ← none
  if left = right then return ← none
  let out ← split s (b j).1 (b j).2
  return ((fun i => if i = j then out.1 else b i), (fun i => if i = j then out.2 else b i))
"#
    );
}

pub fn rounding(name: &str, block: &Block, sign: &str, op: &str, method: &str) {
    same(
        block,
        &format!(
            "{{let q = self.numerator / self.denominator;
      if self.numerator {sign} 0 && self.numerator % self.denominator != 0 {{
        q.{method}(1).ok_or_else(limit)
      }} else {{Ok(q)}} }}"
        ),
    );
    println!(
        "def {name} (a : Rat) : Option Int :=
  let q := a.num.tdiv a.den
  if a.num {sign} 0 ∧ a.num.tmod a.den ≠ 0 then checked (q {op} 1) else some q
"
    );
}
