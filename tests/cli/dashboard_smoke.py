#!/usr/bin/env python3
"""Drive the dashboard through a real PTY; provider cancellation uses localhost only.

Build: cargo build --locked -p optimize-cli --bin optimize-anything
Run: python3 tests/cli/dashboard_smoke.py
Optional: OA_BIN=/absolute/path/to/binary OA_DASHBOARD_LOG=/tmp/dashboard.txt

Screens are reconstructed from complete positioned frames. Assertions therefore
cannot pass because stale model or result text remains earlier in the transcript.
"""
import os
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import termios
import threading
import time
from unittest.mock import patch

if __package__:
    from .terminal_smoke import TerminalSession, ROOT, SGR, cell_width, plain, provider_free_env, require
else:
    from terminal_smoke import TerminalSession, ROOT, SGR, cell_width, plain, provider_free_env, require


FRAME_START = b"\x1b[1;1H"
POSITIONED_ROW = re.compile(r"\x1b\[(\d+);1H([^\x1b]*)\x1b\[K")
CURSOR_POSITION = re.compile(rb"\x1b\[(\d+);(\d+)H")


def snapshot(terminal, offset=0):
    """Return the latest complete frame in the selected stream segment."""
    chunks = bytes(terminal.data[offset:]).split(FRAME_START)
    for chunk in reversed(chunks[1:]):
        frame = FRAME_START + chunk
        text = SGR.sub(b"", frame).decode("utf-8", errors="replace")
        rows = {}
        for row, content in POSITIONED_ROW.findall(text):
            rows[int(row)] = content
        # A resize can leave a complete old frame queued in the PTY. The
        # canvas reserves the last column, so its first row identifies width.
        if (len(rows) == terminal.rows
                and cell_width(rows.get(1, "")) == terminal.columns - 1
                and all(row in rows for row in range(1, terminal.rows + 1))):
            return [rows[row] for row in range(1, terminal.rows + 1)], frame
    return None


def wait_frame(terminal, offset=0, contains=None):
    def ready():
        current = snapshot(terminal, offset)
        return current is not None and (contains is None or contains in "\n".join(current[0]))
    terminal.wait(ready, f"waiting for dashboard frame containing {contains!r}")
    current = snapshot(terminal, offset)
    require(current is not None, "dashboard frame disappeared")
    rows, data = current
    for row in rows:
        require(cell_width(row) < terminal.columns,
                f"dashboard row overflows {terminal.columns} columns: {row!r}")
        require("\ufffd" not in row, "dashboard rendered damaged UTF-8")
    for row, column in CURSOR_POSITION.findall(data):
        require(1 <= int(row) <= terminal.rows and 1 <= int(column) <= terminal.columns,
                f"dashboard positioned cursor outside {terminal.columns}×{terminal.rows}")
    return "\n".join(rows)


def navigate(terminal, keys, contains):
    offset, count = len(terminal.data), terminal.prompt_count
    terminal.send(keys)
    frame = wait_frame(terminal, offset, contains)
    require(terminal.prompt_count == count, "view navigation restarted or submitted input")
    require(terminal.data.count(b"\x1b[?1049h") == 1,
            "view navigation reentered the alternate screen")
    require(b"\x1b[?1049l" not in terminal.data,
            "view navigation left the alternate screen")
    return frame


def dashboard_checks(terminal):
    terminal.wait_prompt(1)
    opening = wait_frame(terminal, contains="每日产量规划")
    require("Optimize Anything" in opening, "dashboard branding missing")
    require(terminal.data.count(b"\x1b[?1049h") == 1, "default mode is not full-screen")

    for keys, marker in [
        (b"\x1bOP", "把目标变成"),
        (b"\x1bOQ", "决策变量"),
        (b"\x1bOR", "尚无当前模型的结果"),
        (b"\x1bOS", "正确性依据"),
        (b"\x1b[15~", "对话"),
        (b"\x1b[17~", "PgUp / PgDn"),
    ]:
        navigate(terminal, keys, marker)
    navigate(terminal, b"\t", "把目标变成")
    navigate(terminal, b"\x1b[Z", "PgUp / PgDn")

    # Scrolling changes the actual visible body, without submitting a command.
    before = snapshot(terminal)[0][7:terminal.rows - 6]
    navigate(terminal, b"\x1b[6~", "Ctrl-A/E")
    after = snapshot(terminal)[0][7:terminal.rows - 6]
    require(before != after, "PgDn did not scroll the help body")
    navigate(terminal, b"\x1b[5~", "PgUp / PgDn")

    # File output is the authority for Chinese cursor editing and history.
    terminal.send("/save 预算甲丙.json")
    terminal.send(b"\x1b[D" * 5 + b"\x7f")
    terminal.send("乙")
    terminal.send(b"\x1b[C" * 5)
    terminal.submit()
    require(terminal.saved("预算甲乙.json")["model"]["name"] == "每日产量规划",
            "Chinese input editing changed the model")
    terminal.send("/save 恢复草稿.json")
    navigate(terminal, b"\x1b[A", "预算甲乙.json")
    terminal.send(b"\x1b[B")
    terminal.submit()
    terminal.saved("恢复草稿.json")

    terminal.submit("/solve")
    solved = wait_frame(terminal, contains="已核验最优方案")
    require(re.search(r"目标值\s+9(?:\D|$)", solved), "dashboard objective is not 9")
    evidence = navigate(terminal, b"\x1bOS", "形式化实现证明")
    require("此会话尚未执行" in evidence, "dashboard falsely presents formal verification as executed")
    require("Rust 实现尚未形式化证明" in evidence,
            "dashboard hides the unproved Rust implementation boundary")
    terminal.submit("/export solved.json")
    bundle = terminal.saved("solved.json")
    require(bundle["certificate"]["primal"] == ["1", "3"], "dashboard exported the wrong solution")
    checked = subprocess.run(
        [terminal.process.args[0], "verify", str(terminal.directory / "solved.json"), "--json"],
        capture_output=True, text=True, timeout=10, check=True,
    )
    require(json.loads(checked.stdout)["accepted"] is True, "exported result was not independently verified")

    # Viewing the current model keeps its result. Reloading identical model data
    # creates a fresh session, which has no result or evidence until /solve.
    terminal.submit("/model")
    navigate(terminal, b"\x1bOR", "已核验最优方案")
    terminal.submit("/load 预算甲乙.json")
    navigate(terminal, b"\x1bOR", "尚无当前模型的结果")
    navigate(terminal, b"\x1bOS", "求解后这里会显示实际核验项目")
    terminal.submit("/solve")
    wait_frame(terminal, contains="已核验最优方案")

    # Keep a long CJK draft while changing both width and height, including the
    # compact layout where almost all screen space belongs to the input area.
    for columns, rows in ((40, 32), (100, 32), (120, 32), (40, 12), (100, 32)):
        filename = f"窗口中文{columns}x{rows}.json"
        terminal.send("/save " + filename)
        terminal.pump(0.05)
        offset, count = len(terminal.data), terminal.prompt_count
        terminal.resize(columns, rows)
        frame = wait_frame(terminal, offset)
        require("›" in frame, "resize hid the active input prompt")
        require(terminal.prompt_count == count, "resize submitted or restarted input")
        terminal.submit()
        terminal.saved(filename)

    terminal.submit("/new")
    empty_model = navigate(terminal, b"\x1bOQ", "还没有模型")
    require("每日产量规划" not in empty_model, "/new retained old model on screen")
    empty_result = navigate(terminal, b"\x1bOR", "尚无当前模型的结果")
    require("已核验最优方案" not in empty_result, "/new retained old verified result on screen")
    terminal.submit("/save empty.json")
    saved = terminal.saved("empty.json")
    require(saved["model"] is None and saved["revisions"] == [],
            "/new did not clear authoritative session state")
    terminal.submit("/export stale.json")
    require(not (terminal.directory / "stale.json").exists(), "/new allowed exporting a stale result")
    terminal.resize(80, 24)
    terminal.submit("/guide")
    wait_frame(terminal, contains="你现在拿不准的是哪件事")
    terminal.submit("周末排班总觉得不合理")
    wait_frame(terminal, contains="忙时缺人")
    terminal.submit("忙时一直没人接单")
    wait_frame(terminal, contains="每班至少几个人")
    terminal.submit("/save notes.json")
    terminal.submit("/new")
    terminal.submit("/load notes.json")
    wait_frame(terminal, contains="每班至少几个人")
    terminal.submit("每班至少两人")
    wait_frame(terminal, contains="现有排班表")
    navigate(terminal, b"\x1b[15~", "现有排班表")
    require(b"\x1b[?1049l" not in terminal.data,
            "dashboard left full-screen between command turns")


def no_color_checks(terminal):
    terminal.wait_prompt(1)
    wait_frame(terminal, contains="每日产量规划")
    terminal.submit("/solve")
    wait_frame(terminal, contains="已核验最优方案")
    evidence = navigate(terminal, b"\x1bOS", "此会话尚未执行")
    require("形式化实现证明" in evidence, "no-color evidence view lost its proof status")
    require(not SGR.search(terminal.data), "--no-color emitted SGR style codes")


class BlockedLocalProvider:
    """Hold HTTP requests until cleanup; never contact an external model service."""

    def __init__(self):
        self.release = threading.Event()
        self.requests = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                size = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(min(size, 128 * 1024))
                owner.requests.append({
                    "path": self.path,
                    "authorization": self.headers.get("Authorization"),
                    "body": json.loads(body),
                })
                owner.release.wait(15)
                try:
                    self.send_response(503)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                except (BrokenPipeError, ConnectionResetError):
                    pass  # Dropping the provider future should close this connection.

            def log_message(self, *_args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True,
        )

    def __enter__(self):
        self.thread.start()
        env = provider_free_env()
        env.update({
            "LLM_BASE_URL": f"http://127.0.0.1:{self.server.server_port}/v1",
            "LLM_MODEL": "local-cancellation-test",
            "LLM_API_KEY": "local-test-key",
            "NO_PROXY": "127.0.0.1,localhost",
            "no_proxy": "127.0.0.1,localhost",
        })
        self.env = env
        return self

    def __exit__(self, *_args):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


def provider_cancellation_checks(binary, directory, *, inline):
    with BlockedLocalProvider() as provider:
        with patch("terminal_smoke.provider_free_env", return_value=provider.env):
            terminal = TerminalSession(binary, directory, columns=100, inline=inline)
        try:
            terminal.wait_prompt(1)
            instruction = "请保持原模型，等待取消测试。"
            for request_count, command in ((1, instruction), (2, "/retry")):
                count = terminal.prompt_count
                terminal.send(command + "\r")
                terminal.wait(lambda: len(provider.requests) >= request_count,
                              "waiting for the blocked localhost provider request")
                request = provider.requests[-1]
                require(request["path"] == "/v1/chat/completions", "unexpected mock endpoint")
                require(request["authorization"] == "Bearer local-test-key",
                        "mock request did not use its isolated dummy credential")
                require(request["body"]["model"] == "local-cancellation-test",
                        "mock request selected an unexpected provider model")
                # TerminalSession's child has its own session, but the PTY is not
                # assigned as its controlling terminal. Send the OS signal that
                # real canonical-mode Ctrl-C produces, instead of relying on VINTR.
                os.kill(terminal.process.pid, signal.SIGINT)
                terminal.wait_prompt(count + 1)
                require(not provider.release.is_set(),
                        "provider completed before the cancellation assertion")
                if not inline:
                    require(terminal.data.count(b"\x1b[?1049h") == 1,
                            "cancellation reentered the alternate screen")
                    require(b"\x1b[?1049l" not in terminal.data,
                            "cancellation tore down the dashboard")

            filename = "cancel-inline.json" if inline else "cancel-dashboard.json"
            terminal.submit("/save " + filename)
            saved = terminal.saved(filename)
            require(saved["model"]["name"] == "每日产量规划",
                    "cancellation replaced the previous model")
            require(saved["pending"] is True, "cancellation lost the pending requirement")
            require(saved["history"] == [{"role": "user", "content": instruction}],
                    "cancel/retry lost or duplicated the user turn, or accepted a stale answer")
            require(len(saved["revisions"]) == 1, "cancellation committed a model revision")
            terminal.finish()
            return bytes(terminal.data)
        finally:
            terminal.close()


def cli_provider_cancellation_checks(binary, directory, *, oversized_output=False):
    """A fake CLI and its child stop on cancellation or the streaming output cap."""
    fixture = Path(directory).resolve() / ("fake-claude-output" if oversized_output else "fake-cli-provider")
    bin_directory = fixture / "bin"
    runs = fixture / "runs"
    bin_directory.mkdir(parents=True)
    runs.mkdir()
    provider = "claude" if oversized_output else "codex"
    fake = bin_directory / provider
    fake.write_text('''#!/usr/bin/env python3
import json
import os
from pathlib import Path
import subprocess
import sys
import time

root = Path(os.environ["OA_FAKE_PROVIDER_ROOT"])
child_mode = "--heartbeat-child" in sys.argv
name = "grandchild" if child_mode else "provider"
pid_file = root / (name + ".pid.tmp")
pid_file.write_text(str(os.getpid()))
pid_file.replace(root / (name + ".pid"))
child = None
if not child_mode:
    sys.stdin.read()  # Consume the real adapter's request, but never invoke a model.
    child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--heartbeat-child"])
    ready = root / "ready.tmp"
    ready.write_text(json.dumps({"cwd": str(Path.cwd()), "pid": os.getpid(),
                                "pgid": os.getpgrp(), "child": child.pid}))
    ready.replace(root / "ready.json")
deadline = time.monotonic() + 15
while not (root / "stop").exists() and time.monotonic() < deadline:
    temporary = root / (name + ".heartbeat.tmp")
    temporary.write_text(str(time.monotonic_ns()))
    temporary.replace(root / (name + ".heartbeat"))
    if not child_mode and (root / "flood").exists():
        sys.stdout.buffer.write(b"x" * (256 * 1024 + 1))
        sys.stdout.buffer.flush()
        (root / "flood").unlink()
        deadline = time.monotonic() + 15
        # Continue working until the deadline. A post-exit size check must not
        # pass the test's shorter deadline; the reader must stop us immediately.
    time.sleep(0.04)
if child is not None:
    try:
        child.wait(timeout=1)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait(timeout=1)
''', encoding="utf-8")
    fake.chmod(0o700)
    env = provider_free_env()
    env.pop("OA_KEEP_AGENT_RUNS", None)
    env.update({
        "OA_AGENT": provider,
        "OA_AGENT_RUNS_DIR": str(runs),
        "OA_AGENT_TIMEOUT_SECONDS": "10",
        "OA_FAKE_PROVIDER_ROOT": str(fixture),
        "PATH": str(bin_directory) + os.pathsep + env.get("PATH", ""),
    })
    with patch("terminal_smoke.provider_free_env", return_value=env):
        terminal = TerminalSession(binary, directory, columns=100, inline=False)
    ready = None
    try:
        terminal.wait_prompt(1)
        count = terminal.prompt_count
        terminal.send("请等待本地假 CLI 取消测试。\r")
        heartbeats = [fixture / (name + ".heartbeat") for name in ("provider", "grandchild")]
        terminal.wait(lambda: (fixture / "ready.json").exists() and all(p.exists() for p in heartbeats),
                      "waiting for fake CLI provider and grandchild heartbeats")
        ready = json.loads((fixture / "ready.json").read_text())
        request_directory = Path(ready["cwd"])
        require(request_directory.parent == runs, "fake CLI used an unexpected request directory")
        require((request_directory / "request.txt").is_file(), "request fixture did not reach the CLI adapter")
        require((request_directory / "schema.json").is_file(), "schema fixture did not reach the CLI adapter")
        require(ready["pgid"] == ready["pid"] and ready["pgid"] != terminal.process.pid,
                "CLI provider did not receive its own process group")
        running = [path.read_bytes() for path in heartbeats]
        terminal.pump(0.15)
        require(all(path.read_bytes() != before for path, before in zip(heartbeats, running)),
                "both fake processes must be live before cancellation")

        if oversized_output:
            offset = len(terminal.data)
            started = time.monotonic()
            (fixture / "flood").touch()
            terminal.wait(lambda: terminal.prompt_count >= count + 1,
                          "waiting for immediate Claude output-limit rejection", timeout=4.5)
            require(time.monotonic() - started < 5,
                    "Claude output cap waited for the still-running process to exit")
        else:
            os.kill(terminal.process.pid, signal.SIGINT)
        terminal.wait_prompt(count + 1)
        if oversized_output:
            require("256 KiB" in plain(bytes(terminal.data[offset:])),
                    "oversized Claude output did not report the 256 KiB limit")
        terminal.wait(lambda: not request_directory.exists(), "waiting for cancelled request directory cleanup")
        require(list(runs.iterdir()) == [], "cancelled provider retained another request directory")
        terminal.pump(0.10)
        stopped = [path.read_bytes() for path in heartbeats]
        terminal.pump(0.25)
        require([path.read_bytes() for path in heartbeats] == stopped,
                "cancelled provider or grandchild is still running")
        # A killed grandchild may briefly remain a zombie; a PID existence check
        # would incorrectly classify that as a running provider. Heartbeats test work.
        require(b"\x1b[?1049l" not in terminal.data, "CLI cancellation tore down the dashboard")
        terminal.finish()
        return bytes(terminal.data)
    finally:
        # Release even a not-yet-recorded child, then kill only this fixture's
        # known PIDs/group. The fake also has its own bounded lifetime as a backstop.
        (fixture / "stop").touch()
        if ready is None and (fixture / "ready.json").exists():
            ready = json.loads((fixture / "ready.json").read_text())
        if ready and ready["pgid"] == ready["pid"] and ready["pgid"] not in (os.getpgrp(), terminal.process.pid):
            try:
                os.killpg(ready["pgid"], signal.SIGKILL)
            except ProcessLookupError:
                pass
        for name in ("grandchild", "provider"):
            path = fixture / (name + ".pid")
            if path.exists():
                try:
                    os.kill(int(path.read_text()), signal.SIGKILL)
                except ProcessLookupError:
                    pass
        terminal.close()


def cli_provider_output_limit_checks(binary, directory):
    return cli_provider_cancellation_checks(binary, directory, oversized_output=True)


def main():
    binary = Path(os.environ.get("OA_BIN", str(ROOT / "target/debug/optimize-anything"))).expanduser().resolve()
    require(binary.is_file(), f"Build the CLI first; missing {binary}")
    logs = []
    with tempfile.TemporaryDirectory(prefix="oa-dashboard-smoke-") as directory:
        for no_color in (False, True):
            terminal = TerminalSession(binary, directory, columns=100, inline=False, no_color=no_color)
            try:
                (no_color_checks if no_color else dashboard_checks)(terminal)
                terminal.finish(b"\x04" if no_color else "/quit\r")
                if no_color:
                    require(not SGR.search(terminal.data), "no-color exit emitted SGR codes")
                print("PASS: dashboard " + ("no-color, evidence, Ctrl-D, restoration" if no_color else
                      "navigation, scrolling, Chinese editing, solve, evidence, resize, /new, restoration"))
            finally:
                logs.append(("no-color" if no_color else "color", bytes(terminal.data)))
                terminal.close()
                if path := os.environ.get("OA_DASHBOARD_LOG"):
                    Path(path).expanduser().write_text("\n\n".join(
                        f"=== {mode} ===\n{plain(data)}" for mode, data in logs), encoding="utf-8")
        for inline in (False, True):
            data = provider_cancellation_checks(binary, directory, inline=inline)
            mode = "inline" if inline else "dashboard"
            logs.append((mode + "-provider-cancel", data))
            print(f"PASS: {mode} localhost provider cancellation, retry, state and restoration")
        logs.append(("fake-cli-provider-cancel", cli_provider_cancellation_checks(binary, directory)))
        print("PASS: fake CLI provider cancellation, grandchild termination, request cleanup and restoration")
        logs.append(("fake-claude-output-limit", cli_provider_output_limit_checks(binary, directory)))
        print("PASS: fake Claude streaming output cap, immediate rejection and process/request cleanup")
        if path := os.environ.get("OA_DASHBOARD_LOG"):
            Path(path).expanduser().write_text("\n\n".join(
                f"=== {mode} ===\n{plain(data)}" for mode, data in logs), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, termios.error, subprocess.SubprocessError, ValueError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        sys.exit(1)
