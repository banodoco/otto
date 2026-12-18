"""One disposable development assignment. Only external observations and model are stubs."""
from argparse import Namespace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from otto.dispatch_reserved import HandoffIndex
from otto.dispatch_workers import enable_handoffs, inspect_handoffs
from scripts import otto_dev_dispatch as dev
from test_dispatch_workspace import commit, git, python
from test_otto_dev_eligibility import DONE, HEADER, HOLD, SW, SW_OPT, TD, TM
from test_otto_dev_grant import pair, TD_SESSION


class _LocalFixture(unittest.TestCase):
    route = "X"

    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"OTTO_MODAL_BASE_URL": "https://modal.example/v1",
                                                  "MODAL_PROXY_TOKEN": "fixture-modal"}))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve() / "control"
        root.mkdir()
        coord = self.coord = root.parent / "otto"
        coord.mkdir()
        git(coord, "init", "-q", "-b", "main")
        commit(coord, f"dev/projects/{TD}/tasks.md", HEADER + f"| TD-4 Write | {self.route} | — | result | test | [ ] |\n")
        self.base = commit(coord, "tests/test_result.py", """import unittest
import os
from pathlib import Path
class Check(unittest.TestCase):
    def test_result(self):
        self.assertNotIn('META_API_KEY', os.environ)
        self.assertNotIn('MODAL_PROXY_TOKEN', os.environ)
        self.assertEqual(Path('result').read_text(), 'pass')
""")
        git(coord, "update-ref", "refs/remotes/origin/main", self.base)
        index = root / "author-handoffs.sqlite3"
        index.touch()
        self.store = HandoffIndex(index)
        enable_handoffs(self.store)
        self.args = Namespace(packet=root / "packet", go=1, reserve=2, operation="launch",
                              state_dir=root, release=3)
        self.posts = {}
        self.p = dict(project=TD, row="TD-4", route=self.route, branch="main", base=self.base,
                      tests=["test_result"], paths=["result"], prompt="Write pass.")
        self.grant(177, 175)
        self.stub("read_comment", side_effect=self.posts.__getitem__)
        self.stub("guard")
        self.checkpoint = self.stub("checkpoint")
        self.remote = self.stub("remote_refs", return_value={"main": self.base})
        self.worker = self.stub("author_command", return_value=python(
            "from pathlib import Path; Path('result').write_text('pass')"))

    def grant(self, board, lane):
        go, reserve, kw = pair(board)
        self.args.role, self.args.session = kw["role"], kw["session"]
        self.args.seen = ["174=6", f"{lane}=7", f"{board}=2"]
        raw = json.dumps(self.p).encode()
        self.args.packet.write_bytes(raw)
        digest = dev.packet(raw, self.args.role)[1]
        for c in (go, reserve):
            c["body"] = c["body"].replace("R.4", self.p["row"]).replace("a"*40, self.base).replace("b"*64, digest)
            c["body"] = c["body"].replace("route: X", "route: " + self.route)
        self.posts.update({1: go, 2: reserve})

    def receipt(self, ident, kind, sender, target, source, destination, statement):
        reserve = self.posts[2]
        t = f"2026-12-12T13:13:0{ident}Z"
        header = dict(line.split(": ", 1) for line in reserve["body"].split("\n\n")[0].splitlines())
        header.update(type=kind, message_id=f"m{ident}", reply_to=reserve["html_url"],
                      to=target, from_session=source, to_session=destination, **{"from": sender})
        body = "\n".join(f"{k}: {v}" for k, v in header.items())
        return dict(reserve, id=ident, created_at=t, updated_at=t,
                    body=body + f"\n\n{statement}\n\nSigned: {sender}\n",
                    html_url=reserve["html_url"][:-1] + str(ident))

    def prepare_park(self, board):
        self.execute()
        self.row, = inspect_handoffs(self.store)
        self.assertEqual(self.row["phase"], "proved")
        self.args.operation = "park"
        self.args.stop, self.args.release = 3, 4
        self.args.seen[-1] = f"{board}=4"
        orch, issuer = dev._ORCHESTRATORS[self.args.role]
        head, branch = self.row["head"], self.row["branch"]
        self.posts[3] = self.receipt(3, "STATUS", orch, self.args.role, issuer, self.args.session,
                                     f"Park proved preparation {head} on {branch}. Keep task open and retain author.")
        self.posts[4] = self.receipt(4, "RELEASE", self.args.role, orch, self.args.session, issuer,
                                     f"Released preparation {head} after {self.posts[3]['html_url']}")
        self.status = dict(main=self.base, open_tasks=[self.row["task"]],
                           tips={str(board): self.posts[4]["html_url"]})
        self.stub("observe", return_value=self.status)
        self.remote.return_value[branch] = head
        self.checkpoint.reset_mock()

    def assert_park_refused(self):
        with self.assertRaises(ValueError):
            self.execute()
        self.assertEqual(inspect_handoffs(self.store), (self.row,))
        self.worker.assert_called_once()

    def stub(self, name, **options):
        return self.enterContext(patch.object(dev, name, **options))

    def execute(self):
        return dev.execute(self.args, dict(limit=2, revision="v1"), self.store, self.coord)


class MetaSwitch(_LocalFixture):
    route = "N"

    def test_missing_route_access_creates_no_handoff_or_author_directory(self):
        with patch.dict(os.environ, {"HOME": str(self.args.state_dir),
                                     "OTTO_DEEPSEEK_BASE_URL": "https://deepseek.example/v1"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Modal access unavailable"):
                self.execute()
        self.assertEqual(list(inspect_handoffs(self.store)), [])
        self.assertFalse((self.args.state_dir / "author-2").exists())
        self.worker.assert_not_called()

    def test_meta_binding_only_reaches_stub_author_and_never_its_proof(self):
        self.worker.return_value = python(
            "import os; from pathlib import Path; "
            "assert os.environ.get('MODAL_PROXY_TOKEN') == 'author-fixture'; "
            "assert 'META_API_KEY' not in os.environ; "
            "assert 'OTHER' not in os.environ; Path('result').write_text('pass')")
        with patch.dict(os.environ, {"MODAL_PROXY_TOKEN": "author-fixture", "OTHER": "private",
                                     "OTTO_DEEPSEEK_BASE_URL": "https://deepseek.example/v1"}):
            result = self.execute()
        self.assertNotIn("author-fixture", json.dumps(result))
        self.assertNotIn("author-fixture", repr(inspect_handoffs(self.store)))


class LocalSwitch(_LocalFixture):
    def test_ordinary_proved_work_cannot_park(self):
        self.prepare_park(177)
        self.assert_park_refused()

    def test_no_modal_configuration_no_handoff(self):
        with patch.dict(os.environ, {"MODAL_PROXY_TOKEN": ""}):
            with self.assertRaisesRegex(RuntimeError, "Modal access"):
                self.execute()
        self.assertFalse(inspect_handoffs(self.store))
        self.assertFalse((self.args.state_dir / "author-2").exists())
        self.worker.assert_not_called()

    def test_one_worker_exact_proof_no_repeat_and_explicit_release(self):
        outcome = self.execute()
        row, = inspect_handoffs(self.store)
        self.assertEqual(row["phase"], "proved")
        self.assertEqual(outcome["proof"]["head"], row["head"])
        self.assertFalse((self.coord / "result").exists())
        self.assertGreaterEqual(self.checkpoint.call_count, 3)
        with self.assertRaises((ValueError, FileExistsError)):
            self.execute()
        self.worker.assert_called_once()
        self.args.operation = "settle"
        self.stub("observe", return_value={"open_tasks": []})
        r = self.posts[2]
        t = "2026-12-12T13:13:03Z"
        body = r["body"].replace("m2\n", "m3\n").replace("RESERVE", "RELEASE").replace(
            self.posts[1]["html_url"], r["html_url"]).replace(
            "Dispatch per assignment.", "Head " + row["head"])
        body = "\n".join("from_session: "+TD_SESSION if line.startswith("from_session:") else line
                         for line in body.splitlines())
        self.posts[3] = dict(r, id=3, created_at=t, updated_at=t, body=body,
                             html_url=r["html_url"][:-1]+"3")
        with self.assertRaises(ValueError):
            self.execute()
        git(self.coord, "fetch", "-q", row["path"], row["branch"])
        git(self.coord, "update-ref", "refs/remotes/origin/main", row["head"])
        self.execute()
        self.assertEqual(inspect_handoffs(self.store)[0]["phase"], "closed")

    def test_new_task_branch_or_changed_packet_no_work(self):
        self.remote.return_value["task/"+TD+"/TD-4"] = self.base
        with self.assertRaisesRegex(ValueError, "existing task"):
            self.execute()
        self.args.packet.write_text(json.dumps({**self.p, "prompt":"different"}))
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.execute()
        self.worker.assert_not_called()
        self.assertFalse(inspect_handoffs(self.store))

    def test_lost_authority_at_activation_keeps_charge_without_work(self):
        self.checkpoint.side_effect = [None, None, None, ValueError("unread")]
        with self.assertRaisesRegex(ValueError, "unread"):
            self.execute()
        row, = inspect_handoffs(self.store)
        self.assertEqual(row["phase"], "taken")
        self.assertFalse((Path(row["path"]) / "result").exists())

    def test_failed_proof_retained(self):
        self.worker.return_value = python("open('result','w').write('red')")
        with self.assertRaisesRegex(ValueError, "proof failed"):
            self.execute()
        self.assertEqual(inspect_handoffs(self.store)[0]["phase"], "testing")


class EmptyRetirement(_LocalFixture):
    def setUp(self):
        super().setUp()
        self.worker.return_value = python("import os; os._exit(1)")
        with self.assertRaisesRegex(ValueError, "exit 1"):
            self.execute()
        self.row, = inspect_handoffs(self.store)
        self.args.operation = "retire"
        self.args.stop, self.args.release = 3, 4
        orch, issuer = dev._ORCHESTRATORS[self.args.role]
        launch = self.launch_digest = dev.sha256(self.row["launch"].encode()).hexdigest()

        self.posts[3] = self.receipt(3, "STATUS", orch, self.args.role, issuer, TD_SESSION,
                                     f"Stopped empty attempt {launch}. No outstanding work or reply.")
        self.posts[4] = self.receipt(4, "RELEASE", self.args.role, orch, TD_SESSION, issuer,
                                     f"Released empty attempt {launch} after {self.posts[3]['html_url']}")
        self.status = dict(main=self.base, open_tasks=[self.row["task"]],
                           tips={"177": self.posts[4]["html_url"]})
        self.stub("observe", return_value=self.status)

    def test_exact_external_stop_and_release_retire_once_without_worker_or_tick(self):
        out = self.execute()
        self.assertEqual(out["retired"], self.row["operation"])
        row, = inspect_handoffs(self.store)
        self.assertEqual(row["phase"], "closed")
        self.assertFalse(row["head"])
        evidence = json.loads(row["recovery"])
        self.assertEqual(evidence["stop"], self.posts[3]["html_url"])
        self.assertEqual(evidence["release"], self.posts[4]["html_url"])
        with self.assertRaises(ValueError):
            self.execute()
        self.worker.assert_called_once()
        self.assertTrue(Path(row["path"]).is_dir())

    def test_retire_under_successor_controller_with_recorded_lineage(self):
        successor = dict(limit=6, revision="v2")
        with self.assertRaisesRegex(ValueError, "different grant"):
            dev.execute(self.args, successor, self.store, self.coord)
        self.assertEqual(inspect_handoffs(self.store), (self.row,))
        out = dev.execute(self.args, dict(successor, lineage=[dict(revision="v1", limit=2)]),
                          self.store, self.coord)
        self.assertEqual(out["retired"], self.row["operation"])
        self.assertEqual(inspect_handoffs(self.store)[0]["phase"], "closed")
        self.worker.assert_called_once()

    def test_lineage_never_matches_a_different_limit(self):
        with self.assertRaisesRegex(ValueError, "different grant"):
            dev.execute(self.args, dict(limit=6, revision="v2", lineage=[dict(revision="v1", limit=3)]),
                        self.store, self.coord)
        self.assertEqual(inspect_handoffs(self.store), (self.row,))

    def test_uncertain_stop_or_wrong_receipts_preserve_charge(self):
        for ident, old, new in ((3, self.launch_digest, "someone-else"), (3, "STATUS", "ACK"),
                                (4, "RELEASE", "STATUS"), (4, self.posts[3]["html_url"], "different"),
                                (4, TD_SESSION, "other"), (4, "Released", "Do not release. Released")):
            post = self.posts[ident]
            with self.subTest(old=old), patch.dict(post, body=post["body"].replace(old, new)):
                with self.assertRaises(ValueError):
                    self.execute()
        with patch.object(dev.os, "kill", return_value=None):
            with self.assertRaisesRegex(ValueError, "PID present"):
                self.execute()
        with patch.dict(self.status, tips={"177": "newer"}):
            with self.assertRaisesRegex(ValueError, "current project"):
                self.execute()
        self.assertEqual(inspect_handoffs(self.store), (self.row,))

    def test_published_branch_or_local_work_preserves_charge(self):
        self.remote.return_value[self.row["branch"]] = self.base
        with self.assertRaisesRegex(ValueError, "published"):
            self.execute()
        del self.remote.return_value[self.row["branch"]]
        git(self.row["path"], "branch", "keep")
        with self.assertRaisesRegex(ValueError, "local refs"):
            self.execute()
        (Path(self.row["path"]) / "work").write_text("keep")
        with self.assertRaisesRegex(ValueError, "uncommitted"):
            self.execute()
        self.assertEqual(inspect_handoffs(self.store), (self.row,))

    def _set(self, **cols):
        import sqlite3
        db = sqlite3.connect(self.args.state_dir / "author-handoffs.sqlite3")
        with db:
            db.execute("UPDATE worker_handoffs SET " + ",".join(f"{k}=?" for k in cols) +
                       " WHERE operation=?", (*cols.values(), self.row["operation"]))
        db.close()

    def test_testing_row_whose_head_is_the_base_retires_once(self):
        self._set(phase="testing", head=self.base, reply=f"local-{self.args.reserve}-{self.base}")
        out = self.execute()
        self.assertEqual(out["retired"], self.row["operation"])
        self.assertEqual(inspect_handoffs(self.store)[0]["phase"], "closed")

    def test_testing_row_with_other_head_or_reply_is_retained(self):
        for head, reply in (("c" * 40, f"local-{self.args.reserve}-{'c' * 40}"),
                            (self.base, "local-999-" + self.base)):
            with self.subTest(head=head, reply=reply):
                self._set(phase="testing", head=head, reply=reply)
                with self.assertRaisesRegex(ValueError, "retain work or proof"):
                    self.execute()
        self.assertEqual(inspect_handoffs(self.store)[0]["phase"], "testing")

    def test_never_launched_taken_row_retires_once(self):
        import sqlite3
        db = sqlite3.connect(self.args.state_dir / "author-handoffs.sqlite3")
        with db:
            db.execute("UPDATE worker_handoffs SET phase='taken', launch=NULL WHERE operation=?",
                       (self.row["operation"],))
        db.close()
        row, = inspect_handoffs(self.store)
        name = dev.sha256(("unlaunched:" + row["operation"]).encode()).hexdigest()
        for ident in (3, 4):
            post = self.posts[ident]
            post["body"] = post["body"].replace(self.launch_digest, name)
        out = self.execute()
        self.assertEqual(out["retired"], row["operation"])
        closed, = inspect_handoffs(self.store)
        self.assertEqual(closed["phase"], "closed")
        self.worker.assert_called_once()

    def test_never_launched_row_with_work_is_retained(self):
        import sqlite3
        db = sqlite3.connect(self.args.state_dir / "author-handoffs.sqlite3")
        with db:
            db.execute("UPDATE worker_handoffs SET phase='taken', launch=NULL, head='abc' WHERE operation=?",
                       (self.row["operation"],))
        db.close()
        with self.assertRaisesRegex(ValueError, "retain work or proof"):
            self.execute()

    def test_non_fleet_role_without_maintenance_override_is_refused(self):
        with patch.object(dev.sys, "argv", ["dispatch", "retire", "--role", self.args.role]):
            with self.assertRaisesRegex(ValueError, "Fleet-only Cloud installation"):
                dev.main()
        self.assertEqual(inspect_handoffs(self.store), (self.row,))
        self.worker.assert_called_once()

    @unittest.skipUnless(os.name == "posix", "real registry check requires POSIX ps")
    def test_maintenance_override_refuses_stale_dispatcher_binding(self):
        import subprocess
        from scripts import dispatcher_guard

        control = self.args.state_dir
        host = control / "otto-v1"
        host.mkdir()
        (control / "otto-current").symlink_to(host)
        (host / "host.json").write_text(json.dumps(dict(
            root=str(control.parent), revision="v1", limit=2,
            index=list(self.store.binding[1:]))))
        fake_omp = control / "omp"
        fake_omp.symlink_to("/bin/sh")
        process = subprocess.Popen(
            [str(fake_omp), "-c", "read line", "--session-id", TD_SESSION],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(process.stdin.close)
        def stop():
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
        self.addCleanup(stop)
        binding = dispatcher_guard.guard(Namespace(
            action="bind", role=self.args.role, state_dir=control,
            session=TD_SESSION, generation=0, pid=process.pid))
        argv = ["dispatch", "retire", "--role", self.args.role,
                "--packet", str(self.args.packet), "--go", "1", "--reserve", "2",
                "--stop", "3", "--release", "4", "--control", str(control),
                "--session", TD_SESSION, "--pid", str(process.pid),
                "--generation", str(binding["generation"])]
        cases = (("--generation", str(binding["generation"] + 1), "stale generation"),
                 ("--session", "00000000-0000-4000-8000-000000000001",
                  "not the current dispatcher process"))
        with patch.object(dev, "guard", dispatcher_guard.guard):
            for flag, value, message in cases:
                invalid = argv.copy()
                invalid[invalid.index(flag) + 1] = value
                with self.subTest(flag=flag), patch.object(dev.sys, "argv", invalid):
                    with self.assertRaisesRegex(ValueError, message):
                        dev.main()
                self.assertEqual(inspect_handoffs(self.store), (self.row,))
        self.worker.assert_called_once()

    def test_maintenance_path_never_launches(self):
        with patch.object(dev.sys, "argv", ["dispatch", "launch", "--role", self.args.role,
                                           "--control", str(self.args.state_dir)]):
            with self.assertRaisesRegex(ValueError, "retirement only"):
                dev.main()
        self.worker.assert_called_once()

    def test_retirement_only_build_pins_the_original_installation(self):
        control = self.args.state_dir
        host = control / "otto-v1"
        host.mkdir()
        (control / "otto-current").symlink_to(host)
        cfg = dict(root=str(control.parent), revision="v1", limit=2,
                   index=list(self.store.binding[1:]))
        argv = ["dispatch", "retire", "--role", self.args.role, "--session", TD_SESSION,
                "--packet", str(self.args.packet), "--go", "1", "--reserve", "2",
                "--stop", "3", "--release", "4", "--control", str(control)]
        with patch.object(dev.sys, "argv", argv):
            for bad in (dict(index=[0, 0]), dict(revision="other"), dict(limit=3)):
                (host / "host.json").write_text(json.dumps({**cfg, **bad}))
                with self.assertRaises(ValueError):
                    dev.main()
                self.assertEqual(inspect_handoffs(self.store), (self.row,))
            (host / "host.json").write_text(json.dumps(cfg))
            self.assertEqual(dev.main()["retired"], self.row["operation"])
            self.assertEqual((control / "otto-current").resolve(), host)
            self.worker.assert_called_once()


class CapacityTests(unittest.TestCase):
    def test_limit_is_shared_and_proof_does_not_free_a_slot(self):
        rows = [dict(phase="closed"), dict(phase="active"), dict(phase="proved")]
        for limit, available in ((1, 0), (2, 0), (3, 1)):
            self.assertEqual(dev.shared_capacity(limit, rows),
                             dict(limit=limit, occupied=2, available=available))
        self.assertEqual(dev.shared_capacity(1, rows[:1])["available"], 1)
        for limit in (True, 0, -1, "2"):
            with self.assertRaises(ValueError):
                dev.shared_capacity(limit, [])


class PreparationPackets(unittest.TestCase):
    def test_exact_preparation_files_only(self):
        for project, row, route, allowed, excluded in (
            ("software-development-template", "SW-7", "S",
             ["guidance/roles/lead.md", "templates/delivery/lane.md", "templates/delivery/release.md",
              "tests/test_sw7_guidance.py"],
             ["guidance", "guidance/roles/launch.py", "guidance/../README.md", "guidance-old/test.md",
              "templates/delivery/README.md",
              "dev/agent/start.md", "dev/releases/workspace-delivery/references/astrid-execution.md"]),
            ("organisation-templates", "TM-2", "X",
             ["otto/templates.py", "otto/cli.py", "otto/config.py", "tests/test_tm2_catalogue.py",
              "tests/test_starter_wheel.py"],
             ["otto/templates.py.bak", "templates/starter/file", "guidance/start.md", "tests/test_other.py",
              "tests/test_starter_wheel.py.bak", "tests/starter/test_starter_wheel.py"]),
        ):
            packet = dict(project=project, row=row, route=route, branch="main", base="a"*40,
                          tests=["test_example"], paths=allowed, prompt="Prepare.")
            self.assertEqual(dev.packet(json.dumps(packet).encode(), "templates-dispatcher")[0], packet)
            for path in excluded:
                raw = json.dumps(dict(packet, paths=allowed + [path])).encode()
                with self.subTest(path=path), self.assertRaises(ValueError):
                    dev.packet(raw, "templates-dispatcher")

    def test_started_tm2_can_prove_across_only_the_starter_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            git(root, "init", "-q", "-b", "main")
            path = "dev/projects/declared-workspace-shapes/tasks.md"
            pack = "**Task ids:** DS-1 to DS-12.\n\n" + HEADER + (
                f"| DS-8 Build | N | — | files | tests | {DONE} |\n"
                f"| R Review | S | DS-8 | files | tests | {HOLD} |\n"
                "| DS-12 Both | N | R | files | tests | [ ] |\n")
            base = commit(root, path, pack)
            branch = "project/" + TM
            git(root, "update-ref", "refs/remotes/origin/" + branch, base)
            packet = dict(project=TM, row="TM-2", branch=branch, base=base, paths=["otto/templates.py"])
            split = pack.replace("DS-12.", "DS-12 and DS-12a.").replace("Both", "Dev") + (
                "| DS-12a Starter | N | R | files | tests | [ ] |\n")
            for file, text, safe in ((path, split, True),
                                     (path, split.replace("DS-8 Build", "DS-8 Changed"), False),
                                     (path, split, True),
                                     (f"dev/projects/{TM}/tasks.md", "changed", False)):
                main = commit(root, file, text)
                git(root, "update-ref", "refs/remotes/origin/main", main)
                with patch.object(dev, "remote_refs", return_value={"main": main, branch: base}):
                    args = (root, packet, "task/" + TM + "/TM-2")
                    with self.assertRaises(ValueError):
                        dev.current(*args)
                    if safe:
                        self.assertEqual(dev.current(*args, started=True), base)
                    else:
                        with self.assertRaises(ValueError):
                            dev.current(*args, started=True)

    def test_started_card_proves_after_a_disjoint_parallel_landing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            git(root, "init", "-q", "-b", "main")
            main = commit(root, "README.md", "main")
            git(root, "update-ref", "refs/remotes/origin/main", main)
            branch = "project/" + SW
            base = commit(root, "a.py", "a")
            packet = dict(project=SW, row="SW-3", branch=branch, base=base, paths=["b.py"])
            args = (root, packet, "task/" + SW + "/SW-3")
            git(root, "checkout", "-q", "--detach", main)
            for file, ok in (("c.py", True), ("b.py", False)):
                git(root, "checkout", "-q", "--detach", base)
                tip = commit(root, file, "parallel")
                git(root, "update-ref", "refs/remotes/origin/" + branch, tip)
                git(root, "checkout", "-q", "--detach", main)
                with patch.object(dev, "remote_refs", return_value={"main": main, branch: tip}):
                    with self.assertRaises(ValueError):
                        dev.current(*args)
                    if ok:
                        self.assertEqual(dev.current(*args, started=True), tip)
                    else:
                        with self.assertRaises(ValueError):
                            dev.current(*args, started=True)

    def test_project_base_must_have_current_preparation_packs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            git(root, "init", "-q", "-b", "main")
            project = "software-development-template"
            branch = "project/" + project
            base = commit(root, "dev/projects/organisation-templates/tasks.md", "old contract")
            git(root, "update-ref", "refs/remotes/origin/" + branch, base)
            main = commit(root, "dev/projects/organisation-templates/tasks.md", "current contract")
            git(root, "update-ref", "refs/remotes/origin/main", main)
            packet = dict(project=project, row="SW-7", branch=branch, base=base, paths=["guidance/test.md"])
            with patch.object(dev, "remote_refs", return_value={"main": main, branch: base}):
                with self.assertRaisesRegex(ValueError, "stale preparation"):
                    dev.current(root, packet, "task/" + project + "/SW-7")


class ProvedPreparation(_LocalFixture):
    route = "S"

    def setUp(self):
        super().setUp()
        contract = HEADER + (
            f"| TM-1 Contract | S | — | scope | checks | {DONE} |\n"
            f"| RS1 Review | S | TM-1 | scope | checks | {HOLD} |\n"
            f"| RS1.1 Repair | S | RS1 | scope | checks | {DONE} |\n"
            f"| RS1.2 Repair | S | RS1 | scope | checks | {DONE} |\n")
        commit(self.coord, f"dev/projects/{TM}/tasks.md", contract)
        sw = SW_OPT + "\n\n" + HEADER + (
            f"| SW-1 Contract | S | — | scope | checks | {DONE} |\n"
            f"| RS1 Review | S | SW-1 | scope | checks | {HOLD.replace('HOLD', 'ACCEPT')} |\n"
            "| SW-7 Guidance | S | RS1 | scope | checks | [ ] |\n")
        commit(self.coord, f"dev/projects/{SW}/tasks.md", sw)
        self.base = commit(self.coord, "tests/test_sw7_guidance.py", """import unittest
from pathlib import Path
class Check(unittest.TestCase):
    def test_guidance(self):
        self.assertEqual(Path('guidance/lead.md').read_text(), 'pass')
""")
        branch = "project/" + SW
        for name in ("main", branch):
            git(self.coord, "update-ref", "refs/remotes/origin/" + name, self.base)
        self.remote.return_value = {"main": self.base, branch: self.base}
        self.p.update(project=SW, row="SW-7", branch=branch, base=self.base,
                      tests=["test_sw7_guidance"], paths=["guidance/lead.md"])
        self.grant(135, 133)
        self.worker.return_value = python("from pathlib import Path; Path('guidance').mkdir(); "
                                          "Path('guidance/lead.md').write_text('pass')")
        self.prepare_park(135)

    def test_park_once_keeps_proof_author_and_open_task(self):
        self.assertEqual(self.execute()["parked"], self.row["operation"])
        self.assertEqual(self.checkpoint.call_args.kwargs["operation"], "promote")
        closed, = inspect_handoffs(self.store)
        self.assertEqual(closed, dict(self.row, phase="closed", recovery=self.posts[4]["html_url"]))
        self.assertEqual(git(closed["path"], "rev-parse", "HEAD"), self.row["head"])
        self.assertEqual(git(self.coord, "rev-parse", "HEAD"), self.base)
        with self.assertRaises(ValueError):
            self.execute()
        self.args.operation = "launch"
        del self.remote.return_value[self.row["branch"]]
        with self.assertRaisesRegex(ValueError, "retain the original preparation"):
            self.execute()
        self.assertEqual(inspect_handoffs(self.store), (closed,))
        self.worker.assert_called_once()

    def test_missing_or_moved_ref_and_unpublished_local_work_keep_charge(self):
        refs = self.remote.return_value
        with patch.dict(refs):
            del refs[self.row["branch"]]
            self.assert_park_refused()
        for name in ("main", self.p["branch"], self.row["branch"]):
            with self.subTest(name=name), patch.dict(refs, {name: "f"*40}):
                self.assert_park_refused()
        path = Path(self.row["path"])
        (path / "local.md").write_text("pending")
        self.assert_park_refused()
        commit(path, "local.md", "unpublished")
        self.assert_park_refused()

    def test_wrong_receipts_or_stale_cursors_keep_charge(self):
        for ident, old, new in ((3, self.row["head"], self.base), (3, self.row["branch"], "other"),
                                (3, "STATUS", "ACK"), (4, "RELEASE", "STATUS"),
                                (4, self.posts[3]["html_url"], "different"), (4, self.args.session, "other"),
                                (4, self.row["head"], self.base), (4, "Released", "Released other")):
            post = self.posts[ident]
            with self.subTest(old=old), patch.dict(post, body=post["body"].replace(old, new)):
                self.assert_park_refused()
        with patch.dict(self.status, open_tasks=[]):
            self.assert_park_refused()
        with patch.dict(self.status, tips={"135": "newer"}):
            self.assert_park_refused()
        with patch.object(self.args, "seen", ["174=6", "133=7", "135=2"]):
            self.assert_park_refused()
        self.checkpoint.side_effect = ValueError("unread")
        self.assert_park_refused()


class TM2AuthorBinding(unittest.TestCase):
    def test_only_exact_approved_tm2_packets_execute_on_s(self):
        tm2 = dict(project="organisation-templates", row="TM-2", route="X")
        for digest in ("4b83bbf5aacb5a3633752f2af01658da8003db84a8224b6c930f6b081e83dc52",
                       "360a2a71434cf23adb91f84c53c14ca5c3b88ac88c07021bf0dbf18ebd02ca6f"):
            self.assertEqual(dev.author_binding(tm2, digest), "S")
        approved = "360a2a71434cf23adb91f84c53c14ca5c3b88ac88c07021bf0dbf18ebd02ca6f"
        for packet, digest in ((tm2, "0" * 64), (tm2, None),
                               (dict(tm2, row="TM-3"), approved),
                               (dict(tm2, project="software-development-template"), approved),
                               (dict(tm2, route="N"), approved)):
            with self.subTest(packet=packet, digest=digest):
                self.assertEqual(dev.author_binding(packet, digest), packet["route"])


class TM2FreshPreparation(unittest.TestCase):
    TASK = "task:organisation-templates/TM-2"
    DIGEST = "f" * 64

    def rows(self, *rows):
        return tuple(dict(task=self.TASK, phase=phase, head=head) for phase, head in rows)

    def test_only_an_approved_digest_beside_the_closed_retained_row(self):
        tm2 = dict(project="organisation-templates", row="TM-2", route="X")
        retained = self.rows(("closed", dev._TM2_RETAINED))
        with patch.object(dev, "_TM2_FRESH", {self.DIGEST}):
            self.assertTrue(dev.fresh_preparation(tm2, self.DIGEST, self.TASK, retained))
            self.assertEqual(dev.author_binding(tm2, self.DIGEST), "S")
            refused = (
                (tm2, "0" * 64, retained),
                (dict(tm2, row="TM-3"), self.DIGEST, retained),
                (dict(tm2, route="S"), self.DIGEST, retained),
                (tm2, self.DIGEST, self.rows(("proved", dev._TM2_RETAINED))),
                (tm2, self.DIGEST, self.rows(("closed", "a" * 40))),
                (tm2, self.DIGEST, self.rows(("closed", dev._TM2_RETAINED), ("closed", "b" * 40))),
                (tm2, self.DIGEST, ()),
            )
            for packet, digest, rows in refused:
                with self.subTest(packet=packet, digest=digest, rows=rows):
                    self.assertFalse(dev.fresh_preparation(packet, digest, self.TASK, rows))
        self.assertFalse(dev.fresh_preparation(tm2, self.DIGEST, self.TASK, retained))


class TD5aReleased(unittest.TestCase):
    PATHS = [
        "tests/fixtures/task_dispatch/td-5a/case.json",
        "tests/test_dispatch_dev_adoption.py",
        "dev/delivery.py",
        "dev/otto.toml",
        "dev/projects/task-dispatch-and-flow/evidence/td-5a.md",
        "dev/transitions/dispatch/manifest.toml",
        "dev/transitions/task-accept.toml",
        "dev/transitions/task-claim.toml",
        "dev/transitions/task-release.toml",
    ]

    def test_released_td5a_packet_passes_board_scope(self):
        dev.board_scope(dict(project="task-dispatch-and-flow", row="TD-5a", route="N", paths=self.PATHS))

    def test_other_rows_may_write_former_td5a_paths(self):
        dev.board_scope(dict(project="agent-hosts-and-boards", row="HB-2e", route="N",
                             paths=["dev/transitions/task-claim.toml"]))

    def test_remaining_board_rules_hold(self):
        with self.assertRaisesRegex(ValueError, "separate owner decision"):
            dev.board_scope(dict(project="declared-transitions", row="DT-6", route="N", paths=["x"]))
        with self.assertRaisesRegex(ValueError, "fresh approved private trial"):
            dev.board_scope(dict(project="declared-transitions", row="dt-5", route="N", paths=["x"]))

    def test_td5a_guarded_under_replacement(self):
        go = dict(id=1, created_at="2026-12-13T20:00:00+00:00")
        reserve = dict(id=2, created_at="2026-12-13T20:01:00+00:00")
        cfg = dict(limit=6, grants_after="2026-12-13T02:02:11Z")
        dev.replacement_guard(cfg, dict(project="task-dispatch-and-flow", row="TD-5a", route="N",
                                        paths=self.PATHS), go, reserve)


class PredecessorBinding(unittest.TestCase):
    OLD, NEW = "1" * 40, "2" * 40

    class Job:
        def __init__(self, store, choice, *, permit, verify, scratch, limit):
            self.permit, self.limit = permit, limit

        def _digest(self, grant):
            return f"{grant.policy}|{self.limit}"

    def bind(self, row_binding, lineage, op="go-1", policy=None):
        grant = Namespace(policy=policy or self.NEW + "-abc")
        cfg = dict(revision=self.NEW, limit=6, lineage=lineage)
        args = Namespace(state_dir="/s")
        choice = Namespace(grant="go-1")
        rows = [dict(operation=op, binding=row_binding)]
        with patch.object(dev, "ReservedDispatch", self.Job), \
                patch.object(dev, "inspect_handoffs", return_value=rows), \
                patch.object(dev, "replace", lambda g, policy: Namespace(policy=policy)):
            job = self.Job(None, choice, permit=grant, verify=None, scratch="/s", limit=6)
            return dev.predecessor_binding(job, None, choice, grant, None, args, cfg)

    def test_live_binding_is_kept(self):
        job = self.bind(self.NEW + "-abc|6", [dict(revision=self.OLD, limit=3)])
        self.assertEqual((job.permit.policy, job.limit), (self.NEW + "-abc", 6))

    def test_recorded_predecessor_revision_and_limit_match_exactly(self):
        job = self.bind(self.OLD + "-abc|3", [dict(revision=self.NEW, limit=3), dict(revision=self.OLD, limit=3)])
        self.assertEqual((job.permit.policy, job.limit), (self.OLD + "-abc", 3))

    def test_same_revision_older_limit(self):
        job = self.bind(self.NEW + "-abc|3", [dict(revision=self.NEW, limit=3)])
        self.assertEqual(job.limit, 3)

    def test_unrecorded_binding_stays_refusable(self):
        job = self.bind("f" * 40 + "-abc|6", [dict(revision=self.OLD, limit=3)])
        self.assertEqual((job.permit.policy, job.limit), (self.NEW + "-abc", 6))
        job = self.bind(self.OLD + "-abc|3", [])
        self.assertEqual(job.permit.policy, self.NEW + "-abc")

    def test_no_journal_row_or_pinned_policy_is_untouched(self):
        self.assertEqual(self.bind(self.OLD + "-abc|3", [dict(revision=self.OLD, limit=3)], op="go-2").limit, 6)
        pinned = self.bind(self.OLD + "-abc|3", [dict(revision=self.OLD, limit=3)], policy="f" * 40 + "-abc")
        self.assertEqual(pinned.permit.policy, "f" * 40 + "-abc")

    def test_malformed_lineage_refused(self):
        for bad in ([dict(revision="Not-a-rev!", limit=3)], [dict(revision=self.OLD, limit=7)],
                    [dict(revision=self.OLD, limit=3, extra=1)], ["x"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.bind(self.OLD + "-abc|3", bad)


class RouteOverrides(unittest.TestCase):
    P = dict(project="organisation-templates", row="TM-2.1", route="X")

    def test_override_changes_only_the_author_host(self):
        cfg = {"route_overrides": {"organisation-templates:X": "S"}}
        self.assertEqual(dev.author_binding(self.P, "d" * 64, cfg), "S")
        self.assertEqual(dev.author_binding(dict(self.P, route="N"), "d" * 64, cfg), "N")
        self.assertEqual(dev.author_binding(self.P, "d" * 64, {}), "X")
        self.assertEqual(dev.author_binding(self.P, "d" * 64), "X")

    def test_only_template_projects_and_known_routes(self):
        for table in ({"task-dispatch-and-flow:X": "S"}, {"organisation-templates:X": "Q"},
                      {"organisation-templates": "S"}, {"organisation-templates:X:Y": "S"}, ["x"]):
            with self.subTest(table=table), self.assertRaisesRegex(ValueError, "invalid route overrides"):
                dev.author_binding(self.P, "d" * 64, {"route_overrides": table})

    def test_tm2_pinned_digests_unchanged(self):
        p = dict(project="organisation-templates", row="TM-2", route="X")
        digest = next(iter(dev._TM2_FRESH))
        self.assertEqual(dev.author_binding(p, digest), "S")
        self.assertEqual(dev.author_binding(p, "e" * 64), "X")


class HostLimit(unittest.TestCase):
    def test_limit_from_one_to_six_only(self):
        go = dict(id=1, created_at="2026-12-13T18:30:00+00:00")
        reserve = dict(id=2, created_at="2026-12-13T18:31:00+00:00")
        packet = dict(project="agent-hosts-and-boards", row="HB-2e", route="N",
                      paths=["otto/boards.py"])
        for limit in (1, 3, 6):
            cfg = dict(limit=limit, grants_after="2026-12-13T02:02:11Z")
            with self.subTest(limit=limit):
                dev.replacement_guard(cfg, packet, go, reserve)
        for limit in (0, 7, "3", 2.0, None):
            cfg = dict(limit=limit, grants_after="2026-12-13T02:02:11Z")
            with self.subTest(limit=limit), self.assertRaises(Exception):
                dev.replacement_guard(cfg, packet, go, reserve)

    def test_shared_capacity_counts_every_unsettled_author(self):
        rows = [dict(phase="active"), dict(phase="proved"), dict(phase="closed")]
        self.assertEqual(dev.shared_capacity(3, rows), {"limit": 3, "occupied": 2, "available": 1})


class PacketTestNames(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        git(self.repo, "init", "-q", "-b", "main")
        commit(self.repo, "tests/test_top.py", "")
        self.base = commit(self.repo, "tests/skills/test_inherited_guidance.py", "")

    def check(self, tests, paths=("tests/test_top.py",)):
        dev.check_test_names(self.repo, self.base, tests, list(paths))

    def test_names_that_import_under_the_proof_loader_pass(self):
        self.check(["test_top", "test_top.Case.test_one", "skills.test_inherited_guidance.Case"])

    def test_a_module_the_author_may_add_passes(self):
        self.check(["test_new.Case"], paths=("tests/test_new.py",))

    def test_a_nested_module_named_by_its_stem_is_refused_with_its_import_name(self):
        with self.assertRaisesRegex(ValueError, "test_inherited_guidance does not import"
                                    ".*did you mean skills.test_inherited_guidance$"):
            self.check(["test_inherited_guidance"])

    def test_a_missing_module_is_refused(self):
        with self.assertRaisesRegex(ValueError, "test_absent does not import from tests/ or the root$"):
            self.check(["test_absent"])


class IntegrationBranchAndTestForms(unittest.TestCase):
    def test_task_dispatch_repairs_land_on_their_project_branch(self):
        for project, expected in (("task-dispatch-and-flow", "project/task-dispatch-and-flow"),
                                  ("organisation-templates", "project/organisation-templates"),
                                  ("declared-transitions", "project/declared-transitions")):
            p = dict(project=project, row="X-1", branch=f"repair/{project}/X-1")
            self.assertEqual(dev.integration_branch(p), expected)
        self.assertEqual(dev.integration_branch(dict(project="task-dispatch-and-flow", row="X-1",
                                                     branch="main")), "main")

    def test_packet_accepts_a_nested_test_module_and_still_refuses_non_tests(self):
        import re
        regex = r"(?:\w+\.)*test_\w+(?:\.\w+)*"
        self.assertIn(regex, Path(dev.__file__).read_text())
        for ok in ("test_top", "skills.test_inherited_guidance", "skills.test_x.Case.test_y"):
            self.assertTrue(re.fullmatch(regex, ok), ok)
        for bad in ("skills", "skills.helpers", "os.system", "test-x"):
            self.assertFalse(re.fullmatch(regex, bad), bad)


class CheckpointSource(unittest.TestCase):
    def test_launch_checkpoint_runs_this_controllers_copy_in_the_coordinator(self):
        args = Namespace(role="templates-dispatcher", state_dir=Path("/state"), session="s",
                         pid=1, generation=2, seen=["174=1", "133=2", "134=3"])
        p = dict(project="organisation-templates", row="TM-2.1")
        ran = []

        def run(argv, **kw):
            ran.append((argv, kw))
            return Namespace(returncode=0, stdout=json.dumps({"current": True}))

        with patch.object(dev.subprocess, "run", side_effect=run):
            dev.checkpoint(Path("/coord"), args, p)
        argv, kw = ran[0]
        script = Path(argv[2])
        self.assertTrue(script.is_absolute())
        self.assertEqual(script, dev.HERE / "scripts" / "lane_checkpoint.py")
        self.assertTrue(script.is_file())
        self.assertEqual(kw["cwd"], Path("/coord"))


class TemplatesSettleOnProjectTick(unittest.TestCase):
    TM = dict(project="organisation-templates", row="TM-2")

    def closed(self, open_tasks, progress_closed, p=None):
        card = Namespace(progress_closed=progress_closed)
        with patch.object(dev, "observe", return_value={"open_tasks": open_tasks}), \
             patch("scripts.otto_dev_eligibility._cards", return_value={"TM-2": card}):
            return dev.task_closed(Path("/coord"), "templates-dispatcher", "t/TM-2", p or self.TM)

    def test_project_branch_tick_settles_a_templates_card(self):
        self.assertTrue(self.closed(["t/TM-2"], True))
        self.assertFalse(self.closed(["t/TM-2"], False))
        self.assertTrue(self.closed([], False))

    def test_other_projects_still_need_main(self):
        p = dict(project="task-dispatch-and-flow", row="TM-2")
        self.assertFalse(self.closed(["t/TM-2"], True, p))
        self.assertTrue(self.closed([], True, p))


class TemplatesLandedOnBranch(unittest.TestCase):
    P = dict(project="organisation-templates", row="TM-2", branch="project/organisation-templates")

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        git(self.root, "init", "-q")
        base = commit(self.root, "a", "base")
        self.stale = commit(self.root, "b", "first attempt")
        git(self.root, "checkout", "-q", base)
        (self.root / "c").write_text("work")
        git(self.root, "add", "c")
        git(self.root, "commit", "-qm", "Record author work for task:organisation-templates/TM-2")
        self.landed = git(self.root, "rev-parse", "HEAD")
        self.other = commit(self.root, "d", "other")
        git(self.root, "update-ref", "refs/remotes/origin/project/organisation-templates", self.other)
        self.tick = self.enterContext(patch("scripts.otto_dev_eligibility._cards",
                                            return_value={"TM-2": Namespace(progress_closed=True)}))

    def check(self, head, body, p=None):
        dev.landed_on_branch(self.root, p or self.P, head, body)

    def test_head_on_branch_needs_nothing_else(self):
        self.check(self.landed, "")

    def test_rerecorded_work_named_in_release(self):
        self.check(self.stale, f"Head {self.stale}\nLanded {self.landed}")

    def test_refusals(self):
        with self.assertRaisesRegex(ValueError, "not on the project branch"):
            self.check(self.stale, f"Head {self.stale}")
        with self.assertRaisesRegex(ValueError, "not this card's author work"):
            self.check(self.stale, f"Landed {self.other}")
        with self.assertRaises(dev.WorkspaceError):
            self.check(self.stale, f"Landed {self.landed}", dict(self.P, project="task-dispatch-and-flow"))
        self.tick.return_value = {"TM-2": Namespace(progress_closed=False)}
        with self.assertRaisesRegex(ValueError, "not ticked"):
            self.check(self.stale, f"Landed {self.landed}")


    def test_a_repair_already_carried_to_main_has_landed(self):
        other = dict(project="declared-transitions", row="R1.5", branch="repair/declared-transitions/R1.5")
        git(self.root, "update-ref", "refs/remotes/origin/project/declared-transitions", self.other)
        git(self.root, "update-ref", "refs/remotes/origin/main", self.landed)
        dev.landed_on_branch(self.root, other, self.landed, "")
        with self.assertRaises(dev.WorkspaceError):
            dev.landed_on_branch(self.root, other, self.stale, "")

    def test_templates_repair_lands_on_its_project_branch(self):
        repair = dict(self.P, row="TM-2", branch="repair/organisation-templates/TM-2")
        self.assertEqual(dev.integration_branch(repair), "project/organisation-templates")
        self.check(self.landed, "", repair)
        self.check(self.stale, f"Landed {self.landed}", repair)
        other = dict(project="declared-transitions", row="DT-5", branch="repair/declared-transitions/DT-5")
        self.assertEqual(dev.integration_branch(other), "project/declared-transitions")
        self.assertEqual(dev.integration_branch(dict(other, branch="main")), "main")


class Reprove(unittest.TestCase):
    def setUp(self):
        self.job = Namespace(reconcile=unittest.mock.Mock(),
                             prove=unittest.mock.Mock(return_value=Namespace(head="h" * 40)))
        self.args = Namespace(reserve=42)
        self.choice = Namespace(grant="go-1", task="t/TM-2.1")
        self.row = dict(operation="go-1", phase="testing", head="h" * 40, reply="local-42-h",
                        integration=None, launch="agent-pid-999999")

    def run_with(self, row):
        with patch.object(dev, "inspect_handoffs", return_value=[row]):
            return dev.reprove(self.job, "agent", self.args, None, self.choice)

    def test_retries_identical_proof_after_the_author_exits(self):
        with patch.object(dev.os, "kill", side_effect=ProcessLookupError):
            self.assertEqual(self.run_with(self.row), dict(reproved="t/TM-2.1", head="h" * 40))
        stopped = self.job.reconcile.call_args.kwargs["observe_stopped"](self.row)
        self.assertEqual(stopped, "reprove-42-pid-999999-exited")
        self.job.prove.assert_called_once_with("agent", "h" * 40, "local-42-h")

    def test_refusals(self):
        with patch.object(dev.os, "kill", return_value=None), \
                self.assertRaisesRegex(ValueError, "worker PID present"):
            self.run_with(self.row)
        for change, reason in ((dict(phase="active"), "no interrupted proof"),
                               (dict(integration="{}"), "no interrupted proof"),
                               (dict(launch="other-pid-1"), "unknown worker")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, reason):
                self.run_with(dict(self.row, **change))
        self.job.reconcile.assert_not_called()


class Supersede(unittest.TestCase):
    HEAD = "d" * 40
    P = dict(project="task-dispatch-and-flow", row="TD-5a")

    def setUp(self):
        self.row = dict(phase="testing", head=self.HEAD, integration=None, launch="agent-pid-999999")
        stop = {"html_url": "u/stop", "body": "h\n\nStopped red attempt " + self.HEAD +
                " preserved on repair/task-dispatch-and-flow/TD-5a. Repair continues under a new GO."
                "\nSigned: x"}
        release = {"html_url": "u/rel", "body": "h\n\nReleased red attempt " + self.HEAD +
                   " after u/stop\nSigned: x"}
        self.refs = {"main": "m" * 40, "repair/task-dispatch-and-flow/TD-5a": self.HEAD}
        for name, value in (("release_pair", (stop, release)), ("guard", None),
                            ("observe", {"open_tasks": ["t/TD-5a"], "main": "m" * 40,
                                         "tips": {"177": "u/rel"}})):
            self.enterContext(patch.object(dev, name, return_value=value))
        self.enterContext(patch.object(dev, "remote_refs", side_effect=lambda *a: self.refs))
        self.enterContext(patch.object(dev, "_git", return_value=self.HEAD))
        self.kill = self.enterContext(patch.object(dev.os, "kill", side_effect=ProcessLookupError))

        def reconcile(agent, *, observe_stopped, confirm_release):
            self.evidence = observe_stopped(dict(self.row)), confirm_release(None, dict(self.row))
        self.job = Namespace(choice=Namespace(task="t/TD-5a", grant="go-1", base="b" * 40), path=Path("/w"),
                             permit=Namespace(task_branch="task/task-dispatch-and-flow/TD-5a"),
                             reconcile=reconcile)

    def run_it(self):
        return dev.supersede(self.job, "agent", Namespace(role="transitions-dispatch-manager"),
                             Path("/c"), 177, {}, "d", self.P)

    def test_closes_a_preserved_red_attempt(self):
        self.assertEqual(self.run_it()["head_preserved_on"], "repair/task-dispatch-and-flow/TD-5a")
        self.assertEqual(self.evidence, ("u/stop", "u/rel"))

    def test_refusals(self):
        for change, reason in ((dict(phase="active"), "red proof"), (dict(head=None), "red proof"),
                               (dict(launch="x-pid-1"), "unknown worker")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, reason):
                self.row = dict(self.row, **change)
                self.run_it()
            self.setUp()
        self.refs["repair/task-dispatch-and-flow/TD-5a"] = "e" * 40
        with self.assertRaisesRegex(ValueError, "not preserved"):
            self.run_it()
        self.kill.side_effect = None
        with self.assertRaisesRegex(ValueError, "PID present"):
            self.run_it()


class HeadlessSupersede(Supersede):
    """A launch refused after the author committed leaves an active row with no
    recorded head; the clone's task branch is the preserved candidate (#134/7717002647)."""

    def setUp(self):
        super().setUp()
        self.row = dict(phase="active", head=None, reply=None, integration=None,
                        launch="agent-pid-999999")

    def test_refusals(self):
        self.row["reply"] = "local-1-x"
        with self.assertRaisesRegex(ValueError, "red proof"):
            self.run_it()
        self.row["reply"] = None
        with patch.object(dev, "_git", return_value=self.job.choice.base):
            with self.assertRaisesRegex(ValueError, "red proof"):
                self.run_it()
        self.refs["repair/task-dispatch-and-flow/TD-5a"] = "e" * 40
        with self.assertRaisesRegex(ValueError, "not preserved"):
            self.run_it()


class TemplatesSupersede(Supersede):
    """TM-2.1's row exists only on project/organisation-templates (#134/7689550979)."""
    HEAD = "d" * 40
    P = dict(project="organisation-templates", row="TM-2.1")

    def setUp(self):
        super().setUp()
        self.row = dict(self.row)
        for name in ("release_pair",):
            stop, release = dev.release_pair()
            stop = dict(stop, body=stop["body"].replace("task-dispatch-and-flow/TD-5a",
                                                        "organisation-templates/TM-2.1"))
            self.enterContext(patch.object(dev, name, return_value=(stop, release)))
        self.enterContext(patch.object(dev, "observe", return_value={
            "open_tasks": [], "main": "m" * 40, "tips": {"134": "u/rel"}}))
        self.refs = {"main": "m" * 40, "repair/organisation-templates/TM-2.1": self.HEAD}
        self.cards = self.enterContext(patch("scripts.otto_dev_eligibility._cards",
                                             return_value={"TM-2.1": Namespace(progress_closed=False)}))
        self.job.choice.task = "t/TM-2.1"
        self.job.permit.task_branch = "task/organisation-templates/TM-2.1"

    def run_it(self):
        return dev.supersede(self.job, "agent", Namespace(role="templates-dispatcher"),
                             Path("/c"), 134, {}, "d", self.P)

    def test_closes_a_preserved_red_attempt(self):
        self.assertEqual(self.run_it()["head_preserved_on"], "repair/organisation-templates/TM-2.1")
        self.assertEqual(self.evidence, ("u/stop", "u/rel"))

    def test_refusals(self):
        self.refs["repair/organisation-templates/TM-2.1"] = "e" * 40
        with self.assertRaisesRegex(ValueError, "not preserved"):
            self.run_it()

    def test_ticked_or_missing_project_row_is_not_open(self):
        for cards in ({"TM-2.1": Namespace(progress_closed=True)}, {}):
            with self.subTest(cards=cards), self.assertRaisesRegex(ValueError, "reconcile current project"):
                self.cards.return_value = cards
                self.run_it()

    def test_other_projects_still_read_main(self):
        self.assertFalse(dev.task_open(Path("/c"), "t/TD-5a", dict(project="task-dispatch-and-flow", row="TD-5a"),
                                       {"open_tasks": []}))
        self.assertTrue(dev.task_open(Path("/c"), "t/TD-5a", dict(project="task-dispatch-and-flow", row="TD-5a"),
                                      {"open_tasks": ["t/TD-5a"]}))


class ProofGateConfig(unittest.TestCase):
    def tearDown(self):
        dev.dispatch_workspace.PROOF_GATE = None

    def test_host_json_sets_the_gate(self):
        self.assertIsNone(dev.configure_proof_gate({}))
        gate = dev.configure_proof_gate({"proof_lock": "~/x/proof.flock", "proof_min_free_gib": 15,
                                         "proof_lock_wait_min": 30})
        self.assertIs(dev.dispatch_workspace.PROOF_GATE, gate)
        self.assertEqual((gate.lock, gate.min_free_bytes, gate.wait_seconds),
                         (Path("~/x/proof.flock").expanduser(), 15 * 2**30, 1800))
        for bad in ({"proof_lock": ""}, {"proof_lock": 1}, {"proof_lock": "l", "proof_min_free_gib": -1},
                    {"proof_lock": "l", "proof_lock_wait_min": True}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "invalid proof gate"):
                dev.configure_proof_gate(bad)


class RepairBranch(unittest.TestCase):
    def test_packet_may_base_on_its_own_repair_branch_only(self):
        p = dict(project="task-dispatch-and-flow", row="TD-5a")
        self.assertEqual(dev.repair_branch(p), "repair/task-dispatch-and-flow/TD-5a")
        self.assertNotEqual(dev.repair_branch(dict(p, row="TD-5b")), dev.repair_branch(p))
