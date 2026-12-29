"""SW-10 combined clean-room rehearsal: the released software template and a
supported host adapter, run by a fresh actor that reads only the shipped front
door.

The card's focused proof is: *a project through merged-head proof, approval,
publication and carry; an addressed wake and handoff; a stale proof refused; an
interrupted session recovered; the next agent recovering state from the records;
an independent receiver*, and the fresh-clone dispatcher checks run through the
installed pin — a second clone, a denied start, recovery, and an upgrade that
preserves local overrides; two workspaces using the same installed software
template with different local settings, both upgraded, with their effective
outputs compared.

The clean-room rule the card sets: the actor has only the shipped front door, a
toy product and one named qualification command, and no astrid-dev or Astrid
Marketing checkout reachable. This rehearsal therefore installs the ``software``
organisation from the packaged catalogue (never a consumer checkout), runs a toy
project on disposable copies, and reads state back from the packaged handoff
port. It writes nothing into any consumer repository.

Run foreground from the exact candidate checkout:
    python3 -m unittest tests.test_sw10_rehearsal -v
"""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import json
from io import StringIO
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otto import cli, templates
from otto.config import load_workspace
from otto.hosts import issue_handoff, worker_checkpoint, worker_start

# The toy product the fresh actor runs end to end.
PRODUCTION = "toy"
# The inherited procedure a same-version, procedure-only change edits.
ITERATE = "guidance/workstreams/iterate.md"
CHANGE = "The next agent reconfirms the current owner before it iterates."
BRIEF = (
    "---\ndescription: Write the brief.\nskill: true\n---\n# Write a brief\n"
    "## When to use\nWhen a brief is needed.\n"
    "## Outcome\nProduce the agreed brief.\n"
    "## Inputs\nThe owner decision and the agreed scope.\n"
    "## Procedure\nWrite the brief and record each remaining decision.\n"
    "## Completion\nRecord all remaining decisions.\n")


class CleanRoomTemplateTests(unittest.TestCase):
    """A fresh actor stands the software template up from the packaged front door."""

    def command(self, *args, status=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(list(map(str, args)))
        self.assertEqual(code, status, (args, err.getvalue(), out.getvalue()[:800]))
        return err.getvalue() or out.getvalue()

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.outer = Path(scratch.name).resolve()
        # The package under test, captured before the pin bump below moves it.
        self.package = templates.PACKAGE_ROOT.resolve()
        # A disposable, byte-identical package the tests may modify to model a
        # pin bump without touching the checkout under test.
        self.assets = self.outer / "assets"
        for folder in ("templates", "guidance", "docs"):
            shutil.copytree(templates.PACKAGE_ROOT / folder, self.assets / folder)
        self.previous = Path(templates.__file__).resolve().parent
        self.enterContext(patch.object(templates, "PACKAGE_ROOT", self.assets))
        self.enterContext(patch.object(cli, "PACKAGE_ROOT", self.assets))
        # P3-F1b: the delivery selection read now lives in the engine.
        self.enterContext(patch("otto.transitions.PACKAGE_ROOT", self.assets))

    def workspace(self, name="primary"):
        repo = self.outer / name
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        root = repo / "workspace"
        self.command("new", root, "--template", "software")
        return root

    def clone(self, root, name):
        dest = self.outer / name / "workspace"
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", str(dest.parent)], check=True)
        shutil.copytree(root, dest, ignore=shutil.ignore_patterns(".generated"))
        return dest

    def override(self, root, source, stem, marker):
        """Author one local override a software workspace is allowed to declare."""
        (root / "agent/shared/workstreams").mkdir(parents=True, exist_ok=True)
        (root / f"agent/shared/workstreams/{stem}.md").write_text(
            BRIEF + f"\nLocal choice: {marker}\n", encoding="utf-8")
        target = f"workspace:workspace:shared/workstreams/{stem}"
        declaration = root / "otto.toml"
        declaration.write_text(
            declaration.read_text(encoding="utf-8")
            + f'\n[guidance.replacements]\n"{source}" = "{target}"\n', encoding="utf-8")
        return target

    def pin(self, root):
        declaration = root / "otto.toml"
        text = declaration.read_text(encoding="utf-8")
        if "[otto]" not in text:
            declaration.write_text(text + '\n[otto]\ncommit = "' + "1" * 40 + '"\n',
                                   encoding="utf-8")

    def project(self, root, folder=PRODUCTION):
        self.command("--root", root, "new", "project", folder)
        return root / "projects" / folder

    def snapshot(self, root):
        return {path.relative_to(root).as_posix(): path.read_bytes()
                for path in root.rglob("*")
                if path.is_file() and not path.is_symlink() and ".generated" not in path.parts}

    def upgrade(self, root, *extra):
        return self.command(
            "--root", root, "upgrade", "--owner", "projects/held/plan.md",
            "--intake", "projects/held/inputs.md", "--authority", "inputs.md#D1",
            "--previous-package", self.previous, *extra)

    def test_a_fresh_actor_stands_up_and_runs_a_toy_product(self):
        root = self.workspace()
        self.command("--root", root, "check")
        workspace = load_workspace(root)
        self.assertEqual(workspace.config.organisation.name, "software")
        self.assertEqual(workspace.config.organisation.version, "1")

        project = self.project(root)
        self.assertIn(f"**Project:** {PRODUCTION}", (project / "plan.md").read_text())
        for name in ("plan.md", "inputs.md", "tasks.md"):
            self.assertTrue((project / name).is_file(), name)

        # The toy product runs through the installed front doors only.
        self.command("--root", root, "check")
        self.command("--root", root, "views", "generate")
        self.command("--root", root, "check")

        # Every inherited source resolves from the Otto package: no consumer
        # checkout (astrid-dev or Astrid Marketing) is reachable to this actor.
        inventory = templates.discover_templates(workspace)
        self.assertTrue(inventory)
        for name, manifest in inventory.items():
            self.assertEqual(manifest.owner, self.package, name)
            self.assertTrue(manifest.source.is_file(), name)

    def test_two_clones_keep_different_local_settings_across_an_upgrade(self):
        root = self.workspace()
        self.command("--root", root, "check")
        alpha, bravo = self.clone(root, "alpha"), self.clone(root, "bravo")

        # The same installed template, two different local settings: each clone
        # replaces the shared plan procedure with its own authored brief.
        target_a = self.override(alpha, "otto:workstreams/plan", "plan", "ALPHA-ONLY")
        target_b = self.override(bravo, "otto:workstreams/plan", "plan", "BRAVO-ONLY")
        for ws in (alpha, bravo):
            self.pin(ws)
            self.project(ws, "held")
            self.command("--root", ws, "skills", "build")
            self.command("--root", ws, "check")
        self.assertIn("ALPHA-ONLY", self.command("--root", alpha, "guidance", "show", target_a))
        self.assertIn("BRAVO-ONLY", self.command("--root", bravo, "guidance", "show", target_b))

        # A same-version, procedure-only change to a *non-overridden* inherited
        # document: the package bytes move, the workspace files do not.
        iterate = self.assets / ITERATE
        iterate.write_text(iterate.read_text(encoding="utf-8") + "\n" + CHANGE + "\n",
                           encoding="utf-8")

        for ws in (alpha, bravo):
            (ws / "projects/held/inputs.md").write_text(
                (ws / "projects/held/inputs.md").read_text(encoding="utf-8")
                + "\nDecision D1 permits the pin update only.\n", encoding="utf-8")
        before = {ws: self.snapshot(ws) for ws in (alpha, bravo)}
        for ws in (alpha, bravo):
            preview = json.loads(self.upgrade(ws, "--preview"))
            # Nothing is auto-merged, and only the declaration moves.
            self.assertEqual(self.snapshot(ws), before[ws])
            self.assertEqual([effect["path"] for effect in preview["effects"]],
                             ["workspace/otto.toml"])
            changed = {change["key"] for change in preview["context"]["changes"]
                       if change["section"] == "resources"}
            self.assertIn(ITERATE, changed)
            self.upgrade(ws, "--apply", preview["preview_id"])
            self.command("--root", ws, "skills", "build")
            self.command("--root", ws, "check")

        # Upgraded and compared: each clone still resolves its own local choice,
        # and both now inherit the changed default for the untouched procedure.
        for ws, local, target in ((alpha, "ALPHA-ONLY", target_a),
                                  (bravo, "BRAVO-ONLY", target_b)):
            self.assertIn(local, self.command("--root", ws, "guidance", "show", target))
            self.assertIn(CHANGE, self.command("--root", ws, "guidance", "show", "otto:workstreams/iterate"))
            self.assertEqual(load_workspace(ws).config.organisation.sha256,
                             templates.organisation_selection("software").sha256)
        # The local files the two clones authored are byte-for-byte unchanged.
        for ws in (alpha, bravo):
            for path, content in before[ws].items():
                if path.startswith("agent/shared/workstreams/"):
                    self.assertEqual((ws / path).read_bytes(), content, path)

    def test_a_missing_packaged_resource_is_a_recorded_failure(self):
        # The actor needs no outside file. A package short of a declared
        # resource is refused at its own line, never silently tolerated.
        broken = replace(templates.organisation_templates()["software"],
                         documents=("templates/absent/*.md",))
        with patch.object(templates, "ORGANISATION_CATALOGUE", {"software": broken}):
            with self.assertRaisesRegex(ValueError, "declares no document"):
                templates.organisation_bundle("software")

        payload = self.assets / "templates/dispatch/project-ready.toml"
        payload.unlink()
        with self.assertRaises(ValueError):
            templates.organisation_bundle("software")


BOARD = "owner/repo#426"
RUN = "otto-organisations-2026-12"
TASK = "sw-10/toy-1"
REVISION = "abc1234"
SECRET = "local-handoff-passphrase"


def assignment(**overrides):
    values = {
        "attempt_id": "att-1",
        "run": RUN,
        "task": TASK,
        "workspace": "/work/ws",
        "repo": "owner/repo",
        "issue": 426,
        "generation": 1,
        "holder": "holder-1",
        "host": "host-a",
        "holder_binding": "binding-a",
    }
    values.update(overrides)
    return worker_checkpoint.Assignment(**values)


class HandoffRehearsalTests(unittest.TestCase):
    """An addressed wake and handoff, a stale proof refused, and a next agent
    that recovers the interrupted session's state from the durable records."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-sw10-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.redactor = worker_checkpoint.Redactor(secrets=(SECRET,))

    def store(self):
        return worker_checkpoint.CheckpointStore(self.root, redactor=self.redactor)

    def commit(self, store, target, *, sequence=None, base_revision=REVISION,
               next_step="finish the last step", evidence=("proof-1",), gaps=()):
        refs = [
            store.upload(target, 0, b"already-on-the-remote", pushed=True),
            store.upload(target, 1, b"only-copy-local-diff"),
            store.upload(target, 2, b"EVIDENCE-BLOB", kind="evidence"),
        ]
        return store.commit(
            target, refs, base_revision=base_revision, next_step=next_step,
            uploaded_at="2026-12-23T00:00:00Z", evidence=list(evidence),
            receipts=[], gaps=list(gaps), status="complete", sequence=sequence)

    def request(self, **overrides):
        values = {"board": BOARD, "run": RUN, "task": TASK}
        values.update(overrides)
        return issue_handoff.HandoffRequest(**values)

    def resolve(self, request=None, *, access=(BOARD,)):
        return issue_handoff.resolve_handoff(
            self.root, request or self.request(), access=access, redactor=self.redactor)

    def test_the_next_agent_recovers_the_interrupted_session(self):
        store = self.store()
        self.commit(store, assignment(), sequence=1, base_revision=REVISION)
        # The interrupting (newer) attempt is incomplete: its archive has a gap.
        self.commit(store, assignment(), sequence=2, base_revision="gapped0",
                    next_step="resume the toy production", gaps=["archive/part-2 missing"])

        handoff = self.resolve()
        self.assertTrue(handoff.found)
        self.assertFalse(handoff.refused)
        # The newest *complete* reference wins; the gapped one never masks it.
        self.assertEqual(handoff.sequence, 1)
        self.assertEqual(handoff.revision, REVISION)
        self.assertEqual(handoff.unfinished_step, "finish the last step")

        # The addressed wake carries the handoff as one STATUS fragment naming
        # identity, counts and digests only — never payload bytes or receipts.
        message = issue_handoff.status_message([handoff])
        self.assertEqual(message["type"], "STATUS")
        body = "\n".join(message["bodies"])
        self.assertIn(TASK, body)
        self.assertIn(handoff.alias, body)
        self.assertIn("Remaining", body)
        self.assertNotIn("EVIDENCE-BLOB", body)

    def test_a_stale_proof_is_refused_with_no_substitute(self):
        store = self.store()
        first = self.commit(store, assignment(), sequence=1, base_revision=REVISION)
        self.commit(store, assignment(attempt_id="att-2"), sequence=2,
                    base_revision="newer000")
        # The pinned checkpoint's own object is gone: the alias is stale.
        (self.root / "objects" / first.ranges[1].sha256).unlink()
        handoff = self.resolve(self.request(alias="otto-checkpoint-att-1-1"))
        self.assertFalse(handoff.found)
        self.assertTrue(handoff.refused)
        self.assertTrue(handoff.reason.startswith(issue_handoff.STALE_ALIAS))
        rendered = issue_handoff.render_handoff(handoff)
        self.assertIn("refused", rendered)
        self.assertNotIn("otto-checkpoint-att-2-2", rendered)

    def test_a_denied_receiver_gets_a_refusal_not_the_state(self):
        store = self.store()
        self.commit(store, assignment())
        handoff = self.resolve(access=())
        self.assertTrue(handoff.refused)
        self.assertFalse(handoff.found)
        self.assertIn(issue_handoff.DENIED_ACCESS, handoff.reason)


class DeniedStartTests(unittest.TestCase):
    """The fresh-clone dispatcher checks: two clones that share one coordinator
    journal cannot both start the same assignment, so the clone denied custody
    stays read-only rather than launching on its own authority."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-sw10-start-")
        self.addCleanup(temp.cleanup)
        # The one local journal the two clones share — the same authority, so
        # one reservation can admit exactly one start.
        self.store = worker_start.LaunchStore(Path(temp.name) / "coord")

    def intent(self, **overrides):
        values = {
            "workspace": "/work/toy",
            "issue": "426",
            "run": RUN,
            "task": TASK,
            "attempt_id": "att-1",
            "generation": 1,
            "host_binding": "binding-a",
            "role": "worker",
            "session_ref": "session-a",
            "governing_owner": "owner",
            "repository": "owner/repo",
            "base": "0" * 40,
            "host": "host-a",
            "operation_id": "op-1",
            "predecessor": None,
            "brief_sha256": "d" * 64,
        }
        values.update(overrides)
        return worker_start.LaunchIntent(**values)

    def test_a_denied_start_leaves_the_second_clone_read_only(self):
        first = self.intent()
        self.store.record(first)
        self.store.claim_native(first, "native-a")
        self.assertEqual(self.store.native_id("att-1"), "native-a")

        # A second clone sharing the journal cannot take the one start: its
        # competing attempt for the same reservation generation is refused and
        # nothing is recorded, so it stays read-only.
        second = self.intent(attempt_id="att-2", operation_id="op-2")
        with self.assertRaisesRegex(worker_start.LaunchError, "already holds generation"):
            self.store.record(second)
        self.assertIsNone(self.store.read("att-2"))

        # A superseded generation cannot take custody from the holder either.
        stale = self.intent(attempt_id="att-0", generation=0)
        with self.assertRaisesRegex(worker_start.LaunchError, "superseded"):
            self.store.record(stale)
        self.assertEqual(
            self.store.current_custody("/work/toy", "426", TASK).attempt_id, "att-1")


if __name__ == "__main__":
    unittest.main()
