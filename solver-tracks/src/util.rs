//! Shared deadline and random numbers. No scenario code belongs here.
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::time::{Duration, Instant};

/// Seconds that a search gets in any case, and how many times as long as it took to its last better solution.
/// On 64 integer programs this kept all but 0.002 % of the value of runs of 16 seconds, in a sixth of the time.
const LEAST: f64 = 1.0;
const PATIENCE: f64 = 5.0;

#[derive(Clone, Copy, Debug)]
pub struct Clock {
    start: Instant,
    end: Instant,
    stop: Option<&'static AtomicBool>,
    /// Nanoseconds from the start to the last better solution, 0 before the first one.
    quiet: Option<&'static AtomicU64>,
}

impl Clock {
    pub fn new(seconds: f64) -> Self {
        let start = Instant::now();
        Self { start, end: start + Duration::from_secs_f64(seconds.clamp(0.0, 1e6)), stop: None, quiet: None }
    }
    /// The time is also over once the flag is set.
    pub fn until(self, stop: &'static AtomicBool) -> Self {
        Self { stop: Some(stop), ..self }
    }
    /// The time is also over when nothing better was found for long. A search that never calls `improved` is not affected.
    pub fn until_quiet(self) -> Self {
        Self { quiet: Some(Box::leak(Box::default())), ..self }
    }
    pub fn is_quiet(&self) -> bool {
        self.quiet.is_some()
    }
    /// Time for what follows a search that may have fallen silent: a share of the time so far, but at least a moment,
    /// and never past the limit. A request to stop still counts.
    pub fn after(&self, share: f64) -> Self {
        const MOMENT: f64 = 0.05;
        let used = self.elapsed();
        let seconds = (share * used).max(MOMENT).min(0.98 * self.limit() - used);
        Self { stop: self.stop, ..Self::new(seconds) }
    }
    pub fn improved(&self) {
        if let Some(last) = self.quiet {
            last.fetch_max(self.start.elapsed().as_nanos() as u64, Ordering::Relaxed);
        }
    }
    fn stopped(&self) -> bool {
        self.stop.is_some_and(|s| s.load(Ordering::Relaxed))
            || self.quiet.is_some_and(|last| {
                let last = last.load(Ordering::Relaxed) as f64 * 1e-9;
                last > 0.0 && self.elapsed() > LEAST.max(PATIENCE * last)
            })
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

/// Points in the plane whose distances come close to a matrix, by classical scaling (Torgerson 1952):
/// the two largest eigenvectors of the centred squares, found by repeated multiplication.
pub fn fitted(n: usize, weights: &[f64]) -> Result<Vec<[f64; 2]>, String> {
    if weights.len() != n * n || n > 2000 {
        return Err("The matrix of distances does not match DIMENSION, or has more than 2000 rows".into());
    }
    if (0..n).any(|i| (0..n).any(|j| {
        let d = weights[i * n + j];
        d.fract() != 0.0 || !(0.0..=1e8).contains(&d) || d != weights[j * n + i] || i == j && d != 0.0
    })) {
        return Err("Distances must be symmetric integers from 0 to 100000000 with zeros on the diagonal".into());
    }
    let mean: Vec<f64> = weights.chunks(n).map(|r| r.iter().map(|d| d * d).sum::<f64>() / n as f64).collect();
    let all = mean.iter().sum::<f64>() / n as f64;
    let mut form: Vec<f64> = (0..n * n).map(|k| -0.5 * (weights[k] * weights[k] - mean[k / n] - mean[k % n] + all)).collect();
    let (mut points, mut rng) = (vec![[0.0; 2]; n], Rng::new(1));
    for axis in 0..2 {
        let mut v: Vec<f64> = (0..n).map(|_| rng.unit() - 0.5).collect();
        let mut size = 0.0;
        for _ in 0..60 {
            let next: Vec<f64> = form.chunks(n).map(|r| r.iter().zip(&v).map(|(a, b)| a * b).sum()).collect();
            size = next.iter().map(|x| x * x).sum::<f64>().sqrt();
            if size < 1e-9 {
                break;
            }
            v = next.iter().map(|x| x / size).collect();
        }
        let value: f64 = form.chunks(n).zip(&v).map(|(r, a)| a * r.iter().zip(&v).map(|(x, b)| x * b).sum::<f64>()).sum();
        if size < 1e-9 || value <= 0.0 {
            break;
        }
        for i in 0..n {
            points[i][axis] = v[i] * value.sqrt();
            for j in 0..n {
                form[i * n + j] -= value * v[i] * v[j];
            }
        }
    }
    Ok(points)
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

#[cfg(test)]
mod quiet {
    use super::*;

    #[test]
    fn a_quiet_search_ends_and_one_without_news_does_not() {
        let start = Instant::now() - Duration::from_secs(10);
        let clock = Clock { start, end: start + Duration::from_secs(100), stop: None, quiet: None }.until_quiet();
        assert!(!clock.over());
        clock.quiet.unwrap().store(1_500_000_000, Ordering::Relaxed);
        assert!(clock.over() && clock.slice(0.5).over() && clock.left() == 0.0);
        clock.improved();
        assert!(!clock.over() && clock.left() > 80.0);
    }
}
