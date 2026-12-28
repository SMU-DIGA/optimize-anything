//! Claims that rest on each other, proved on demand.
//!
//! A presolve reaches its last rows through many steps. To prove one of them, bounds are propagated from its
//! negation through the rows of the model and through all earlier claims, proved or not. A conflict names the few
//! rows that it needs. The claims among them are proved first, in the same way, and then a small program with only
//! these rows finds the prices (`lemmas::Prover`). A claim that fails is taken out, and what used it tries without it.
use super::lemmas::{Claim, Prover};
use super::*;

/// Rows that one propagation may look at, and the entries in them.
const VISITS: usize = 10_000;
const ENTRIES: usize = 200_000;
/// Attempts for one claim, each without the claims that failed before.
const ATTEMPTS: usize = 6;
const DEEPEST: usize = 150;
/// Columns that a claim without a conflict is split on.
const PROBES: usize = 4;

#[derive(Clone, Copy, PartialEq)]
enum State {
    Open,
    /// Being proved right now.
    Busy,
    Proved,
    Failed,
}

struct Line {
    entries: Vec<(u32, f64)>,
    lo: f64,
    hi: f64,
    exact: Option<usize>,
    claim: usize,
}

/// A bound that changed: column, side, the value before, the change of the same bound before, the row behind it.
struct Change {
    j: u32,
    high: bool,
    old: f64,
    before: usize,
    line: usize,
}

const NONE: usize = usize::MAX;

pub struct Library<'c> {
    claims: &'c [Claim],
    state: Vec<State>,
    /// Exact rows of the proved claims.
    pub rows: Vec<Option<usize>>,
    lines: Vec<Line>,
    of: Vec<Vec<u32>>,
    /// First line of the claims. The one of claim `k` is `first + k`.
    first: usize,
    bounds: [Vec<f64>; 2],
    trail: Vec<Change>,
    latest: [Vec<usize>; 2],
    queue: std::collections::VecDeque<u32>,
    waits: Vec<bool>,
    pub tried: usize,
    pub proved: usize,
}

impl<'c> Library<'c> {
    pub(super) fn new(e: &Exact, claims: &'c [Claim], origin: &[usize]) -> Self {
        let n = e.cost.len();
        let bounds = [false, true].map(|high| (0..n).map(|j| e.end(j, high) / e.fine[j]).collect::<Vec<_>>());
        let mut lines: Vec<Line> = origin.iter().map(|&i| {
            let (entries, lo, hi) = e.floating(i);
            Line { entries: entries.into_iter().map(|(j, a)| (j as u32, a)).collect(), lo, hi, exact: Some(i), claim: 0 }
        }).collect();
        let first = lines.len();
        // Nothing is gained by a claim that a row of the model repeats.
        let key = |entries: &mut dyn Iterator<Item = (u32, f64)>| -> (Vec<(u32, i64)>, f64) {
            let mut list: Vec<(u32, f64)> = entries.collect();
            list.sort_unstable_by_key(|e| e.0);
            let top = list.iter().fold(0.0f64, |t, e| t.max(e.1.abs())).max(1e-300);
            (list.into_iter().map(|(j, a)| (j, (a / top * 1e8).round() as i64)).collect(), top)
        };
        let mut known: HashMap<Vec<(u32, i64)>, f64> = HashMap::new();
        for l in &lines {
            for (sign, side) in [(1.0, l.lo), (-1.0, -l.hi)] {
                if side > -INF {
                    let (key, top) = key(&mut l.entries.iter().map(|e| (e.0, sign * e.1)));
                    let old = known.entry(key).or_insert(-INF);
                    *old = old.max(side / top);
                }
            }
        }
        let mut state = Vec::with_capacity(claims.len());
        for (k, c) in claims.iter().enumerate() {
            let (key, top) = key(&mut c.row.iter().map(|&(j, a)| (j as u32, a)));
            let least: f64 = c.row.iter().map(|&(j, a)| a * bounds[usize::from(a < 0.0)][j]).sum();
            let right = c.right / top;
            let old = known.get(&key).copied().unwrap_or(-INF).max(least / top);
            let useful = right > old + 1e-9 * right.abs().max(1.0);
            if useful {
                known.insert(key, right);
            }
            state.push(if useful { State::Open } else { State::Failed });
            lines.push(Line { entries: c.row.iter().map(|&(j, a)| (j as u32, a)).collect(), lo: c.right, hi: INF, exact: None, claim: k });
        }
        let mut of = vec![Vec::new(); n];
        for (i, l) in lines.iter().enumerate() {
            if i < first || state[i - first] == State::Open {
                l.entries.iter().for_each(|e| of[e.0 as usize].push(i as u32));
            }
        }
        // The last line is for the claim in question.
        let waits = vec![false; lines.len() + 1];
        lines.push(Line { entries: Vec::new(), lo: -INF, hi: INF, exact: None, claim: NONE });
        Self {
            claims, state, rows: vec![None; claims.len()], lines, of, first, bounds, trail: Vec::new(),
            latest: [vec![NONE; n], vec![NONE; n]], queue: Default::default(), waits, tried: 0, proved: 0,
        }
    }

    pub fn open(&self, k: usize) -> bool {
        self.state[k] == State::Open
    }

    fn usable(&self, line: usize, claim: usize) -> bool {
        line < self.first || line + 1 == self.lines.len() || {
            let k = line - self.first;
            self.state[k] == State::Proved || (self.state[k] == State::Open && k < claim)
        }
    }

    fn undo(&mut self, to: usize) {
        while self.trail.len() > to {
            let c = self.trail.pop().unwrap();
            let side = usize::from(c.high);
            self.bounds[side][c.j as usize] = c.old;
            self.latest[side][c.j as usize] = c.before;
        }
    }

    fn wake(&mut self, line: usize) {
        if !std::mem::replace(&mut self.waits[line], true) {
            self.queue.push_back(line as u32);
        }
    }

    /// Changes a bound and wakes the rows of the column. True if the box is empty now.
    fn change(&mut self, j: usize, high: bool, v: f64, line: usize, claim: usize) -> bool {
        let side = usize::from(high);
        self.trail.push(Change { j: j as u32, high, old: self.bounds[side][j], before: self.latest[side][j], line });
        self.latest[side][j] = self.trail.len() - 1;
        self.bounds[side][j] = v;
        for i in 0..self.of[j].len() {
            let l = self.of[j][i] as usize;
            if self.usable(l, claim) {
                self.wake(l);
            }
        }
        self.bounds[0][j] > self.bounds[1][j] + 1e-9 * v.abs().max(1.0)
    }

    /// Follows the rows in the queue. The lines that a conflict stands on, or nothing.
    fn propagate(&mut self, integer: &[bool], claim: usize) -> Option<Vec<usize>> {
        let (mut visits, mut seen) = (0, 0);
        let mut found = None;
        while let Some(l) = self.queue.pop_front() {
            let l = l as usize;
            self.waits[l] = false;
            if found.is_some() || visits > VISITS || seen > ENTRIES {
                continue;
            }
            visits += 1;
            seen += self.lines[l].entries.len();
            for top in [false, true] {
                // sign * row <= sign * side
                let (sign, side) = if top { (1.0, self.lines[l].hi) } else { (-1.0, -self.lines[l].lo) };
                if side == INF || found.is_some() {
                    continue;
                }
                let (mut least, mut open, mut gross) = (0.0, 0, side.abs().max(1.0));
                for &(j, a) in &self.lines[l].entries {
                    let a = sign * a;
                    let v = a * self.bounds[usize::from(a < 0.0)][j as usize];
                    if v == -INF {
                        open += 1;
                    } else {
                        least += v;
                        gross += v.abs();
                    }
                }
                if open == 0 && least > side + 1e-9 * gross {
                    found = Some((l, self.trail.len(), sign, NONE));
                    continue;
                }
                if open > 1 {
                    continue;
                }
                for k in 0..self.lines[l].entries.len() {
                    let (j, a) = self.lines[l].entries[k];
                    let (j, a) = (j as usize, sign * a);
                    let v = a * self.bounds[usize::from(a < 0.0)][j];
                    if open == 1 && v != -INF {
                        continue;
                    }
                    let rest = if open == 1 { least } else { least - v };
                    let high = a > 0.0;
                    let mut new = (side - rest) / a;
                    let slack = 1e-9 * gross / a.abs();
                    let old = self.bounds[usize::from(high)][j];
                    let other = self.bounds[usize::from(!high)][j];
                    if integer[j] {
                        new = if high { (new + slack + 1e-6).floor() } else { (new - slack - 1e-6).ceil() };
                    }
                    let gain = if high { old - new } else { new - old };
                    let needed = if integer[j] { 0.5 } else { (1e-3 * (old - other).abs()).min(1e300).max(1e-6 * new.abs().max(1.0)) + slack };
                    if gain > needed && new.abs() < 1e12 {
                        let mark = self.trail.len();
                        if self.change(j, high, new, l, claim) {
                            found = Some((l, mark, sign, j));
                            break;
                        }
                    }
                }
            }
        }
        let (line, at, sign, j) = found?;
        // Backwards through the reasons, latest change first.
        let mut lines = vec![line];
        let mut heap = std::collections::BinaryHeap::new();
        let reasons = |heap: &mut std::collections::BinaryHeap<usize>, line: usize, sign: f64, at: usize, skip: usize| {
            for &(k, a) in &self.lines[line].entries {
                if k as usize != skip {
                    let side = usize::from(sign * a < 0.0);
                    let mut c = self.latest[side][k as usize];
                    while c != NONE && c >= at {
                        c = self.trail[c].before;
                    }
                    if c != NONE {
                        heap.push(c);
                    }
                }
            }
        };
        reasons(&mut heap, line, sign, at, j);
        if j != NONE {
            // The box became empty, so the other end counts as well.
            let end = &self.trail[at];
            let c = self.latest[usize::from(!end.high)][j];
            if c != NONE {
                heap.push(c);
            }
        }
        let mut last = NONE;
        while let Some(c) = heap.pop() {
            if c == last {
                continue;
            }
            last = c;
            let change = &self.trail[c];
            if change.line == NONE {
                continue;
            }
            lines.push(change.line);
            // An upper end follows from `row <= side` through a positive coefficient, or from the other side.
            let l = &self.lines[change.line];
            let a = l.entries.iter().find(|e| e.0 == change.j).unwrap().1;
            let sign = if change.high == (a > 0.0) { 1.0 } else { -1.0 };
            reasons(&mut heap, change.line, sign, c, change.j as usize);
        }
        lines.sort_unstable();
        lines.dedup();
        Some(lines)
    }

    /// Lines that refute the negation of a claim, after a few splits if need be.
    fn conflict(&mut self, e: &Exact, k: usize, below: f64) -> Option<Vec<usize>> {
        let own = self.lines.len() - 1;
        self.lines[own].entries = self.lines[self.first + k].entries.clone();
        self.lines[own].hi = below;
        self.wake(own);
        let mut out = self.propagate(&e.integer, k);
        if out.is_none() {
            let mut list: Vec<(f64, usize)> = self.lines[own].entries.iter().map(|&(j, a)| (a.abs(), j as usize)).collect();
            list.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
            let mut all = Vec::new();
            let mut idle = 0;
            for j in self.claims[k].split.into_iter().chain(list.into_iter().map(|l| l.1)) {
                let (lo, hi) = (self.bounds[0][j], self.bounds[1][j]);
                if !e.integer[j] || lo == -INF || hi == INF || hi - lo < 0.5 {
                    continue;
                }
                let mark = self.trail.len();
                let middle = ((lo + hi) / 2.0).floor();
                // A part with a conflict leaves the other one, for good.
                let mut left = None;
                for high in [false, true] {
                    self.change(j, high, if high { middle } else { middle + 1.0 }, NONE, k);
                    if let Some(lines) = self.propagate(&e.integer, k) {
                        all.extend(lines);
                        left = Some(!high);
                    }
                    self.undo(mark);
                    if left.is_some() {
                        break;
                    }
                }
                let Some(high) = left else {
                    idle += 1;
                    if idle == PROBES {
                        break;
                    }
                    continue;
                };
                self.change(j, high, if high { middle } else { middle + 1.0 }, NONE, k);
                if let Some(lines) = self.propagate(&e.integer, k) {
                    all.extend(lines);
                    all.sort_unstable();
                    all.dedup();
                    out = Some(all);
                    break;
                }
            }
        }
        self.undo(0);
        out.map(|mut l| (l.retain(|&i| i != own), l).1)
    }

    pub(super) fn prove(&mut self, e: &mut Exact, k: usize, depth: usize, work: &mut Work, clock: &Clock) -> bool {
        if self.state[k] != State::Open {
            return self.state[k] == State::Proved;
        }
        self.state[k] = State::Busy;
        self.tried += 1;
        let claims = self.claims;
        let claim = &claims[k];
        let pure = claim.row.iter().all(|&(j, a)| e.integer[j] && (a - a.round()).abs() < 1e-9);
        let size = claim.row.iter().fold(claim.right.abs(), |t, e| t.max(e.1.abs()));
        let below = if pure { (claim.right - 1e-5).ceil() - 1.0 } else { claim.right - lemmas::MARGIN * size };
        let mut row = None;
        for _ in 0..ATTEMPTS {
            if clock.over() {
                break;
            }
            let Some(lines) = self.conflict(e, k, below) else { break };
            let mut fine = true;
            let first = self.first;
            for &l in lines.iter().filter(|&&l| l >= first) {
                let other = self.lines[l].claim;
                fine = fine && depth < DEEPEST && self.prove(e, other, depth + 1, work, clock);
            }
            if fine {
                let rows: Vec<usize> = lines.iter().map(|&l| self.lines[l].exact.unwrap()).collect();
                row = Prover::small(e, &rows, claim).and_then(|mut p| p.prove(e, &[claim], work, clock)[0]);
                break;
            }
        }
        if let Some(i) = row {
            self.proved += 1;
            self.rows[k] = Some(i);
            let (entries, lo, hi) = e.floating(i);
            if let [(j, _)] = entries[..] {
                for high in [false, true] {
                    self.bounds[usize::from(high)][j] = e.end(j, high) / e.fine[j];
                }
            }
            let line = &mut self.lines[self.first + k];
            line.entries = entries.into_iter().map(|(j, a)| (j as u32, a)).collect();
            (line.lo, line.hi, line.exact) = (lo, hi, Some(i));
        }
        self.state[k] = if row.is_some() { State::Proved } else { State::Failed };
        row.is_some()
    }
}
