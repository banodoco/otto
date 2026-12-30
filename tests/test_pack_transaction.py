"""The pack transaction's contract (PK-4b-core): one commit, safely resumable.

``otto packs remove --apply`` and ``otto packs update --apply`` are one generic
multi-file transaction committed through ``otto.application.apply``. The card's
proofs live here: the deselect lands before a single byte is released, a stale
preview is refused without writing, a failure after each write or delete step
resumes to a complete state, an interrupted retirement of one of two packs
finishes, competing writers serialize on the one ledger, and a removal unwinds
every pass that still owns workspace bytes — reverting exactly its own intent
spans, then releasing the pack — before it releases a single byte
(``PK-4b-semantic``).
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from otto import adaptations, pack_cli
from otto import config as otto_config
from otto import transitions as otto_transitions
from otto.cli import main
from otto.config import load_workspace
from otto.pack_manifest import PackRefused, pack_digest, plan_remove, verify_selection

ROOT = Path(__file__).resolve().parents[1]
BASE = 'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'
SHA = "a" * 64
#: A second writer that holds the workspace's transaction lock while it works.
#: It announces itself from *inside* the lock, so the waiting writer's clock
#: starts while the lock is provably taken.
LOCK_HOLDER = (
    "import sys, time\n"
    "from pathlib import Path\n"
    "from otto.pack_cli import _one_writer\n"
    "with _one_writer(Path(sys.argv[1])):\n"
    "    print('held', flush=True)\n"
    "    time.sleep(1.0)\n")


class TransactionCase(unittest.TestCase):
    """A workspace with local packs, a durable ledger and no git remote needed."""

    def workspace(self, packs=("one",), *, queue=()) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        (root / "otto.toml").write_text(
            BASE + "".join(
                f'[[packs]]\nid = "{pack}"\norigin = "local"\n'
                f'path = ".otto/packs/{pack}"\nselect = ["software"]\n'
                for pack in packs),
            encoding="utf-8")
        for pack in packs:
            self.write_pack(root, pack)
        if queue:
            adaptations.write_queue(root, adaptations.Queue(
                tuple(adaptations.QueueItem(pack=pack, semantic=semantic)
                      for pack, semantic in queue)))
        # A durable ledger: the resumed run reads `.otto/commit.db`, not memory.
        subprocess.run(("git", "-C", str(root), "init", "-q"), check=True)
        return root

    def write_pack(self, root: Path, pack_id: str) -> Path:
        directory = root / ".otto" / "packs" / pack_id
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "pack.toml").write_text(
            f'version = 1\nid = "{pack_id}"\nname = "{pack_id}"\n'
            'applies_to = "*"\nbindings = []\n', encoding="utf-8")
        (directory / "notes.md").write_text(f"# {pack_id}\n", encoding="utf-8")
        return directory

    def bindings(self, root: Path, pack_id: str) -> Path:
        directory = root / "bindings" / pack_id
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "answer.json").write_text("{}\n", encoding="utf-8")
        return directory

    def shard(self, root: Path, pack_id: str, semantic: str, state: str) -> Path:
        return adaptations.write_shard(root, adaptations.Shard(
            pack=pack_id, semantic=semantic, state=state,
            prior_revision="before", prior_digest="a" * 64,
            target_revision="after", approval="owner-approved"))

    def own(self, root: Path, pack_id: str, semantic: str, *, state: str = "applied",
            target: str = "docs/guide.md", prior: str = "Prior prose.\n",
            edited: str = "Adapted prose.\n") -> "adaptations.OwnedSpan":
        """Append one owned markdown span for ``pack_id`` to ``target`` and record it.

        The target keeps human prose around the pack's span, and a second call
        for another pack adds its span after the first — the sibling-pack bytes a
        removal must leave alone.
        """
        path = root / target
        path.parent.mkdir(parents=True, exist_ok=True)
        key = adaptations.OwnershipKey(pack_id, semantic, "main", "1", "0")
        text = (path.read_text(encoding="utf-8") if path.is_file()
                else "# Guide\n\nHuman prose stays.\n\n")
        text += f"<!-- otto:span {key} -->\n{edited}<!-- otto:end {key} -->\n"
        path.write_text(text, encoding="utf-8")
        span = next(located for located in adaptations.adapter_for("markdown").spans(text)
                    if located.key == str(key))
        owned = adaptations.OwnedSpan(key, target, span.start, span.end, prior, edited,
                                      "markdown")
        adaptations.write_shard(root, adaptations.Shard(
            pack=pack_id, semantic=semantic, state=state, prior_revision="before",
            prior_digest="a" * 64, target_revision="after", approval="owner-approved",
            spans=(owned,)))
        return owned

    def invoke(self, root: Path, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(["--root", str(root), "packs", *argv])
        return status, out.getvalue(), err.getvalue()

    def preview_steps(self, root: Path, pack_id: str) -> list[str]:
        """The plan's step names, in commit order, from the read-only preview."""
        status, out, err = self.invoke(root, "remove", pack_id, "--json")
        self.assertEqual(status, 0, err)
        return [f"{step['phase']}:{step['path']}"
                for step in json.loads(out)["transaction"]["steps"]]

    def fail_step(self, root: Path, index: int):
        """Run one removal in-process, failing the ``index``-th write or delete."""
        landed: list[str] = []
        real = pack_cli._apply_step

        def flaky(target, step):
            landed.append(step.name)
            if len(landed) == index + 1:
                raise OSError("injected failure")
            return real(target, step)

        with mock.patch("otto.pack_cli._apply_step", side_effect=flaky):
            return self.invoke(root, "remove", "one", "--apply", "--json")

    def journal(self, root: Path) -> list[tuple[str, int, str, str]]:
        path = root / ".otto" / "commit.db"
        if not path.is_file():
            return []
        with sqlite3.connect(path) as db:
            return db.execute(
                "SELECT key, revision, state, identity FROM commits").fetchall()

    def assert_one_commit(self, root: Path) -> None:
        """Every fenced key carries one applied row, one identity, no fence left."""
        rows = self.journal(root)
        self.assertTrue(rows)
        self.assertEqual({state for _, _, state, _ in rows}, {"applied"})
        self.assertEqual(len({revision for _, revision, _, _ in rows}), 1)
        self.assertEqual(len({identity for _, _, _, identity in rows}), 1)

    def assert_released(self, root: Path, pack_id: str, *, stranded: int = 0) -> None:
        """The pack is deselected and its bytes are gone — no partial *workspace*.

        An attempt that failed part-way keeps its own fence in the ledger: that
        is the engine's record of an acknowledgement it never received, and it
        names the identity of the attempt that failed. ``stranded`` is how many
        keys only such an attempt ever fenced — a landed step the resume no
        longer owes, because the plan is re-derived from the tree and the step's
        file is already gone. The record is inert: a later transaction names a
        different intent on a later revision, which the two-pack retirement test
        proves by retiring the second pack through the same ledger.
        """
        self.assertNotIn(f'id = "{pack_id}"', (root / "otto.toml").read_text(encoding="utf-8"))
        self.assertFalse((root / ".otto" / "packs" / pack_id).exists())
        newest: dict[str, tuple[int, str]] = {}
        for key, revision, state, _ in self.journal(root):
            if key not in newest or revision > newest[key][0]:
                newest[key] = (revision, state)
        self.assertTrue([state for _, state in newest.values() if state == "applied"],
                        "the transaction recorded no commit at all")
        residue = sorted(key for key, (_, state) in newest.items() if state != "applied")
        self.assertEqual(len(residue), stranded, f"unexpected stranded fences: {residue}")

    def snapshot(self, root: Path) -> dict[str, bytes]:
        return {path.relative_to(root).as_posix(): path.read_bytes()
                for path in sorted(root.rglob("*")) if path.is_file()}


class RemoveTransactionTests(TransactionCase):
    def test_apply_lands_deselect_regenerate_and_release_as_one_commit(self):
        root = self.workspace(("one", "two"), queue=[("one", "adapt-one"), ("two", "adapt-two")])
        self.bindings(root, "one")
        self.shard(root, "one", "done", "superseded")
        (root / ".otto" / "overrides").mkdir(parents=True, exist_ok=True)
        (root / ".otto" / "overrides" / "one.toml").write_text("[x]\n", encoding="utf-8")

        status, out, err = self.invoke(root, "remove", "one", "--apply", "--json")

        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["status"], "committed")
        self.assertIn("deselect:otto.toml", payload["committed"])
        self.assertIn("regenerate:.otto/state/queue.toml", payload["committed"])
        self.assertIn("finalize:.otto/provenance/one/done.toml", payload["committed"])
        self.assertIn("finalize:.otto/overrides/one.toml", payload["committed"])
        # The selection is dropped before a single byte is released: the byte
        # release can only ever be the last thing this transaction does.
        self.assertLess(payload["committed"].index("deselect:otto.toml"),
                        payload["committed"].index("finalize:.otto/packs/one/pack.toml"))
        self.assertLess(payload["committed"].index("regenerate:.otto/state/queue.toml"),
                        payload["committed"].index("finalize:.otto/packs/one/pack.toml"))
        self.assert_released(root, "one")
        self.assertTrue((root / ".otto" / "packs" / "two" / "pack.toml").is_file())
        self.assertEqual([item.pack for item in adaptations.read_queue(root).items], ["two"])
        self.assertFalse((root / ".otto" / "provenance" / "one" / "done.toml").exists())
        self.assertFalse((root / ".otto" / "overrides" / "one.toml").exists())
        self.assert_one_commit(root)
        self.assertEqual(payload["revision"], self.journal(root)[0][1])

    def test_the_workspace_answers_and_the_reserved_namespace_are_kept(self):
        root = self.workspace(("one",))
        self.bindings(root, "one")
        (root / ".otto" / "trust.toml").write_text('version = 1\n', encoding="utf-8")
        kept = {path: (root / path).read_bytes()
                for path in ("bindings/one/answer.json", ".otto/trust.toml")}

        status, _, err = self.invoke(root, "remove", "one", "--apply")

        self.assertEqual(status, 0, err)
        self.assertEqual({path: (root / path).read_bytes() for path in kept}, kept)
        # The reserved namespace is emptied, never removed: the next run reads
        # the ledger and the trust grant out of it.
        self.assertTrue((root / ".otto").is_dir())
        self.assertTrue((root / ".otto" / "commit.db").is_file())
        self.assertFalse((root / ".otto" / "packs").exists())
        self.assert_released(root, "one")

    def test_a_declined_pass_stays_visible_and_never_blocks_the_release(self):
        root = self.workspace(("one",))
        self.shard(root, "one", "skipped", "declined")

        status, out, err = self.invoke(root, "remove", "one", "--apply", "--json")

        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertNotIn("finalize:.otto/provenance/one/skipped.toml", payload["committed"])
        self.assertTrue((root / ".otto" / "provenance" / "one" / "skipped.toml").is_file())
        self.assert_released(root, "one")

    def test_a_pack_that_still_owes_semantic_adaptation_is_unwound_not_refused(self):
        """PK-4b-semantic retires the Stage A refusal: the pass is unwound, then released."""
        root = self.workspace(("one",))
        self.own(root, "one", "adapt-one", state="selected",
                 prior="The guide explains the contract.\n",
                 edited="The guide explains the contract, adapted.\n")
        guide = root / "docs" / "guide.md"

        preview, out, _ = self.invoke(root, "remove", "one")
        self.assertEqual(preview, 0, out)
        self.assertIn("unwind: write docs/guide.md", out)
        self.assertNotIn("PK-4b-semantic", out)
        status, out, err = self.invoke(root, "remove", "one", "--apply", "--json")

        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertIn("unwind:docs/guide.md", payload["committed"])
        # The prose comes back before the shard and the pack's bytes go.
        self.assertLess(payload["committed"].index("unwind:docs/guide.md"),
                        payload["committed"].index(
                            "finalize:.otto/provenance/one/adapt-one.toml"))
        text = guide.read_text(encoding="utf-8")
        self.assertIn("The guide explains the contract.\n", text)
        self.assertNotIn("adapted", text)
        self.assert_released(root, "one")
        self.assertFalse((root / ".otto" / "provenance" / "one").exists())

    def test_the_unwind_leaves_human_prose_and_a_sibling_packs_span_byte_identical(self):
        root = self.workspace(("one", "two"))
        self.own(root, "one", "adapt-one", prior="HUMAN ONE.\n", edited="PACK ONE.\n")
        self.own(root, "two", "adapt-two", prior="HUMAN TWO.\n", edited="PACK TWO.\n")
        guide = root / "docs" / "guide.md"
        adapted = guide.read_text(encoding="utf-8")

        status, out, err = self.invoke(root, "remove", "one", "--apply", "--json")

        self.assertEqual(status, 0, err)
        # Exactly pack one's own bytes moved: its span is reverted and nothing
        # else in the file differs — pack two's span is byte-identical.
        self.assertEqual(guide.read_text(encoding="utf-8"),
                         adapted.replace("PACK ONE.\n", "HUMAN ONE.\n"))
        self.assertIn("PACK TWO.\n", guide.read_text(encoding="utf-8"))
        self.assertTrue((root / ".otto" / "packs" / "two" / "pack.toml").is_file())
        self.assertTrue((root / ".otto" / "provenance" / "two" / "adapt-two.toml").is_file())

    def test_a_retirement_refuses_to_release_a_span_that_is_not_yet_unwound(self):
        """A span that matches neither its record nor its prior bytes is refused, never released."""
        root = self.workspace(("one",))
        self.own(root, "one", "adapt-one", prior="HUMAN.\n", edited="PACK.\n")
        guide = root / "docs" / "guide.md"
        guide.write_text(guide.read_text(encoding="utf-8").replace("PACK.\n", "TAMPERED.\n"),
                         encoding="utf-8")
        before = self.snapshot(root)

        preview, out, _ = self.invoke(root, "remove", "one")
        self.assertEqual(preview, 1)
        self.assertIn("not yet unwound", out)
        status, out, err = self.invoke(root, "remove", "one", "--apply")

        self.assertEqual(status, 1)
        self.assertIn("not yet unwound", err)
        self.assertIn("refusing to release", err)
        # Nothing is released, even partly: the whole transaction is refused.
        self.assertEqual(self.snapshot(root), before)
        self.assertEqual(self.journal(root), [])
        self.assertTrue((root / ".otto" / "packs" / "one" / "pack.toml").is_file())
        self.assertTrue((root / ".otto" / "provenance" / "one" / "adapt-one.toml").is_file())

    def test_a_retirement_refuses_when_an_owned_span_target_is_absent(self):
        root = self.workspace(("one",))
        self.own(root, "one", "adapt-one")
        (root / "docs" / "guide.md").unlink()
        before = self.snapshot(root)

        status, _, err = self.invoke(root, "remove", "one", "--apply")
        self.assertEqual(status, 1)
        self.assertIn("refusing to release", err)
        self.assertIn("not yet unwound", err)
        self.assertEqual(self.snapshot(root), before)

    def test_the_release_refusal_is_structured_and_named(self):
        """The refusal is a named ``PackRefused`` on the one channel, never a silent skip."""
        root = self.workspace(("one",))
        self.own(root, "one", "adapt-one", prior="HUMAN.\n", edited="PACK.\n")
        guide = root / "docs" / "guide.md"
        guide.write_text(guide.read_text(encoding="utf-8").replace("PACK.\n", "TAMPERED.\n"),
                         encoding="utf-8")
        workspace = load_workspace(root, validate_registrations=False)
        plan = plan_remove(root, workspace.config.packs, "one", vendor=".otto/packs/one")
        transaction = pack_cli.remove_transaction(root, plan, otto_config)

        self.assertEqual(len(transaction.refusals), 1)
        self.assertIn("not yet unwound", transaction.refusals[0])
        with self.assertRaises(PackRefused) as caught:
            pack_cli.run_pack_transaction(root, workspace, transaction,
                                          commit_boundary=otto_transitions)
        self.assertEqual(caught.exception.code, "semantic-unwind")
        self.assertIn("not yet unwound", caught.exception.detail)

    def test_the_unwind_lands_through_the_one_reviewed_transaction(self):
        root = self.workspace(("one", "two"), queue=[("one", "adapt-one"), ("two", "adapt-two")])
        self.own(root, "one", "adapt-one", prior="HUMAN.\n", edited="PACK.\n")

        status, out, _ = self.invoke(root, "remove", "one", "--json")

        self.assertEqual(status, 0)
        plan = json.loads(out)
        self.assertEqual(plan["transaction"]["phases"],
                         ["deselect", "regenerate", "unwind", "finalize"])
        status, out, err = self.invoke(root, "remove", "one", "--apply",
                                       "--expect", plan["preview"], "--json")
        self.assertEqual(status, 0, err)
        self.assertEqual(json.loads(out)["preview"], plan["preview"])
        self.assert_released(root, "one")

    def test_an_interrupted_unwind_resumes_without_reverting_twice(self):
        root = self.workspace(("one", "two"), queue=[("one", "adapt-one"), ("two", "adapt-two")])
        self.own(root, "one", "adapt-one", prior="HUMAN.\n", edited="PACK.\n")
        guide = root / "docs" / "guide.md"
        expected = guide.read_text(encoding="utf-8").replace("PACK.\n", "HUMAN.\n")
        steps = self.preview_steps(root, "one")
        unwind = steps.index("unwind:docs/guide.md")

        # Fail the step right after the revert lands: the prose is already back.
        status, out, _ = self.fail_step(root, unwind + 1)

        self.assertEqual(status, 1)
        self.assertEqual(json.loads(out)["committed"], steps[:unwind + 1])
        self.assertEqual(guide.read_text(encoding="utf-8"), expected)

        status, out, err = self.invoke(root, "remove", "one", "--apply", "--json")

        self.assertEqual(status, 0, err)
        # The revert is idempotent, so the resumed plan re-derives it as done
        # rather than restoring the prior bytes a second time.
        self.assertEqual(guide.read_text(encoding="utf-8"), expected)
        self.assert_released(root, "one", stranded=len(steps[:unwind + 1]) - 1)
        self.assertTrue((root / ".otto" / "packs" / "two" / "pack.toml").is_file())

    def test_a_stale_preview_is_refused_without_writing(self):
        root = self.workspace(("one",))
        _, out, _ = self.invoke(root, "remove", "one", "--json")
        token = json.loads(out)["preview"]
        (root / "otto.toml").write_text(
            (root / "otto.toml").read_text(encoding="utf-8") + "# reviewed elsewhere\n",
            encoding="utf-8")
        drifted = self.snapshot(root)

        status, out, err = self.invoke(root, "remove", "one", "--apply", "--expect", token)

        self.assertEqual(status, 1)
        self.assertIn("the workspace changed since that preview", err)
        self.assertEqual(self.snapshot(root), drifted)
        self.assertEqual(self.journal(root), [])

    def test_the_reviewed_token_applies_exactly_the_plan_it_names(self):
        root = self.workspace(("one",))
        _, out, _ = self.invoke(root, "remove", "one", "--json")
        token = json.loads(out)["preview"]

        status, out, err = self.invoke(root, "remove", "one", "--apply", "--expect", token,
                                       "--json")
        self.assertEqual(err, "")
        self.assertEqual(status, 0, err)
        self.assertEqual(json.loads(out)["preview"], token)
        self.assert_released(root, "one")

    def test_failure_after_each_write_or_delete_step_recovers(self):
        for index in range(len(self.preview_steps(self.workspace(("one", "two")), "one"))):
            with self.subTest(step=index):
                root = self.workspace(("one", "two"),
                                      queue=[("one", "adapt-one"), ("two", "adapt-two")])
                names = self.preview_steps(root, "one")

                status, out, err = self.fail_step(root, index)

                self.assertEqual(status, 1)
                payload = json.loads(out)
                self.assertEqual(payload["status"], "failed")
                self.assertIn("injected failure", payload["errors"][0])
                self.assertEqual(payload["committed"], names[:index])
                if index:
                    # What landed is the safe direction: the selection is gone
                    # and the bytes it named are still there to resume from.
                    self.assertNotIn('id = "one"', (root / "otto.toml").read_text("utf-8"))
                    self.assertTrue((root / ".otto" / "packs" / "one" / "pack.toml").is_file())
                else:
                    self.assertIn('id = "one"', (root / "otto.toml").read_text("utf-8"))

                status, out, err = self.invoke(root, "remove", "one", "--apply", "--json")

                self.assertEqual(status, 0, err)
                self.assertEqual(json.loads(out)["status"], "committed")
                # Every landed step but the selection write drops out of the
                # re-derived plan, so its key keeps only the failed attempt's
                # fence. ``two`` retiring afterwards through the same ledger is
                # the proof that such a record cannot block later work.
                landed = [name for name in names[:index] if not name.startswith("deselect:")]
                self.assert_released(root, "one", stranded=len(landed))
                self.assertTrue((root / ".otto" / "packs" / "two" / "pack.toml").is_file())
                self.assertEqual([item.pack for item in adaptations.read_queue(root).items],
                                 ["two"])

    def test_an_interrupted_two_pack_retirement_resumes_to_completion(self):
        root = self.workspace(("one", "two"), queue=[("one", "adapt-one"), ("two", "adapt-two")])
        steps = self.preview_steps(root, "one")

        status, out, _ = self.fail_step(root, len(steps) - 1)
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(out)["committed"], steps[:-1])

        status, out, err = self.invoke(root, "remove", "one", "--apply", "--json")

        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["committed"], [steps[-1]])
        # The interrupted attempt landed every step but the last; its selection
        # write and its regenerate step leave fences nothing later re-names, so
        # the ledger keeps those two records beside the resumed commit.
        self.assert_released(root, "one", stranded=len(steps) - 2)

        status, out, err = self.invoke(root, "remove", "two", "--apply", "--json")

        self.assertEqual(status, 0, err)
        # ``one``'s orphaned byte key is the only record this retirement leaves
        # behind: it names a file that no plan can name again, and it refused
        # nothing — ``two`` has just retired through the same ledger.
        self.assert_released(root, "two", stranded=1)
        self.assertEqual(adaptations.read_queue(root).items, ())
        self.assertFalse((root / ".otto" / "packs").exists())
        self.assertEqual((root / "otto.toml").read_text(encoding="utf-8"), BASE)

    def test_a_second_apply_of_the_same_transaction_writes_nothing(self):
        root = self.workspace(("one",))
        workspace = load_workspace(root, validate_registrations=False)
        plan = plan_remove(root, workspace.config.packs, "one", vendor=".otto/packs/one")
        transaction = pack_cli.remove_transaction(root, plan, otto_config)
        status, payload = pack_cli.run_pack_transaction(
            root, workspace, transaction, commit_boundary=otto_transitions)
        self.assertEqual((status, payload["status"]), (0, "committed"))
        after = self.snapshot(root)

        status, payload = pack_cli.run_pack_transaction(
            root, workspace, transaction, commit_boundary=otto_transitions)

        self.assertEqual((status, payload["status"]), (0, "no-op"))
        self.assertEqual(self.snapshot(root), after)
        self.assert_one_commit(root)
        self.assert_released(root, "one")

    def test_competing_writers_serialise_on_one_commit(self):
        root = self.workspace(("one", "two"))
        command = [sys.executable, "-B", "-m", "otto.cli", "--root", str(root),
                   "packs", "remove", "one", "--apply"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            runs = list(pool.map(
                lambda _: subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True),
                range(2)))

        self.assertIn(0, [run.returncode for run in runs])
        for run in runs:
            self.assertIn(run.returncode, (0, 1), run.stderr)
            if run.returncode == 0:
                self.assertTrue(run.stdout.strip(), run.stdout)
        self.assert_released(root, "one")
        self.assertTrue((root / ".otto" / "packs" / "two" / "pack.toml").is_file())
        self.assert_one_commit(root)

    def test_a_second_writer_waits_for_the_workspace_lock_before_it_reads_the_tree(self):
        root = self.workspace(("one",))
        holder = subprocess.Popen([sys.executable, "-B", "-c", LOCK_HOLDER, str(root)],
                                  cwd=str(ROOT), stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.wait)
        self.assertEqual(holder.stdout.readline().strip(), "held")

        started = time.monotonic()
        status, out, err = self.invoke(root, "remove", "one", "--apply", "--json")
        waited = time.monotonic() - started

        # The reading half of the transaction -- which steps the tree still
        # owes, and the revision they commit against -- waits for the writer
        # that already holds the workspace, so it can never fence a revision
        # above a commit still in flight and then hide it.
        self.assertEqual(status, 0, err)
        self.assertGreaterEqual(waited, 0.5,
                               "the tree was read while another writer held it")
        self.assert_released(root, "one")

    def test_a_removal_refuses_while_another_selection_requires_the_pack(self):
        root = self.workspace(("one",))
        (root / ".otto" / "packs" / "one" / "pack.toml").write_text(
            'version = 1\nid = "one"\nname = "one"\napplies_to = "*"\nbindings = []\n'
            '[requires]\npacks = []\n', encoding="utf-8")
        with (root / "otto.toml").open("a", encoding="utf-8") as handle:
            handle.write('[[packs]]\nid = "top"\norigin = "local"\n'
                         'path = ".otto/packs/top"\n')
        self.write_pack(root, "top")
        (root / ".otto" / "packs" / "top" / "pack.toml").write_text(
            'version = 1\nid = "top"\nname = "top"\napplies_to = "*"\nbindings = []\n'
            '[requires]\npacks = ["one>=1.0"]\n', encoding="utf-8")
        before = self.snapshot(root)

        status, out, err = self.invoke(root, "remove", "one", "--apply")

        self.assertEqual(status, 1)
        self.assertIn("top requires one", err)
        self.assertEqual(self.snapshot(root), before)


class UpdateTransactionTests(TransactionCase):
    """A pin move lands the recorded revision and the bytes it names together."""

    def remote(self, pack_id: str = "vend", files: dict | None = None):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        repo = Path(temporary.name)
        repo.mkdir(exist_ok=True)
        git = self.git(repo)
        git("init", "-q")
        (repo / "pack.toml").write_text(
            f'version = 1\nid = "{pack_id}"\nname = "v"\napplies_to = "*"\nbindings = []\n',
            encoding="utf-8")
        for name, body in (files or {}).items():
            (repo / name).write_text(body, encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "pack")
        return repo, git("rev-parse", "HEAD")

    def git(self, repo: Path):
        def run(*argv: str) -> str:
            return subprocess.run(
                ("git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *argv),
                check=True, capture_output=True, text=True).stdout.strip()
        return run

    def commit(self, repo: Path, files: dict) -> str:
        for name, body in files.items():
            (repo / name).write_text(body, encoding="utf-8")
        git = self.git(repo)
        git("add", "-A")
        git("commit", "-q", "-m", "move")
        return git("rev-parse", "HEAD")

    def vendored(self):
        repo, first = self.remote(files={"notes.md": "one\n"})
        empty = self.workspace(())
        status, _, err = self.invoke(empty, "add", "vend", "--origin", "git",
                                     "--repo", str(repo), "--commit", first)
        self.assertEqual(status, 0, err)
        return repo, first, empty

    def test_apply_lands_the_pin_and_the_bytes_as_one_commit(self):
        repo, first, root = self.vendored()
        moved = self.commit(repo, {"notes.md": "two\n", "extra.md": "new\n"})
        (root / "bindings" / "vend").mkdir(parents=True)
        (root / "bindings" / "vend" / "answer.json").write_text("{}\n", encoding="utf-8")

        status, out, err = self.invoke(root, "update", "vend", "--commit", moved,
                                       "--apply", "--json")

        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["operation"], "update")
        self.assertEqual(payload["status"], "committed")
        self.assertIn("repin:otto.toml", payload["committed"])
        self.assertIn("finalize:.otto/packs/vend/extra.md", payload["committed"])
        self.assertIn("finalize:.otto/packs/vend/notes.md", payload["committed"])
        entry = load_workspace(root, validate_registrations=False).config.packs[0]
        self.assertEqual(entry.commit, moved)
        self.assertEqual(entry.sha256, pack_digest(root / ".otto" / "packs" / "vend"))
        self.assertEqual(verify_selection(root, entry), ())
        self.assertEqual((root / ".otto" / "packs" / "vend" / "notes.md").read_text(), "two\n")
        self.assertTrue((root / "bindings" / "vend" / "answer.json").is_file())
        self.assert_one_commit(root)
        self.assertNotEqual(first, moved)

    def test_a_stale_update_preview_is_refused_without_writing(self):
        repo, _, root = self.vendored()
        moved = self.commit(repo, {"notes.md": "two\n"})
        _, out, _ = self.invoke(root, "update", "vend", "--commit", moved, "--json")
        token = json.loads(out)["preview"]
        (root / "otto.toml").write_text(
            (root / "otto.toml").read_text(encoding="utf-8") + "# reviewed elsewhere\n",
            encoding="utf-8")
        drifted = self.snapshot(root)

        status, out, err = self.invoke(root, "update", "vend", "--commit", moved,
                                       "--apply", "--expect", token)

        self.assertEqual(status, 1)
        self.assertIn("the workspace changed since that preview", err)
        self.assertEqual(self.snapshot(root), drifted)
        self.assertEqual(self.journal(root), [])

    def test_the_preview_names_the_steps_and_writes_nothing(self):
        repo, _, root = self.vendored()
        moved = self.commit(repo, {"extra.md": "new\n"})
        before = self.snapshot(root)

        status, out, err = self.invoke(root, "update", "vend", "--commit", moved, "--json")

        self.assertEqual(status, 0, err)
        plan = json.loads(out)
        self.assertEqual([step["path"] for step in plan["transaction"]["steps"]],
                         ["otto.toml", ".otto/packs/vend/extra.md"])
        self.assertEqual(plan["transaction"]["phases"], ["repin", "finalize"])
        self.assertEqual(self.snapshot(root), before)
        self.assertEqual(self.journal(root), [])

    def test_apply_needs_one_pack_and_its_commit(self):
        _, _, root = self.vendored()
        status, _, err = self.invoke(root, "update", "--apply")
        self.assertEqual(status, 1)
        self.assertIn("--apply needs one pack", err)
        status, _, err = self.invoke(root, "update", "vend", "--apply")
        self.assertEqual(status, 1)
        self.assertIn("pass the candidate --commit", err)

    def test_a_failure_on_the_first_step_recovers_the_same_move(self):
        """A move whose pin never landed is retried, not left half-written.

        The pin is the transaction's first step, so a failure there leaves the
        workspace exactly as it was: nothing written, nothing to unwind, and the
        re-run commits the whole move. (A failure *after* the pin lands is
        refused by ``plan_update`` before this transaction is even built, which
        is recorded as a gap in the card's report rather than asserted here.)
        """
        repo, first, root = self.vendored()
        moved = self.commit(repo, {"notes.md": "two\n", "extra.md": "new\n"})
        entry = load_workspace(root, validate_registrations=False).config.packs[0]

        def flaky(target, step):
            raise OSError("injected failure")

        with mock.patch("otto.pack_cli._apply_step", side_effect=flaky):
            status, out, _ = self.invoke(root, "update", "vend", "--commit", moved,
                                         "--apply", "--json")

        self.assertEqual(status, 1)
        payload = json.loads(out)
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["committed"], [])
        # Nothing landed but the ledger's record of the failed attempt: the pin
        # is the one the workspace started with and the tree still matches it.
        self.assertEqual(entry.commit, first)
        self.assertEqual(self.snapshot(root)[".otto/packs/vend/notes.md"], b"one\n")
        self.assertNotIn(".otto/packs/vend/extra.md", self.snapshot(root))
        self.assertEqual(verify_selection(root, entry), ())

        status, out, err = self.invoke(root, "update", "vend", "--commit", moved,
                                       "--apply", "--json")

        self.assertEqual(status, 0, err)
        self.assertEqual(json.loads(out)["status"], "committed")
        entry = load_workspace(root, validate_registrations=False).config.packs[0]
        self.assertEqual(entry.commit, moved)
        self.assertNotEqual(entry.commit, first)
        self.assertEqual(entry.sha256, pack_digest(root / ".otto" / "packs" / "vend"))
        self.assertEqual(verify_selection(root, entry), ())
        self.assertEqual((root / ".otto" / "packs" / "vend" / "notes.md").read_text(), "two\n")
        self.assertEqual((root / ".otto" / "packs" / "vend" / "extra.md").read_text(), "new\n")

    def test_a_local_pack_is_refused_a_commit_and_a_wheel_pin_is_never_moved(self):
        root = self.workspace(("one",))
        status, _, err = self.invoke(root, "update", "one", "--commit", "0" * 40, "--apply")
        self.assertEqual(status, 1)
        self.assertIn("only a git pack moves by --commit", err)
        self.assertIn("workspace", err)


class TransactionUnitTests(TransactionCase):
    """The plan itself: pure, ordered and bound to the bytes either side."""

    def test_a_plan_is_reproducible_and_its_token_binds_every_byte(self):
        root = self.workspace(("one",))
        _, first, _ = self.invoke(root, "remove", "one", "--json")
        _, second, _ = self.invoke(root, "remove", "one", "--json")
        self.assertEqual(json.loads(first)["preview"], json.loads(second)["preview"])

        (root / ".otto" / "packs" / "one" / "notes.md").write_text("changed\n", encoding="utf-8")
        _, drifted, _ = self.invoke(root, "remove", "one", "--json")

        self.assertNotEqual(json.loads(first)["preview"], json.loads(drifted)["preview"])
        self.assertEqual([step["phase"] for step in json.loads(drifted)["transaction"]["steps"]],
                         ["deselect", "finalize", "finalize"])

    def test_a_pack_that_is_neither_selected_nor_present_is_refused(self):
        root = self.workspace(("one",))
        status, _, err = self.invoke(root, "remove", "ghost", "--apply")
        self.assertEqual(status, 1)
        self.assertIn("no [[packs]] entry", err)
        self.assertEqual(self.journal(root), [])

    def test_an_orphaned_tree_is_planned_as_the_remainder_of_a_removal(self):
        from otto.pack_manifest import plan_remove
        root = self.workspace(("one",))
        text = (root / "otto.toml").read_text(encoding="utf-8")
        (root / "otto.toml").write_text(
            text.replace('[[packs]]\nid = "one"\norigin = "local"\n'
                         'path = ".otto/packs/one"\nselect = ["software"]\n', ""),
            encoding="utf-8")
        selections = load_workspace(root, validate_registrations=False).config.packs

        plan = plan_remove(root, selections, "one", vendor=".otto/packs/one")

        self.assertTrue(plan["resume"])
        self.assertEqual(plan["selected"], [])
        self.assertIn(".otto/packs/one/pack.toml", plan["would_delete"])
        status, out, err = self.invoke(root, "remove", "one", "--apply", "--json")
        self.assertEqual(status, 0, err)
        self.assertNotIn("deselect:otto.toml", json.loads(out)["committed"])
        self.assert_released(root, "one")


if __name__ == "__main__":
    unittest.main()
