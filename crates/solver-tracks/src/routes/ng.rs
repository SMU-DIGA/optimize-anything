//! Memories of ng-routes: which neighbours of the current customer a path has visited.

/// Marks a memory that already holds the next customer.
pub const SEEN: u16 = 1 << 15;

/// Neighbourhoods and what is left of a memory after a step. Customers are `1..=n`.
pub struct Memory {
    n: usize,
    pub size: usize,
    half: usize,
    /// Neighbours by number. Bit k of a memory stands for the k-th one.
    pub near: Vec<Vec<u32>>,
    /// The same as given, best first.
    pub order: Vec<Vec<u32>>,
    /// By next customer, last customer and half of the memory.
    step: Vec<u16>,
}

impl Memory {
    pub fn new(n: usize, order: Vec<Vec<u32>>) -> Self {
        let mut near = order.clone();
        near.iter_mut().for_each(|l| l.sort_unstable());
        let size = near.iter().map(Vec::len).max().unwrap_or(0);
        let half = size.div_ceil(2);
        let width = 2 << half;
        let mut step = vec![0u16; (n + 1) * (n + 1) * width];
        for to in 1..=n {
            for at in 1..=n {
                let bit = |c: u32| {
                    if c as usize == to { SEEN } else { near[to].iter().position(|&x| x == c).map_or(0, |k| 1 << k) }
                };
                let own = bit(at as u32);
                let bits: Vec<u16> = near[at].iter().map(|&c| bit(c)).collect();
                let row = &mut step[((to * (n + 1)) + at) * width..][..width];
                for (part, bits) in [bits.get(..half.min(bits.len())).unwrap_or(&[]), bits.get(half..).unwrap_or(&[])].iter().enumerate() {
                    for m in 0..1usize << half {
                        let sum = bits.iter().enumerate().filter(|(k, _)| m >> k & 1 == 1).fold(0, |s, (_, b)| s | b);
                        row[(part << half) + m] = sum | if part == 0 { own } else { 0 };
                    }
                }
            }
        }
        Self { n, size, half, near, order, step }
    }

    #[inline]
    pub fn row(&self, at: usize, to: usize) -> &[u16] {
        let width = 2 << self.half;
        &self.step[(to * (self.n + 1) + at) * width..][..width]
    }

    #[inline]
    pub fn pass(&self, row: &[u16], memory: u16) -> u16 {
        let m = memory as usize;
        row[m & ((1 << self.half) - 1)] | row[(1 << self.half) + (m >> self.half)]
    }

    /// The bit of `c` in a memory at `to`, zero when it has none.
    #[inline]
    pub fn bit(&self, to: usize, c: usize) -> u16 {
        // An empty memory at `c` leaves `c` alone.
        self.row(c, to)[0] & !SEEN
    }
}
