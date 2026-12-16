"""No live dispatcher, credential, network, reservation or board side effects."""
import argparse
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    import lane_checkpoint as gate


def link(board, number):
    return f"https://github.com/banodoco/otto/issues/{board}#issuecomment-{number}"


def issue(board, *ids, previous=None):
    return {"number": board, "state": "OPEN", "comments": {
        "nodes": [{"url": link(board, comment)} for comment in ids],
        "pageInfo": {"hasPreviousPage": bool(previous), "startCursor": previous}}}


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.identity = argparse.Namespace(role="boards-hosts-manager", state_dir=Path(directory),
                                           action="bind", generation=0, pid=123, session=str(uuid4()))
        self.processes = self.enterContext(patch.object(gate.dispatcher_guard, "processes"))
        self.processes.return_value = ({123: "start"}, {123: {self.identity.session}})
        gate.dispatcher_guard.guard(self.identity)
        self.boards = {f"b{n}": issue(n, 7000000000 + n) for n in (174, 176, 130)}
        self.seen = ["174=7000000174", "176=7000000176", "130=7000000130"]
        self.read = self.enterContext(patch.object(gate, "read_boards", return_value=self.boards))
        self.enterContext(patch.object(gate.review_budget, "git", side_effect=self.git))
        self.reserve = self.enterContext(patch.object(gate.review_budget, "run"))

    @staticmethod
    def git(command, *args):
        if command == "rev-parse":
            return "a" * 40
        return (ROOT / args[0].split(":")[1]).read_text(encoding="utf-8")

    def invoke(self, op="launch", row="DS-8", project="declared-workspace-shapes",
               generation="1", expected=1):
        output = io.StringIO()
        with redirect_stdout(output):
            code = gate.main([self.identity.role, op, "--project", project, "--row", row,
                              "--state-dir", str(self.identity.state_dir),
                              "--session", self.identity.session, "--pid", "123",
                              "--generation", generation, "--seen", *self.seen])
        result = json.loads(output.getvalue())
        self.assertEqual(code, expected, result)
        self.assertFalse(result["review_launch"])
        self.assertEqual(result["current"], code == 0)
        self.reserve.assert_not_called()
        return result

    def test_fresh_binding_and_three_boards_only(self):
        for op in ("launch", "resume", "promote"):
            self.invoke(op, expected=0)
        self.assertEqual(self.read.call_count, 3)
        self.assertIn("verify", self.invoke("promote", "R", expected=0)["next"])
        self.assertIn("outside", self.invoke(project="declared-transitions")["error"])
        self.assertIn("ordinary", self.invoke(row="DS-8-review")["error"])

    def test_transitions_lane_annotated_route(self):
        self.identity.role = "transitions-dispatch-manager"
        self.identity.session = str(uuid4())
        self.processes.return_value = ({123: "later"}, {123: {self.identity.session}})
        gate.dispatcher_guard.guard(self.identity)
        self.seen = ["174=1", "175=2", "177=3"]
        self.read.return_value = {"b174": issue(174, 1), "b175": issue(175, 2), "b177": issue(177, 3)}
        self.invoke("resume", "TD-3", "task-dispatch-and-flow", expected=0)

    def test_templates_lane_uses_only_its_project_lane_and_shared_lead(self):
        self.assertEqual(set(gate.LANES), set(gate.dispatcher_guard.ROLES))
        # Fleet projects are lane-mapped for checkpoint/grant purposes but are
        # outside the dispatch-mechanism review-limits PROJECTS scope.
        fleet_projects = {"fleet-qualification", "managed-worker-startup",
                          "shared-github-reads", "session-log-backup",
                          "session-history-and-recovery", "managed-worker-retirement",
                          "aws-worker-environment"}
        self.assertEqual({slug for _, projects in gate.LANES.values() for slug in projects},
                         set(gate.review_budget.PROJECTS) | fleet_projects)
        self.identity.role = "templates-dispatcher"
        self.identity.session = str(uuid4())
        self.processes.return_value = ({123: "new"}, {123: {self.identity.session}})
        gate.dispatcher_guard.guard(self.identity)
        for project, task, board in (("organisation-templates", "TM-1", 134),
                                     ("software-development-template", "SW-1", 135)):
            with self.subTest(project=project):
                self.seen = ["174=1", "133=2", f"{board}=3"]
                self.read.return_value = {"b174": issue(174, 1), "b133": issue(133, 2),
                                          f"b{board}": issue(board, 3)}
                self.invoke("launch", task, project, expected=0)
                self.assertIn("no per-card", self.invoke("review", task, project)["error"])
                self.seen[-1] = ("135=3" if board == 134 else "134=3")
                self.assertIn("expected exactly", self.invoke("launch", task, project)["error"])
        self.assertIn("outside", self.invoke()["error"])

    def test_fleet_project_choices_parse(self):
        import uuid
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/lane_checkpoint.py"),
                 "fleet-dispatcher", "launch", "--project", "fleet-qualification",
                 "--row", "FQ-0", "--state-dir", tmp,
                 "--session", str(uuid.uuid4()), "--pid", "1", "--generation", "1",
                 "--seen", "422=1", "429=1", "174=1"],
                capture_output=True, text=True, timeout=20)
        self.assertNotIn("invalid choice", result.stderr)
        self.assertNotEqual(result.returncode, 2)

    def test_templates_rows_read_from_project_branch_when_present(self):
        self.identity.role = "templates-dispatcher"
        self.identity.session = str(uuid4())
        self.processes.return_value = ({123: "new"}, {123: {self.identity.session}})
        gate.dispatcher_guard.guard(self.identity)
        self.seen = ["174=1", "133=2", "134=3"]
        self.read.return_value = {"b174": issue(174, 1), "b133": issue(133, 2), "b134": issue(134, 3)}
        main = (ROOT / "dev/projects/organisation-templates/tasks.md").read_text(encoding="utf-8")
        branch = main + "\n| TM-9.1 Repair | S | TM-2 | x | y |\n"
        shown = []

        def git(command, *args, project_ref=True):
            if command == "rev-parse":
                if "project/" in args[-1]:
                    if not project_ref:
                        raise ValueError("missing ref")
                    return "b" * 40
                return "a" * 40
            shown.append(args[0])
            return branch if args[0].startswith("b" * 40) else main

        with patch.object(gate.review_budget, "git", side_effect=git):
            self.invoke("launch", "TM-9.1", "organisation-templates", expected=0)
            self.assertTrue(shown[-1].startswith("b" * 40 + ":dev/projects/organisation-templates/"))
        with patch.object(gate.review_budget, "git",
                          side_effect=lambda c, *a: git(c, *a, project_ref=False)):
            error = self.invoke("launch", "TM-9.1", "organisation-templates")["error"]
            self.assertIn("on fetched origin/main", error)
        self.seen = ["174=1", "176=2", "130=3"]
        self.identity.role = "boards-hosts-manager"

    def test_stale_board_links_all_unread_even_across_pages(self):
        self.boards["b174"] = issue(174, 7000000174, 8000000174)
        self.boards["b130"] = issue(130, 8000000131, previous="earlier")
        self.read.side_effect = [self.boards, {"b130": issue(130, 7000000130, 8000000130)}]
        self.assertEqual(self.invoke("promote")["unread"], {
            "174": [link(174, 8000000174)],
            "130": [link(130, 8000000130), link(130, 8000000131)]})

    def test_stale_generation_and_duplicate_dispatcher(self):
        self.assertIn("stale generation", self.invoke(generation="2")["error"])
        self.processes.return_value = ({123: "start", 456: "later"},
                                       {123: {self.identity.session}, 456: {self.identity.session}})
        self.assertIn("duplicate", self.invoke()["error"])
        self.read.assert_not_called()

    def test_refuse_reviews_and_aliases(self):
        self.assertIn("no per-card", self.invoke("review")["error"])
        self.assertIn("direct reviewer", self.invoke("resume", "R")["error"])
        self.assertIn("consumed", self.invoke("review", "RS1")["error"])
        with patch.object(gate.review_budget, "parse", return_value={"R": (0, 1)}), \
                patch.object(gate.review_budget, "require_ready"):
            self.assertIn("review_budget.py start", self.invoke("review", "R", expected=0)["next"])

    def test_unavailable_deleted_or_partial_reads_and_wrong_cursors(self):
        self.read.side_effect = subprocess.TimeoutExpired("gh", 20)
        self.invoke()
        self.read.side_effect = None
        self.boards["b176"] = issue(176, 8000000176)
        self.assertIn("cannot locate", self.invoke()["error"])
        self.boards["b176"] = None
        self.invoke()
        self.seen[2] = "176=7000000176"
        self.assertIn("expected exactly", self.invoke()["error"])


class GraphQLTests(unittest.TestCase):
    def test_partial_graphql_with_errors_and_cli_failure_are_refused(self):
        for rc, data in ((0, '{"errors":[{}],"data":{"repository":{}}}'), (1, "{}")):
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], rc, data)):
                with self.assertRaises(ValueError):
                    gate.read_boards({174: None, 176: None, 130: None})
