//! Slack induction by string removals (Christiaens and Vanden Berghe,
//! Transportation Science 2020): remove strings of neighbouring routes, insert
//! greedily with blinks, accept by simulated annealing.
//!
//! Simplifications: no fleet minimisation, the temperature follows the elapsed
//! time because the number of iterations is not known in advance, and it scales
//! with the extent of the instance. An insertion looks at all routes only when no
//! route of a near customer has room, which makes large instances about twice as fast.
use super::{Best, Problem};
use crate::util::{Clock, Rng};
use serde_json::{json, Value};

const REMOVED: f64 = 10.0; // average number of removed customers
const REACH: usize = 40; // neighbours whose routes are tried first for an insertion
const LONGEST: f64 = 10.0; // longest string
const SPLIT: f64 = 0.5; // probability of a string with a preserved middle part
const GROW: f64 = 0.01; // probability that the preserved part stops growing
const BLINK: f64 = 0.01; // probability of skipping a position
/// Start and end temperature for customers on a square of side 1000, as published.
const HOT: f64 = 100.0;
const COLD: f64 = 1.0;

struct State<'a> {
    p: &'a Problem,
    routes: Vec<Vec<u32>>,
    load: Vec<i64>,
    route: Vec<u32>,
    /// Routes changed in this iteration as they were before.
    saved: Vec<(usize, i64, Vec<u32>)>,
    is_saved: Vec<bool>,
    spare: Vec<Vec<u32>>,
    /// Last insertion that looked at a route.
    seen: Vec<u64>,
    stamp: u64,
}

impl State<'_> {
    fn save(&mut self, r: usize) {
        if !std::mem::replace(&mut self.is_saved[r], true) {
            let mut copy = self.spare.pop().unwrap_or_default();
            copy.clone_from(&self.routes[r]);
            self.saved.push((r, self.load[r], copy));
        }
    }

    fn close(&mut self, accept: bool) {
        for (r, load, mut old) in std::mem::take(&mut self.saved) {
            self.is_saved[r] = false;
            if !accept {
                std::mem::swap(&mut self.routes[r], &mut old);
                self.load[r] = load;
                for &c in &self.routes[r] {
                    self.route[c as usize] = r as u32;
                }
            }
            self.spare.push(old);
        }
    }

    /// Removes a string of `size` customers that contains `c`. Returns the change of cost.
    fn cut(&mut self, r: usize, c: u32, size: usize, rng: &mut Rng, absent: &mut Vec<u32>) -> i64 {
        self.save(r);
        let p = self.p;
        let tour = &mut self.routes[r];
        let len = tour.len();
        let at = tour.iter().position(|&o| o == c).unwrap_or(0);
        let mut keep = 0;
        if size > 1 && size < len && rng.unit() < SPLIT {
            keep = 1;
            while size + keep < len && rng.unit() > GROW {
                keep += 1;
            }
        }
        let whole = size + keep;
        let low = (at + 1).saturating_sub(whole);
        let start = low + rng.below(at.min(len - whole) - low + 1);
        let before = p.route_cost(tour);
        // The kept part lies anywhere inside the string.
        let hole = start + if keep > 0 { 1 + rng.below(size - 1) } else { size };
        let mut i = 0;
        tour.retain(|&o| {
            let gone = i >= start && i < start + whole && !(i >= hole && i < hole + keep);
            i += 1;
            if gone {
                absent.push(o);
            }
            !gone
        });
        for &o in &absent[absent.len() - size..] {
            self.load[r] -= p.demand[o as usize];
            self.route[o as usize] = u32::MAX;
        }
        p.route_cost(&self.routes[r]) - before
    }

    /// Inserts at the cheapest position that is not skipped by a blink, first in
    /// the routes of near customers and in all others only when none of those has room.
    fn insert(&mut self, c: u32, near: &[u32], rng: &mut Rng, blink: &mut usize) -> i64 {
        let mut best = (i32::MAX, 0, 0);
        self.stamp += 1;
        for &o in near {
            let r = self.route[o as usize];
            if r != u32::MAX && self.seen[r as usize] != self.stamp {
                self.seen[r as usize] = self.stamp;
                self.scan(c, r as usize, rng, blink, &mut best);
            }
        }
        if best.0 == i32::MAX {
            for r in 0..self.routes.len() {
                if self.seen[r] != self.stamp && !self.routes[r].is_empty() {
                    self.scan(c, r, rng, blink, &mut best);
                }
            }
        }
        let (extra, r, i) = if best.0 == i32::MAX {
            let r = self.routes.iter().position(Vec::is_empty).unwrap_or(self.routes.len());
            if r == self.routes.len() {
                self.routes.push(Vec::new());
                self.load.push(0);
                self.is_saved.push(false);
                self.seen.push(0);
            }
            (2 * self.p.matrix[c as usize], r, 0)
        } else {
            best
        };
        self.save(r);
        self.routes[r].insert(i, c);
        self.load[r] += self.p.demand[c as usize];
        self.route[c as usize] = r as u32;
        i64::from(extra)
    }

    fn scan(&self, c: u32, r: usize, rng: &mut Rng, blink: &mut usize, best: &mut (i32, usize, usize)) {
        let p = self.p;
        if self.load[r] + p.demand[c as usize] > p.capacity {
            return;
        }
        let row = &p.matrix[c as usize * (p.n + 1)..][..p.n + 1];
        let tour = &self.routes[r];
        let (mut last, mut near) = (0usize, row[0]);
        for i in 0..=tour.len() {
            let next = tour.get(i).map_or(0, |&o| o as usize);
            let far = row[next];
            if *blink == 0 {
                *blink = pause(rng);
            } else {
                *blink -= 1;
                let extra = near + far - p.matrix[last * (p.n + 1) + next];
                if extra < best.0 {
                    *best = (extra, r, i);
                }
            }
            (last, near) = (next, far);
        }
    }
}

/// Everything about an instance that a search needs again and again.
pub struct Ground {
    near: Vec<Vec<u32>>,
    reach: usize,
    /// Extent of the customers in units of the published one. The temperatures scale with it.
    width: f64,
}

impl Ground {
    pub fn new(p: &Problem) -> Self {
        let near = p.nearest(p.n.min(400));
        let span = |k: usize| {
            let (a, b) = p.xy.iter().fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), q| (a.min(q[k]), b.max(q[k])));
            b - a
        };
        Self { reach: near[1].len().min(REACH), width: span(0).max(span(1)) / 1000.0, near }
    }
}

/// Reused lists of one search and the positions left until the next blink.
struct Scratch {
    absent: Vec<u32>,
    done: Vec<u32>,
    blink: usize,
}

impl<'a> State<'a> {
    fn new(p: &'a Problem, routes: &[Vec<u32>]) -> Self {
        let mut route = vec![0; p.n + 1];
        for (r, tour) in routes.iter().enumerate() {
            tour.iter().for_each(|&c| route[c as usize] = r as u32);
        }
        Self {
            p,
            routes: routes.to_vec(),
            load: routes.iter().map(|r| r.iter().map(|&c| p.demand[c as usize]).sum()).collect(),
            route,
            saved: Vec::new(),
            is_saved: vec![false; routes.len()],
            spare: Vec::new(),
            seen: vec![0; routes.len()],
            stamp: 0,
        }
    }

    /// One removal and insertion, accepted at a temperature. Returns the change of cost, or None when it was undone.
    fn step(&mut self, ground: &Ground, temperature: f64, rng: &mut Rng, scratch: &mut Scratch) -> Option<i64> {
        let (p, n) = (self.p, self.p.n);
        let Scratch { absent, done, blink } = scratch;
        let used = self.routes.iter().filter(|r| !r.is_empty()).count();
        let longest = LONGEST.min(n as f64 / used as f64);
        let strings = (4.0 * REMOVED / (1.0 + longest) - 1.0).max(1.0);
        let strings = (rng.unit() * strings + 1.0) as usize;
        let seed = 1 + rng.below(n) as u32;
        let mut change = 0;
        absent.clear();
        done.clear();
        for &c in std::iter::once(&seed).chain(&ground.near[seed as usize]) {
            if done.len() >= strings {
                break;
            }
            let r = self.route[c as usize];
            if r == u32::MAX || done.contains(&r) {
                continue;
            }
            let limit = longest.min(self.routes[r as usize].len() as f64);
            let size = (rng.unit() * limit + 1.0) as usize;
            let size = size.min(self.routes[r as usize].len());
            change += self.cut(r as usize, c, size, rng, absent);
            done.push(r);
        }
        rng.shuffle(absent);
        match rng.below(11) {
            0..=3 => {}
            4..=7 => absent.sort_by_key(|&c| -p.demand[c as usize]),
            8..=9 => absent.sort_by_key(|&c| -p.d(0, c as usize)),
            _ => absent.sort_by_key(|&c| p.d(0, c as usize)),
        }
        for &c in absent.iter() {
            change += self.insert(c, &ground.near[c as usize][..ground.reach], rng, blink);
        }
        let accept = (change as f64) < -temperature * (1.0 - rng.unit()).ln();
        self.close(accept);
        accept.then_some(change)
    }
}

/// A short search from feasible routes at a low temperature that falls to the end temperature.
/// Returns the last routes, not the best ones, as these differ more from where it began.
pub fn shake(p: &Problem, ground: &Ground, routes: &[Vec<u32>], steps: usize, heat: f64, rng: &mut Rng) -> Vec<Vec<u32>> {
    let mut s = State::new(p, routes);
    let mut scratch = Scratch { absent: Vec::new(), done: Vec::new(), blink: pause(rng) };
    for k in 0..steps {
        let temperature = ground.width * COLD * heat.powf(1.0 - k as f64 / steps as f64);
        s.step(ground, temperature, rng, &mut scratch);
    }
    s.routes.retain(|r| !r.is_empty());
    s.routes
}

/// Positions until the next blink, geometrically distributed.
fn pause(rng: &mut Rng) -> usize {
    ((1.0 - rng.unit()).ln() / (1.0 - BLINK).ln()) as usize
}

pub fn run(p: &Problem, clock: &Clock, rng: &mut Rng, best: &mut Best) -> Value {
    let ground = Ground::new(p);
    let mut s = State::new(p, &best.routes);
    let mut cost = best.cost;
    let mut scratch = Scratch { absent: Vec::new(), done: Vec::new(), blink: pause(rng) };
    let (begin, total) = (clock.elapsed(), clock.left().max(1e-9));
    let (mut temperature, mut rounds) = (0.0, 0u64);
    loop {
        if rounds % 32 == 0 {
            if clock.over() {
                break;
            }
            temperature = ground.width * HOT * (COLD / HOT).powf((clock.elapsed() - begin) / total);
        }
        rounds += 1;
        if rounds % 512 == 0 && 2.0 * clock.left() < total {
            best.keep(&s.routes);
        }
        if let Some(change) = s.step(&ground, temperature, rng, &mut scratch) {
            cost += change;
            if cost < best.cost {
                debug_assert_eq!(cost, p.cost(&s.routes));
                best.offer(clock.elapsed(), cost, &s.routes);
            }
        }
    }
    json!({"iterations": rounds})
}
