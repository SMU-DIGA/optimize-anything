//! Local search for models whose variables are all binary.
//!
//! - `relink`: path relinking with one-flip tabu search for unconstrained models
//!   (Glover, Lü and Hao 2010; Wang, Lü, Glover and Hao 2012). Simplified: greedy
//!   paths only and a plain replacement of the worst elite solution. Partition
//!   crossover comes first and annealing gives half of the starting points.
//! - `assignment`: robust tabu search on pair exchanges (Taillard 1991) for
//!   permutation rows. The objective may be any quadratic form of the
//!   assignment, so an exchange is evaluated from flip gains and six products.
//! - `groups`: simulated annealing (Connolly 1990) and tabu search in turn, on moves
//!   inside disjoint choose-one rows and on exchanges between two of them. The
//!   other rows are weighted penalties.
//! - `weighted`: one-flip tabu search with adaptive row weights and strategic
//!   oscillation, joined by swaps when the rows are few and dense, and by
//!   ejection chains that repair equality rows.
use super::model::{Csr, Model};
use crate::util::{Clock, Rng};

/// A binary model without its fixed variables. Rows keep one coefficient per
/// entry. Quadratic rows update it whenever a partner flips.
pub struct Binary {
    pub vars: Vec<u32>,
    pub n: usize,
    fixed: Vec<f64>,
    c: Vec<f64>,
    q: Csr,
    row_start: Vec<usize>,
    entry_var: Vec<u32>,
    entry_value: Vec<f64>,
    entry_row: Vec<u32>,
    /// Entries of every variable.
    of_start: Vec<usize>,
    of: Vec<u32>,
    /// Partner entries of the products in quadratic rows.
    partner: Csr,
    lo: Vec<f64>,
    hi: Vec<f64>,
}

/// What a search hands to the caller: a point of the full model.
pub type Report<'a> = &'a mut dyn FnMut(&[f64]) -> bool;

impl Binary {
    pub fn new(model: &Model, lb: &[f64], ub: &[f64]) -> Self {
        let mut at = vec![u32::MAX; model.n];
        let mut vars = Vec::new();
        for j in 0..model.n {
            if lb[j] < ub[j] {
                at[j] = vars.len() as u32;
                vars.push(j as u32);
            }
        }
        let n = vars.len();
        let mut c = vec![0.0; n];
        let mut off = Vec::new();
        for (a, &j) in vars.iter().enumerate() {
            let j = j as usize;
            c[a] = model.c[j] + model.qd[j];
            for (i, v) in model.q.row(j) {
                if at[i] == u32::MAX {
                    c[a] += v * lb[i];
                } else if v != 0.0 {
                    off.push((a as u32, at[i], v));
                }
            }
        }
        off.sort_unstable_by_key(|t| (t.0, t.1));
        off.dedup_by(|b, a| {
            let same = (a.0, a.1) == (b.0, b.1);
            if same {
                a.2 += b.2;
            }
            same
        });
        let q = Csr::new(n, off.iter().copied());
        let mut b = Self {
            n, vars, fixed: lb.to_vec(), c, q, row_start: vec![0], entry_var: Vec::new(), entry_value: Vec::new(), entry_row: Vec::new(),
            of_start: Vec::new(), of: Vec::new(), partner: Csr::default(), lo: Vec::new(), hi: Vec::new(),
        };
        let mut slot = vec![usize::MAX; n];
        let mut pairs = Vec::new();
        for r in 0..model.m {
            let base = b.entry_var.len();
            let row = b.lo.len() as u32;
            let mut shift = 0.0;
            let mut add = |b: &mut Self, a: u32, v: f64| -> usize {
                let s = &mut slot[a as usize];
                if *s == usize::MAX || *s < base || *s >= b.entry_var.len() || b.entry_var[*s] != a {
                    *s = b.entry_var.len();
                    b.entry_var.push(a);
                    b.entry_value.push(0.0);
                    b.entry_row.push(row);
                }
                b.entry_value[*s] += v;
                *s
            };
            for (j, v) in model.rows.row(r) {
                if at[j] == u32::MAX {
                    shift += v * lb[j];
                } else {
                    add(&mut b, at[j], v);
                }
            }
            let kept = pairs.len();
            for t in model.products(r) {
                let (i, j) = (t.i as usize, t.j as usize);
                match (at[i] != u32::MAX, at[j] != u32::MAX) {
                    (true, true) if i == j => _ = add(&mut b, at[i], t.v),
                    (true, true) => {
                        let (e, f) = (add(&mut b, at[i], 0.0), add(&mut b, at[j], 0.0));
                        pairs.push((e as u32, f as u32, t.v));
                        pairs.push((f as u32, e as u32, t.v));
                    }
                    (true, false) => _ = add(&mut b, at[i], t.v * lb[j]),
                    (false, true) => _ = add(&mut b, at[j], t.v * lb[i]),
                    _ => shift += t.v * lb[i] * lb[j],
                }
            }
            let (lo, hi) = (model.lo[r] - shift, model.hi[r] - shift);
            // Rows that no point of the box can break are dropped.
            let low: f64 = b.entry_value[base..].iter().map(|v| v.min(0.0)).sum();
            let high: f64 = b.entry_value[base..].iter().map(|v| v.max(0.0)).sum();
            if pairs.len() == kept && low >= lo - 1e-9 && high <= hi + 1e-9 {
                b.entry_var.truncate(base);
                b.entry_value.truncate(base);
                b.entry_row.truncate(base);
                continue;
            }
            b.lo.push(lo);
            b.hi.push(hi);
            b.row_start.push(b.entry_var.len());
        }
        let by_var = Csr::new(n, b.entry_var.iter().enumerate().map(|(e, &v)| (v, e as u32, 0.0)));
        b.of_start = by_var.start;
        b.of = by_var.index;
        b.partner = Csr::new(b.entry_var.len(), pairs.iter().copied());
        b
    }
    pub fn m(&self) -> usize {
        self.lo.len()
    }
    pub fn full(&self, x: &[f64]) -> Vec<f64> {
        let mut out = self.fixed.clone();
        self.vars.iter().zip(x).for_each(|(&j, &v)| out[j as usize] = v);
        out
    }
    pub fn row(&self, r: usize) -> impl Iterator<Item = (u32, f64)> + '_ {
        (self.row_start[r]..self.row_start[r + 1]).map(|e| (self.entry_var[e], self.entry_value[e]))
    }
    pub fn sides(&self, r: usize) -> (f64, f64) {
        (self.lo[r], self.hi[r])
    }
    pub fn has_products(&self, r: usize) -> bool {
        (self.row_start[r]..self.row_start[r + 1]).any(|e| self.partner.len(e) > 0)
    }
    /// Rows `sum x = k` with unit coefficients and no products, as `(row, k)`.
    fn unit_rows(&self) -> Vec<(usize, f64)> {
        (0..self.m())
            .filter(|&r| {
                let e = self.row_start[r]..self.row_start[r + 1];
                self.lo[r] == self.hi[r] && e.clone().all(|e| self.entry_value[e] == 1.0 && self.partner.len(e) == 0)
            })
            .map(|r| (r, self.lo[r]))
            .collect()
    }
    fn row_vars(&self, r: usize) -> &[u32] {
        &self.entry_var[self.row_start[r]..self.row_start[r + 1]]
    }
}

/// A point with the gain of every flip, for the objective and for the penalties.
pub struct State<'a> {
    b: &'a Binary,
    pub x: Vec<f64>,
    /// `1 - 2x`, the change of a variable when it flips.
    pub s: Vec<f64>,
    pub gain: Vec<f64>,
    pub value: f64,
    coef: Vec<f64>,
    pub act: Vec<f64>,
    weight: Vec<f64>,
    pen: Vec<f64>,
    widest: Vec<f64>,
    /// Rows left out of the penalties because the moves keep them.
    skip: Vec<bool>,
    violated: Vec<u32>,
    seat: Vec<u32>,
}

impl<'a> State<'a> {
    pub fn new(b: &'a Binary, x: Vec<f64>, skip: Vec<bool>, weight: Vec<f64>) -> Self {
        let m = b.m();
        let mut s = Self {
            b, s: x.iter().map(|v| 1.0 - 2.0 * v).collect(), x, gain: vec![0.0; b.n], value: 0.0, coef: Vec::new(), act: vec![0.0; m], weight,
            pen: vec![0.0; b.n], widest: vec![0.0; m], skip, violated: Vec::new(), seat: vec![u32::MAX; m],
        };
        for r in 0..m {
            let quad = (b.row_start[r]..b.row_start[r + 1]).any(|e| b.partner.len(e) > 0);
            s.widest[r] = if quad { f64::INFINITY } else { b.entry_value[b.row_start[r]..b.row_start[r + 1]].iter().fold(0.0, |a, v| a.max(v.abs())) };
        }
        s.refresh();
        s
    }
    /// Recomputes everything from `x`.
    pub fn refresh(&mut self) {
        let b = self.b;
        self.value = 0.0;
        for i in 0..b.n {
            self.s[i] = 1.0 - 2.0 * self.x[i];
            let cross: f64 = b.q.row(i).map(|(j, v)| v * self.x[j]).sum();
            self.gain[i] = self.s[i] * (b.c[i] + cross);
            self.value += self.x[i] * (b.c[i] + 0.5 * cross);
        }
        self.coef.clone_from(&b.entry_value);
        self.act.fill(0.0);
        for e in 0..self.coef.len() {
            let x = self.x[b.entry_var[e] as usize];
            let mut cross = 0.0;
            for (f, v) in b.partner.row(e) {
                cross += v * self.x[b.entry_var[f] as usize];
            }
            self.act[b.entry_row[e] as usize] += x * (self.coef[e] + 0.5 * cross);
            self.coef[e] += cross;
        }
        self.pen.fill(0.0);
        self.violated.clear();
        self.seat.fill(u32::MAX);
        for r in 0..b.m() {
            if !self.skip[r] {
                self.row_pen(r, 1.0);
                self.note(r);
            }
        }
    }
    pub fn miss(&self, r: usize, a: f64) -> f64 {
        let v = (self.b.lo[r] - a).max(a - self.b.hi[r]);
        // Rounding of activities must not look like a violation.
        if v > 1e-7 { v } else { 0.0 }
    }
    fn note(&mut self, r: usize) {
        let bad = self.miss(r, self.act[r]) > 0.0;
        if bad && self.seat[r] == u32::MAX {
            self.seat[r] = self.violated.len() as u32;
            self.violated.push(r as u32);
        } else if !bad && self.seat[r] != u32::MAX {
            let at = self.seat[r] as usize;
            self.violated.swap_remove(at);
            if let Some(&o) = self.violated.get(at) {
                self.seat[o as usize] = at as u32;
            }
            self.seat[r] = u32::MAX;
        }
    }
    fn quiet(&self, r: usize) -> bool {
        self.act[r] - self.b.lo[r] >= self.widest[r] && self.b.hi[r] - self.act[r] >= self.widest[r]
    }
    /// Adds `sign` times the penalty changes that row `r` gives to its variables.
    fn row_pen(&mut self, r: usize, sign: f64) {
        if self.quiet(r) {
            return;
        }
        let (a, k) = (self.act[r], self.weight[r] * sign);
        let now = self.miss(r, a);
        for e in self.b.row_start[r]..self.b.row_start[r + 1] {
            let j = self.b.entry_var[e] as usize;
            let new = self.miss(r, a + self.coef[e] * self.s[j]);
            self.pen[j] += k * (new - now);
        }
    }
    fn raise(&mut self, r: usize, by: f64) {
        self.weight[r] += by;
        let old = std::mem::replace(&mut self.weight[r], by);
        self.row_pen(r, 1.0);
        self.weight[r] = old;
    }
    pub fn flip(&mut self, j: usize) {
        let b = self.b;
        let dx = self.s[j];
        for p in b.of_start[j]..b.of_start[j + 1] {
            let r = b.entry_row[b.of[p] as usize] as usize;
            if !self.skip[r] {
                self.row_pen(r, -1.0);
            }
        }
        self.value += self.gain[j];
        self.x[j] += dx;
        self.s[j] = -dx;
        self.gain[j] = -self.gain[j];
        let range = b.q.start[j]..b.q.start[j + 1];
        for (&i, &v) in b.q.index[range.clone()].iter().zip(&b.q.value[range]) {
            self.gain[i as usize] += v * dx * self.s[i as usize];
        }
        for p in b.of_start[j]..b.of_start[j + 1] {
            let e = b.of[p] as usize;
            let r = b.entry_row[e] as usize;
            self.act[r] += self.coef[e] * dx;
            for q in b.partner.start[e]..b.partner.start[e + 1] {
                self.coef[b.partner.index[q] as usize] += b.partner.value[q] * dx;
            }
            if !self.skip[r] {
                self.row_pen(r, 1.0);
                self.note(r);
            }
        }
    }
    fn penalty(&self) -> f64 {
        self.violated.iter().map(|&r| self.weight[r as usize] * self.miss(r as usize, self.act[r as usize])).sum()
    }
    fn feasible(&self) -> bool {
        self.violated.is_empty()
    }
}

/// Typical size of a flip gain, the unit for weights and temperatures.
pub fn unit(s: &State) -> f64 {
    let mut g: Vec<f64> = s.gain.iter().map(|v| v.abs()).filter(|&v| v > 0.0).collect();
    if g.is_empty() {
        return 1.0;
    }
    let k = g.len() / 2;
    *g.select_nth_unstable_by(k, f64::total_cmp).1
}

struct Qubo<'a> {
    b: &'a Binary,
    dense: Vec<f64>,
}

impl Qubo<'_> {
    fn flip(&self, x: &mut [f64], s: &mut [f64], gain: &mut [f64], j: usize) {
        let n = self.b.n;
        let dx = s[j];
        x[j] += dx;
        s[j] = -dx;
        let own = -gain[j];
        if self.dense.is_empty() {
            for (i, v) in self.b.q.row(j) {
                gain[i] += v * dx * s[i];
            }
        } else {
            for ((g, v), s) in gain.iter_mut().zip(&self.dense[j * n..(j + 1) * n]).zip(&*s) {
                *g += v * dx * s;
            }
        }
        gain[j] = own;
    }
    fn gains(&self, x: &[f64]) -> (Vec<f64>, Vec<f64>, f64) {
        let s: Vec<f64> = x.iter().map(|v| 1.0 - 2.0 * v).collect();
        let mut value = 0.0;
        let gain = (0..self.b.n)
            .map(|i| {
                let cross: f64 = self.b.q.row(i).map(|(j, v)| v * x[j]).sum();
                value += x[i] * (self.b.c[i] + 0.5 * cross);
                s[i] * (self.b.c[i] + cross)
            })
            .collect();
        (s, gain, value)
    }
    /// Metropolis sweeps with geometric cooling. Chains and grids of couplings need the
    /// slow growth of domains that a single descent cannot give.
    fn cool(&self, x: &mut [f64], sweeps: usize, clock: &Clock, rng: &mut Rng) {
        let (mut s, mut gain, _) = self.gains(x);
        let hot = gain.iter().map(|g| g.abs()).sum::<f64>() / self.b.n as f64;
        let step = 0.01f64.powf(1.0 / sweeps as f64);
        let mut heat = hot.max(1e-12);
        for _ in 0..sweeps {
            if clock.over() {
                return;
            }
            for i in 0..self.b.n {
                if gain[i] <= 0.0 || gain[i] < 20.0 * heat && rng.unit() < (-gain[i] / heat).exp() {
                    self.flip(x, &mut s, &mut gain, i);
                }
            }
            heat *= step;
        }
    }
    /// One-flip tabu search. Leaves the best point in `x` and returns its value.
    fn tabu(&self, x: &mut Vec<f64>, patience: usize, clock: &Clock, rng: &mut Rng) -> f64 {
        let n = self.b.n;
        let (mut s, mut gain, mut value) = self.gains(x);
        let mut until = vec![0usize; n];
        let mut best = value;
        let mut top = x.clone();
        let mut fresh = true;
        let (mut now, mut last) = (0usize, 0usize);
        let tenure = (n / [100, 25, 10][rng.below(3)]).max(5).min(n / 4 + 1);
        while now - last < patience {
            now += 1;
            if now % 64 == 0 && clock.over() {
                break;
            }
            let (mut pick, mut low, mut ties) = (usize::MAX, f64::INFINITY, 0);
            for i in 0..n {
                if gain[i] <= low && (until[i] <= now || value + gain[i] < best - 1e-9) {
                    if gain[i] < low {
                        ties = 0;
                    }
                    ties += 1;
                    if ties == 1 || rng.below(ties) == 0 {
                        pick = i;
                    }
                    low = gain[i];
                }
            }
            if pick == usize::MAX {
                continue;
            }
            if fresh && low >= 0.0 && value < best + 1e-9 && value <= best {
                top.copy_from_slice(x);
                fresh = false;
            }
            value += low;
            self.flip(x, &mut s, &mut gain, pick);
            until[pick] = now + tenure + rng.below(10);
            if value < best - 1e-9 {
                best = value;
                last = now;
                fresh = true;
                top.copy_from_slice(x);
            }
        }
        *x = top;
        best
    }
}

/// Puts `x` in the place of the worst elite solution if it is new and better.
fn replace(elite: &mut [(f64, Vec<f64>)], pairs: &mut Vec<(usize, usize)>, value: f64, x: Vec<f64>) {
    let Some(worst) = (0..elite.len()).max_by(|&a, &b| elite[a].0.total_cmp(&elite[b].0)) else { return };
    if value < elite[worst].0 && elite.iter().all(|e| e.1 != x) {
        elite[worst] = (value, x);
        pairs.retain(|p| p.0 != worst && p.1 != worst);
        for i in (0..elite.len()).filter(|&i| i != worst) {
            pairs.push((i, worst));
            pairs.push((worst, i));
        }
    }
}

/// Flips every connected part of the difference to `y` that improves `x`. Returns the value.
/// For a mirrored model the complement of `y` serves as well.
fn combine(b: &Binary, x: &mut [f64], y: &[f64], weak: f64, mirrored: bool, rng: &mut Rng) -> f64 {
    let mut order: Vec<usize> = (0..b.n).collect();
    rng.shuffle(&mut order);
    for flip in 0..1 + usize::from(mirrored) {
        let differs: Vec<bool> = (0..b.n).map(|i| (x[i] != y[i]) != (flip == 1)).collect();
        let mut seen = vec![false; b.n];
        for &root in &order {
            if !differs[root] || seen[root] {
                continue;
            }
            seen[root] = true;
            let mut part = vec![root];
            let mut head = 0;
            while head < part.len() {
                for (j, v) in b.q.row(part[head]) {
                    if v.abs() > weak && differs[j] && !std::mem::replace(&mut seen[j], true) {
                        part.push(j);
                    }
                }
                head += 1;
            }
            // Flip one after another and take it back when the sum is not negative.
            let mut total = 0.0;
            for &i in &part {
                let cross: f64 = b.q.row(i).map(|(j, v)| v * x[j]).sum();
                total += (1.0 - 2.0 * x[i]) * (b.c[i] + cross);
                x[i] = 1.0 - x[i];
            }
            if total >= -1e-9 {
                part.iter().for_each(|&i| x[i] = 1.0 - x[i]);
            }
        }
    }
    (0..b.n).map(|i| x[i] * (b.c[i] + 0.5 * b.q.row(i).map(|(j, v)| v * x[j]).sum::<f64>())).sum()
}

pub fn relink(b: &Binary, clock: &Clock, rng: &mut Rng, report: Report) {
    let n = b.n;
    if n == 0 {
        report(&b.full(&[]));
        return;
    }
    let mut dense = Vec::new();
    if n <= 3000 && b.q.index.len() * 8 > n * n {
        dense = vec![0.0; n * n];
        for i in 0..n {
            for (j, v) in b.q.row(i) {
                dense[i * n + j] += v;
            }
        }
    }
    let q = Qubo { b, dense };
    let patience = (20 * n).clamp(2_000, 20_000);
    let widest = b.q.value.iter().fold(0.0f64, |a, v| a.max(v.abs()));
    // A cut keeps its value when all variables flip.
    let mirrored = (0..n).all(|i| (b.c[i] + 0.5 * b.q.row(i).map(|t| t.1).sum::<f64>()).abs() < 1e-9);
    let size = 16;
    let mut best = f64::INFINITY;
    let mut rounds = 0;
    while !clock.over() {
        let mut elite: Vec<(f64, Vec<f64>)> = Vec::new();
        let mut pairs: Vec<(usize, usize)> = Vec::new();
        let mut keep = |value: f64, x: &[f64]| {
            if value < best - 1e-9 {
                best = value;
                report(&b.full(x));
            }
        };
        let mut tries = 0;
        while elite.len() < size && tries < 3 * size && !clock.over() {
            tries += 1;
            let mut x: Vec<f64> = (0..n).map(|_| f64::from(u8::from(rng.unit() < 0.5))).collect();
            if tries % 2 == 1 {
                q.cool(&mut x, 100 << rng.below(5), clock, rng);
            }
            let value = q.tabu(&mut x, patience, clock, rng);
            keep(value, &x);
            if elite.iter().all(|e| e.1 != x) {
                elite.push((value, x));
            }
        }
        for i in 0..elite.len() {
            for j in 0..i {
                pairs.push((i, j));
                pairs.push((j, i));
            }
        }
        while !pairs.is_empty() && !clock.over() {
            let (from, to) = pairs.swap_remove(rng.below(pairs.len()));
            let mut x = elite[from].1.clone();
            let mut open: Vec<usize> = (0..n).filter(|&i| x[i] != elite[to].1[i]).collect();
            let far = open.len();
            if far < 4 {
                continue;
            }
            {
                // On sparse models the difference falls into independent parts. Taking the
                // better side of each gives a child no worse than both parents
                // (partition crossover, Tinos, Whitley and Chicano 2015). Weak products are
                // ignored at random for the parts but never for their value.
                let weak = [0.0, 0.01, 0.05, 0.2][rng.below(4)] * widest;
                let value = combine(b, &mut x, &elite[to].1, weak, mirrored, rng);
                if value < elite[from].0.min(elite[to].0) - 1e-9 {
                    let value = q.tabu(&mut x, patience, clock, rng);
                    keep(value, &x);
                    replace(&mut elite, &mut pairs, value, x);
                    continue;
                }
                x.clone_from(&elite[from].1);
            }
            let (mut s, mut gain, mut value) = q.gains(&x);
            // The best point of the greedy path that is not close to an end.
            let mut found: Option<(f64, Vec<f64>)> = None;
            let edge = (far / 3).max(1).min(far / 2);
            for step in 1..far {
                let k = (0..open.len()).min_by(|&a, &b| gain[open[a]].total_cmp(&gain[open[b]])).unwrap_or(0);
                let j = open.swap_remove(k);
                value += gain[j];
                q.flip(&mut x, &mut s, &mut gain, j);
                if step >= edge && step <= far - edge && found.as_ref().is_none_or(|f| value < f.0) {
                    found = Some((value, x.clone()));
                }
            }
            let Some((_, mut x)) = found else { continue };
            let value = q.tabu(&mut x, patience, clock, rng);
            keep(value, &x);
            replace(&mut elite, &mut pairs, value, x);
        }
        rounds += 1;
        if rounds > 1_000_000 {
            break;
        }
    }
}

/// Permutation structure: the variable of every (row, column) of a square.
pub struct Square {
    side: usize,
    at: Vec<u32>,
}

/// Every variable lies in one choose-one row of each of two families, and the families form a full square.
pub fn square(b: &Binary) -> Option<Square> {
    let rows = b.unit_rows();
    if rows.len() != b.m() || rows.iter().any(|r| r.1 != 1.0) || b.n == 0 {
        return None;
    }
    let side = rows.len() / 2;
    if side < 2 || side * side != b.n || rows.len() != 2 * side || (0..b.n).any(|j| b.of_start[j + 1] - b.of_start[j] != 2) {
        return None;
    }
    // The first row and everything disjoint from it make up the first family.
    let mut second = vec![false; b.m()];
    for &j in b.row_vars(0) {
        for p in b.of_start[j as usize]..b.of_start[j as usize + 1] {
            let r = b.entry_row[b.of[p] as usize] as usize;
            second[r] |= r != 0;
        }
    }
    let mut number = vec![0usize; b.m()];
    let (mut one, mut two) = (0, 0);
    for r in 0..b.m() {
        let k = if second[r] { &mut two } else { &mut one };
        number[r] = *k;
        *k += 1;
    }
    if one != side || two != side {
        return None;
    }
    let mut at = vec![u32::MAX; b.n];
    for j in 0..b.n {
        let [r, s] = [0, 1].map(|k| b.entry_row[b.of[b.of_start[j] + k] as usize] as usize);
        let (r, c) = match (second[r], second[s]) {
            (false, true) => (number[r], number[s]),
            (true, false) => (number[s], number[r]),
            _ => return None,
        };
        at[r * side + c] = j as u32;
    }
    (!at.contains(&u32::MAX)).then_some(Square { side, at })
}

/// Symmetric product matrix as a lookup, dense when it fits.
pub struct Lookup<'a> {
    n: usize,
    dense: Vec<f32>,
    q: &'a Csr,
}

impl<'a> Lookup<'a> {
    pub fn new(b: &'a Binary) -> Self {
        let exact = b.q.value.iter().all(|&v| f64::from(v as f32) == v);
        let mut dense = Vec::new();
        if exact && b.n <= 6000 {
            dense = vec![0.0; b.n * b.n];
            for i in 0..b.n {
                for (j, v) in b.q.row(i) {
                    dense[i * b.n + j] = v as f32;
                }
            }
        }
        Self { n: b.n, dense, q: &b.q }
    }
    pub fn get(&self, i: usize, j: usize) -> f64 {
        if !self.dense.is_empty() {
            return f64::from(self.dense[i * self.n + j]);
        }
        let r = self.q.start[i]..self.q.start[i + 1];
        self.q.index[r.clone()].binary_search(&(j as u32)).map_or(0.0, |p| self.q.value[r.start + p])
    }
}

pub fn assignment(b: &Binary, sq: &Square, clock: &Clock, rng: &mut Rng, report: Report) {
    let k = sq.side;
    let q = Lookup::new(b);
    let var = |r: usize, c: usize| sq.at[r * k + c] as usize;
    let point = |to: &[usize]| {
        let mut x = vec![0.0; b.n];
        to.iter().enumerate().for_each(|(r, &c)| x[var(r, c)] = 1.0);
        x
    };
    let mut best = f64::INFINITY;
    let mut elite: Vec<(f64, Vec<usize>)> = Vec::new();
    while !clock.over() {
        let mut to: Vec<usize> = (0..k).collect();
        if elite.len() < 8 {
            rng.shuffle(&mut to);
        } else {
            // Restart from a good permutation with a random cycle over some rows.
            to.clone_from(&elite[rng.below(elite.len())].1);
            let mut pick: Vec<usize> = (0..k).collect();
            rng.shuffle(&mut pick);
            pick.truncate((2 + rng.below(k / 2 + 1)).min(k));
            let first = to[pick[0]];
            for w in 1..pick.len() {
                to[pick[w - 1]] = to[pick[w]];
            }
            to[pick[pick.len() - 1]] = first;
        }
        let mut s = State::new(b, point(&to), vec![true; b.m()], vec![0.0; b.m()]);
        let mut until = vec![0usize; b.n];
        let mut local = (s.value, to.clone());
        let mut last = 0usize;
        let mut now = 0usize;
        let patience = 300 * k + 40 * k * k;
        let aspire = 5 * k * k;
        while now - last < patience {
            now += 1;
            if now % 16 == 0 && clock.over() {
                break;
            }
            let (mut pick, mut low, mut forced) = ((0, 0), f64::INFINITY, false);
            for r in 1..k {
                for t in 0..r {
                    let (a, e) = (var(r, to[r]), var(t, to[t]));
                    let (c, d) = (var(r, to[t]), var(t, to[r]));
                    let delta = s.gain[a] + s.gain[e] + s.gain[c] + s.gain[d] + q.get(a, e) + q.get(c, d)
                        - q.get(a, c) - q.get(a, d) - q.get(e, c) - q.get(e, d);
                    let tabu = until[c] > now && until[d] > now;
                    let old = until[c] + aspire < now && until[d] + aspire < now;
                    let wish = s.value + delta < local.0 - 1e-9;
                    if tabu && !wish {
                        continue;
                    }
                    let first = old && now > aspire;
                    if (first && !forced) || (first == forced && delta < low) {
                        (pick, low, forced) = ((r, t), delta, first);
                    }
                }
            }
            let (r, t) = pick;
            if r == t {
                continue;
            }
            for (row, col) in [(r, to[r]), (t, to[t])] {
                let v = var(row, col);
                until[v] = now + (k * 9 / 10 + rng.below(k / 5 + 2)).max(2);
            }
            for v in [var(r, to[r]), var(t, to[t]), var(r, to[t]), var(t, to[r])] {
                s.flip(v);
            }
            to.swap(r, t);
            if s.value < local.0 - 1e-9 {
                local = (s.value, to.clone());
                last = now;
                if local.0 < best - 1e-9 {
                    best = local.0;
                    report(&b.full(&s.x));
                }
            }
            if now % 100_000 == 0 {
                s.refresh();
            }
        }
        if best == f64::INFINITY {
            best = local.0;
            report(&b.full(&point(&local.1)));
        }
        if elite.iter().all(|e| e.1 != local.1) {
            elite.push(local);
            elite.sort_by(|a, b| a.0.total_cmp(&b.0));
            elite.truncate(8);
        } else if k <= 3 {
            break;
        }
    }
}

/// Disjoint choose-one rows that cover all variables, widest cover first.
pub fn partition(b: &Binary) -> Option<Vec<usize>> {
    let mut rows = b.unit_rows();
    rows.retain(|r| r.1 == 1.0);
    let mut taken = vec![false; b.n];
    let mut left = b.n;
    let mut chosen = Vec::new();
    for (r, _) in rows {
        let v = b.row_vars(r);
        if v.iter().all(|&j| !taken[j as usize]) {
            v.iter().for_each(|&j| taken[j as usize] = true);
            left -= v.len();
            chosen.push(r);
        }
    }
    (left == 0 && b.n > 0).then_some(chosen)
}

/// Walk over one chosen variable per group.
struct Seats<'a> {
    members: Vec<&'a [u32]>,
    now_in: Vec<usize>,
    /// Product of every variable with the chosen one of its group.
    pair: Vec<f64>,
    group_of: Vec<u32>,
    /// Position of a variable in its group, the label of an exchange.
    label: Vec<u32>,
    shared: Vec<bool>,
}

impl Seats<'_> {
    fn relate(&mut self, b: &Binary, g: usize) {
        self.members[g].iter().for_each(|&i| self.pair[i as usize] = 0.0);
        for (i, v) in b.q.row(self.now_in[g]) {
            if self.group_of[i] as usize == g {
                self.pair[i] = v;
            }
        }
    }
    fn seat(&mut self, s: &mut State, g: usize, j: usize) {
        s.flip(self.now_in[g]);
        s.flip(j);
        self.now_in[g] = j;
        self.relate(s.b, g);
    }
    fn delta(&self, s: &State, alpha: f64, g: usize, j: usize, touched: &mut Vec<(u32, f64)>) -> f64 {
        let i = self.now_in[g];
        let f = alpha * (s.gain[i] + s.gain[j] - self.pair[j]);
        f + if self.shared[g] { joint(s, &[i, j], touched) } else { s.pen[i] + s.pen[j] }
    }
}

/// Exact penalty change when all of `flips` flip together. Rows with products
/// between two of them are counted with the product of their changes.
fn joint(s: &State, flips: &[usize], touched: &mut Vec<(u32, f64)>) -> f64 {
    let b = s.b;
    touched.clear();
    for (k, &j) in flips.iter().enumerate() {
        for p in b.of_start[j]..b.of_start[j + 1] {
            let e = b.of[p] as usize;
            let r = b.entry_row[e];
            if s.skip[r as usize] {
                continue;
            }
            let mut by = s.coef[e] * s.s[j];
            for (f, v) in b.partner.row(e) {
                let i = b.entry_var[f] as usize;
                if flips[..k].contains(&i) {
                    by += v * s.s[i] * s.s[j];
                }
            }
            match touched.iter_mut().find(|t| t.0 == r) {
                Some(t) => t.1 += by,
                None => touched.push((r, by)),
            }
        }
    }
    touched
        .iter()
        .map(|&(r, by)| {
            let r = r as usize;
            s.weight[r] * (s.miss(r, s.act[r] + by) - s.miss(r, s.act[r]))
        })
        .sum()
}

/// One cooling from `hot` with a fixed number of trial moves.
#[allow(clippy::too_many_arguments)]
fn anneal(
    s: &mut State, seats: &mut Seats, q: &Lookup, alpha: f64, hot: f64, trials: usize, clock: &Clock, rng: &mut Rng, best: &mut f64,
    elite: &mut Vec<usize>, report: &mut dyn FnMut(&[f64]) -> bool,
) {
    let count = seats.members.len();
    let cool = (2e-3f64).powf(1.0 / (trials / 256).max(1) as f64);
    let mut heat = hot;
    let mut touched = Vec::new();
    for t in 0..trials {
        if t % 256 == 0 {
            heat *= cool;
            if clock.over() {
                return;
            }
        }
        let g = rng.below(count);
        let size = seats.members[g].len();
        if size < 2 {
            continue;
        }
        let i = seats.now_in[g];
        if count > 1 && t % 3 == 0 {
            // Two groups trade their labels.
            let h = (g + 1 + rng.below(count - 1)) % count;
            let k = seats.now_in[h];
            let (a, c) = (seats.label[k] as usize, seats.label[i] as usize);
            if a == c || a >= size || c >= seats.members[h].len() {
                continue;
            }
            let (j, l) = (seats.members[g][a] as usize, seats.members[h][c] as usize);
            let cross = q.get(i, k) - q.get(i, l) - q.get(j, k) + q.get(j, l);
            let f = alpha * (s.gain[i] + s.gain[j] - seats.pair[j] + s.gain[k] + s.gain[l] - seats.pair[l] + cross)
                + if s.b.m() > count { joint(s, &[i, j, k, l], &mut touched) } else { 0.0 };
            if f <= 0.0 || rng.unit() < (-f / heat).exp() {
                seats.seat(s, g, j);
                seats.seat(s, h, l);
            } else {
                continue;
            }
        } else {
            let j = seats.members[g][rng.below(size)] as usize;
            if j == i {
                continue;
            }
            let f = seats.delta(s, alpha, g, j, &mut touched);
            if f <= 0.0 || rng.unit() < (-f / heat).exp() {
                seats.seat(s, g, j);
            } else {
                continue;
            }
        }
        if s.value < *best - 1e-9 && s.feasible() {
            *best = s.value;
            elite.clone_from(&seats.now_in);
            report(&s.b.full(&s.x));
        }
    }
}

pub fn groups(b: &Binary, chosen: &[usize], clock: &Clock, rng: &mut Rng, report: Report) {
    let n = b.n;
    let count = chosen.len();
    let mut skip = vec![false; b.m()];
    chosen.iter().for_each(|&r| skip[r] = true);
    let members: Vec<&[u32]> = chosen.iter().map(|&r| b.row_vars(r)).collect();
    // Groups whose variables meet in another row need the exact pair penalty.
    let mut shared = vec![false; count];
    let mut seen = vec![usize::MAX; b.m()];
    for (g, v) in members.iter().enumerate() {
        for p in v.iter().flat_map(|&j| b.of_start[j as usize]..b.of_start[j as usize + 1]) {
            let r = b.entry_row[b.of[p] as usize] as usize;
            shared[g] |= !skip[r] && seen[r] == g;
            seen[r] = g;
        }
    }
    let mut x = vec![0.0; n];
    let now_in: Vec<usize> = members.iter().map(|v| v[rng.below(v.len())] as usize).collect();
    now_in.iter().for_each(|&j| x[j] = 1.0);
    let mut group_of = vec![0u32; n];
    let mut label = vec![0u32; n];
    for (g, v) in members.iter().enumerate() {
        for (k, &j) in v.iter().enumerate() {
            group_of[j as usize] = g as u32;
            label[j as usize] = k as u32;
        }
    }
    let mut seats = Seats { members, now_in, pair: vec![0.0; n], group_of, label, shared };
    (0..count).for_each(|g| seats.relate(b, g));
    let q = Lookup::new(b);
    let mut s = State::new(b, x, skip, vec![0.0; b.m()]);
    let scale = unit(&s);
    for r in 0..b.m() {
        s.weight[r] = if s.widest[r].is_finite() && s.widest[r] > 0.0 { scale / s.widest[r] } else { scale };
    }
    s.refresh();
    let base = s.weight.clone();
    let mut tough = base.clone();
    let mut alpha = 1.0f64;
    let mut touched = Vec::new();
    // Typical uphill step, the unit of the temperature.
    let (mut hot, mut many) = (0.0, 0);
    for _ in 0..2000 {
        let g = rng.below(count);
        let j = seats.members[g][rng.below(seats.members[g].len())] as usize;
        let f = if j == seats.now_in[g] { 0.0 } else { seats.delta(&s, alpha, g, j, &mut touched) };
        if f > 0.0 {
            hot += f;
            many += 1;
        }
    }
    let hot = 0.5 * hot / many.max(1) as f64;
    let mut until = vec![0usize; n];
    let mut best = f64::INFINITY;
    let mut elite: Vec<usize> = seats.now_in.clone();
    let mut now = 0usize;
    let mut trials = 200 * n.max(500);
    let patience = (10 * n).clamp(2_000, 20_000);
    for round in 0usize.. {
        if clock.over() || seats.members.iter().all(|v| v.len() < 2) {
            break;
        }
        // Every third cooling starts from the best point at a lower temperature.
        let warm = round % 3 == 2 && best < f64::INFINITY;
        let from: Vec<usize> = if warm { elite.clone() } else { seats.members.iter().map(|v| v[rng.below(v.len())] as usize).collect() };
        seats.now_in = from;
        s.x.fill(0.0);
        seats.now_in.iter().for_each(|&j| s.x[j] = 1.0);
        alpha = 1.0;
        s.weight.clone_from(&tough);
        s.refresh();
        (0..count).for_each(|g| seats.relate(b, g));
        let start = if warm { 0.1 * hot } else { hot };
        anneal(&mut s, &mut seats, &q, alpha, alpha * start, trials, clock, rng, &mut best, &mut elite, report);
        trials = (trials * 2).min(50_000_000);
        // Rows that a cooling leaves broken weigh more from now on, and short coolings from
        // a low temperature bring the point back to them.
        for r in 0..b.m() {
            tough[r] = (tough[r] * 0.85).max(base[r]);
        }
        for _ in 0..12 {
            if s.feasible() || clock.over() {
                break;
            }
            s.violated.iter().for_each(|&r| tough[r as usize] *= 2.0);
            s.weight.clone_from(&tough);
            s.refresh();
            (0..count).for_each(|g| seats.relate(b, g));
            anneal(&mut s, &mut seats, &q, alpha, 0.05 * hot, trials / 16, clock, rng, &mut best, &mut elite, report);
        }
        until.fill(0);
        let mut local = f64::INFINITY;
        let (mut last, mut run) = (now, 0i64);
        while now - last <= patience && !clock_tick(clock, now) {
            now += 1;
            let total = alpha * s.value + s.penalty();
            let (mut pick, mut low, mut ties) = ((usize::MAX, 0), f64::INFINITY, 0usize);
            for g in 0..count {
                let i = seats.now_in[g];
                let out = alpha * s.gain[i] + s.pen[i];
                for &j in seats.members[g] {
                    let j = j as usize;
                    if j == i {
                        continue;
                    }
                    let f = if seats.shared[g] {
                        seats.delta(&s, alpha, g, j, &mut touched)
                    } else {
                        out + alpha * (s.gain[j] - seats.pair[j]) + s.pen[j]
                    };
                    if f > low || until[j] > now && !(s.feasible() && total + f < alpha * local - 1e-9) {
                        continue;
                    }
                    if f < low {
                        ties = 0;
                    }
                    ties += 1;
                    if ties == 1 || rng.below(ties) == 0 {
                        (pick, low) = ((g, j), f);
                    }
                }
            }
            let (g, j) = pick;
            if g == usize::MAX {
                until.fill(0);
                continue;
            }
            if low >= 0.0 && !s.feasible() {
                for k in 0..s.violated.len() {
                    let r = s.violated[k] as usize;
                    s.raise(r, base[r] * 0.5);
                }
            }
            until[seats.now_in[g]] = now + 3 + count / 50 + rng.below(8 + count / 10);
            seats.seat(&mut s, g, j);
            run = if s.feasible() { run.max(0) + 1 } else { run.min(0) - 1 };
            if run > 40 && b.m() > count {
                alpha = (alpha * 1.1).min(1e6);
                run = 0;
            } else if run < -60 {
                alpha = (alpha / 1.15).max(1e-6);
                run = 0;
            }
            if s.feasible() && s.value < local - 1e-9 {
                local = s.value;
                last = now;
                if local < best - 1e-9 {
                    best = local;
                    elite.clone_from(&seats.now_in);
                    report(&b.full(&s.x));
                }
            }
        }
        now += 1;
    }
}

fn clock_tick(clock: &Clock, now: usize) -> bool {
    now % 32 == 0 && clock.over()
}

/// Dense copy of the rows, one line per row, for exact swaps.
fn dense_rows(b: &Binary) -> Option<Vec<f64>> {
    let m = b.m();
    if m == 0 || m > 24 || b.partner.index.iter().len() > 0 || b.entry_var.len() * 3 < m * b.n {
        return None;
    }
    let mut a = vec![0.0; m * b.n];
    for e in 0..b.entry_var.len() {
        a[b.entry_var[e] as usize * m + b.entry_row[e] as usize] = b.entry_value[e];
    }
    Some(a)
}

pub fn weighted(b: &Binary, start: Option<&[f64]>, clock: &Clock, rng: &mut Rng, report: Report) {
    let (n, m) = (b.n, b.m());
    if n == 0 {
        report(&b.full(&[]));
        return;
    }
    let x: Vec<f64> = b.vars.iter().map(|&j| start.map_or(0.0, |s| f64::from(u8::from(s[j as usize] > 0.5)))).collect();
    let mut s = State::new(b, x, vec![false; m], vec![0.0; m]);
    let scale = unit(&s);
    let base: Vec<f64> = (0..m).map(|r| if s.widest[r].is_finite() && s.widest[r] > 0.0 { scale / s.widest[r] } else { scale }).collect();
    s.weight.clone_from(&base);
    s.refresh();
    let dense = dense_rows(b);
    let chains = b.unit_like_rows() * 2 > m && dense.is_none();
    let mut line = vec![0.0; n];
    let mut alpha = 1.0f64;
    let mut until = vec![0usize; n];
    let mut best = f64::INFINITY;
    let mut top = s.x.clone();
    let mut local = f64::INFINITY;
    let (mut now, mut last, mut run) = (0usize, 0usize, 0i64);
    let patience = (30 * n).clamp(3_000, 40_000);
    let tenure = (n / 100).max(4).min(n / 4 + 1);
    let mut order: Vec<usize> = Vec::new();
    loop {
        now += 1;
        if clock_tick(clock, now) {
            break;
        }
        if chains && s.feasible() && now % 4 != 0 {
            // Most of the time goes to chains once equality rows hold.
            if chain(&mut s, alpha, scale, clock, rng) && s.value < local - 1e-9 {
                last = now;
                local = s.value;
            }
            if s.feasible() && s.value < best - 1e-9 {
                best = s.value;
                top.clone_from(&s.x);
                report(&b.full(&s.x));
            }
        } else {
            let total = alpha * s.value + s.penalty();
            let (mut pick, mut low, mut ties) = (usize::MAX, f64::INFINITY, 0usize);
            for j in 0..n {
                let f = alpha * s.gain[j] + s.pen[j];
                if f > low || until[j] > now && total + f >= alpha * local - 1e-9 {
                    continue;
                }
                if f < low {
                    ties = 0;
                }
                ties += 1;
                if ties == 1 || rng.below(ties) == 0 {
                    pick = j;
                    low = f;
                }
            }
            let mut second = usize::MAX;
            if let Some(a) = dense.as_ref().filter(|_| s.feasible() || now % 4 == 0) {
                order.clear();
                order.extend((0..n).filter(|&i| s.x[i] > 0.5 && until[i] <= now));
                if order.len() > 12 {
                    order.select_nth_unstable_by(11, |&i, &j| s.gain[i].total_cmp(&s.gain[j]));
                    order.truncate(12);
                }
                let before = s.penalty();
                for &i in &order {
                    line.fill(0.0);
                    b.q.row(i).for_each(|(j, v)| line[j] = v);
                    for j in 0..n {
                        if s.x[j] > 0.5 || until[j] > now {
                            continue;
                        }
                        let mut f = alpha * (s.gain[i] + s.gain[j] - line[j]) - before;
                        if f >= low {
                            continue;
                        }
                        for r in 0..m {
                            f += s.weight[r] * s.miss(r, s.act[r] - a[i * m + r] + a[j * m + r]);
                        }
                        if f < low {
                            (pick, second, low) = (i, j, f);
                        }
                    }
                }
            }
            if pick == usize::MAX {
                until.fill(0);
                continue;
            }
            if low >= 0.0 && !s.feasible() {
                for k in 0..s.violated.len() {
                    let r = s.violated[k] as usize;
                    s.raise(r, base[r] * 0.5);
                }
            }
            for j in [pick, second] {
                if j != usize::MAX {
                    s.flip(j);
                    until[j] = now + tenure + rng.below(10);
                }
            }
        }
        run = if s.feasible() { run.max(0) + 1 } else { run.min(0) - 1 };
        if run > 30 && m > 0 {
            alpha = (alpha * 1.1).min(1e6);
            run = 0;
        } else if run < -60 {
            alpha = (alpha / 1.15).max(1e-6);
            run = 0;
        }
        if s.feasible() && s.value < local - 1e-9 {
            local = s.value;
            last = now;
            if local < best - 1e-9 {
                best = local;
                top.clone_from(&s.x);
                report(&b.full(&s.x));
            }
        }
        if now - last > patience {
            if best < f64::INFINITY && rng.unit() < 0.8 {
                s.x.clone_from(&top);
            }
            for _ in 0..1 + rng.below((n / 10).clamp(3, 40)) {
                let j = rng.below(n);
                s.x[j] = 1.0 - s.x[j];
            }
            if alpha > 1e4 || alpha < 1e-4 {
                s.weight.clone_from(&base);
                alpha = 1.0;
            }
            s.refresh();
            local = f64::INFINITY;
            last = now;
            until.fill(0);
        }
    }
}

impl Binary {
    /// Equality rows over coefficients of one size, where a flip can be undone by another.
    fn unit_like_rows(&self) -> usize {
        (0..self.m())
            .filter(|&r| {
                let v = &self.entry_value[self.row_start[r]..self.row_start[r + 1]];
                self.lo[r] == self.hi[r] && v.iter().all(|a| a.abs() == v[0].abs())
            })
            .count()
    }
}

/// Flips one variable and repairs broken rows one after another, each with the
/// cheapest flip that helps it. The chain stays when it ends feasible and passes a
/// threshold, otherwise it is undone.
fn chain(s: &mut State, alpha: f64, scale: f64, clock: &Clock, rng: &mut Rng) -> bool {
    let b = s.b;
    let before = s.value;
    let mut done: Vec<usize> = vec![rng.below(b.n)];
    s.flip(done[0]);
    while !s.feasible() && done.len() < 40 && !clock.over() {
        let r = s.violated[rng.below(s.violated.len())] as usize;
        let now = s.miss(r, s.act[r]);
        let (mut pick, mut low) = (usize::MAX, f64::INFINITY);
        for e in b.row_start[r]..b.row_start[r + 1] {
            let j = b.entry_var[e] as usize;
            if s.miss(r, s.act[r] + s.coef[e] * s.s[j]) >= now || done.contains(&j) {
                continue;
            }
            let f = alpha * s.gain[j] + s.pen[j] + scale * alpha * 0.5 * rng.unit();
            if f < low {
                (pick, low) = (j, f);
            }
        }
        if pick == usize::MAX {
            break;
        }
        s.flip(pick);
        done.push(pick);
    }
    let rise = s.value - before;
    // Threshold acceptance with a heavy tail, zero most of the time.
    let room = if rng.unit() < 0.02 { scale * rng.unit() } else { 1e-12 };
    if s.feasible() && rise <= room {
        return rise < -1e-12;
    }
    for &j in done.iter().rev() {
        s.flip(j);
    }
    false
}
