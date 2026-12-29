"""Run one trusted executable under a private Linux child subreaper."""

from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
import selectors
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MAX_OUTPUT = 8 * 1024 * 1024
_POLL_INTERVAL = 0.025
_KILL_WAIT = 2.0
_CHUNK = 65536
_CHILDREN = Path("/proc/thread-self/children")
_PR_SET_PDEATHSIG = 1
_PR_SET_CHILD_SUBREAPER = 36


@dataclass(frozen=True)
class ProcessResult:
    returncode: int | None = None
    stdout: bytes = b""
    stderr: bytes = b""
    timed_out: bool = False
    overflow: bool = False
    cleanup_complete: bool = False
    adopted: int = 0
    stdin_complete: bool = False


def run_process(
    argv: Sequence[str],
    *,
    cwd: str | os.PathLike[str] | None,
    env: Mapping[str, str],
    stdin: bytes,
    timeout: float,
    grace_seconds: float,
    max_output: int = DEFAULT_MAX_OUTPUT,
) -> ProcessResult:
    """Capture a command and reap its descendants before returning.

    The output limit covers stdout and stderr together. A missing return code
    means the command's status is unknown. A false cleanup flag means that
    isolation was unavailable or the supervisor could not confirm cleanup.
    """
    if isinstance(argv, (str, bytes)) or not argv:
        raise ValueError("argv must contain an executable")
    if not math.isfinite(timeout) or timeout < 0:
        raise ValueError("timeout must be finite and nonnegative")
    if not math.isfinite(grace_seconds) or grace_seconds < 0:
        raise ValueError("grace_seconds must be finite and nonnegative")
    if not isinstance(max_output, int) or max_output < 0:
        raise ValueError("max_output must be a nonnegative integer")
    if sys.platform != "linux" or not sys.executable:
        return ProcessResult()

    # The helper receives secrets and prompt bytes on a private pipe. Its
    # interpreter does not load site hooks or inherit the job environment.
    request = {
        "argv": list(argv),
        "cwd": os.fspath(cwd) if cwd is not None else None,
        "env": dict(env),
        "stdin_size": len(stdin),
        "timeout": timeout,
        "grace_seconds": grace_seconds,
        "max_output": max_output,
        "parent": os.getpid(),
    }
    message = json.dumps(request).encode("ascii") + b"\n" + stdin
    try:
        worker = subprocess.Popen(
            [sys.executable, "-I", "-S", str(Path(__file__).resolve()), "--worker"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            bufsize=0, env={}, start_new_session=True,
        )
    except OSError:
        return ProcessResult()

    try:
        response, _ = worker.communicate(message)
    except BaseException:
        # Keep the subreaper alive while it cleans up. Closing the input also
        # releases it if the interruption arrived during the request write.
        worker.terminate()
        if worker.stdin is not None:
            worker.stdin.close()
        while True:
            try:
                worker.communicate()
                break
            except KeyboardInterrupt:
                continue
        raise

    if worker.returncode != 0:
        return ProcessResult()
    header, separator, output = response.partition(b"\n")
    if not separator:
        return ProcessResult()
    try:
        fields = json.loads(header)
        stdout_size = fields.pop("stdout_size")
        if not 0 <= stdout_size <= len(output) <= max_output:
            return ProcessResult()
        return ProcessResult(
            stdout=output[:stdout_size], stderr=output[stdout_size:], **fields,
        )
    except (ValueError, KeyError, TypeError):
        return ProcessResult()


def _reap(process: subprocess.Popen[bytes]) -> tuple[bool, int]:
    """Report whether waitpid saw no children, and count reaped adoptees."""
    adopted = 0
    # Keep a process that rapidly creates orphans from starving I/O and timers.
    for _ in range(128):
        try:
            pid, status = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            return True, adopted
        if not pid:
            break
        if pid == process.pid:
            process.returncode = os.waitstatus_to_exitcode(status)
        else:
            adopted += 1
    return False, adopted


def _signal(pid: int, sig: signal.Signals) -> None:
    with suppress(ProcessLookupError, PermissionError):
        os.kill(pid, sig)


def _stop(
    process: subprocess.Popen[bytes],
    grace_seconds: float,
    pump: Callable[[float], object],
) -> tuple[bool, int]:
    children_gone, adopted = _reap(process)
    for sig, duration in ((signal.SIGINT, grace_seconds), (signal.SIGKILL, _KILL_WAIT)):
        if children_gone:
            break
        group = process.pid if process.returncode is None else None
        if group is not None:
            # The unreaped leader reserves the group ID. Never signal that ID
            # after waitpid may have made it available to an unrelated job.
            _signal(-group, sig)
        signaled: set[int] = set()
        deadline = time.monotonic() + duration
        while True:
            # Detached descendants become direct children as their parents
            # die. Repeat the sweep until waitpid confirms there are none.
            try:
                children = _CHILDREN.read_text(encoding="ascii").split()
            except OSError:
                children = []
            for entry in children:
                pid = int(entry)
                if sig == signal.SIGINT:
                    if pid in signaled:
                        continue
                    signaled.add(pid)
                    with suppress(ProcessLookupError):
                        if group is not None and os.getpgid(pid) == group:
                            continue
                _signal(pid, sig)

            children_gone, reaped = _reap(process)
            adopted += reaped
            remaining = deadline - time.monotonic()
            if children_gone or remaining <= 0:
                break
            pump(min(_POLL_INTERVAL, remaining))
    return children_gone, adopted


def _collect(
    process: subprocess.Popen[bytes],
    stdin: bytes,
    *,
    timeout: float,
    grace_seconds: float,
    max_output: int,
    cancelled: Callable[[], bool],
) -> ProcessResult:
    assert process.stdin is not None and process.stdout is not None and process.stderr is not None
    captured = {"stdout": bytearray(), "stderr": bytearray()}
    pending = memoryview(stdin)
    write_failed = False
    remaining_output = max_output
    overflow = False
    timed_out = False
    adopted = 0
    deadline = time.monotonic() + timeout

    with selectors.DefaultSelector() as selector:
        def finish(stream) -> None:
            selector.unregister(stream)
            stream.close()

        def pump(wait: float) -> bool:
            nonlocal pending, remaining_output, overflow, write_failed
            events = selector.select(wait)
            for key, _ in events:
                try:
                    if key.data == "stdin":
                        try:
                            sent = os.write(key.fd, pending[:_CHUNK])
                        except BrokenPipeError:
                            write_failed = True
                            sent = len(pending)
                        pending = pending[sent:]
                        if not pending:
                            finish(key.fileobj)
                        continue

                    data = os.read(key.fd, _CHUNK)
                    if not data:
                        finish(key.fileobj)
                        continue
                    captured[key.data].extend(data[:remaining_output])
                    overflow |= len(data) > remaining_output
                    remaining_output = max(0, remaining_output - len(data))
                except BlockingIOError:
                    continue
            return bool(events)

        for name in ("stdin", "stdout", "stderr"):
            stream = getattr(process, name)
            if name == "stdin" and not pending:
                stream.close()
                continue
            os.set_blocking(stream.fileno(), False)
            interests = selectors.EVENT_WRITE if name == "stdin" else selectors.EVENT_READ
            selector.register(stream, interests, name)

        while True:
            _, reaped = _reap(process)
            adopted += reaped
            if process.returncode is not None or cancelled() or overflow:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            pump(min(_POLL_INTERVAL, remaining))

        if not process.stdin.closed:
            finish(process.stdin)
        cleanup_complete, reaped = _stop(process, grace_seconds, pump)
        adopted += reaped

        # A child may have passed a writer to an existing external service.
        # Drain what is ready without waiting for EOF on inherited pipes.
        drain_deadline = time.monotonic() + _POLL_INTERVAL
        while time.monotonic() < drain_deadline and pump(0):
            pass

    return ProcessResult(
        returncode=process.returncode, stdout=bytes(captured["stdout"]),
        stderr=bytes(captured["stderr"]), timed_out=timed_out,
        overflow=overflow, cleanup_complete=cleanup_complete, adopted=adopted,
        stdin_complete=not write_failed and not pending,
    )


def _execute(request: dict, stdin: bytes, cancelled: Callable[[], bool]) -> ProcessResult:
    try:
        process = subprocess.Popen(
            request["argv"], cwd=request["cwd"], env=request["env"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            bufsize=0, start_new_session=True,
        )
    except (OSError, ValueError):
        return ProcessResult(cleanup_complete=True)

    try:
        return _collect(
            process, stdin, timeout=request["timeout"],
            grace_seconds=request["grace_seconds"], max_output=request["max_output"],
            cancelled=cancelled,
        )
    except BaseException:
        _stop(process, 0, time.sleep)
        raise
    finally:
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None:
                stream.close()


def _worker() -> None:
    stop_requested = False

    def request_stop(_sig, _frame) -> None:
        nonlocal stop_requested
        stop_requested = True

    def cancelled() -> bool:
        return stop_requested

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    prctl = ctypes.CDLL(None).prctl
    prctl.argtypes = [ctypes.c_int] + [ctypes.c_ulong] * 4
    if prctl(_PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) != 0:
        return
    if prctl(_PR_SET_PDEATHSIG, signal.SIGTERM, 0, 0, 0) != 0:
        return
    # Check procfs before launching an executable we might later have to reap.
    _CHILDREN.read_text(encoding="ascii")

    header = sys.stdin.buffer.readline()
    if not header:
        return
    request = json.loads(header)
    stdin = sys.stdin.buffer.read()
    # Check the parent after setting the death signal to close the startup race.
    if cancelled() or os.getppid() != request["parent"] or len(stdin) != request["stdin_size"]:
        return
    result = _execute(request, stdin, cancelled)
    metadata = {
        "returncode": result.returncode, "stdout_size": len(result.stdout),
        "timed_out": result.timed_out, "overflow": result.overflow,
        "cleanup_complete": result.cleanup_complete, "adopted": result.adopted, "stdin_complete": result.stdin_complete,
    }
    with suppress(BrokenPipeError):
        sys.stdout.buffer.write(json.dumps(metadata).encode("ascii") + b"\n")
        sys.stdout.buffer.write(result.stdout)
        sys.stdout.buffer.write(result.stderr)
        sys.stdout.buffer.flush()


def _main() -> int:
    from otto import exits

    parser = argparse.ArgumentParser(description="Run a trusted local command and reap its children.")
    parser.add_argument("--timeout", type=float, required=True)
    parser.add_argument("--grace-seconds", type=float, default=1.0)
    parser.add_argument("--max-output", type=int, default=DEFAULT_MAX_OUTPUT)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command
    if command[:1] == ["--"]:
        command = command[1:]
    try:
        result = run_process(
            command, cwd=None, env=os.environ, stdin=b"", timeout=args.timeout,
            grace_seconds=args.grace_seconds, max_output=args.max_output,
        )
    except ValueError as exc:
        exits.refuse(str(exc))
    sys.stdout.buffer.write(result.stdout)
    sys.stderr.buffer.write(result.stderr)
    if not result.cleanup_complete:
        print("Executor process cleanup could not be verified.", file=sys.stderr)
    elif result.timed_out:
        print("Executor process timed out.", file=sys.stderr)
    elif result.overflow:
        print("Executor process exceeded its output limit.", file=sys.stderr)
    if result.returncode == 0 and result.cleanup_complete and not result.timed_out and not result.overflow:
        return exits.OK
    return exits.FAILURE


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        _worker()
    else:
        from otto import exits

        exits.run(_main)
