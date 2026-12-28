//! One explicitly requested recording. The editor owns this future so cancelling
//! it drops the active recorder or Codex process before deleting its scratch dir.
mod codex;
#[cfg(target_os = "macos")]
mod macos;

use std::cell::Cell;
use std::fs;
use std::os::unix::fs::DirBuilderExt;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tokio::io::AsyncReadExt;
use tokio::process::Command;
use tokio::sync::Notify;
use tokio::time::timeout;

pub const LIMIT: Duration = Duration::from_secs(60);
const SAMPLE_RATE: u32 = 16_000;
const PCM_LIMIT: usize = SAMPLE_RATE as usize * 2 * LIMIT.as_secs() as usize;

#[derive(Clone, Copy)]
pub enum Phase {
    Starting,
    Recording(Instant),
    Recorded,
    Transcribing,
}

pub struct Dictation {
    pub phase: Cell<Phase>,
    stop: Notify,
}

impl Dictation {
    pub fn new() -> Self {
        Self {
            phase: Cell::new(Phase::Starting),
            stop: Notify::new(),
        }
    }

    pub fn finish(&self) {
        if matches!(self.phase.get(), Phase::Recording(_) | Phase::Recorded) {
            self.stop.notify_one();
        }
    }

    pub async fn run(&self) -> Result<String, String> {
        let directory = Scratch::new().map_err(|_| "无法创建私有录音目录。")?;
        let path = directory.0.join("recording.wav");
        let confirmed = self.capture(&path).await?;
        // Never upload automatically when a time or size limit stops the mic.
        if !confirmed {
            self.phase.set(Phase::Recorded);
            self.stop.notified().await;
        }
        let size = fs::metadata(&path).map_err(|_| "未能读取录音。")?.len();
        if size < 6_400 {
            return Err("录音过短，请再说一次。".into());
        }
        if size > (PCM_LIMIT + 64 * 1024) as u64 {
            return Err("录音过长，请分段口述。".into());
        }
        self.phase.set(Phase::Transcribing);
        if let Some(program) = std::env::var_os("OA_VOICE_TRANSCRIBER") {
            return timeout(Duration::from_secs(90), own(Path::new(&program), &path))
                .await
                .map_err(|_| "转写程序超时，请缩短录音或检查 OA_VOICE_TRANSCRIBER。")?;
        }
        timeout(Duration::from_secs(90), codex::transcribe(&path))
            .await
            .map_err(|_| "Codex 转写超时，请检查网络或缩短录音。")?
    }

    async fn capture(&self, path: &Path) -> Result<bool, String> {
        if let Some(program) = std::env::var_os("OA_VOICE_RECORDER") {
            if !Path::new(&program).is_absolute() {
                return Err("OA_VOICE_RECORDER 需要指向录音程序的绝对路径。".into());
            }
            return self.pcm(Command::new(program), path).await;
        }
        #[cfg(target_os = "macos")]
        {
            let recorder = timeout(Duration::from_secs(60), macos::start(path))
                .await
                .map_err(|_| "等待麦克风授权超时。")??;
            self.phase.set(Phase::Recording(Instant::now()));
            let confirmed = timeout(LIMIT, self.stop.notified()).await.is_ok();
            recorder.stop()?;
            Ok(confirmed)
        }
        #[cfg(not(target_os = "macos"))]
        {
            let mut command = Command::new("arecord");
            command.args(["-q", "-t", "raw", "-f", "S16_LE", "-r", "16000", "-c", "1"]);
            self.pcm(command, path).await
        }
    }

    // Linux arecord and custom recorders stream signed 16-bit mono PCM. Keep
    // the buffer bounded even if a misconfigured recorder sends data too fast.
    async fn pcm(&self, mut command: Command, path: &Path) -> Result<bool, String> {
        let mut child = command
            .process_group(0)
            .kill_on_drop(true)
            .env_remove("LLM_API_KEY")
            .env_remove("OPENAI_API_KEY")
            .env_remove("CODEX_API_KEY")
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "无法启动录音程序，请检查 OA_VOICE_RECORDER 或安装 arecord。")?;
        let _group = child.id().map(ProcessGroup);
        let mut output = child
            .stdout
            .take()
            .ok_or("未打开录音流。")?
            .take(PCM_LIMIT as u64);
        let mut samples = Vec::with_capacity(8192);
        let error = "无法读取录音，请检查麦克风和录音程序。";
        if timeout(Duration::from_secs(8), output.read_buf(&mut samples))
            .await
            .map_err(|_| "等待录音设备超时。")?
            .map_err(|_| error)?
            == 0
        {
            return Err(error.into());
        }
        self.phase.set(Phase::Recording(Instant::now()));
        let confirmed = tokio::select! {
            _ = self.stop.notified() => true,
            _ = tokio::time::sleep(LIMIT) => false,
            result = output.read_to_end(&mut samples) => {
                result.map_err(|_| error)?;
                if samples.len() < PCM_LIMIT && !timeout(Duration::from_secs(1), child.wait())
                    .await.map_err(|_| error)?.map_err(|_| error)?.success() {
                    return Err(error.into());
                }
                false
            }
        };
        samples.truncate(samples.len() & !1);
        fs::write(path, wave(&samples)).map_err(|_| "无法保存临时录音。")?;
        Ok(confirmed)
    }
}

/// A program of the user's choice, for example an offline one. It gets the path of the WAV file as
/// its only argument and prints the transcript as UTF-8 text.
async fn own(program: &Path, wav: &Path) -> Result<String, String> {
    const TEXT_LIMIT: u64 = 64 * 1024;
    if !program.is_absolute() {
        return Err("OA_VOICE_TRANSCRIBER 需要指向转写程序的绝对路径。".into());
    }
    let mut child = Command::new(program)
        .arg(wav)
        .process_group(0)
        .kill_on_drop(true)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "无法启动转写程序，请检查 OA_VOICE_TRANSCRIBER。")?;
    let _group = child.id().map(ProcessGroup);
    let mut bytes = Vec::new();
    let output = child.stdout.take().ok_or("未打开转写结果。")?;
    output
        .take(TEXT_LIMIT + 1)
        .read_to_end(&mut bytes)
        .await
        .map_err(|_| "无法读取转写结果。")?;
    if bytes.len() as u64 > TEXT_LIMIT {
        return Err("转写结果过长。".into());
    }
    let status = child.wait().await.map_err(|_| "转写程序异常退出。")?;
    if !status.success() {
        return Err("转写程序未能完成转写。".into());
    }
    let text = String::from_utf8(bytes).map_err(|_| "转写结果不是 UTF-8 文本。")?;
    let text = text.trim();
    if text.is_empty() {
        return Err("没有听清录音，请再说一次。".into());
    }
    if text.chars().any(|c| c.is_control() && !c.is_whitespace()) {
        return Err("转写结果含有控制字符。".into());
    }
    Ok(text.to_owned())
}

fn wave(samples: &[u8]) -> Vec<u8> {
    let len = samples.len() as u32;
    let mut wav = Vec::with_capacity(44 + samples.len());
    wav.extend_from_slice(b"RIFF");
    wav.extend_from_slice(&(36 + len).to_le_bytes());
    wav.extend_from_slice(b"WAVEfmt \x10\0\0\0\x01\0\x01\0");
    wav.extend_from_slice(&SAMPLE_RATE.to_le_bytes());
    wav.extend_from_slice(&(SAMPLE_RATE * 2).to_le_bytes());
    wav.extend_from_slice(b"\x02\0\x10\0data");
    wav.extend_from_slice(&len.to_le_bytes());
    wav.extend_from_slice(samples);
    wav
}

struct Scratch(PathBuf);

impl Scratch {
    fn new() -> std::io::Result<Self> {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        let path = std::env::temp_dir()
            .canonicalize()?
            .join(format!("oa-voice-{}-{nonce}", std::process::id()));
        fs::DirBuilder::new().mode(0o700).create(&path)?;
        Ok(Self(path))
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

struct ProcessGroup(u32);

impl Drop for ProcessGroup {
    fn drop(&mut self) {
        // SAFETY: the child was spawned as leader of its own process group.
        unsafe {
            libc::kill(-(self.0 as libc::pid_t), libc::SIGKILL);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::PermissionsExt;

    #[tokio::test]
    async fn own_transcriber_gets_the_file_and_failures_are_reported() {
        let dir = Scratch::new().unwrap();
        let program = |name: &str, body: &str| {
            let path = dir.0.join(name);
            fs::write(&path, format!("#!/bin/sh\n{body}\n")).unwrap();
            fs::set_permissions(&path, fs::Permissions::from_mode(0o700)).unwrap();
            path
        };
        let wav = dir.0.join("clip.wav");
        fs::write(&wav, "四个客户").unwrap();
        let good = program("good", "cat \"$1\"; echo");
        assert_eq!(own(&good, &wav).await.unwrap(), "四个客户");
        for body in ["exit 3", "echo text; exit 1", "echo", "printf 'a\\033[2J'"] {
            assert!(own(&program("bad", body), &wav).await.is_err(), "{body}");
        }
        assert!(own(Path::new("relative"), &wav).await.is_err());
    }
}
