//! Approximate minimum degree ordering on the quotient graph (Amestoy, Davis
//! and Duff 1996): approximate external degrees, element absorption, mass
//! elimination and supervariables. Rows denser than `10 sqrt(n)` go last.
use crate::util::Clock;

const NONE: u32 = u32::MAX;

struct Lists {
    head: Vec<u32>,
    next: Vec<u32>,
    prev: Vec<u32>,
    low: usize,
}

impl Lists {
    fn insert(&mut self, i: u32, d: usize) {
        let h = self.head[d];
        (self.next[i as usize], self.prev[i as usize]) = (h, NONE);
        if h != NONE {
            self.prev[h as usize] = i;
        }
        self.head[d] = i;
        self.low = self.low.min(d);
    }
    fn remove(&mut self, i: u32, d: usize) {
        let (n, p) = (self.next[i as usize], self.prev[i as usize]);
        if n != NONE {
            self.prev[n as usize] = p;
        }
        if p == NONE {
            self.head[d] = n;
        } else {
            self.next[p as usize] = n;
        }
    }
    fn pop(&mut self) -> Option<u32> {
        while self.low < self.head.len() {
            let i = self.head[self.low];
            if i != NONE {
                self.remove(i, self.low);
                return Some(i);
            }
            self.low += 1;
        }
        None
    }
}

/// Pivot order for a symmetric pattern given by full columns without the diagonal.
pub fn amd(ptr: &[usize], idx: &[u32], clock: &Clock) -> Option<Vec<u32>> {
    let n = ptr.len() - 1;
    let dense = ((10.0 * (n as f64).sqrt()) as usize).max(16);
    let mut adj = idx.to_vec();
    let mut len: Vec<usize> = (0..n).map(|i| ptr[i + 1] - ptr[i]).collect();
    // Weight of a supervariable. Zero once merged, eliminated or postponed.
    let mut weight = vec![1usize; n];
    let mut degree = len.clone();
    let mut lists = Lists { head: vec![NONE; n + 1], next: vec![NONE; n], prev: vec![NONE; n], low: 0 };
    let mut elements: Vec<Vec<u32>> = vec![Vec::new(); n];
    let mut front: Vec<Vec<u32>> = vec![Vec::new(); n];
    let mut size = vec![0usize; n];
    let mut alive = vec![false; n];
    let (mut outside, mut touched) = (vec![0usize; n], vec![0u32; n]);
    let (mut mark, mut stamp) = (vec![0u32; n], 0u32);
    // Merged variables form a chain behind their representative.
    let (mut chain, mut tail): (Vec<u32>, Vec<u32>) = (vec![NONE; n], (0..n as u32).collect());
    let (mut pivots, mut last) = (Vec::new(), Vec::new());
    for i in 0..n {
        if degree[i] > dense {
            weight[i] = 0;
            last.push(i as u32);
        } else {
            lists.insert(i as u32, degree[i]);
        }
    }
    let total = n - last.len();
    let (mut done, mut step) = (0usize, 0u32);
    let mut same: Vec<(u64, u32)> = Vec::new();
    while done < total {
        let p = lists.pop()?;
        let pu = p as usize;
        step += 1;
        if step % 1024 == 0 && clock.over() {
            return None;
        }
        pivots.push(p);
        let mut own = weight[pu];
        weight[pu] = 0;
        stamp += 1;
        let mut members = Vec::new();
        let mut width = 0;
        for e in std::iter::once(NONE).chain(std::mem::take(&mut elements[pu])) {
            let taken;
            let list: &[u32] = if e == NONE {
                &adj[ptr[pu]..ptr[pu] + len[pu]]
            } else {
                alive[e as usize] = false;
                taken = std::mem::take(&mut front[e as usize]);
                &taken
            };
            for &i in list {
                let iu = i as usize;
                if weight[iu] > 0 && mark[iu] != stamp {
                    mark[iu] = stamp;
                    width += weight[iu];
                    members.push(i);
                }
            }
        }
        for &i in &members {
            let iu = i as usize;
            lists.remove(i, degree[iu]);
            for &e in &elements[iu] {
                let e = e as usize;
                if alive[e] {
                    if touched[e] != step {
                        touched[e] = step;
                        outside[e] = size[e];
                    }
                    outside[e] = outside[e].saturating_sub(weight[iu]);
                }
            }
        }
        same.clear();
        for &i in &members {
            let iu = i as usize;
            let (mut d, mut hash) = (0usize, 0u64);
            let mut list = std::mem::take(&mut elements[iu]);
            list.retain(|&e| {
                let eu = e as usize;
                if !alive[eu] {
                    return false;
                }
                if outside[eu] == 0 {
                    alive[eu] = false;
                    front[eu] = Vec::new();
                    return false;
                }
                d += outside[eu];
                hash = hash.wrapping_add(u64::from(e));
                true
            });
            let start = ptr[iu];
            let mut keep = start;
            for k in start..start + len[iu] {
                let j = adj[k];
                let ju = j as usize;
                if weight[ju] > 0 && mark[ju] != stamp {
                    d += weight[ju];
                    hash = hash.wrapping_add(u64::from(j));
                    adj[keep] = j;
                    keep += 1;
                }
            }
            len[iu] = keep - start;
            if d == 0 {
                // Its whole neighbourhood is the new element, so it goes with the pivot.
                own += weight[iu];
                width -= weight[iu];
                weight[iu] = 0;
                chain[tail[pu] as usize] = i;
                tail[pu] = tail[iu];
                continue;
            }
            list.push(p);
            elements[iu] = list;
            degree[iu] = degree[iu].min(d);
            same.push((hash, i));
        }
        same.sort_unstable();
        let mut a = 0;
        while a < same.len() {
            let mut b = a + 1;
            while b < same.len() && same[b].0 == same[a].0 {
                b += 1;
            }
            for x in a..b {
                let i = same[x].1 as usize;
                if weight[i] == 0 || x + 1 == b {
                    continue;
                }
                stamp += 1;
                // Members of this pivot lost their mark, but it is not read again.
                for &e in &elements[i] {
                    mark[e as usize] = stamp;
                }
                for &j in &adj[ptr[i]..ptr[i] + len[i]] {
                    mark[j as usize] = stamp;
                }
                for y in x + 1..b {
                    let j = same[y].1 as usize;
                    if weight[j] > 0
                        && len[j] == len[i]
                        && elements[j].len() == elements[i].len()
                        && elements[j].iter().all(|&e| mark[e as usize] == stamp)
                        && adj[ptr[j]..ptr[j] + len[j]].iter().all(|&k| mark[k as usize] == stamp)
                    {
                        weight[i] += weight[j];
                        weight[j] = 0;
                        chain[tail[i] as usize] = j as u32;
                        tail[i] = tail[j];
                        elements[j] = Vec::new();
                    }
                }
            }
            a = b;
        }
        done += own;
        members.retain(|&i| weight[i as usize] > 0);
        for &i in &members {
            let iu = i as usize;
            let d = (degree[iu] + width - weight[iu]).min(total.saturating_sub(done + weight[iu]));
            degree[iu] = d;
            lists.insert(i, d);
        }
        size[pu] = width;
        alive[pu] = !members.is_empty();
        front[pu] = members;
    }
    let mut order = Vec::with_capacity(n);
    for p in pivots {
        let mut i = p;
        while i != NONE {
            order.push(i);
            i = chain[i as usize];
        }
    }
    order.extend(last);
    Some(order)
}
