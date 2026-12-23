//! Slack induction by string removals (Christiaens and Vanden Berghe,
//! Transportation Science 2020) for pickup and delivery: remove strings of
//! neighbouring routes with the partners of their nodes, insert the requests
//! greedily with blinks, accept by simulated annealing. After a first cooling
//! the best routes seen are recombined (`pool`), and a second, cooler cooling starts from there.
//!
//! Simplifications and changes: no fleet minimisation, but requests may stay unserved at a
//! penalty while the fleet is too small. A blink skips a whole route instead of a
//! position, so that the best insertion of a request into an unchanged route
//! can be kept. Some iterations discount the cost of a new route, because one request
//! alone never pays for it. The temperature follows the elapsed time.
use super::{request, route::{Place, Route, Stop, NEVER, NOWHERE}, pool::Pool, Best, Problem};
use crate::util::{Clock, Rng};
use serde_json::{json, Value};

const REMOVED: f64 = 15.0; // average number of nodes in the removed strings, partners outside not counted
const LONGEST: f64 = 15.0; // longest string
const SPLIT: f64 = 0.5; // probability of a string with a preserved middle part
const GROW: f64 = 0.01; // probability that the preserved part stops growing
const BLINK: f64 = 0.02; // probability of skipping a route
const LURE: f64 = 0.3; // probability of an iteration that opens routes too easily
const NEAR: usize = 250; // near nodes of a node, from which the strings start
/// Start and end temperature in average costs per node of the first solution.
const HOT: f64 = 7.0;
const COLD: f64 = 0.04;
/// Start of the second cooling, relative to `HOT`.
const AGAIN: f64 = 0.15;
/// Shares of the time at which the first and the second cooling end, and the most for a set covering.
const ENDS: [f64; 2] = [0.55, 0.93];
const COVER: f64 = 0.07;
/// Routes of accepted solutions up to this ratio to the best cost enter the pool, which keeps the latest.
const CLOSE: f64 = 1.015;
const POOL: usize = 10_000;

const NONE: u32 = u32::MAX;

#[derive(Clone, Copy)]
struct Known {
    version: u64,
    place: Place,
    /// The place exists. Otherwise its cost is a lower bound.
    exact: bool,
}

/// Routes in slots, one per vehicle. An unserved request costs `penalty`.
struct State<'a> {
    p: &'a Problem,
    routes: Vec<Route>,
    /// Equal versions mean equal contents. 0 is an empty route.
    version: Vec<u64>,
    fresh: u64,
    /// Slot of every node, `NONE` while unserved.
    slot: Vec<u32>,
    absent: Vec<u32>,
    saved: Vec<(usize, u64, Route)>,
    saved_absent: Vec<u32>,
    is_saved: Vec<bool>,
    spare: Vec<Route>,
    /// Cheapest insertion by request and slot, valid for one version of the route.
    known: Vec<Known>,
    alone: Vec<i32>,
    /// Slots from here on have never been used.
    top: usize,
    blink: usize,
    after: Vec<(i32, i32)>,
    cost: i64,
    penalty: i64,
    /// Factor on the cost of opening a route when it is compared with the others.
    lure: f64,
}

impl<'a> State<'a> {
    fn new(p: &'a Problem, penalty: i64) -> Self {
        let slots = p.vehicles.min(p.requests);
        let mut route = Route::default();
        route.clear();
        route.refresh(p);
        let mut after = Vec::new();
        let alone = (0..p.requests).map(|r| route.best(p, r, NEVER, &mut after).extra).collect();
        Self {
            p,
            routes: vec![route; slots],
            version: vec![0; slots],
            fresh: 0,
            slot: vec![NONE; p.size()],
            absent: (0..p.requests as u32).collect(),
            saved: Vec::new(),
            saved_absent: Vec::new(),
            is_saved: vec![false; slots],
            spare: Vec::new(),
            known: vec![Known { version: 0, place: NOWHERE, exact: false }; slots * p.requests],
            alone,
            top: 0,
            blink: 0,
            after,
            cost: penalty * p.requests as i64,
            penalty,
            lure: 1.0,
        }
    }

    fn begin(&mut self) {
        self.saved_absent.clone_from(&self.absent);
    }

    fn save(&mut self, k: usize) {
        if !std::mem::replace(&mut self.is_saved[k], true) {
            let mut copy = self.spare.pop().unwrap_or_default();
            copy.clone_from(&self.routes[k]);
            self.saved.push((k, self.version[k], copy));
        }
    }

    fn renew(&mut self, k: usize) {
        self.fresh += 1;
        self.version[k] = if self.routes[k].stops.len() > 2 { self.fresh } else { 0 };
    }

    fn close(&mut self, accept: bool, before: i64) {
        for (k, version, mut old) in std::mem::take(&mut self.saved) {
            self.is_saved[k] = false;
            if !accept {
                std::mem::swap(&mut self.routes[k], &mut old);
                self.version[k] = version;
                for s in self.routes[k].inner() {
                    self.slot[s.node as usize] = k as u32;
                }
            }
            self.spare.push(old);
        }
        if !accept {
            std::mem::swap(&mut self.absent, &mut self.saved_absent);
            for &r in &self.absent {
                self.slot[2 * r as usize + 1] = NONE;
                self.slot[2 * r as usize + 2] = NONE;
            }
            self.cost = before;
        }
    }

    /// Takes the request out of the slot table. Its stops go away in `sweep`.
    fn drop(&mut self, r: usize) {
        self.slot[2 * r + 1] = NONE;
        self.slot[2 * r + 2] = NONE;
        self.absent.push(r as u32);
        self.cost += self.penalty;
    }

    /// Deletes the dropped stops of route `k`. Rounded distances can break the
    /// triangle inequality by one unit, so even a removal can end out of time.
    fn sweep(&mut self, k: usize) -> bool {
        let before = self.routes[k].cost;
        let slot = &self.slot;
        self.routes[k].stops.retain(|s| s.node == 0 || slot[s.node as usize] != NONE);
        let fits = self.routes[k].refresh(self.p);
        self.cost += self.routes[k].cost - before;
        self.renew(k);
        fits
    }

    /// Cheapest place of request `r` over all routes and one unused vehicle, with blinks.
    fn find(&mut self, r: usize, rng: &mut Rng) -> (usize, Place) {
        let mut best = (usize::MAX, NOWHERE);
        let mut empty = usize::MAX;
        let row = r * self.routes.len();
        for k in 0..self.top {
            let version = self.version[k];
            if version == 0 {
                empty = empty.min(k);
                continue;
            }
            if self.blink == 0 {
                self.blink = pause(rng);
                continue;
            }
            self.blink -= 1;
            let known = &mut self.known[row + k];
            let limit = best.1.extra;
            if known.version != version || !known.exact && known.place.extra < limit {
                let place = self.routes[k].best(self.p, r, limit, &mut self.after);
                *known = Known { version, place, exact: place.extra < limit };
            }
            if known.exact && known.place.extra < limit {
                best = (k, known.place);
            }
        }
        if empty == usize::MAX && self.top < self.routes.len() {
            empty = self.top;
        }
        if empty != usize::MAX && f64::from(self.alone[r]) * self.lure < f64::from(best.1.extra) {
            best = (empty, Place { extra: self.alone[r], pickup: 0, delivery: 0 });
        }
        best
    }

    fn put(&mut self, r: usize, k: usize, place: Place) {
        self.save(k);
        let fits = self.routes[k].insert(self.p, r, place);
        debug_assert!(fits);
        self.renew(k);
        self.top = self.top.max(k + 1);
        self.slot[2 * r + 1] = k as u32;
        self.slot[2 * r + 2] = k as u32;
        self.cost += i64::from(place.extra) - self.penalty;
    }

    /// Removes a string of `size` nodes of route `k` that contains `c`, with their partners.
    /// False if the rest is out of time.
    fn cut(&mut self, k: usize, c: u32, size: usize, rng: &mut Rng) -> bool {
        self.save(k);
        let len = self.routes[k].inner().len();
        let mut keep = 0;
        if size > 1 && size < len && rng.unit() < SPLIT {
            keep = 1;
            while size + keep < len && rng.unit() > GROW {
                keep += 1;
            }
        }
        let at = self.routes[k].inner().iter().position(|o| o.node == c).unwrap_or(0);
        let whole = size + keep;
        let low = (at + 1).saturating_sub(whole);
        let start = low + rng.below(at.min(len - whole) - low + 1);
        // The kept part lies anywhere inside the string.
        let hole = start + if keep > 0 { 1 + rng.below(size - 1) } else { size };
        for i in (start..start + whole).filter(|&i| i < hole || i >= hole + keep) {
            let v = self.routes[k].inner()[i].node;
            if self.slot[v as usize] != NONE {
                self.drop(request(v));
            }
        }
        self.sweep(k)
    }

    /// Inserts the absent requests in their order. Those without a place stay absent.
    fn greedy(&mut self, rng: &mut Rng) {
        let list = std::mem::take(&mut self.absent);
        for &r in &list {
            let (k, place) = self.find(r as usize, rng);
            if k == usize::MAX || place.extra >= NEVER {
                self.absent.push(r);
            } else {
                self.put(r as usize, k, place);
            }
        }
    }

    fn order(&mut self, rng: &mut Rng) {
        let p = self.p;
        let node = |r: u32| (p.node[2 * r as usize + 1], p.node[2 * r as usize + 2]);
        let far = |r: u32| p.d(0, 2 * r + 1) + p.d(0, 2 * r + 2);
        rng.shuffle(&mut self.absent);
        match rng.below(17) {
            0..=3 => {}
            4..=7 => self.absent.sort_by_key(|&r| -node(r).0.demand),
            8..=9 => self.absent.sort_by_key(|&r| -far(r)),
            10 => self.absent.sort_by_key(|&r| far(r)),
            11..=12 => self.absent.sort_by_key(|&r| node(r).0.late - node(r).0.early + node(r).1.late - node(r).1.early),
            13..=14 => self.absent.sort_by_key(|&r| node(r).0.early),
            _ => self.absent.sort_by_key(|&r| -node(r).1.late),
        }
    }

    /// Replaces the whole solution. False if it does not fit, and then another call must follow.
    fn load(&mut self, routes: &[Vec<u32>]) -> bool {
        if routes.len() > self.routes.len() {
            return false;
        }
        for k in 0..self.routes.len() {
            self.routes[k].clear();
            let list = routes.get(k).map_or(&[][..], |r| r);
            self.routes[k].stops.splice(1..1, list.iter().map(|&node| Stop { node, leg: 0, leave: 0, latest: 0, load: 0 }));
            if !self.routes[k].refresh(self.p) {
                return false;
            }
            self.renew(k);
            list.iter().for_each(|&v| self.slot[v as usize] = k as u32);
        }
        self.absent.clear();
        self.top = self.top.max(routes.len());
        self.cost = self.routes.iter().map(|r| r.cost).sum();
        true
    }

    fn lists(&self) -> Vec<Vec<u32>> {
        let used = self.routes.iter().filter(|r| r.stops.len() > 2);
        used.map(|r| r.inner().iter().map(|s| s.node).collect()).collect()
    }
}

/// Routes until the next blink, geometrically distributed.
fn pause(rng: &mut Rng) -> usize {
    ((1.0 - rng.unit()).ln() / (1.0 - BLINK).ln()) as usize
}

pub fn run(p: &Problem, clock: &Clock, rng: &mut Rng, best: &mut Best) -> Result<Value, String> {
    let n = p.size() - 1;
    let widest = i64::from(p.matrix.iter().copied().max().unwrap_or(0)).max(1);
    let mut s = State::new(p, 4 * widest);
    if s.alone.iter().any(|&a| a >= NEVER) || p.vehicles == 0 {
        return Err("A request has no feasible route of its own".into());
    }
    let near = p.nearest(NEAR);
    let mut pool = Pool::new((0..p.requests).map(|_| rng.next_u64()).collect(), POOL);
    s.blink = pause(rng);
    s.order(rng);
    s.greedy(rng);
    s.close(true, 0);
    if s.absent.is_empty() {
        best.offer(clock.elapsed(), s.cost, s.lists());
    }
    let scale = (s.cost - s.penalty * s.absent.len() as i64) as f64 / n as f64;
    let (begin, total) = (clock.elapsed(), clock.left().max(1e-9));
    let (mut from, mut to, mut warm, mut phase) = (begin, begin + ENDS[0] * total, HOT, 0);
    let (mut temperature, mut rounds) = (0.0, 0u64);
    let mut covers = Vec::new();
    let mut done: Vec<u32> = Vec::new();
    loop {
        if rounds % 16 == 0 {
            if clock.over() {
                break;
            }
            let mut now = clock.elapsed();
            if now >= to && phase < 2 {
                let old = best.cost;
                if !best.routes.is_empty() {
                    if let Some(routes) = pool.combine(p, clock.slice(COVER * total / clock.left().max(1e-9)), rounds) {
                        let cost = p.cost(&routes);
                        if cost < best.cost && s.load(&routes) {
                            best.offer(clock.elapsed(), cost, routes);
                        }
                    }
                    s.load(&best.routes);
                }
                covers.push(old - best.cost);
                phase += 1;
                now = clock.elapsed();
                (from, to, warm) = if phase == 1 { (now, begin + ENDS[1] * total, HOT * AGAIN) } else { (now, begin + total, COLD) };
            }
            temperature = scale * warm * (COLD / warm).powf(((now - from) / (to - from).max(1e-9)).min(1.0));
        }
        rounds += 1;
        let before = s.cost;
        s.begin();
        s.lure = if rng.unit() < LURE { rng.unit() } else { 1.0 };
        let used = s.version.iter().filter(|&&v| v != 0).count();
        let longest = LONGEST.min(n as f64 / used.max(1) as f64);
        let strings = (4.0 * REMOVED / (1.0 + longest) - 1.0).max(1.0);
        let strings = (rng.unit() * strings + 1.0) as usize;
        let seed = 1 + rng.below(n) as u32;
        let mut fits = true;
        done.clear();
        for &c in std::iter::once(&seed).chain(&near[seed as usize]) {
            if done.len() >= strings {
                break;
            }
            let k = s.slot[c as usize];
            if k == NONE || done.contains(&k) {
                continue;
            }
            done.push(k);
            let len = s.routes[k as usize].inner().len();
            let size = (rng.unit() * longest.min(len as f64) + 1.0) as usize;
            fits &= s.cut(k as usize, c, size.min(len), rng);
        }
        if fits {
            s.order(rng);
            s.greedy(rng);
        }
        let accept = fits && ((s.cost - before) as f64) < -temperature * (1.0 - rng.unit()).ln();
        if accept && s.absent.is_empty() && s.cost as f64 <= CLOSE * best.cost as f64 {
            for (k, ..) in &s.saved {
                let route = &s.routes[*k];
                if !route.inner().is_empty() {
                    pool.add(route.cost, route.inner().iter().map(|s| s.node));
                }
            }
        }
        s.close(accept, before);
        if s.cost < best.cost && s.absent.is_empty() {
            debug_assert_eq!(s.cost, p.cost(&s.lists()));
            best.offer(clock.elapsed(), s.cost, s.lists());
        }
    }
    Ok(json!({"iterations": rounds, "gains_of_covers": covers, "unserved": s.absent.len()}))
}
