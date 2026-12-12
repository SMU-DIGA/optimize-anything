//! Lightweight resource measurements for the `oa` process itself.
//!
//! CPU time and resident memory exclude provider subprocesses and remote servers.
//! CPU percentages use one logical core as 100%, so multithreaded work can exceed
//! 100%. Unavailable measurements remain `None` instead of appearing as zero.

use std::time::{Duration, Instant};

#[derive(Clone, Debug)]
pub struct ResourceSample {
    /// Average CPU usage since the previous successful sample; first sample is None.
    pub cpu_percent: Option<f64>,
    /// Current resident set size, in bytes.
    pub resident_bytes: Option<u64>,
    /// OS-reported maximum resident set size over this process's lifetime.
    pub peak_resident_bytes: Option<u64>,
    /// Cumulative user + system CPU time over this process's lifetime, in seconds.
    pub cpu_seconds: Option<f64>,
    /// Wall time since this monitor was created, using a monotonic clock.
    pub elapsed: Duration,
}

pub struct ResourceMonitor {
    started: Instant,
    previous_cpu: Option<(Instant, f64)>,
}

impl ResourceMonitor {
    pub fn new() -> Self {
        Self {
            started: Instant::now(),
            previous_cpu: None,
        }
    }

    pub fn sample(&mut self) -> ResourceSample {
        let usage = read_process_usage();
        let now = Instant::now();
        let cpu_percent = self.previous_cpu.and_then(|(previous_at, previous)| {
            interval_cpu_percent(
                previous,
                usage.cpu_seconds?,
                now.duration_since(previous_at),
            )
        });
        // A failed read invalidates the baseline. The next successful sample
        // establishes a new one rather than presenting a stale CPU interval.
        self.previous_cpu = usage.cpu_seconds.map(|seconds| (now, seconds));
        ResourceSample {
            cpu_percent,
            resident_bytes: usage.resident_bytes,
            peak_resident_bytes: usage.peak_resident_bytes,
            cpu_seconds: usage.cpu_seconds,
            elapsed: now.duration_since(self.started),
        }
    }
}

impl Default for ResourceMonitor {
    fn default() -> Self {
        Self::new()
    }
}

fn interval_cpu_percent(previous: f64, current: f64, wall_time: Duration) -> Option<f64> {
    if !previous.is_finite()
        || !current.is_finite()
        || previous < 0.0
        || current < previous
        || wall_time.is_zero()
    {
        return None;
    }
    let percent = (current - previous) / wall_time.as_secs_f64() * 100.0;
    percent.is_finite().then_some(percent)
}

#[derive(Default)]
struct ProcessUsage {
    cpu_seconds: Option<f64>,
    resident_bytes: Option<u64>,
    peak_resident_bytes: Option<u64>,
}

#[cfg(unix)]
fn read_process_usage() -> ProcessUsage {
    let (resident_bytes, resident_peak) = resident_memory();
    let mut result = ProcessUsage {
        resident_bytes,
        peak_resident_bytes: resident_peak,
        ..ProcessUsage::default()
    };
    let mut usage = std::mem::MaybeUninit::<libc::rusage>::uninit();
    // SAFETY: getrusage writes the complete rusage value on success, and we
    // inspect the initialized result only after checking its return value.
    if unsafe { libc::getrusage(libc::RUSAGE_SELF, usage.as_mut_ptr()) } == 0 {
        let usage = unsafe { usage.assume_init() };
        result.cpu_seconds = timeval_seconds(usage.ru_utime)
            .zip(timeval_seconds(usage.ru_stime))
            .map(|(user, system)| user + system);
        if result.peak_resident_bytes.is_none() {
            result.peak_resident_bytes = peak_rss_bytes(usage.ru_maxrss);
        }
    }
    result
}

#[cfg(not(unix))]
fn read_process_usage() -> ProcessUsage {
    ProcessUsage::default()
}

#[cfg(unix)]
fn timeval_seconds(time: libc::timeval) -> Option<f64> {
    if time.tv_sec < 0 || !(0..1_000_000).contains(&time.tv_usec) {
        return None;
    }
    Some(time.tv_sec as f64 + time.tv_usec as f64 / 1_000_000.0)
}

#[cfg(target_os = "macos")]
fn peak_rss_bytes(value: libc::c_long) -> Option<u64> {
    // Darwin's getrusage reports ru_maxrss in bytes.
    u64::try_from(value).ok()
}

#[cfg(target_os = "linux")]
fn peak_rss_bytes(value: libc::c_long) -> Option<u64> {
    // Linux's getrusage reports ru_maxrss in KiB.
    u64::try_from(value).ok()?.checked_mul(1024)
}

#[cfg(all(unix, not(any(target_os = "macos", target_os = "linux"))))]
fn peak_rss_bytes(_value: libc::c_long) -> Option<u64> {
    None
}

#[cfg(target_os = "macos")]
fn resident_memory() -> (Option<u64>, Option<u64>) {
    let mut info = std::mem::MaybeUninit::<libc::mach_task_basic_info>::uninit();
    let mut count = libc::MACH_TASK_BASIC_INFO_COUNT;
    // SAFETY: the flavor, pointer type and word count refer to the same Mach
    // structure. mach_task_self returns a borrowed self-task port; no port is
    // acquired or leaked. The result is read only after a complete success.
    // libc retains this ABI but recommends a separate Mach crate. Keep the
    // existing dependency for these two calls instead of adding another crate.
    #[allow(deprecated)]
    let status = unsafe {
        libc::task_info(
            libc::mach_task_self(),
            libc::MACH_TASK_BASIC_INFO,
            info.as_mut_ptr().cast(),
            &mut count,
        )
    };
    if status != libc::KERN_SUCCESS || count < libc::MACH_TASK_BASIC_INFO_COUNT {
        return (None, None);
    }
    let info = unsafe { info.assume_init() };
    (Some(info.resident_size), Some(info.resident_size_max))
}

#[cfg(target_os = "linux")]
fn resident_memory() -> (Option<u64>, Option<u64>) {
    // Reading this small procfs record needs no process enumeration or child
    // process. If procfs is unavailable, preserve the unavailable value.
    let resident = std::fs::read_to_string("/proc/self/statm")
        .ok()
        .and_then(|statm| {
            // SAFETY: sysconf takes a constant selector and has no pointer arguments.
            let page_size = u64::try_from(unsafe { libc::sysconf(libc::_SC_PAGESIZE) }).ok()?;
            resident_from_statm(&statm, page_size)
        });
    (resident, None)
}

#[cfg(all(unix, not(any(target_os = "macos", target_os = "linux"))))]
fn resident_memory() -> (Option<u64>, Option<u64>) {
    (None, None)
}

#[cfg(any(target_os = "linux", test))]
fn resident_from_statm(statm: &str, page_size: u64) -> Option<u64> {
    if page_size == 0 {
        return None;
    }
    // statm is: virtual-pages resident-pages shared-pages ...
    statm
        .split_whitespace()
        .nth(1)?
        .parse::<u64>()
        .ok()?
        .checked_mul(page_size)
}

pub fn format_bytes(bytes: u64) -> String {
    if bytes < 1024 {
        return format!("{bytes} B");
    }
    let units = ["KiB", "MiB", "GiB", "TiB", "PiB", "EiB"];
    let mut value = bytes as f64 / 1024.0;
    let mut index = 0;
    while value >= 1024.0 && index < units.len() - 1 {
        value /= 1024.0;
        index += 1;
    }
    format!("{value:.1} {}", units[index])
}

pub fn format_duration(duration: Duration) -> String {
    if !duration.is_zero() && duration < Duration::from_millis(1) {
        "<1 ms".into()
    } else if duration < Duration::from_secs(1) {
        format!("{} ms", duration.as_millis())
    } else if duration < Duration::from_secs(60) {
        format!("{:.1}s", duration.as_secs_f64())
    } else if duration < Duration::from_secs(3600) {
        format!(
            "{}m {:02}s",
            duration.as_secs() / 60,
            duration.as_secs() % 60
        )
    } else {
        format!(
            "{}h {:02}m {:02}s",
            duration.as_secs() / 3600,
            duration.as_secs() / 60 % 60,
            duration.as_secs() % 60
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cpu_is_an_interval_rate_and_multicore_can_exceed_one_hundred_percent() {
        assert_eq!(
            interval_cpu_percent(10.0, 10.25, Duration::from_secs(1)),
            Some(25.0)
        );
        assert_eq!(
            interval_cpu_percent(10.0, 11.5, Duration::from_millis(500)),
            Some(300.0)
        );
        assert_eq!(
            interval_cpu_percent(10.0, 10.0, Duration::from_secs(1)),
            Some(0.0)
        );
    }

    #[test]
    fn invalid_cpu_intervals_are_unavailable() {
        assert_eq!(interval_cpu_percent(1.0, 2.0, Duration::ZERO), None);
        assert_eq!(interval_cpu_percent(2.0, 1.0, Duration::from_secs(1)), None);
        assert_eq!(
            interval_cpu_percent(-1.0, 1.0, Duration::from_secs(1)),
            None
        );
        assert_eq!(
            interval_cpu_percent(f64::NAN, 1.0, Duration::from_secs(1)),
            None
        );
        assert_eq!(
            interval_cpu_percent(1.0, f64::INFINITY, Duration::from_secs(1)),
            None
        );
    }

    #[test]
    fn first_sample_never_invents_a_cpu_rate() {
        let mut monitor = ResourceMonitor::new();
        assert_eq!(monitor.sample().cpu_percent, None);
    }

    #[test]
    fn linux_statm_uses_resident_pages_and_checks_invalid_values() {
        assert_eq!(
            resident_from_statm("1000 25 10 1 0 0 0\n", 4096),
            Some(102_400)
        );
        assert_eq!(resident_from_statm("1000 0 0", 4096), Some(0));
        assert_eq!(resident_from_statm("1000", 4096), None);
        assert_eq!(resident_from_statm("1000 -1", 4096), None);
        assert_eq!(resident_from_statm("1000 unknown", 4096), None);
        assert_eq!(resident_from_statm("1000 25", 0), None);
        assert_eq!(
            resident_from_statm(&format!("1000 {}", u64::MAX), 4096),
            None
        );
    }

    #[test]
    fn resource_formatting_uses_explicit_units_and_handles_boundaries() {
        assert_eq!(format_bytes(0), "0 B");
        assert_eq!(format_bytes(1023), "1023 B");
        assert_eq!(format_bytes(1024), "1.0 KiB");
        assert_eq!(format_bytes(1_572_864), "1.5 MiB");
        assert_eq!(format_bytes(u64::MAX), "16.0 EiB");
        assert_eq!(format_duration(Duration::ZERO), "0 ms");
        assert_eq!(format_duration(Duration::from_nanos(1)), "<1 ms");
        assert_eq!(format_duration(Duration::from_micros(999)), "<1 ms");
        assert_eq!(format_duration(Duration::from_millis(1)), "1 ms");
        assert_eq!(format_duration(Duration::from_millis(125)), "125 ms");
        assert_eq!(format_duration(Duration::from_millis(1250)), "1.2s");
        assert_eq!(format_duration(Duration::from_secs(60)), "1m 00s");
        assert_eq!(format_duration(Duration::from_secs(3661)), "1h 01m 01s");
    }

    #[cfg(unix)]
    #[test]
    fn cpu_timeval_uses_microseconds_and_rejects_invalid_kernel_values() {
        assert_eq!(
            timeval_seconds(libc::timeval {
                tv_sec: 2,
                tv_usec: 250_000
            }),
            Some(2.25)
        );
        assert_eq!(
            timeval_seconds(libc::timeval {
                tv_sec: -1,
                tv_usec: 0
            }),
            None
        );
        assert_eq!(
            timeval_seconds(libc::timeval {
                tv_sec: 0,
                tv_usec: 1_000_000
            }),
            None
        );
    }
}
