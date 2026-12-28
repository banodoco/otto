"""LS-1: the neutral typed decision row, its migration and its refusal.

One grammar reads a decision row under ``## Owner decisions`` for every
organisation type. A row may bind its actor, the card, phase or scope it holds
(``blocks``) and its ``status`` in one leading directive::

    - [ ] [actor: <role>, blocks: <target>, status: <status>] <the decision>

The actor is a role of the declared role vocabulary (``otto.permissions``),
resolved through the existing known-actor helper, so Core names no role. A row
with no directive is the migration: it keeps reading exactly as before. A
typed row whose actor binding is missing or unknown is refused, located at its
own file and line and naming the binding.
"""
from pathlib import Path
import shutil
import tempfile
import unittest

from otto.config import load_workspace
from otto.templates import project_template_files
from otto.views import _open_decisions, _render_now, block_regions, render_now_lifecycle

REPO = Path(__file__).resolve().parents[1]
# A real non-software organisation shape: the adapter-backed marketing
# vocabulary, whose kinds are piece/series/channel/campaign/project.
MARKETING = REPO / "tests/fixtures/marketing"
DEVELOPMENT = REPO / "dev"
# The dev workspace's own copy of the shared project starter.
DEV_STARTER = DEVELOPMENT / "projects/templates/project"
PACKAGED_STARTER = REPO / "templates/project"

PROJECT = "typed-note"
INPUTS = f"projects/{PROJECT}/inputs.md"
PLAN = f"projects/{PROJECT}/plan.md"
TASKS = f"projects/{PROJECT}/tasks.md"

README = (
    "# Witness\n\n"
    "<!-- block:now:start -->\nOld now\n<!-- block:now:end -->\n\n"
    "<!-- block:now-lifecycle:start -->\nOld lifecycle now\n"
    "<!-- block:now-lifecycle:end -->\n"
)
PLAN_TEXT = "# Typed note\n\n**Project:** Typed note\n\n**Status:** active\n"
TASKS_TEXT = "# Tasks — Typed note\n"
TYPED_ROW = ("- [ ] [actor: owner, blocks: campaign:spring, status: open]"
             " Approve the spring campaign budget.")
LEGACY_ROW = "- [ ] Choose the launch date."
# A legacy row that begins with a Markdown link is prose, never a directive.
LINK_ROW = "- [ ] [Plan](plan.md) stays in sync with the decisions."


def decision_body(*rows: str) -> str:
    return "## Owner decisions\n\n" + "\n".join(rows) + "\n"


def inputs_text(*rows: str) -> str:
    return (f"# Inputs — Typed note\n\n[Plan](plan.md) · [Tasks](tasks.md)\n\n"
            + decision_body(*rows))


def block(text: str, name: str) -> str:
    _, start, end, _ = block_regions(text, "README.md")[("block", name)]
    return text[start:end]


class NonSoftwareOrganisationTests(unittest.TestCase):
    """A typed row renders on a real non-software organisation shape."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "marketing"
        shutil.copytree(MARKETING, self.root)
        (self.root / "README.md").write_text(README, encoding="utf-8")

    def write_pack(self, *rows: str):
        pack = self.root / "projects" / PROJECT
        pack.mkdir(parents=True, exist_ok=True)
        (pack / "plan.md").write_text(PLAN_TEXT, encoding="utf-8")
        (pack / "inputs.md").write_text(inputs_text(*rows), encoding="utf-8")
        (pack / "tasks.md").write_text(TASKS_TEXT, encoding="utf-8")
        return load_workspace(self.root)

    def test_typed_row_renders_both_generated_decision_views(self):
        workspace = self.write_pack(TYPED_ROW, LEGACY_ROW)
        link = f"[Typed note]({INPUTS}#owner-decisions)"
        typed = (f"- {link}: Approve the spring campaign budget. —"
                 " actor owner, blocks campaign:spring, status open")
        legacy = f"- {link}: Choose the launch date."
        for name, render in (("now", _render_now),
                             ("now-lifecycle", render_now_lifecycle)):
            with self.subTest(view=name):
                body = block(render(workspace, workspace.root), name)
                self.assertIn("### Open decisions", body)
                self.assertIn(typed, body)
                self.assertIn(legacy, body)

    def test_legacy_rows_render_exactly_as_before(self):
        workspace = self.write_pack(LEGACY_ROW, LINK_ROW)
        body = block(_render_now(workspace, workspace.root), "now")
        link = f"[Typed note]({INPUTS}#owner-decisions)"
        self.assertIn(f"- {link}: Choose the launch date.", body)
        # The link's punctuation is escaped by the reader, as it always was:
        # no directive is inferred from a row that merely starts with ``[``.
        self.assertIn("&#91;Plan&#93;&#40;plan.md&#41; stays in sync", body)
        self.assertNotIn("actor", body)
        rows = _open_decisions(inputs_text(LEGACY_ROW, LINK_ROW))
        self.assertEqual([row.typed for row in rows], [False, False])


class RepeatedTargetTests(unittest.TestCase):
    """``blocks`` names one thing or several, and never silently loses the type."""

    def test_a_repeated_target_reads_as_one_blocks_binding(self):
        # The starter writes the target as ``<card, phase or scope>``, so an
        # author who lists two of them must not get an untyped, wider row.
        row = ("- [ ] [actor: owner, blocks: task:alpha/A-2, task:alpha/A-3, "
               "status: open] Approve both cards.")
        decisions = _open_decisions(decision_body(row))
        self.assertEqual(len(decisions), 1)
        self.assertTrue(decisions[0].typed)
        self.assertEqual(decisions[0].blocks, "task:alpha/A-2, task:alpha/A-3")
        self.assertEqual(decisions[0].status, "open")

    def test_a_directive_that_degrades_into_prose_is_refused_at_its_line(self):
        row = ("- [ ] [actor: owner, blocks: task:alpha/A-2, status: open, "
               "see the plan] Approve.")
        with self.assertRaises(ValueError) as caught:
            _open_decisions(decision_body(row))
        self.assertIn("line 3", str(caught.exception))
        self.assertIn("neither a binding nor a", str(caught.exception))

    def test_prose_that_merely_starts_with_a_bracket_stays_untyped(self):
        # No binding key is ever read, so nothing is refused and nothing is
        # inferred: the migration is unchanged.
        rows = _open_decisions(decision_body(LINK_ROW, LEGACY_ROW))
        self.assertEqual([row.typed for row in rows], [False, False])


class MigrationTests(unittest.TestCase):
    """Every pre-existing ``## Owner decisions`` row keeps reading until typed."""

    def test_every_authored_row_still_reads_unchanged(self):
        packs = sorted(path for path in (DEVELOPMENT / "projects").rglob("inputs.md")
                       if "## Owner decisions" in path.read_text(encoding="utf-8"))
        # The migration baseline: the project packs carrying the section at the
        # base commit. The plan measured 47; the tree carries more by now.
        self.assertGreaterEqual(len(packs), 47, [p.as_posix() for p in packs])
        for path in packs:
            with self.subTest(pack=path.relative_to(REPO).as_posix()):
                text = path.read_text(encoding="utf-8")
                for row in _open_decisions(text):
                    # A row with no directive is the migration baseline: it
                    # keeps reading exactly as it always has -- untyped, with
                    # its authored ``- [ ] `` text. A row that has adopted the
                    # typed grammar (``LS-1``) is the migration's destination,
                    # so the reader strips its directive and preserves the
                    # decision text; a pack migrates one row at a time and
                    # adopting the grammar is not a regression in a legacy row.
                    if row.typed:
                        self.assertIn(row.text, text)
                    else:
                        self.assertIn(f"[ ] {row.text}", text)


class StarterTests(unittest.TestCase):
    """Both effective starters carry the grammar, locally replaced or packaged."""

    CONFIG = '''version = 1
[workspace]
name = "example"
skill_namespace = "example-"
[paths]
items = "items"
pack_templates = "projects/templates/project"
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

    def local_workspace(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve() / "workspace"
        (root / "otto.toml").parent.mkdir(parents=True)
        (root / "otto.toml").write_text(self.CONFIG, encoding="utf-8")
        (root / "items").mkdir(parents=True)
        # The local replacement is the dev workspace's own authored copy.
        shutil.copytree(DEV_STARTER, root / "projects/templates/project")
        return root

    @staticmethod
    def section(text: str, heading: str, following: str) -> str:
        return text.partition(heading)[2].partition(following)[0]

    def test_local_replacement_is_the_effective_authoring_path(self):
        root = self.local_workspace()
        created = project_template_files(load_workspace(root), "standard",
                                        title="sample")["inputs.md"].decode("utf-8")
        # The bytes read are the dev workspace's replacement, not the packaged
        # starter: its authored section is the one the new project receives.
        authored = self.section(DEV_STARTER.joinpath("inputs.md").read_text(encoding="utf-8"),
                                "## Owner decisions", "## Source identities")
        self.assertIn("## Owner decisions" + authored, created)
        self.assertIn("workspace common pack: projects/templates/project/inputs.md", created)

    def test_local_replacement_overrides_the_packaged_starter(self):
        root = self.local_workspace()
        copy = root / "projects/templates/project/inputs.md"
        copy.write_text(copy.read_text(encoding="utf-8")
                        + "\nLocal replacement marker: LOCAL-ONLY.\n", encoding="utf-8")
        created = project_template_files(load_workspace(root), "standard",
                                        title="sample")["inputs.md"].decode("utf-8")
        self.assertIn("Local replacement marker: LOCAL-ONLY.", created)
        self.assertNotIn("Local replacement marker: LOCAL-ONLY.",
                         PACKAGED_STARTER.joinpath("inputs.md").read_text(encoding="utf-8"))

    def test_both_starters_document_the_typed_grammar_and_the_migration(self):
        for path in (PACKAGED_STARTER / "inputs.md", DEV_STARTER / "inputs.md"):
            with self.subTest(starter=path.relative_to(REPO).as_posix()):
                text = path.read_text(encoding="utf-8")
                self.assertIn("[actor: <role>, blocks: <card, phase or scope>, "
                              "status: <status>]", text)
                self.assertIn("no directive keeps reading exactly as before", text)
                # The section's own example is never read as a decision: the
                # unmodified starter pack still carries none.
                self.assertEqual(_open_decisions(text), [])
                body = text.partition("## Owner decisions")[2] \
                           .partition("## Source identities")[0]
                for line in body.splitlines():
                    self.assertFalse(line.lstrip()[:4] in ("- [ ]", "* [ ]"), line)


class RefusalTests(unittest.TestCase):
    """A typed row whose actor binding is missing or unknown is refused, named."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "marketing"
        shutil.copytree(MARKETING, self.root)
        (self.root / "README.md").write_text(README, encoding="utf-8")

    def write_pack(self, row: str):
        pack = self.root / "projects" / PROJECT
        pack.mkdir(parents=True, exist_ok=True)
        (pack / "plan.md").write_text(PLAN_TEXT, encoding="utf-8")
        (pack / "tasks.md").write_text(TASKS_TEXT, encoding="utf-8")
        (pack / "inputs.md").write_text(inputs_text(row), encoding="utf-8")
        text = inputs_text(row)
        return load_workspace(self.root), text.splitlines().index(row) + 1

    def test_missing_actor_binding_is_refused_and_named(self):
        workspace, line = self.write_pack(
            "- [ ] [blocks: campaign:spring, status: open] Approve the budget.")
        with self.assertRaises(ValueError) as caught:
            _open_decisions(inputs_text("- [ ] [blocks: x, status: open] Approve."))
        self.assertIn(f"line {line}", str(caught.exception))
        self.assertIn("'actor'", str(caught.exception))
        for render in (_render_now, render_now_lifecycle):
            with self.subTest(view=render.__name__):
                with self.assertRaises(ValueError) as caught:
                    render(workspace, workspace.root)
                self.assertIn(f"{INPUTS}: line {line}", str(caught.exception))
                self.assertIn("'actor'", str(caught.exception))

    def test_unknown_and_empty_actor_bindings_are_refused_and_named(self):
        cases = (("wizard", "- [ ] [actor: wizard, blocks: campaign:spring, status: open]"
                            " Approve the budget."),
                 ("", "- [ ] [actor: , blocks: campaign:spring, status: open]"
                      " Approve the budget."))
        for actor, row in cases:
            with self.subTest(actor=actor):
                workspace, line = self.write_pack(row)
                with self.assertRaises(ValueError) as caught:
                    _render_now(workspace, workspace.root)
                self.assertIn(f"{INPUTS}: line {line}", str(caught.exception))
                message = str(caught.exception)
                self.assertIn("actor", message)
                self.assertIn(repr(actor) if actor else "no actor binding", message)
                if actor:
                    self.assertIn("role vocabulary", message)

    def test_a_missing_blocks_or_status_binding_is_refused_and_named(self):
        for key, row in (("blocks", "- [ ] [actor: owner, status: open] Approve the budget."),
                         ("status", "- [ ] [actor: owner, blocks: campaign:spring] Approve.")):
            with self.subTest(key=key):
                workspace, line = self.write_pack(row)
                with self.assertRaises(ValueError) as caught:
                    render_now_lifecycle(workspace, workspace.root)
                self.assertIn(f"{INPUTS}: line {line}", str(caught.exception))
                self.assertIn(repr(key), str(caught.exception))


if __name__ == "__main__":
    unittest.main()
