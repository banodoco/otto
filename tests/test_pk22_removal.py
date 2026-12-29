"""PK-22: a removal keeps human edits, other owners' bytes and the workspace's records.

The one reproduction this row names — "remove a human-edited insertion whose
prior text was empty" — is the first test below. The unwind helper used to keep
the edited text *and* release the ownership record: a prefix match against the
prior bytes read as "already unwound", so the pack's bytes and its provenance
shard went while prose the workspace authored stayed inside a span nobody owned
any more. Both shapes of that prefix test are proved here, plus the control that
says the refusal is not over-broad, plus the bytes a removal must never touch: a
local pack's workspace-authored source, the workspace's answers under
``bindings/<pack>/``, open findings in the task table, a sibling pack's span,
and a foreign skill link.

The transaction itself is ``otto.pack_cli``'s (``PK-4b-core`` and
``PK-4b-semantic``); this file fixes only the ownership boundary a removal may
not cross. Its harness is ``tests/test_pack_transaction.py``'s, imported rather
than copied so the two cannot drift.
"""

import json
from pathlib import Path
import shutil
import tempfile
import unittest

try:  # ``unittest discover -s tests`` puts ``tests`` itself on the path.
    from test_pack_transaction import TransactionCase
except ImportError:  # ``python3 -m unittest tests.test_pk22_removal``
    from tests.test_pack_transaction import TransactionCase

from otto import adaptations


class RemovalOwnershipTests(TransactionCase):
    """A removal reverts only what its record proves, and releases only that."""

    def edit_inside_span(self, was: str, now: str, *, target: str = "docs/guide.md") -> None:
        """Rewrite bytes inside an owned span, the way a human editing the file would."""
        path = self.root / target
        text = path.read_text(encoding="utf-8")
        self.assertIn(was, text)
        path.write_text(text.replace(was, now), encoding="utf-8")

    def given(self, packs=("one",), *, queue=()) -> Path:
        """A workspace whose pack bytes, answers and records are the removal's subject."""
        self.root = self.workspace(tuple(packs), queue=queue)
        return self.root

    def assert_nothing_released(self, pack_id: str, before: dict) -> None:
        """The refusal is total: no write, no release, no fence left behind."""
        self.assertEqual(self.snapshot(self.root), before)
        self.assertEqual(self.journal(self.root), [])
        self.assertTrue((self.root / ".otto" / "packs" / pack_id / "pack.toml").is_file())
        self.assertTrue((self.root / ".otto" / "provenance" / pack_id
                         / "adapt-one.toml").is_file())

    def test_an_edited_insertion_with_empty_prior_text_flags_the_conflict(self):
        """An insertion (empty ``before``) a human edited is refused, never released."""
        root = self.given(queue=[("one", "adapt-one")])
        self.own(root, "one", "adapt-one", prior="", edited="Inserted by the pack.\n")
        self.edit_inside_span("Inserted by the pack.\n",
                              "Inserted by the pack, then edited by a human.\n")
        before = self.snapshot(root)

        preview, out, _ = self.invoke(root, "remove", "one")
        self.assertEqual(preview, 1)
        self.assertIn("prior text is empty", out)

        status, _, err = self.invoke(root, "remove", "one", "--apply")

        self.assertEqual(status, 1)
        self.assertIn("prior text is empty", err)
        self.assertIn("refusing to release", err)
        self.assert_nothing_released("one", before)
        self.assertIn("then edited by a human",
                      (root / "docs" / "guide.md").read_text(encoding="utf-8"))

    def test_a_partial_prefix_match_flags_the_conflict(self):
        """Bytes that merely *begin* with the prior text are partly unwound, not proved unwound."""
        root = self.given()
        self.own(root, "one", "adapt-one", prior="Prior prose.\n", edited="Adapted prose.\n")
        self.edit_inside_span("Adapted prose.\n",
                              "Prior prose.\nA human added this after the revert.\n")
        before = self.snapshot(root)

        status, _, err = self.invoke(root, "remove", "one", "--apply")

        self.assertEqual(status, 1)
        self.assertIn("partly unwound", err)
        self.assert_nothing_released("one", before)

    def test_a_span_already_holding_its_prior_bytes_is_still_unwound(self):
        """The control: an exactly reverted span is idempotent, so the refusal is not too broad."""
        root = self.given(("one", "two"))
        self.own(root, "one", "adapt-one", prior="Prior prose.\n", edited="Adapted prose.\n")
        self.edit_inside_span("Adapted prose.\n", "Prior prose.\n")
        guide = root / "docs" / "guide.md"
        expected = guide.read_text(encoding="utf-8")

        status, _, err = self.invoke(root, "remove", "one", "--apply")

        self.assertEqual(status, 0, err)
        self.assertEqual(guide.read_text(encoding="utf-8"), expected)
        self.assert_released(root, "one")
        self.assertTrue((root / ".otto" / "packs" / "two" / "pack.toml").is_file())

    def test_both_removal_orders_keep_the_survivor_intact(self):
        """Removing two packs in either order reverts exactly the pack being removed."""
        for first, second in (("one", "two"), ("two", "one")):
            with self.subTest(order=(first, second)):
                root = self.given(("one", "two"))
                self.own(root, "one", "adapt-one", prior="HUMAN ONE.\n", edited="PACK ONE.\n")
                self.own(root, "two", "adapt-two", prior="HUMAN TWO.\n", edited="PACK TWO.\n")
                self.bindings(root, "one")
                self.bindings(root, "two")
                guide = root / "docs" / "guide.md"
                adapted = guide.read_text(encoding="utf-8")
                survivor = "TWO" if first == "one" else "ONE"

                status, _, err = self.invoke(root, "remove", first, "--apply")

                self.assertEqual(status, 0, err)
                self.assertIn(f"PACK {survivor}.\n", guide.read_text(encoding="utf-8"))

                status, _, err = self.invoke(root, "remove", second, "--apply")

                self.assertEqual(status, 0, err)
                # Both bodies are back to their prior bytes. The ownership markers
                # are the markdown grammar, so they stay where the record put them.
                self.assertEqual(guide.read_text(encoding="utf-8"),
                                 adapted.replace("PACK ONE.\n", "HUMAN ONE.\n")
                                        .replace("PACK TWO.\n", "HUMAN TWO.\n"))
                # A removal reverts its own spans only: both packs' answers stay.
                self.assertTrue((root / "bindings" / "one" / "answer.json").is_file())
                self.assertTrue((root / "bindings" / "two" / "answer.json").is_file())

    def test_an_interrupted_removal_retries_without_losing_a_sibling_span(self):
        """A retry after an interruption neither reverts twice nor touches another pack."""
        root = self.given(("one", "two"),
                          queue=[("one", "adapt-one"), ("two", "adapt-two")])
        self.own(root, "one", "adapt-one", prior="HUMAN ONE.\n", edited="PACK ONE.\n")
        self.own(root, "two", "adapt-two", prior="HUMAN TWO.\n", edited="PACK TWO.\n")
        self.bindings(root, "one")
        guide = root / "docs" / "guide.md"
        adapted = guide.read_text(encoding="utf-8")
        unwind = self.preview_steps(root, "one").index("unwind:docs/guide.md")

        # Fail the step right after the revert landed, then retry from the tree.
        status, _, _ = self.fail_step(root, unwind + 1)
        self.assertEqual(status, 1)

        status, _, err = self.invoke(root, "remove", "one", "--apply")

        self.assertEqual(status, 0, err)
        self.assertEqual(guide.read_text(encoding="utf-8"),
                         adapted.replace("PACK ONE.\n", "HUMAN ONE.\n"))
        self.assertIn("PACK TWO.\n", guide.read_text(encoding="utf-8"))
        self.assertTrue((root / "bindings" / "one" / "answer.json").is_file())
        self.assertTrue((root / ".otto" / "provenance" / "two" / "adapt-two.toml").is_file())

    def test_a_local_pack_keeps_its_workspace_authored_source(self):
        """A local pack linked to the workspace's own source is deselected, never unlinked."""
        root = self.given(("mine",))
        vendor = root / ".otto" / "packs" / "mine"
        source = root / "packs" / "mine"
        source.parent.mkdir(parents=True, exist_ok=True)
        vendor.rename(source)
        vendor.symlink_to(source, target_is_directory=True)

        status, _, err = self.invoke(root, "remove", "mine", "--apply")

        self.assertEqual(status, 0, err)
        self.assertNotIn('id = "mine"', (root / "otto.toml").read_text(encoding="utf-8"))
        self.assertEqual((source / "notes.md").read_text(encoding="utf-8"), "# mine\n")
        self.assertTrue(vendor.is_symlink())

    def test_a_removal_touches_no_finding_no_answer_and_no_foreign_skill_link(self):
        """The blast radius is the pack's own bytes: records it does not own survive verbatim."""
        root = self.given(("one", "two"))
        self.own(root, "one", "adapt-one", prior="HUMAN ONE.\n", edited="PACK ONE.\n")
        self.bindings(root, "one")
        cards = root / "tasks.md"
        cards.write_text(
            "# Tasks\n\n| Task / outcome | Route | Depends on | Scope | Focused proof "
            "| Progress |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| DP-1 Fix the reported duplication | N | - | `packs/one` reader | a rescan shows "
            "it gone | [ ] |\n",
            encoding="utf-8")
        other = Path(tempfile.mkdtemp(prefix="otto-pk22-foreign-"))
        self.addCleanup(shutil.rmtree, other, ignore_errors=True)
        skills = root / "agent" / "skills"
        skills.mkdir(parents=True)
        link = skills / "foreign-skill"
        link.symlink_to(other, target_is_directory=True)
        answer = (root / "bindings" / "one" / "answer.json").read_text(encoding="utf-8")

        _, out, _ = self.invoke(root, "remove", "one", "--json")
        planned = {step["path"] for step in json.loads(out)["transaction"]["steps"]}

        status, _, err = self.invoke(root, "remove", "one", "--apply")

        self.assertEqual(status, 0, err)
        # The plan touches the pack's own selection, records and bytes, plus the
        # one target it unwinds — never a finding, an answer or a skill link.
        self.assertFalse([path for path in planned
                          if path.startswith(("tasks.md", "bindings/", "agent/"))],
                         f"removal reached outside its own bytes: {sorted(planned)}")
        self.assertEqual(link.readlink(), other)
        self.assertTrue(other.is_dir())
        self.assertEqual((root / "bindings" / "one" / "answer.json").read_text(
            encoding="utf-8"), answer)
        self.assertIn("DP-1 Fix the reported duplication", cards.read_text(encoding="utf-8"))

    def test_the_unwind_refusal_is_named_for_both_prefix_shapes(self):
        """``_unproven_reason`` names the shape, so a refusal is diagnosable from the log."""
        def owned(prior: str, edited: str, body: str):
            key = adaptations.OwnershipKey("one", "adapt-one", "main", "1", "0")
            text = f"<!-- otto:span {key} -->\n{body}<!-- otto:end {key} -->\n"
            located = next(span for span in adaptations.adapter_for("markdown").spans(text)
                           if span.key == str(key))
            return text, adaptations.OwnedSpan(key, "docs/guide.md", located.start,
                                               located.end, prior, edited, "markdown")

        text, insertion = owned("", "Inserted by the pack.\n", "Edited by a human.\n")
        with self.assertRaises(adaptations.AdaptationRefused) as empty:
            adaptations.unwind_text(text, [insertion])
        self.assertIn("prior text is empty", str(empty.exception))

        text, appended = owned("Prior prose.\n", "Adapted prose.\n",
                               "Prior prose.\nEdited by a human.\n")
        with self.assertRaises(adaptations.AdaptationRefused) as partial:
            adaptations.unwind_text(text, [appended])
        self.assertIn("partly unwound", str(partial.exception))

        # The control: the recorded edit reverts, and a second run is a no-op.
        text, unchanged = owned("Prior prose.\n", "Adapted prose.\n", "Adapted prose.\n")
        once = adaptations.unwind_text(text, [unchanged])
        self.assertIn("Prior prose.\n", once)
        self.assertEqual(adaptations.unwind_text(once, [unchanged]), once)


if __name__ == "__main__":
    unittest.main()
