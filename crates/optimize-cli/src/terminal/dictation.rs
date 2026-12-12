use super::{byte_ready, clean, escape_sequence, read_byte, Terminal};
use crate::voice::{Dictation, Phase, LIMIT};
use std::io;
use std::time::{Duration, Instant};

pub(super) struct Notice {
    pub status: String,
    pub hint: String,
}

impl Notice {
    fn new(status: impl Into<String>, hint: impl Into<String>) -> Self {
        Self {
            status: status.into(),
            hint: hint.into(),
        }
    }

    fn progress(phase: Phase) -> Self {
        match phase {
            Phase::Starting => Self::new("正在打开麦克风", "Esc 取消 · 首次使用请允许麦克风权限"),
            Phase::Recording(start) => Self::new(
                format!(
                    "录音中 · Esc 取消 · {} / {} 秒",
                    start.elapsed().as_secs(),
                    LIMIT.as_secs()
                ),
                "F8/Enter 发给 Codex 转写",
            ),
            Phase::Recorded => Self::new("录音已停止 · Esc 丢弃", "F8/Enter 发给 Codex 转写"),
            Phase::Transcribing => Self::new("Codex 转写中", "Esc 取消 · 转写完成后可编辑"),
        }
    }
}

impl Terminal {
    pub(super) async fn dictate(
        &self,
        buffer: &mut Vec<char>,
        cursor: &mut usize,
    ) -> io::Result<Notice> {
        let job = Dictation::new();
        let work = job.run();
        tokio::pin!(work);
        let mut next_draw = Instant::now();
        let mut pasting = false;
        let mut result: Option<Result<String, String>> = None;
        loop {
            // Consume input queued during capture/transcription before returning
            // to the composer. A repeated stop key must never submit the draft.
            let mut cancel = crate::interrupt::take();
            while !cancel && byte_ready(0)? {
                match read_byte()? {
                    None => cancel = true,
                    Some(27) => match escape_sequence()?.as_str() {
                        "[200~" => pasting = true,
                        "[201~" => pasting = false,
                        "" if !pasting => cancel = true,
                        "[19~" if !pasting => job.finish(),
                        _ => {}
                    },
                    Some(3 | 4) if !pasting => cancel = true,
                    Some(b'\r' | b'\n') if !pasting => job.finish(),
                    _ => {}
                }
            }
            if cancel {
                return Ok(Notice::new("语音输入已取消", "原草稿已保留 · F8 重新录音"));
            }
            if let Some(result) = result {
                return Ok(
                    match result.and_then(|text| insert_transcript(buffer, cursor, &text)) {
                        Ok(()) => Notice::new(
                            "已填入草稿，请核对数字和单位",
                            "←→ 编辑 · Enter 提交 · F8 继续口述",
                        ),
                        Err(message) => Notice::new("转写失败，原草稿已保留", message),
                    },
                );
            }
            if Instant::now() >= next_draw {
                self.redraw(
                    "",
                    buffer,
                    *cursor,
                    Some(&Notice::progress(job.phase.get())),
                )?;
                next_draw = Instant::now() + Duration::from_millis(200);
            }
            tokio::select! {
                value = &mut work => result = Some(value),
                _ = tokio::time::sleep(Duration::from_millis(40)) => {}
            }
        }
    }
}

fn insert_transcript(buffer: &mut Vec<char>, cursor: &mut usize, text: &str) -> Result<(), String> {
    let bytes = buffer.iter().map(|ch| ch.len_utf8()).sum::<usize>() + text.len();
    if bytes > prototype_server::MODEL_TEXT_LIMIT {
        return Err("合并后超过单条消息上限，请分段口述。".into());
    }
    let text = clean(text);
    let text = text.trim();
    if text.is_empty() {
        return Err("没有听清录音，请再说一次。".into());
    }
    if buffer[..*cursor]
        .iter()
        .copied()
        .chain(text.chars())
        .find(|ch| !ch.is_whitespace())
        == Some('/')
    {
        return Err("语音不能执行命令，请用键盘输入斜杠命令。".into());
    }
    buffer.splice(*cursor..*cursor, text.chars());
    *cursor += text.chars().count();
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn transcript_is_plain_text_and_preserves_unicode_cursor() {
        let mut buffer = vec!['花', '元'];
        let mut cursor = 1;
        insert_transcript(&mut buffer, &mut cursor, "不超过\n600\u{202e}").unwrap();
        assert_eq!(buffer.iter().collect::<String>(), "花不超过 600元");
        assert_eq!(cursor, 8);
    }

    #[test]
    fn invalid_voice_input_preserves_the_whole_draft() {
        let mut buffer = vec![' ', '甲'];
        let mut cursor = 1;
        let oversized = "a".repeat(prototype_server::MODEL_TEXT_LIMIT - 3);
        for text in ["\u{202e}/new", " \t ", &oversized] {
            assert!(insert_transcript(&mut buffer, &mut cursor, text).is_err());
            assert_eq!(buffer, [' ', '甲']);
            assert_eq!(cursor, 1);
        }
    }
}
