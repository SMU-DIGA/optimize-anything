//! Quadratic models of QPLIB (Furini et al. 2019): binary, integer, mixed and
//! continuous variables, quadratic objective and rows, both senses.
//!
//! `auto` looks at the rows and the variable types only and picks one of
//! - `relink`, `assignment`, `groups`, `weighted` for pure binary models (`binary`),
//! - `ordering` when the rows describe linear orders (`ordering`),
//! - `clusters` when they describe partitions of a set (`clusters`),
//! - `mixed`, local solvers with multistart or dives and neighbourhoods (`mixed`, `nlp`),
//! - `jump`, weighted one-variable moves on any model (`jump`),
//! - `vertex`, coordinate tabu search over a finite box (`boxes`).
//!
//! `mdt` is multiparametric disaggregation, mixed-integer programs with digits for one factor
//! of each product (`mdt`). `auto` and `mdt` end with a branch and bound whose tree the checker
//! repeats (`tree`), unless the model is convex or too large. The other methods report the
//! interval bound only.
//!
//! `parse` only evaluates the model at a pseudo-random point, for comparing the
//! parser with the one of the checker.
mod binary;
mod bounds;
mod boxes;
mod clusters;
mod jump;
mod ldl;
mod mdt;
mod mixed;
mod model;
mod nlp;
mod ordering;
mod tree;

use crate::{util::Clock, util::Rng, Context, Outcome};
use binary::Binary;
use model::{Model, INF};
use serde_json::{json, Value};

pub const METHODS: &[&str] = &["auto", "relink", "assignment", "groups", "weighted", "ordering", "clusters", "jump", "mixed", "vertex", "mdt", "parse"];

/// Largest relative row violation of an accepted point. The checker allows 1e-6.
const ACCEPT: f64 = 8e-7;
/// Most products of a binary model whose bound `auto` spends time on. Beyond, not even the root ends.
const PRODUCTS: usize = 12_000;
/// A point within this violation replaces any looser one, whatever its value. Models
/// with large multipliers would otherwise be won by using up the tolerance.
const TIGHT: f64 = 1e-8;

/// A free cost variable that occurs in one row only, `z = (side - g(x))/a`.
/// Moving `g` into the objective removes the row that made the model quadratic.
struct Epigraph {
    var: usize,
    row: usize,
    a: f64,
    side: f64,
}

/// A free variable that one short equation defines, `x = (side - rest)/a`.
/// Cones written as `x^2 + v^2 <= w^2` with `v, w = (t -+ b)/2` become `x^2 <= b*t`,
/// which local solvers handle far better.
struct Definition {
    var: usize,
    row: usize,
    a: f64,
    side: f64,
}

pub struct Incumbent<'a> {
    original: &'a Model,
    /// The original without its defined variables.
    folded: &'a Model,
    defined: &'a [Definition],
    epigraph: Option<&'a Epigraph>,
    clock: Clock,
    pub x: Option<Vec<f64>>,
    pub value: f64,
    miss: f64,
    trace: Vec<(f64, f64)>,
}

impl Incumbent<'_> {
    /// Takes a point of the searched model if it is feasible and better.
    pub fn offer(&mut self, x: &[f64]) -> bool {
        let mut x = x.to_vec();
        let p = self.original;
        p.snap(&mut x);
        if let Some(e) = self.epigraph {
            x[e.var] = 0.0;
            let g = self.folded.activity(e.row, &x);
            x[e.var] = ((e.side - g) / e.a).max(p.lb[e.var]).min(p.ub[e.var]);
        }
        for d in self.defined {
            // Three spare bits keep sums like `t + b` exact, their squares must cancel later.
            for (j, _) in p.rows.row(d.row).filter(|t| !p.integer[t.0]) {
                let grid = (x[j].abs().max(1e-300).log2().floor() - 49.0).exp2();
                x[j] = ((x[j] / grid).round() * grid).max(p.lb[j]).min(p.ub[j]);
            }
            x[d.var] = 0.0;
            x[d.var] = (d.side - p.activity(d.row, &x)) / d.a;
        }
        let value = p.value(&x);
        let loose = self.x.is_some() && self.miss > TIGHT;
        if !(value < self.value || self.x.is_none() || loose) || !value.is_finite() {
            return false;
        }
        let miss = p.violation(&x);
        if self.x.is_some() && (miss > TIGHT && !loose || value >= self.value && miss > TIGHT) {
            return false;
        }
        if miss > ACCEPT {
            self.miss = self.miss.min(miss);
            return false;
        }
        self.value = value;
        self.miss = miss;
        self.trace.push((self.clock.elapsed(), p.sign * value));
        self.x = Some(x);
        true
    }
}

fn fold(p: &Model) -> Option<(Model, Vec<Definition>)> {
    let mut role = vec![0u8; p.n]; // 1 for defined variables, 2 for those that define others
    let mut row_of = vec![usize::MAX; p.n];
    let mut gone = vec![false; p.m];
    let mut defined = Vec::new();
    for r in 0..p.m {
        if p.lo[r] != p.hi[r] || p.rows.len(r) > 3 || !p.products(r).is_empty() {
            continue;
        }
        let free = |j: usize| {
            !p.integer[j] && p.lb[j] == -INF && p.ub[j] == INF && p.c[j] == 0.0 && p.qd[j] == 0.0 && p.q.len(j) == 0 && p.cols.len(j) == 1 && role[j] == 0
        };
        let Some((var, a)) = p.rows.row(r).find(|&(j, a)| a != 0.0 && free(j)) else { continue };
        if p.rows.row(r).any(|(j, _)| j != var && role[j] == 1) || p.uses_start[var] == p.uses_start[var + 1] {
            continue;
        }
        p.rows.row(r).for_each(|(j, _)| role[j] = 2);
        role[var] = 1;
        row_of[var] = r;
        gone[r] = true;
        defined.push(Definition { var, row: r, a, side: p.lo[r] });
    }
    if defined.is_empty() {
        return None;
    }
    // Every variable as constant and linear terms.
    let expand = |j: usize| -> (f64, Vec<(u32, f64)>) {
        let r = row_of[j];
        if r == usize::MAX {
            return (0.0, vec![(j as u32, 1.0)]);
        }
        let a = p.rows.row(r).find(|t| t.0 == j).map_or(1.0, |t| t.1);
        (p.lo[r] / a, p.rows.row(r).filter(|t| t.0 != j).map(|(i, v)| (i as u32, -v / a)).collect())
    };
    let mut linear: Vec<(u32, u32, f64)> = Vec::new();
    let (mut lo, mut hi) = (p.lo.clone(), p.hi.clone());
    let mut quad = Vec::new();
    for r in 0..p.m {
        if gone[r] {
            (lo[r], hi[r]) = (-INF, INF);
            continue;
        }
        if p.products(r).iter().all(|t| role[t.i as usize] != 1 && role[t.j as usize] != 1) {
            quad.extend_from_slice(p.products(r));
            linear.extend(p.rows.row(r).map(|(j, v)| (r as u32, j as u32, v)));
            continue;
        }
        let mut constant = 0.0;
        let mut first = std::collections::BTreeMap::new();
        let mut second = std::collections::BTreeMap::new();
        for t in p.products(r) {
            let ((a, x), (b, y)) = (expand(t.i as usize), expand(t.j as usize));
            constant += t.v * a * b;
            x.iter().for_each(|&(i, v)| *first.entry(i).or_insert(0.0) += t.v * v * b);
            y.iter().for_each(|&(i, v)| *first.entry(i).or_insert(0.0) += t.v * v * a);
            for &(i, v) in &x {
                for &(j, w) in &y {
                    *second.entry((i.max(j), i.min(j))).or_insert(0.0) += t.v * v * w;
                }
            }
        }
        (lo[r], hi[r]) = (lo[r] - constant, hi[r] - constant);
        p.rows.row(r).for_each(|(j, v)| *first.entry(j as u32).or_insert(0.0) += v);
        linear.extend(first.into_iter().filter(|t| t.1 != 0.0).map(|(j, v)| (r as u32, j, v)));
        quad.extend(second.into_iter().filter(|t| t.1 != 0.0).map(|((i, j), v)| model::Product { row: r as u32, i, j, v }));
    }
    let (mut lb, mut ub) = (p.lb.clone(), p.ub.clone());
    defined.iter().for_each(|d| (lb[d.var], ub[d.var]) = (0.0, 0.0));
    let off: Vec<(u32, u32, f64)> = (0..p.n).flat_map(|i| p.q.row(i).filter(move |t| t.0 < i).map(move |(j, v)| (i as u32, j as u32, v))).collect();
    let mut out = Model::build(p.n, p.m, p.sign, p.constant, p.c.clone(), p.qd.clone(), &off, &linear, quad, [lo, hi, lb, ub], p.integer.clone());
    out.convex = p.convex;
    Some((out, defined))
}

fn epigraph(p: &Model) -> Option<(Model, Epigraph)> {
    if p.q.index.is_empty() && p.qd.iter().all(|v| *v == 0.0) {
        let mut costs = (0..p.n).filter(|&j| p.c[j] != 0.0);
        let (z, None) = (costs.next()?, costs.next()) else { return None };
        if p.integer[z] || p.cols.len(z) != 1 || p.uses_start[z] != p.uses_start[z + 1] {
            return None;
        }
        let (r, a) = p.cols.row(z).next()?;
        if a == 0.0 || p.products(r).is_empty() {
            return None;
        }
        let equal = p.lo[r] == p.hi[r];
        let up = p.c[z] / a > 0.0;
        let (side, other) = if up { (p.lo[r], p.hi[r]) } else { (p.hi[r], p.lo[r]) };
        if !side.is_finite() || !equal && other.is_finite() {
            return None;
        }
        // The cheap side of `z` can be clamped afterwards unless the row is an equation.
        let (mut l, mut u) = (p.lb[z], p.ub[z]);
        if !equal {
            if p.c[z] > 0.0 { l = -INF } else { u = INF }
        }
        let k = -p.c[z] / a;
        let mut q = p.clone();
        q.c[z] = 0.0;
        q.constant += p.c[z] * side / a;
        for (j, v) in p.rows.row(r).filter(|t| t.0 != z) {
            q.c[j] += k * v;
        }
        let mut off = Vec::new();
        for t in p.products(r) {
            if t.i == t.j { q.qd[t.i as usize] += k * t.v } else { off.push((t.i, t.j, k * t.v)) }
        }
        let ends = [side - a * l, side - a * u].map(|v| if v.is_nan() { side } else { v });
        let (mut lo, mut hi) = (p.lo.clone(), p.hi.clone());
        (lo[r], hi[r]) = (ends[0].min(ends[1]), ends[0].max(ends[1]));
        let keep = lo[r] > -INF || hi[r] < INF;
        let (mut lb, mut ub) = (p.lb.clone(), p.ub.clone());
        (lb[z], ub[z]) = (0.0, 0.0);
        let linear: Vec<(u32, u32, f64)> = (0..p.m)
            .filter(|&i| keep || i != r)
            .flat_map(|i| p.rows.row(i).filter(move |t| t.0 != z).map(move |(j, v)| (i as u32, j as u32, v)))
            .collect();
        let quad = p.quad.iter().copied().filter(|t| keep || t.row as usize != r).collect();
        let mut built = Model::build(p.n, p.m, p.sign, q.constant, q.c, q.qd, &off, &linear, quad, [lo, hi, lb, ub], p.integer.clone());
        built.convex = p.convex && !equal;
        return Some((built, Epigraph { var: z, row: r, a, side }));
    }
    None
}

fn parse_only(p: &Model, seed: u64) -> Outcome {
    let x: Vec<f64> = (0..p.n).map(|j| ((j as u64 * 7919 + seed) % 17) as f64 / 8.0 - 1.0).collect();
    let rows: f64 = (0..p.m).map(|r| (r % 13 + 1) as f64 * p.activity(r, &x)).sum();
    let sum = |v: &[f64]| v.iter().enumerate().filter(|t| t.1.is_finite()).map(|(i, v)| (i % 7 + 1) as f64 * v).sum::<f64>();
    let open = |v: &[f64]| v.iter().filter(|v| v.is_infinite()).count();
    Outcome {
        method: "parse".into(),
        stats: json!({
            "value": p.sign * p.value(&x), "rows": rows, "lo": sum(&p.lo), "hi": sum(&p.hi), "lb": sum(&p.lb), "ub": sum(&p.ub),
            "open": [open(&p.lo), open(&p.hi), open(&p.lb), open(&p.ub)], "integers": p.integer.iter().filter(|&&i| i).count(),
        }),
        ..Outcome::default()
    }
}

pub fn run(data: &[u8], context: &Context) -> Result<Outcome, String> {
    let original = Model::parse(data, &context.clock)?;
    let method = context.method.as_deref().unwrap_or("auto");
    if method == "parse" {
        return Ok(parse_only(&original, context.seed));
    }
    // Writing the answer needs time as well.
    let reserve = 0.02 + 4e-7 * original.n as f64 + 1e-8 * original.rows.index.len() as f64;
    let clock = context.clock.slice(1.0 - reserve / context.clock.left().max(1e-9));
    let mut rng = Rng::new(context.seed);
    let folded = fold(&original);
    let (folded, defined) = folded.as_ref().map_or((&original, &[][..]), |(p, d)| (p, &d[..]));
    let reduced = epigraph(folded);
    let (p, link) = reduced.as_ref().map_or((folded, None), |(p, e)| (p, Some(e)));
    let mut best = Incumbent { original: &original, folded, defined, epigraph: link, clock: context.clock, x: None, value: INF, miss: INF, trace: Vec::new() };
    let (mut lb, mut ub) = (p.lb.clone(), p.ub.clone());
    let mut prop = bounds::Propagator::new(p);
    prop.push_all(p);
    if !prop.run(p, &mut lb, &mut ub, 20_000_000) {
        // Propagation works in floating point, so a claimed conflict only discards its bounds.
        (lb, ub) = (p.lb.clone(), p.ub.clone());
    }
    let binary = p.pure_binary();
    let finite = (0..p.n).all(|j| p.lb[j].is_finite() && p.ub[j].is_finite());
    let need = |ok: bool, what: &str| if ok { Ok(()) } else { Err(format!("Method {method} needs {what}")) };
    let mut used = method.to_string();
    let mut stats = json!({});
    let mut tree_stats = Value::Null;
    let mut found = None;
    // Convex models keep the interval bound, because the tree knows no convexity beyond squares.
    let dense = binary && p.q.index.len() > 2 * PRODUCTS;
    let mut proof = if p.convex || dense || method != "auto" && method != "mdt" { None } else { tree::Tree::new(&original) };
    let whole = clock;
    // Searches over binaries stop improving late, so the tree gets little of their time.
    let clock = if proof.is_some() { clock.slice(0.9) } else { clock };
    // Orders are integral by themselves, so continuous variables may take part.
    let unit_box = (0..p.n).all(|j| p.lb[j] == 0.0 && p.ub[j] == 1.0);
    if unit_box && p.m > 0 && (method == "ordering" || method == "auto") {
        let b = Binary::new(p, &p.lb, &p.ub);
        if let Some(o) = ordering::detect(&b) {
            used = "ordering".into();
            ordering::search(&b, &o, &clock, &mut rng, &mut |x| best.offer(x));
        }
    }
    if binary && p.m > 0 && (method == "clusters" || method == "auto") {
        let b = Binary::new(p, &p.lb, &p.ub);
        if let Some(c) = clusters::detect(&b) {
            used = "clusters".into();
            clusters::search(&b, &c, &clock, &mut rng, &mut |x| best.offer(x));
        }
    }
    match method {
        _ if used == "clusters" && best.x.is_some() => {}
        "clusters" => return Err("Method clusters needs binary variables and the triangle rows of a partition".into()),
        _ if used == "ordering" && best.x.is_some() => {}
        "ordering" => return Err("Method ordering needs the triangle rows of linear orders and no others".into()),
        "auto" | "relink" | "assignment" | "groups" | "weighted" if binary || method != "auto" => {
            need(binary, "a model with binary variables only")?;
            let b = Binary::new(p, &lb, &ub);
            let square = binary::square(&b);
            let chosen = binary::partition(&b);
            if method == "auto" {
                used = if p.m == 0 { "relink" } else if square.is_some() { "assignment" } else if chosen.is_some() { "groups" } else { "weighted" }.into();
            }
            let mut report = |x: &[f64]| best.offer(x);
            match used.as_str() {
                "relink" => {
                    need(p.m == 0, "a model without rows")?;
                    binary::relink(&b, &clock, &mut rng, &mut report);
                }
                "assignment" => {
                    let s = square.ok_or("Method assignment needs the rows of a square assignment and no others")?;
                    binary::assignment(&b, &s, &clock, &mut rng, &mut report);
                }
                "groups" => {
                    let g = chosen.ok_or("Method groups needs disjoint choose-one rows over all variables")?;
                    if method == "auto" {
                        // The penalty search crosses broken groups and leaves basins that hold the annealing.
                        binary::groups(&b, &g, &clock.slice(0.6), &mut rng, &mut report);
                        used = "groups+weighted".into();
                        binary::weighted(&b, None, &clock, &mut rng, &mut report);
                    } else {
                        binary::groups(&b, &g, &clock, &mut rng, &mut report);
                    }
                }
                _ => binary::weighted(&b, None, &clock, &mut rng, &mut report),
            }
        }
        "jump" => {
            let x: Vec<f64> = (0..p.n).map(|j| 0f64.max(lb[j]).min(ub[j])).collect();
            jump::jump(p, &x, INF, false, &clock, &mut rng, &mut |x| best.offer(x));
        }
        "vertex" => {
            need(p.m == 0 && finite, "a finite box and no rows")?;
            boxes::vertex(p, &clock, &mut rng, &mut |x| best.offer(x));
        }
        _ => {
            used = method.replace("auto", "mixed");
            let share = if method == "mdt" { 0.1 } else if proof.is_some() { 0.75 } else { 1.0 };
            let clock = whole;
            let mut m = mixed::Mixed::new(p, lb, ub, &mut best, clock.slice(share), rng);
            m.search();
            if method == "mdt" {
                let part = whole.slice(if proof.is_some() { 0.5 } else { 1.0 });
                stats["programs"] = mdt::search(&mut m, &part, &mut Rng::new(context.seed));
                if stats["programs"].get("skipped").is_some() {
                    m.clock = part;
                    m.search();
                }
            }
            if let Some(t) = &mut proof.take() {
                let start = m.best.value;
                t.run(&whole.slice(0.97), start, &mut |x, clock| {
                    if !x.is_empty() {
                        m.polish(x, clock);
                    }
                    m.best.value
                });
                tree_stats = t.stats();
                found = t.proof();
            }
            (stats["solves"], stats["dives"]) = (json!(m.solves), json!(m.dives));
        }
    }
    if let Some(t) = &mut proof {
        let value = best.value;
        t.run(&whole.slice(0.97), value, &mut |_, _| value);
        tree_stats = t.stats();
        found = t.proof();
    }
    stats["tree"] = tree_stats;
    let mut bound = if original.q.index.len() < 20_000_000 { bounds::interval(&original) } else { None };
    let mut evidence = if bound.is_some() { json!({"kind": "interval"}) } else { Value::Null };
    if let Some((v, tree)) = found.filter(|t| t.0.is_finite() && bound.is_none_or(|b| t.0 > b)) {
        (bound, evidence) = (Some(v), tree);
    }
    stats["used"] = json!(used);
    stats["violation"] = json!(if best.miss.is_finite() { Some(best.miss) } else { None });
    let solution = best.x.as_ref().map_or(Value::Null, |x| {
        let number = |(j, &v): (usize, &f64)| {
            if original.integer[j] && v.abs() < 9e15 {
                json!(v as i64)
            } else if defined.is_empty() {
                json!(v)
            } else {
                // The shortest decimal of a number is not its value. Cancelling squares need the value.
                let text = format!("{v:.60}");
                json!(text.trim_end_matches('0').trim_end_matches('.'))
            }
        };
        Value::Array(x.iter().enumerate().map(number).collect())
    });
    Ok(Outcome {
        method: used,
        objective: best.x.is_some().then_some(original.sign * best.value),
        bound: bound.map(|v| original.sign * v),
        solution,
        evidence,
        trace: best.trace,
        stats,
    })
}
