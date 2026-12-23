//! Local search of HGS-CVRP (Vidal 2022) with penalised overload: relocate,
//! swap, 2-opt and 2-opt* between granular neighbours, and SWAP* between routes
//! whose circle sectors overlap.
use super::Problem;
use crate::util::Rng;

/// Range of polar angles in units of 1/65536 turn. It may wrap around.
#[derive(Clone, Copy, Default)]
struct Sector {
    start: u16,
    size: u16,
}

impl Sector {
    fn holds(self, a: u16) -> bool {
        a.wrapping_sub(self.start) <= self.size
    }
    fn add(&mut self, a: u16) {
        if !self.holds(a) {
            let (up, down) = (a.wrapping_sub(self.start), self.start.wrapping_sub(a));
            // Grow on the side that needs less.
            if up - self.size <= down {
                self.size = up;
            } else {
                (self.start, self.size) = (a, self.size.saturating_add(down));
            }
        }
    }
    fn meets(self, o: Self) -> bool {
        self.holds(o.start) || o.holds(self.start)
    }
}

#[derive(Clone, Copy)]
struct Three {
    tested: u64,
    cost: [i64; 3],
    after: [u32; 3],
}

/// Customers are nodes `1..=n`. Every route is a ring through its own depot node `n + 1 + r`.
pub struct Local<'a> {
    p: &'a Problem,
    near: &'a [Vec<u32>],
    n: usize,
    pub fleet: usize,
    pub penalty: i64,
    next: Vec<u32>,
    prev: Vec<u32>,
    route: Vec<u32>,
    place: Vec<u32>,
    /// Load of the route up to and including the node.
    sum: Vec<i64>,
    load: Vec<i64>,
    size: Vec<u32>,
    changed: Vec<u64>,
    swapped: Vec<u64>,
    sector: Vec<Sector>,
    angle: Vec<u16>,
    /// Gain of leaving out a customer, for SWAP*.
    leave: Vec<i64>,
    three: Vec<Three>,
    tested: Vec<u64>,
    moves: u64,
    /// Sum of all applied deltas, compared with full costs by the tests.
    #[cfg(test)]
    gained: i64,
    order: Vec<u32>,
    order_routes: Vec<u32>,
    left: Vec<u32>,
    right: Vec<u32>,
}

impl<'a> Local<'a> {
    pub fn new(p: &'a Problem, near: &'a [Vec<u32>], fleet: usize, penalty: i64) -> Self {
        let (n, nodes) = (p.n, p.n + 1 + fleet);
        let angle = p.xy.iter().map(|q| {
            let turn = (q[1] - p.xy[0][1]).atan2(q[0] - p.xy[0][0]) / std::f64::consts::TAU;
            (turn.rem_euclid(1.0) * 65535.0) as u16
        });
        Local {
            p,
            near,
            n,
            fleet,
            penalty,
            next: vec![0; nodes],
            prev: vec![0; nodes],
            route: vec![0; nodes],
            place: vec![0; nodes],
            sum: vec![0; nodes],
            load: vec![0; fleet],
            size: vec![0; fleet],
            changed: vec![0; fleet],
            swapped: vec![0; fleet],
            sector: vec![Sector::default(); fleet],
            angle: angle.collect(),
            leave: vec![0; n + 1],
            three: vec![Three { tested: 0, cost: [0; 3], after: [0; 3] }; (n + 1) * fleet],
            tested: vec![0; n + 1],
            moves: 0,
            #[cfg(test)]
            gained: 0,
            order: (1..=n as u32).collect(),
            order_routes: (0..fleet as u32).collect(),
            left: Vec::new(),
            right: Vec::new(),
        }
    }

    #[inline]
    fn d(&self, a: u32, b: u32) -> i64 {
        let (a, b) = (a as usize, b as usize);
        self.p.d(if a > self.n { 0 } else { a }, if b > self.n { 0 } else { b })
    }

    #[inline]
    fn over(&self, load: i64) -> i64 {
        (load - self.p.capacity).max(0) * self.penalty
    }

    #[inline]
    fn depot(&self, r: usize) -> u32 {
        (self.n + 1 + r) as u32
    }

    #[inline]
    fn is_depot(&self, c: u32) -> bool {
        c as usize > self.n
    }

    #[inline]
    fn q(&self, c: u32) -> i64 {
        if self.is_depot(c) { 0 } else { self.p.demand[c as usize] }
    }

    #[cfg(test)]
    pub fn gained(&self) -> i64 {
        self.gained
    }

    pub fn load(&mut self, routes: &[Vec<u32>]) {
        self.moves += 1; // makes everything known about the former routes out of date
        for r in 0..self.fleet {
            self.link(r, routes.get(r).map_or(&[], |l| l));
        }
    }

    /// The routes in order of the angle of their centre of gravity, empty ones left out.
    pub fn routes(&self) -> Vec<Vec<u32>> {
        let mut out = Vec::new();
        for r in 0..self.fleet {
            let depot = self.depot(r);
            let mut route = Vec::with_capacity(self.size[r] as usize);
            let (mut x, mut y, mut c) = (0.0, 0.0, self.next[depot as usize]);
            while c != depot {
                route.push(c);
                x += self.p.xy[c as usize][0] - self.p.xy[0][0];
                y += self.p.xy[c as usize][1] - self.p.xy[0][1];
                c = self.next[c as usize];
            }
            if !route.is_empty() {
                out.push((y.atan2(x), route));
            }
        }
        out.sort_by(|a, b| a.0.total_cmp(&b.0));
        out.into_iter().map(|o| o.1).collect()
    }

    fn link(&mut self, r: usize, nodes: &[u32]) {
        let depot = self.depot(r);
        let mut last = depot;
        for &c in nodes {
            self.next[last as usize] = c;
            self.prev[c as usize] = last;
            last = c;
        }
        self.next[last as usize] = depot;
        self.prev[depot as usize] = last;
        self.refresh(r);
    }

    fn refresh(&mut self, r: usize) {
        let depot = self.depot(r);
        self.route[depot as usize] = r as u32;
        let (mut c, mut place, mut sum) = (self.next[depot as usize], 0, 0);
        let mut sector = Sector { start: if c == depot { 0 } else { self.angle[c as usize] }, size: 0 };
        while c != depot {
            place += 1;
            sum += self.p.demand[c as usize];
            self.place[c as usize] = place;
            self.sum[c as usize] = sum;
            self.route[c as usize] = r as u32;
            sector.add(self.angle[c as usize]);
            c = self.next[c as usize];
        }
        (self.load[r], self.size[r], self.sector[r], self.changed[r]) = (sum, place, sector, self.moves);
    }

    fn insert(&mut self, c: u32, after: u32) {
        let (a, b) = (self.prev[c as usize], self.next[c as usize]);
        self.next[a as usize] = b;
        self.prev[b as usize] = a;
        let y = self.next[after as usize];
        self.next[after as usize] = c;
        self.prev[c as usize] = after;
        self.next[c as usize] = y;
        self.prev[y as usize] = c;
    }

    /// Exchanges two nodes that are not adjacent.
    fn exchange(&mut self, u: u32, v: u32) {
        let (pu, xu) = (self.prev[u as usize], self.next[u as usize]);
        let (pv, xv) = (self.prev[v as usize], self.next[v as usize]);
        for (c, a, b) in [(v, pu, xu), (u, pv, xv)] {
            self.next[a as usize] = c;
            self.prev[c as usize] = a;
            self.next[c as usize] = b;
            self.prev[b as usize] = c;
        }
    }

    fn moved(&mut self, ru: usize, rv: usize, _delta: i64) -> bool {
        #[cfg(test)]
        {
            self.gained -= _delta;
        }
        self.moves += 1;
        self.refresh(ru);
        if ru != rv {
            self.refresh(rv);
        }
        true
    }

    /// Moves 1 to 9 of Vidal 2022 for the pair `u`, `v`. `v` may be a depot node.
    fn pair(&mut self, u: u32, v: u32) -> bool {
        let (ru, rv) = (self.route[u as usize] as usize, self.route[v as usize] as usize);
        let same = ru == rv;
        let (pu, x) = (self.prev[u as usize], self.next[u as usize]);
        let (pv, y) = (self.prev[v as usize], self.next[v as usize]);
        let (xx, yy) = (self.next[x as usize], self.next[y as usize]);
        let (x_depot, y_depot, v_depot) = (self.is_depot(x), self.is_depot(y), self.is_depot(v));
        let (qu, qx) = (self.q(u), self.q(x));
        let (lu, lv) = (self.load[ru], self.load[rv]);
        let now = self.over(lu) + self.over(lv);
        // Change of the penalty when `gives` moves from u's route to v's.
        let shift = |s: &Self, gives: i64| if same { 0 } else { s.over(lu - gives) + s.over(lv + gives) - now };
        let (d_pu_u, d_u_x, d_v_y) = (self.d(pu, u), self.d(u, x), self.d(v, y));
        let d_v_u = self.d(v, u);

        if u != y {
            // Relocate u after v.
            let d_u_y = self.d(u, y);
            let cost = self.d(pu, x) - d_pu_u - d_u_x + d_v_u + d_u_y - d_v_y;
            if (cost < 0 || lu > self.p.capacity) && cost + shift(self, qu) < 0 {
                self.insert(u, v);
                return self.moved(ru, rv, cost + shift(self, qu));
            }
            if v != x && !x_depot {
                let d_x_xx = self.d(x, xx);
                let gone = self.d(pu, xx) - d_pu_u - d_x_xx - d_v_y;
                let d_x_y = self.d(x, y);
                let straight = gone + d_v_u + d_x_y;
                let turned = gone + self.d(v, x) + d_u_y - d_u_x + self.d(x, u);
                let load = shift(self, qu + qx);
                if straight + load < 0 {
                    self.insert(u, v);
                    self.insert(x, u);
                    return self.moved(ru, rv, straight + load);
                }
                if turned + load < 0 {
                    self.insert(x, v);
                    self.insert(u, x);
                    return self.moved(ru, rv, turned + load);
                }
            }
        }
        if !v_depot {
            let d_pv_v = self.d(pv, v);
            let (qv, qy) = (self.q(v), self.q(y));
            if u < v && u != pv && u != y {
                let cost = self.d(pu, v) + self.d(v, x) - d_pu_u - d_u_x + self.d(pv, u) + self.d(u, y) - d_pv_v - d_v_y;
                let cost = cost + shift(self, qu - qv);
                if cost < 0 {
                    self.exchange(u, v);
                    return self.moved(ru, rv, cost);
                }
            }
            if u != pv && x != pv && u != y && !x_depot {
                let cost = self.d(pu, v) + self.d(v, xx) - d_pu_u - self.d(x, xx) + self.d(pv, u) + self.d(x, y) - d_pv_v - d_v_y;
                let cost = cost + shift(self, qu + qx - qv);
                if cost < 0 {
                    self.exchange(u, v);
                    self.insert(x, u);
                    return self.moved(ru, rv, cost);
                }
            }
            if u < v && !x_depot && !y_depot && y != pu && u != y && x != v && v != xx {
                let cost = self.d(pu, v) + self.d(y, xx) - d_pu_u - self.d(x, xx) + self.d(pv, u) + self.d(x, yy) - d_pv_v - self.d(y, yy);
                let cost = cost + shift(self, qu + qx - qv - qy);
                if cost < 0 {
                    self.exchange(u, v);
                    self.exchange(x, y);
                    return self.moved(ru, rv, cost);
                }
            }
        }
        if same {
            // 2-opt inside a route.
            if v_depot || self.place[u as usize] > self.place[v as usize] || x == v {
                return false;
            }
            let cost = d_v_u + self.d(x, y) - d_u_x - d_v_y;
            if cost < 0 {
                let mut c = x;
                self.left.clear();
                while c != y {
                    self.left.push(c);
                    c = self.next[c as usize];
                }
                let mut last = u;
                while let Some(c) = self.left.pop() {
                    self.next[last as usize] = c;
                    self.prev[c as usize] = last;
                    last = c;
                }
                self.next[last as usize] = y;
                self.prev[y as usize] = last;
                return self.moved(ru, ru, cost);
            }
            return false;
        }
        let (su, sv) = (self.sum[u as usize], if v_depot { 0 } else { self.sum[v as usize] });
        let base = -d_u_x - d_v_y - now;
        let crossed = base + d_v_u + self.d(x, y) + self.over(su + sv) + self.over(lu - su + lv - sv);
        let tails = base + self.d(u, y) + self.d(v, x) + self.over(su + lv - sv) + self.over(sv + lu - su);
        if crossed >= 0 && tails >= 0 {
            return false;
        }
        let (mut a, mut b) = (std::mem::take(&mut self.left), std::mem::take(&mut self.right));
        a.clear();
        b.clear();
        let (du, dv) = (self.depot(ru), self.depot(rv));
        if crossed < 0 {
            // u's head joins v's head backwards, and the tails join likewise.
            self.walk(self.next[du as usize], x, &mut a);
            let mut c = v;
            while c != dv {
                a.push(c);
                c = self.prev[c as usize];
            }
            let mut c = self.prev[du as usize];
            while c != u {
                b.push(c);
                c = self.prev[c as usize];
            }
            self.walk(y, dv, &mut b);
        } else {
            self.walk(self.next[du as usize], x, &mut a);
            self.walk(y, dv, &mut a);
            self.walk(self.next[dv as usize], if v_depot { self.next[dv as usize] } else { y }, &mut b);
            self.walk(x, du, &mut b);
        }
        self.link(ru, &a);
        self.link(rv, &b);
        self.moved(ru, rv, if crossed < 0 { crossed } else { tails });
        (self.left, self.right) = (a, b);
        true
    }

    fn walk(&self, mut c: u32, end: u32, out: &mut Vec<u32>) {
        while c != end {
            out.push(c);
            c = self.next[c as usize];
        }
    }

    /// The three cheapest places for `u` in route `r`, kept until the route changes.
    fn places(&mut self, u: u32, r: usize) -> Three {
        let slot = r * (self.n + 1) + u as usize;
        if self.three[slot].tested > self.changed[r] {
            return self.three[slot];
        }
        let mut t = Three { tested: self.moves + 1, cost: [i64::MAX / 4; 3], after: [0; 3] };
        let depot = self.depot(r);
        let mut c = depot;
        loop {
            let y = self.next[c as usize];
            let cost = self.d(c, u) + self.d(u, y) - self.d(c, y);
            if cost < t.cost[2] {
                let at = if cost < t.cost[0] { 0 } else if cost < t.cost[1] { 1 } else { 2 };
                for j in (at..2).rev() {
                    (t.cost[j + 1], t.after[j + 1]) = (t.cost[j], t.after[j]);
                }
                (t.cost[at], t.after[at]) = (cost, c);
            }
            c = y;
            if c == depot {
                break;
            }
        }
        self.three[slot] = t;
        t
    }

    /// Cheapest place for `u` in the route of `v` once `v` has left it.
    fn without(&self, t: &Three, u: u32, v: u32) -> (i64, u32) {
        let (a, b) = (self.prev[v as usize], self.next[v as usize]);
        let mut best = (self.d(a, u) + self.d(u, b) - self.d(a, b), a);
        for j in 0..3 {
            if t.cost[j] < i64::MAX / 4 && t.after[j] != v && t.after[j] != a {
                if t.cost[j] < best.0 {
                    best = (t.cost[j], t.after[j]);
                }
                break;
            }
        }
        best
    }

    fn swap_star(&mut self, ru: usize, rv: usize) -> bool {
        let (mut us, mut vs) = (std::mem::take(&mut self.left), std::mem::take(&mut self.right));
        us.clear();
        vs.clear();
        let (du, dv) = (self.depot(ru), self.depot(rv));
        self.walk(self.next[du as usize], du, &mut us);
        self.walk(self.next[dv as usize], dv, &mut vs);
        for &c in us.iter().chain(&vs) {
            let (a, b) = (self.prev[c as usize], self.next[c as usize]);
            self.leave[c as usize] = self.d(a, b) - self.d(a, c) - self.d(c, b);
        }
        let (lu, lv) = (self.load[ru], self.load[rv]);
        let now = self.over(lu) + self.over(lv);
        let to_v: Vec<Three> = us.iter().map(|&u| self.places(u, rv)).collect();
        let to_u: Vec<Three> = vs.iter().map(|&v| self.places(v, ru)).collect();
        // Cost, the customers that move (0 for none) and their new predecessors.
        let mut best = (0i64, 0u32, 0u32, 0u32, 0u32);
        for (&u, tu) in us.iter().zip(&to_v) {
            let qu = self.p.demand[u as usize];
            for (&v, tv) in vs.iter().zip(&to_u) {
                let give = qu - self.p.demand[v as usize];
                let fixed = self.over(lu - give) + self.over(lv + give) - now + self.leave[u as usize] + self.leave[v as usize];
                // Both insertions cost at least zero up to rounding, so most pairs end here.
                if fixed < best.0 {
                    let (cu, au) = self.without(tu, u, v);
                    let (cv, av) = self.without(tv, v, u);
                    if fixed + cu + cv < best.0 {
                        best = (fixed + cu + cv, u, v, au, av);
                    }
                }
            }
            let cost = self.over(lu - qu) + self.over(lv + qu) - now + self.leave[u as usize] + tu.cost[0];
            if cost < best.0 {
                best = (cost, u, 0, tu.after[0], 0);
            }
        }
        for (&v, tv) in vs.iter().zip(&to_u) {
            let qv = self.p.demand[v as usize];
            let cost = self.over(lu + qv) + self.over(lv - qv) - now + self.leave[v as usize] + tv.cost[0];
            if cost < best.0 {
                best = (cost, 0, v, 0, tv.after[0]);
            }
        }
        (self.left, self.right) = (us, vs);
        let (cost, u, v, au, av) = best;
        if cost >= 0 {
            return false;
        }
        // Neither new predecessor is one of the two movers, except the hole a mover leaves.
        if u != 0 {
            self.insert(u, au);
        }
        if v != 0 {
            self.insert(v, av);
        }
        self.moved(ru, rv, cost)
    }

    /// Runs to a local optimum.
    pub fn run(&mut self, rng: &mut Rng, stop: &impl Fn() -> bool) {
        let mut order = std::mem::take(&mut self.order);
        let mut routes = std::mem::take(&mut self.order_routes);
        rng.shuffle(&mut order);
        rng.shuffle(&mut routes);
        let near = self.near;
        let mut round = 0;
        loop {
            let start = self.moves;
            for &u in &order {
                let last = std::mem::replace(&mut self.tested[u as usize], self.moves + 1);
                for &v in &near[u as usize] {
                    let (ru, rv) = (self.route[u as usize] as usize, self.route[v as usize] as usize);
                    if round > 0 && self.changed[ru].max(self.changed[rv]) < last {
                        continue;
                    }
                    if self.pair(u, v) {
                        continue;
                    }
                    let before = self.prev[v as usize];
                    if self.is_depot(before) {
                        self.pair(u, before);
                    }
                }
                if round > 0 {
                    if let Some(&r) = routes.iter().find(|&&r| self.size[r as usize] == 0) {
                        self.pair(u, self.depot(r as usize));
                    }
                }
            }
            if stop() {
                break;
            }
            for (i, &a) in routes.iter().enumerate() {
                let last = std::mem::replace(&mut self.swapped[a as usize], self.moves + 1);
                for &b in &routes[..i] {
                    let (a, b) = (a as usize, b as usize);
                    if self.size[a] > 0
                        && self.size[b] > 0
                        && self.changed[a].max(self.changed[b]) >= last
                        && self.sector[a].meets(self.sector[b])
                    {
                        self.swap_star(a, b);
                    }
                }
            }
            round += 1;
            if self.moves == start && round > 1 || stop() {
                break;
            }
        }
        self.order = order;
        self.order_routes = routes;
    }
}
