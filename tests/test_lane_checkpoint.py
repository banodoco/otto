"""No live dispatcher, credential, network, reservation or board side effects."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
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
    from check_review_limits import Reviews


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
        self.reviews = self.enterContext(patch.object(
            gate.review_budget, "recorded_reviews", return_value=gate.review_budget.NO_REVIEWS))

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
        # The counted ledger keeps its six projects; the practices pack is manifest-declared.
        self.assertEqual({slug for _, projects in gate.LANES.values() for slug in projects},
                         set(gate.review_budget.PROJECTS) | {"workspace-operating-practices"})
        self.assertNotIn("workspace-operating-practices", gate.review_budget.PROJECTS)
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
        self.reviews.assert_not_called()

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
        self.assertIn("duplicate", self.invoke()["error"])
        self.seen[2] = "135=7000000135"
        self.assertIn("expected exactly", self.invoke()["error"])

    def practices(self, session=None):
        self.identity.role = "workspace-practices-dispatcher"
        self.identity.session = session or str(uuid4())
        self.processes.return_value = ({123: "wop"}, {123: {self.identity.session}})
        gate.dispatcher_guard.guard(self.identity)
        self.seen = ["174=1", "1237=2"]
        self.boards = {"b174": issue(174, 1), "b1237": issue(1237, 2)}
        self.read.return_value = self.boards

    def wop(self, op="launch", row="WOP-1", **kwargs):
        return self.invoke(op, row, "workspace-operating-practices", **kwargs)

    def test_practices_lane_reads_exactly_the_lead_board_and_1237(self):
        self.practices()
        for op in ("launch", "resume", "promote"):
            self.assertIn("ordinary", self.wop(op, "WOP-2a", expected=0)["next"])
            self.wop(op, expected=0)
        self.assertEqual(self.read.call_count, 6)
        # Neither a missing #1237, a third board, a repeat nor a malformed cursor passes.
        for seen in (["174=1"], ["1237=2"], ["174=1", "1237=2", "176=3"],
                     ["174=1", "174=1", "1237=2"], ["174=1", "1237=x"], ["174=1", "1237=2", "133=3"]):
            self.seen = seen
            self.assertRegex(self.wop()["error"], "^(expected|duplicate)")
        self.read.reset_mock()
        self.seen = ["174=1", "1237=2"]
        # The lane serves only its own pack, and its pack only this lane.
        self.assertIn("outside", self.invoke("launch", "DS-8", "declared-workspace-shapes")["error"])
        self.identity.role = "boards-hosts-manager"
        self.assertIn("outside", self.wop()["error"])
        self.read.assert_not_called()

    def test_practices_reviews_use_the_manifest_stops_without_counted_cells(self):
        self.practices()
        self.assertIn("no per-card", self.wop("review")["error"])
        for row in ("WOP-RS1", "WOP-R"):
            self.assertIn("direct reviewer", self.wop("resume", row)["error"])
            self.assertIn("direct reviewer", self.wop("launch", row)["error"])
        # The bare names belong to the counted packs, not this one.
        self.assertIn("ordinary", self.wop(row="RS1")["error"])
        # WOP-1 is open, so the first design review is not yet ready or runnable.
        self.assertIn("open or missing review dependencies: WOP-1", self.wop("review", "WOP-RS1")["error"])
        self.assertIn("verify", self.wop("promote", "WOP-R", expected=0)["next"])
        # A round consumed on the task event ref is spent whatever the card says.
        spent = Reviews("workspace-operating-practices",
                                           rounds={"WOP-RS1": "[x] [ACCEPT 1/1](x)"})
        self.reviews.return_value = spent
        self.assertIn("consumed", self.wop("review", "WOP-RS1")["error"])
        self.assertEqual(self.reviews.call_args.args[0], "workspace-operating-practices")

    def test_practices_refuses_absent_stale_or_foreign_dispatcher(self):
        self.practices()
        self.identity.role = "workspace-practices-dispatcher"
        # Absent permit: the generation was never bound, or another process holds it.
        self.assertIn("stale generation", self.wop(generation="2")["error"])
        self.assertIn("stale generation", self.wop(generation="0")["error"])
        self.processes.return_value = ({123: "other"}, {123: {self.identity.session}})
        self.assertIn("not the current", self.wop()["error"])
        self.processes.return_value = ({123: "wop", 456: "x"},
                                       {123: {self.identity.session}, 456: {self.identity.session}})
        self.assertIn("duplicate", self.wop()["error"])
        self.read.assert_not_called()
        # Another lane's holder cannot take this lane, and an unbound role has no permit.
        self.identity.state_dir.joinpath("dispatchers.sqlite3").unlink()
        self.assertIn("no dispatcher registry", self.wop()["error"])

    def test_practices_unread_posts_on_either_board_are_linked_not_skipped(self):
        self.practices()
        self.boards["b1237"] = issue(1237, 2, 9000000001)
        self.assertEqual(self.wop("promote")["unread"], {"1237": [link(1237, 9000000001)]})
        self.boards["b174"] = issue(174, 1, 8000000001, 8000000002)
        self.assertEqual(self.wop()["unread"], {
            "174": [link(174, 8000000001), link(174, 8000000002)],
            "1237": [link(1237, 9000000001)]})
        self.boards["b1237"] = issue(1237, 5, previous="earlier")
        self.read.side_effect = [self.boards, {"b1237": issue(1237, 2, 3, 4)}]
        self.assertEqual(self.wop()["unread"]["1237"],
                         [link(1237, 3), link(1237, 4), link(1237, 5)])

    def test_unknown_roles_operations_and_projects_are_refused_by_the_parser(self):
        self.practices()
        base = ["launch", "--project", "workspace-operating-practices", "--row", "WOP-1",
                "--state-dir", str(self.identity.state_dir), "--session", self.identity.session,
                "--pid", "123", "--generation", "1", "--seen", *self.seen]
        for argv in (["workspace-practices-orchestrator", *base],
                     ["workspace-practices-dispatcher", "bind", *base[1:]],
                     ["workspace-practices-dispatcher", *base[:2], "shared-github-reads", *base[3:]]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                gate.main(argv)
        self.read.assert_not_called()


class GraphQLTests(unittest.TestCase):
    def test_partial_graphql_with_errors_and_cli_failure_are_refused(self):
        for rc, data in ((0, '{"errors":[{}],"data":{"repository":{}}}'), (1, "{}")):
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], rc, data)):
                with self.assertRaises(ValueError):
                    gate.read_boards({174: None, 176: None, 130: None})
