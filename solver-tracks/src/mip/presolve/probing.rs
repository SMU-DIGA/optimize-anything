//! Probing on binary columns and merging of clique rows, as steps of the presolve.
//!
//! Probing (Savelsbergh 1994) sets a binary column to each value and propagates bounds.
//! A dead end fixes the column, and a column that is fixed on both sides is a linear
//! function of the binary one. Conflicts between two binary values extend rows of the
//! form "at most one of these", which then make others redundant (Achterberg et al. 2020).
//!
//! Parts follow HiGHS 1.10.0 (`HighsImplications.cpp`, `HighsCliqueTable.cpp`,
//! `HPresolve.cpp`), Copyright (c) 2024 HiGHS, MIT License; see THIRD_PARTY.md
use super::*;

/// Violation at which a trial value is given up. Smaller than that of the model, for the same reason as `WHOLE`.
const DEAD: f64 = 1e-7;

/// A value of a binary column: `2 j + v`.
type Literal = u32;

fn literal(j: usize, one: bool) -> Literal {
    2 * j as u32 + u32::from(one)
}

/// Pairs of literals that exclude each other, by literal.
pub(super) struct Conflicts {
    pub(super) near: Vec<Vec<Literal>>,
    count: usize,
}

/// Bounds and activities under a trial value, with what is needed to take it back.
struct Trial {
    lo: Vec<f64>,
    hi: Vec<f64>,
    least: Vec<Sum>,
    most: Vec<Sum>,
    noise: Vec<f64>,
    /// Largest change of the activity by one column. Rows with more room imply nothing.
    reach: Vec<f64>,
    /// Column, side, old bound, and the row that changed it.
    bounds: Vec<(u32, bool, f64, u32)>,
    sums: Vec<(u32, Sum, Sum, f64)>,
    saved: Vec<bool>,
    queue: Vec<u32>,
    waits: Vec<bool>,
    ticks: usize,
}

impl Trial {
    fn new(w: &mut Work) -> Self {
        for i in 0..w.rows.len() {
            w.clean_row(i);
            w.noise[i] = INF;
            w.refresh(i);
        }
        for j in 0..w.cols.len() {
            w.clean_col(j);
        }
        Self {
            lo: w.lo.clone(),
            hi: w.hi.clone(),
            least: w.least.clone(),
            most: w.most.clone(),
            noise: w.noise.clone(),
            reach: vec![INF; w.rows.len()],
            bounds: Vec::new(),
            sums: Vec::new(),
            saved: vec![false; w.rows.len()],
            queue: Vec::new(),
            waits: vec![false; w.rows.len()],
            ticks: 0,
        }
    }

    /// False if the bounds cross.
    fn set(&mut self, w: &Work, j: usize, up: bool, v: f64, row: u32) -> bool {
        let (old, other) = if up { (self.hi[j], self.lo[j]) } else { (self.lo[j], self.hi[j]) };
        let mut v = v;
        if if up { v < other } else { v > other } {
            if (v - other).abs() > DEAD * size(other) {
                return false;
            }
            v = other;
        }
        self.bounds.push((j as u32, up, old, row));
        self.ticks += w.cols[j].len();
        for &(i, a) in &w.cols[j] {
            let k = i as usize;
            if !self.saved[k] {
                self.saved[k] = true;
                self.sums.push((i, self.least[k], self.most[k], self.noise[k]));
            }
            let sum = if (a > 0.0) == up { &mut self.most[k] } else { &mut self.least[k] };
            sum.sub(a * old);
            sum.add(a * v);
            self.noise[k] += a.abs() * (v.abs() + if old.is_finite() { old.abs() } else { 0.0 });
            if !self.waits[k] {
                self.waits[k] = true;
                self.queue.push(i);
            }
        }
        if up {
            self.hi[j] = v;
        } else {
            self.lo[j] = v;
        }
        true
    }

    /// Sums the activities again when rounding may show. With coefficients of 1e8 a sum that should be zero
    /// is soon further away from it than the tolerance, and a good value would be given up.
    fn refresh(&mut self, w: &Work, i: usize) {
        if self.noise[i] < NOISE {
            return;
        }
        let (mut least, mut most) = (Sum::default(), Sum::default());
        for &(j, a) in &w.rows[i] {
            let (p, q) = span(a, self.lo[j as usize], self.hi[j as usize]);
            least.add(p);
            most.add(q);
        }
        (self.least[i], self.most[i], self.noise[i]) = (least, most, 0.0);
        self.ticks += w.rows[i].len();
    }

    /// Bounds that follow from the changed rows. False if there is no point left.
    fn propagate(&mut self, w: &Work, limit: usize) -> bool {
        let end = self.ticks + limit;
        let mut next = 0;
        while next < self.queue.len() {
            let i = self.queue[next] as usize;
            next += 1;
            self.waits[i] = false;
            self.refresh(w, i);
            let (lo, hi) = (w.row_lo[i], w.row_hi[i]);
            let (least, most) = (self.least[i].value().unwrap_or(-INF), self.most[i].value().unwrap_or(INF));
            if least > hi + DEAD * size(hi) || most < lo - DEAD * size(lo) {
                return false;
            }
            let room = |sum: Sum, by: f64| sum.infinite > 1 || sum.infinite == 0 && by > self.reach[i];
            if self.ticks > end || room(self.least[i], hi - least) && room(self.most[i], most - lo) {
                continue;
            }
            self.ticks += w.rows[i].len();
            for &(j, a) in &w.rows[i] {
                let j = j as usize;
                if self.lo[j] == self.hi[j] {
                    continue;
                }
                // The row may have moved its own columns.
                self.refresh(w, i);
                let (p, q) = span(a, self.lo[j], self.hi[j]);
                let above = self.least[i].without(p).map_or(INF, |v| hi - v) / a;
                let below = self.most[i].without(q).map_or(-INF, |v| lo - v) / a;
                let (mut low, mut high) = if a > 0.0 { (below, above) } else { (above, below) };
                let step = if w.whole[j] {
                    (low, high) = ((low - WHOLE).ceil(), (high + WHOLE).floor());
                    0.5
                } else {
                    1e-3 * (self.hi[j] - self.lo[j]).clamp(1e-3, 1e6)
                };
                if low.abs() < 1e8 && low > self.lo[j] + step && !self.set(w, j, false, low, i as u32) {
                    return false;
                }
                if high.abs() < 1e8 && high < self.hi[j] - step && !self.set(w, j, true, high, i as u32) {
                    return false;
                }
            }
        }
        true
    }

    fn clear(&mut self) {
        for i in self.queue.drain(..) {
            self.waits[i as usize] = false;
        }
        for s in self.sums.drain(..) {
            self.saved[s.0 as usize] = false;
        }
        self.bounds.clear();
    }

    fn undo(&mut self) {
        for &(j, up, old, _) in self.bounds.iter().rev() {
            if up {
                self.hi[j as usize] = old;
            } else {
                self.lo[j as usize] = old;
            }
        }
        for &(i, least, most, noise) in &self.sums {
            let i = i as usize;
            (self.least[i], self.most[i], self.noise[i]) = (least, most, noise);
        }
        self.clear();
    }
}

/// "At most one of these literals", from a row or implied by one.
struct Clique {
    members: Vec<Literal>,
    row: u32,
    /// The row says nothing else.
    exact: bool,
    /// One of them must hold.
    equal: bool,
}

impl Work {
    fn binary(&self, j: usize) -> bool {
        self.whole[j] && self.lo[j] == 0.0 && self.hi[j] == 1.0 && self.col_on[j]
    }

    /// Cliques in both sides of a row.
    fn cliques_of(&self, i: usize, out: &mut Vec<Clique>) {
        let row = &self.rows[i];
        if row.len() < 2 {
            return;
        }
        let mut sums = [0.0; 2];
        for &(j, a) in row {
            let (p, q) = self.span(j as usize, a);
            (sums[0], sums[1]) = (sums[0] + p, sums[1] - q);
        }
        for (up, room) in [(true, self.row_hi[i] - sums[0]), (false, -self.row_lo[i] - sums[1])] {
            if !room.is_finite() || room < 0.0 {
                continue;
            }
            // Two literals that use more than half of the room each exclude each other.
            let mut members = Vec::new();
            let (mut lightest, mut heaviest, mut rest) = (INF, 0.0f64, 0);
            for &(j, a) in row {
                let j = j as usize;
                if self.lo[j] == self.hi[j] {
                    continue;
                }
                if self.binary(j) && a.abs() > 0.5 * room + 1e-6 * size(room) {
                    members.push(literal(j, (a > 0.0) == up));
                    (lightest, heaviest) = (lightest.min(a.abs()), heaviest.max(a.abs()));
                } else {
                    rest += 1;
                }
            }
            if members.len() < 2 {
                continue;
            }
            let other = if up { self.row_lo[i] } else { self.row_hi[i] };
            let alike = rest == 0 && heaviest - lightest <= 1e-9 * heaviest && (room / heaviest - 1.0).abs() < 1e-9;
            // Without any literal the activity is at its end, so the other side asks for one.
            let end = if up { sums[0] } else { -sums[1] };
            let equal = alike && other.is_finite() && (other - end).abs() > 1e-6 * heaviest;
            out.push(Clique { members, row: i as u32, exact: alike && other.is_infinite(), equal });
        }
    }

    /// Tries both values of binary columns. Returns the conflicts and whether it stopped to look at a new model.
    pub(super) fn probe(&mut self) -> Result<(Conflicts, bool), String> {
        let n = self.cols.len();
        let mut trial = Trial::new(self);
        let mut found = Conflicts { near: vec![Vec::new(); 2 * n], count: 0 };
        let mut cliques = Vec::new();
        for i in 0..self.rows.len() {
            self.cliques_of(i, &mut cliques);
        }
        let mut packed = vec![false; self.rows.len()];
        // Columns in many cliques imply most.
        let mut score = vec![0usize; n];
        for c in &cliques {
            packed[c.row as usize] = true;
            for l in &c.members {
                score[*l as usize / 2] += c.members.len();
            }
        }
        drop(cliques);
        let mut order: Vec<u32> = (0..n as u32).filter(|&j| self.binary(j as usize)).collect();
        order.sort_by_key(|&j| {
            let j = j as usize;
            (self.tried[j], std::cmp::Reverse(score[j].min(5000) + 10 * self.col_len[j] as usize), j)
        });
        let entries: usize = self.row_len.iter().map(|&k| k as usize).sum();
        let mut budget = 40 * entries + 40_000_000;
        let clock = self.clock.slice(0.3);
        // Bounds of continuous columns that follow from rows are only known to the trials.
        trial.queue = (0..self.rows.len() as u32).filter(|&i| self.row_on[i as usize]).collect();
        for &i in &trial.queue {
            trial.waits[i as usize] = true;
        }
        if !trial.propagate(self, 3 * entries) {
            return Err("Infeasible by propagation".into());
        }
        trial.clear();
        for (i, row) in self.rows.iter().enumerate() {
            trial.reach[i] = row.iter().map(|&(j, a)| a.abs() * (trial.hi[j as usize] - trial.lo[j as usize])).fold(0.0, f64::max);
        }
        let each = (2 * entries).max(300_000);
        // Many decisions change the model, so the rest is better tried on the new one.
        let enough = 1000.max((self.rows.len() + n) / 20);
        let mut fails = 0;
        let mut gone = vec![false; n];
        let mut equations: Vec<(u32, u32, f64, f64)> = Vec::new();
        let mut own = vec![false; self.rows.len()];
        let mut first: Vec<(u32, f64, f64)> = Vec::new();
        let mut slot = vec![u32::MAX; n];
        let (mut fixed, mut early) = (0, false);
        for (count, &x) in order.iter().enumerate() {
            let x = x as usize;
            if trial.ticks > budget || fails > 2000 || count % 16 == 0 && clock.over() {
                break;
            }
            if fixed + equations.len() > enough {
                early = true;
                break;
            }
            let before = fixed + equations.len() + found.count;
            self.tried[x] += 1;
            if gone[x] || trial.lo[x] == trial.hi[x] {
                continue;
            }
            for e in &self.cols[x] {
                own[e.0 as usize] = packed[e.0 as usize];
            }
            let mut dead = None;
            for one in [false, true] {
                let v = f64::from(u8::from(one));
                let good = trial.set(self, x, !one, v, u32::MAX) && trial.propagate(self, each);
                if !good {
                    trial.undo();
                    dead = Some(one);
                    break;
                }
                for k in 1..trial.bounds.len() {
                    let (j, _, _, row) = trial.bounds[k];
                    let j = j as usize;
                    if found.count < 2 * entries + 1_000_000 && self.binary(j) && !gone[j] && !own[row as usize] {
                        // x = v forces this value, so it excludes the other one.
                        let (a, b) = (literal(x, one), literal(j, trial.lo[j] == 0.0));
                        found.near[a as usize].push(b);
                        found.near[b as usize].push(a);
                        found.count += 2;
                    }
                    if !one {
                        if slot[j] == u32::MAX {
                            slot[j] = first.len() as u32;
                            first.push((j as u32, trial.lo[j], trial.hi[j]));
                        }
                    } else if slot[j] != u32::MAX && !gone[j] {
                        let (_, lo, hi) = first[slot[j] as usize];
                        slot[j] = u32::MAX;
                        let (p, q) = (trial.lo[j], trial.hi[j]);
                        if hi - lo <= 1e-9 && q - p <= 1e-9 {
                            gone[j] = true;
                            equations.push((j as u32, x as u32, lo, p));
                            budget += 100_000;
                        } else if self.whole[j] {
                            // The union of both sides holds in any case.
                            self.split = x as u32;
                            self.set_bound(j, false, lo.min(p))?;
                            self.set_bound(j, true, hi.max(q))?;
                            self.split = u32::MAX;
                        }
                    }
                }
                trial.undo();
            }
            for (j, ..) in first.drain(..) {
                slot[j as usize] = u32::MAX;
            }
            for e in &self.cols[x] {
                own[e.0 as usize] = false;
            }
            if let Some(one) = dead {
                // The other value is the only one, for good.
                let v = f64::from(u8::from(!one));
                if !trial.set(self, x, one, v, u32::MAX) || !trial.propagate(self, each) {
                    return Err("Infeasible by probing".into());
                }
                for &(j, up, ..) in &trial.bounds {
                    if self.whole[j as usize] {
                        let v = if up { trial.hi[j as usize] } else { trial.lo[j as usize] };
                        self.steps.push(Step::Bound { j, up, v, split: u32::MAX });
                    }
                    fixed += usize::from(trial.lo[j as usize] == trial.hi[j as usize]);
                }
                trial.clear();
                budget += 100_000;
            }
            fails = if fixed + equations.len() + found.count > before { 0 } else { fails + 1 };
        }
        for j in 0..n {
            if self.col_on[j] && (self.whole[j] || trial.lo[j] == trial.hi[j]) {
                self.set_bound(j, false, trial.lo[j])?;
                self.set_bound(j, true, trial.hi[j])?;
            }
        }
        for _ in 0..fixed {
            self.count("probing_fixed");
        }
        for (y, x, at_zero, at_one) in equations {
            let step = plus(at_one, -at_zero);
            let y = y as usize;
            self.count("probing_equations");
            if step == 0.0 {
                self.set_bound(y, false, at_zero)?;
                self.set_bound(y, true, at_zero)?;
            } else {
                self.equate(y, x as usize, step, at_zero)?;
            }
        }
        Ok((found, early))
    }

    /// Uses `y = step x + base` to eliminate a column, by a row that is only there for a moment.
    fn equate(&mut self, y: usize, x: usize, step: f64, base: f64) -> Done {
        if !self.col_on[y] || !self.col_on[x] {
            return Ok(());
        }
        let i = self.rows.len();
        self.rows.push(vec![(y as u32, 1.0), (x as u32, -step)]);
        self.row_lo.push(base);
        self.row_hi.push(base);
        self.row_on.push(true);
        self.row_len.push(2);
        self.least.push(Sum::default());
        self.most.push(Sum::default());
        self.noise.push(INF);
        self.row_waits.push(false);
        if self.mark.len() <= i {
            self.mark.push(0.0);
        }
        for (j, a) in [(y, 1.0), (x, -step)] {
            self.clean_col(j);
            self.cols[j].push((i as u32, a));
            self.col_len[j] += 1;
        }
        self.doubleton(i)?;
        if self.row_on[i] {
            self.remove_row(i);
        }
        Ok(())
    }

    /// Extends clique rows by literals that exclude all their members and drops rows that others contain.
    pub(super) fn merge_cliques(&mut self, conflicts: &Conflicts) -> Done {
        let n = self.cols.len();
        let mut cliques = Vec::new();
        for i in 0..self.rows.len() {
            if self.row_on[i] {
                self.clean_row(i);
                self.cliques_of(i, &mut cliques);
            }
        }
        let mut of: Vec<Vec<u32>> = vec![Vec::new(); 2 * n];
        for (c, clique) in cliques.iter().enumerate() {
            for &l in &clique.members {
                of[l as usize].push(c as u32);
            }
        }
        let mut stamp = vec![0u32; 2 * n];
        let mut hits = vec![0u32; cliques.len()];
        let mut dead = vec![false; cliques.len()];
        let mut now = 0;
        let mut ticks = 0;
        let entries: usize = self.row_len.iter().map(|&k| k as usize).sum();
        let budget = 30 * entries + 30_000_000;
        let mut room = entries / 2 + 1000;
        let clock = self.clock.slice(0.3);
        for c in 0..cliques.len() {
            if dead[c] || !cliques[c].exact && !cliques[c].equal {
                continue;
            }
            if ticks > budget || c % 64 == 0 && clock.over() {
                break;
            }
            // If a member was fixed as true on the way, none of the others has to hold.
            let holds = |l: Literal| {
                let j = l as usize / 2;
                self.lo[j] == self.hi[j] && (self.lo[j] == 1.0) == (l % 2 == 1)
            };
            if cliques[c].members.iter().any(|&l| holds(l)) {
                continue;
            }
            // Columns that were fixed on the way are no longer members of anything.
            let members: Vec<Literal> = cliques[c].members.iter().copied().filter(|&l| self.binary(l as usize / 2)).collect();
            if members.len() < 2 || members.len() < cliques[c].members.len() && cliques[c].exact {
                continue;
            }
            let start = members.iter().copied().min_by_key(|&l| of[l as usize].len() + conflicts.near[l as usize].len()).unwrap_or(0);
            // Literals that exclude `start`, then those of them that exclude every other member.
            let mut wanted: Vec<Literal> = Vec::new();
            now += 1;
            for &l in &members {
                stamp[l as usize] = now;
            }
            let near = |l: Literal| {
                let packed = of[l as usize].iter().filter(|&&k| !dead[k as usize]).flat_map(|&k| cliques[k as usize].members.iter());
                packed.chain(conflicts.near[l as usize].iter()).copied()
            };
            for l in near(start) {
                ticks += 1;
                if stamp[l as usize] != now && self.binary(l as usize / 2) {
                    stamp[l as usize] = now;
                    wanted.push(l);
                }
            }
            for &l in members.iter().filter(|&&l| l != start) {
                if wanted.is_empty() || ticks > budget {
                    break;
                }
                now += 1;
                for k in near(l) {
                    ticks += 1;
                    stamp[k as usize] = now;
                }
                wanted.retain(|&k| stamp[k as usize] == now);
            }
            if ticks > budget {
                break;
            }
            if cliques[c].equal {
                for l in wanted {
                    // One of the members holds, so this literal does not.
                    self.exclude(l)?;
                }
                continue;
            }
            let mut extra: Vec<Literal> = Vec::new();
            while let Some(l) = wanted.pop() {
                extra.push(l);
                now += 1;
                for k in near(l) {
                    ticks += 1;
                    stamp[k as usize] = now;
                }
                wanted.retain(|&k| stamp[k as usize] == now);
            }
            // How much of each other clique lies in the extended one.
            let all: Vec<Literal> = members.iter().chain(&extra).copied().collect();
            let mut met: Vec<u32> = Vec::new();
            for &l in &all {
                ticks += of[l as usize].len();
                for &k in &of[l as usize] {
                    if hits[k as usize] == 0 {
                        met.push(k);
                    }
                    hits[k as usize] += 1;
                }
            }
            now += 1;
            for &l in &all {
                stamp[l as usize] = now;
            }
            let (mut inside, mut covered) = (Vec::new(), false);
            let mut out: Vec<Literal> = Vec::new();
            for k in met {
                let k = k as usize;
                let hit = std::mem::take(&mut hits[k]) as usize;
                if k == c || dead[k] || !self.row_on[cliques[k].row as usize] {
                    continue;
                }
                if hit == cliques[k].members.len() {
                    if cliques[k].exact {
                        inside.push(k);
                    } else if cliques[k].equal {
                        // Its members already use up the clique.
                        now += 1;
                        for &l in &cliques[k].members {
                            stamp[l as usize] = now;
                        }
                        out.extend(all.iter().filter(|&&l| stamp[l as usize] != now));
                        covered = true;
                    }
                } else if hit == all.len() && (cliques[k].exact || cliques[k].equal) {
                    covered = true;
                }
            }
            for l in out {
                self.exclude(l)?;
            }
            let i = cliques[c].row as usize;
            if covered {
                dead[c] = true;
                self.remove_row(i);
                self.count("clique_rows");
                continue;
            }
            // The extension has to pay with rows that go away, or be small.
            let saved: usize = inside.iter().map(|&k| cliques[k].members.len()).sum();
            if extra.len() > room || extra.len() > saved + members.len() / 4 + 1 {
                extra.clear();
                now += 1;
                for &l in &members {
                    stamp[l as usize] = now;
                }
                inside.retain(|&k| cliques[k].members.iter().all(|&l| stamp[l as usize] == now));
            }
            for &k in &inside {
                dead[k] = true;
                self.remove_row(cliques[k].row as usize);
                self.count("clique_rows");
            }
            if extra.is_empty() {
                continue;
            }
            room -= extra.len();
            self.extend_row(i, &extra);
            for &l in &extra {
                of[l as usize].push(c as u32);
            }
            cliques[c].members.extend(extra);
        }
        Ok(())
    }

    fn exclude(&mut self, l: Literal) -> Done {
        let j = l as usize / 2;
        self.count("clique_fixed");
        if l % 2 == 1 {
            self.set_bound(j, true, 0.0)
        } else {
            self.set_bound(j, false, 1.0)
        }
    }

    /// Adds literals to a one-sided clique row.
    fn extend_row(&mut self, i: usize, extra: &[Literal]) {
        let weight = self.rows[i].iter().find(|e| self.lo[e.0 as usize] < self.hi[e.0 as usize]).map_or(1.0, |e| e.1.abs());
        let up = self.row_hi[i] < INF;
        let side = if up { weight } else { -weight };
        let mut shift = 0.0;
        for &l in extra {
            let j = l as usize / 2;
            // The complement of x adds its weight to the side.
            let a = if l % 2 == 1 { side } else { -side };
            if l % 2 == 0 {
                shift -= side;
            }
            self.rows[i].push((j as u32, a));
            self.row_len[i] += 1;
            self.clean_col(j);
            self.cols[j].push((i as u32, a));
            self.col_len[j] += 1;
            self.touch_col(j);
            self.count("clique_entries");
        }
        self.shift_sides(i, shift);
        self.noise[i] = INF;
        self.touch_row(i);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::util::Rng;

    /// A flow is the sum of products of large numbers and decisions, as in `lrn` from MIPLIB. Without any decision
    /// everything is zero, which has to stay possible although large numbers came and went in the sums.
    #[test]
    fn large_numbers_leave_no_trace() {
        for seed in 0..300 {
            let rng = &mut Rng::new(seed);
            let n = 3 + rng.below(8);
            let mut m = Model::default();
            for j in 0..2 * n {
                m.columns.push(format!("x{j}"));
                m.cost.push(1.0);
                m.integer.push(j < n);
                m.lower.push(0.0);
                m.upper.push(if j < n { 1.0 } else { INF });
            }
            let large: Vec<f64> = (0..n).map(|_| 1.5e8 * rng.unit()).collect();
            m.rows.push((0..n).map(|j| (j, -large[j])).chain((n..2 * n).map(|j| (j, 1.0))).collect());
            (m.row_lower, m.row_upper) = (vec![0.0], vec![0.0]);
            for j in 0..n {
                m.rows.push(vec![(j, -0.7 * large[j]), (n + j, 1.0)]);
                m.row_lower.push(-INF);
                m.row_upper.push(0.0);
            }
            let w = &mut Work::new(&m, Clock::new(60.0));
            let mut trial = Trial::new(w);
            trial.queue = (0..w.rows.len() as u32).collect();
            trial.waits.fill(true);
            assert!(trial.propagate(w, usize::MAX / 2), "seed {seed}");
            trial.clear();
            let mut order: Vec<usize> = (0..n).collect();
            for _ in 0..3 {
                rng.shuffle(&mut order);
                for &j in &order {
                    assert!(trial.set(w, j, true, 0.0, u32::MAX) && trial.propagate(w, usize::MAX / 2), "seed {seed}");
                }
                assert!(trial.hi.iter().all(|&v| v.abs() < 1e-6), "seed {seed}");
                trial.undo();
            }
        }
    }

    /// Two rows ask for exactly one of their members. The first one fixes `r`, which is all that the second one needs.
    #[test]
    fn a_row_that_has_its_true_member_asks_for_no_other() {
        let names = ["p", "q", "r", "s", "t", "l"];
        let n = names.len();
        let [p, q, r, s, t, l] = [0, 1, 2, 3, 4, 5];
        let mut m = Model { columns: names.map(String::from).to_vec(), cost: vec![1.0; n], integer: vec![true; n], lower: vec![0.0; n], upper: vec![1.0; n], ..Model::default() };
        // p + q = 1, then s + t + (1 - r) = 1, then the pairs that exclude each other.
        for (row, lo, hi) in [(vec![(p, 1.0), (q, 1.0)], 1.0, 1.0), (vec![(s, 1.0), (t, 1.0), (r, -1.0)], 0.0, 0.0)] {
            m.rows.push(row);
            m.row_lower.push(lo);
            m.row_upper.push(hi);
        }
        for (a, b) in [(p, r), (q, r), (s, l), (t, l)] {
            m.rows.push(vec![(a, 1.0), (b, 1.0)]);
            m.row_lower.push(-INF);
            m.row_upper.push(1.0);
        }
        let w = &mut Work::new(&m, Clock::new(60.0));
        w.merge_cliques(&Conflicts { near: vec![Vec::new(); 2 * n], count: 0 }).unwrap();
        assert_eq!((w.lo[r], w.hi[r]), (0.0, 0.0));
        assert_eq!((w.lo[l], w.hi[l]), (0.0, 1.0));
    }
}
