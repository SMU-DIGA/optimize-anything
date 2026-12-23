//! Primal simplex iterations with Devex pricing, for the few steps that remain once shifts and
//! perturbation of the costs are gone.
use super::*;

impl Simplex {
    /// Phase two from a primal feasible basis with true costs. `None` means feasibility was lost.
    pub(super) fn primal(&mut self, clock: &Clock, end: usize) -> Option<Status> {
        if !(0..self.n + self.m).any(|j| self.improves(j)) {
            return Some(Status::Optimal);
        }
        let mut space = std::mem::take(&mut self.space);
        let status = self.primal_steps(&mut space, clock, end);
        self.space = space;
        status
    }

    #[inline]
    fn improves(&self, j: usize) -> bool {
        let d = self.d[j];
        d.abs() > DUAL && self.side[j] != 0 && if d < 0.0 { self.x[j] < self.hi[j] } else { self.x[j] > self.lo[j] }
    }

    /// Exact values again. False if the basis is not primal feasible.
    fn renew(&mut self) -> bool {
        self.refactor();
        self.compute_dual();
        self.settle();
        (0..self.m).all(|r| self.violation(r).abs() <= 10.0 * self.slack[r])
    }

    fn primal_steps(&mut self, s: &mut dual::Space, clock: &Clock, end: usize) -> Option<Status> {
        let total = self.n + self.m;
        let mut alpha = vec![0.0; self.n];
        let mut weight = vec![1.0f64; total];
        let mut trouble = 0;
        let mut stalled = 0;
        let mut exact = true;
        loop {
            if self.factor.stale() && !self.renew() {
                return None;
            }
            if self.iterations >= end || clock.over() {
                return Some(Status::Limit);
            }
            let mut enter = (NONE, 0.0);
            for j in 0..total {
                if !self.improves(j) {
                    continue;
                }
                // Random choices leave a degenerate cycle.
                let score = self.d[j] * self.d[j] / weight[j] * if stalled > 200 { 0.2 + self.rng.unit() } else { 1.0 };
                if score > enter.1 {
                    enter = (j, score);
                }
            }
            let q = enter.0;
            if q == NONE {
                if exact {
                    return Some(Status::Optimal);
                }
                if !self.renew() {
                    return None;
                }
                exact = true;
                continue;
            }
            exact = false;
            let up = if self.d[q] < 0.0 { 1.0 } else { -1.0 };
            s.column.clear();
            self.column(q, 1.0, &mut s.column);
            self.factor.ftran_entering(&mut s.column);
            // The basic variable at i moves by -up * column[i] per unit step.
            let room = |lp: &Self, i: usize, c: f64, slack: f64| {
                let c = up * c;
                if c > PIVOT {
                    ((lp.bx[i] - lp.bl[i]).max(0.0) + slack) / c
                } else if c < -PIVOT {
                    ((lp.bu[i] - lp.bx[i]).max(0.0) + slack) / -c
                } else {
                    INF
                }
            };
            let bound = s.column.iter().fold(INF, |t, (i, c)| t.min(room(self, i, c, 1e-9)));
            let (mut r, mut top) = (NONE, 0.0);
            if bound < INF {
                for (i, c) in s.column.iter() {
                    if c.abs() > top && room(self, i, c, 0.0) <= bound {
                        (r, top) = (i, c.abs());
                    }
                }
            }
            let own = if up > 0.0 { self.hi[q] - self.x[q] } else { self.x[q] - self.lo[q] };
            let step = if r == NONE { INF } else { room(self, r, s.column.v[r], 0.0) };
            stalled = if step.min(own) > 1e-12 { 0 } else { stalled + 1 };
            if own <= step {
                if own == INF {
                    return Some(Status::Unbounded);
                }
                for (i, c) in s.column.iter() {
                    self.bx[i] -= up * own * c;
                }
                self.x[q] = if up > 0.0 { self.hi[q] } else { self.lo[q] };
                self.turn(q);
                self.iterations += 1;
                continue;
            }
            s.rho.clear();
            s.rho.add(r, 1.0);
            self.factor.btran_leaving(&mut s.rho);
            self.tableau_row(&s.rho, &mut alpha, &mut s.row);
            let a = s.column.v[r];
            let b = s.row.iter().find(|e| e.0 as usize == q).map_or(0.0, |e| e.1);
            if (a - b).abs() > 1e-6 * (1.0 + a.abs()) {
                trouble += 1;
                if trouble > 50 {
                    return Some(Status::Limit);
                }
                if self.factor.updates() > 0 {
                    if !self.renew() {
                        return None;
                    }
                    continue;
                }
            }
            // Steepest edge weights stay exact for the dual method.
            s.tau.copy(&s.rho);
            self.factor.ftran_at(&mut s.tau, &s.column.list);
            let norm = s.rho.iter().map(|e| e.1 * e.1).sum::<f64>();
            for (i, c) in s.column.iter() {
                self.bx[i] -= up * step * c;
                let k = c / a;
                self.weight[i] = (self.weight[i] + k * (k * norm - 2.0 * s.tau.v[i])).max(1e-4);
            }
            self.weight[r] = (norm / (a * a)).max(1e-4);
            let out = self.head[r];
            self.x[out] = if up * a > 0.0 { self.bl[r] } else { self.bu[r] };
            self.bx[r] = self.x[q] + up * step;
            let theta = self.d[q] / a;
            let w = weight[q].max(1.0);
            for &(j, t) in &s.row {
                let j = j as usize;
                self.d[j] -= theta * t;
                weight[j] = weight[j].max((t / a) * (t / a) * w);
            }
            self.d[q] = 0.0;
            self.d[out] = -theta;
            weight[out] = (w / (a * a)).max(1.0);
            if weight[out] > 1e7 || w > 1e7 {
                weight.fill(1.0);
            }
            self.pivot(r, q, a);
        }
    }
}
