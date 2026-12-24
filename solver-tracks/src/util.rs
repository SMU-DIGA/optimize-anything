//! Shared deadline and random numbers. No scenario code belongs here.
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

#[derive(Clone, Copy, Debug)]
pub struct Clock {
    start: Instant,
    end: Instant,
    stop: Option<&'static AtomicBool>,
}

impl Clock {
    pub fn new(seconds: f64) -> Self {
        let start = Instant::now();
        Self { start, end: start + Duration::from_secs_f64(seconds.clamp(0.0, 1e6)), stop: None }
    }
    /// The time is also over once the flag is set.
    pub fn until(self, stop: &'static AtomicBool) -> Self {
        Self { stop: Some(stop), ..self }
    }
    fn stopped(&self) -> bool {
        self.stop.is_some_and(|s| s.load(Ordering::Relaxed))
    }
    pub fn elapsed(&self) -> f64 {
        self.start.elapsed().as_secs_f64()
    }
    pub fn left(&self) -> f64 {
        if self.stopped() { 0.0 } else { self.end.saturating_duration_since(Instant::now()).as_secs_f64() }
    }
    pub fn over(&self) -> bool {
        Instant::now() >= self.end || self.stopped()
    }
    pub fn limit(&self) -> f64 {
        (self.end - self.start).as_secs_f64()
    }
    /// A deadline after `share` of the time that is left now, same start.
    pub fn slice(&self, share: f64) -> Self {
        let left = self.left() * share.clamp(0.0, 1.0);
        Self { end: Instant::now() + Duration::from_secs_f64(left), ..*self }
    }
}

/// SplitMix64. Equal seeds give equal runs up to the deadline.
#[derive(Clone, Debug)]
pub struct Rng(u64);

impl Rng {
    pub fn new(seed: u64) -> Self {
        Self(seed ^ 0x6a09_e667_f3bc_c909)
    }
    pub fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }
    /// Uniform in `0..n`. `n` must be positive.
    pub fn below(&mut self, n: usize) -> usize {
        ((u128::from(self.next_u64()) * n as u128) >> 64) as usize
    }
    /// Uniform in `[0, 1)`.
    pub fn unit(&mut self) -> f64 {
        (self.next_u64() >> 11) as f64 / (1u64 << 53) as f64
    }
    /// Standard normal, Box–Muller.
    pub fn normal(&mut self) -> f64 {
        let u = 1.0 - self.unit();
        (-2.0 * u.ln()).sqrt() * (std::f64::consts::TAU * self.unit()).cos()
    }
    pub fn shuffle<T>(&mut self, items: &mut [T]) {
        for i in (1..items.len()).rev() {
            items.swap(i, self.below(i + 1));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn random_ranges() {
        let mut r = Rng::new(1);
        let mut seen = [0usize; 7];
        for _ in 0..7000 {
            seen[r.below(7)] += 1;
            assert!((0.0..1.0).contains(&r.unit()));
        }
        assert!(seen.iter().all(|&k| k > 800), "{seen:?}");
        let mean = (0..20_000).map(|_| r.normal()).sum::<f64>() / 20_000.0;
        assert!(mean.abs() < 0.05);
    }

    #[test]
    fn a_flag_ends_every_slice() {
        static STOP: AtomicBool = AtomicBool::new(false);
        let c = Clock::new(10.0).until(&STOP);
        let part = c.slice(0.5);
        assert!(!part.over());
        STOP.store(true, Ordering::Relaxed);
        assert!(part.over() && c.over() && c.left() == 0.0 && c.slice(1.0).left() == 0.0);
    }

    #[test]
    fn slices_end_no_later() {
        let c = Clock::new(10.0);
        assert!(c.slice(0.5).left() <= 5.0 && c.slice(2.0).left() <= 10.0);
    }
}
