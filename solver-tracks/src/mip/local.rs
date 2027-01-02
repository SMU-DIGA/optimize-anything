//! Local-MIP (Lin, Xu, Chen, Cai, CP 2024 and Artificial Intelligence 2025).
//!
//! Tight moves bring a violated row exactly to its side or use up the slack of a
//! satisfied one. Moves are the best of a sample by weighted row progress plus an
//! objective part with a breakthrough bonus. Tabu tenures forbid undoing a move. At a
//! local minimum the weights of violated rows grow, or shrink with a small
//! probability. On a feasible point lift moves lower the objective until none is
//! left, then the objective must beat the incumbent.
//!
//! Equalities: when no single move helps, a pair is tried, a tight move and the
//! repair of an equality that it breaks. Simplifications: lift values are recomputed
//! instead of maintained, and ties are broken by age instead of a second score.
//! Addition: continuous columns are completed by a linear program from time to time.
use super::problem::{Completion, Pool, Problem, INF};
use super::state::State;
use crate::util::{Clock, Rng};

const SMOOTH: f64 = 3e-4;

#[derive(Clone, Copy, Debug)]
struct Move {
    column: usize,
    to: f64,
    score: f64,
}

struct Search<'p> {
    s: State<'p>,
    /// Step before which a column may not go up or down.
    tabu: [Vec<u64>; 2],
    moved: Vec<u64>,
    step: u64,
    objective_weight: f64,
    best: f64,
    target: f64,
    /// Largest value of each column without a bound that still makes sense. Beyond it the search is lost.
    far: Vec<f64>,
    lost: bool,
}

impl<'p> Search<'p> {
    fn score(&mut self, j: usize, to: f64) -> f64 {
        let s = &mut self.s;
        let step = to - s.x[j];
        s.work += s.p.cols.len(j);
        let mut score = 0.0;
        for (i, a) in s.p.cols.at(j) {
            let old = s.excess(i, s.activity[i]);
            let new = s.excess(i, s.activity[i] + a * step);
            let w = s.weight[i];
            score += if old > 0.0 {
                if new == 0.0 {
                    w
                } else if new < old {
                    0.5 * w
                } else {
                    -0.5 * w
                }
            } else if new > 0.0 {
                -w
            } else {
                0.0
            };
        }
        let change = s.p.cost[j] * step;
        if change != 0.0 && self.best.is_finite() {
            score += if change < 0.0 { self.objective_weight } else { -self.objective_weight };
            if s.objective + change <= self.target && s.objective > self.target {
                score += self.objective_weight;
            }
        }
        score
    }

    fn allowed(&self, j: usize, to: f64) -> bool {
        (to - self.s.x[j]).abs() > 1e-9 && self.tabu[usize::from(to < self.s.x[j])][j] <= self.step
    }

    fn consider(&mut self, best: &mut Option<Move>, j: usize, to: f64) {
        if !self.allowed(j, to) {
            return;
        }
        let score = self.score(j, to);
        if best.is_none_or(|b| score > b.score || (score == b.score && self.moved[j] < self.moved[b.column])) {
            *best = Some(Move { column: j, to, score });
        }
    }

    /// Tight moves of `count` columns of row `i`.
    fn row_moves(&mut self, best: &mut Option<Move>, i: usize, count: usize, rng: &mut Rng) {
        let p = self.s.p;
        let (start, len) = (p.rows.start[i], p.rows.len(i));
        if len == 0 {
            return;
        }
        let v = self.s.activity[i];
        let sides: [(f64, bool); 2] = [(p.row_hi[i], true), (p.row_lo[i], false)];
        let violated = self.s.excess(i, v) > 0.0;
        let offset = rng.below(len);
        for k in 0..count.min(len) {
            let e = start + if len <= count { k } else { (offset + k * (len / count).max(1)) % len };
            let (j, a) = (p.rows.index[e] as usize, p.rows.value[e]);
            for (side, upper) in sides {
                if !side.is_finite() || (violated && upper != (v > side)) {
                    continue;
                }
                let to = self.s.tight(i, j, a, side, upper);
                self.consider(best, j, to);
            }
        }
    }

    fn objective_moves(&mut self, best: &mut Option<Move>, count: usize, rng: &mut Rng) {
        if self.s.costly.items.is_empty() || !self.best.is_finite() {
            return;
        }
        let p = self.s.p;
        for _ in 0..count {
            let j = self.s.costly.pick(rng);
            let c = p.cost[j];
            let mut to = self.s.x[j] + (self.target - self.s.objective) / c;
            if p.integer[j] {
                to = if c > 0.0 { to.floor() } else { to.ceil() };
            }
            self.consider(best, j, to.clamp(p.lo[j], p.hi[j]));
            if p.integer[j] {
                // The smallest improving step keeps more rows satisfied.
                self.consider(best, j, (self.s.x[j] - c.signum()).clamp(p.lo[j], p.hi[j]));
            } else {
                let to = self.s.room(j, c < 0.0);
                self.consider(best, j, to);
            }
        }
    }

    fn go(&mut self, j: usize, to: f64, rng: &mut Rng) {
        let down = to < self.s.x[j];
        self.tabu[usize::from(!down)][j] = self.step + 3 + rng.below(10) as u64;
        self.moved[j] = self.step;
        self.lost |= to.abs() > self.far[j];
        self.s.apply(j, to);
        self.step += 1;
    }

    /// A tight move and the repair of one equality that it breaks, if both together gain.
    fn pair(&mut self, i: usize, rng: &mut Rng) -> bool {
        let p = self.s.p;
        let len = p.rows.len(i);
        for _ in 0..4.min(len) {
            let e = p.rows.start[i] + rng.below(len);
            let (j, a) = (p.rows.index[e] as usize, p.rows.value[e]);
            let v = self.s.activity[i];
            let upper = v > p.row_hi[i];
            let to = self.s.tight(i, j, a, if upper { p.row_hi[i] } else { p.row_lo[i] }, upper);
            if !self.allowed(j, to) {
                continue;
            }
            let first = self.score(j, to);
            let from = self.s.x[j];
            let step = to - from;
            let broken = p.cols.at(j).find(|&(k, b)| {
                k != i && self.s.excess(k, self.s.activity[k]) == 0.0 && self.s.excess(k, self.s.activity[k] + b * step) > 0.0
            });
            let Some((k, _)) = broken else { continue };
            self.s.apply(j, to);
            let mut best = None;
            self.tabu[usize::from(step > 0.0)][j] += 1 << 40;
            self.row_moves(&mut best, k, 12, rng);
            self.tabu[usize::from(step > 0.0)][j] -= 1 << 40;
            match best {
                Some(second) if first + second.score > 0.0 => {
                    self.s.apply(j, from);
                    self.go(j, to, rng);
                    self.go(second.column, second.to, rng);
                    return true;
                }
                _ => self.s.apply(j, from),
            }
        }
        false
    }

    fn reweigh(&mut self, rng: &mut Rng) {
        if rng.unit() < SMOOTH {
            for i in 0..self.s.p.m {
                if self.s.weight[i] > 1.0 && self.s.excess(i, self.s.activity[i]) == 0.0 {
                    self.s.weight[i] -= 1.0;
                }
            }
            self.objective_weight = (self.objective_weight - 1.0).max(1.0);
        } else if self.s.violated.items.is_empty() {
            self.objective_weight += 1.0;
        } else {
            for &i in &self.s.violated.items {
                self.s.weight[i as usize] += 1.0;
            }
            self.s.work += self.s.violated.items.len();
        }
    }

    fn step(&mut self, rng: &mut Rng) {
        let mut best = None;
        let open = self.s.violated.items.len();
        if open > 0 {
            for _ in 0..open.min(6) {
                let i = self.s.violated.pick(rng);
                self.row_moves(&mut best, i, 12, rng);
            }
        } else {
            self.objective_moves(&mut best, 30, rng);
        }
        if best.is_none_or(|b| b.score <= 0.0) && self.s.p.m > 0 {
            if open > 0 {
                self.objective_moves(&mut best, 4, rng);
            }
            for _ in 0..6 {
                let i = rng.below(self.s.p.m);
                if self.s.excess(i, self.s.activity[i]) == 0.0 && self.s.p.row_lo[i] != self.s.p.row_hi[i] {
                    self.row_moves(&mut best, i, 5, rng);
                }
            }
        }
        if let Some(b) = best.filter(|b| b.score > 0.0) {
            self.go(b.column, b.to, rng);
            return;
        }
        if open > 0 {
            let i = self.s.violated.pick(rng);
            if self.pair(i, rng) {
                return;
            }
        }
        self.reweigh(rng);
        // Forced step from one random violated row.
        let mut forced = None;
        if self.s.violated.items.is_empty() {
            self.objective_moves(&mut forced, 5, rng);
        } else {
            let i = self.s.violated.pick(rng);
            self.row_moves(&mut forced, i, 20, rng);
        }
        if let Some(b) = forced {
            self.go(b.column, b.to, rng);
        } else {
            self.step += 1;
        }
    }
}

/// Least improvement that a new incumbent must bring.
pub fn grain(p: &Problem, value: f64) -> f64 {
    let whole = p.cost.iter().enumerate().all(|(j, &c)| c == 0.0 || (p.integer[j] && c == c.trunc()));
    if whole {
        1.0
    } else {
        1e-5 * value.abs().max(1e-2)
    }
}

/// Searches from `x` until `clock` ends. New incumbents go to the pool.
pub fn search(p: &Problem, x: Vec<f64>, pool: &mut Pool, completion: &mut Option<Completion>, clock: &Clock, rng: &mut Rng) {
    // Two rows can drive columns without a bound up in turn. The search starts again from here then.
    let start = x.clone();
    let mut f = Search {
        far: (0..p.n).map(|j| if p.lo[j].is_finite() && p.hi[j].is_finite() { INF } else { 1e12 + 1e3 * x[j].abs() }).collect(),
        lost: false,
        s: State::new(p, x),
        tabu: [vec![0; p.n], vec![0; p.n]],
        moved: vec![0; p.n],
        step: 1,
        objective_weight: 1.0,
        best: f64::INFINITY,
        target: f64::INFINITY,
    };
    let offset = pool.offset;
    if let Some(b) = pool.top() {
        f.best = b.objective - offset;
        f.target = f.best - grain(p, f.best);
    }
    let integer_row: Vec<bool> = (0..p.m).map(|i| p.rows.at(i).all(|e| p.integer[e.0])).collect();
    let mut incumbent: Option<Vec<f64>> = None;
    let mut unsaved = false;
    let (mut saved, mut last_gain) = (0.0, 0u64);
    let (mut lp_time, mut lp_next) = (0.0, 200u64);
    let (mut checked, mut checked_step) = (0, 0u64);
    let begin = clock.elapsed();
    let mut least = usize::MAX;
    let mut since = 0u64;
    loop {
        if f.s.work >= checked || f.step >= checked_step {
            (checked, checked_step) = (f.s.work + 100_000, f.step + 1000);
            if clock.over() {
                break;
            }
            let now = clock.elapsed();
            // The exact check of a large model costs more than many steps.
            if unsaved && now > saved + 0.1 {
                if let Some(x) = &incumbent {
                    pool.offer(x, "local-mip");
                }
                (saved, unsaved) = (clock.elapsed(), false);
            }
        }
        if f.s.violated.items.is_empty() && f.s.objective <= f.target {
            f.s.lift(rng, &|| clock.over());
            f.s.refresh();
            if f.s.violated.items.is_empty() {
                let (first, before) = (incumbent.is_none(), f.best);
                f.best = f.s.objective;
                f.target = f.best - grain(p, f.best);
                incumbent = Some(f.s.x.clone());
                unsaved = true;
                last_gain = f.step;
                if first {
                    if !pool.offer(&f.s.x, "local-mip") {
                        // Refused in exact arithmetic. The target stays below it, so that the search moves on.
                        (incumbent, f.best) = (None, before);
                    }
                    unsaved = false;
                }
                lp_next = lp_next.min(f.step);
            }
        }
        if f.step >= lp_next {
            lp_next = f.step + 2000;
            if let Some(c) = completion.as_mut() {
                let ready = f.s.violated.items.iter().all(|&i| !integer_row[i as usize]);
                if ready && lp_time <= 0.3 * (clock.elapsed() - begin) + 0.05 {
                    let start = clock.elapsed();
                    let mut x = f.s.x.clone();
                    let solved = c.solve(p, &mut x, clock);
                    lp_time += clock.elapsed() - start;
                    if solved && p.objective(&x) < f.best - 1e-9 * f.best.abs().max(1.0) || (solved && incumbent.is_none()) {
                        f.s.reset(x);
                        if pool.offer(&f.s.x, "local-mip+lp") && f.s.violated.items.is_empty() && f.s.objective < f.best {
                            f.best = f.s.objective;
                            f.target = f.best - grain(p, f.best);
                            incumbent = Some(f.s.x.clone());
                            last_gain = f.step;
                            unsaved = false;
                        }
                    }
                }
            }
        }
        f.step(rng);
        let open = f.s.violated.items.len();
        if open < least {
            (least, since) = (open, f.step);
        }
        if f.step % 200_000 == 0 {
            f.s.refresh();
        }
        // Restart from the incumbent, or shake the point when none exists.
        if f.lost || (f.step > last_gain + 300_000 && f.step > since + 300_000) {
            (last_gain, since, least) = (f.step, f.step, usize::MAX);
            f.s.weight.fill(1.0);
            f.objective_weight = 1.0;
            let lost = std::mem::replace(&mut f.lost, false);
            let mut x = incumbent.clone().unwrap_or_else(|| if lost { start.clone() } else { f.s.x.clone() });
            for j in 0..p.n {
                if rng.below(50) == 0 && p.lo[j].is_finite() && p.hi[j].is_finite() {
                    x[j] = if rng.below(2) == 0 { p.lo[j] } else { p.hi[j] };
                }
            }
            f.s.reset(x);
        }
    }
    if let (true, Some(x)) = (unsaved, &incumbent) {
        pool.offer(x, "local-mip");
    }
}

pub fn run(p: &Problem, pool: &mut Pool, completion: &mut Option<Completion>, clock: &Clock, rng: &mut Rng) {
    let x = super::jump::start(p, 0, rng);
    search(p, x, pool, completion, clock, rng);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mps::Model;

    /// Rows of both signs can drive columns without a bound up in turn until the numbers overflow and every row seems to hold.
    /// A move that is far too long is refused, and the search starts again when a column is further out than makes sense.
    #[test]
    fn columns_without_bounds_do_not_run_away() {
        let model = |a: f64| Model {
            columns: vec!["x".into(), "y".into()],
            cost: vec![1.0; 2],
            integer: vec![true, false],
            lower: vec![0.0; 2],
            upper: vec![INF; 2],
            rows: vec![vec![(0, a), (1, -1.0)]],
            row_lower: vec![1e8],
            row_upper: vec![INF],
            row_names: vec!["a".into()],
            ..Default::default()
        };
        for (a, end) in [(1e-9, 0.0), (1e-6, 1e14)] {
            let m = model(a);
            let p = Problem::new(&m, &Clock::new(9.0)).unwrap();
            let s = State::new(&p, vec![0.0; 2]);
            assert_eq!(s.tight(0, 0, a, 1e8, false), end);
        }
        let m = model(1e-6);
        let clock = Clock::new(0.2);
        let p = Problem::new(&m, &clock).unwrap();
        let mut f = Search {
            far: vec![1e12; 2],
            lost: false,
            s: State::new(&p, vec![0.0; 2]),
            tabu: [vec![0; 2], vec![0; 2]],
            moved: vec![0; 2],
            step: 1,
            objective_weight: 1.0,
            best: INF,
            target: INF,
        };
        f.go(0, 1e11, &mut Rng::new(1));
        assert!(!f.lost);
        f.go(0, 1e14, &mut Rng::new(1));
        assert!(f.lost);
    }
}
