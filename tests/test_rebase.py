"""PK-2 rebaseline: the latent pack prerequisites proved against the merged tree.

The PK-2 row (``dev/projects/interoperable-packs/tasks.md``) asks for a
rebaseline rather than a re-implementation, so each case here is the focused
proof of one disposition and names the merged change that carries it:

* **duplicate ``relation_kinds`` refusal** — pruned; ``otto/relationships.py``
  (OT-8) already refuses it, reached from ``otto check``;
* **anchor-keyed heading digests** — pruned; ``otto/markdown.py`` and
  ``otto/cli.py`` (#893) already key the upgrade diff by anchor;
* **the structural TOML editor for ``[[packs]]``** — pruned; ``#893`` supplies
  it and this file rebaselines it onto PK-4a's (#908) closed ``[[packs]]``
  vocabulary, which replaced the pre-#908 ``ref``/``version`` spelling.
"""
from pathlib import Path
import tempfile
import unittest

from otto import cli
from otto.config import (load_workspace, pack_vendor_path, parse_declaration,
                         set_declaration_value)
from otto.ids import LocatedError
from otto.relationships import RelationshipError, RelationshipSchema


MINIMAL = '''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"
'''
RECORDS = '''
[paths]
items = "items"

[ids.project]
policy = "slug"
source = "parent"

[[record_kinds]]
name = "project"
root = "items"
files = ["*/plan.md"]
reader = "headers"
pack = true
'''
RELATION = '''
[[relation_kinds]]
name = "serves"
sources = ["project"]
targets = ["project"]
roles = ["primary"]

[relation_kinds.by_role.primary]
per_source = "any"
'''
#: PK-4a's closed selection vocabulary: one ``wheel`` pack and one ``git`` pack.
SELECTION = '''
[[packs]]
id = "delivery"
origin = "wheel"
select = ["delivery"]

[[packs]]
id = "desloppify"
origin = "git"
repo = "peteromallet/desloppify"
commit = "''' + "c" * 40 + '''"
vendor = ".otto/packs/desloppify"
sha256 = "''' + "d" * 64 + '''"
'''


class RebaseFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / "items").mkdir()
        self.config = self.root / "otto.toml"

    def load(self, text):
        self.config.write_text(text, encoding="utf-8")
        return load_workspace(self.root)

    def line_of(self, text, needle, *, occurrence=1):
        lines = [n for n, line in enumerate(text.splitlines(), 1) if needle in line]
        return lines[occurrence - 1]


class DuplicateRelationKindTests(RebaseFixture):
    """Pruned: OT-8 refuses a duplicate relation kind, so PK-2 adds no config rule."""

    def test_a_duplicate_relation_is_refused_at_its_own_line(self):
        text = MINIMAL + RECORDS + RELATION + RELATION
        workspace = self.load(text)
        with self.assertRaises(RelationshipError) as raised:
            RelationshipSchema.from_workspace(workspace)
        error = raised.exception
        self.assertEqual(error.message, "duplicate relation kind 'serves'")
        # The second declaration is the offending one, addressed by its line.
        self.assertEqual(error.source.path, "otto.toml")
        self.assertEqual(error.source.line, self.line_of(text, 'name = "serves"', occurrence=2))

    def test_a_workspace_without_a_duplicate_still_binds(self):
        schema = RelationshipSchema.from_workspace(self.load(MINIMAL + RECORDS + RELATION))
        self.assertEqual(sorted(schema.relation_kinds), ["serves"])


class IdenticalHeadingDiffTests(RebaseFixture):
    """Pruned: #893 keys the upgrade heading diff by anchor, not by title."""

    def test_a_second_identical_h2_diff_is_shown_distinctly(self):
        before = "## Alpha\n\none\n\n## Alpha\n\ntwo\n\n## Beta\n\nkeep\n"
        after = "## Alpha\n\nONE\n\n## Alpha\n\nTWO\n\n## Beta\n\nkeep\n"
        changes = cli._heading_changes(before, after)
        self.assertEqual([change["anchor"] for change in changes], ["alpha", "alpha-1"])
        self.assertEqual([change["heading"] for change in changes], ["Alpha", "Alpha"])
        # Each identically titled section keeps its own authenticated digest, so
        # an edit to the second is never reported against the first.
        self.assertEqual(len({change["before_sha256"] for change in changes}), 2)
        self.assertEqual(len({change["after_sha256"] for change in changes}), 2)
        self.assertTrue(all(change["status"] == "changed" for change in changes))


class PacksRoundTripTests(RebaseFixture):
    """Pruned: #893's structural editor, rebaselined onto PK-4a's live vocabulary."""

    def test_packs_survive_a_round_trip_edit_byte_for_byte(self):
        text = MINIMAL + RECORDS + SELECTION
        data, source = parse_declaration(text)
        self.assertEqual([entry["id"] for entry in data["packs"]], ["delivery", "desloppify"])
        edited = set_declaration_value(text, source, ("packs", 1, "commit"),
                                       "e" * 40, current="c" * 40)
        edited = set_declaration_value(edited, source, ("packs", 1, "sha256"),
                                       "f" * 64, current="d" * 64)
        reparsed, _ = parse_declaration(edited)
        # The pin moves and the selection survives; every other byte is untouched.
        self.assertEqual(reparsed["packs"][1]["commit"], "e" * 40)
        self.assertEqual(reparsed["packs"][1]["sha256"], "f" * 64)
        self.assertEqual(reparsed["packs"][0],
                         {"id": "delivery", "origin": "wheel", "select": ["delivery"]})
        self.assertEqual(edited.replace("e" * 40, "c" * 40).replace("f" * 64, "d" * 64), text)

    def test_an_edited_selection_still_loads_as_a_workspace(self):
        text = MINIMAL + RECORDS + SELECTION
        _, source = parse_declaration(text)
        edited = set_declaration_value(text, source, ("packs", 1, "repo"),
                                       "example/desloppify", current="peteromallet/desloppify")
        workspace = self.load(edited)
        self.assertEqual([entry.id for entry in workspace.config.packs], ["delivery", "desloppify"])
        self.assertEqual(workspace.config.packs[0].origin, "wheel")
        self.assertEqual(workspace.config.packs[1].repo, "example/desloppify")
        self.assertEqual(workspace.config.packs[1].vendor, pack_vendor_path("desloppify"))

    def test_the_pre_pk4a_selection_spelling_is_refused(self):
        # `ref` was the pre-#908 spelling and is now a floating ref; rebaselining
        # means proving the live schema, not the one it replaced.
        text = (MINIMAL + RECORDS
                + '\n[[packs]]\nid = "delivery"\norigin = "wheel"\nref = "wheel"\n')
        self.config.write_text(text, encoding="utf-8")
        with self.assertRaises(LocatedError) as raised:
            load_workspace(self.root)
        self.assertEqual(
            str(raised.exception),
            f"otto.toml:{self.line_of(text, 'ref =')}: "
            "floating ref 'ref' refused: pin an exact commit")


if __name__ == "__main__":
    unittest.main()
