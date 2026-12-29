"""RD-4/5: selected, adapter-free delivery guard behavior (also run from wheel)."""
from argparse import Namespace
from dataclasses import replace
from pathlib import Path
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import re
import tomllib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otto import cli, transitions as otto_transitions
from otto.packs.delivery import delivery_guards
from otto.packs.boards.boards import BoardMessage, ConditionalBoardReader, FetchResult, format_message
from otto.checks import Context, workspace_registry
from otto.packs.delivery.delivery import delivery_setup
from otto.config import load_workspace
from otto.packs.delivery.delivery_guards import resolve_card_evidence
from otto.task_events import TaskEventStore, new_event
from otto.templates import create_project, read_task_rows
from otto.transitions import Effect, invoke, run_transition, workspace_registry as transitions


HEADER = "| Relation | Target | Role |\n| --- | --- | --- |\n"
BOARD = "https://github.com/banodoco/otto/issues/61"
START = BOARD + "#issuecomment-1"
RECEIPT = BOARD + "#issuecomment-2"


class DeliveryGuardsTests(unittest.TestCase):
    def setUp(self):
        self.make_fixture()

    def make_fixture(self, *, trust=True):
        temp = tempfile.TemporaryDirectory(prefix="otto-delivery-guards-")
        self.addCleanup(temp.cleanup)
        self.outer = Path(temp.name).resolve()
        self.repo = self.outer / "different-planning-repository"
        self.repo.mkdir()
        self.root = self.repo / "nested"
        self.origin = self.outer / "advertised.git"
        self.git(self.repo, "init", "-q", "-b", "main")
        self.git(self.outer, "init", "-q", "--bare", str(self.origin))
        self.git(self.repo, "remote", "add", "origin", self.origin.as_uri())
        (self.repo / "custody.md").write_text("# Fixture custody\n", encoding="utf-8")
        self.commit()
        output, error = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            code = cli.main(["new", str(self.root), "--name", "different-studio",
                             "--template", "projects", "--repo-root", str(self.repo)])
        self.assertEqual(code, 0, (output.getvalue(), error.getvalue()))
        self.assertFalse(any(c.id.startswith("delivery-")
                             for c in workspace_registry(load_workspace(self.root))))
        self.assertEqual(transitions(load_workspace(self.root)), ())
        for project in ("first", "second", "backlog"):
            create_project(load_workspace(self.root), project, template="standard")
            inputs = self.root / f"projects/{project}/inputs.md"
            text = inputs.read_text()
            start = next(line for line in text.splitlines() if line.startswith("**Run start:**"))
            inputs.write_text(text.replace(start,
                f"**Run start:** Launched manager-one session-one; [Run start]({START}); board [61]({BOARD})."))
            tasks = self.root / f"projects/{project}/tasks.md"
            text = tasks.read_text()
            tasks.write_text(text.replace("| | | | | |",
                "| A-1 Work | N | — | src/shared.py | test proof |"))
        self.commit()
        config = self.root / "otto.toml"
        opts = dict(release="current", lane="continuing", projects=("first", "second"),
                    owner="README.md", intake="agent/triage.md", candidate=True,
                    create_records=True,
                    reviewed_updates={config.relative_to(self.repo).as_posix(): {
                        "before": cli._setup_observe(config), "owner": "README.md",
                        "authority": "fixture approved declaration"}})
        if trust:
            opts.update(planning_origins=[self.origin.as_uri()], planning_ref="refs/heads/main")
        preview = delivery_setup(self.repo, self.root, **opts)
        self.assertEqual(preview["refusals"], [])
        result = delivery_setup(self.repo, self.root, preview_id=preview["preview_id"], **opts)
        self.assertEqual(result["status"], "applied", result)
        self.assertIsNone(load_workspace(self.root).config.adapters)
        self.assertFalse((self.root / "delivery.py").exists())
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
        return invoke(workspace, name, argv, dry_run=dry_run)

    def inspect(self):
        return delivery_guards.inspect_current_delivery(load_workspace(self.root),
                                                        Namespace(**self.context))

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
        self.publish()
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
        planted = self.invoke(project="project:backlog")
        self.assertRefused(planted, "is not included")
        print("RD-5 FIX planted membership:", "; ".join(planted.missing))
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
            "| A-2 Prerequisite | N | — | src/other.py | test proof |\n"
            "| A-1 Work | N | A-2 |"))
        self.publish()
        self.assertRefused(self.invoke(), "dependency A-2 is not complete")

    def test_event_ref_overlays_task_state_without_progress_commits(self):
        tasks = self.root / "projects/first/tasks.md"
        tasks.write_text(tasks.read_text().replace("| A-1 Work | N | — |",
            "| A-2 Prerequisite | N | — | src/other.py | test proof |\n"
            "| A-1 Work | N | A-2 |"))
        self.publish()
        self.assertRefused(self.invoke(), "dependency A-2 is not complete")
        events = TaskEventStore(self.repo, "first")
        merged = {"status": f"[x] [MERGED]({RECEIPT})"}
        for kind, meta in (("claim", {"status": "[ ] reserved"}),
                           ("evidence", {"status": f"[ ] [PR]({RECEIPT})"}),
                           ("evidence", {"verdict": "HOLD",
                                         "status": f"[ ] [HOLD 1/1]({RECEIPT})"})):
            events.append_with_retry([new_event("first", "A-2", kind, "worker", meta=meta)])
            with self.subTest(kind=kind, meta=meta):
                self.assertRefused(self.invoke(), "dependency A-2 is not complete")
        events.append_with_retry([new_event("first", "A-2", "tick", "manager", meta=merged)])
        receipt = self.invoke()
        self.assertTrue(receipt.ok, receipt)
        events.append_with_retry([new_event("first", "A-1", "hold", "owner", reason="wait")])
        self.assertRefused(self.invoke(), "task A-1 is held on refs/otto/tasks/first: wait")
        events.append_with_retry([new_event("first", "A-1", "unhold", "owner")])
        # A verdict with no status wording still spends A-1's review round, and
        # no later wording hands it back.
        events.append_with_retry([new_event("first", "A-1", "evidence", "reviewer",
                                            meta={"verdict": "HOLD"})])
        self.assertRefused(self.invoke(), "task A-1 already consumed its review round")
        events.append_with_retry([new_event("first", "A-1", "evidence", "worker",
                                            meta={"status": "[ ]"})])
        self.assertRefused(self.invoke(), "task A-1 already consumed its review round")
        events.append_with_retry([new_event("first", "A-1", "tick", "manager", meta=merged)])
        self.assertRefused(self.invoke(), "task A-1 is not open")

    def test_a_committed_hold_stays_consumed_under_later_event_wording(self):
        tasks = self.root / "projects/first/tasks.md"
        tasks.write_text(tasks.read_text()
                         .replace("Focused proof |", "Focused proof | Progress |")
                         .replace("| --- | --- | --- | --- | --- |",
                                  "| --- | --- | --- | --- | --- | --- |")
                         .replace("test proof |", f"test proof | [ ] [HOLD 1/1]({RECEIPT}) |"))
        self.publish()
        TaskEventStore(self.repo, "first").append_with_retry(
            [new_event("first", "A-1", "evidence", "worker", meta={"status": "[ ]"})])
        self.assertRefused(self.invoke(), "task A-1 already consumed its review round")

    def test_generated_event_status_cannot_be_committed(self):
        tasks = self.root / "projects/first/tasks.md"
        tasks.write_text(tasks.read_text().replace(
            "test proof |",
            "test proof (otto:task-event-projection refs/otto/tasks/first) |"))
        self.publish()
        self.assertRefused(self.invoke(), "generated task-event status must not be committed")

    def test_run_start_binds_whole_manager_and_session_tokens(self):
        token = delivery_guards._has_token
        for value, manager, session, ok in (
            ("Launched mgr s1", "m", "s", False),
            ("Launched mgr s1", "mgr", "s1", True),
            ("Launched mgr s12", "mgr", "s1", False),
            ("Launched `mgr`, session `s1`.", "mgr", "s1", True),
            ("Launched mgr s1.2", "mgr", "s1", False),
        ):
            with self.subTest(value=value, manager=manager, session=session):
                self.assertEqual(token(value, manager) and token(value, session), ok)
        self.assertRefused(self.invoke(manager="manager", session="session"),
                           "Run start does not bind manager")
        refused = self.invoke(manager="manager", session="session")
        self.assertIn("Run start does not bind session", "\n".join(refused.missing))
        print("R N3 substring manager/session:", "; ".join(refused.missing))
        # An old session must not pass after a rebind to a longer ID.
        inputs = self.root / "projects/first/inputs.md"
        inputs.write_text(inputs.read_text().replace("session-one;", "session-one2;"))
        self.publish()
        stale = self.invoke()
        self.assertRefused(stale, "Run start does not bind session")
        print("R N3 stale session after rebind:", "; ".join(stale.missing))
        self.assertTrue(self.invoke(session="session-one2").ok)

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
            self.tick(project, f"[x] [MERGED]({RECEIPT})")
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
        # P3-F1b moved the run/completion/qualification reads into the engine
        # (``otto.transitions``); the guard's own git calls now happen there.
        module = otto_transitions
        real = module._git
        args = Namespace(**self.context)
        self.git(self.repo, "remote", "set-url", "origin", self.origin.as_uri() + "-untrusted")
        try:
            with patch.object(module, "_git", wraps=real) as git:
                findings, _ = module.inspect_current_delivery(workspace, args)
                self.assertIn("origin does not match", "\n".join(findings))
                self.assertEqual([call.args[1] for call in git.call_args_list], ["remote"])
        finally:
            self.git(self.repo, "remote", "set-url", "origin", self.origin.as_uri())
        for stage in ("ls-tree", "show"):
            def unavailable(root, *commands):
                if commands[0] == stage:
                    raise ValueError(f"advertised planning source cannot be verified ({stage})")
                return real(root, *commands)
            with self.subTest(stage=stage), patch.object(module, "_git", side_effect=unavailable):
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


    def test_selected_registry_has_package_guards_and_no_global_registration(self):
        workspace = load_workspace(self.root)
        self.assertIsNone(workspace.config.adapters)
        entries = workspace_registry(workspace, listing=True)
        self.assertEqual({e.id for e in entries if e.id.startswith("delivery-")},
                         {"delivery-invariants", "delivery-qualification-policy"})
        self.assertTrue(all("[package: otto.packs.delivery.delivery_guards]" in e.description
                            for e in entries if e.id.startswith("delivery-")))
        names = transitions(workspace)
        self.assertEqual({e.name for e in names},
                         {"delivery-ready", "delivery-completion", "delivery-qualification"})
        self.assertTrue(all("[package: otto.packs.delivery.delivery_guards]" in e.description for e in names))
        print("RD-5 FIX installed selection:", sorted(e.id for e in entries if e.id.startswith("delivery-")),
              sorted(e.name for e in names))
        (self.root / "pipelines/delivery.toml").unlink()
        workspace = load_workspace(self.root)
        # Declared delivery without the canonical selection fails visibly (R B1).
        self.assertEqual([e.id for e in workspace_registry(workspace) if e.id.startswith("delivery-")],
                         ["delivery-guards-active"])
        self.assertEqual(transitions(workspace), ())

    def cli_check(self):
        output, error = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            code = cli.main(["--root", str(self.root), "check"])
        return code, output.getvalue() + error.getvalue()

    def test_drifted_selection_fails_check_instead_of_switching_guards_off(self):
        code, text = self.cli_check()
        self.assertEqual(code, 0, text)
        self.assertNotIn("delivery guards are inactive", text)
        pipeline = self.root / "pipelines/delivery.toml"
        config = self.root / "otto.toml"
        canonical = (pipeline.read_text(), config.read_text())
        drifted = ('relation = "includes-project"\nfrom = "lane"\nto = "project"\n'
                   'per_source = "one-or-more"')
        self.assertIn(drifted, canonical[0])
        cases = (
            ("pipeline", pipeline, canonical[0].replace(drifted, drifted.replace("one-or-more", "any")),
             "pipelines/delivery.toml differs from the package's templates/delivery/delivery.toml"),
            ("relation", config, canonical[1].replace(
                'name = "includes-project"\nsources = ["lane"]\ntargets = ["project"]\n'
                'roles = ["included"]\nper_source = "one-or-more"',
                'name = "includes-project"\nsources = ["lane"]\ntargets = ["project"]\n'
                'roles = ["included"]\nper_source = "any"'),
             "relation includes-project differs from the package's declaration"),
        )
        for label, path, text, reason in cases:
            with self.subTest(label):
                self.assertNotEqual(path.read_text(), text)
                path.write_text(text)
                workspace = load_workspace(self.root)
                self.assertFalse(delivery_guards.delivery_selected(workspace))
                ids = [e.id for e in workspace_registry(workspace) if e.id.startswith("delivery-")]
                self.assertEqual(ids, ["delivery-guards-active"])
                code, output = self.cli_check()
                self.assertEqual(code, 1, output)
                self.assertIn("delivery guards are inactive", output)
                self.assertIn(reason, output)
                print("R B1 drifted selection:", label, code,
                      next(line for line in output.splitlines() if "inactive" in line).strip())
                pipeline.write_text(canonical[0])
                config.write_text(canonical[1])
        code, text = self.cli_check()
        self.assertEqual(code, 0, text)

    def test_workspace_without_delivery_intent_is_unaffected(self):
        root = self.outer / "plain"
        output, error = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            self.assertEqual(cli.main(["new", str(root), "--name", "plain-studio"]), 0)
        workspace = load_workspace(root)
        self.assertFalse(delivery_guards.delivery_selected(workspace))
        self.assertEqual(delivery_guards.inactive_checks(workspace), ())
        self.assertFalse(any(e.id.startswith("delivery-") for e in workspace_registry(workspace)))
        output, error = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            code = cli.main(["--root", str(root), "check"])
        self.assertEqual(code, 0, output.getvalue() + error.getvalue())
        # A delivery pipeline alone is delivery intent.
        (root / "pipelines").mkdir(exist_ok=True)
        (root / "pipelines/delivery.toml").write_text("version = 1\n")
        self.assertEqual([e.id for e in delivery_guards.inactive_checks(load_workspace(root))],
                         ["delivery-guards-active"])

    def test_fresh_no_trust_selection_refuses_without_remote_query(self):
        self.make_fixture(trust=False)
        self.assertNotIn("delivery", tomllib.loads((self.root / "otto.toml").read_text()))
        self.assertIsNone(self.workspace.config.adapters)
        self.assertIn("delivery-ready", {entry.name for entry in transitions(self.workspace)})
        before = self.snapshot()
        with patch.object(otto_transitions, "_git", wraps=otto_transitions._git) as git:
            refused = self.invoke()
            self.assertRefused(refused, "missing delivery trust declaration")
            print("RD-5 FIX missing trust:", "; ".join(refused.missing))
            git.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    def test_malformed_trust_refuses_through_config_and_cli(self):
        config = self.root / "otto.toml"
        original = config.read_text()
        for suffix, diagnostic in (
            ('[delivery]\nplanning_origins = []\nplanning_ref = "refs/heads/main"\n',
             "delivery.planning_origins"),
            ('[delivery]\nplanning_origins = ["ext::command"]\nplanning_ref = "refs/heads/main"\n',
             "delivery.planning_origins"),
            (f'[delivery]\nplanning_origins = ["{self.origin.as_uri()}"]\nplanning_ref = "main"\n',
             "delivery.planning_ref"),
            (f'[delivery]\nplanning_origins = ["{self.origin.as_uri()}"]\nplanning_ref = "refs/heads/*"\n',
             "delivery.planning_ref"),
            ('[delivery]\nplanning_ref = "refs/heads/main"\n', "delivery.planning_origins"),
        ):
            with self.subTest(suffix=suffix):
                config.write_text(original.split("\n[delivery]\n", 1)[0] + "\n" + suffix)
                before = self.snapshot()
                with self.assertRaisesRegex(ValueError, diagnostic):
                    load_workspace(self.root)
                output, error = io.StringIO(), io.StringIO()
                with redirect_stdout(output), redirect_stderr(error):
                    code = cli.main(["--root", str(self.root), "transition", "delivery-ready"])
                self.assertEqual(code, 1)
                self.assertIn(diagnostic, error.getvalue())
                print("RD-5 FIX malformed trust:", error.getvalue().strip())
                self.assertEqual(self.snapshot(), before)
        config.write_text(original)

    def test_declared_policy_bytes_and_adapter_bytes_must_match_source(self):
        config = self.root / "otto.toml"
        original = config.read_text()
        config.write_text(original + "\n# Candidate-only policy change\n")
        self.assertRefused(self.invoke(), "otto.toml: local delivery policy differs from advertised source")
        config.write_text(original + '\n[adapters]\nmodule = "local.py"\n')
        adapter = self.write("local.py", "# Explicit unrelated adapter; no delivery registration.\n")
        self.publish()
        self.assertTrue(self.invoke().ok)
        adapter.write_text("# Unpublished adapter change\n")
        self.assertRefused(self.invoke(), "local.py: local delivery policy differs from advertised source")

    def test_explicit_non_main_ref_is_used(self):
        config = self.root / "otto.toml"
        config.write_text(config.read_text().replace("refs/heads/main", "refs/heads/planning"))
        self.context["source"] = self.commit()
        self.git(self.repo, "push", "-q", "origin", "HEAD:refs/heads/planning")
        self.assertTrue(self.invoke().ok)
        self.assertRefused(self.invoke(source=self.head), "does not match the advertised planning ref")

    def test_stale_qualification_refused_from_selected_source(self):
        path = self.root / "releases/current.md"
        path.write_text(path.read_text() + "\n## Qualification\n\n| Gate | Claim | Receiver | Requirement |\n"
                        "| --- | --- | --- | --- |\n"
                        "| release-ready | candidate-build | manager-one | pass |\n"
                        "| release-ready | installed-package | manager-one | pass |\n")
        self.publish()
        identity = dict(release="release:current", gate="release-ready",
                        source=self.context["source"], candidate=self.context["source"],
                        tree=self.git(self.repo, "rev-parse", "HEAD^{tree}"),
                        version="1.2.3", artifact="a" * 64, installed="b" * 64)

        def claim(name, **extra):
            return dict(claim=name, receiver="manager-one", identity=dict(identity),
                        receipt=RECEIPT, verdict="pass", proof="exact fixture proof",
                        proof_kind="command", exit=0, observations=1,
                        result="observed pass", **extra)
        packet = dict(identity=dict(identity), claims=[
            claim("candidate-build", built_from=identity["candidate"],
                  built_tree=identity["tree"], artifact_sha256=identity["artifact"]),
            claim("installed-package", installed_from_sha256=identity["artifact"],
                  installed_record_sha256=identity["installed"], installed_version=identity["version"])])
        evidence = self.outer / "qualification.json"
        evidence.write_text(json.dumps(packet))
        args = dict(identity, evidence_file=str(evidence))
        argv = [arg for key, value in args.items() for arg in ("--" + key.replace("_", "-"), value)]
        before = self.snapshot()
        self.assertTrue(invoke(load_workspace(self.root), "delivery-qualification", argv, dry_run=True).ok)
        packet["identity"]["source"] = "0" * 40
        evidence.write_text(json.dumps(packet))
        refused = invoke(load_workspace(self.root), "delivery-qualification", argv, dry_run=True)
        self.assertRefused(refused, "stale qualification packet identity")
        print("RD-5 FIX stale qualification:", "; ".join(refused.missing))
        self.assertEqual(self.snapshot(), before)

    def test_adapter_precedence_is_visible_and_cross_kind_collision_refuses(self):
        config = self.root / "otto.toml"
        config.write_text(config.read_text() + '\n[adapters]\nmodule = "local.py"\n'
                          '[checks]\nregister = "checks"\n[transitions]\nregister = "transitions"\n')
        adapter = self.write("local.py", '''
from otto.checks import Check
from otto.transitions import Guard, Transition
def checks(workspace):
    return (Check("delivery-invariants", "always", "Local invariant", lambda context: []),)
def transitions(workspace):
    return (Transition("delivery-ready", "Local ready", guards=(
        Guard("local-ready", lambda workspace, args: ["adapter-owned refusal"]),)),)
''')
        workspace = load_workspace(self.root)
        checks = [e for e in workspace_registry(workspace, listing=True) if e.id == "delivery-invariants"]
        self.assertEqual(len(checks), 1)
        self.assertIn("[adapter: local.py]", checks[0].description)
        selected = [e for e in transitions(workspace) if e.name == "delivery-ready"]
        self.assertEqual(len(selected), 1)
        self.assertIn("[adapter: local.py]", selected[0].description)
        self.assertRefused(invoke(workspace, "delivery-ready", dry_run=True), "adapter-owned refusal")
        adapter.write_text(adapter.read_text().replace('Transition("delivery-ready"',
                                                       'Transition("delivery-invariants"'))
        workspace = load_workspace(self.root)
        with self.assertRaisesRegex(ValueError, "check/transition name clash: delivery-invariants"):
            workspace_registry(workspace)
        with self.assertRaisesRegex(ValueError, "check/transition name clash: delivery-invariants"):
            transitions(workspace)

    # --- PK-5b: a selected pack's template through the delivery readers ------

    def add_pack_template(self, template="pack-scope", pack="alpha"):
        """Select a local pack contributing ``template`` (PK-5b finding 1)."""
        directory = self.root / ".otto" / "packs" / pack
        (directory / "templates" / template).mkdir(parents=True)
        (directory / "templates" / template / "template.toml").write_text(
            f'version = 1\nname = "{template}"\n'
            'workstream = "otto:workstreams/plan"\ndocuments = []\n', encoding="utf-8")
        (directory / "pack.toml").write_text(
            f'version = 1\nid = "{pack}"\nname = "{pack}"\napplies_to = "*"\n'
            f'bindings = []\n\n[contributes.templates.{template}]\n', encoding="utf-8")
        config = self.root / "otto.toml"
        config.write_text(config.read_text()
                          + f'\n[[packs]]\nid = "{pack}"\norigin = "local"\n'
                            f'path = ".otto/packs/{pack}"\n', encoding="utf-8")

    def select_template(self, project, template):
        plan = self.root / f"projects/{project}/plan.md"
        title, rest = plan.read_text().split("\n", 1)
        plan.write_text(f"{title}\n\n**Template:** {template}\n{rest}", encoding="utf-8")

    def set_status(self, project, status):
        plan = self.root / f"projects/{project}/plan.md"
        plan.write_text(re.sub(r"(?m)^\*\*Status:\*\*.*$", f"**Status:** {status}",
                               plan.read_text()), encoding="utf-8")

    def tick(self, project, status):
        TaskEventStore(self.repo, project).append_with_retry(
            [new_event(project, "A-1", "tick", "manager", meta={"status": status})])

    def pack_fixture(self, *, template="pack-scope", select=None, done=(), guard=False):
        """The shared delivery fixture plus a selected pack contributing ``template``.

        The generated skills are rebuilt before the final commit: a pack
        template is listed by the packaged ``otto-plan`` guidance, so the
        generated package is stale until rebuilt. ``done`` names extra projects
        finished while selecting the template; ``guard`` declares one
        ``[[guards]] check = "pack-shape"`` transition.
        """
        from otto.pack_cli import compose_workspace
        from otto.templates import PACKAGE_ROOT

        self.add_pack_template(template=template)
        self.select_template("first", template if select is None else select)
        for project in done:
            self.select_template(project, template)
            self.set_status(project, "done")
            self.tick(project, "[x] [ACCEPTED](inputs.md)")
        if guard:
            config = self.root / "otto.toml"
            config.write_text(config.read_text()
                              + '\n[transitions]\ndirectory = "transitions"\n', encoding="utf-8")
            self.write("transitions/guard-pack-shape.toml", (
                'version = 1\nname = "guard-pack-shape"\n'
                'description = "Run the registered pack-shape check as a declared guard"\n'
                'arguments = []\n'
                '\n[[guards]]\nid = "pack-shape"\ncheck = "pack-shape"\n'
                'source = "transitions/guard-pack-shape.toml#pack-shape"\n'))
        code, output = self.run_cli("skills", "build")
        self.assertEqual(code, 0, output)
        self.publish()
        workspace = load_workspace(self.root)
        return workspace, compose_workspace(workspace, package_root=PACKAGE_ROOT)

    def run_cli(self, *argv):
        output, error = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            code = cli.main(["--root", str(self.root), *argv])
        return code, output.getvalue() + error.getvalue()

    def ready_argv(self):
        return [arg for key, value in self.context.items() if value is not None
                for arg in ("--" + key.replace("_", "-"), value)]

    def test_a_selected_pack_template_passes_check_and_delivery_ready(self):
        """Finding 1: the delivery readers compose once, from the real workspace."""
        workspace, composed = self.pack_fixture(done=("second",))
        code, output = self.run_cli("check")
        self.assertEqual(code, 0, output)
        self.assertNotIn("unknown project template", output)
        receipt = invoke(workspace, "delivery-ready", self.ready_argv(), composed=composed)
        self.assertTrue(receipt.ok, receipt.render())
        from otto.ids import RecordRef

        records, _index = delivery_guards._graph(workspace)
        self.assertEqual(
            delivery_guards._task_ready(workspace, records[RecordRef.parse("project:first")],
                                        "A-1", composed=composed), [])

    def test_b_a_declared_pack_shape_guard_agrees_with_otto_check(self):
        """Finding 2: a ``check`` guard runs its check over the same layers."""
        workspace, composed = self.pack_fixture(guard=True)
        code, output = self.run_cli("check")
        self.assertEqual(code, 0, output)
        code, output = self.run_cli("transition", "guard-pack-shape")
        self.assertEqual(code, 0, output)
        receipt = invoke(workspace, "guard-pack-shape", composed=composed)
        self.assertTrue(receipt.ok, receipt.render())
        self.assertNotIn("unknown project template", receipt.render())

    def test_c_a_genuinely_unknown_template_still_refuses_in_both_paths(self):
        workspace, composed = self.pack_fixture(select="ghost-scope")
        code, output = self.run_cli("check")
        self.assertEqual(code, 1, output)
        self.assertIn("unknown project template 'ghost-scope'", output)
        receipt = invoke(workspace, "delivery-ready", self.ready_argv(), composed=composed)
        self.assertFalse(receipt.ok, receipt.render())
        self.assertIn("unknown project template 'ghost-scope'", receipt.render())


class DispatchTaskReadinessHookTests(unittest.TestCase):
    """TD-4: _task_ready delegates only for dispatch-opted workspaces."""

    def _workspace(self, opted):
        from types import SimpleNamespace
        return SimpleNamespace(
            config=SimpleNamespace(dispatch=object() if opted else None), root=Path("."))

    def _project(self):
        from types import SimpleNamespace
        return SimpleNamespace(ref="project:alpha", source=SimpleNamespace(path=Path("tasks.md")))

    def _row(self, task="A-1", progress="[ ]", scope="build it", proof="unit tests", deps="-"):
        from types import SimpleNamespace
        return SimpleNamespace(task_id=task, well_formed=True, progress=progress,
                               scope=scope, proof=proof, depends_on=deps)

    def test_not_opted_provider_returns_none_and_legacy_path_runs(self):
        workspace, project = self._workspace(False), self._project()
        self.assertIsNone(delivery_guards._dispatch_task_readiness(workspace, project, "A-1"))
        with patch.object(otto_transitions, "check_pack_shape", return_value=[]), \
                patch.object(otto_transitions, "_tasks", return_value=[self._row()]):
            self.assertEqual(delivery_guards._task_ready(workspace, project, "A-1"), [])

    def test_opted_ready_delegates_without_row_parsing(self):
        workspace, project = self._workspace(True), self._project()
        with patch.object(otto_transitions, "check_pack_shape", return_value=["pack"]), \
                patch.object(otto_transitions, "_dispatch_task_readiness", return_value=[]), \
                patch.object(otto_transitions, "_tasks", side_effect=AssertionError("row parser")):
            self.assertEqual(delivery_guards._task_ready(workspace, project, "A-1"), ["pack"])

    def test_opted_check_includes_snapshot_fix(self):
        workspace, project = self._workspace(True), self._project()
        fix = ["project:alpha: task A-1 is CHECK",
               "project:alpha: task A-1 condition-unconfirmed: confirm-condition"]
        with patch.object(otto_transitions, "check_pack_shape", return_value=[]), \
                patch.object(otto_transitions, "_dispatch_task_readiness", return_value=fix):
            self.assertEqual(delivery_guards._task_ready(workspace, project, "A-1"), fix)

    def test_opted_snapshot_unavailable_fails_closed(self):
        workspace, project = self._workspace(True), self._project()
        with patch("otto.declarations.load_rule_registry", side_effect=ValueError("no factory")):
            errors = delivery_guards._dispatch_task_readiness(workspace, project, "A-1")
        self.assertEqual(len(errors), 1)
        self.assertIn("dispatch snapshot unavailable", errors[0])


class CardEvidenceTests(unittest.TestCase):
    """HB-10: card evidence resolves across a plan's whole board chain."""

    EXTRA = {
        "MERGED": "An accepted task.\n@body-fields: task, head, proof, closed",
        "READY-PROOF": ("A bounded candidate.\n@body-fields: repository, branch, head, "
                        "base, tests run, claims left"),
    }

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="otto-card-evidence-")
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name) / "cache"

    def reader(self, transport):
        return ConditionalBoardReader(transport, scope="evidence", cache_dir=self.cache)

    def issue(self, number, comments, body="board"):
        return {"number": number, "comments": comments, "body": body}

    def comment(self, comment_id, body):
        return {"id": comment_id, "body": body, "user": {"login": "worker"},
                "html_url": f"https://example.test/c/{comment_id}",
                "created_at": "2026-12-16T10:00:00Z",
                "updated_at": "2026-12-16T10:00:00Z"}

    def merged(self, card, *, identity="a" * 40, plan="140", task=None, marker=True):
        body = f"task: {task or card}\nhead: abcdef\nproof: tests run\nclosed: yes"
        if marker:
            body += f"\n\n<!-- otto:plan:{plan}:task:{card}:merge:{identity} -->"
        message = BoardMessage("run-1", f"m-{card}", "worker", "manager", "MERGED",
                               None, body)
        return format_message(message, extra_types=self.EXTRA)

    def ready(self, card):
        body = ("repository: example/plan-repo\nbranch: task/140/HB-10\nhead: abcdef\n"
                "base: main\ntests run: yes\nclaims left: none\n\n"
                f"READY-PROOF {card} candidate ready.")
        message = BoardMessage("run-1", f"m-ready-{card}", "worker", "manager",
                               "READY-PROOF", None, body)
        return format_message(message, extra_types=self.EXTRA)

    def resolve(self, transport, **changes):
        kwargs = dict(repository="example/plan-repo", root_issue=2, run="run-1",
                      plan="140", card="HB-10", logical_board="plan-x",
                      extra_types=self.EXTRA)
        kwargs.update(changes)
        return resolve_card_evidence(self.reader(transport), **kwargs)

    def lane_move(self):
        old = ("otto-board-continuation: successor=example/plan-repo#2 "
               "board=plan-x run=run-1\nmoved for the release")
        new = ("otto-board-continuation: predecessor=example/plan-repo#1 "
               "board=plan-x run=run-1\ncontinued here")
        return FakeBoardTransport(
            {1: self.issue(1, 1, old), 2: self.issue(2, 0, new)},
            {1: [self.comment(11, self.merged("HB-10"))], 2: []})

    def test_lane_move_resolves_evidence_on_the_earlier_board(self):
        transport = self.lane_move()
        evidence = self.resolve(transport)
        self.assertEqual((evidence.kind, evidence.plan, evidence.card,
                          evidence.segment_issue, evidence.comment_id,
                          evidence.identity, evidence.closed),
                         ("MERGED", "140", "HB-10", 1, 11, "a" * 40, "yes"))

    def test_cap_continuation_resolves_evidence(self):
        first = ("otto-board-continuation: successor=example/plan-repo#2 "
                 "board=plan-x run=run-1\n")
        second = ("otto-board-continuation: predecessor=example/plan-repo#1 "
                  "board=plan-x run=run-1\n")
        transport = FakeBoardTransport(
            {1: self.issue(1, 1, first), 2: self.issue(2, 1, second)},
            {1: [self.comment(10, format_message(BoardMessage(
                "run-1", "m-status", "worker", "manager", "STATUS", None, "working")))],
             2: [self.comment(9001, self.merged("HB-10"))]})
        evidence = self.resolve(transport, root_issue=1)
        self.assertEqual((evidence.kind, evidence.segment_issue, evidence.comment_id),
                         ("MERGED", 2, 9001))

    def test_records_pr_tick_resolves_without_a_board_read(self):
        rows = read_task_rows(
            "| Task | Progress |\n| --- | --- |\n"
            "| HB-10 | [x] [MERGED](https://example.test/pull/7) |\n")
        transport = FakeBoardTransport({}, {})
        evidence = self.resolve(transport, task_rows=rows)
        self.assertEqual((evidence.kind, evidence.card, evidence.url),
                         ("RECORDS", "HB-10", "https://example.test/pull/7"))
        self.assertEqual(transport.requests, [])

    def test_ready_proof_resolves_when_no_merge_exists(self):
        old = ("otto-board-continuation: successor=example/plan-repo#2 "
               "board=plan-x run=run-1\n")
        new = ("otto-board-continuation: predecessor=example/plan-repo#1 "
               "board=plan-x run=run-1\n")
        transport = FakeBoardTransport(
            {1: self.issue(1, 1, old), 2: self.issue(2, 0, new)},
            {1: [self.comment(11, self.ready("HB-10"))], 2: []})
        evidence = self.resolve(transport)
        self.assertEqual((evidence.kind, evidence.segment_issue, evidence.comment_id),
                         ("READY-PROOF", 1, 11))

    def test_merged_task_field_resolves_without_a_marker(self):
        transport = FakeBoardTransport(
            {1: self.issue(1, 1, "board")},
            {1: [self.comment(11, self.merged("HB-10", marker=False))]})
        evidence = self.resolve(transport, root_issue=1)
        self.assertEqual((evidence.kind, evidence.identity, evidence.closed),
                         ("MERGED", None, "yes"))

    def test_duplicate_marker_across_the_chain_refuses(self):
        old = ("otto-board-continuation: successor=example/plan-repo#2 "
               "board=plan-x run=run-1\n")
        new = ("otto-board-continuation: predecessor=example/plan-repo#1 "
               "board=plan-x run=run-1\n")
        transport = FakeBoardTransport(
            {1: self.issue(1, 1, old), 2: self.issue(2, 1, new)},
            {1: [self.comment(11, self.merged("HB-10", identity="a" * 40))],
             2: [self.comment(12, self.merged("HB-10", identity="b" * 40))]})
        with self.assertRaisesRegex(ValueError, "2 MERGED markers"):
            self.resolve(transport)

    def test_duplicate_marker_in_one_post_refuses(self):
        body = self.merged("HB-10").rstrip("\n") + (
            f"\n<!-- otto:plan:140:task:HB-10:merge:{'c' * 40} -->")
        transport = FakeBoardTransport(
            {1: self.issue(1, 1, "board")}, {1: [self.comment(11, body)]})
        with self.assertRaisesRegex(ValueError, "duplicate MERGED markers"):
            self.resolve(transport, root_issue=1)

    def test_chain_reads_stay_cached(self):
        transport = self.lane_move()
        first = self.resolve(transport)
        transport.requests.clear()
        reader = self.reader(transport)
        second = resolve_card_evidence(
            reader, repository="example/plan-repo", root_issue=2, run="run-1",
            plan="140", card="HB-10", logical_board="plan-x", extra_types=self.EXTRA)
        self.assertEqual(second, first)
        self.assertGreater(reader.stats["requests"], 0)
        self.assertEqual(reader.stats["cache_hits"], reader.stats["requests"])
        self.assertTrue(all(etag == '"v1"' for _endpoint, etag in transport.requests))


class FakeBoardTransport:
    """Conditional GitHub GETs over issue and comment fixtures; no network."""

    def __init__(self, issues, comments):
        self.issues, self.comments = issues, comments
        self.requests = []
        self.etags = {}

    def __call__(self, endpoint, etag):
        self.requests.append((endpoint, etag))
        current = self.etags.get(endpoint, '"v1"')
        if etag is not None and etag == current:
            return FetchResult(304, current, None)
        return FetchResult(200, current, self._payload(endpoint))

    def _payload(self, endpoint):
        match = re.fullmatch(r"/repos/[^/]+/[^/]+/issues/(\d+)", endpoint)
        if match:
            return dict(self.issues[int(match.group(1))])
        match = re.fullmatch(
            r"/repos/[^/]+/[^/]+/issues/(\d+)/comments\?per_page=100&page=(\d+)", endpoint)
        if match:
            items = self.comments[int(match.group(1))]
            page = int(match.group(2))
            return [dict(item) for item in items[(page - 1) * 100:page * 100]]
        raise AssertionError(f"unexpected endpoint {endpoint}")
