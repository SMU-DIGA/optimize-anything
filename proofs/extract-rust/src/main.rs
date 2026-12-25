//! Restricted source-to-Lean translator for solver-core. Unsupported syntax
//! is a review failure. Run through scripts/check-equivalence.py.
mod branch;
mod checker;
use quote::ToTokens;
use std::{collections::BTreeMap, env, fs, path::Path};
use syn::{Block, Expr, ImplItem, ImplItemFn, Item, Stmt};

fn tokens(x: &impl ToTokens) -> String {
    x.to_token_stream().to_string()
}

fn exact(x: &impl ToTokens, pattern: &str) {
    // Compare token streams, retaining string literal contents.
    let expected = pattern.parse::<proc_macro2::TokenStream>();
    assert_eq!(
        tokens(x),
        expected.unwrap().to_string(),
        "unsupported syntax"
    );
}

// Print only names introduced by the supported signatures and local patterns.
fn ident(name: &str) -> &str {
    match name {
        "self" => "a",
        "rhs" => "b",
        "g" | "g1" | "g2" | "n" | "d" | "left" | "right" | "sign" | "numerator" | "denominator"
        | "gcd" => name,
        "Self :: ONE" => "1",
        "Self :: ZERO" | "Rational :: ZERO" => "0",
        "Ordering :: Equal" => ".eq",
        "sum" => "s",
        "a" => "ab.1",
        "b" => "ab.2",
        _ => panic!("unknown identifier {name}"),
    }
}

fn arithmetic(name: &str) -> &'static str {
    match name {
        "checked_add" => "add",
        "checked_sub" => "sub",
        "checked_mul" => "mul",
        "checked_div" => "div",
        "checked_neg" => "neg",
        "checked_cmp" => "cmp",
        _ => panic!("unknown Rational method {name}"),
    }
}

fn expr(x: &Expr) -> String {
    match x {
        Expr::Path(_) => ident(&tokens(x)).into(),
        Expr::Lit(l) if matches!(l.lit, syn::Lit::Int(_)) => {
            let v = tokens(x);
            assert!(v.chars().all(|c| c.is_ascii_digit()));
            v
        }
        Expr::Field(f) => {
            let field = match tokens(&f.member).as_str() {
                "numerator" => "num",
                "denominator" => "den",
                other => panic!("unexpected field {other}"),
            };
            format!("{}.{field}", expr(&f.base))
        }
        Expr::Unary(u) if tokens(x) == "* b" => expr(&u.expr),
        Expr::Unary(u) if matches!(u.op, syn::UnOp::Neg(_)) => format!("-{}", expr(&u.expr)),
        Expr::Reference(r) if r.mutability.is_none() => expr(&r.expr),
        Expr::Paren(p) => expr(&p.expr),
        Expr::Try(t) => format!("(← {})", expr(&t.expr)),
        Expr::Binary(b) => {
            let l = expr(&b.left);
            let r = expr(&b.right);
            match tokens(&b.op).as_str() {
                "==" => format!("{l} = {r}"),
                "!=" => format!("decide ({l}) != decide ({r})"),
                "<" => format!("{l} < {r}"),
                "||" => format!("{l} ∨ {r}"),
                // Rust rounds signed division toward zero. Natural divisions
                // are restricted to magnitudes and positive denominators.
                "/" if l.ends_with(".num") => format!("({l}.tdiv {r})"),
                "/" if l.ends_with(".den") || matches!(l.as_str(), "n" | "d") => {
                    format!("({l} / {r} : Nat)")
                }
                "*" if r == "sign" => format!("((↑{l} : Int) * sign)"),
                op => panic!("unsupported operator {op}"),
            }
        }
        Expr::MethodCall(m) => {
            assert!(m.turbofish.is_none());
            let recv = expr(&m.receiver);
            let method = m.method.to_string();
            if method == "ok_or_else" {
                exact(&m.args, "limit");
                return recv;
            }
            let args = m.args.iter().map(expr).collect::<Vec<_>>();
            match (method.as_str(), args.as_slice()) {
                ("is_zero", []) => format!("{recv}.num = 0"),
                ("is_negative", []) => format!("{recv}.num < 0"),
                ("cmp", [rhs]) => format!("compare {recv} {rhs}"),
                ("checked_abs", []) => format!("checkedAbs {recv}"),
                ("checked_neg", []) if recv.ends_with(".num") => format!("checked (-{recv})"),
                ("checked_mul" | "checked_add", [rhs])
                    if !matches!(recv.as_str(), "a" | "b" | "s" | "ab.1" | "ab.2") =>
                {
                    let op = if method == "checked_mul" { "*" } else { "+" };
                    format!("checked (({recv} : Int) {op} ({rhs} : Int))")
                }
                (op, []) => format!("{} {recv}", arithmetic(op)),
                (op, [rhs]) => format!("{} {recv} {rhs}", arithmetic(op)),
                _ => panic!("unsupported method call {}", tokens(m)),
            }
        }
        Expr::Call(c) => {
            if tokens(&c.func) == "Err" {
                assert_eq!(c.args.len(), 1);
                let Expr::Call(err) = &c.args[0] else {
                    panic!()
                };
                exact(&err.func, "ModelError::unsupported");
                assert_eq!(err.args.len(), 1);
                assert!(matches!(err.args[0], Expr::Lit(_)));
                return "return ← none".into();
            }
            let args = c.args.iter().map(expr).collect::<Vec<_>>();
            match (tokens(&c.func).as_str(), args.as_slice()) {
                ("gcd", [a, b]) => format!("RustRational.gcd {a} {b}"),
                ("Self :: new", [a, b]) => format!("create {a} {b}"),
                ("Ok", [a]) => format!("return {a}"),
                _ => panic!("unsupported call {}", tokens(x)),
            }
        }
        Expr::Struct(s) => {
            exact(&s.path, "Self");
            assert!(s.rest.is_none() && s.fields.len() == 2);
            exact(&s.fields[0].member, "numerator");
            exact(&s.fields[1].member, "denominator");
            format!(
                "mkRat {} {}",
                expr(&s.fields[0].expr),
                expr(&s.fields[1].expr)
            )
        }
        Expr::If(branch) => {
            let (_, otherwise) = branch.else_branch.as_ref().unwrap();
            let Expr::Block(other) = &**otherwise else {
                panic!()
            };
            let then = one(&branch.then_branch);
            let other = one(&other.block);
            format!(
                "if {} then {} else {}",
                expr(&branch.cond),
                expr(then),
                expr(other)
            )
        }
        _ => panic!("unsupported expression {}", tokens(x)),
    }
}

fn one(b: &Block) -> &Expr {
    let [Stmt::Expr(e, None)] = b.stmts.as_slice() else {
        panic!("unexpected block")
    };
    e
}

fn block(b: &Block) {
    for stmt in &b.stmts {
        let line = match stmt {
            Stmt::Local(loc) => {
                assert!(loc.attrs.is_empty());
                let name = tokens(&loc.pat);
                assert_eq!(ident(&name), name);
                let init = loc.init.as_ref().unwrap();
                assert!(init.diverge.is_none());
                let kind = if name == "sign" { " : Int" } else { "" };
                format!("let {name}{kind} := {}", expr(&init.expr))
            }
            Stmt::Expr(Expr::If(t), None) if t.else_branch.is_none() => {
                let [Stmt::Expr(Expr::Return(ret), _)] = t.then_branch.stmts.as_slice() else {
                    panic!()
                };
                format!(
                    "if {} then {}",
                    expr(&t.cond),
                    expr(ret.expr.as_ref().unwrap())
                )
            }
            Stmt::Expr(x, None) => expr(x),
            _ => panic!("unsupported statement {}", tokens(stmt)),
        };
        println!("  {line}");
    }
}

fn lift(method: &ImplItemFn) {
    let name = method.sig.ident.to_string();
    let (lean, params, args, result) = match name.as_str() {
        "new" => (
            "create",
            "numerator: i128, denominator: i128",
            "(numerator denominator : Int)",
            "Rat",
        ),
        "checked_neg" => ("neg", "self", "(a : Rat)", "Rat"),
        "checked_cmp" => ("cmp", "self, rhs: Self", "(a b : Rat)", "Ordering"),
        s => (arithmetic(s), "self, rhs: Self", "(a b : Rat)", "Rat"),
    };
    let ty = if result == "Rat" { "Self" } else { result };
    exact(
        &method.sig,
        &format!("fn {name}({params}) -> Result<{ty}, ModelError>"),
    );
    println!("def {lean} {args} : Option {result} := do");
    block(&method.block);
    println!();
}

fn main() {
    let path = env::args_os().nth(1).unwrap();
    if Path::new(&path).is_file() {
        return branch::lift(syn::parse_file(&fs::read_to_string(&path).unwrap()).unwrap());
    }
    let load = |name: &str| {
        syn::parse_file(&fs::read_to_string(Path::new(&path).join(name)).unwrap()).unwrap()
    };
    let file = load("rational.rs");
    let mut records = file.items.iter().filter_map(|item| match item {
        Item::Struct(s) if s.ident == "Rational" => Some(s),
        _ => None,
    });
    exact(
        &records.next().unwrap().fields,
        "{numerator:i128,denominator:i128,}",
    );
    assert!(records.next().is_none());
    let mut methods = BTreeMap::new();
    let mut loops = 0;
    let mut constants = 0;
    for item in &file.items {
        match item {
            Item::Fn(f) if f.sig.ident == "gcd" => {
                exact(
                    f,
                    "fn gcd(mut a:i128,mut b:i128)->i128 {while b!=0{let r=a%b;a=b;b=r;}a}",
                );
                loops += 1;
            }
            Item::Impl(i) if i.trait_.is_none() && tokens(&i.self_ty) == "Rational" => {
                for child in &i.items {
                    match child {
                        ImplItem::Fn(f) => {
                            assert!(f.attrs.is_empty());
                            assert!(methods.insert(f.sig.ident.to_string(), f).is_none());
                        }
                        ImplItem::Const(c) if c.ident == "ZERO" || c.ident == "ONE" => {
                            let value = if c.ident == "ZERO" { 0 } else { 1 };
                            exact(
                                c,
                                &format!(
                                    "pub const {}:Self=Self{{numerator:{value},denominator:1,}};",
                                    c.ident
                                ),
                            );
                            constants += 1;
                        }
                        _ => {}
                    }
                }
            }
            _ => {}
        }
    }
    assert_eq!((loops, constants), (1, 2));
    exact(
        methods["is_zero"],
        "pub fn is_zero(self)->bool {self.numerator == 0}",
    );
    exact(
        methods["is_negative"],
        "pub fn is_negative(self)->bool {self.numerator < 0}",
    );
    println!("-- Generated by proofs/extract-rust from solver-core and solver-checker. Do not edit.\nimport OptimizeProofs.RustChecker\nimport OptimizeProofs.RustSplit\nimport OptimizeProofs.RustPromotion\n\nnamespace OptimizeProofs.FromRust\nopen RustRational\nset_option autoImplicit false\n");
    for name in [
        "new",
        "checked_neg",
        "checked_add",
        "checked_sub",
        "checked_mul",
        "checked_div",
        "checked_cmp",
    ] {
        lift(methods[name]);
    }
    let lib = load("lib.rs");
    let mut dots = lib.items.iter().filter_map(|i| match i {
        Item::Fn(f) if f.sig.ident == "dot" => Some(f),
        _ => None,
    });
    let dot = dots.next().unwrap();
    assert!(dots.next().is_none());
    exact(
        &dot.sig,
        "fn dot(left: &[Rational],right: &[Rational])->Result<Rational,ModelError>",
    );
    let [guard, Stmt::Expr(Expr::MethodCall(fold), None)] = dot.block.stmts.as_slice() else {
        panic!()
    };
    exact(
        guard,
        r#"if left.len()!=right.len(){return Err(ModelError::unsupported("向量长度不一致。"));}"#,
    );
    exact(&fold.receiver, "left.iter().zip(right)");
    assert!(fold.method == "try_fold" && fold.args.len() == 2);
    let Expr::Closure(step) = &fold.args[1] else {
        panic!()
    };
    exact(&step.inputs, "sum,(a,b)");
    let Expr::Block(body) = &*step.body else {
        panic!()
    };
    println!("def dot (xs ys : List Rat) : Option Rat := do\n  if xs.length ≠ ys.length then return ← none\n  (xs.zip ys).foldlM (fun s ab => do {}) {}\n",expr(one(&body.block)),expr(&fold.args[0]));
    exact(
        methods["is_integer"],
        "pub fn is_integer(self)->bool {self.denominator==1}",
    );
    for (name, sign, op, method) in [
        ("floor", "<", "-", "checked_sub"),
        ("ceil", ">", "+", "checked_add"),
    ] {
        checker::rounding(name, &methods[name].block, sign, op, method);
    }
    checker::promotion(load("../../solver-checker/src/exact.rs"));
    checker::check(load("../../solver-checker/src/lib.rs"));
    checker::split(load("../../solver-checker/src/mip.rs"));
    println!("end OptimizeProofs.FromRust");
}
