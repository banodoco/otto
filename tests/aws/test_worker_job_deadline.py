"""Offline proof of the worker job deadline and its failure receipt (P1.4).

Two real programs are exercised without AWS:

* the Python inside ``JobDocumentV2`` of ``omp-astrid-fleet.yaml``, extracted from the
  template and run against a fake ``omp-job``, derives one inner deadline from the
  outer ``Minutes`` budget less a drain margin, fails closed when nothing is left, and
  ends **every** run with a redacted ``OMP_JOB_RECEIPT``;
* ``deploy/aws/driver/omp-job.py`` honours that one deadline, returns the real exit
  code with a redacted stderr tail, and uploads ``$OMP_OUT`` on every exit path.
"""

from __future__ import annotations

import base64
import contextlib
import importlib.util
import io
import json
import os
import select as real_select
import stat
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
DEPLOY_AWS = ROOT / "deploy" / "aws"
sys.path.insert(0, str(DEPLOY_AWS))

from driver import omp_setup  # noqa: E402

TEMPLATE = DEPLOY_AWS / "fleet-baseline" / "templates" / "omp-astrid-fleet.yaml"
JOB_SOURCE = DEPLOY_AWS / "driver" / "omp-job.py"
JOB = "0123456789abcdef0123456789abcdef"
SECRET = "ghp_abcdefghijklmnopqrstuvwx"


def wrapper_source() -> str:
    """The inline Python of ``JobDocumentV2``, as SSM would feed it to ``python3 -I -``."""

    text = TEMPLATE.read_text()
    v2 = text[text.index("\n  JobDocumentV2:"):]
    start = v2.index("<<'PYTHON'\n") + len("<<'PYTHON'\n")
    body = v2[start:v2.index("\n                  PYTHON\n")]
    return textwrap.dedent(body)


class FastClock:
    """``time`` whose monotonic clock runs ``factor`` times faster, so a 10-minute deadline passes in a second."""

    def __init__(self, factor: float) -> None:
        self._factor = factor

    def monotonic(self) -> float:
        return time.monotonic() * self._factor

    def __getattr__(self, name: str):
        return getattr(time, name)


class QuickSelect:
    """``select`` that never waits more than 50ms, whatever the wrapper asks for."""

    @staticmethod
    def select(read, write, error, timeout):
        return real_select.select(read, write, error, 0.05)


class Document(unittest.TestCase):
    """Run the real SSM document program against a fake worker-side ``omp-job``."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        (self.home / ".local" / "bin").mkdir(parents=True)
        self.runtime = self.home / "omp-runtime.sh"
        self.runtime.write_text("")

    def worker(self, body: str) -> None:
        path = self.home / ".local" / "bin" / "omp-job"
        path.write_text("#!/bin/bash\ncat >/dev/null\n" + body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def run_document(self, *, minutes="10", **overrides):
        """Returns ``(exit code, stdout, receipt)``."""

        namespace = {"__name__": "ssm_document"}
        exec(compile(wrapper_source(), "JobDocumentV2", "exec"), namespace)
        namespace.update(HOME=str(self.home), RUNTIME=str(self.runtime), DROP={}, **overrides)
        environment = {"SSM_Job": JOB, "SSM_Model": "@model", "SSM_Workspace": "home", "SSM_Tools": "off",
                       "SSM_Minutes": minutes, "SSM_Payload": base64.b64encode(b"brief").decode()}
        captured = io.StringIO()
        with mock.patch.dict(os.environ, environment), contextlib.redirect_stdout(captured):
            code = namespace["main"]()
        output = captured.getvalue()
        lines = output.splitlines()
        self.assertTrue(lines and lines[-1].startswith("OMP_JOB_RECEIPT "), output)
        return code, output, json.loads(lines[-1].split(" ", 1)[1])

    def test_one_deadline_is_derived_from_the_outer_budget_less_the_margin(self):
        self.worker('echo "$OMP_JOB_TIMEOUT $OMP_JOB_DEADLINE_EPOCH $OMP_JOB_OUTER_DEADLINE_EPOCH" > "$HOME/seen"\n'
                    "echo the reply\n")
        before = time.time()
        code, output, receipt = self.run_document(minutes="90")
        timeout, inner_epoch, outer_epoch = map(int, (self.home / "seen").read_text().split())
        self.assertEqual(code, 0)
        self.assertTrue(90 * 60 - 300 - 5 <= timeout <= 90 * 60 - 300, timeout)
        self.assertAlmostEqual(inner_epoch, before + timeout, delta=5)
        self.assertAlmostEqual(outer_epoch - inner_epoch, 300, delta=5)
        self.assertTrue(output.startswith("the reply\n"))
        self.assertEqual((receipt["exit"], receipt["outcome"], receipt["budget_seconds"]),
                         (0, "ok", timeout))
        self.assertNotIn("stderr", receipt)

    def test_a_budget_the_margin_consumes_fails_closed_without_running_the_job(self):
        self.worker('touch "$HOME/ran"\n')
        for margin in (10 * 60, 10 * 60 - 59):
            with self.subTest(margin=margin):
                code, _, receipt = self.run_document(minutes="10", MARGIN=margin)
                self.assertEqual((code, receipt["outcome"], receipt["exit"]), (75, "budget", 75))
                self.assertLess(receipt["budget_seconds"], 60)
        self.assertFalse((self.home / "ran").exists())

    def test_a_failed_run_still_reports_its_exit_code_redacted_stderr_and_artifacts(self):
        self.worker(f'mkdir -p "$HOME/.omp/jobs/$4/out"\n'
                    f'echo report > "$HOME/.omp/jobs/$4/out/report.txt"\n'
                    f'echo "Provider refused. token={SECRET}" >&2\n'
                    f'echo "partial reply {SECRET}"\n'
                    "exit 3\n")
        code, output, receipt = self.run_document()
        self.assertEqual(code, 3)
        self.assertEqual((receipt["exit"], receipt["outcome"]), (3, "failed"))
        self.assertIn("Provider refused.", receipt["stderr"])
        self.assertIn("partial reply", output)
        self.assertNotIn(SECRET, output)
        self.assertNotIn("token=", receipt["stderr"].replace("[redacted]", ""))
        self.assertEqual(receipt["artifacts"], {"count": 1, "bytes": 7, "names": ["report.txt"]})

    def test_a_job_that_outlives_the_outer_deadline_is_killed_with_its_output_kept(self):
        self.worker('echo "still working" >&2\nexec sleep 60\n')
        code, _, receipt = self.run_document(time=FastClock(2000), select=QuickSelect)
        self.assertEqual((code, receipt["exit"], receipt["outcome"]), (124, 124, "timeout"))
        self.assertIn("still working", receipt["stderr"])

    def test_bad_input_is_a_receipted_refusal_not_a_silent_exit(self):
        code, _, receipt = self.run_document(minutes="5")
        self.assertEqual((code, receipt["outcome"]), (64, "invalid"))

    def test_the_receipt_never_reads_files_or_follows_links(self):
        out = self.home / ".omp" / "jobs" / JOB / "out"
        out.mkdir(parents=True)
        (self.home / "elsewhere").write_text("secret")
        (out / "link.txt").symlink_to(self.home / "elsewhere")
        (out / "real.txt").write_text("abc")
        self.worker("exit 2\n")
        _, _, receipt = self.run_document()
        self.assertEqual(receipt["artifacts"], {"count": 1, "bytes": 3, "names": ["real.txt"]})


def load_omp_job():
    """``omp-job.py`` as a module. It sets the process umask on import, which is put back."""

    previous = os.umask(0o022)
    try:
        spec = importlib.util.spec_from_file_location("omp_job_under_test", JOB_SOURCE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        os.umask(previous)
    return module


class Runner(unittest.TestCase):
    """``omp-job.py``'s ``run`` with its subprocess and S3 transfer replaced."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.job = load_omp_job()
        self.home = Path(temporary.name)
        (self.home / ".omp-cloud-ready").write_text("")
        self.job.home = self.home
        self.job.job = JOB
        self.job.folder = self.home / ".omp" / "jobs" / JOB
        self.job.prefix = "s3://bucket/workspace/jobs/" + JOB + "/"
        self.uploaded, self.statuses = [], []
        self.job.transfer = lambda path, name: self.uploaded.append(name)
        self.job.send = lambda role, text: self.statuses.append((role, text))
        self.stderr = io.StringIO()
        patched = mock.patch.object(sys, "stderr", self.stderr)
        patched.start()
        self.addCleanup(patched.stop)

    def run_job(self, outcome, *, environment=None):
        """Run one job. ``outcome(out_dir)`` is the subprocess: it returns a result or raises."""

        def fake(cmd, **kwargs):
            out = Path(kwargs["env"]["OMP_OUT"])
            (out / "report.txt").write_text("artifact")
            (self.job.folder / "session.jsonl").write_text("{}\n")
            return outcome(kwargs)

        with mock.patch.dict(os.environ, environment or {}, clear=False), \
                mock.patch.object(self.job.subprocess, "run", fake), contextlib.redirect_stdout(io.StringIO()):
            return self.job.run("codex-bedrock", "home", "off", "do the work")

    @staticmethod
    def result(code, stdout="", stderr=""):
        return subprocess.CompletedProcess([], code, stdout, stderr)

    def test_the_deadline_is_the_shorter_of_the_budget_and_what_the_outer_deadline_leaves(self):
        now = 1_800_000_000
        cases = (({"OMP_JOB_TIMEOUT": "6900", "OMP_JOB_DEADLINE_EPOCH": str(now + 500)}, 500),
                 ({"OMP_JOB_TIMEOUT": "300", "OMP_JOB_DEADLINE_EPOCH": str(now + 9000)}, 300),
                 ({"OMP_JOB_TIMEOUT": "99999"}, 7400),
                 ({}, 7200),
                 ({"OMP_JOB_TIMEOUT": "59"}, None),
                 ({"OMP_JOB_TIMEOUT": "6900", "OMP_JOB_DEADLINE_EPOCH": str(now + 59)}, None),
                 ({"OMP_JOB_TIMEOUT": "6900", "OMP_JOB_DEADLINE_EPOCH": str(now - 10)}, None),
                 ({"OMP_JOB_TIMEOUT": "soon"}, None))
        for environment, expected in cases:
            with self.subTest(environment=environment):
                with mock.patch.dict(os.environ, environment):
                    for key in {"OMP_JOB_TIMEOUT", "OMP_JOB_DEADLINE_EPOCH"} - set(environment):
                        os.environ.pop(key, None)
                    self.assertEqual(self.job.budget(now), expected)

    def test_a_deadline_already_spent_waiting_for_setup_fails_closed_before_any_work(self):
        def never(kwargs):
            raise AssertionError("the job must not start")

        late = {"OMP_JOB_TIMEOUT": "6900", "OMP_JOB_DEADLINE_EPOCH": str(int(time.time()) + 30)}
        self.assertEqual(self.run_job(never, environment=late), 75)
        self.assertIn("too little time", self.statuses[-1][1])
        self.assertEqual(self.uploaded, [])

    def test_the_timeout_handed_to_the_job_is_the_derived_budget(self):
        seen = {}

        def ok(kwargs):
            seen.update(kwargs)
            (self.job.folder / "last.txt").write_text("done")
            return self.result(0)

        epoch = str(int(time.time()) + 400)
        self.assertEqual(self.run_job(ok, environment={"OMP_JOB_TIMEOUT": "6900",
                                                       "OMP_JOB_DEADLINE_EPOCH": epoch}), 0)
        self.assertTrue(395 <= seen["timeout"] <= 400, seen["timeout"])

    def test_a_non_zero_exit_returns_the_real_code_a_redacted_stderr_tail_and_uploads_outputs(self):
        noisy = "x" * 20000 + f"\nquota exceeded token={SECRET}\nlast line"
        code = self.run_job(lambda kwargs: self.result(7, stderr=noisy))
        self.assertEqual(code, 7)
        status = self.statuses[-1][1]
        self.assertIn("exit 7", status)
        self.assertIn("last line", status)
        self.assertNotIn(SECRET, status + self.stderr.getvalue())
        self.assertIn("last line", self.stderr.getvalue())
        self.assertIn("report.txt", self.uploaded)
        self.assertIn("session.jsonl", self.uploaded)
        self.assertEqual(self.uploaded.count("report.txt"), 1)

    def test_a_signal_death_is_still_a_failure(self):
        self.assertEqual(self.run_job(lambda kwargs: self.result(-9)), 1)
        self.assertIn("report.txt", self.uploaded)

    def test_a_timeout_reports_its_deadline_and_still_uploads_outputs(self):
        def timed_out(kwargs):
            raise subprocess.TimeoutExpired(["omp"], kwargs["timeout"], stderr=f"stuck password={SECRET}".encode())

        code = self.run_job(timed_out, environment={"OMP_JOB_TIMEOUT": "300"})
        self.assertEqual(code, 124)
        self.assertIn("Timed out after 300 seconds", self.statuses[-1][1])
        self.assertNotIn(SECRET, self.statuses[-1][1] + self.stderr.getvalue())
        self.assertIn("report.txt", self.uploaded)

    def test_a_successful_run_uploads_once_and_completes(self):
        def ok(kwargs):
            (self.job.folder / "last.txt").write_text("the answer")
            return self.result(0)

        self.assertEqual(self.run_job(ok), 0)
        self.assertEqual(self.uploaded.count("report.txt"), 1)
        self.assertEqual([text for _, text in self.statuses][-2:], ["the answer", "Completed"])

    def test_an_artifact_that_cannot_be_uploaded_fails_a_run_that_otherwise_succeeded(self):
        def broken(path, name):
            if name == "report.txt":
                raise OSError("denied")

        self.job.transfer = broken

        def ok(kwargs):
            (self.job.folder / "last.txt").write_text("the answer")
            return self.result(0)

        self.assertEqual(self.run_job(ok), 1)
        self.assertIn("Artifact transfer failed (OSError)", self.statuses[-1][1])


class Rendering(unittest.TestCase):
    PUBLISHED = ("#!/bin/bash\necho before\ncat >.local/bin/omp-job.new.$$ <<'JOB'\n#!/usr/bin/python3\nprint('old')\n\n"
                 "JOB\nchmod 700 .local/bin/omp-job.new.$$\necho after\n")

    def test_only_the_omp_job_heredoc_is_replaced_and_the_script_still_parses(self):
        new = "#!/usr/bin/python3\nprint('new')\n"
        rendered = omp_setup.render(self.PUBLISHED, new)
        self.assertEqual(rendered, self.PUBLISHED.replace("print('old')", "print('new')"))
        with tempfile.NamedTemporaryFile("w", suffix=".sh") as script:
            script.write(rendered)
            script.flush()
            subprocess.run(["bash", "-n", script.name], check=True)

    def test_a_script_without_exactly_one_runner_or_a_source_that_ends_it_early_is_refused(self):
        for published in (self.PUBLISHED.replace("omp-job.new", "other"), self.PUBLISHED * 2,
                          self.PUBLISHED.replace("#!/usr/bin/python3", "#!/bin/sh")):
            with self.subTest(published=published[:60]), self.assertRaises(ValueError):
                omp_setup.render(published, "#!/usr/bin/python3\n")
        with self.assertRaises(ValueError):
            omp_setup.render(self.PUBLISHED, "#!/usr/bin/python3\nJOB\nrm -rf /\n")

    def test_the_reviewed_source_is_a_complete_runner(self):
        source = JOB_SOURCE.read_text()
        compile(source, str(JOB_SOURCE), "exec")
        self.assertTrue(source.startswith("#!/usr/bin/python3\n"))
        self.assertEqual(omp_setup.render(self.PUBLISHED, source).count("\nJOB\n"), 1)


if __name__ == "__main__":
    unittest.main()
