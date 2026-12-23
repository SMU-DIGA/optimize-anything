//! Hybrid genetic algorithm of Valls, Ballestin and Quintanilla, "A hybrid genetic algorithm for
//! the resource-constrained project scheduling problem", EJOR 185 (2008), and the sampling method
//! of Tormos and Lova, "A competitive heuristic solution technique for resource-constrained
//! project scheduling", Annals of OR 102 (2001).
//!
//! Kept from the paper: activity lists, serial scheme, double justification of every schedule,
//! peak crossover, and a second phase that starts from the neighbourhood of the best schedule.
//! Simplified: one threshold per crossover drawn between the mean and the top load instead of
//! tuned ones, ties between equal makespans go to the schedule with less work near its end, and both phases repeat with fresh populations until the time is over.
use super::sgs::Shop;
use super::Best;
use crate::util::{Clock, Rng};

struct Member {
    list: Vec<usize>,
    makespan: i32,
    /// Work near the end of the project. It orders schedules of equal length: less is better.
    sum: f64,
    /// Mean relative load of the resources per time unit.
    load: Vec<f32>,
    start: Vec<i32>,
}

/// Regret-based biased random sampling by latest finish time (Kolisch 1996). With a guide the
/// next job of that list is taken with probability `follow`.
struct Sampler {
    open: Vec<usize>,
    free: Vec<usize>,
    weight: Vec<f64>,
    place: Vec<usize>,
}

impl Sampler {
    fn new() -> Self {
        Self { open: Vec::new(), free: Vec::new(), weight: Vec::new(), place: Vec::new() }
    }

    fn draw(&mut self, shop: &Shop, rng: &mut Rng, guide: Option<(&[usize], f64)>, list: &mut Vec<usize>) {
        let inst = &shop.forward.inst;
        self.open.clear();
        self.open.extend(inst.pred.iter().map(Vec::len));
        self.free.clear();
        self.free.extend((0..inst.n).filter(|&j| self.open[j] == 0));
        if let Some((guide, _)) = guide {
            self.place.resize(inst.n, 0);
            guide.iter().enumerate().for_each(|(i, &j)| self.place[j] = i);
        }
        list.clear();
        while !self.free.is_empty() {
            let follow = guide.is_some_and(|g| rng.unit() < g.1);
            let at = if follow {
                (0..self.free.len()).min_by_key(|&i| self.place[self.free[i]]).unwrap_or(0)
            } else {
                let low = self.free.iter().map(|&j| inst.tail[j] - inst.dur[j]).min().unwrap_or(0);
                self.weight.clear();
                self.weight.extend(self.free.iter().map(|&j| {
                    let regret = f64::from(inst.tail[j] - inst.dur[j] - low + 1);
                    regret * regret
                }));
                let mut x = rng.unit() * self.weight.iter().sum::<f64>();
                let hit = self.weight.iter().position(|&w| {
                    x -= w;
                    x < 0.0
                });
                hit.unwrap_or(self.free.len() - 1)
            };
            let j = self.free.swap_remove(at);
            list.push(j);
            for &k in &inst.succ[j] {
                self.open[k] -= 1;
                if self.open[k] == 0 {
                    self.free.push(k);
                }
            }
        }
    }
}

/// Sampling with forward-backward improvement until a round brings nothing.
pub(crate) fn sample(shop: &mut Shop, rng: &mut Rng, best: &mut Best, clock: &Clock, rounds: u64) {
    let (mut sampler, mut list, mut start) = (Sampler::new(), Vec::new(), Vec::new());
    for round in 0..rounds {
        if best.optimal() || (round > 0 && clock.over()) {
            return;
        }
        sampler.draw(shop, rng, None, &mut list);
        let mut end = shop.decode(&list, false, &mut start);
        best.schedules += 1;
        // Poor samples get one pass only, as in the paper.
        loop {
            let next = shop.justify(&mut start);
            best.schedules += 2;
            let stop = next >= end || next > best.makespan.saturating_add(best.makespan / 20);
            end = next;
            if stop {
                break;
            }
        }
        if end < best.makespan {
            best.offer(&shop.forward.inst, &start, clock);
        }
    }
}

fn member(shop: &mut Shop, best: &mut Best, clock: &Clock, list: &[usize]) -> Member {
    let mut start = Vec::new();
    shop.decode(list, false, &mut start);
    let makespan = shop.justify(&mut start);
    best.schedules += 3;
    if makespan < best.makespan {
        best.offer(&shop.forward.inst, &start, clock);
    }
    let mut list = Vec::new();
    shop.order(&start, &mut list);
    let inst = &shop.forward.inst;
    let mut load = vec![0f32; makespan as usize + 1];
    for j in 0..inst.n {
        let share: f32 = inst.req.iter().zip(&inst.cap).map(|(q, &c)| q[j] as f32 / c.max(1) as f32).sum();
        load[start[j] as usize] += share;
        load[(start[j] + inst.dur[j]) as usize] -= share;
    }
    for t in 1..load.len() {
        load[t] += load[t - 1];
    }
    load.pop();
    let sum = (0..inst.n).map(|j| {
        let place = f64::from(start[j] + inst.dur[j]) / f64::from(makespan.max(1));
        shop.work[j] * place.powi(12)
    }).sum();
    Member { list, makespan, sum, load, start }
}

/// Peak crossover. The jobs that run together in the high load periods of the mother stay
/// together in her order. The rest follows the father. Predecessors of a peak come before it.
fn cross(shop: &Shop, rng: &mut Rng, mother: &Member, father: &Member, child: &mut Vec<usize>, peak: &mut Vec<usize>) {
    let inst = &shop.forward.inst;
    let top = mother.load.iter().copied().fold(0f32, f32::max);
    let mean = mother.load.iter().sum::<f32>() / mother.load.len().max(1) as f32;
    let level = mean + (top - mean) * (0.1 + 0.8 * rng.unit() as f32);
    // Peak number of each job by its first high period, 0 for none.
    let mut period = vec![0usize; mother.load.len() + 1];
    let (mut count, mut inside) = (0, false);
    for (t, &x) in mother.load.iter().enumerate() {
        let high = x >= level;
        count += usize::from(high && !inside);
        inside = high;
        period[t] = if high { count } else { 0 };
    }
    peak.clear();
    peak.extend((0..inst.n).map(|j| {
        let s = mother.start[j] as usize;
        // A job without duration inside a peak belongs to it, else it could end up before its
        // predecessors in the block.
        period[s..s + inst.dur[j].max(1) as usize].iter().copied().find(|&p| p > 0).unwrap_or(0)
    }));
    let mut blocks = vec![Vec::new(); count + 1];
    mother.list.iter().filter(|&&j| peak[j] > 0).for_each(|&j| blocks[peak[j]].push(j));
    let mut placed = vec![false; inst.n];
    let mut above = vec![false; inst.n];
    child.clear();
    for &j in &father.list {
        if placed[j] {
            continue;
        }
        if peak[j] > 0 {
            let block = &blocks[peak[j]];
            above.fill(false);
            block.iter().for_each(|&b| above[b] = true);
            for &i in inst.topo.iter().rev() {
                above[i] |= inst.succ[i].iter().any(|&k| above[k]);
            }
            for &i in father.list.iter().filter(|&&i| above[i] && peak[i] != peak[j]) {
                if !placed[i] {
                    placed[i] = true;
                    child.push(i);
                }
            }
            for &b in block {
                if !placed[b] {
                    placed[b] = true;
                    child.push(b);
                }
            }
        } else {
            placed[j] = true;
            child.push(j);
        }
    }
}

/// Swaps of neighbours that keep the list feasible.
fn mutate(shop: &Shop, rng: &mut Rng, list: &mut [usize], rate: f64) {
    for i in 1..list.len() {
        if rng.unit() < rate && shop.forward.inst.succ[list[i - 1]].binary_search(&list[i]).is_err() {
            list.swap(i - 1, i);
        }
    }
}

pub(crate) fn run(shop: &mut Shop, rng: &mut Rng, best: &mut Best, clock: &Clock) {
    let n = shop.forward.inst.n;
    let size = 200;
    let (mut sampler, mut list, mut peak) = (Sampler::new(), Vec::new(), Vec::new());
    let mut elite: Option<Member> = None;
    // Fresh start, then two populations around the best schedule of this start.
    for phase in (0..3usize).cycle() {
        if phase == 0 {
            elite = None;
        }
        let mut crowd: Vec<Member> = Vec::with_capacity(2 * size);
        while crowd.len() < size {
            if best.optimal() || clock.over() {
                return;
            }
            let guide = elite.as_ref().map(|e| (&e.list[..], 1.0 - 20.0 / (n as f64 + 20.0)));
            sampler.draw(shop, rng, guide, &mut list);
            crowd.push(member(shop, best, clock, &list));
        }
        crowd.extend(elite.take());
        let key = |a: &Member, b: &Member| a.makespan.cmp(&b.makespan).then(a.sum.total_cmp(&b.sum));
        crowd.sort_by(key);
        let (mut still, patience) = (0, 60);
        while still < patience {
            let mark = crowd[0].makespan;
            let spread = crowd.iter().map(|m| m.sum).sum::<f64>();
            for i in 0..size.min(crowd.len()) {
                if best.optimal() || clock.over() {
                    return;
                }
                let other = rng.below(crowd.len().min(size));
                if other == i {
                    continue;
                }
                cross(shop, rng, &crowd[i], &crowd[other], &mut list, &mut peak);
                mutate(shop, rng, &mut list, 0.05);
                crowd.push(member(shop, best, clock, &list));
            }
            crowd.sort_by(key);
            crowd.dedup_by(|a, b| key(a, b).is_eq());
            crowd.truncate(size);
            still = if crowd[0].makespan < mark { 0 } else { still + 1 };
            // Nothing moved at all: the population has converged.
            if crowd.len() < 4 || (still > 5 && crowd.iter().map(|m| m.sum).sum::<f64>() == spread) {
                break;
            }
        }
        elite = Some(crowd.swap_remove(0));
    }
}

#[cfg(test)]
mod tests {
    use super::super::tests::random;
    use super::*;

    #[test]
    fn children_are_feasible_lists() {
        let mut rng = Rng::new(9);
        for _ in 0..100 {
            let inst = random(&mut rng, 20, 2);
            let mut shop = Shop::new(&inst);
            let mut best = Best {
                start: Vec::new(), makespan: i32::MAX, lower: 0, schedules: 0, trace: Vec::new(),
            };
            let clock = Clock::new(10.0);
            let (mut sampler, mut a, mut b) = (Sampler::new(), Vec::new(), Vec::new());
            sampler.draw(&shop, &mut rng, None, &mut a);
            sampler.draw(&shop, &mut rng, Some((&a.clone(), 0.7)), &mut b);
            let (x, y) = (member(&mut shop, &mut best, &clock, &a), member(&mut shop, &mut best, &clock, &b));
            let (mut child, mut peak) = (Vec::new(), Vec::new());
            cross(&shop, &mut rng, &x, &y, &mut child, &mut peak);
            mutate(&shop, &mut rng, &mut child, 0.3);
            let mut place = vec![usize::MAX; inst.n];
            child.iter().enumerate().for_each(|(i, &j)| place[j] = i);
            assert_eq!(child.len(), inst.n);
            assert!((0..inst.n).all(|i| inst.succ[i].iter().all(|&k| place[i] < place[k])));
        }
    }
}
