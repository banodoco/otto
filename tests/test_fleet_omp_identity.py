"""Disposable OMP RPC identity probe; sends no prompt or assignment."""
import json
from argparse import Namespace
import os
from pathlib import Path
import selectors
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time
import unittest
from uuid import uuid4

from scripts import dispatcher_guard


@unittest.skipUnless(shutil.which("omp"), "OMP unavailable")
class FleetOMPIdentity(unittest.TestCase):
    def test_idle_rpc_session_matches_process_identity(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "sessions").mkdir()
            session = str(uuid4())
            env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "TERM") if k in os.environ}
            # Synthetic authentication selects a fixture model. No prompt or
            # real credential is sent; --offline is not a network firewall.
            env.update(HOME=str(root), TMPDIR=str(root), OPENAI_API_KEY="fixture-only")
            argv = ["omp", "--model", "openai/gpt-4o", "--mode", "rpc", "--no-ui", "--offline",
                    "--no-tools", "--no-extensions", "--no-skills", "--no-rules", "--no-context-files",
                    "--session-dir", str(root / "sessions"), "--session-id", session]
            proc = subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, bufsize=0)
            try:
                proc.stdin.write(b'{"id":"probe","type":"get_state"}\n')
                selector = selectors.DefaultSelector()
                selector.register(proc.stdout, selectors.EVENT_READ)
                deadline, buf, events = time.monotonic() + 20, b"", []
                while time.monotonic() < deadline and proc.poll() is None:
                    if not selector.select(timeout=1):
                        continue
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        try:
                            events.append(json.loads(line))
                        except ValueError:
                            pass
                    if any(e.get("id") == "probe" for e in events):
                        break
                selector.close()
                self.assertTrue(any(e.get("type") == "ready" for e in events))
                response = next(e for e in events if e.get("id") == "probe")
                self.assertTrue(response.get("success"))
                self.assertEqual(response["data"]["sessionId"], session)
                self.assertFalse(response["data"]["isStreaming"])
                self.assertEqual(response["data"]["queuedMessageCount"], 0)
                _, sessions = dispatcher_guard.processes()
                self.assertEqual([pid for pid, ids in sessions.items() if session in ids], [proc.pid])
                self.assertEqual(sessions[proc.pid], {session})
                args = Namespace(role="fleet-dispatcher", action="bind", state_dir=root,
                                 pid=proc.pid, session=session, generation=0)
                binding = dispatcher_guard.guard(args)
                args.action = "check"
                args.generation = binding["generation"]
                self.assertEqual(dispatcher_guard.guard(args)["session"], session)
                args.role, args.action, args.generation = "boards-hosts-manager", "bind", 0
                with self.assertRaisesRegex(ValueError, "already bound"):
                    dispatcher_guard.guard(args)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                proc.stdin.close()
                proc.stdout.close()
                proc.stderr.close()
