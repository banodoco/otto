"""Linux integration tests for the executor supervisor."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from otto.executor_process import run_process


_DETACHED = """
import os, signal, sys, time

if sys.argv[2] == 'wait':
    signal.signal(signal.SIGINT, signal.SIG_IGN)

reader, writer = os.pipe()
if os.fork() == 0:
    os.close(reader)
    os.setsid()
    if os.fork() == 0:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        temporary = sys.argv[1] + '.writing'
        with open(temporary, 'w', encoding='ascii') as marker:
            marker.write(str(os.getpid()))
        os.replace(temporary, sys.argv[1])
        os.write(writer, b'1')
        time.sleep(6)
        os._exit(0)
    os._exit(0)

os.close(writer)
assert os.read(reader, 1) == b'1'
print('leader finished', flush=True)
if sys.argv[2] == 'wait':
    time.sleep(6)
sys.exit(7)
"""


@unittest.skipUnless(sys.platform == "linux", "the executor supervisor requires Linux")
class ExecutorProcessTests(unittest.TestCase):
    def run_python(self, code, *args, timeout=3.0, max_output=1024, stdin=b""):
        return run_process(
            [sys.executable, "-c", code, *args], cwd=None, env=os.environ,
            stdin=stdin, timeout=timeout, grace_seconds=0.1, max_output=max_output,
        )

    def assert_reaped(self, marker):
        pid = int(marker.read_text(encoding="ascii"))
        self.assertFalse(Path(f"/proc/{pid}").exists(), f"descendant {pid} survived")

    def test_explicit_cwd_environment_stdin_and_literal_argv(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_process(
                [sys.executable, "-c",
                 "import os, sys; print(os.getcwd()); print(os.environ['VALUE']); "
                 "print(sys.argv[1]); sys.stderr.buffer.write(sys.stdin.buffer.read())",
                 "$(printf interpolated)"],
                cwd=directory, env={"VALUE": "only this environment"},
                stdin=b"\x00stdin\xff", timeout=3, grace_seconds=0.1,
            )

        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            result.stdout.splitlines(),
            [os.fsencode(directory), b"only this environment", b"$(printf interpolated)"],
        )
        self.assertEqual(result.stderr, b"\x00stdin\xff")
        self.assertTrue(result.cleanup_complete)

    def test_early_close_of_a_large_prompt_is_reported(self):
        result = self.run_python("import os; os.close(0); print('ok')", stdin=b"a" * (1024 * 1024))
        self.assertEqual(result.returncode, 0)
        self.assertTrue(result.cleanup_complete)
        self.assertFalse(result.stdin_complete)

    def test_returns_native_signal_status(self):
        result = self.run_python("import os, signal; os.kill(os.getpid(), signal.SIGTERM)")
        self.assertEqual(result.returncode, -signal.SIGTERM)
        self.assertFalse(result.timed_out)
        self.assertTrue(result.cleanup_complete)

    def test_grace_allows_leader_sigint_handler_to_exit(self):
        result = self.run_python(
            "import signal, sys, time; "
            "signal.signal(signal.SIGINT, lambda *_: sys.exit(12)); time.sleep(5)",
            timeout=0.5,
        )
        self.assertTrue(result.timed_out)
        self.assertEqual(result.returncode, 12)
        self.assertTrue(result.cleanup_complete)

    def test_detached_grandchild_is_reaped_on_early_exit_with_pipes_open(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "child"
            result = self.run_python(_DETACHED, str(marker), "exit")
            self.assert_reaped(marker)

        self.assertEqual(result.returncode, 7)
        self.assertFalse(result.timed_out)
        self.assertEqual(result.stdout, b"leader finished\n")
        self.assertTrue(result.cleanup_complete)
        self.assertGreaterEqual(result.adopted, 1)

    def test_timeout_reaps_detached_child_without_reaping_an_unrelated_job(self):
        unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(6)"])
        try:
            with tempfile.TemporaryDirectory() as directory:
                marker = Path(directory) / "child"
                result = self.run_python(_DETACHED, str(marker), "wait", timeout=1)
                self.assert_reaped(marker)
            self.assertIsNone(unrelated.poll())
        finally:
            unrelated.terminate()
            unrelated.wait(timeout=3)

        self.assertEqual(result.returncode, -signal.SIGKILL)
        self.assertTrue(result.timed_out)
        self.assertTrue(result.cleanup_complete)
        self.assertGreaterEqual(result.adopted, 1)

    def test_output_flood_is_bounded_for_either_stream(self):
        for fd in (1, 2):
            with self.subTest(fd=fd):
                result = self.run_python(
                    "import os, sys, time; fd = int(sys.argv[1]); end = time.monotonic() + 5\n"
                    "while time.monotonic() < end:\n"
                    "    os.write(fd, b'x' * 65536)",
                    str(fd), max_output=128,
                )
                self.assertTrue(result.overflow)
                self.assertFalse(result.timed_out)
                self.assertEqual(len(result.stdout) + len(result.stderr), 128)
                self.assertTrue(result.cleanup_complete)

    def test_interrupted_caller_waits_for_detached_cleanup(self):
        driver = (
            "import os, sys\n"
            "from otto.executor_process import run_process\n"
            "try:\n"
            "    run_process([sys.executable, '-c', sys.argv[1], sys.argv[2], 'wait'], "
            "cwd=None, env=os.environ, stdin=b'', timeout=5, grace_seconds=0.1)\n"
            "except KeyboardInterrupt:\n"
            "    print('interrupted')\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "child"
            caller = subprocess.Popen(
                [sys.executable, "-c", driver, _DETACHED, str(marker)], stdout=subprocess.PIPE,
            )
            try:
                deadline = time.monotonic() + 3
                while not marker.exists() and caller.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(marker.exists(), "descendant did not start")
                caller.send_signal(signal.SIGINT)
                output, _ = caller.communicate(timeout=3)
                self.assertEqual(output, b"interrupted\n")
                self.assertEqual(caller.returncode, 0)
                self.assert_reaped(marker)
            finally:
                if caller.poll() is None:
                    caller.terminate()
                caller.communicate(timeout=3)

    def test_unsupported_host_does_not_launch(self):
        with patch("otto.executor_process.sys.platform", "darwin"):
            with patch("otto.executor_process.subprocess.Popen") as popen:
                result = self.run_python("raise AssertionError()")
        popen.assert_not_called()
        self.assertIsNone(result.returncode)
        self.assertFalse(result.cleanup_complete)
