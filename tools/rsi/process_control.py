"""Bounded local jobs with explicit ownership of each child process group.

Every job starts a new session. An adapter therefore owns its Codex/Cargo group,
never the runner's group. The runner gives a managed adapter a short TERM cleanup
window; the adapter immediately kills its own group on cancellation. Forced
termination of the supervisor itself, or children deliberately detaching into
other sessions, requires an external process/container supervisor.
"""
from contextlib import contextmanager
import os
import signal
import subprocess
import threading
import time


class Cancelled(BaseException):
    """Cancellation must escape ordinary candidate rejection/continuation."""

    def __init__(self, signum):
        self.signum = signum
        self.exit_code = 128 + signum
        super().__init__(f'cancelled by {signal.Signals(signum).name}')


@contextmanager
def cancellation_signals():
    """Restore the embedding application's handlers when a job finishes."""
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError('managed RSI jobs must run in the main thread')
    previous = {}
    state = {'launching': False, 'pending': None}

    def cancel(signum, _frame):
        if state['launching']:
            state['pending'] = signum
            return
        raise Cancelled(signum)

    try:
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous[signum] = signal.signal(signum, cancel)
        yield state
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


@contextmanager
def uninterrupted_cleanup():
    # Repeated Ctrl-C/TERM must not interrupt reaping a group already owned here.
    previous = {signum: signal.signal(signum, signal.SIG_IGN)
                for signum in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def stop_group(process, grace):
    if os.name != 'posix':
        if process.poll() is None:
            process.kill()
        return

    def send(signum):
        try:
            # start_new_session makes this PID the group leader. Never signal
            # our own group or a group inferred from an untrusted child report.
            os.killpg(process.pid, signum)
            return True
        except ProcessLookupError:
            return False

    if grace > 0 and send(signal.SIGTERM):
        deadline = time.monotonic() + grace
        while time.monotonic() < deadline:
            process.poll()  # Reap an exited leader so it cannot keep the group alive.
            if not send(0):
                return
            time.sleep(0.01)
    send(signal.SIGKILL)


def run_bounded(command, *, cwd, timeout, stdout, stderr, limit,
                input_data=None, env=None, cleanup_grace=0.0):
    """Stream at most `limit` bytes per output file and reap owned descendants.

    Passing the same file for stdout/stderr merges them under one limit. Pipe
    readers retain only a fixed-size chunk; no unbounded communicate() buffer or
    unbounded direct child writes to log files are permitted. Deadline includes
    input delivery and process execution; cleanup has its own short grace bound.
    """
    process = None
    workers = []
    watcher = None
    finished = threading.Event()
    overflow = threading.Event()
    io_failures = []
    failure = []
    start = time.perf_counter()

    def drain(pipe, destination):
        written = 0
        try:
            with pipe:
                while chunk := pipe.read(65536):
                    available = max(0, limit - written)
                    if available:
                        saved = chunk[:available]
                        destination.write(saved)
                        written += len(saved)
                    if written >= limit:
                        overflow.set()
                    # Discard excess bytes until the owner terminates the group.
        except OSError as error:
            io_failures.append(error)

    def feed(pipe):
        try:
            with pipe:
                if input_data:
                    pipe.write(input_data)
        except BrokenPipeError:
            pass
        except OSError as error:
            io_failures.append(error)

    def monitor():
        while not finished.wait(0.01):
            if overflow.is_set():
                failure.append(f'process output exceeded {limit} bytes')
            elif io_failures:
                failure.append(f'process stream failed: {io_failures[0]}')
            elif time.perf_counter() - start >= timeout:
                failure.append(f'timeout after {timeout}s')
            else:
                continue
            stop_group(process, cleanup_grace)
            return

    with cancellation_signals() as cancellation:
        try:
            # Deliver a pending cancellation only after Popen has returned and
            # its group is recorded. Do not block OS signals around Popen: a
            # blocked mask would also be inherited by the child after exec.
            cancellation['launching'] = True
            process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT if stdout is stderr else subprocess.PIPE,
                                       env=env, start_new_session=True)
            cancellation['launching'] = False
            if cancellation['pending'] is not None:
                raise Cancelled(cancellation['pending'])
            streams = [(process.stdout, stdout)]
            if process.stderr is not None:
                streams.append((process.stderr, stderr))
            for pipe, destination in streams:
                worker = threading.Thread(target=drain, args=(pipe, destination), daemon=True)
                workers.append(worker)
                worker.start()
            writer = threading.Thread(target=feed, args=(process.stdin,), daemon=True)
            workers.append(writer)
            writer.start()
            watcher = threading.Thread(target=monitor, daemon=True)
            watcher.start()
            # A blocking wait wakes when the child exits. Timed Popen.wait uses
            # polling sleeps, which would distort short solver latency samples.
            process.wait()
        finally:
            with uninterrupted_cleanup():
                finished.set()
                if watcher is not None and watcher.ident is not None:
                    watcher.join()
                if process is not None:
                    stop_group(process, cleanup_grace)
                    process.wait()
                    # Killing the entire owned group closes inherited pipes,
                    # including those left open after the leader exited.
                    for worker in workers:
                        if worker.ident is not None:
                            worker.join()
                    for pipe in (process.stdin, process.stdout, process.stderr):
                        if pipe is not None:
                            pipe.close()
        if failure:
            raise ValueError(failure[0])
        if overflow.is_set():
            raise ValueError(f'process output exceeded {limit} bytes')
        if io_failures:
            raise ValueError(f'process stream failed: {io_failures[0]}')
    return process.returncode, time.perf_counter() - start
