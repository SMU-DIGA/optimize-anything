//! Lin-Kernighan search on an array tour, and its iteration with local kicks.
use super::{neighbours::Near, Problem, Trace};
use crate::util::{Clock, Rng};
use std::collections::VecDeque;

const DEEPEST: usize = 5;
/// Longest segment of a kick along the tour.
const SEGMENT: usize = 50;
/// Steps of the random walks of the other kick, and how far along the tour they may lead.
const WALK: usize = 10;
const WINDOW: usize = 1000;

/// `t[2i]`, `t[2i + 1]` are the ends of the i-th removed edge. The edges
/// `t[2i + 1]`, `t[2i + 2]` are added and the last end closes up with `t[0]`.
pub struct Search<'a> {
    p: &'a Problem,
    pub tour: Vec<u32>,
    pub pos: Vec<u32>,
    pub length: i64,
    depth: usize,
    breadth: [usize; DEEPEST],
    t: [u32; 2 * DEEPEST],
    /// Position of the first end of every removed edge in tour direction.
    cut: [u32; DEEPEST],
    /// Whether an end is the later one of its removed edge in tour direction.
    late: [bool; 2 * DEEPEST],
    /// Segments between cuts in the order of the new tour, and whether they keep their direction.
    plan: [(u32, u32, bool); DEEPEST],
    queue: VecDeque<u32>,
    queued: Vec<bool>,
    /// Overwritten tour blocks since the last commit: start and length, with the cities in `old`.
    blocks: Vec<(u32, u32)>,
    old: Vec<u32>,
    logging: bool,
    buffer: Vec<u32>,
}

impl<'a> Search<'a> {
    pub fn new(p: &'a Problem, tour: Vec<u32>, depth: usize) -> Self {
        let mut s = Search {
            p,
            pos: vec![0; p.n],
            length: 0,
            tour,
            depth,
            breadth: [5, 3, 1, 1, 1],
            t: [0; 2 * DEEPEST],
            cut: [0; DEEPEST],
            late: [false; 2 * DEEPEST],
            plan: [(0, 0, false); DEEPEST],
            queue: VecDeque::new(),
            queued: vec![false; p.n],
            blocks: Vec::new(),
            old: Vec::new(),
            logging: false,
            buffer: Vec::new(),
        };
        s.adopt();
        s
    }

    /// Brings positions and length in line with `tour` after it was replaced.
    pub fn adopt(&mut self) {
        for (i, &c) in self.tour.iter().enumerate() {
            self.pos[c as usize] = i as u32;
        }
        self.length = self.p.length(&self.tour);
    }

    #[inline]
    fn next(&self, c: u32) -> u32 {
        let i = self.pos[c as usize] as usize + 1;
        self.tour[if i == self.tour.len() { 0 } else { i }]
    }

    #[inline]
    fn previous(&self, c: u32) -> u32 {
        let i = self.pos[c as usize] as usize;
        self.tour[if i == 0 { self.tour.len() - 1 } else { i - 1 }]
    }

    pub fn push(&mut self, c: u32) {
        if !std::mem::replace(&mut self.queued[c as usize], true) {
            self.queue.push_back(c);
        }
    }

    /// Orders the segments left by `k` removed edges as the added edges connect
    /// them. False when the result is more than one cycle.
    fn connect(&mut self, k: usize) -> bool {
        let n = self.tour.len() as u32;
        let mut order = [0usize; DEEPEST];
        for i in 0..k {
            let mut j = i;
            while j > 0 && self.cut[order[j - 1]] > self.cut[i] {
                order[j] = order[j - 1];
                j -= 1;
            }
            order[j] = i;
        }
        let mut rank = [0usize; DEEPEST];
        for (r, &c) in order[..k].iter().enumerate() {
            rank[c] = r;
        }
        // Segment r runs from the late end of cut r to the early end of cut r + 1.
        let (mut r, mut forward) = (0, true);
        for step in 0..k {
            let after = if r + 1 == k { 0 } else { r + 1 };
            let first = self.cut[order[r]] + 1;
            self.plan[step] = (if first == n { 0 } else { first }, self.cut[order[after]], forward);
            let c = order[if forward { after } else { r }];
            let end = 2 * c + usize::from(self.late[2 * c] == forward);
            let mate = match end {
                0 => 2 * k - 1,
                e if e == 2 * k - 1 => 0,
                e => if e % 2 == 1 { e + 1 } else { e - 1 },
            };
            forward = self.late[mate];
            r = rank[mate / 2];
            if !forward {
                r = if r == 0 { k - 1 } else { r - 1 };
            }
            if r == 0 && step + 1 < k {
                return false;
            }
        }
        r == 0 && forward
    }

    /// Carries out the planned move. The longest segment stays where it is.
    fn apply(&mut self, k: usize, gain: i64) {
        let n = self.tour.len();
        let size = |s: &(u32, u32, bool)| (s.1 as usize + n - s.0 as usize) % n + 1;
        let plan = &mut self.plan[..k];
        let keep = (0..k).max_by_key(|&i| size(&plan[i])).unwrap_or(0);
        plan.rotate_left(keep);
        if !plan[0].2 {
            plan[1..].reverse();
            plan.iter_mut().for_each(|s| s.2 = !s.2);
        }
        self.buffer.clear();
        for s in &plan[1..] {
            let (a, b) = (s.0 as usize, s.1 as usize);
            let from = self.buffer.len();
            if a <= b {
                self.buffer.extend_from_slice(&self.tour[a..=b]);
            } else {
                self.buffer.extend_from_slice(&self.tour[a..]);
                self.buffer.extend_from_slice(&self.tour[..=b]);
            }
            if !s.2 {
                self.buffer[from..].reverse();
            }
        }
        let at = (plan[0].1 as usize + 1) % n;
        self.length -= gain;
        self.write(at);
    }

    /// Replaces the tour from position `at` on by the buffer.
    fn write(&mut self, at: usize) {
        let n = self.tour.len();
        let count = self.buffer.len();
        if self.logging {
            self.blocks.push((at as u32, count as u32));
        }
        let head = count.min(n - at);
        for (start, range) in [(at, 0..head), (0, head..count)] {
            let new = &self.buffer[range];
            let place = &mut self.tour[start..start + new.len()];
            if self.logging {
                self.old.extend_from_slice(place);
            }
            place.copy_from_slice(new);
            for (i, &c) in new.iter().enumerate() {
                self.pos[c as usize] = (start + i) as u32;
            }
        }
    }

    fn commit(&mut self) {
        self.blocks.clear();
        self.old.clear();
    }

    fn undo(&mut self, length: i64) {
        self.logging = false;
        while let Some((at, count)) = self.blocks.pop() {
            let from = self.old.len() - count as usize;
            self.buffer.clear();
            self.buffer.extend_from_slice(&self.old[from..]);
            self.old.truncate(from);
            self.write(at as usize);
        }
        self.logging = true;
        self.length = length;
    }

    #[inline]
    fn remove(&mut self, i: usize, a: u32, b: u32, b_late: bool) {
        self.t[2 * i] = a;
        self.t[2 * i + 1] = b;
        self.late[2 * i] = !b_late;
        self.late[2 * i + 1] = b_late;
        self.cut[i] = self.pos[if b_late { a } else { b } as usize];
    }

    /// Extends a move with `i` removed edges, where `gain` is their length less
    /// that of the added edges. Applies the first move that shortens the tour.
    fn extend(&mut self, near: &Near, i: usize, gain: i64) -> bool {
        let (first, last) = (self.t[0], self.t[2 * i - 1]);
        let (after, before) = (self.next(last), self.previous(last));
        let wide = self.breadth[i - 1];
        let mut list = [(0i64, 0u32, 0u32, false); 24];
        let mut found = 0;
        for (c, d) in near.row(last) {
            let open = gain - d;
            if open <= 0 {
                break;
            }
            if c == after || c == before {
                continue;
            }
            for late in [true, false] {
                let e = if late { self.next(c) } else { self.previous(c) };
                let at = self.pos[if late { c } else { e } as usize];
                if self.cut[..i].contains(&at) || self.p.is_fixed(c, e) {
                    continue;
                }
                let total = open + self.p.d(c, e);
                let closed = total - self.p.d(e, first);
                if closed > 0 {
                    self.remove(i, c, e, late);
                    if self.connect(i + 1) {
                        self.apply(i + 1, closed);
                        for j in 0..2 * i + 2 {
                            self.push(self.t[j]);
                        }
                        return true;
                    }
                }
                if i + 1 < self.depth && found < list.len() {
                    list[found] = (total, c, e, late);
                    found += 1;
                }
            }
        }
        let list = &mut list[..found];
        if found > wide {
            list.sort_unstable_by(|a, b| b.cmp(a));
        }
        for &mut (total, c, e, late) in list.iter_mut().take(wide) {
            self.remove(i, c, e, late);
            if self.extend(near, i + 1, total) {
                return true;
            }
        }
        false
    }

    fn improve(&mut self, near: &Near, c: u32) -> bool {
        for late in [true, false] {
            let e = if late { self.next(c) } else { self.previous(c) };
            if !self.p.is_fixed(c, e) {
                self.remove(0, c, e, late);
                if self.extend(near, 1, self.p.d(c, e)) {
                    return true;
                }
            }
        }
        false
    }

    /// Works off the queue. False when the time ran out first.
    pub fn settle(&mut self, near: &Near, clock: &Clock) -> bool {
        let mut count = 0u32;
        while let Some(c) = self.queue.pop_front() {
            self.queued[c as usize] = false;
            while self.improve(near, c) {
                count += 16;
            }
            count += 1;
            if count >= 256 {
                count = 0;
                if clock.over() {
                    while let Some(c) = self.queue.pop_front() {
                        self.queued[c as usize] = false;
                    }
                    return false;
                }
            }
        }
        true
    }

    /// Local optimisation from every city.
    pub fn descend(&mut self, near: &Near, clock: &Clock) -> bool {
        self.logging = false;
        for i in 0..self.tour.len() {
            self.push(self.tour[i]);
        }
        self.settle(near, clock)
    }

    /// Double bridge that turns the consecutive segments B C D into D C B. The
    /// four edges lie either within a short stretch of the tour or at the ends
    /// of short random walks between neighbours, which stay local in the plane.
    fn kick(&mut self, near: &Near, rng: &mut Rng) -> bool {
        let n = self.tour.len();
        let start = rng.below(n);
        let mut bounds = [start; 4];
        if rng.below(2) == 0 {
            let reach = (n / 4).min(SEGMENT);
            for j in 1..4 {
                bounds[j] = bounds[j - 1] + 1 + rng.below(reach);
            }
        } else {
            for b in &mut bounds[1..] {
                let mut c = self.tour[start];
                for _ in 0..WALK {
                    c = near.city[c as usize * near.k + rng.below(near.k)];
                }
                // Offsets around `start`, moved up by n / 2 to stay positive.
                *b = (self.pos[c as usize] as usize + n + n / 2 - start) % n;
                if b.abs_diff(n / 2) > WINDOW {
                    return false;
                }
            }
            bounds[0] = n / 2;
            bounds.sort_unstable();
            if bounds.windows(2).any(|w| w[0] == w[1]) {
                return false;
            }
            bounds.iter_mut().for_each(|b| *b += start + n - n / 2);
        }
        let start = bounds[0] % n;
        if bounds[3] - bounds[0] >= n {
            return false;
        }
        let at = |i: usize| self.tour[i % n];
        let mut gain = 0;
        let mut ends = [0u32; 8];
        for j in 0..4 {
            let (a, b) = (at(bounds[j] + n - 1), at(bounds[j]));
            if self.p.is_fixed(a, b) {
                return false;
            }
            gain += self.p.d(a, b);
            (ends[2 * j], ends[2 * j + 1]) = (a, b);
        }
        self.buffer.clear();
        for j in [2, 1, 0] {
            self.buffer.extend((bounds[j]..bounds[j + 1]).map(|i| self.tour[i % n]));
        }
        for (a, b) in [(0, 5), (6, 3), (4, 1), (2, 7)] {
            gain -= self.p.d(ends[a], ends[b]);
        }
        self.length -= gain;
        self.write(start);
        ends.into_iter().for_each(|c| self.push(c));
        true
    }

    /// Kicks until the deadline, `limit` kicks or a tour of length `target`.
    pub fn iterate(&mut self, near: &Near, clock: &Clock, target: i64, limit: u64, rng: &mut Rng, trace: &mut Trace) -> u64 {
        self.logging = true;
        self.commit();
        let mut kicks = 0;
        let mut known = self.length;
        while self.length > target && kicks < limit {
            if kicks % 16 == 0 {
                if clock.over() {
                    break;
                }
                if self.length < known {
                    known = self.length;
                    trace.push(clock.elapsed(), known);
                }
            }
            kicks += 1;
            let before = self.length;
            if !self.kick(near, rng) {
                continue;
            }
            let done = self.settle(near, clock);
            if self.length > before || !done && self.length == before {
                self.undo(before);
            } else {
                self.commit();
            }
        }
        debug_assert_eq!(self.length, self.p.length(&self.tour));
        kicks
    }
}
