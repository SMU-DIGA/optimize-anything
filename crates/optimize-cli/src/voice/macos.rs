use std::ffi::{c_char, c_int, c_void, CString};
use std::os::unix::ffi::OsStrExt;
use std::path::Path;
use std::ptr::NonNull;
use std::time::Duration;

extern "C" {
    fn oa_microphone_permission(prompt: bool) -> c_int;
    fn oa_microphone_start(path: *const c_char) -> *mut c_void;
    fn oa_microphone_stop(handle: *mut c_void) -> bool;
}

pub(super) struct Recorder(Option<NonNull<c_void>>);

pub(super) async fn start(path: &Path) -> Result<Recorder, String> {
    let path = CString::new(path.as_os_str().as_bytes()).map_err(|_| "录音文件路径无效。")?;
    let mut prompt = true;
    loop {
        // SAFETY: The permission callback retains no pointers or state from this task.
        match unsafe { oa_microphone_permission(prompt) } {
            1 => break,
            0 => {
                prompt = false;
                tokio::time::sleep(Duration::from_millis(100)).await;
            }
            -1 => {
                return Err("未获麦克风权限。请在「系统设置 → 隐私与安全性 → 麦克风」中允许当前终端访问麦克风后重试。".into())
            }
            _ => return Err("语音录制需要 macOS 10.14 或更高版本。".into()),
        }
    }
    // SAFETY: AVFoundation copies the path during this call and returns a retained handle.
    let handle = unsafe { oa_microphone_start(path.as_ptr()) };
    NonNull::new(handle)
        .map(|handle| Recorder(Some(handle)))
        .ok_or_else(|| "无法开始录音。请检查麦克风和系统声音输入设置。".into())
}

impl Recorder {
    pub(super) fn stop(mut self) -> Result<(), String> {
        self.finish()
    }

    fn finish(&mut self) -> Result<(), String> {
        if let Some(handle) = self.0.take() {
            // SAFETY: take() transfers the retained handle back to ARC exactly once.
            if !unsafe { oa_microphone_stop(handle.as_ptr()) } {
                return Err("录音已意外中断。请检查麦克风后重试。".into());
            }
        }
        Ok(())
    }
}

impl Drop for Recorder {
    fn drop(&mut self) {
        let _ = self.finish();
    }
}
