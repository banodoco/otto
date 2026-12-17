"""A landed proof releases capacity without marking the task complete."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from scripts import otto_dev_dispatch as dev


class ReleaseLanded(unittest.TestCase):
    def setUp(self):
        self.row = dict(operation="go-1", phase="proved", agent="worker", head="a"*40,
                        reply="proof", integration=None)
        self.job = SimpleNamespace(operation="go-1", store=object(),
                                   choice=SimpleNamespace(task="task:shared-github-reads/GH-1"),
                                   permit=SimpleNamespace(task_branch="task/shared-github-reads/GH-1"),
                                   path="/workspace")
        self.job.settle = Mock()
        self.args = SimpleNamespace(role="fleet-dispatcher", release=4, seen=["174=1","422=2","424=4"])
        self.release = {"html_url": "https://github.com/banodoco/otto/issues/424#issuecomment-4"}
        self.status = dict(main="b"*40, open_tasks=[self.job.choice.task], tips={"424":self.release["html_url"]})
        self.p = dict(branch="main")
        self.refs = {"main":"b"*40}
        self.patches = [
            patch.object(dev, "inspect_handoffs", return_value=[self.row]),
            patch.object(dev, "release_pair", return_value=({"html_url":"stop"}, self.release)),
            patch.object(dev, "confirm_statement"),
            patch.object(dev, "observe", return_value=self.status),
            patch.object(dev, "remote_refs", return_value=self.refs),
            patch.object(dev, "guard"),
            patch.object(dev, "_git", side_effect=lambda *a: {"rev-parse":self.row["head"] if a[-1]=="HEAD" else "b"*40,
                                                                "status":"", "merge-base":""}[a[1]])
        ]
        for p in self.patches:self.enterContext(p)

    def invoke(self):
        return dev.release_landed_fleet(self.job, "worker", self.args, "/coord", 424, {}, "digest", self.p)

    def test_optional_host_role_restriction(self):
        dev.require_host_role("fleet-dispatcher", {"allowed_roles":["fleet-dispatcher"]})
        dev.require_host_role("boards-hosts-manager", {})
        for invalid in ({"allowed_roles":["fleet-dispatcher"]}, {"allowed_roles":[]},
                        {"allowed_roles":["fleet-dispatcher","fleet-dispatcher"]},
                        {"allowed_roles":["unknown"]}):
            with self.assertRaises(ValueError):
                dev.require_host_role("boards-hosts-manager", invalid)

    def test_release_keeps_original_proof(self):
        result = self.invoke()
        self.assertEqual(result["head"], self.row["head"])
        callback = self.job.settle.call_args.kwargs["confirm_release"]
        self.assertEqual(callback(None, self.row), self.release["html_url"])
        with self.assertRaises(ValueError):
            callback(None, {**self.row, "head":"c"*40})

    def test_wrong_state_or_moving_source_cannot_free_slot(self):
        for changed in (dict(phase="active"), dict(head=None), dict(reply=None), dict(agent="other")):
            with self.subTest(changed=changed), patch.dict(self.row, changed):
                with self.assertRaises(ValueError):self.invoke()
        self.refs["main"] = "c"*40
        with self.assertRaises(ValueError):self.invoke()
        self.job.settle.assert_not_called()

    def test_nonancestor_cannot_free_slot(self):
        old = dev._git.side_effect
        def git(*args):
            if args[1] == "merge-base":raise dev.WorkspaceError("not landed")
            return old(*args)
        dev._git.side_effect = git
        with self.assertRaises(dev.WorkspaceError):self.invoke()
        self.job.settle.assert_not_called()
