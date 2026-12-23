//! Multiparametric disaggregation (Teles, Castro and Matos 2012, "Global optimization of water
//! networks design using multiparametric disaggregation", Comput. Chem. Eng. 40; the relaxation
//! with a slack term: Kolodziej, Castro and Grossmann 2013, J. Global Optim. 57; scaled to the
//! box of the variable: Castro 2016, J. Global Optim. 64).
//!
//! In `w = x*y` one factor is written as `y = lo + (hi - lo)*(sum_l 2^-l z_l + r)` with binary
//! digits `z_l` and `0 <= r <= 2^-p`. The products `x*z_l` are exact with a binary factor and
//! `x*r` lies in its McCormick envelope. That is a relaxation, and with `r = 0` a restriction.
//! A vertex cover of the graph of the products says which variables get digits.
//!
//! The mixed-integer programs go to the portfolio of `mip`. The point of a relaxation is the
//! start of a local solve, that of a restriction as well, because it holds the rows only within
//! the tolerance of the program. Rounds add digits, then go on in smaller boxes around the best
//! point, whose digits are finer at the same size.
//!
//! Simplifications: base 2 with the zero digit eliminated instead of base 10, equal digits for
//! all variables, no bound contraction problems, and the values of the programs are not used as
//! bounds because nothing here proves them. `tree` gives the bound.
use super::mixed::Mixed;
use super::model::{Model, INF};
use super::tree::cover;
use crate::mip::problem::{Board, Completion, Pool, Problem};
use crate::mip::{portfolio, presolve::presolve};
use crate::mps;
use crate::util::{Clock, Rng};
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::sync::{Arc, Mutex};

/// Most products times digits in one program.
const SIZE: usize = 40_000;

struct Build {
    m: mps::Model,
}

impl Build {
    fn column(&mut self, cost: f64, lo: f64, hi: f64, integer: bool) -> usize {
        let m = &mut self.m;
        m.columns.push(String::new());
        m.cost.push(cost);
        m.lower.push(lo);
        m.upper.push(hi);
        m.integer.push(integer);
        m.cost.len() - 1
    }
    fn row(&mut self, row: Vec<(usize, f64)>, lo: f64, hi: f64) {
        let m = &mut self.m;
        m.row_names.push(String::new());
        m.rows.push(row.into_iter().filter(|t| t.1 != 0.0).collect());
        m.row_lower.push(lo);
        m.row_upper.push(hi);
    }
    /// `w` within the envelope of `x*y` on `x` in `a` and `y` in `[0, top]`.
    fn envelope(&mut self, w: usize, x: usize, y: usize, a: (f64, f64), top: f64) {
        self.row(vec![(w, 1.0), (y, -a.0)], 0.0, INF);
        self.row(vec![(w, 1.0), (y, -a.1)], -INF, 0.0);
        self.row(vec![(w, 1.0), (x, -top), (y, -a.1)], -a.1 * top, INF);
        self.row(vec![(w, 1.0), (x, -top), (y, -a.0)], -INF, -a.0 * top);
    }
}

/// The program with `digits` digits over the box. Its first columns are the variables of `p`.
fn program(p: &Model, lb: &[f64], ub: &[f64], digits: usize, exact: bool) -> Option<mps::Model> {
    let mut index: BTreeMap<(usize, usize), usize> = BTreeMap::new();
    let mut pairs = Vec::new();
    let off = (0..p.n).flat_map(|i| p.q.row(i).filter(move |t| t.0 < i).map(move |t| (i, t.0)));
    let square = (0..p.n).filter(|&j| p.qd[j] != 0.0).map(|j| (j, j));
    for (i, j) in off.chain(square).chain(p.quad.iter().map(|t| (t.i as usize, t.j as usize))) {
        index.entry((i.min(j), i.max(j))).or_insert_with(|| {
            pairs.push((i.min(j), i.max(j)));
            pairs.len() - 1
        });
    }
    if pairs.len() * digits > SIZE || pairs.iter().any(|&(i, j)| [lb[i], ub[i], lb[j], ub[j]].iter().any(|v| !v.is_finite())) {
        return None;
    }
    let unit = |j: usize| p.integer[j] && ub[j] - lb[j] <= 1.0;
    let mut b = Build { m: mps::Model { offset: p.constant, ..Default::default() } };
    for j in 0..p.n {
        b.column(p.c[j], lb[j], ub[j], p.integer[j]);
    }
    // Variables with one digit of their own need no others.
    let open: Vec<_> = pairs.iter().copied().filter(|&(i, j)| !unit(i) && !unit(j) && lb[i] < ub[i] && lb[j] < ub[j]).collect();
    let chosen = cover(p.n, &open, &|j| unit(j) || lb[j] == ub[j]);
    let mut coded: Vec<Option<(Vec<(usize, f64)>, usize, f64)>> = vec![None; p.n];
    let mut code = |b: &mut Build, j: usize| {
        if coded[j].is_none() {
            let wide = ub[j] - lb[j];
            let whole = p.integer[j] && wide < (1u64 << digits) as f64;
            let half = |l: usize| wide * 0.5f64.powi(l as i32);
            // The restriction gets its last digit twice, so that the grid reaches the upper bound.
            let (steps, rest): (Vec<f64>, f64) = if wide == 0.0 {
                (Vec::new(), 0.0)
            } else if unit(j) {
                (vec![wide], 0.0)
            } else if whole {
                ((0..digits).map(|l| (1u64 << l) as f64).filter(|&v| v <= wide).collect(), 0.0)
            } else if exact {
                ((1..=digits).chain([digits]).map(half).collect(), 0.0)
            } else {
                ((1..=digits).map(half).collect(), 0.5f64.powi(digits as i32))
            };
            let z: Vec<(usize, f64)> = steps.into_iter().map(|v| (b.column(0.0, 0.0, 1.0, true), v)).collect();
            let r = b.column(0.0, 0.0, rest, false);
            let mut row = vec![(j, 1.0), (r, -if wide > 0.0 { wide } else { 1.0 })];
            row.extend(z.iter().map(|&(k, v)| (k, -v)));
            b.row(row, lb[j], lb[j]);
            coded[j] = Some((z, r, rest));
        }
        coded[j].clone()
    };
    let mut product = Vec::new();
    for &(i, j) in &pairs {
        let (x, y) = if chosen[j] && (!chosen[i] || !unit(i)) { (i, j) } else { (j, i) };
        let (z, r, rest) = code(&mut b, y)?;
        let (range, wide) = ((lb[x], ub[x]), ub[y] - lb[y]);
        let w = b.column(0.0, -INF, INF, false);
        let mut row = vec![(w, 1.0), (x, -lb[y])];
        let ends = (range.0.min(0.0), range.1.max(0.0));
        for (k, step) in z {
            let part = b.column(0.0, ends.0, ends.1, false);
            b.envelope(part, x, k, range, 1.0);
            row.push((part, -step));
        }
        if rest > 0.0 {
            let part = b.column(0.0, ends.0 * rest, ends.1 * rest, false);
            b.envelope(part, x, r, range, rest);
            row.push((part, -wide));
        }
        b.row(row, 0.0, 0.0);
        product.push(w);
    }
    let w = |i: usize, j: usize| product[index[&(i.min(j), i.max(j))]];
    for j in 0..p.n {
        if p.qd[j] != 0.0 {
            b.m.cost[w(j, j)] += p.qd[j];
        }
        for (i, v) in p.q.row(j).filter(|t| t.0 < j) {
            b.m.cost[w(i, j)] += v;
        }
    }
    for r in 0..p.m {
        let mut row = BTreeMap::new();
        p.rows.row(r).for_each(|(j, v)| *row.entry(j).or_insert(0.0) += v);
        p.products(r).iter().for_each(|t| *row.entry(w(t.i as usize, t.j as usize)).or_insert(0.0) += t.v);
        b.row(row.into_iter().collect(), p.lo[r], p.hi[r]);
    }
    Some(b.m)
}

/// Best point of a program, and whether the search ended before the clock.
fn solve(model: &mps::Model, clock: &Clock, rng: &mut Rng) -> (Option<Vec<f64>>, bool) {
    let mut pool = Pool::new(model, *clock, Arc::new(Mutex::new(Board::default())));
    let Ok(reduced) = presolve(model, clock) else { return (None, true) };
    let small = reduced.model.clone();
    pool.through(reduced);
    let Ok(p) = Problem::new(&small, clock) else { return (None, true) };
    let mut completion = Completion::new(&p);
    portfolio::run(model, &small, &p, &mut pool, &mut completion, clock, rng);
    (pool.top().map(|t| t.x.iter().map(|v| v.float()).collect()), clock.left() > 0.02)
}

/// Rounds until the clock ends. `bounds` are finite where the model allows it.
pub fn search(m: &mut Mixed, clock: &Clock, rng: &mut Rng) -> Value {
    let p = m.p;
    let (mut relaxed, mut restricted, mut gains, mut ended) = (0, 0, 0, 0);
    let (mut digits, mut radius) = (1, 1.0f64);
    let mut idle = 0;
    while !clock.over() && idle < 12 {
        let (mut lb, mut ub) = (m.lb.clone(), m.ub.clone());
        if radius < 1.0 {
            if let Some(x) = &m.best.x {
                for j in 0..p.n {
                    if p.integer[j] && ub[j] - lb[j] <= 1.0 {
                        continue;
                    }
                    let half = 0.5 * radius * (ub[j] - lb[j]);
                    let near = if p.integer[j] { (x[j] - half).floor()..(x[j] + half).ceil() } else { x[j] - half..x[j] + half };
                    if half.is_finite() {
                        (lb[j], ub[j]) = (near.start.max(lb[j]).min(ub[j]), near.end.min(ub[j]).max(lb[j]));
                    }
                }
            }
        }
        let before = m.best.value;
        let mut solved = true;
        for exact in [false, true] {
            let Some(model) = program(p, &lb, &ub, digits, exact) else {
                if digits == 1 {
                    return json!({"skipped": "Products of variables without finite bounds, or too many"});
                }
                digits = 1;
                idle += 1;
                continue;
            };
            let (x, done) = solve(&model, &clock.slice(if exact { 0.1 } else { 0.2 }), rng);
            solved &= done;
            ended += usize::from(done);
            *(if exact { &mut restricted } else { &mut relaxed }) += 1;
            if let Some(x) = x {
                m.polish(&x[..p.n], clock);
            }
        }
        let gained = m.best.value < before;
        gains += usize::from(gained);
        idle = if gained { 0 } else { idle + 1 };
        // More digits as long as the programs are solved, else a smaller box.
        if radius == 1.0 && solved && digits < 8 {
            digits += 1;
        } else if m.best.x.is_some() {
            radius = if gained { radius.min(0.5) } else { radius * 0.5 };
            if radius < 0.02 {
                radius = 0.6;
                digits = (digits + 1).min(8);
            }
        } else {
            digits = digits % 6 + 1;
        }
    }
    json!({"relaxations": relaxed, "restrictions": restricted, "gains": gains, "finished": ended, "digits": digits})
}

#[cfg(test)]
mod tests {
    use super::*;

    /// min -x - y + z with x*y <= 3, x*x - z <= 1 and x + y <= 4 on [0, 3]^2, z in [0, 9].
    fn model(whole: bool) -> Model {
        let clock = Clock::new(1.0);
        let kinds = if whole { "0\n2\n1 1\n2 1\n" } else { "0\n0\n" };
        let text = format!(
            "t\nLGQ\nminimize\n3\n3\n0\n3\n1 -1\n2 -1\n3 1\n0\n2\n1 2 1 2\n2 1 1 2\n3\n2 3 -1\n3 1 1\n3 2 1\n1e30\n-1e30\n0\n4\n2\n1 3\n2 1\n0\n0\n3\n1\n3 9\n{kinds}"
        );
        Model::parse(text.as_bytes(), &clock).expect("a valid model")
    }

    fn values(p: &Model, digits: usize) -> [f64; 2] {
        [false, true].map(|exact| {
            let m = program(p, &p.lb, &p.ub, digits, exact).expect("finite bounds");
            let (x, done) = solve(&m, &Clock::new(20.0), &mut Rng::new(1));
            assert!(done);
            let x = x.expect("a point");
            if exact {
                assert!(p.violation(&x[..p.n]) < 1e-6, "{x:?}");
            }
            p.value(&x[..p.n])
        })
    }

    #[test]
    fn the_programs_enclose_the_optimum() {
        // x = 1, y = 3 and z = 0.
        let p = model(false);
        let mut last = f64::NEG_INFINITY;
        for digits in 1..5 {
            let [low, high] = values(&p, digits);
            assert!(low <= -4.0 + 1e-6 && high >= -4.0 - 1e-6 && low >= last - 1e-6, "{digits}: {low} {high}");
            last = low;
        }
        assert!(last > -4.3, "{last}");
    }

    #[test]
    fn digits_of_integers_are_exact() {
        let [low, high] = values(&model(true), 2);
        assert!((low + 4.0).abs() < 1e-6 && (high + 4.0).abs() < 1e-6, "{low} {high}");
    }
}
