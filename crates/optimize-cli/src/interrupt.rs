//! Route Ctrl-C through the interactive session so terminal guards can unwind.
use std::io;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

static INTERRUPTED: AtomicBool = AtomicBool::new(false);

pub struct Interrupts(tokio::task::JoinHandle<()>);

impl Interrupts {
    pub fn install() -> io::Result<Self> {
        INTERRUPTED.store(false, Ordering::Relaxed);
        #[cfg(unix)]
        let task = {
            use tokio::signal::unix::{signal, SignalKind};
            // Register before the prompt/request starts, not on the first await.
            let mut signals = signal(SignalKind::interrupt())?;
            tokio::spawn(async move {
                while signals.recv().await.is_some() {
                    INTERRUPTED.store(true, Ordering::Relaxed);
                }
            })
        };
        #[cfg(not(unix))]
        let task = tokio::spawn(async {
            while tokio::signal::ctrl_c().await.is_ok() {
                INTERRUPTED.store(true, Ordering::Relaxed);
            }
        });
        Ok(Self(task))
    }
}

impl Drop for Interrupts {
    fn drop(&mut self) {
        self.0.abort();
    }
}

pub fn take() -> bool {
    INTERRUPTED.swap(false, Ordering::Relaxed)
}

pub async fn cancelled() {
    loop {
        if take() {
            return;
        }
        tokio::time::sleep(Duration::from_millis(25)).await;
    }
}
