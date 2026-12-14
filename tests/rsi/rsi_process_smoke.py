#!/usr/bin/env python3
"""Local process fixtures only: no Rust builds, proof tools, or provider calls.

Exercise real POSIX groups, signals and bounded log files in both standalone and
nested runner/adapter arrangements. Run serially: python3 tests/rsi/rsi_process_smoke.py
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
LIMIT = 8 * 1024 * 1024


def running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A reparented zombie has exited; minimal Linux container init processes may
    # delay reaping it. macOS init normally reaps these before the polling bound.
    status = Path(f'/proc/{pid}/stat')
    try:
        if status.is_file() and status.read_text().split(') ', 1)[1].startswith('Z '):
            return False
    except FileNotFoundError:
        return False
    return True


@unittest.skipUnless(os.name == 'posix', 'RSI process-group support targets macOS/Linux')
class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='oa-rsi-process-')
        self.directory = Path(self.temporary.name)
        self.addCleanup(self.temporary.cleanup)
        self.processes = []
        self.addCleanup(self.cleanup)
        self.state = self.directory / 'state.json'
        self.log = self.directory / 'provider.log'
        self.provider = self.directory / 'provider.py'
        self.provider.write_text(r'''
import json, os, signal, subprocess, sys, time
from pathlib import Path
directory = Path(sys.argv[1])
mode = sys.argv[2]
signal.signal(signal.SIGTERM, signal.SIG_IGN)
ready = directory / 'leaf-ready'
leaf = subprocess.Popen([sys.executable, '-c',
    "import os,signal,sys,time; from pathlib import Path; "
    "signal.signal(signal.SIGTERM,signal.SIG_IGN); "
    "Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(60)", str(ready)])
deadline = time.monotonic() + 3
while not ready.exists():
    if time.monotonic() > deadline:
        raise RuntimeError('leaf did not start')
    time.sleep(.01)
state = directory / 'state.tmp'
state.write_text(json.dumps({'parent': os.getpid(), 'leaf': leaf.pid, 'group': os.getpgrp()}))
state.replace(directory / 'state.json')
if mode == 'exit':
    print('{}', flush=True)
    raise SystemExit(0)
if mode == 'flood':
    for _ in range(144):
        os.write(sys.stdout.fileno(), b'x' * 65536)
time.sleep(60)
''')

    def cleanup(self):
        # Fixtures record only groups created within this test. Cleanup also
        # runs on assertion failures, so a failed regression leaves no sleepers.
        if self.state.exists():
            group = json.loads(self.state.read_text())['group']
            if group != os.getpgrp():
                try:
                    os.killpg(group, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        for process in reversed(self.processes):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate(timeout=3)

    def probe(self, kind, *, timeout=30, mode='sleep', keyboard_interrupt=False):
        provider = [sys.executable, str(self.provider), str(self.directory), mode]
        path = self.directory / f'{kind}-probe.py'
        imports = (
            'import sys\nfrom pathlib import Path\n'
            f'sys.path.insert(0, {str(ROOT / "tools/rsi")!r})\n'
            'from process_control import Cancelled\n'
        )
        injection = ''
        if keyboard_interrupt:
            injection = f'''
import process_control
import time
OriginalPopen = process_control.subprocess.Popen
class InterruptedPopen(OriginalPopen):
    interrupted = False
    def wait(self, timeout=None):
        if not self.interrupted:
            deadline = time.monotonic() + 3
            while not Path({str(self.state)!r}).exists() and time.monotonic() < deadline:
                time.sleep(.01)
            self.interrupted = True
            raise KeyboardInterrupt()
        return super().wait(timeout=timeout)
process_control.subprocess.Popen = InterruptedPopen
'''
        if kind == 'adapter':
            call = (
                'from agent_propose import run_logged\n'
                f'run_logged({provider!r}, cwd=Path({str(self.directory)!r}), '
                f'log=Path({str(self.log)!r}), timeout={timeout!r})\n'
            )
        else:
            command = provider
            if kind == 'nested':
                command = [sys.executable, str(self.probe('adapter'))]
            call = (
                'from run import invoke\n'
                f'invoke({command!r}, cwd=Path({str(self.directory)!r}), timeout={timeout!r})\n'
            )
        path.write_text(imports + injection + 'try:\n' + ''.join('    ' + line + '\n' for line in call.splitlines()) +
                        'except Cancelled as error:\n'
                        '    print(str(error), file=sys.stderr)\n'
                        '    raise SystemExit(error.exit_code)\n'
                        'except KeyboardInterrupt:\n'
                        '    raise SystemExit(130)\n'
                        'except ValueError as error:\n'
                        '    print(str(error), file=sys.stderr)\n'
                        '    raise SystemExit(7)\n')
        return path

    def launch(self, path):
        process = subprocess.Popen([sys.executable, str(path)], cwd=self.directory,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, start_new_session=True)
        self.processes.append(process)
        deadline = time.monotonic() + 4
        while not self.state.exists():
            if process.poll() is not None:
                stdout, stderr = process.communicate()
                self.fail(f'probe exited before spawning its fixture: {stdout}\n{stderr}')
            if time.monotonic() >= deadline:
                self.fail('fixture did not become ready')
            time.sleep(.01)
        return process

    def assert_stopped(self):
        state = json.loads(self.state.read_text())
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if not any(running(state[key]) for key in ('parent', 'leaf')):
                return
            time.sleep(.02)
        self.fail(f'fixture processes survived cleanup: {state}')

    def check_cancel(self, kind, signum):
        process = self.launch(self.probe(kind))
        process.send_signal(signum)
        _, stderr = process.communicate(timeout=6)
        self.assertEqual(process.returncode, 128 + signum, stderr)
        self.assert_stopped()

    def test_runner_sigterm_reaps_owned_group(self):
        self.check_cancel('runner', signal.SIGTERM)

    def test_runner_sigint_reaps_owned_group(self):
        self.check_cancel('runner', signal.SIGINT)

    def test_keyboard_interrupt_reaps_owned_group(self):
        process = self.launch(self.probe('runner', keyboard_interrupt=True))
        _, stderr = process.communicate(timeout=6)
        self.assertEqual(process.returncode, 130, stderr)
        self.assert_stopped()

    def test_standalone_adapter_cancel_reaps_its_own_group(self):
        self.check_cancel('adapter', signal.SIGTERM)

    def test_standalone_adapter_timeout_reaps_term_ignoring_descendants(self):
        process = self.launch(self.probe('adapter', timeout=.5))
        _, stderr = process.communicate(timeout=5)
        self.assertEqual(process.returncode, 7, stderr)
        self.assertIn('timeout', stderr)
        self.assert_stopped()

    def test_adapter_caps_log_while_provider_is_still_running(self):
        process = self.launch(self.probe('adapter', mode='flood'))
        _, stderr = process.communicate(timeout=5)
        self.assertEqual(process.returncode, 7, stderr)
        self.assertIn('output exceeded', stderr)
        self.assertLessEqual(self.log.stat().st_size, LIMIT)
        self.assert_stopped()

    def test_nested_runner_cancel_reaches_adapter_owned_group(self):
        self.check_cancel('nested', signal.SIGTERM)

    def test_nested_runner_deadline_does_not_kill_its_parent(self):
        process = self.launch(self.probe('nested', timeout=.5))
        _, stderr = process.communicate(timeout=6)
        self.assertEqual(process.returncode, 7, stderr)
        self.assertIn('timeout', stderr)
        self.assert_stopped()

    def test_exited_group_leader_does_not_leave_a_background_child(self):
        process = self.launch(self.probe('runner', mode='exit'))
        _, stderr = process.communicate(timeout=6)
        self.assertEqual(process.returncode, 0, stderr)
        self.assert_stopped()


if __name__ == '__main__':
    unittest.main()
