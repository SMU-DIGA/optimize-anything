//! Serial schedule generation and double justification (Valls, Ballestin and Quintanilla 2005).
use super::Instance;

/// Free capacity per time unit, several resources packed into one word. The top bit of a lane
/// is a guard: subtracting a demand clears it exactly when the demand does not fit.
struct Profile {
    words: usize,
    guard: u64,
    full: Vec<u64>,
    free: Vec<u64>,
    used: usize,
}

pub(crate) struct Side {
    pub inst: Instance,
    /// Rank in the topological order, to break ties between jobs without duration.
    rank: Vec<u32>,
}

/// Both directions of a project with the buffers of the decoder.
pub(crate) struct Shop {
    pub forward: Side,
    pub backward: Side,
    /// Duration times the relative demands of every job.
    pub work: Vec<f64>,
    need: Vec<u64>,
    profile: Profile,
    keys: Vec<(i32, u32, u32)>,
    list: Vec<usize>,
    other: Vec<i32>,
}

impl Side {
    fn new(inst: Instance) -> Self {
        let mut rank = vec![0; inst.n];
        inst.topo.iter().enumerate().for_each(|(i, &j)| rank[j] = i as u32);
        Self { inst, rank }
    }
}

impl Shop {
    pub fn new(inst: &Instance) -> Self {
        // Capacities beyond the total demand never bind.
        let cap: Vec<i64> = inst.cap.iter().zip(&inst.req).map(|(&c, row)| {
            c.min(row.iter().fold(0i64, |a, &q| a.saturating_add(q)))
        }).collect();
        let width = if cap.iter().all(|&c| c < 1 << 15) { 16 } else if cap.iter().all(|&c| c < 1 << 31) { 32 } else { 64 };
        let lanes = 64 / width;
        let words = cap.len().div_ceil(lanes).max(1);
        let guard = (0..lanes).fold(0u64, |g, l| g | 1 << (l * width + width - 1));
        let (mut full, mut need) = (vec![0u64; words], vec![0u64; words * inst.n]);
        for (r, &c) in cap.iter().enumerate() {
            full[r / lanes] |= (c as u64) << (r % lanes * width);
            for j in 0..inst.n {
                need[j * words + r / lanes] |= (inst.req[r][j] as u64) << (r % lanes * width);
            }
        }
        full.iter_mut().for_each(|w| *w |= guard);
        let work = (0..inst.n).map(|j| {
            let share: f64 = inst.req.iter().zip(&inst.cap).map(|(q, &c)| q[j] as f64 / c.max(1) as f64).sum();
            share * f64::from(inst.dur[j])
        }).collect();
        let free = full.repeat(inst.horizon as usize + 1);
        Self {
            forward: Side::new(inst.clone()),
            backward: Side::new(inst.mirror()),
            work,
            need,
            profile: Profile { words, guard, full, free, used: 0 },
            keys: Vec::new(),
            list: Vec::new(),
            other: Vec::new(),
        }
    }

    /// Serial scheme: every job of the list at its earliest feasible time.
    pub fn decode(&mut self, list: &[usize], back: bool, start: &mut Vec<i32>) -> i32 {
        let side = if back { &self.backward } else { &self.forward };
        let (inst, w, p) = (&side.inst, self.profile.words, &mut self.profile);
        p.free[..p.used * w].chunks_exact_mut(w).for_each(|c| c.copy_from_slice(&p.full));
        start.clear();
        start.resize(inst.n, 0);
        let mut end = 0;
        for &j in list {
            let mut t = inst.pred[j].iter().map(|&i| start[i] + inst.dur[i]).max().unwrap_or(0) as usize;
            let d = inst.dur[j] as usize;
            let need = &self.need[j * w..(j + 1) * w];
            if d > 0 && need.iter().any(|&q| q > 0) {
                // The last conflict inside the window gives the largest safe jump.
                if w == 1 {
                    let (q, guard) = (need[0], p.guard);
                    while let Some(u) = p.free[t..t + d].iter().rposition(|&f| (f - q) & guard != guard) {
                        t += u + 1;
                    }
                    p.free[t..t + d].iter_mut().for_each(|f| *f -= q);
                } else {
                    let clash = |f: &[u64]| f.iter().zip(need).any(|(&f, &q)| (f - q) & p.guard != p.guard);
                    while let Some(u) = p.free[t * w..(t + d) * w].chunks_exact(w).rposition(clash) {
                        t += u + 1;
                    }
                    for f in p.free[t * w..(t + d) * w].chunks_exact_mut(w) {
                        f.iter_mut().zip(need).for_each(|(f, &q)| *f -= q);
                    }
                }
            }
            start[j] = t as i32;
            end = end.max(t + d);
        }
        p.used = end;
        end as i32
    }

    /// Jobs by descending finish time, a feasible list for the opposite direction.
    fn turn(&mut self, start: &[i32], back: bool) {
        let side = if back { &self.backward } else { &self.forward };
        self.keys.clear();
        self.keys.extend((0..start.len()).map(|j| (-(start[j] + side.inst.dur[j]), u32::MAX - side.rank[j], j as u32)));
        self.keys.sort_unstable();
        self.list.clear();
        self.list.extend(self.keys.iter().map(|k| k.2 as usize));
    }

    /// Right and then left justification of a forward schedule. Never longer than before.
    pub fn justify(&mut self, start: &mut Vec<i32>) -> i32 {
        let mut other = std::mem::take(&mut self.other);
        self.turn(start, false);
        let list = std::mem::take(&mut self.list);
        self.decode(&list, true, &mut other);
        self.list = list;
        self.turn(&other, true);
        let list = std::mem::take(&mut self.list);
        let end = self.decode(&list, false, start);
        self.list = list;
        self.other = other;
        end
    }

    /// Activity list of a schedule: jobs by start time.
    pub fn order(&mut self, start: &[i32], list: &mut Vec<usize>) {
        self.keys.clear();
        self.keys.extend((0..start.len()).map(|j| (start[j], self.forward.rank[j], j as u32)));
        self.keys.sort_unstable();
        list.clear();
        list.extend(self.keys.iter().map(|k| k.2 as usize));
    }
}

#[cfg(test)]
mod tests {
    use super::super::tests::random;
    use super::*;
    use crate::util::Rng;

    #[test]
    fn justification_never_lengthens() {
        let mut rng = Rng::new(3);
        for round in 0..200 {
            let mut inst = random(&mut rng, 25, 1 + round % 6);
            if round % 5 == 0 {
                // Wide capacities use other lane widths.
                let scale = [1i64 << 14, 1 << 33][round / 5 % 2];
                inst.cap.iter_mut().for_each(|c| *c *= scale);
                inst.req.iter_mut().flatten().for_each(|q| *q *= scale);
            }
            let mut shop = Shop::new(&inst);
            let (mut start, list) = (Vec::new(), inst.topo.clone());
            let mut end = shop.decode(&list, false, &mut start);
            assert!(inst.feasible(&start) && inst.makespan(&start) == end);
            for _ in 0..3 {
                let next = shop.justify(&mut start);
                assert!(inst.feasible(&start) && next <= end && inst.makespan(&start) == next);
                end = next;
            }
        }
    }
}
