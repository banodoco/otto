"""RD-4: local delivery checks and no-effect selected-source guards."""
from argparse import Namespace
from dataclasses import replace
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otto.checks import Context, workspace_registry
from otto.config import load_workspace
from otto.templates import create_project
from otto.transitions import Effect, invoke, run_transition, workspace_registry as transitions


SOURCE = Path(__file__).resolve().parents[1]
HEADER = "| Relation | Target | Role |\n| --- | --- | --- |\n"
BOARD = "https://github.com/banodoco/otto/issues/61"
START = BOARD + "#issuecomment-1"
RECEIPT = BOARD + "#issuecomment-2"


class DeliveryGuardsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-delivery-guards-")
        self.addCleanup(temp.cleanup)
        self.outer = Path(temp.name).resolve()
        self.repo = self.outer / "different-planning-repository"
        self.repo.mkdir()
        self.root = self.repo / "nested"
        self.root.mkdir()
        (self.root / "projects").mkdir()
        self.origin = self.outer / "advertised.git"
        self.git(self.repo, "init", "-q", "-b", "main")
        self.git(self.outer, "init", "-q", "--bare", str(self.origin))
        self.git(self.repo, "remote", "add", "origin", str(self.origin))
        for name in ("otto.toml", "delivery.py"):
            shutil.copyfile(SOURCE / "dev" / name, self.root / name)
        for project in ("first", "second", "backlog"):
            create_project(load_workspace(self.root), project, template="standard")
            inputs = self.root / f"projects/{project}/inputs.md"
            text = inputs.read_text()
            start = next(line for line in text.splitlines() if line.startswith("**Run start:**"))
            inputs.write_text(text.replace(start,
                f"**Run start:** Launched manager-one session-one; [Run start]({START}); board [61]({BOARD})."))
            tasks = self.root / f"projects/{project}/tasks.md"
            text = tasks.read_text()
            tasks.write_text(text.replace("| | | | | | |",
                "| A-1 Work | N | — | src/shared.py | test proof | [ ] |"))
        self.release("current", "active", "continuing")
        self.lane("current", "continuing", "active", "first", "second")
        self.head = self.commit()
        self.git(self.repo, "push", "-q", "origin", "main")
        self.context = dict(
            release="release:current", lane="lane:continuing", project="project:first",
            task="A-1", source=self.head, run_start=START, authority=RECEIPT,
            manager="manager-one", session="session-one", board=BOARD,
            reservation=RECEIPT, custody=RECEIPT, hold_clearance=RECEIPT,
            review_allowance=RECEIPT, host="verified fixture", proof_owner="manager-one",
            proof_venue="fixture checkout", proof_command="python -m unittest")
        self.workspace = load_workspace(self.root)

    def git(self, root, *args):
        return subprocess.run(["git", "-C", str(root), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self):
        self.git(self.repo, "add", ".")
        self.git(self.repo, "-c", "user.name=Fixture", "-c",
                 "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
        return self.git(self.repo, "rev-parse", "HEAD")

    def publish(self):
        self.context["source"] = self.commit()
        self.git(self.repo, "push", "-q", "origin", "main")

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        return target

    def release(self, name, status, *lanes):
        return self.write(f"releases/{name}.md", f"# {name}\n\n**Status:** {status}\n\n"
                          "## Relationships\n\n" + HEADER +
                          "".join(f"| has-lane | lane:{lane} | delivery |\n" for lane in lanes))

    def lane(self, release, name, status, *projects):
        return self.write(f"releases/{release}/briefs/{name}.md",
                          f"# {name}\n\n**Status:** {status}\n\n## Relationships\n\n" + HEADER +
                          "".join(f"| includes-project | project:{p} | included |\n" for p in projects))

    def check(self, name="delivery-invariants"):
        workspace = load_workspace(self.root)
        check = next(c for c in workspace_registry(workspace) if c.id == name)
        return check.run(Context(self.root))

    def invoke(self, name="delivery-ready", dry_run=True, **changes):
        workspace = load_workspace(self.root)
        data = dict(self.context, **changes)
        if name == "delivery-completion":
            data = {key: data[key] for key in ("release", "lane", "source")}
            data["completion_evidence"] = changes.get("completion_evidence", RECEIPT)
        argv = [arg for key, value in data.items() if value is not None
                for arg in ("--" + key.replace("_", "-"), value)]
        with patch.object(workspace._module, "PLANNING_ORIGINS", {str(self.origin)}):
            return invoke(workspace, name, argv, dry_run=dry_run)

    def inspect(self):
        workspace = load_workspace(self.root)
        with patch.object(workspace._module, "PLANNING_ORIGINS", {str(self.origin)}):
            return workspace.export("inspect_current_delivery", declaration=("adapters", "module"))(
                workspace, Namespace(**self.context))

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def assertRefused(self, receipt, diagnostic):
        self.assertFalse(receipt.ok, receipt)
        self.assertEqual(receipt.status, "refused")
        self.assertIn(diagnostic, "\n".join(receipt.missing))
        self.assertEqual((receipt.changed, receipt.posted, receipt.planned_changes,
                          receipt.planned_posts), ((), (), (), ()))

    def test_registered_checks_and_read_only_selected_dispatch_pass(self):
        before = self.snapshot()
        self.assertEqual(self.check("relationship-validity"), [])
        self.assertEqual(self.check(), [])
        receipt = self.invoke()
        self.assertTrue(receipt.ok, receipt)
        self.assertEqual(receipt.status, "dry-run")
        self.assertEqual(self.invoke(dry_run=False).status, "no-op")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")

    def test_missing_governing_release_and_unknown_project_use_graph(self):
        (self.root / "releases/current.md").unlink()
        errors = self.check("relationship-validity")
        self.assertTrue(any("has-lane" in error and "one-or-more" in error for error in errors), errors)
        self.release("current", "active", "continuing")
        self.lane("current", "continuing", "active", "missing")
        errors = self.check("relationship-validity")
        self.assertTrue(any("unknown project:missing" in error for error in errors), errors)
        self.assertRefused(self.invoke(), "unknown project:missing")

    def test_conflicting_current_lanes_refuse_but_historical_backlog_and_continuation_pass(self):
        self.release("old", "done", "continuing", "history")
        self.lane("old", "history", "done", "first")
        self.assertEqual(self.check(), [])
        self.assertEqual(self.check("relationship-validity"), [])
        self.publish()
        self.assertTrue(self.invoke().ok)
        # The same canonical continuing lane may be referenced by an old release.
        # A second current lane, even if it is paused, retains competing custody.
        self.release("other", "active", "competing")
        self.lane("other", "competing", "paused", "first")
        errors = self.check()
        self.assertTrue(any("conflicting current lanes" in error and "lane:competing" in error
                            and "lane:continuing" in error for error in errors), errors)
        self.publish()
        self.assertRefused(self.invoke(), "conflicting current lanes")

    def test_selected_release_lane_project_membership_and_missing_context(self):
        self.release("other", "active")
        self.publish()
        self.assertRefused(self.invoke(release="release:other"), "does not govern")
        self.assertRefused(self.invoke(project="project:backlog"), "is not included")
        self.assertRefused(self.invoke(project="project:missing"), "unknown")
        self.assertRefused(self.invoke(authority=None, custody=None, proof_venue=None),
                           "missing required context --authority")
        receipt = self.invoke(authority=None, custody=None, proof_venue=None)
        self.assertIn("missing required context --custody", "\n".join(receipt.missing))
        self.assertIn("missing required context --proof-venue", "\n".join(receipt.missing))
        self.assertRefused(self.invoke(authority="not-a-receipt"), "durable HTTPS receipt")
        self.assertRefused(self.invoke(host="unavailable"), "missing required context --host")
        self.assertRefused(self.invoke(run_start=RECEIPT), "Run start does not bind run-start")
        self.assertRefused(self.invoke(session="other-session"), "Run start does not bind session")
        self.assertRefused(self.invoke(task="missing"), "unknown or ambiguous task")

    def test_prepared_run_start_and_unfinished_dependency_refuse(self):
        inputs = self.root / "projects/first/inputs.md"
        text = inputs.read_text()
        inputs.write_text(text.replace("Launched manager-one", "Prepared, not launched manager-one"))
        self.publish()
        self.assertRefused(self.invoke(), "not an actual authorized start")
        inputs.write_text(text)
        tasks = self.root / "projects/first/tasks.md"
        tasks.write_text(tasks.read_text().replace("| A-1 Work | N | — |",
            "| A-2 Prerequisite | N | — | src/other.py | test proof | [ ] |\n"
            "| A-1 Work | N | A-2 |"))
        self.publish()
        self.assertRefused(self.invoke(), "dependency A-2 is not complete")

    def test_done_lane_and_false_project_completion_refuse(self):
        self.lane("current", "continuing", "done", "first", "second")
        self.assertTrue(any("is not done" in error for error in self.check()))
        for project in ("first", "second"):
            plan = self.root / f"projects/{project}/plan.md"
            plan.write_text(plan.read_text().replace("**Status:** queued", "**Status:** done"))
        self.assertTrue(any("incomplete task" in error for error in self.check()))
        self.publish()
        self.assertRefused(self.invoke("delivery-completion"), "incomplete task")
        for project in ("first", "second"):
            tasks = self.root / f"projects/{project}/tasks.md"
            tasks.write_text(tasks.read_text().replace("| [ ] |", f"| [x] [MERGED]({RECEIPT}) |"))
        self.publish()
        self.assertEqual(self.check(), [])
        self.assertRefused(self.invoke("delivery-completion", completion_evidence="pending"),
                           "missing required context --completion-evidence")
        self.assertRefused(self.invoke("delivery-completion", completion_evidence="not-a-receipt"),
                           "durable HTTPS receipt")
        receipt = self.invoke("delivery-completion")
        self.assertTrue(receipt.ok, receipt)

    def test_live_conflict_cannot_be_hidden_by_stale_checkout(self):
        self.release("other", "active", "competing")
        self.lane("other", "competing", "active", "first")
        self.publish()
        self.git(self.repo, "checkout", "-q", "--detach", self.head)
        self.assertEqual(self.check(), [])  # local graph alone is insufficient
        self.assertRefused(self.invoke(), "conflicting current lanes")
        self.assertRefused(self.invoke(source=self.head), "does not match the advertised planning ref")

    def test_current_source_scope_survives_unrelated_local_task_deletion(self):
        (self.root / "projects/second/tasks.md").unlink()
        errors, scopes = self.inspect()
        self.assertEqual(errors, [])
        self.assertIn(("lane:continuing", "project:second", "A-1", "src/shared.py"), scopes)
        self.assertTrue(self.invoke().ok)
        # Selected record drift is different: do not dispatch stale inputs.
        (self.root / "projects/first/tasks.md").unlink()
        self.assertRefused(self.invoke(), "selected local record cannot be verified")

    def test_origin_mismatch_refuses_before_query_and_unverifiable_source_refuses(self):
        workspace = load_workspace(self.root)
        module = workspace._module
        real = module._git
        args = Namespace(**self.context)
        with patch.object(module, "_git", wraps=real) as git:
            findings, _ = module.inspect_current_delivery(workspace, args)
            self.assertIn("origin does not match", "\n".join(findings))
            self.assertEqual([call.args[1] for call in git.call_args_list], ["remote"])
        for stage in ("ls-tree", "show"):
            def unavailable(root, *commands):
                if commands[0] == stage:
                    raise ValueError(f"advertised planning source cannot be verified ({stage})")
                return real(root, *commands)
            with self.subTest(stage=stage), patch.object(module, "PLANNING_ORIGINS", {str(self.origin)}), \
                    patch.object(module, "_git", side_effect=unavailable):
                findings, _ = module.inspect_current_delivery(workspace, args)
                self.assertIn(f"cannot be verified ({stage})", "\n".join(findings))

    def test_guard_refusal_precedes_effect_preparation_and_preview_is_inert(self):
        workspace = load_workspace(self.root)
        transition = next(t for t in transitions(workspace) if t.name == "delivery-ready")
        calls = []
        target = self.root / "unexpected.txt"

        def effects(w, a):
            calls.append("prepare")
            return (Effect("fixture write", "change", lambda: True,
                           lambda: target.write_text("changed") and str(target)),)

        transition = replace(transition, effects=effects)
        before = self.snapshot()
        with patch.object(workspace._module, "PLANNING_ORIGINS", {str(self.origin)}):
            bad = run_transition(workspace, transition,
                                 Namespace(**dict(self.context, authority="pending")), dry_run=True)
            self.assertRefused(bad, "missing required context --authority")
            self.assertEqual(calls, [])
            good = run_transition(workspace, transition, Namespace(**self.context), dry_run=True)
        self.assertTrue(good.ok, good)
        self.assertEqual(good.planned_changes, ("fixture write",))
        self.assertEqual(calls, ["prepare"])
        self.assertFalse(target.exists())
        self.assertEqual(self.snapshot(), before)
