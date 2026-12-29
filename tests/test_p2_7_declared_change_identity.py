"""P2-7: a declared invocation's durable change identity binds its content.

``invoke_declared`` commits through ``transitions.apply``, whose durable
identity is ``change_identity``: the transition, its resolved arguments and
each bound effect's canonical ``target`` and ``payload``. The declaration path
bound neither (``arguments=()``, ``target=None``/``payload=None`` per item), so
on a git-backed root -- whose ``workspace_journal`` is the durable
``<root>/.otto/commit.db`` -- two *distinct* invocations of one declared
transition shared a single identity, and the second was silently dropped as a
replay: ``changed=()``, no finding. The suite never saw it because declaration
tests run in a non-git tempdir (an in-process ledger per call) and/or
``dry_run=True``.

These are the git-backed controls. Two distinct invocations -- a generic
declaration fixture and the shipped ``pack:delivery`` lifecycle declarations
driven through the same ``transitions.invoke`` seam ``otto transition`` uses --
must each apply and mutate their own target, while a genuine replay of one
intent still reconciles without applying twice.

``_file_effect`` likewise binds each file write's ``payload`` (its content
identity) and the journal scopes a commit to the revision it was planned
against, so ``plan-ready``-style file effects are content-sensitive: a changed
Run start block writes, an ``A -> B -> A -> B`` write-back is never suppressed
as a false replay of an earlier ``A``, and a true no-op (the same bytes already
on disk) stays a clean no-op.
"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from otto.config import load_workspace
from otto.task_events import TaskEventStore, live_task_states, new_event
from otto.declarations import invoke_declared, resolve_declared
from otto.transitions import invoke

REPO = Path(__file__).resolve().parents[1]
SHIPPED = REPO / "templates" / "delivery" / "transitions"

NOTE = """# Ready

**Status:** proposed
"""

# -- a generic workspace-authored declaration ---------------------------------

BASE_TOML = '''version = 1
[workspace]
name = "example"
skill_namespace = "example-"
[paths]
notes = "notes"
[ids.note]
policy = "slug"
source = "stem"
[[record_kinds]]
name = "note"
root = "notes"
files = ["*.md"]
reader = "headers"
[adapters]
module = "adapter.py"
[transitions]
directory = "transitions"
rules = "register_rules"
'''

ADAPTER = '''\
from pathlib import Path

from otto.declarations import RuleEntry, RuleRegistry
from otto.effects import _file_effect
from otto.transitions import Effect


def append_line(ctx, bound):
    """Append one line per application: a double-apply is visible."""
    log = Path(ctx.root) / "applied.log"
    text = str(bound.get("text"))

    def needed():
        return True

    def apply():
        with log.open("a", encoding="utf-8") as fh:
            fh.write(text + "\\n")
        return "applied.log"

    return Effect("append-line", "change", needed, apply)


def write_run_block(ctx, bound):
    """Rewrite inputs.md's Run start block with the bound text.

    A bound file effect: its durable identity names the exact content it
    intends to write (``_file_effect`` binds ``payload``), so re-running with
    new text is a new intent and an ``A -> B -> A -> B`` write-back applies
    each time rather than replaying an earlier write of the same bytes.
    """
    content = ("# inputs\\n\\n## Run start\\n" + str(bound.get("text")) + "\\n").encode("utf-8")
    return _file_effect(ctx.root, "inputs.md", "record",
                        lambda old: content, create=True)


def register_rules(workspace):
    return RuleRegistry(effects={"test.append-line": RuleEntry(append_line),
                                 "test.write-run-block": RuleEntry(write_run_block)})
'''

SET_NOTE = '''version = 1
name = "set-note"
description = "Set the Status field on the bound note"
arguments = [
  { name = "record", type = "string", position = 1, required = true },
  { name = "value", type = "string", position = 2, required = true },
]
[authority]
actor = { literal = "manager" }
allowed = { literal = ["manager"] }
roles = ["manager"]
source = "transitions/set-note.toml#authority"
[[bindings]]
name = "target"
kind = "record"
record_kind = "note"
id = { arg = "record" }
[[effects]]
id = "set-status"
builtin = "set-field"
inputs = { target = { binding = "target" }, field = { literal = "Status" }, value = { arg = "value" } }
'''

LOG_LINE = '''version = 1
name = "log-line"
description = "Append one line to the applied log"
arguments = [
  { name = "text", type = "string", position = 1, required = true },
]
[authority]
actor = { literal = "manager" }
allowed = { literal = ["manager"] }
roles = ["manager"]
source = "transitions/log-line.toml#authority"
[[effects]]
id = "append"
rule = "test.append-line"
inputs = { text = { arg = "text" } }
'''

PLAN_READY = '''version = 1
name = "plan-ready"
description = "Record the Run start block"
arguments = [
  { name = "text", type = "string", position = 1, required = true },
]
[authority]
actor = { literal = "manager" }
allowed = { literal = ["manager"] }
roles = ["manager"]
source = "transitions/plan-ready.toml#authority"
[[effects]]
id = "run-block"
rule = "test.write-run-block"
inputs = { text = { arg = "text" } }
'''


class GitBackedDeclarationTests(unittest.TestCase):
    """A declaration over a git-backed root commits through the durable ledger."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        (self.root / ".git").mkdir()
        (self.root / "notes").mkdir()
        for name in ("a", "b"):
            (self.root / f"notes/{name}.md").write_text(NOTE, encoding="utf-8")
        (self.root / "transitions").mkdir()
        (self.root / "otto.toml").write_text(BASE_TOML, encoding="utf-8")
        (self.root / "adapter.py").write_text(ADAPTER, encoding="utf-8")
        (self.root / "transitions/set-note.toml").write_text(SET_NOTE, encoding="utf-8")
        (self.root / "transitions/log-line.toml").write_text(LOG_LINE, encoding="utf-8")
        (self.root / "transitions/plan-ready.toml").write_text(PLAN_READY, encoding="utf-8")
        self.workspace = load_workspace(self.root)
        self.assertTrue((self.root / ".git").is_dir())

    def declared(self, name):
        declaration, error = resolve_declared(self.workspace, name)
        self.assertIsNone(error)
        return declaration

    def run_declared(self, name, argv):
        return invoke_declared(self.workspace, self.declared(name), list(argv))

    def applied(self):
        log = self.root / "applied.log"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def test_two_distinct_invocations_both_apply_and_mutate_their_own_target(self):
        first = self.run_declared("set-note", ["a", "yes"])
        second = self.run_declared("set-note", ["b", "no"])
        self.assertEqual(first.status, "applied", first.render())
        self.assertEqual(second.status, "applied", second.render())
        self.assertEqual(tuple(second.changed), ("notes/b.md",))
        self.assertIn("**Status:** yes", (self.root / "notes/a.md").read_text(encoding="utf-8"))
        self.assertIn("**Status:** no", (self.root / "notes/b.md").read_text(encoding="utf-8"))

    def test_a_genuine_replay_reconciles_and_a_distinct_intent_still_applies(self):
        first = self.run_declared("log-line", ["one"])
        self.assertEqual(first.status, "applied", first.render())
        self.assertEqual(self.applied(), ["one"])
        replay = self.run_declared("log-line", ["one"])
        self.assertEqual(replay.status, "no-op", replay.render())
        self.assertEqual(self.applied(), ["one"], "one intent must not apply twice")
        distinct = self.run_declared("log-line", ["two"])
        self.assertEqual(distinct.status, "applied", distinct.render())
        self.assertEqual(self.applied(), ["one", "two"])

    def inputs(self):
        return (self.root / "inputs.md").read_text(encoding="utf-8")

    def test_a_file_effect_with_changed_content_writes_the_new_content(self):
        """A repeat ``plan-ready`` with a new Run start block is a new intent."""
        first = self.run_declared("plan-ready", ["first"])
        self.assertEqual(first.status, "applied", first.render())
        self.assertIn("## Run start\nfirst\n", self.inputs())
        second = self.run_declared("plan-ready", ["second"])
        self.assertEqual(second.status, "applied", second.render())
        self.assertEqual(tuple(second.changed), ("inputs.md",))
        self.assertIn("## Run start\nsecond\n", self.inputs())

    def test_a_write_back_a_b_a_b_is_not_falsely_suppressed_as_a_replay(self):
        """``A -> B -> A -> B`` writes each time; the first ``A`` never replays.

        A content payload alone still replays a write-back whose earlier bytes
        sit in the ledger; the journal scopes a commit to the revision it was
        planned against, so each change on a new base is a fresh commit.
        """
        seen = []
        for text in ("A", "B", "A", "B"):
            receipt = self.run_declared("plan-ready", [text])
            self.assertEqual(receipt.status, "applied",
                             f"{text}: {receipt.render()}")
            self.assertEqual(tuple(receipt.changed), ("inputs.md",))
            seen.append(self.inputs())
        self.assertIn("## Run start\nA\n", seen[2])
        self.assertTrue(self.inputs().endswith("## Run start\nB\n"), self.inputs())

    def test_a_true_no_op_stays_a_no_op(self):
        """Re-running with the exact content already on disk changes nothing."""
        first = self.run_declared("plan-ready", ["steady"])
        self.assertEqual(first.status, "applied", first.render())
        before = self.inputs()
        again = self.run_declared("plan-ready", ["steady"])
        self.assertEqual(again.status, "no-op", again.render())
        self.assertEqual(tuple(again.changed), ())
        self.assertEqual(self.inputs(), before)


# -- the shipped pack:delivery lifecycle declarations --------------------------

BOARD_REPO = "fixture/one"
BOARD_NUMBER = 61
POSTER = "fixture-poster"
COMMENTS: dict[str, dict] = {}


def _offline_board_api(method, endpoint, payload=None, *, credentials):
    """The GitHub REST seam, offline: one comment round-trip per marker."""
    if method == "GET" and endpoint == "/user":
        return {"login": POSTER}
    if method == "POST" and endpoint == f"/repos/{BOARD_REPO}/issues/{BOARD_NUMBER}/comments":
        native = str(len(COMMENTS) + 1)
        body = json.loads(payload.decode("utf-8"))["body"] if payload else None
        item = {"id": int(native), "body": body,
                "html_url": (f"https://github.com/{BOARD_REPO}/issues/{BOARD_NUMBER}"
                             f"#issuecomment-{native}"),
                "issue_url": f"https://api.github.com/repos/{BOARD_REPO}/issues/{BOARD_NUMBER}",
                "user": {"login": POSTER}}
        COMMENTS[native] = item
        return item
    if method == "GET" and endpoint.startswith(
            f"/repos/{BOARD_REPO}/issues/{BOARD_NUMBER}/comments?"):
        return list(COMMENTS.values())
    if method == "GET" and endpoint.startswith(f"/repos/{BOARD_REPO}/issues/comments/"):
        return COMMENTS[endpoint.rsplit("/", 1)[-1]]
    raise AssertionError(f"unexpected board request: {method} {endpoint}")


PACKAGED_TOML = '''version = 1
[workspace]
name = "example"
skill_namespace = "example-"
[task_events]
local = true
[adapters]
module = "adapter.py"
[kinds.project]
name = "projects"
folder = "projects"
[transitions]
directory = "transitions"
rules = "register_rules"
'''

PACKAGED_ADAPTER = '''\
from types import SimpleNamespace

from otto.declarations import RecordHandle, RuleEntry, RuleRegistry, StateRead


def read_lifecycle(invocation):
    """The trusted facts the shipped delivery declarations read, per task."""
    project = str(invocation.arguments.get("project"))
    task = str(invocation.arguments.get("task"))
    fields = {"project": project, "task": task, "source": "rev-1",
              "progress": f"[ ] claimed {task}",
              "reservation": "reserve-a1",
              "review-round": "R1", "review-range": "b..c"}
    record = SimpleNamespace(fields=fields, status="active")
    ref = SimpleNamespace(kind="project", id=project)
    evidence = RecordHandle("evidence", ref, f"projects/{project}/plan.md",
                            "rig-identity", record)
    return StateRead({"actor": "orchestrator", "allowed": ["orchestrator"],
                      "source": "rev-1", "holder": "manager-1",
                      "claimable_progress": "manager-1",
                      "board": {"repository": "fixture/one", "number": 61},
                      "evidence": evidence})


def register_rules(workspace):
    return RuleRegistry(readers={"software.lifecycle": RuleEntry(read_lifecycle)})
'''

RIG_PLAN = """# Alpha

**Project:** alpha
**Status:** active
"""

RIG_TASKS = """# Tasks — Alpha

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| A-1 Build | N | — | lib | test build | manager-1 |
| A-2 Test | N | A-1 | lib | test test | manager-1 |
"""


class ShippedLifecycleIdentityTests(unittest.TestCase):
    """The shipped lifecycle declarations commit per task on a git-backed root.

    The declaration bytes are the package's own (``templates/delivery/
    transitions``); the rig supplies only the trusted ``software.lifecycle``
    facts the declarations read, as the suite's other consumer rigs do, and the
    board is the offline REST seam. Both invocations travel the same
    ``transitions.invoke`` -> ``invoke_declared`` seam ``otto transition`` uses.
    """

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / "transitions").mkdir()
        (self.root / "projects/alpha").mkdir(parents=True)
        (self.root / "otto.toml").write_text(PACKAGED_TOML, encoding="utf-8")
        (self.root / "adapter.py").write_text(PACKAGED_ADAPTER, encoding="utf-8")
        (self.root / "projects/alpha/plan.md").write_text(RIG_PLAN, encoding="utf-8")
        (self.root / "projects/alpha/tasks.md").write_text(RIG_TASKS, encoding="utf-8")
        self.declarations = {}
        for name in ("task-claim", "review-start"):
            self.declarations[name] = (SHIPPED / f"{name}.toml").read_bytes()
            (self.root / "transitions" / f"{name}.toml").write_bytes(
                self.declarations[name])
        self.workspace = load_workspace(self.root)
        COMMENTS.clear()
        env = patch.dict(os.environ, {
            "GH_TOKEN": "offline-board-token",
            "OTTO_BOARD_TRANSPORT": "rest",
            "OTTO_BOARD_POSTER": POSTER,
            "OTTO_BOARD_SEND_STORE": str(self.root / "board.sqlite")})
        env.start()
        self.addCleanup(env.stop)
        api = patch("otto.effects.github_api", side_effect=_offline_board_api)
        api.start()
        self.addCleanup(api.stop)

    def tasks(self):
        return (self.root / "projects/alpha/tasks.md").read_text(encoding="utf-8")

    def progress(self, task):
        """The card's status as the task event ref records it."""
        return live_task_states(self.root, "alpha")[task].status

    def test_task_claim_reserves_both_tasks_through_the_durable_ledger(self):
        first = invoke(self.workspace, "task-claim", ("alpha", "A-1", "--session", "s",
                                                     "--holder", "manager-1"))
        second = invoke(self.workspace, "task-claim", ("alpha", "A-2", "--session", "s",
                                                      "--holder", "manager-1"))
        self.assertEqual(first.status, "applied", first.render())
        self.assertEqual(second.status, "applied", second.render())
        self.assertEqual(tuple(first.changed), ("refs/otto/tasks/alpha",))
        self.assertEqual(tuple(second.changed), ("refs/otto/tasks/alpha",))
        self.assertEqual(self.progress("A-1"), "[ ] claimed A-1")
        self.assertEqual(self.progress("A-2"), "[ ] claimed A-2")
        states = live_task_states(self.root, "alpha")
        self.assertEqual((states["A-1"].claimer, states["A-2"].claimer), ("manager-1",) * 2)

    def test_a_claim_after_a_release_is_a_new_change_not_a_replay(self):
        argv = ("alpha", "A-1", "--session", "s", "--holder", "manager-1")
        self.assertEqual(invoke(self.workspace, "task-claim", argv).status, "applied")
        TaskEventStore(self.root, "alpha").append_with_retry(
            [new_event("alpha", "A-1", "release", "manager-1")])
        again = invoke(self.workspace, "task-claim", argv)
        self.assertEqual(again.status, "applied", again.render())
        self.assertEqual(live_task_states(self.root, "alpha")["A-1"].claimer, "manager-1")

    def test_review_start_records_both_tasks_through_the_durable_ledger(self):
        first = invoke(self.workspace, "review-start", ("alpha", "A-1"))
        second = invoke(self.workspace, "review-start", ("alpha", "A-2"))
        self.assertEqual(first.status, "applied", first.render())
        self.assertEqual(second.status, "applied", second.render())
        self.assertEqual(tuple(second.changed), ("refs/otto/tasks/alpha",))
        self.assertEqual(self.progress("A-1"), "[ ] claimed A-1")
        self.assertEqual(self.progress("A-2"), "[ ] claimed A-2")


class MultiKeyCommitRevisionTests(unittest.TestCase):
    """Per-key revisions in ``complete_many`` / ``record_partial_many`` (F1) and N1."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        self.journal = self.root / "commit.db"

    def test_multi_key_commit_completes_when_secondary_key_revision_differs_from_primary(self):
        """Primary ``key_a`` (rev 1 -> 2) + fresh secondary ``key_b`` (rev 0 -> 1) both apply."""
        from otto.application import (Authority, AuthorityMap, CommitJournal,
                                      ResourceGrant, ResourceKey, apply,
                                      change_identity)
        from otto.transitions import ChangeSet, Effect

        key_a = ResourceKey("example", "tasks.md")
        key_b = ResourceKey("example", "board#61")
        grants = AuthorityMap([
            (key_a, ResourceGrant("lead", "lead")),
            (key_b, ResourceGrant("lead", "lead")),
        ])
        authority = Authority(key_a, "lead", "granted", "lead", 0, grants)

        # Advance primary key_a alone to revision 1.
        first_effect = Effect("seed-a", "change", lambda: True, lambda: "a1",
                              target=key_a.as_tuple(), payload="seed")
        first = apply(ChangeSet("seed", (first_effect,), (), pending=("seed-a",)),
                      authority, 0, journal=self.journal)
        self.assertTrue(first.ok, first.to_dict())
        self.assertEqual(CommitJournal(self.journal).revision(key_a), 1)
        self.assertEqual(CommitJournal(self.journal).revision(key_b), 0)

        # Now commit across primary key_a (1 -> 2) and fresh secondary key_b (0 -> 1).
        eff_a = Effect("write-a", "change", lambda: True, lambda: "a2",
                       target=key_a.as_tuple(), payload="a2")
        eff_b = Effect("post-b", "post", lambda: True, lambda: "b1",
                       target=key_b.as_tuple(), payload="b1")
        change = ChangeSet("close", (eff_a, eff_b), (), pending=("write-a", "post-b"))
        second = apply(change, authority, 1, journal=self.journal)
        self.assertTrue(second.ok, second.to_dict())
        self.assertEqual(second.status, "committed")
        self.assertEqual(second.revision, 2)
        self.assertEqual(second.committed, ("a2",))
        self.assertEqual(second.posted, ("b1",))

        journal = CommitJournal(self.journal)
        ident = change_identity(change)
        rec_a = journal.commit(ident, key_a)
        rec_b = journal.commit(ident, key_b)
        self.assertEqual(rec_a["state"], "applied")
        self.assertEqual(rec_a["revision"], 2)
        self.assertEqual(rec_b["state"], "applied")
        self.assertEqual(rec_b["revision"], 1)

    def test_multi_key_partial_commit_records_receipt_on_divergent_secondary_key(self):
        """A failed multi-key commit persists partial receipts at each key's own revision."""
        from otto.application import (Authority, AuthorityMap, CommitJournal,
                                      ResourceGrant, ResourceKey, apply,
                                      change_identity)
        from otto.transitions import ChangeSet, Effect

        key_a = ResourceKey("example", "tasks.md")
        key_b = ResourceKey("example", "board#61")
        grants = AuthorityMap([
            (key_a, ResourceGrant("lead", "lead")),
            (key_b, ResourceGrant("lead", "lead")),
        ])
        authority = Authority(key_a, "lead", "granted", "lead", 0, grants)

        seed = Effect("seed-a", "change", lambda: True, lambda: "a1",
                      target=key_a.as_tuple(), payload="seed")
        self.assertTrue(apply(ChangeSet("seed", (seed,), (), pending=("seed-a",)),
                              authority, 0, journal=self.journal).ok)

        def fail_b():
            raise RuntimeError("boom")

        eff_a = Effect("write-a", "change", lambda: True, lambda: "a2",
                       target=key_a.as_tuple(), payload="a2")
        eff_b = Effect("post-b", "post", lambda: True, fail_b,
                       target=key_b.as_tuple(), payload="b1")
        change = ChangeSet("close", (eff_a, eff_b), (), pending=("write-a", "post-b"))
        failed = apply(change, authority, 1, journal=self.journal)
        self.assertFalse(failed.ok)
        self.assertTrue(failed.errors)

        journal = CommitJournal(self.journal)
        ident = change_identity(change)
        rec_a = journal.commit(ident, key_a)
        rec_b = journal.commit(ident, key_b)
        self.assertEqual(rec_a["state"], "pending")
        self.assertEqual(rec_a["revision"], 2)
        self.assertEqual(rec_a["receipt"]["committed"], ["a2"])
        self.assertEqual(rec_b["state"], "pending")
        self.assertEqual(rec_b["revision"], 1)
        self.assertEqual(rec_b["receipt"]["committed"], ["a2"])

    def test_file_effect_non_bytes_transform_does_not_raise_type_error(self):
        """A transform returning non-bytes leaves ``Effect.payload`` as ``None`` (N1)."""
        from otto.effects import _file_effect

        (self.root / "note.md").write_text("hello\n", encoding="utf-8")
        effect = _file_effect(self.root, "note.md", "record", lambda old: "not-bytes")
        self.assertIsNone(effect.payload)


if __name__ == "__main__":
    unittest.main()
