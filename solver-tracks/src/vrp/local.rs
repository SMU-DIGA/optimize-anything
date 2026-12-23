//! Local search over penalised load, time warp and duration. Time windows follow
//! the segments of Vidal et al. 2013 (Computers & Operations Research 40(1)):
//! duration, time warp, earliest and latest start of a part of a route, joined in
//! constant time. Moves between granular neighbours: exchange of up to three
//! consecutive clients for up to two, 2-opt*, 2-opt when arcs have no direction,
//! insertion, removal and replacement of optional clients, and exchange of the
//! vehicles of two routes.
use super::{Problem, Route};
use crate::util::Rng;

pub const NONE: u32 = u32::MAX;

/// Part of a route. `duration` counts the service of its clients.
#[derive(Clone, Copy, Debug, Default)]
pub struct Part {
    duration: i64,
    warp: i64,
    early: i64,
    late: i64,
}

impl Part {
    /// `after` follows over an arc of `gap` time units.
    #[inline]
    fn then(self, gap: i64, after: Self) -> Self {
        let shift = self.duration - self.warp + gap;
        let wait = (after.early - shift - self.late).max(0);
        let warp = (self.early + shift - after.late).max(0);
        Part {
            duration: self.duration + after.duration + gap + wait,
            warp: self.warp + after.warp + warp,
            early: (after.early - shift).max(self.early) - wait,
            late: (after.late - shift).min(self.late) + warp,
        }
    }
}

#[derive(Clone, Copy, Default)]
struct Node {
    next: u32,
    prev: u32,
    route: u32,
    place: u32,
    /// Load and distance from the depot up to the node.
    load: [i64; 2],
    way: i64,
    /// Kinds that may serve everything up to the node, and from the node on.
    before: u64,
    behind: u64,
}

/// Nodes `0..p.nodes` as in the problem. Every route is a ring through its own node `p.nodes + r`.
pub struct Local<'a> {
    p: &'a Problem,
    near: &'a [Vec<u32>],
    n: usize,
    /// Penalties of a unit of load and of a unit of time.
    pub load_price: i64,
    pub time_price: i64,
    node: Vec<Node>,
    /// Part from the depot up to the node, and from the node to the depot.
    head: Vec<Part>,
    tail: Vec<Part>,
    single: Vec<Part>,
    pub kind: Vec<usize>,
    size: Vec<u32>,
    load: Vec<[i64; 2]>,
    way: Vec<i64>,
    penalty: Vec<i64>,
    changed: Vec<u64>,
    /// First unused route of every kind.
    empty: Vec<u32>,
    first: Vec<usize>,
    tested: Vec<u64>,
    paired: Vec<u64>,
    moves: u64,
    /// Sum of all applied deltas, compared with full costs by the tests.
    pub gained: i64,
    order: Vec<u32>,
    limited: bool,
    /// Vehicles differ, so an exchange of vehicles can pay.
    mixed: bool,
    left: Vec<u32>,
    right: Vec<u32>,
}

impl<'a> Local<'a> {
    /// `slots[k]` routes of kind k at most.
    pub fn new(p: &'a Problem, near: &'a [Vec<u32>], slots: &[usize]) -> Self {
        let mut first = vec![0];
        let mut kind = Vec::new();
        for (k, &count) in slots.iter().enumerate() {
            kind.extend(std::iter::repeat_n(k, count));
            first.push(kind.len());
        }
        let (fleet, all) = (kind.len(), p.nodes + kind.len());
        let single = (0..p.nodes).chain(kind.iter().map(|&k| p.kinds[k].depot));
        let single = single.map(|c| Part { duration: p.service[c], warp: 0, early: p.window[c][0], late: p.window[c][1] }).collect();
        let every = if p.kinds.len() == 64 { u64::MAX } else { (1 << p.kinds.len()) - 1 };
        Local {
            p,
            near,
            n: p.nodes,
            load_price: 1,
            time_price: 1,
            node: vec![Node { route: NONE, ..Node::default() }; all],
            head: vec![Part::default(); all],
            tail: vec![Part::default(); all],
            single,
            size: vec![0; fleet],
            load: vec![[0; 2]; fleet],
            way: vec![0; fleet],
            penalty: vec![0; fleet],
            changed: vec![0; fleet],
            empty: vec![NONE; p.kinds.len()],
            tested: vec![0; p.nodes],
            paired: vec![0; fleet],
            moves: 0,
            gained: 0,
            order: p.clients().map(|c| c as u32).collect(),
            limited: p.clients().any(|c| p.allowed[c] != every),
            mixed: p.kinds.iter().any(|k| {
                let o = &p.kinds[0];
                (k.capacity, k.fixed, k.unit, k.depot) != (o.capacity, o.fixed, o.unit, o.depot)
            }),
            left: Vec::new(),
            right: Vec::new(),
            kind,
            first,
        }
    }

    #[inline]
    fn at(&self, c: u32) -> usize {
        if (c as usize) < self.n { c as usize } else { self.p.kinds[self.kind[c as usize - self.n]].depot }
    }
    #[inline]
    fn d(&self, a: u32, b: u32) -> i64 {
        self.p.d(self.at(a), self.at(b))
    }
    #[inline]
    fn depot(&self, r: usize) -> u32 {
        (self.n + r) as u32
    }
    #[inline]
    fn is_depot(&self, c: u32) -> bool {
        c as usize >= self.n
    }
    #[inline]
    fn route(&self, c: u32) -> usize {
        self.node[c as usize].route as usize
    }
    #[inline]
    fn next(&self, c: u32) -> u32 {
        self.node[c as usize].next
    }
    #[inline]
    fn prev(&self, c: u32) -> u32 {
        self.node[c as usize].prev
    }
    #[inline]
    fn over(&self, r: usize, load: [i64; 2]) -> i64 {
        let q = self.p.kinds[self.kind[r]].capacity;
        ((load[0] - q).max(0) + (load[1] - q).max(0)) * self.load_price
    }
    #[inline]
    fn late(&self, part: Part) -> i64 {
        let long = self.p.duration.map_or(0, |limit| (part.duration - part.warp - limit).max(0));
        (part.warp + long) * self.time_price
    }
    #[inline]
    fn unit(&self, r: usize) -> i64 {
        self.p.kinds[self.kind[r]].unit
    }
    #[inline]
    fn fixed(&self, r: usize) -> i64 {
        self.p.kinds[self.kind[r]].fixed
    }
    #[inline]
    fn may(&self, c: u32, r: usize) -> bool {
        !self.limited || self.p.allowed[c as usize] >> self.kind[r] & 1 == 1
    }

    /// Loads a solution. Clients without a place are left out. Two routes that are
    /// not `fresh` are taken as a local optimum with each other.
    pub fn load(&mut self, routes: &[Route], fresh: impl Fn(usize) -> bool) {
        self.moves += 1;
        for c in self.p.clients() {
            self.node[c].route = NONE;
        }
        let mut next = self.first[..self.empty.len()].to_vec();
        for (i, (k, r)) in routes.iter().enumerate().filter(|r| !r.1 .1.is_empty()) {
            if next[*k] < self.first[k + 1] {
                self.link(next[*k], r);
                if !fresh(i) {
                    self.changed[next[*k]] = self.moves - 1;
                }
                next[*k] += 1;
            }
        }
        for (k, &from) in next.iter().enumerate() {
            for r in from..self.first[k + 1] {
                self.link(r, &[]);
            }
        }
        for k in 0..self.empty.len() {
            self.look(k);
        }
        self.tested.fill(self.moves);
        self.paired.fill(self.moves);
    }

    pub fn routes(&self) -> Vec<Route> {
        let used = (0..self.kind.len()).filter(|&r| self.size[r] > 0);
        used.map(|r| {
            let mut out = Vec::with_capacity(self.size[r] as usize);
            self.walk(self.next(self.depot(r)), self.depot(r), &mut out);
            (self.kind[r], out)
        })
        .collect()
    }

    /// Whether each of `routes` breaks a restriction.
    pub fn late_or_full(&self) -> Vec<bool> {
        (0..self.kind.len()).filter(|&r| self.size[r] > 0).map(|r| self.penalty[r] > 0).collect()
    }

    /// Sums of excess load and excess time, without prices.
    pub fn excess(&self) -> (i64, i64) {
        let mut sum = (0, 0);
        for r in 0..self.kind.len() {
            let q = self.p.kinds[self.kind[r]].capacity;
            sum.0 += (self.load[r][0] - q).max(0) + (self.load[r][1] - q).max(0);
            sum.1 += if self.time_price > 0 { (self.penalty[r] - self.over(r, self.load[r])) / self.time_price } else { 0 };
        }
        sum
    }

    fn walk(&self, mut c: u32, end: u32, out: &mut Vec<u32>) {
        while c != end {
            out.push(c);
            c = self.next(c);
        }
    }

    fn look(&mut self, k: usize) {
        let found = (self.first[k]..self.first[k + 1]).find(|&r| self.size[r] == 0);
        self.empty[k] = found.map_or(NONE, |r| r as u32);
    }

    fn link(&mut self, r: usize, nodes: &[u32]) {
        let depot = self.depot(r);
        let mut last = depot;
        for &c in nodes {
            self.join(last, c);
            last = c;
        }
        self.join(last, depot);
        self.refresh(r);
    }

    #[inline]
    fn join(&mut self, a: u32, b: u32) {
        self.node[a as usize].next = b;
        self.node[b as usize].prev = a;
    }

    fn refresh(&mut self, r: usize) {
        let depot = self.depot(r);
        let home = self.at(depot);
        let timed = self.p.timed;
        let (mut last, mut c) = (home, self.next(depot));
        let (mut place, mut load, mut way, mut before) = (0, [0; 2], 0, u64::MAX);
        let mut part = self.single[depot as usize];
        self.head[depot as usize] = part;
        while c != depot {
            let i = c as usize;
            let gap = self.p.d(last, i);
            place += 1;
            way += gap;
            load[0] += self.p.demand[i][0];
            load[1] += self.p.demand[i][1];
            before &= self.p.allowed[i];
            let node = &mut self.node[i];
            (node.place, node.load, node.way, node.before, node.route) = (place, load, way, before, r as u32);
            if timed {
                part = part.then(gap, self.single[i]);
                self.head[i] = part;
            }
            last = i;
            c = node.next;
        }
        let gap = self.p.d(last, home);
        way += gap;
        let was = self.size[r];
        (self.size[r], self.load[r], self.way[r], self.changed[r]) = (place, load, way, self.moves);
        let node = &mut self.node[depot as usize];
        (node.route, node.place, node.load, node.way, node.before, node.behind) = (r as u32, 0, [0; 2], 0, u64::MAX, u64::MAX);
        self.penalty[r] = self.over(r, load);
        if timed {
            self.penalty[r] += self.late(part.then(gap, self.single[depot as usize]));
        }
        if timed || self.limited {
            let (mut last, mut c, mut behind) = (depot, self.prev(depot), u64::MAX);
            let mut part = self.single[depot as usize];
            self.tail[depot as usize] = part;
            while c != depot {
                part = self.single[c as usize].then(self.d(c, last), part);
                self.tail[c as usize] = part;
                behind &= self.p.allowed[c as usize];
                self.node[c as usize].behind = behind;
                last = c;
                c = self.prev(c);
            }
        }
        if (was == 0) != (place == 0) {
            self.look(self.kind[r]);
        }
    }

    fn moved(&mut self, ru: usize, rv: usize, delta: i64) -> bool {
        self.gained -= delta;
        self.moves += 1;
        self.refresh(ru);
        if ru != rv {
            self.refresh(rv);
        }
        true
    }

    /// Exchanges `u` and the `m - 1` clients behind it for `v` and the `k - 1` behind
    /// it, or moves them behind `v` when `k` is zero. All ends are given.
    #[allow(clippy::too_many_arguments)]
    #[inline]
    fn exchange(&mut self, u: u32, m: usize, eu: u32, v: u32, k: usize, ev: u32) -> bool {
        let (ru, rv) = (self.route(u), self.route(v));
        let (pu, xu) = (self.prev(u), self.next(eu));
        // The place of the second part is between `pv` and `xv`.
        let (pv, xv) = if k == 0 { (v, self.next(v)) } else { (self.prev(v), self.next(ev)) };
        if ru == rv {
            let (iu, iv) = (self.node[u as usize].place as usize, self.node[v as usize].place as usize);
            if k == 0 {
                if (iu..iu + m).contains(&iv) || iv + 1 == iu {
                    return false;
                }
            } else if iu < iv + k && iv < iu + m || iu + m == iv || iv + k == iu {
                // Overlapping or adjacent parts are covered by moves without a second part.
                return false;
            }
            let mut way = -self.d(pu, u) - self.d(eu, xu);
            if k == 0 {
                way += self.d(pu, xu) + self.d(pv, u) + self.d(eu, xv) - self.d(pv, xv);
            } else {
                way += self.d(pu, v) + self.d(ev, xu) + self.d(pv, u) + self.d(eu, xv) - self.d(pv, v) - self.d(ev, xv);
            }
            let mut delta = way * self.unit(ru);
            if delta >= self.penalty[ru] {
                return false;
            }
            if self.p.timed {
                let forward = iu < iv;
                let (front, back) = if forward { (pu, xv) } else { (pv, xu) };
                let mut part = self.head[front as usize];
                let mut last = front;
                let mut run = |s: &Self, from: u32, end: u32| {
                    let mut c = from;
                    loop {
                        part = part.then(s.d(last, c), s.single[c as usize]);
                        last = c;
                        if c == end {
                            break;
                        }
                        c = s.next(c);
                    }
                };
                if forward {
                    if k > 0 {
                        run(self, v, ev);
                    }
                    run(self, xu, pv);
                    run(self, u, eu);
                } else {
                    run(self, u, eu);
                    run(self, xv, pu);
                    if k > 0 {
                        run(self, v, ev);
                    }
                }
                let whole = part.then(self.d(last, back), self.tail[back as usize]);
                delta += self.late(whole) + self.over(ru, self.load[ru]) - self.penalty[ru];
            }
            if delta >= 0 {
                return false;
            }
            self.splice(u, eu, v, k, ev);
            return self.moved(ru, ru, delta);
        }
        let mut du = -self.d(pu, u) - self.d(eu, xu);
        let mut dv = self.d(pv, u) + self.d(eu, xv);
        if k == 0 {
            du += self.d(pu, xu);
            dv -= self.d(pv, xv);
        } else {
            du += self.d(pu, v) + self.d(ev, xu);
            dv -= self.d(pv, v) + self.d(ev, xv);
        }
        if self.unit(ru) != self.unit(rv) {
            // Arcs inside the parts change their price.
            for (from, to, sign) in [(u, eu, 1), (v, if k == 0 { v } else { ev }, -1)] {
                let mut c = from;
                while c != to {
                    let next = self.next(c);
                    let way = self.d(c, next) * sign;
                    (du, dv) = (du - way, dv + way);
                    c = next;
                }
            }
        }
        let mut delta = du * self.unit(ru) + dv * self.unit(rv) - self.penalty[ru] - self.penalty[rv];
        if k == 0 && self.size[ru] as usize == m {
            delta -= self.fixed(ru);
        }
        if self.size[rv] == 0 {
            delta += self.fixed(rv);
        }
        if delta >= 0 {
            return false;
        }
        // Net load that goes from u's route to v's, and the parts that change place.
        let (mut give, mut c) = ([0; 2], u);
        let mut part = self.single[u as usize];
        for i in 0..m {
            if !self.may(c, rv) {
                return false;
            }
            let q = self.p.demand[c as usize];
            give = [give[0] + q[0], give[1] + q[1]];
            if i > 0 && self.p.timed {
                part = part.then(self.d(self.prev(c), c), self.single[c as usize]);
            }
            c = self.next(c);
        }
        let mut other = self.single[v as usize];
        c = v;
        for i in 0..k {
            if !self.may(c, ru) {
                return false;
            }
            let q = self.p.demand[c as usize];
            give = [give[0] - q[0], give[1] - q[1]];
            if i > 0 && self.p.timed {
                other = other.then(self.d(self.prev(c), c), self.single[c as usize]);
            }
            c = self.next(c);
        }
        let (lu, lv) = (self.load[ru], self.load[rv]);
        delta += self.over(ru, [lu[0] - give[0], lu[1] - give[1]]) + self.over(rv, [lv[0] + give[0], lv[1] + give[1]]);
        if delta >= 0 {
            return false;
        }
        if self.p.timed {
            let whole = self.head[pv as usize].then(self.d(pv, u), part).then(self.d(eu, xv), self.tail[xv as usize]);
            delta += self.late(whole);
            if delta >= 0 {
                return false;
            }
            let first = self.head[pu as usize];
            let whole = if k == 0 {
                first.then(self.d(pu, xu), self.tail[xu as usize])
            } else {
                first.then(self.d(pu, v), other).then(self.d(ev, xu), self.tail[xu as usize])
            };
            delta += self.late(whole);
            if delta >= 0 {
                return false;
            }
        }
        self.splice(u, eu, v, k, ev);
        self.moved(ru, rv, delta)
    }

    fn splice(&mut self, u: u32, eu: u32, v: u32, k: usize, ev: u32) {
        let (pu, xu) = (self.prev(u), self.next(eu));
        if k == 0 {
            let xv = self.next(v);
            self.join(pu, xu);
            // `v` may precede `u` directly in no accepted move, so its next node is still valid.
            let xv = if xv == u { xu } else { xv };
            self.join(v, u);
            self.join(eu, xv);
        } else {
            let (pv, xv) = (self.prev(v), self.next(ev));
            self.join(pu, v);
            self.join(ev, xu);
            self.join(pv, u);
            self.join(eu, xv);
        }
    }

    /// The routes of `u` and `v` exchange everything behind these two.
    fn tails(&mut self, u: u32, v: u32) -> bool {
        let (ru, rv) = (self.route(u), self.route(v));
        let (x, y) = (self.next(u), self.next(v));
        let (nu, nv) = (self.node[u as usize], self.node[v as usize]);
        let (du, dv) = (self.depot(ru), self.depot(rv));
        let (lu, lv) = (self.prev(du), self.prev(dv));
        let (hu, hv) = (self.at(du), self.at(dv));
        if self.is_depot(x) && self.is_depot(y) {
            return false;
        }
        // Distance behind the first arc of a tail, with the way home to another depot.
        let rest = |s: &Self, x: u32, last: u32, r: usize, old: u32, new: u32| {
            if s.is_depot(x) {
                0
            } else {
                s.way[r] - s.node[x as usize].way - if hu == hv { 0 } else { s.d(last, old) - s.d(last, new) }
            }
        };
        let (to_y, to_x) = (if self.is_depot(y) { du } else { y }, if self.is_depot(x) { dv } else { x });
        let way_u = nu.way + self.d(u, to_y) + rest(self, y, lv, rv, dv, du);
        let way_v = nv.way + self.d(v, to_x) + rest(self, x, lu, ru, du, dv);
        let mut delta = (way_u - self.way[ru]) * self.unit(ru) + (way_v - self.way[rv]) * self.unit(rv) - self.penalty[ru] - self.penalty[rv];
        if self.is_depot(u) && self.is_depot(y) {
            delta -= self.fixed(ru);
        }
        if self.is_depot(v) && self.is_depot(x) {
            delta -= self.fixed(rv);
        }
        for r in [ru, rv] {
            if self.size[r] == 0 {
                delta += self.fixed(r);
            }
        }
        if delta >= 0 {
            return false;
        }
        let (qu, qv) = (self.load[ru], self.load[rv]);
        delta += self.over(ru, [nu.load[0] + qv[0] - nv.load[0], nu.load[1] + qv[1] - nv.load[1]])
            + self.over(rv, [nv.load[0] + qu[0] - nu.load[0], nv.load[1] + qu[1] - nu.load[1]]);
        if delta >= 0 {
            return false;
        }
        if self.limited {
            let (behind_u, behind_v) = (self.node[x as usize].behind, self.node[y as usize].behind);
            if behind_v >> self.kind[ru] & 1 == 0 || behind_u >> self.kind[rv] & 1 == 0 {
                return false;
            }
        }
        if self.p.timed {
            for (a, b, own) in [(u, y, du), (v, x, dv)] {
                let mut part = self.head[a as usize];
                if self.is_depot(b) {
                    part = part.then(self.d(a, own), self.single[own as usize]);
                } else if hu == hv {
                    part = part.then(self.d(a, b), self.tail[b as usize]);
                } else {
                    let (mut last, mut c) = (a, b);
                    while !self.is_depot(c) {
                        part = part.then(self.d(last, c), self.single[c as usize]);
                        last = c;
                        c = self.next(c);
                    }
                    part = part.then(self.d(last, own), self.single[own as usize]);
                }
                delta += self.late(part);
                if delta >= 0 {
                    return false;
                }
            }
        }
        if self.is_depot(y) {
            self.join(u, du);
        } else {
            self.join(u, y);
            self.join(lv, du);
        }
        if self.is_depot(x) {
            self.join(v, dv);
        } else {
            self.join(v, x);
            self.join(lu, dv);
        }
        self.moved(ru, rv, delta)
    }

    /// Reverses the part behind `u` up to `v`, or joins the heads and the tails of
    /// two routes. Only for arcs without direction and without time.
    fn turn(&mut self, u: u32, v: u32) -> bool {
        let (ru, rv) = (self.route(u), self.route(v));
        let (x, y) = (self.next(u), self.next(v));
        let (nu, nv) = (self.node[u as usize], self.node[v as usize]);
        if ru == rv {
            if nu.place >= nv.place || x == v || self.is_depot(v) {
                return false;
            }
            let delta = (self.d(u, v) + self.d(x, y) - self.d(u, x) - self.d(v, y)) * self.unit(ru);
            if delta >= 0 {
                return false;
            }
            let mut part = std::mem::take(&mut self.left);
            part.clear();
            self.walk(x, y, &mut part);
            let mut last = u;
            for &c in part.iter().rev() {
                self.join(last, c);
                last = c;
            }
            self.join(last, y);
            self.left = part;
            return self.moved(ru, ru, delta);
        }
        if self.at(self.depot(ru)) != self.at(self.depot(rv)) || self.limited || self.is_depot(v) {
            return false;
        }
        let way_u = nu.way + self.d(u, v) + nv.way;
        let way_v = self.way[ru] - nu.way - self.d(u, x) + self.d(x, y) + self.way[rv] - nv.way - self.d(v, y);
        let (qu, qv) = (self.load[ru], self.load[rv]);
        let mut delta = (way_u - self.way[ru]) * self.unit(ru) + (way_v - self.way[rv]) * self.unit(rv) - self.penalty[ru] - self.penalty[rv];
        delta += self.over(ru, [nu.load[0] + nv.load[0], nu.load[1] + nv.load[1]])
            + self.over(rv, [qu[0] - nu.load[0] + qv[0] - nv.load[0], qu[1] - nu.load[1] + qv[1] - nv.load[1]]);
        if self.is_depot(x) && self.is_depot(y) {
            delta -= self.fixed(rv);
        }
        if delta >= 0 {
            return false;
        }
        let (mut a, mut b) = (std::mem::take(&mut self.left), std::mem::take(&mut self.right));
        let (du, dv) = (self.depot(ru), self.depot(rv));
        a.clear();
        b.clear();
        self.walk(self.next(dv), y, &mut a);
        a.reverse();
        self.walk(x, du, &mut b);
        b.reverse();
        let mut last = u;
        for &c in &a {
            self.join(last, c);
            last = c;
        }
        self.join(last, du);
        last = dv;
        for &c in &b {
            self.join(last, c);
            last = c;
        }
        self.join(last, y);
        (self.left, self.right) = (a, b);
        self.moved(ru, rv, delta)
    }

    /// Change of cost when `u`, which has no place, comes behind `v`.
    fn entry(&self, u: u32, v: u32) -> i64 {
        let r = self.route(v);
        if !self.may(u, r) {
            return i64::MAX;
        }
        let y = self.next(v);
        let (q, l) = (self.p.demand[u as usize], self.load[r]);
        let way = self.d(v, u) + self.d(u, y) - self.d(v, y);
        let mut delta = way * self.unit(r) - self.penalty[r] + self.over(r, [l[0] + q[0], l[1] + q[1]]) - self.p.prize[u as usize];
        if self.size[r] == 0 {
            delta += self.fixed(r);
        }
        if self.p.timed {
            let part = self.head[v as usize].then(self.d(v, u), self.single[u as usize]);
            delta += self.late(part.then(self.d(u, y), self.tail[y as usize]));
        }
        delta
    }

    fn enter(&mut self, u: u32, v: u32, delta: i64) -> bool {
        let (r, y) = (self.route(v), self.next(v));
        self.join(v, u);
        self.join(u, y);
        self.moved(r, r, delta)
    }

    /// `u` leaves, and `other` takes its place unless it is `NONE`.
    fn replace(&mut self, u: u32, other: u32) -> bool {
        let r = self.route(u);
        let (a, b) = (self.prev(u), self.next(u));
        let (q, l) = (self.p.demand[u as usize], self.load[r]);
        let mut load = [l[0] - q[0], l[1] - q[1]];
        let mut way = -self.d(a, u) - self.d(u, b);
        let mut delta = self.p.prize[u as usize] - self.penalty[r];
        if other == NONE {
            way += self.d(a, b);
            if self.size[r] == 1 {
                delta -= self.fixed(r);
            }
        } else {
            if !self.may(other, r) {
                return false;
            }
            way += self.d(a, other) + self.d(other, b);
            let q = self.p.demand[other as usize];
            load = [load[0] + q[0], load[1] + q[1]];
            delta -= self.p.prize[other as usize];
        }
        delta += way * self.unit(r) + self.over(r, load);
        if delta >= 0 {
            return false;
        }
        if self.p.timed {
            let mut part = self.head[a as usize];
            let mut last = a;
            if other != NONE {
                part = part.then(self.d(a, other), self.single[other as usize]);
                last = other;
            }
            delta += self.late(part.then(self.d(last, b), self.tail[b as usize]));
            if delta >= 0 {
                return false;
            }
        }
        if other == NONE {
            self.join(a, b);
        } else {
            self.join(a, other);
            self.join(other, b);
        }
        self.node[u as usize].route = NONE;
        self.moved(r, r, delta)
    }

    /// Two routes exchange their vehicles, that is, all their clients.
    fn vehicles(&mut self, a: usize, b: usize) -> bool {
        let (ka, kb) = (self.kind[a], self.kind[b]);
        if self.size[a] == 0 || ka == kb {
            return false;
        }
        self.tails(self.depot(a), self.depot(b))
    }

    /// All moves of `u` with `v`, which may be the depot of a route.
    fn pair(&mut self, u: u32, v: u32) -> bool {
        let same = self.route(u) == self.route(v);
        let x = self.next(u);
        let v_depot = self.is_depot(v);
        let mut ends = [(u, 1), (x, 2), (NONE, 3)];
        let mut count = 1;
        if !self.is_depot(x) {
            count = 2;
            let xx = self.next(x);
            if !self.is_depot(xx) {
                ends[2].0 = xx;
                count = 3;
            }
        }
        let y = self.next(v);
        for &(eu, m) in &ends[..count] {
            if self.exchange(u, m, eu, v, 0, v) {
                return true;
            }
            if !v_depot {
                if m > 1 || u < v {
                    if self.exchange(u, m, eu, v, 1, v) {
                        return true;
                    }
                }
                if m > 1 && !self.is_depot(y) && (m > 2 || u < v) && self.exchange(u, m, eu, v, 2, y) {
                    return true;
                }
            }
        }
        if !same && self.tails(u, v) {
            return true;
        }
        !self.p.timed && self.p.turned.is_none() && self.turn(u, v)
    }

    /// Places every client that must be visited and has no place where it costs least.
    pub fn complete(&mut self, rng: &mut Rng) {
        let mut missing: Vec<u32> = self.p.clients().filter(|&c| self.node[c].route == NONE && self.p.prize[c] == 0).map(|c| c as u32).collect();
        rng.shuffle(&mut missing);
        for u in missing {
            let mut best = (i64::MAX, NONE);
            for &v in &self.near[u as usize] {
                if self.node[v as usize].route != NONE {
                    for v in [v, self.prev(v)] {
                        best = best.min((self.entry(u, v), v));
                    }
                }
            }
            for k in 0..self.empty.len() {
                if self.empty[k] != NONE {
                    let v = self.depot(self.empty[k] as usize);
                    best = best.min((self.entry(u, v), v));
                }
            }
            if best.0 == i64::MAX {
                for r in 0..self.kind.len() {
                    let v = self.depot(r);
                    best = best.min((self.entry(u, v), v));
                }
            }
            if best.0 < i64::MAX {
                self.enter(u, best.1, best.0);
            }
        }
    }

    /// Runs to a local optimum.
    pub fn run(&mut self, rng: &mut Rng, stop: &impl Fn() -> bool) {
        let mut order = std::mem::take(&mut self.order);
        rng.shuffle(&mut order);
        let near = self.near;
        let mut round = 0;
        loop {
            let start = self.moves;
            for (i, &u) in order.iter().enumerate() {
                if i % 64 == 0 && stop() {
                    self.order = order;
                    return;
                }
                let last = std::mem::replace(&mut self.tested[u as usize], self.moves + 1);
                let optional = self.p.prize[u as usize] > 0;
                if self.node[u as usize].route == NONE {
                    self.offer(u);
                    continue;
                }
                if optional && self.replace(u, NONE) {
                    continue;
                }
                for &v in &near[u as usize] {
                    if self.node[v as usize].route == NONE {
                        continue;
                    }
                    let (ru, rv) = (self.route(u), self.route(v));
                    if self.changed[ru].max(self.changed[rv]) < last {
                        continue;
                    }
                    if self.pair(u, v) {
                        continue;
                    }
                    let before = self.prev(v);
                    if self.is_depot(before) {
                        self.pair(u, before);
                    }
                }
                if self.changed[self.route(u)] >= last {
                    for k in 0..self.empty.len() {
                        if self.empty[k] != NONE {
                            self.pair(u, self.depot(self.empty[k] as usize));
                        }
                    }
                }
            }
            if self.mixed {
                for a in 0..self.kind.len() {
                    if self.size[a] == 0 {
                        continue;
                    }
                    let last = std::mem::replace(&mut self.paired[a], self.moves + 1);
                    for b in 0..self.kind.len() {
                        if self.changed[a].max(self.changed[b]) >= last && (self.size[b] > 0 || self.empty[self.kind[b]] == b as u32) {
                            self.vehicles(a, b);
                        }
                    }
                }
            }
            round += 1;
            if self.moves == start && round > 1 || stop() {
                break;
            }
        }
        self.order = order;
    }

    /// The best place for an optional client near its neighbours, if it pays.
    fn offer(&mut self, u: u32) -> bool {
        let near = self.near;
        let mut best = (0, NONE);
        for &v in &near[u as usize] {
            if self.node[v as usize].route == NONE {
                continue;
            }
            best = best.min((self.entry(u, v), v));
            let before = self.prev(v);
            if self.is_depot(before) {
                best = best.min((self.entry(u, before), before));
            }
        }
        for k in 0..self.empty.len() {
            if self.empty[k] != NONE {
                let v = self.depot(self.empty[k] as usize);
                best = best.min((self.entry(u, v), v));
            }
        }
        if best.1 != NONE {
            return self.enter(u, best.1, best.0);
        }
        near[u as usize].iter().any(|&v| self.node[v as usize].route != NONE && self.p.prize[v as usize] > 0 && self.replace(v, u))
    }

    /// Penalised cost with the penalties recomputed from the routes alone.
    #[cfg(test)]
    pub fn total(&self) -> i64 {
        let p = self.p;
        let mut sum = 0;
        let routes = self.routes();
        for (k, r) in &routes {
            let kind = &p.kinds[*k];
            let mut load = [0; 2];
            r.iter().for_each(|&c| (0..2).for_each(|i| load[i] += p.demand[c as usize][i]));
            sum += self.load_price * ((load[0] - kind.capacity).max(0) + (load[1] - kind.capacity).max(0));
            if p.timed {
                // Time warp of the start that is best for the duration, found by simulation from both ends.
                let path: Vec<usize> = std::iter::once(kind.depot).chain(r.iter().map(|&c| c as usize)).chain([kind.depot]).collect();
                let run = |start: i64| {
                    let (mut now, mut warp) = (start, 0);
                    for w in path.windows(2) {
                        now = (now + p.service[w[0]] + p.d(w[0], w[1])).max(p.window[w[1]][0]);
                        warp += (now - p.window[w[1]][1]).max(0);
                        now = now.min(p.window[w[1]][1]);
                    }
                    (warp, now - start + warp)
                };
                let [from, to] = p.window[kind.depot];
                let least = run(from).0;
                // The latest start with the least warp has the least duration.
                let (mut low, mut high) = (from, to);
                while low < high {
                    let middle = low + (high - low + 1) / 2;
                    if run(middle).0 > least { high = middle - 1 } else { low = middle }
                }
                let (warp, duration) = run(low);
                sum += self.time_price * (warp + p.duration.map_or(0, |limit| (duration - warp - limit).max(0)));
            }
        }
        sum + p.cost(&routes)
    }
}
