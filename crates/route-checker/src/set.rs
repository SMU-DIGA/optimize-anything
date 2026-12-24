//! Sets of customers as bits.
#[derive(Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord, Debug)]
pub struct Set<const W: usize>(pub [u64; W]);

impl<const W: usize> Set<W> {
    pub const EMPTY: Self = Self([0; W]);
    pub fn one(c: usize) -> Self {
        Self::EMPTY.with(c)
    }
    pub fn with(mut self, c: usize) -> Self {
        self.0[c / 64] |= 1 << (c % 64);
        self
    }
    pub fn holds(&self, c: usize) -> bool {
        self.0[c / 64] >> (c % 64) & 1 == 1
    }
    pub fn meets(&self, o: &Self) -> bool {
        self.0.iter().zip(&o.0).any(|(a, b)| a & b != 0)
    }
    pub fn union(mut self, o: &Self) -> Self {
        self.0.iter_mut().zip(&o.0).for_each(|(a, b)| *a |= b);
        self
    }
    pub fn and(mut self, o: &Self) -> Self {
        self.0.iter_mut().zip(&o.0).for_each(|(a, b)| *a &= b);
        self
    }
    pub fn minus(mut self, o: &Self) -> Self {
        self.0.iter_mut().zip(&o.0).for_each(|(a, b)| *a &= !b);
        self
    }
    /// The members of just one of the two sets.
    pub fn odd(mut self, o: &Self) -> Self {
        self.0.iter_mut().zip(&o.0).for_each(|(a, b)| *a ^= b);
        self
    }
    pub fn part_of(&self, o: &Self) -> bool {
        self.0.iter().zip(&o.0).all(|(a, b)| a & !b == 0)
    }
    pub fn is_empty(&self) -> bool {
        self.0.iter().all(|&w| w == 0)
    }
    /// Sum of the values of all members.
    pub fn sum(&self, values: &[i64]) -> i64 {
        let mut sum = 0;
        for (w, &word) in self.0.iter().enumerate() {
            let mut rest = word;
            while rest != 0 {
                sum += values[64 * w + rest.trailing_zeros() as usize];
                rest &= rest - 1;
            }
        }
        sum
    }
    pub fn members(&self) -> Vec<usize> {
        let mut out = Vec::new();
        for (w, &word) in self.0.iter().enumerate() {
            let mut rest = word;
            while rest != 0 {
                out.push(64 * w + rest.trailing_zeros() as usize);
                rest &= rest - 1;
            }
        }
        out
    }
}
