"""Use only disposable processes, simulated OMP, and an isolated registry."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "dispatcher_guard.py"
ROLE = "boards-hosts-manager"


@unittest.skipUnless(os.name == "posix", "local OMP guard requires POSIX ps")
class DispatcherGuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.session = str(uuid4())
        # Restrict PATH so no real OMP can ever be started by the tests.
        (self.root / "ps").symlink_to("/bin/ps")
        (self.root / "omp").write_text('#!/bin/sh\necho "$@" >> "$HOME/launches"\n')
        (self.root / "omp").chmod(0o700)
        self.binary = self.root / "bin" / "omp"
        self.binary.parent.mkdir()
        # macOS framework Python can re-exec with a different argv[0].
        # Keep the fake omp name visible to ps without starting a real dispatcher.
        self.binary.symlink_to("/bin/sh")

    def start(self, session):
        process = subprocess.Popen([self.binary, "-c", "read line",
                                    "--resume", session], stdin=subprocess.PIPE,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(process.stdin.close)
        self.addCleanup(self.stop, process)
        return process

    @staticmethod
    def stop(process):
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)

    def call(self, action, generation=0, process=None, session=None, role=ROLE):
        args = [sys.executable, str(SCRIPT), action, role, "--state-dir", str(self.root)]
        if action != "status":
            args.extend(["--generation", str(generation), "--session", session or self.session])
        if process:
            args.extend(["--pid", str(process.pid)])
        if action in ("resume", "transfer"):
            args.extend(["--handoff", "test-handoff"])
        return subprocess.run(args, text=True, capture_output=True, timeout=15,
                              env={**os.environ, "HOME": str(self.root), "PATH": str(self.root)})

    def success(self, *args, **kwargs):
        result = self.call(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_silence_never_displaces_live_dispatcher(self):
        incumbent = self.start(self.session)
        binding = self.success("bind", 0, incumbent)
        self.assertEqual(binding["generation"], 1)
        self.assertEqual(binding, self.success("check", 1, incumbent))
        self.assertTrue(self.success("status")["session_matches"])
        other_session = str(uuid4())
        other = self.start(other_session)
        self.assertEqual(self.call("check", 1, other, other_session).returncode, 1)
        self.assertEqual(self.call("transfer", 1, other, other_session).returncode, 1)
        self.assertEqual(self.call("resume", 1).returncode, 1)
        self.assertFalse((self.root / "launches").exists())
        self.assertEqual(self.call("bind", 0, incumbent, role="transitions-dispatch-manager").returncode, 1)
        self.start(self.session)
        self.assertIn("duplicate", self.call("check", 1, incumbent).stderr)

    def test_transfer_requires_exit_and_rejects_stale_generation(self):
        old = self.start(self.session)
        self.success("bind", 0, old)
        self.stop(old)
        self.assertFalse(self.success("status")["process_present"])
        self.assertEqual(self.call("check", 1, old).returncode, 1)
        new_session = str(uuid4())
        new = self.start(new_session)
        self.assertEqual(self.call("bind", 0, new, new_session).returncode, 1)
        self.assertEqual(self.call("transfer", 1, new, self.session).returncode, 1)
        moved = self.success("transfer", 1, new, new_session)
        self.assertEqual(moved["generation"], 2)
        self.assertEqual(moved["handoff"], "test-handoff")
        self.assertIn("stale generation", self.call("check", 1, new, new_session).stderr)
        self.assertEqual(moved, self.success("check", 2, new, new_session))

    def test_third_lane_checks_every_incumbent_not_just_highest_generation(self):
        old = self.start(self.session)
        self.success("bind", 0, old)
        self.stop(old)
        replacement_id = str(uuid4())
        replacement = self.start(replacement_id)
        self.success("transfer", 1, replacement, replacement_id)
        peer_id = str(uuid4())
        peer = self.start(peer_id)
        self.success("bind", 0, peer, peer_id, "transitions-dispatch-manager")
        templates = "templates-dispatcher"
        # Generation one on the second lane still owns this process.
        self.assertIn("another role", self.call("bind", 0, peer, peer_id, templates).stderr)
        # A retired session id with a new verified process is no longer bound.
        incumbent = self.start(self.session)
        self.success("bind", 0, incumbent, self.session, templates)
        self.success("check", 1, incumbent, self.session, templates)
        self.stop(incumbent)
        self.assertIn("another role", self.call("transfer", 1, peer, peer_id, templates).stderr)

    def test_racing_bind_and_resume_each_choose_one_winner(self):
        incumbent = self.start(self.session)
        with ThreadPoolExecutor(max_workers=2) as pool:
            binds = list(pool.map(lambda _: self.call("bind", 0, incumbent), range(2)))
            self.assertEqual(sorted(r.returncode for r in binds), [0, 1])
            self.stop(incumbent)
            self.assertEqual(self.call("resume", 1, session=str(uuid4())).returncode, 1)
            resumes = list(pool.map(lambda _: self.call("resume", 1), range(2)))
            self.assertEqual(sorted(r.returncode for r in resumes), [0, 1])
        self.assertEqual((self.root / "launches").read_text().splitlines(),
                         ["--resume " + self.session])
        self.assertEqual(self.success("status")["generation"], 2)

    def test_pid_reuse_and_missing_identity_refuse_check(self):
        module = runpy.run_path(str(SCRIPT))
        guard = module["guard"]
        args = type("Args", (), dict(action="bind", state_dir=self.root, role=ROLE,
                                     generation=0, pid=42, session=self.session))()
        with patch.dict(guard.__globals__, processes=lambda: ({42: "start"}, {42: {self.session}})):
            guard(args)
        args.action, args.generation = "check", 1
        for starts, sessions in [({42: "later"}, {42: {self.session}}), ({42: "start"}, {42: set()})]:
            with patch.dict(guard.__globals__, processes=lambda: (starts, sessions)):
                with self.assertRaises(ValueError):
                    guard(args)

    def test_unwired_fleet_role_refuses_programmatic_calls_before_registry_write(self):
        guard = runpy.run_path(str(SCRIPT))["guard"]
        for action in ("bind", "status", "check", "transfer", "resume"):
            args = type("Args", (), dict(action=action, state_dir=self.root / "new", role="fleet-operations-manager",
                                         generation=0, pid=42, session=self.session, handoff="fixture"))()
            with self.assertRaisesRegex(ValueError, "identity and custody gate"):
                guard(args)
            self.assertFalse(args.state_dir.exists())
        args.role, args.action = "unknown-role", "bind"
        with self.assertRaisesRegex(ValueError, "unknown dispatcher role or action"):
            guard(args)
        args.role, args.action = ROLE, "unknown-action"
        with self.assertRaisesRegex(ValueError, "unknown dispatcher role or action"):
            guard(args)
        self.assertFalse(args.state_dir.exists())

    def test_explicit_session_id_is_detected_but_prompt_text_is_not(self):
        sessions = runpy.run_path(str(SCRIPT))["omp_sessions"]
        self.assertEqual(sessions("?", ["omp", "--session-id", self.session]), {self.session})
        self.assertEqual(sessions("?", ["omp", "--session-id=" + self.session]), {self.session})
        for flag in ("-r", "--session", "--resume"):
            self.assertEqual(sessions("?", ["omp", flag, "/tmp/session_" + self.session + ".jsonl"]), {self.session})
        self.assertEqual(sessions("?", ["omp", "--", "--session-id", self.session]), set())
        self.assertEqual(sessions("?", ["omp", "--session-id", "not-a-uuid"]), set())
        fixed = "abcdefab-cdef-4abc-8def-abcdefabcdef"
        self.assertEqual(sessions("?", ["omp", "--session-id", fixed.upper()]), set())

    def test_conflicting_tty_session_refuses_guard(self):
        sessions_fn = runpy.run_path(str(SCRIPT))["omp_sessions"]
        other = str(uuid4())
        record = self.root / ".omp" / "agent" / "terminal-sessions" / "ttys000"
        record.parent.mkdir(parents=True)
        record.write_text(f"/tmp\n/tmp/session_{other}.jsonl\n")
        with patch.object(Path, "home", return_value=self.root):
            found = sessions_fn("ttys000", ["omp", "--session-id", self.session])
        self.assertEqual(found, {self.session, other})
        module = runpy.run_path(str(SCRIPT))
        check = module["guard"]
        args = type("Args", (), dict(action="bind", state_dir=self.root, role=ROLE,
                                     generation=0, pid=42, session=self.session))()
        with patch.dict(check.__globals__, processes=lambda: ({42: "start"}, {42: found})):
            with self.assertRaisesRegex(ValueError, "conflicting"):
                check(args)

    def test_tty_metadata_identifies_omp_without_resume_arguments(self):
        sessions = runpy.run_path(str(SCRIPT))["omp_sessions"]
        record = self.root / ".omp" / "agent" / "terminal-sessions" / "ttys000"
        record.parent.mkdir(parents=True)
        record.write_text(f"/tmp\n/tmp/session_{self.session}.jsonl\n")
        with patch.object(Path, "home", return_value=self.root):
            self.assertEqual(sessions("ttys000", ["bun", "/tmp/omp"]), {self.session})
            self.assertEqual(sessions("ttys000", ["unrelated"]), set())
