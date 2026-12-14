#!/usr/bin/env python3
"""Real terminal smoke test; standard-library Python, macOS/Linux, no provider.

Build first: cargo build --locked -p optimize-cli --bin oa
Run: python3 tests/cli/terminal_smoke.py
Optional: OA_BIN=/absolute/path/to/oa OA_TERMINAL_LOG=/tmp/oa-terminal.txt

This drives the actual line editor through a PTY. Session JSON is the authority
for input preservation; transcript checks cover semantic output, not exact art.
"""

import errno
import fcntl
import json
import os
from pathlib import Path
import re
import select
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unicodedata


ROOT = Path(__file__).resolve().parents[2]
PROMPT_READY = b"\x1b[?2004h"
CSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
OSC = re.compile(r"\x1b\][^\x07]*(?:\x07|\x1b\\)")
SGR = re.compile(rb"\x1b\[[0-9;]*m")
TIMEOUT = 8.0


def plain(data):
    text = data.decode("utf-8", errors="replace")
    return CSI.sub("", OSC.sub("", text)).replace("\r", "\n")


def cell_width(text):
    return sum(
        0 if unicodedata.combining(char) else
        2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        for char in text
        if not unicodedata.category(char).startswith("C")
    )


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def provider_free_env():
    env = dict(os.environ)
    for name in ("OA_AGENT", "OA_AGENT_MODEL", "LLM_BASE_URL", "LLM_MODEL",
                 "LLM_API_KEY", "NO_COLOR"):
        env.pop(name, None)
    env["TERM"] = "xterm-256color"
    return env


class TerminalSession:
    def __init__(self, binary, directory, *, no_color=False, columns=80, rows=32, inline=True):
        self.master, self.slave = os.openpty()
        self.original = termios.tcgetattr(self.slave)
        self.data = bytearray()
        self.inline = inline
        self.columns = columns
        self.rows = rows
        self.resize(columns)
        args = [str(binary), "--demo", "production"]
        if inline:
            args.append("--inline")
        if no_color:
            args.append("--no-color")
        self.process = subprocess.Popen(
            args, cwd=directory, env=provider_free_env(), stdin=self.slave,
            stdout=self.slave, stderr=self.slave, start_new_session=True,
            close_fds=True,
        )
        self.directory = Path(directory)

    def resize(self, columns, rows=None):
        self.columns = columns
        if rows is not None:
            self.rows = rows
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ,
                    struct.pack("HHHH", self.rows, columns, 0, 0))

    def read(self, timeout=0.1):
        ready, _, _ = select.select([self.master], [], [], timeout)
        if not ready:
            return
        try:
            chunk = os.read(self.master, 65536)
        except OSError as error:
            if error.errno == errno.EIO:
                return
            raise
        self.data.extend(chunk)

    def pump(self, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.read(min(0.1, max(0, deadline - time.monotonic())))

    def wait(self, predicate, description, timeout=TIMEOUT):
        deadline = time.monotonic() + timeout
        while not predicate():
            if self.process.poll() is not None:
                self.pump(0.05)
                if predicate():
                    return
                raise AssertionError(
                    f"oa exited {self.process.returncode} while {description}\n"
                    + plain(bytes(self.data[-5000:]))
                )
            if time.monotonic() >= deadline:
                raise AssertionError(
                    f"Timed out {description}\n" + plain(bytes(self.data[-5000:]))
                )
            self.read(0.1)

    @property
    def prompt_count(self):
        return self.data.count(PROMPT_READY)

    def wait_prompt(self, count):
        self.wait(lambda: self.prompt_count >= count, "waiting for input prompt")
        self.pump(0.05)
        require(not termios.tcgetattr(self.slave)[3] & termios.ICANON,
                "interactive prompt did not enter raw input mode")

    def send(self, data):
        if isinstance(data, str):
            data = data.encode("utf-8")
        while data:
            written = os.write(self.master, data)
            data = data[written:]

    def submit(self, text=""):
        offset, count = len(self.data), self.prompt_count
        self.send(text + "\r")
        self.wait_prompt(count + 1)
        return plain(bytes(self.data[offset:]))

    def saved(self, filename):
        path = self.directory / filename
        require(path.exists(), f"input editing did not preserve path: {filename!r}")
        return json.loads(path.read_text())

    def finish(self, data="/quit\r"):
        self.send(data)
        self.wait(lambda: self.process.poll() is not None, "waiting for clean exit")
        self.pump(0.05)
        require(self.process.returncode == 0,
                f"oa exited with {self.process.returncode}")
        restored = termios.tcgetattr(self.slave)
        expected = list(self.original)
        if sys.platform == "darwin":
            # macOS may set PENDIN to retype pending input when canonical mode
            # returns. This kernel bookkeeping bit is not an editor setting.
            pendin = getattr(termios, "PENDIN", 0)
            restored[3] &= ~pendin
            expected[3] &= ~pendin
        require(restored == expected,
                "terminal settings were not restored on exit")
        require(b"\x1b[?2004l" in self.data,
                "bracketed paste mode was not disabled")
        if self.inline:
            require(b"\x1b[?1049h" not in self.data,
                    "inline terminal unexpectedly switched to an alternate screen")
        else:
            require(self.data.count(b"\x1b[?1049h") == 1,
                    "dashboard should enter the alternate screen exactly once")
            require(self.data.count(b"\x1b[?1049l") == 1,
                    "dashboard should restore the original screen exactly once")
            require(b"\x1b[?25h" in self.data,
                    "dashboard did not restore cursor visibility")
        require(b"\x1b[3J" not in self.data,
                "terminal unexpectedly erased shell scrollback")

    def close(self):
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGTERM)
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait(timeout=2)
        try:
            termios.tcsetattr(self.slave, termios.TCSANOW, self.original)
        finally:
            os.close(self.master)
            os.close(self.slave)


def check_solution(output):
    require("已核验最优方案" in output, "solver did not report verified optimality")
    require(re.search(r"目标值\s+9(?:\D|$)", output),
            "production objective is not 9")


def check_resources(output):
    require("资源占用" in output, "resource report is missing")
    for name in ("每日处理量", "设备运行时间"):
        require(name in output, f"missing actual model constraint: {name}")
    # Exact activity/limit formatting is deliberately checked semantically.
    require(re.search(r"4\s*(?:/|／|≤|<=)\s*(?:上限\s*)?4", output),
            "production throughput must use 4 of 4")
    require(re.search(r"5\s*(?:/|／|≤|<=)\s*(?:上限\s*)?5", output),
            "production machine time must use 5 of 5")


def check_width(output, columns, view):
    # Leave the terminal's last cell unused: filling it can trigger autowrap
    # and invalidate the composer's cursor movement on the following repaint.
    for line in output.splitlines():
        require(cell_width(line) < columns,
                f"{view} overflows {columns} columns: {line!r}")


def visual_checks(terminal):
    terminal.wait_prompt(1)
    opening = plain(bytes(terminal.data))
    require("Optimize Anything" in opening, "banner missing")
    for text in ("每日产量规划", "甲产量", "乙产量", "每日处理量", "设备运行时间"):
        require(text in opening, f"initial model omitted {text!r}")
    check_width(opening, terminal.columns, "banner and initial model")

    model = terminal.submit("/model")
    for text in ("每日产量规划", "甲产量", "乙产量", "每日处理量", "设备运行时间"):
        require(text in model, f"model view omitted {text!r}")
    check_width(model, terminal.columns, "model")

    solved = terminal.submit("/solve")
    check_solution(solved)
    check_resources(solved)
    for text in ("甲产量", "乙产量"):
        require(text in solved, f"solution view omitted {text!r}")
    check_width(solved, terminal.columns, "result")

    resources = terminal.submit("/resources")
    check_resources(resources)
    check_width(resources, terminal.columns, "resources")

    status = terminal.submit("/status")
    require("运行状态" in status and "CPU" in status and "RSS" in status,
            "status view omitted process measurements")
    check_width(status, terminal.columns, "status")


def interactive_checks(terminal):
    terminal.wait_prompt(1)
    require("Optimize Anything" in plain(bytes(terminal.data)), "banner missing")

    # Replace one CJK character in the middle, move right, and commit a real
    # command. A valid saved session proves UTF-8 survived cursor operations.
    terminal.send("/save 预算甲丙.json")
    terminal.send(b"\x1b[D" * 5 + b"\x7f")
    terminal.send("乙")
    terminal.send(b"\x1b[C" * 5)
    terminal.submit()
    require(terminal.saved("预算甲乙.json")["model"]["name"] == "每日产量规划",
            "Chinese editing changed the active model")

    # Up recalls the prior command; down must preserve the unfinished draft.
    terminal.send("/save 恢复草稿.json")
    offset = len(terminal.data)
    terminal.send(b"\x1b[A")
    terminal.pump(0.1)
    require("预算甲乙.json" in plain(bytes(terminal.data[offset:])),
            "Up did not recall input history")
    terminal.send(b"\x1b[B")
    terminal.submit()
    terminal.saved("恢复草稿.json")

    terminal.send("丢弃这段输入")
    count = terminal.prompt_count
    terminal.send(b"\x03")
    terminal.wait_prompt(count + 1)

    # Newlines inside bracketed paste must not execute /solve or submit text.
    pasted = "增加限制：\n甲至少生产 2 吨。"
    count = terminal.prompt_count
    terminal.send("\x1b[200~" + pasted + "\x1b[201~")
    terminal.pump(0.35)
    require(terminal.prompt_count == count, "multiline paste submitted without Enter")
    terminal.submit()
    terminal.submit("/save pasted.json")
    saved = terminal.saved("pasted.json")
    users = [entry["content"] for entry in saved["history"] if entry["role"] == "user"]
    require(users == [pasted], "pasted multiline input was altered or Ctrl-C submitted text")
    require(saved["pending"] is True, "template must not invent a revised model")
    terminal.submit("/undo")

    # An idle repaint after ioctl must preserve the active editing buffer.
    for columns in (40, 120, 80):
        filename = f"窗口调整保留中文宽度{columns}.json"
        terminal.send("/save " + filename)
        terminal.pump(0.1)
        offset, count = len(terminal.data), terminal.prompt_count
        terminal.resize(columns)
        terminal.wait(lambda: len(terminal.data) > offset,
                      f"waiting for idle repaint at width {columns}", timeout=3)
        terminal.pump(0.15)
        repaint = plain(bytes(terminal.data[offset:]))
        require(terminal.prompt_count == count, "resize submitted or restarted the prompt")
        require("›" in repaint, "idle resize did not repaint the input row")
        check_width(repaint, columns, "dynamic row")
        terminal.submit()
        terminal.saved(filename)

    solved = terminal.submit("/solve")
    check_solution(solved)
    check_resources(solved)

    # /res has a single completion, so this exercises Tab as well as reprint.
    resources = terminal.submit("/res\t")
    check_resources(resources)
    require("未知命令" not in resources, "Tab completion did not select /resources")

    status = terminal.submit("/status")
    require("运行状态" in status and "CPU" in status and "RSS" in status,
            "process status must expose CPU and resident memory")
    require(re.search(r"\d+(?:\.\d+)?\s*(?:MiB|MB|KiB)", status),
            "process status contains no measured memory value")
    require("oa" in status.lower() and "进程" in status,
            "resource measurements must identify their oa process scope")

    offset = len(terminal.data)
    terminal.submit("/clear")
    require(b"\x1b[2J" in terminal.data[offset:], "/clear did not clear the viewport")
    check_resources(terminal.submit("/resources"))
    terminal.finish()


def batch_check(binary, directory):
    output = subprocess.run(
        [str(binary), "solve", str(ROOT / "examples/production.json"), "--json"],
        cwd=directory, env=provider_free_env(), capture_output=True, timeout=15,
    )
    require(output.returncode == 0, output.stderr.decode(errors="replace"))
    require(b"\x1b" not in output.stdout, "redirected JSON contains terminal escapes")
    envelope = json.loads(output.stdout)
    require(envelope["result"]["objective"] == "9", "batch objective changed")
    require(envelope["verification"]["accepted"] is True, "batch proof was not accepted")


def main():
    binary = Path(os.environ.get("OA_BIN", str(ROOT / "target/debug/oa"))).expanduser().resolve()
    require(binary.is_file(), f"Build the CLI first: cargo build --locked -p optimize-cli --bin oa\nMissing: {binary}")
    transcripts = []
    try:
        with tempfile.TemporaryDirectory(prefix="oa-terminal-smoke-") as directory:
            terminal = TerminalSession(binary, directory)
            try:
                interactive_checks(terminal)
                print("PASS: Chinese editing, history, paste, resize, solve, resources, status, clear")
            finally:
                transcripts.append(("interactive, 80 → 40 → 120 → 80 columns", bytes(terminal.data)))
                terminal.close()

            for columns, no_color in ((40, False), (80, False), (120, False), (40, True)):
                terminal = TerminalSession(binary, directory, no_color=no_color, columns=columns)
                mode = "no-color" if no_color else "color"
                try:
                    visual_checks(terminal)
                    terminal.finish(b"\x04")
                    if no_color:
                        require(not SGR.search(terminal.data),
                                "--no-color emitted SGR color/style codes")
                    else:
                        require(SGR.search(terminal.data), "interactive views lost color")
                    print(f"PASS: {columns}-column {mode} views, Ctrl-D, terminal settings restored")
                finally:
                    transcripts.append((f"{mode}, {columns} columns", bytes(terminal.data)))
                    terminal.close()

            batch_check(binary, directory)
            print("PASS: redirected --json remains one valid verified result")
    finally:
        if path := os.environ.get("OA_TERMINAL_LOG"):
            Path(path).expanduser().write_text("\n\n".join(
                f"=== {name} ===\n{plain(data)}" for name, data in transcripts
            ), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, termios.error, subprocess.SubprocessError, ValueError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        sys.exit(1)
