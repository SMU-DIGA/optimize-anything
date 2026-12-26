//! What a 0-1 value implies: both values of the fractional columns are tried by propagation, once each.
//!
//! If `x = 1` lowers the upper bound of `y` from `u` to `v`, then `y + (u - v) x <= u`, and the same for the other
//! side and for `x = 0` (Savelsbergh, "Preprocessing and probing techniques for mixed integer programming
//! problems", 1994). The trial that leads into a contradiction fixes the column.
use super::fix::Domain;
use super::problem::{Problem, INF};
use crate::util::Clock;

/// `x = one` implies `y <= bound` if `upper`, `y >= bound` otherwise.
#[derive(Clone, Copy, Debug)]
pub struct Fact {
    pub x: u32,
    pub one: bool,
    pub y: u32,
    pub upper: bool,
    pub bound: f64,
}

/// A row of two columns `row * (x, y) <= rhs` that a fact gives.
pub struct Step {
    pub row: Vec<(usize, f64)>,
    pub rhs: f64,
}

pub struct Implied<'p> {
    p: &'p Problem,
    d: Domain<'p>,
    tried: Vec<bool>,
    pub facts: Vec<Fact>,
    /// Columns that a contradiction fixes: the column and the value that is impossible.
    pub fixed: Vec<(u32, bool)>,
    /// Rows behind each fixed column.
    because: Vec<Vec<usize>>,
    work: usize,
}

/// Facts that are kept.
const MOST: usize = 2_000_000;

impl<'p> Implied<'p> {
    /// `None` if the bounds contradict the rows, which the relaxation finds as well.
    pub fn new(p: &'p Problem, lo: &[f64], hi: &[f64]) -> Option<Self> {
        let mut d = Domain::new(p);
        for j in 0..p.n {
            if (lo[j] > d.lo[j] || hi[j] < d.hi[j]) && !d.narrow(j, lo[j], hi[j]) {
                return None;
            }
        }
        Some(Self { p, d, tried: vec![false; p.n], facts: Vec::new(), fixed: Vec::new(), because: Vec::new(), work: 0 })
    }

    fn binary(&self, j: usize) -> bool {
        self.p.whole[j] && self.d.lo[j] == 0.0 && self.d.hi[j] == 1.0
    }

    /// Tries the fractional columns of `x` that are new. Returns the number of facts before.
    pub fn look(&mut self, x: &[f64], clock: &Clock) -> usize {
        let before = self.facts.len();
        let mut order: Vec<(f64, usize)> = (0..self.p.n)
            .filter(|&j| !self.tried[j] && self.binary(j) && x[j] > 1e-6 && x[j] < 1.0 - 1e-6)
            .map(|j| ((x[j] - 0.5).abs(), j))
            .collect();
        order.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        let limit = self.work + 20_000_000 + 10 * self.p.rows.index.len();
        let mut seen: Vec<u32> = Vec::new();
        for (count, &(_, j)) in order.iter().enumerate() {
            if self.work > limit || self.facts.len() > MOST || count % 16 == 0 && clock.over() {
                break;
            }
            self.tried[j] = true;
            for one in [false, true] {
                let v = f64::from(u8::from(one));
                let (mark, start) = (self.d.mark(), self.d.work);
                let good = self.d.narrow(j, v, v);
                if good {
                    seen.clear();
                    seen.extend(self.d.moved(mark).skip(1).map(|e| e.0));
                    let now: Vec<(u32, f64, f64)> = {
                        seen.sort_unstable();
                        seen.dedup();
                        seen.iter().map(|&k| (k, self.d.lo[k as usize], self.d.hi[k as usize])).collect()
                    };
                    self.d.undo(mark);
                    for (k, lo, hi) in now {
                        let (old_lo, old_hi) = (self.d.lo[k as usize], self.d.hi[k as usize]);
                        let least = if self.p.whole[k as usize] { 0.5 } else { 1e-3 * (old_hi - old_lo).clamp(1e-3, 1e3) };
                        if hi < old_hi - least {
                            self.facts.push(Fact { x: j as u32, one, y: k, upper: true, bound: hi });
                        }
                        if lo > old_lo + least {
                            self.facts.push(Fact { x: j as u32, one, y: k, upper: false, bound: lo });
                        }
                    }
                } else {
                    let rows = self.behind(None);
                    self.d.undo(mark);
                    self.fixed.push((j as u32, one));
                    self.because.push(rows);
                }
                self.work += self.d.work - start;
                if !good {
                    if !self.d.narrow(j, 1.0 - v, 1.0 - v) {
                        self.d.undo(mark);
                    }
                    break;
                }
            }
        }
        before
    }

    /// The row of a fact, if the old bound of its column is finite.
    pub fn step(&self, f: Fact, lo: &[f64], hi: &[f64]) -> Option<Step> {
        let (x, y) = (f.x as usize, f.y as usize);
        let sign = if f.upper { 1.0 } else { -1.0 };
        let old = sign * if f.upper { hi[y] } else { lo[y] };
        let new = sign * f.bound;
        if old == INF || new >= old || x == y {
            return None;
        }
        // sign y <= new if x has the value, old otherwise.
        let (slope, rhs) = if f.one { (old - new, old) } else { (new - old, new) };
        Some(Step { row: vec![(x, slope), (y, sign)], rhs })
    }

    /// Rows that the propagation of a fact needs.
    pub fn rows_behind(&mut self, x: usize, one: bool, y: Option<usize>) -> Vec<usize> {
        let v = f64::from(u8::from(one));
        if v < self.d.lo[x] || v > self.d.hi[x] {
            // Never holds, by what was found since.
            return self.behind(Some(x));
        }
        let mark = self.d.mark();
        // What was fixed since may have made the value impossible.
        let good = self.d.narrow(x, v, v);
        let rows = self.behind(y.filter(|_| good));
        self.d.undo(mark);
        rows
    }

    /// Rows behind the state of the propagation, with those of the columns that were fixed before.
    fn behind(&self, y: Option<usize>) -> Vec<usize> {
        let (mut rows, chosen) = self.d.behind(y);
        for j in chosen {
            if let Some(k) = self.fixed.iter().position(|e| e.0 == j) {
                rows.extend(&self.because[k]);
            }
        }
        rows.sort_unstable();
        rows.dedup();
        rows
    }
}
