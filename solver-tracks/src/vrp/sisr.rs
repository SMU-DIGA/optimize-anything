//! Slack induction by string removals (Christiaens and Vanden Berghe,
//! Transportation Science 2020), extended to the whole problem family: strings of
//! neighbouring routes leave, clients return greedily with blinks, and simulated
//! annealing decides.
//!
//! Additions: a route takes the cheapest vehicle kind of its depot that fits after
//! every change. An unused vehicle of every kind is one more place for an insertion.
//! Clients without a place wait outside. Those that must be visited cost a large
//! amount there, optional ones their prize, and they return when a place costs less.
//!
//! Simplifications: no separate fleet minimisation, the temperature follows the
//! elapsed time and scales with the extent of the instance, and an insertion looks
//! at all places only when none next to a near client fits.
use super::{Best, Problem, Route, BARRED};
use crate::util::{Clock, Rng};
use serde_json::{json, Value};

const REMOVED: f64 = 10.0; // average number of removed clients
const REACH: usize = 30; // neighbours next to which an insertion is tried first
const LONGEST: f64 = 10.0; // longest string
const SPLIT: f64 = 0.5; // probability of a string with a preserved middle part
const GROW: f64 = 0.01; // probability that the preserved part stops growing
const BLINK: f64 = 0.01; // probability of skipping a position
/// An optional client enters at up to this many times its prize more than the prize, by a random share.
const GENEROUS: f64 = 2.0;
const WAITING: usize = 10; // clients from outside that are tried in one iteration
/// Start and end temperature for clients on a square of side 1000, times the unit cost.
const HOT: f64 = 100.0;
const COLD: f64 = 3.0;

const OUT: u32 = u32::MAX;

#[derive(Clone, Copy, Default)]
struct Slot {
    node: u32,
    /// Distance to the next slot.
    arc: i32,
    /// Earliest end of the service.
    leave: i32,
    /// Latest start of the service.
    late: i32,
}

/// Least duration of a feasible part of a route, with the starts that attain it.
#[derive(Clone, Copy, Default)]
struct Span {
    duration: i64,
    early: i64,
    late: i64,
}

impl Span {
    /// `after` follows `gap` time units behind the last start of `self`'s end.
    fn then(self, gap: i64, after: Self) -> Self {
        let shift = self.duration + gap;
        let wait = (after.early - shift - self.late).max(0);
        Span {
            duration: shift + after.duration + wait,
            early: self.early.max(after.early - shift - wait),
            late: self.late.min(after.late - shift),
        }
    }
}

#[derive(Clone, Default)]
struct Tour {
    kind: usize,
    /// The clients between two slots of the depot. Empty for an unused route.
    slots: Vec<Slot>,
    /// Parts up to and from every slot, only with a maximum duration.
    head: Vec<Span>,
    tail: Vec<Span>,
    load: [i64; 2],
    length: i64,
    cost: i64,
    allowed: u64,
}

struct State<'a> {
    p: &'a Problem,
    tours: Vec<Tour>,
    /// Unused entries of `tours`.
    free: Vec<usize>,
    used: Vec<usize>,
    route: Vec<u32>,
    outside: Vec<u32>,
    /// Position in `outside`.
    waits: Vec<u32>,
    saved: Vec<(usize, Tour)>,
    is_saved: Vec<bool>,
    spare: Vec<Tour>,
    /// Clients that left or came in this iteration with the route before.
    moved: Vec<(u32, u32)>,
    seen: Vec<u64>,
    /// `base_of` the client of the current insertion.
    base: Vec<i64>,
    /// Slot of every client in its route.
    place: Vec<u32>,
    stamp: u64,
    blink: usize,
    /// What a client costs outside.
    price: Vec<i64>,
    /// Least unit cost of a vehicle.
    cheapest: i64,
    /// Cost depends on distance alone, so distances compare across routes.
    plain: bool,
}

impl State<'_> {
    fn save(&mut self, r: usize) {
        if !std::mem::replace(&mut self.is_saved[r], true) {
            let mut copy = self.spare.pop().unwrap_or_default();
            copy.clone_from(&self.tours[r]);
            self.saved.push((r, copy));
        }
    }

    fn assign(&mut self, c: u32, r: u32) {
        let old = std::mem::replace(&mut self.route[c as usize], r);
        self.moved.push((c, old));
        self.wait(c, r == OUT);
    }

    fn wait(&mut self, c: u32, out: bool) {
        let at = self.waits[c as usize];
        if out && at == OUT {
            self.waits[c as usize] = self.outside.len() as u32;
            self.outside.push(c);
        } else if !out && at != OUT {
            self.outside.swap_remove(at as usize);
            if let Some(&o) = self.outside.get(at as usize) {
                self.waits[o as usize] = at;
            }
            self.waits[c as usize] = OUT;
        }
    }

    fn close(&mut self, accept: bool) {
        let mut moved = std::mem::take(&mut self.moved);
        let mut saved = std::mem::take(&mut self.saved);
        if !accept {
            for &(c, old) in moved.iter().rev() {
                self.route[c as usize] = old;
                self.wait(c, old == OUT);
            }
        }
        for (r, mut old) in saved.drain(..) {
            self.is_saved[r] = false;
            if !accept {
                for (tour, sign) in [(&self.tours[r], -1isize), (&old, 1)] {
                    if !tour.slots.is_empty() {
                        self.used[tour.kind] = self.used[tour.kind].wrapping_add_signed(sign);
                    }
                }
                std::mem::swap(&mut self.tours[r], &mut old);
                self.tours[r].slots.iter().enumerate().for_each(|(i, s)| self.place[s.node as usize] = i as u32);
            }
            self.spare.push(old);
            self.free.retain(|&o| o != r);
            if self.tours[r].slots.is_empty() {
                self.free.push(r);
            }
        }
        moved.clear();
        self.moved = moved;
        self.saved = saved;
    }

    /// Cheapest kind for a route of the depot, and its cost.
    fn price_of(&self, kinds: u64, own: Option<usize>, load: [i64; 2], length: i64) -> (i64, usize) {
        let mut best = (i64::MAX, 0);
        let mut left = kinds;
        while left != 0 {
            let k = left.trailing_zeros() as usize;
            left &= left - 1;
            let kind = &self.p.kinds[k];
            if load[0].max(load[1]) <= kind.capacity && (own == Some(k) || self.used[k] < kind.vehicles.len()) {
                let cost = kind.fixed + kind.unit * length;
                if cost < best.0 || cost == best.0 && own == Some(k) {
                    best = (cost, k);
                }
            }
        }
        best
    }

    fn span(&self, c: usize) -> Span {
        Span { duration: 0, early: self.p.window[c][0], late: self.p.window[c][1] }
    }

    /// Recomputes everything behind the node order. Returns false when a time limit is broken.
    fn refresh(&mut self, r: usize) -> bool {
        let p = self.p;
        let mut tour = std::mem::take(&mut self.tours[r]);
        let s = &mut tour.slots;
        let last = s.len() - 1;
        let mut good = true;
        let (mut load, mut length, mut allowed) = ([0; 2], 0, u64::MAX);
        for i in 0..=last {
            let c = s[i].node as usize;
            if i < last {
                s[i].arc = p.matrix[c * p.nodes + s[i + 1].node as usize];
                length += i64::from(s[i].arc);
            }
            if i > 0 && i < last {
                self.place[c] = i as u32;
                load[0] += p.demand[c][0];
                load[1] += p.demand[c][1];
                allowed &= p.allowed[c];
            }
        }
        if p.timed {
            let mut now = 0;
            for slot in s.iter_mut() {
                let c = slot.node as usize;
                now = now.max(p.window[c][0]);
                good &= now <= p.window[c][1];
                slot.leave = (now + p.service[c]) as i32;
                now = i64::from(slot.leave) + i64::from(slot.arc);
            }
            let mut late = p.window[s[last].node as usize][1];
            s[last].late = late as i32;
            for i in (0..last).rev() {
                let c = s[i].node as usize;
                late = p.window[c][1].min(late - i64::from(s[i].arc) - p.service[c]);
                s[i].late = late as i32;
            }
            if let (Some(limit), true) = (p.duration, good) {
                tour.head.clear();
                tour.tail.clear();
                tour.tail.resize(last + 1, Span::default());
                let mut part = self.span(s[0].node as usize);
                tour.head.push(part);
                for i in 1..=last {
                    let before = s[i - 1].node as usize;
                    part = part.then(p.service[before] + i64::from(s[i - 1].arc), self.span(s[i].node as usize));
                    tour.head.push(part);
                }
                good &= part.duration <= limit;
                let mut part = self.span(s[last].node as usize);
                tour.tail[last] = part;
                for i in (0..last).rev() {
                    let c = s[i].node as usize;
                    part = self.span(c).then(p.service[c] + i64::from(s[i].arc), part);
                    tour.tail[i] = part;
                }
            }
        }
        tour.load = load;
        tour.length = length;
        tour.allowed = allowed & p.at_depot[s[0].node as usize];
        self.tours[r] = tour;
        good
    }

    /// Chooses the vehicle kind after a change and returns the change of cost.
    fn settle(&mut self, r: usize) -> i64 {
        let t = &self.tours[r];
        let (cost, kind) = if self.plain {
            let kind = &self.p.kinds[t.kind];
            (kind.fixed + kind.unit * t.length, t.kind)
        } else {
            self.price_of(t.allowed, Some(t.kind), t.load, t.length)
        };
        let t = &mut self.tours[r];
        self.used[t.kind] -= 1;
        self.used[kind] += 1;
        t.kind = kind;
        cost - std::mem::replace(&mut t.cost, cost)
    }

    /// Removes a string of `size` clients that contains `c`. Returns the change of
    /// cost, or None when the rest breaks a time limit, which rounded distances allow.
    fn cut(&mut self, r: usize, c: u32, size: usize, rng: &mut Rng, absent: &mut Vec<u32>) -> Option<i64> {
        self.save(r);
        let from = absent.len();
        let slots = &mut self.tours[r].slots;
        let len = slots.len() - 2;
        let at = slots.iter().position(|o| o.node == c).unwrap_or(1) - 1;
        let mut keep = 0;
        if size > 1 && size < len && rng.unit() < SPLIT {
            keep = 1;
            while size + keep < len && rng.unit() > GROW {
                keep += 1;
            }
        }
        let whole = size + keep;
        let low = (at + 1).saturating_sub(whole);
        let start = 1 + low + rng.below(at.min(len - whole) - low + 1);
        // The kept part lies anywhere inside the string.
        let hole = start + if keep > 0 { 1 + rng.below(size - 1) } else { size };
        let mut i = 0;
        slots.retain(|o| {
            let gone = i >= start && i < start + whole && !(i >= hole && i < hole + keep);
            i += 1;
            if gone {
                absent.push(o.node);
            }
            !gone
        });
        let mut change = 0;
        for &o in &absent[from..] {
            self.assign(o, OUT);
            change += self.price[o as usize];
        }
        if self.tours[r].slots.len() == 2 {
            let t = &mut self.tours[r];
            t.slots.clear();
            self.used[t.kind] -= 1;
            self.free.push(r);
            return Some(change - std::mem::take(&mut t.cost));
        }
        self.refresh(r).then(|| change + self.settle(r))
    }

    /// Inserts at the cheapest place that is not skipped by a blink, unless staying
    /// outside costs less. Returns the change of cost.
    fn insert(&mut self, c: u32, near: &[u32], limit: i64, rng: &mut Rng) -> i64 {
        let p = self.p;
        let mut best = (limit, OUT, 0);
        self.stamp += 1;
        for &o in near {
            let r = self.route[o as usize];
            if r == OUT {
                continue;
            }
            if self.seen[r as usize] != self.stamp {
                self.seen[r as usize] = self.stamp;
                self.base[r as usize] = self.base_of(c as usize, r as usize);
            }
            let base = self.base[r as usize];
            if base < best.0 {
                let i = self.place[o as usize] as usize;
                self.scan(c, r as usize, base, i - 1..i + 1, rng, &mut best);
            }
        }
        if best.1 == OUT && (p.prize[c as usize] == 0 || rng.below(30) == 0) {
            for r in 0..self.tours.len() {
                let slots = &self.tours[r].slots;
                if slots.is_empty() {
                    continue;
                }
                let base = self.base_of(c as usize, r);
                if base < best.0 {
                    // Neither start of the service fits before the first slot that can follow.
                    let ready = p.window[c as usize][0] + p.service[c as usize];
                    let from = if p.timed { slots[1..].partition_point(|s| i64::from(s.late) < ready) } else { 0 };
                    self.scan(c, r, base, from..slots.len() - 1, rng, &mut best);
                }
            }
        }
        let mut kind = usize::MAX;
        for (k, new) in p.kinds.iter().enumerate() {
            let q = p.demand[c as usize];
            if p.allowed[c as usize] >> k & 1 == 1 && self.used[k] < new.vehicles.len() && q[0].max(q[1]) <= new.capacity {
                let (out, back) = (p.d(new.depot, c as usize), p.d(c as usize, new.depot));
                let cost = new.fixed + new.unit * (out + back);
                if cost < best.0 && self.alone(c as usize, new.depot, out, back) {
                    if self.blink == 0 {
                        self.blink = pause(rng);
                    } else {
                        self.blink -= 1;
                        (best, kind) = ((cost, OUT - 1, 0), k);
                    }
                }
            }
        }
        let (extra, mut r, i) = best;
        if r == OUT {
            return 0;
        }
        if kind != usize::MAX {
            if self.free.is_empty() {
                self.free.push(self.tours.len());
                self.tours.push(Tour::default());
                self.is_saved.push(false);
                self.seen.push(0);
                self.base.push(0);
            }
            r = self.free.pop().unwrap_or(0) as u32;
            self.save(r as usize);
            let depot = Slot { node: p.kinds[kind].depot as u32, ..Slot::default() };
            let t = &mut self.tours[r as usize];
            t.kind = kind;
            t.slots.extend([depot, Slot { node: c, ..Slot::default() }, depot]);
            self.used[kind] += 1;
        } else {
            self.save(r as usize);
            self.tours[r as usize].slots.insert(i + 1, Slot { node: c, ..Slot::default() });
        }
        self.assign(c, r);
        let good = self.refresh(r as usize);
        debug_assert!(good);
        let change = self.settle(r as usize);
        // A blink may have hidden a cheaper kind, which `settle` still finds.
        debug_assert!(change <= extra);
        change - self.price[c as usize]
    }

    fn alone(&self, c: usize, depot: usize, out: i64, back: i64) -> bool {
        let p = self.p;
        if !p.timed {
            return true;
        }
        let start = p.window[c][0].max(p.window[depot][0] + p.service[depot] + out);
        start <= p.window[c][1]
            && start + p.service[c] + back <= p.window[depot][1]
            && p.duration.is_none_or(|limit| {
                let whole = self.span(depot).then(p.service[depot] + out, self.span(c));
                whole.then(p.service[c] + back, self.span(depot)).duration <= limit
            })
    }

    /// What route `r` costs more with the load of `c`, apart from the added distance,
    /// or `i64::MAX` when no vehicle fits.
    fn base_of(&self, c: usize, r: usize) -> i64 {
        let p = self.p;
        let tour = &self.tours[r];
        let q = p.demand[c];
        let load = [tour.load[0] + q[0], tour.load[1] + q[1]];
        let kinds = tour.allowed & p.allowed[c];
        if self.plain {
            let fits = load[0].max(load[1]) <= p.kinds[tour.kind].capacity && kinds >> tour.kind & 1 == 1;
            return if fits { 0 } else { i64::MAX };
        }
        let cost = self.price_of(kinds, Some(tour.kind), load, tour.length).0;
        if cost == i64::MAX { cost } else { cost - tour.cost }
    }

    /// Tries `c` behind the slots `places` of route `r`.
    fn scan(&mut self, c: u32, r: usize, base: i64, places: std::ops::Range<usize>, rng: &mut Rng, best: &mut (i64, u32, usize)) {
        let p = self.p;
        let c = c as usize;
        let tour = &self.tours[r];
        // A longer route may prefer another kind, whose unit cost is at least the least one.
        let unit = self.cheapest;
        let limit = |cost: i64| if cost >= i64::from(BARRED) / 2 * unit.max(1) { BARRED / 2 } else { (cost - base).div_euclid(unit.max(1)) as i32 };
        let mut least = limit(best.0).saturating_add(i32::from(unit > 1));
        let mut place = usize::MAX;
        let (row, column) = (p.row(c), p.column(c));
        let (open, shut, service) = (p.window[c][0] as i32, p.window[c][1] as i32, p.service[c] as i32);
        let slots = &tour.slots;
        let mut near = column[slots[places.start.min(slots.len() - 1)].node as usize];
        for i in places {
            let (a, b) = (&slots[i], &slots[i + 1]);
            if p.timed && a.leave > shut {
                break;
            }
            let far = row[b.node as usize];
            let extra = near + far - a.arc;
            if extra < least {
                let start = (a.leave + near).max(open);
                let fits = !p.timed
                    || start <= shut
                        && start + service + far <= b.late
                        && p.duration.is_none_or(|limit| {
                            let head = tour.head[i].then(p.service[a.node as usize] + i64::from(near), self.span(c));
                            head.then(p.service[c] + i64::from(far), tour.tail[i + 1]).duration <= limit
                        });
                if fits {
                    if self.blink == 0 {
                        self.blink = pause(rng);
                    } else {
                        self.blink -= 1;
                        (least, place) = (extra, i);
                    }
                }
            }
            near = column[b.node as usize];
        }
        if place == usize::MAX {
            return;
        }
        let cost = if self.plain {
            unit * i64::from(least)
        } else {
            let q = p.demand[c];
            let load = [tour.load[0] + q[0], tour.load[1] + q[1]];
            self.price_of(tour.allowed & p.allowed[c], Some(tour.kind), load, tour.length + i64::from(least)).0 - tour.cost
        };
        if cost < best.0 {
            *best = (cost, r as u32, place);
        }
    }

    fn routes(&self) -> impl Iterator<Item = Route> + '_ {
        let used = self.tours.iter().filter(|t| !t.slots.is_empty());
        used.map(|t| (t.kind, t.slots[1..t.slots.len() - 1].iter().map(|s| s.node).collect()))
    }
}

/// Positions until the next blink, geometrically distributed.
fn pause(rng: &mut Rng) -> usize {
    ((1.0 - rng.unit()).ln() / (1.0 - BLINK).ln()) as usize
}

/// Order in which removed clients return.
fn sort(p: &Problem, absent: &mut [u32], rng: &mut Rng) {
    rng.shuffle(absent);
    let q = |c: u32| p.demand[c as usize][0].max(p.demand[c as usize][1]);
    let home = |c: u32| (0..p.depots).map(|d| p.d(c as usize, d)).min().unwrap_or(0);
    let w = |c: u32| p.window[c as usize];
    match rng.below(if p.timed { 17 } else { 11 }) {
        0..=3 => {}
        4..=7 => absent.sort_by_key(|&c| -q(c)),
        8..=9 => absent.sort_by_key(|&c| -home(c)),
        10 => absent.sort_by_key(|&c| home(c)),
        11..=12 => absent.sort_by_key(|&c| w(c)[1] - w(c)[0]),
        13..=14 => absent.sort_by_key(|&c| w(c)[0]),
        _ => absent.sort_by_key(|&c| -w(c)[1]),
    }
}

pub fn run(p: &Problem, clock: &Clock, rng: &mut Rng, best: &mut Best) -> Value {
    let n = p.n();
    let near = p.nearest(n.min(400), |a, b| p.d(a, b).min(p.d(b, a)));
    let reach = near[p.depots].len().min(REACH);
    let widest = (0..p.depots).flat_map(|d| p.clients().map(move |c| p.d(c, d))).max().unwrap_or(1);
    let dearest = p.kinds.iter().map(|k| k.fixed + 2 * widest * k.unit).max().unwrap_or(1);
    let required = 10 * dearest + 1;
    let mut s = State {
        p,
        tours: Vec::new(),
        free: Vec::new(),
        used: vec![0; p.kinds.len()],
        route: vec![OUT; p.nodes],
        outside: Vec::new(),
        waits: vec![OUT; p.nodes],
        saved: Vec::new(),
        is_saved: Vec::new(),
        spare: Vec::new(),
        moved: Vec::new(),
        seen: Vec::new(),
        base: Vec::new(),
        place: vec![0; p.nodes],
        stamp: 0,
        blink: pause(rng),
        price: p.prize.iter().map(|&v| if v > 0 { v } else { required }).collect(),
        cheapest: p.kinds.iter().map(|k| k.unit).min().unwrap_or(1),
        plain: p.at_depot.iter().all(|k| k.count_ones() <= 1) && p.kinds.iter().all(|k| k.unit == p.kinds[0].unit),
    };
    let mut absent: Vec<u32> = p.clients().map(|c| c as u32).collect();
    let mut cost: i64 = absent.iter().map(|&c| s.price[c as usize]).sum();
    // Clients that still must be placed.
    let mut open = absent.iter().filter(|&&c| p.prize[c as usize] == 0).count();
    absent.iter().for_each(|&c| s.wait(c, true));
    sort(p, &mut absent, rng);
    for &c in &absent {
        // Prizes do not count yet, since the first client of a route pays for the whole way.
        cost += s.insert(c, &near[c as usize][..reach], required, rng);
        open -= usize::from(p.prize[c as usize] == 0 && s.route[c as usize] != OUT);
    }
    s.close(true);
    if open == 0 {
        best.offer(clock.elapsed(), cost, s.routes());
    }
    let span = |k: usize| {
        let (a, b) = p.xy.iter().fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), q| (a.min(q[k]), b.max(q[k])));
        b - a
    };
    // Cost of the side of the square, from a matrix entry to know the units.
    let units = p.clients().map(|c| (p.d(c, 0), ((p.xy[c][0] - p.xy[0][0]).powi(2) + (p.xy[c][1] - p.xy[0][1]).powi(2)).sqrt()));
    let far = units.max_by(|a, b| a.1.total_cmp(&b.1)).filter(|u| u.1 > 0.0).map_or(1.0, |u| u.0 as f64 / u.1);
    let unit = p.kinds.iter().map(|k| k.unit).min().unwrap_or(1).max(1) as f64;
    let width = span(0).max(span(1)) / 1000.0 * far * unit;
    let optional = p.prize.iter().any(|&v| v > 0);
    let mut done: Vec<u32> = Vec::new();
    let (begin, total) = (clock.elapsed(), clock.left().max(1e-9));
    let (mut temperature, mut rounds, mut broken) = (0.0, 0u64, 0u64);
    loop {
        if rounds % 32 == 0 {
            if clock.over() {
                break;
            }
            temperature = width * HOT * (COLD / HOT).powf((clock.elapsed() - begin) / total);
        }
        rounds += 1;
        let used = s.used.iter().sum::<usize>().max(1);
        let longest = LONGEST.min(n as f64 / used as f64);
        let strings = (4.0 * REMOVED / (1.0 + longest) - 1.0).max(1.0);
        let strings = (rng.unit() * strings + 1.0) as usize;
        let mut seed = p.depots as u32 + rng.below(n) as u32;
        if open > 0 && rng.below(2) == 0 {
            seed = s.outside[rng.below(s.outside.len())];
        }
        let mut change = 0;
        let mut good = true;
        absent.clear();
        done.clear();
        for &c in std::iter::once(&seed).chain(&near[seed as usize]) {
            if done.len() >= strings {
                break;
            }
            let r = s.route[c as usize];
            if r == OUT {
                if s.outside.len() > absent.len() && !absent.contains(&c) {
                    absent.push(c);
                }
                continue;
            }
            if done.contains(&r) {
                continue;
            }
            let len = s.tours[r as usize].slots.len() - 2;
            let size = ((rng.unit() * longest.min(len as f64) + 1.0) as usize).min(len);
            match s.cut(r as usize, c, size, rng, &mut absent) {
                Some(v) => change += v,
                None => good = false,
            }
            done.push(r);
        }
        if open > 0 {
            for _ in 0..WAITING.min(open) {
                let c = s.outside[rng.below(s.outside.len())];
                if !absent.contains(&c) {
                    absent.push(c);
                }
            }
        }
        if !good {
            broken += 1;
            s.close(false);
            continue;
        }
        sort(p, &mut absent, rng);
        let generous = if optional { 1.0 + rng.unit() * GENEROUS } else { 1.0 };
        let bar = -temperature * (1.0 - rng.unit()).ln();
        // Every client still to come adds at least about zero, so a sum above the bar
        // ends the iteration. Barred arcs are the exception, since clients can remove them.
        let mut sum = change - absent.iter().map(|&c| s.price[c as usize]).sum::<i64>();
        let mut accept = true;
        for &c in &absent {
            let limit = (s.price[c as usize] as f64 * generous) as i64;
            let step = s.insert(c, &near[c as usize][..reach], limit, rng);
            change += step;
            sum += step + s.price[c as usize];
            if sum as f64 >= bar && (p.turned.is_none() || sum < i64::from(BARRED) / 2) {
                accept = false;
                break;
            }
        }
        accept &= (change as f64) < bar;
        if accept {
            for &(c, old) in &s.moved {
                if p.prize[c as usize] == 0 {
                    // A client may move several times, but its first and last states bracket the change.
                    if old == OUT {
                        open -= 1;
                    } else {
                        open += 1;
                    }
                }
            }
        }
        s.close(accept);
        if accept {
            cost += change;
            if cost < best.cost && open == 0 {
                best.offer(clock.elapsed(), cost, s.routes());
            }
        }
    }
    json!({"tours": s.tours.len(), "iterations": rounds, "broken": broken, "missing": open})
}
