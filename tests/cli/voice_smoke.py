#!/usr/bin/env python3
"""Exercise voice drafts in both PTY editors using synthetic PCM and a fake app server."""

import os
from pathlib import Path
import signal
import sys
import tempfile
from unittest.mock import patch

if __package__:
    from .dashboard_smoke import wait_frame
    from .terminal_smoke import ROOT, TerminalSession, plain, require
else:
    from dashboard_smoke import wait_frame
    from terminal_smoke import ROOT, TerminalSession, plain, require


F8 = b"\x1b[19~"
FAKE = r'''#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys
import time
import wave

script = Path(__file__).resolve()
root = script.parent.parent
case = root / (root / "active").read_text()
(case / (script.name + ".pid")).write_text(str(os.getpid()))

if script.name == "recorder":
    assert len(sys.argv) == 1
    if case.name == "limit":
        sys.stdout.buffer.write(b"\xe8\x03" * (16000 * 60))
        sys.stdout.buffer.flush()
        time.sleep(15)
        sys.exit()
    for i in range(150):
        sys.stdout.buffer.write(b"\xe8\x03\x18\xfc" * 800)
        sys.stdout.buffer.flush()
        if i == 5:
            (case / "ready").touch()
        time.sleep(0.1)
    sys.exit()

assert "app-server" in sys.argv
responses = {
    "initialize": {"userAgent": "voice-smoke"},
    "account/read": {"account": {"type": "chatgpt"}},
    "model/list": {"data": [{"model": "voice-test", "inputModalities": ["text", "audio"],
                             "isDefault": True}]},
    "thread/start": {"thread": {"id": "thread-1"}, "modelProvider": "openai", "model": "voice-test"},
    "turn/start": {"turn": {"id": "turn-1"}},
}

def send(message):
    print(json.dumps(message), flush=True)

for line in sys.stdin:
    request = json.loads(line)
    method = request["method"]
    if method == "initialized":
        continue
    send({"id": request["id"], "result": responses[method]})
    if method != "turn/start":
        continue
    inputs = request["params"]["input"]
    path = next(item["path"] for item in inputs if item["type"] == "localAudio")
    assert Path(path).parent.stat().st_mode & 0o077 == 0
    with wave.open(path, "rb") as audio:
        assert (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) == (16000, 1, 2)
        assert any(audio.readframes(audio.getnframes()))
    (case / "audio.path").write_text(path)
    # Hold the turn until the test has observed the transcription UI or cancelled.
    deadline = time.monotonic() + 15
    while not (case / "release").exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    turn = {"id": "turn-1", "status": "completed", "items": []}
    if case.name == "failure":
        turn.update(status="failed", error={"message": "fixture failure"})
    else:
        text = "/new" if case.name == "command" else "乙"
        send({"method": "item/completed", "params": {
            "threadId": "thread-1", "turnId": "turn-1",
            "item": {"type": "agentMessage", "phase": "final_answer",
                     "text": json.dumps({"text": text})}}})
    send({"method": "turn/completed", "params": {"threadId": "thread-1", "turn": turn}})
'''


def start_editor(binary, root, inline):
    # Isolate PATH and HOME so neither the real Codex nor a recording utility is available.
    tools = root / "bin"
    tools.mkdir()
    (tools / "python3").symlink_to(sys.executable)
    for name in ("recorder", "codex"):
        program = tools / name
        program.write_text(FAKE, encoding="utf-8")
        program.chmod(0o700)
    env = {
        "PATH": str(tools), "HOME": str(root), "TMPDIR": str(root),
        "TERM": "xterm-256color", "OA_VOICE_RECORDER": str(tools / "recorder"),
    }
    with patch("terminal_smoke.provider_free_env", return_value=env):
        return TerminalSession(binary, root, columns=100, inline=inline, no_color=True)


def stopped(pid_file):
    try:
        os.kill(int(pid_file.read_text()), 0)
    except ProcessLookupError:
        return True
    return False


def exercise(terminal, name):
    root = terminal.directory
    case = root / name
    case.mkdir()
    (root / "active").write_text(name)
    count = terminal.prompt_count

    def expect(offset, label, draft=""):
        if terminal.inline:
            terminal.wait(lambda: all(text in plain(bytes(terminal.data[offset:]))
                                      for text in (label, draft)), f"waiting for {label} {draft}")
        else:
            frame = wait_frame(terminal, offset, label)
            require(draft in frame, f"{name} lost the draft {draft!r}")
        require(terminal.prompt_count == count, f"{name} submitted or restarted the prompt")

    offset = len(terminal.data)
    terminal.send("/vo\t\r" if name == "command" else F8)
    if name == "limit":
        expect(offset, "录音已停止", "甲丙")
        require(not (case / "codex.pid").exists(), "limit automatically started transcription")
    else:
        expect(offset, "录音中")
        terminal.wait((case / "ready").exists, "waiting for synthetic PCM")
    offset = len(terminal.data)
    if name in ("escape", "ctrl-c", "limit"):
        terminal.send(b"\x03" if name == "ctrl-c" else b"\x1b")
        expect(offset, "已取消", "甲丙")
        require(not (case / "codex.pid").exists(), "cancelled recording reached Codex")
    else:
        if name == "success":
            terminal.resize(40)
            expect(offset, "录音中", "甲丙")
            terminal.resize(120)
            offset = len(terminal.data)
        terminal.send(b"\r" if name == "success" else F8)
        expect(offset, "转写中")
        terminal.wait((case / "audio.path").exists, "waiting for a valid WAV in turn/start")
        offset = len(terminal.data)
        if name == "sigint":
            os.kill(terminal.process.pid, signal.SIGINT)
            expect(offset, "已取消", "甲丙")
        else:
            if name == "success":
                terminal.send(b"\r\n" + F8)
                terminal.pump(0.15)
                require(terminal.prompt_count == count, "stop keys submitted during transcription")
            (case / "release").touch()
            if name == "success":
                expect(offset, "请核对", "甲乙丙")
            else:
                expect(offset, "转写失败", "命令" if name == "command" else "甲丙")

    terminal.wait(lambda: all(stopped(p) for p in case.glob("*.pid")),
                  f"waiting for {name} child processes to exit")
    terminal.wait(lambda: not any(root.rglob("*.wav")), f"waiting for {name} audio cleanup")
    if (case / "audio.path").exists():
        require(not Path((case / "audio.path").read_text()).exists(), "transcription kept the WAV")
    require(terminal.prompt_count == count, f"{name} submitted input without confirmation")


def main():
    binary = Path(os.environ.get("OA_BIN", ROOT / "target/debug/optimize-anything")).resolve()
    for inline in (False, True):
        with tempfile.TemporaryDirectory(prefix="oa-voice-") as directory:
            terminal = start_editor(binary, Path(directory).resolve(), inline)
            try:
                terminal.wait_prompt(1)
                exercise(terminal, "command")
                terminal.submit("/save untouched.json")
                saved = terminal.saved("untouched.json")
                require(saved["model"] is not None and not saved["history"],
                        "a spoken slash command changed the session")
                terminal.send("甲丙\x1b[D")
                for name in ("escape", "ctrl-c", "limit", "sigint", "failure", "success"):
                    exercise(terminal, name)
                terminal.submit("丁")
                terminal.submit("/save reviewed.json")
                users = [m["content"] for m in terminal.saved("reviewed.json")["history"]
                         if m["role"] == "user"]
                require(users == ["甲乙丁丙"], f"expected one edited voice draft, got {users!r}")
                terminal.finish()
                print("PASS: reviewed voice drafts and cleanup in", "inline" if inline else "dashboard")
            finally:
                terminal.close()


if __name__ == "__main__":
    main()
