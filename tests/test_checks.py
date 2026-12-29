"""Contract and legacy-rule coverage for the check command."""
import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from otto import checks
# The engine reads guidance documents through a declared seam that the guidance
# pack fills when its readers are imported (§2: the engine never imports packs),
# so a caller that drives ``checks``/``views`` directly composes it first.
from otto.packs.guidance import workstreams as _guidance_readers  # noqa: F401


def invoke(args, **kwargs):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = checks.main(args, **kwargs)
    return code, output.getvalue()


class ContractTests(unittest.TestCase):
    def test_check_selection_messages_and_context(self):
        calls = []
        def run(name, messages):
            def check(context):
                calls.append((name, context))
                return messages
            return check
        entries = [checks.Check("a", "always", "First check", run("a", ["old message", "second"])),
                   checks.Check("b", "pr", "PR check", run("b", ["PR message"])),
                   checks.Check("c", "always", "Last check", run("c", []))]
        root = Path("/fixture")
        code, output = invoke(["check"], root=root, registry=entries)
        self.assertEqual((code, output), (1, "ERROR a: old message\nERROR a: second\n"))
        self.assertEqual([name for name, _ in calls], ["a", "c"])
        for option in ("--body-file", "--event"):
            calls.clear()
            code, output = invoke(["check", "--base", "abc", option, "input"], root=root, registry=entries)
            self.assertEqual(code, 1)
            self.assertEqual(output, "ERROR a: old message\nERROR a: second\nERROR b: PR message\n")
            self.assertEqual([name for name, _ in calls], ["a", "b", "c"])
            self.assertEqual(calls[1][1].root, root)
            self.assertEqual(calls[1][1].base, "abc")
            self.assertEqual(getattr(calls[1][1], "body_file" if option == "--body-file" else "event"), Path("input"))

    def test_success_list_and_invalid_arguments(self):
        entries = [checks.Check("one", "always", "A check", lambda _: []),
                   checks.Check("two", "pr", "Another check", lambda _: [])]
        self.assertEqual(invoke(["list"], registry=entries), (0, "one always A check\ntwo pr Another check\n"))
        self.assertEqual(invoke(["check"], registry=entries), (0, ""))
        for args in (["check", "--base", "abc"], ["check", "--event", "e"],
                     ["check", "--base", "abc", "--event", "e", "--body-file", "b"]):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                invoke(args, registry=entries)
            self.assertEqual(exc.exception.code, 2)

    def test_definition_validation(self):
        for args in (("", "always", "description", lambda _: []),
                     ("id", "other", "description", lambda _: []),
                     ("id", "pr", "two\nlines", lambda _: []),
                     ("id", "pr", "description", None)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                checks.Check(*args)


class LinkAnchorTests(unittest.TestCase):
    def run_rule(self, files):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for relative, text in files.items():
                (root / relative).parent.mkdir(parents=True, exist_ok=True)
                (root / relative).write_text(text, encoding="utf-8")
            entry = checks.Check("link-anchors", "always", "Validate links to headings",
                                 lambda context: checks._link_anchors(context, target_pattern=r"(?:agent|templates)/.+\.md|docs/[^/]+\.md"))
            self.assertEqual(entry.trigger, "always")
            return entry.run(checks.Context(root))

    def test_good_link_passes_and_missing_heading_fails(self):
        self.assertEqual(self.run_rule({
            "docs/guide.md": "# Guide\n\n## Set up\n",
            "skills/a/SKILL.md": "See [setup](../../docs/guide.md#set-up).\n"}), [])
        self.assertEqual(self.run_rule({
            "docs/guide.md": "## Set up\n",
            "skills/a/SKILL.md": "See [setup](../../docs/guide.md#install).\n"}), [
            "skills/a/SKILL.md: link to docs/guide.md#install matches no heading in that file; point the link at a heading that exists"])
        self.assertEqual(self.run_rule({
            "templates/t.md": "## Set up\n\n[bad](#install)\n"}), [
            "templates/t.md: link to templates/t.md#install matches no heading in that file; point the link at a heading that exists"])

    def test_repeated_heading_resolves_with_numeric_suffix(self):
        self.assertEqual(self.run_rule({
            "docs/guide.md": "## Step\n\n## Step\n\n## Step\n",
            "skills/a/SKILL.md": "[a](../../docs/guide.md#step) [b](../../docs/guide.md#step-1) "
                                 "[c](../../docs/guide.md#step-2)\n"}), [])
        self.assertEqual(self.run_rule({
            "docs/guide.md": "## Step\n",
            "skills/a/SKILL.md": "[d](../../docs/guide.md#step-1)\n"}), [
            "skills/a/SKILL.md: link to docs/guide.md#step-1 matches no heading in that file; point the link at a heading that exists"])

    def test_heading_with_link_or_backticks_resolves(self):
        self.assertEqual(self.run_rule({
            "docs/guide.md": "## Use `check` and [sync](sync.md)\n",
            "skills/a/SKILL.md": "[x](../../docs/guide.md#use-check-and-sync)\n"}), [])

    def test_canonical_agent_fragments_are_checked_and_derived_packages_excluded(self):
        files = {
            "agent/roles/manager.md": "# Manager\n\n## Steps\n",
            "agent/start.md": "[steps](roles/manager.md#steps)\n",
            ".generated/skills/example-manager/SKILL.md":
                "[stale](../../../agent/roles/manager.md#missing)\n",
        }
        self.assertEqual(self.run_rule(files), [])
        files["agent/start.md"] = "[missing](roles/manager.md#missing)\n"
        self.assertEqual(self.run_rule(files), [
            "agent/start.md: link to agent/roles/manager.md#missing matches no heading in that file; point the link at a heading that exists"])

    def test_fragment_into_plans_is_not_reported(self):
        self.assertEqual(self.run_rule({
            "plans/20-x/plan.md": "## Real\n",
            "docs/guide.md": "[p](../plans/20-x/plan.md#missing)\n",
            "skills/a/SKILL.md": "[p](../../plans/20-x/plan.md#missing)\n"}), [])


# --- DS-4a: declared checks and validated emission ---------------------------

from otto.config import load_workspace
from otto.core.workspace import FieldBinding
from otto.ids import RecordRef
from otto.records import load_records
from otto.relationships import RelationshipIndex, RelationshipSchema

REPO = "banodoco/astrid-dev"

CONFIG = f'''version = 1
[workspace]
name = "example"
skill_namespace = "example-"
[paths]
channels = "channels"
pieces = "pieces"
campaigns = "campaigns"
releases = "releases"
projects = "projects"
[ids.channel]
policy = "slug"
source = "stem"
[ids.piece]
policy = "slug"
source = "stem"
[ids.campaign]
policy = "slug"
source = "stem"
[ids.release]
policy = "slug"
source = "stem"
[ids.project]
policy = "slug"
source = "stem"
[[record_kinds]]
name = "channel"
root = "channels"
files = ["*.md"]
reader = "headers"
[[record_kinds]]
name = "piece"
root = "pieces"
files = ["*.md"]
reader = "headers"
fields = {{Series = {{type = "text", required = true}}, Channels = {{type = "ref", ref = "channel", many = true, allow_empty = true}}}}
[[record_kinds]]
name = "campaign"
root = "campaigns"
files = ["*.md"]
reader = "headers"
[[record_kinds]]
name = "release"
root = "releases"
files = ["*.md"]
reader = "headers"
[[record_kinds]]
name = "project"
root = "projects"
files = ["*.md"]
reader = "headers"
[[relation_kinds]]
name = "on-channel"
sources = ["piece"]
targets = ["channel"]
roles = ["planned"]
[[relation_kinds]]
name = "listed-in"
sources = ["issue"]
targets = ["release"]
roles = ["frozen"]
[[relation_kinds]]
name = "raises"
sources = ["campaign"]
targets = ["issue"]
roles = ["critique", "idea"]
[adapters]
module = "local_policy.py"
[issues]
repository = "{REPO}"
'''

LOCAL_POLICY = '''
def ledger_frozen(owner, row):
    """Fixture-local stub through the bare-export interface: only a
    stamped frozen ledger row may emit."""
    return row.cells.get("Stamp", "").startswith("Frozen on ")
'''

POSTS_STATUS = FieldBinding(
    "Status", type="lifecycle",
    categories={"draft": "waiting", "approved": "active", "posted": "done"})


def posts_table(layout):
    if layout == "ordinary":
        return checks.DeclaredTable(
            name="posts", header=("Deliverable", "Channel", "Status"),
            owner_kind="piece", heading="Posts", key_column="Deliverable",
            columns=(FieldBinding("Deliverable", required=True),
                     FieldBinding("Channel", type="ref", required=True, ref="channel"),
                     POSTS_STATUS),
            relations=(checks.RowRelation("Channel", "on-channel", "planned"),),
            owner_when=(("Series", "ordinary"),))
    return checks.DeclaredTable(
        name="posts", header=("Deliverable", "Package", "Channel", "Status"),
        owner_kind="piece", heading="Posts", key_column="Deliverable",
        columns=(FieldBinding("Deliverable", required=True),
                 FieldBinding("Package", required=True),
                 FieldBinding("Channel", type="ref", required=True, ref="channel"),
                 POSTS_STATUS),
        relations=(checks.RowRelation("Channel", "on-channel", "planned"),),
        owner_when=(("Series", "made-with-astrid"),))


CRITIQUES = checks.DeclaredTable(
    name="critiques", header=("Issue", "Note"), owner_kind="campaign",
    heading="Critiques",
    columns=(FieldBinding("Issue", type="ref", required=True, ref="issue"),
             FieldBinding("Note")),
    relations=(checks.RowRelation("Issue", "raises", "critique"),))

LEDGER = checks.DeclaredTable(
    name="ledger", header=("Issue", "Stamp"), owner_kind="release",
    heading="Issues",
    columns=(FieldBinding("Issue", type="ref", required=True, ref="issue"),
             FieldBinding("Stamp", required=True)),
    relations=(checks.RowRelation("Issue", "listed-in", "frozen", direction="in"),),
    owner_emit_states=("Frozen",), gate="local:ledger_frozen")


class DeclaredTableTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for folder in ("channels", "pieces", "campaigns", "releases", "projects"):
            (self.root / folder).mkdir()
        self.write("local_policy.py", LOCAL_POLICY)
        self.write("channels/scratch-x.md", "# Scratch X\n")

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    def workspace(self, extra_config=""):
        self.write("otto.toml", CONFIG + extra_config)
        return load_workspace(self.root)

    def piece(self, text, name="work"):
        return self.write(f"pieces/{name}.md", text)

    @staticmethod
    def line_of(text, fragment):
        return text.splitlines().index(fragment) + 1

    def test_blank_and_emdash_required_channel_refused_on_both_layouts(self):
        ordinary = ("# Work\n**Series:** ordinary\n**Channels:**\n\n## Posts\n\n"
                    "| Deliverable | Channel | Status |\n| --- | --- | --- |\n"
                    "| one | scratch-x | approved |\n"
                    "| two |  | draft |\n"
                    "| three | — | draft |\n")
        made = ("# Made\n**Series:** made-with-astrid\n**Channels:**\n\n## Posts\n\n"
                "| Deliverable | Package | Channel | Status |\n| --- | --- | --- | --- |\n"
                "| one | pkg | — | draft |\n"
                "| two | pkg | scratch-x | approved |\n")
        self.piece(ordinary)
        self.piece(made, "made")
        workspace = self.workspace()
        batch = load_records(workspace)
        errors = checks.check_declared_tables(
            workspace, batch, (posts_table("ordinary"), posts_table("made")))
        self.assertEqual(errors, [
            f"pieces/work.md:{self.line_of(ordinary, '| two |  | draft |')}: column "
            f"'Channel' is required and empty in table 'posts'",
            f"pieces/work.md:{self.line_of(ordinary, '| three | — | draft |')}: column "
            f"'Channel' is required and empty in table 'posts'",
            f"pieces/made.md:{self.line_of(made, '| one | pkg | — | draft |')}: column "
            f"'Channel' is required and empty in table 'posts'",
        ])
        emitted = checks.emit_declared_tables(
            workspace, batch, (posts_table("ordinary"), posts_table("made")))
        # Only the two valid rows emit; no-channel rows emit no relation and
        # are therefore unavailable to every projection.
        self.assertEqual(
            {(r.source, r.target, r.source_line) for r in emitted.relationships},
            {(RecordRef("piece", "work"), RecordRef("channel", "scratch-x"),
              self.line_of(ordinary, "| one | scratch-x | approved |")),
             (RecordRef("piece", "made"), RecordRef("channel", "scratch-x"),
              self.line_of(made, "| two | pkg | scratch-x | approved |"))})

    def test_valid_empty_optional_header_and_zero_posts_pass_with_no_edges(self):
        text = ("# Quiet\n**Series:** ordinary\n**Channels:**\n\n## Posts\n\n"
                "| Deliverable | Channel | Status |\n| --- | --- | --- |\n")
        self.piece(text, "quiet")
        workspace = self.workspace()
        batch = load_records(workspace)
        self.assertEqual([r.ref for r in batch.records if r.ref.id == "quiet"],
                         [RecordRef("piece", "quiet")])
        self.assertEqual(checks.check_declared_tables(
            workspace, batch, (posts_table("ordinary"),)), [])
        emitted = checks.emit_declared_tables(
            workspace, batch, (posts_table("ordinary"),))
        self.assertEqual(emitted.relationships, batch.relationships)
        self.assertEqual(emitted.external_refs, ())

    def test_exclusive_wrong_header_and_duplicate_exact_header_refused(self):
        wrong = ("# Work\n**Series:** ordinary\n**Channels:**\n\n## Posts\n\n"
                 "| Deliverable | Channel | Status |\n| --- | --- | --- |\n"
                 "| one | scratch-x | approved |\n\n"
                 "| Unexpected | Wrong |\n| --- | --- |\n| a | b |\n")
        self.piece(wrong)
        duplicate = ("# Dup\n**Series:** ordinary\n**Channels:**\n\n## Posts\n\n"
                     "| Deliverable | Channel | Status |\n| --- | --- | --- |\n"
                     "| one | scratch-x | approved |\n\n"
                     "| Deliverable | Channel | Status |\n| --- | --- | --- |\n"
                     "| two | scratch-x | approved |\n")
        self.piece(duplicate, "dup")
        workspace = self.workspace()
        batch = load_records(workspace)
        errors = checks.check_declared_tables(
            workspace, batch, (posts_table("ordinary"),))
        self.assertTrue(any(
            e.startswith(f"pieces/work.md:{self.line_of(wrong, '| Unexpected | Wrong |')}:")
            and "unexpected table header" in e for e in errors), errors)
        header_lines = [i + 1 for i, line in enumerate(duplicate.splitlines())
                        if line == "| Deliverable | Channel | Status |"]
        self.assertEqual(len(header_lines), 2)
        self.assertTrue(any(
            e.startswith(f"pieces/dup.md:{header_lines[1]}:")
            and "ambiguous 'posts' tables" in e
            and f"exact header at pieces/dup.md:{header_lines[0]}, "
                f"pieces/dup.md:{header_lines[1]}" in e for e in errors), errors)
        emitted = checks.emit_declared_tables(
            workspace, batch, (posts_table("ordinary"),))
        self.assertEqual(emitted.relationships, ())

    def test_omitted_unit_continuation_passes_without_orphan_misattribution(self):
        text = ("# Plan\n\n## Tasks\n\n"
                "| Task | Holder | State |\n| --- | --- | --- |\n"
                "| A-1 | POM | open |\n\n"
                "| Unit | Owner | State |\n| --- | --- | --- |\n"
                "| U-1 | POM | open |\n| U-2 | KIM | open |\n")
        self.write("projects/plan.md", text)
        workspace = self.workspace()
        batch = load_records(workspace)
        table = checks.DeclaredTable(
            name="tasks", header=("Task", "Holder", "State"), owner_kind="project",
            heading="Tasks", layout="omit", key_column="Task",
            columns=(FieldBinding("Task", required=True),))
        self.assertEqual(checks.check_declared_tables(workspace, batch, (table,)), [])

    def test_planted_type_state_and_key_failures_refused_at_row_lines(self):
        text = ("# Work\n**Series:** ordinary\n**Channels:**\n\n## Posts\n\n"
                "| Deliverable | Channel | Status |\n| --- | --- | --- |\n"
                "| one | scratch-x | frobnicate |\n"
                "| one | scratch-x | approved |\n"
                "| two | nowhere | approved |\n")
        self.piece(text)
        workspace = self.workspace()
        batch = load_records(workspace)
        errors = checks.check_declared_tables(
            workspace, batch, (posts_table("ordinary"),))
        # The duplicate key is a selector refusal naming both rows; with the
        # table unselectable no further row errors are invented for it.
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith(
            f"pieces/work.md:{self.line_of(text, '| one | scratch-x | approved |')}:"))
        self.assertIn("duplicate key 'one'", errors[0])
        # State words and unknown refs in an otherwise selectable table.
        clean = text.replace("| one | scratch-x | approved |\n", "")
        self.piece(clean)
        errors = checks.check_declared_tables(
            workspace, load_records(workspace), (posts_table("ordinary"),))
        self.assertEqual(errors, [
            f"pieces/work.md:{self.line_of(clean, '| one | scratch-x | frobnicate |')}: "
            f"column 'Status' value 'frobnicate' is not a declared state word",
            f"pieces/work.md:{self.line_of(clean, '| two | nowhere | approved |')}: "
            f"column 'Channel' names unknown channel:nowhere",
        ])

    def test_bad_date_and_url_columns_refused_at_row_lines(self):
        text = ("# Work\n**Series:** ordinary\n**Channels:**\n\n## Posts\n\n"
                "| Deliverable | Channel | Status |\n| --- | --- | --- |\n"
                "| one | scratch-x | approved |\n\n## Extra\n\n"
                "| Item | Due | Link |\n| --- | --- | --- |\n"
                "| a | 2026-02-31 | notaurl |\n")
        self.piece(text)
        workspace = self.workspace()
        batch = load_records(workspace)
        extra = checks.DeclaredTable(
            name="extra", header=("Item", "Due", "Link"), owner_kind="piece",
            heading="Extra",
            columns=(FieldBinding("Item", required=True),
                     FieldBinding("Due", type="date", date_role="due"),
                     FieldBinding("Link", type="url")))
        errors = checks.check_declared_tables(workspace, batch, (extra,))
        self.assertEqual(len(errors), 2, errors)
        self.assertTrue(all(e.startswith(
            f"pieces/work.md:{self.line_of(text, '| a | 2026-02-31 | notaurl |')}:")
            for e in errors), errors)

    def test_campaign_owner_to_issue_preserves_canonical_ref_direction_source(self):
        text = ("# Tires\n\n## Critiques\n\n"
                "| Issue | Note |\n| --- | --- |\n"
                "| #42 | first |\n"
                f"| {REPO}#42 | qualified |\n"
                "| other/repo#42 | distinct |\n")
        self.write("campaigns/tires.md", text)
        workspace = self.workspace()
        batch = load_records(workspace)
        self.assertEqual(checks.check_declared_tables(workspace, batch, (CRITIQUES,)), [])
        emitted = checks.emit_declared_tables(workspace, batch, (CRITIQUES,))
        campaign = RecordRef("campaign", "tires")
        rows = {(r.source, r.kind, r.target, r.role, r.source_path, r.source_line)
                for r in emitted.relationships}
        self.assertEqual(rows, {
            (campaign, "raises", RecordRef("issue", f"{REPO}#42"), "critique",
             "campaigns/tires.md", self.line_of(text, "| #42 | first |")),
            (campaign, "raises", RecordRef("issue", f"{REPO}#42"), "critique",
             "campaigns/tires.md",
             self.line_of(text, f"| {REPO}#42 | qualified |")),
            (campaign, "raises", RecordRef("issue", "other/repo#42"), "critique",
             "campaigns/tires.md", self.line_of(text, "| other/repo#42 | distinct |")),
        })
        # Qualified and unqualified spellings are one canonical identity;
        # the external record materializes once, never as a Record.
        self.assertEqual(emitted.external_refs,
                         (RecordRef("issue", f"{REPO}#42"),
                          RecordRef("issue", "other/repo#42")))
        self.assertEqual({r.ref.kind for r in emitted.records},
                         {r.ref.kind for r in batch.records})

    def ledger_release(self, name, status, rows):
        text = (f"# {name}\n**Status:** {status}\n\n## Issues\n\n"
                "| Issue | Stamp |\n| --- | --- |\n" + "".join(rows))
        self.write(f"releases/{name}.md", text)
        return text

    def test_mixed_authored_roles_are_row_atomic_in_both_orders(self):
        from dataclasses import replace
        table = replace(CRITIQUES, columns=(
            replace(CRITIQUES.columns[0], many=True), CRITIQUES.columns[1]))
        for tokens in ("#7 (critique), #8 (idea)", "#8 (idea), #7 (critique)"):
            with self.subTest(tokens=tokens):
                text = ("# Tires\n\n## Critiques\n\n"
                        "| Issue | Note |\n| --- | --- |\n"
                        f"| {tokens} | refused |\n| #9 | sibling |\n")
                self.write("campaigns/tires.md", text)
                workspace = self.workspace()
                batch = load_records(workspace)
                self.assertEqual(checks.check_declared_tables(workspace, batch, (table,)), [
                    "campaigns/tires.md:7: column 'Issue' role 'idea' "
                    "disagrees with declared role 'critique'"])
                emitted = checks.emit_declared_tables(workspace, batch, (table,))
                self.assertEqual([(edge.target, edge.source_line)
                                  for edge in emitted.relationships],
                                 [(RecordRef("issue", f"{REPO}#9"), 8)])
                self.assertEqual(emitted.external_refs,
                                 (RecordRef("issue", f"{REPO}#9"),))
                self.assertEqual([(declared, row.source.path, row.source.line)
                                  for declared, row in emitted.accepted_rows],
                                 [(table, "campaigns/tires.md", 8)])

    def test_repeated_declared_memberships_preserve_roles_directions_and_locations(self):
        from dataclasses import replace
        from otto.relationships import RelationshipIndex, RelationshipSchema

        # Outgoing critique/idea declarations and incoming frozen ledger
        # declarations each repeat the same graph pair at distinct lines.
        # The two issue spellings canonicalize to one endpoint, not one edge.
        campaign_text = ("# Tires\n\n## Critiques\n\n"
                         "| Issue | Note |\n| --- | --- |\n"
                         "| #42 | first |\n"
                         f"| {REPO}#42 | second |\n\n"
                         "## Ideas\n\n| Issue | Note |\n| --- | --- |\n"
                         "| #42 | different role |\n")
        ledger_text = self.ledger_release("r1", "Frozen", [
            "| #42 | Frozen on 2026-01-01 |\n",
            f"| {REPO}#42 | Frozen on 2026-01-02 |\n",
        ])
        self.write("campaigns/tires.md", campaign_text)
        workspace = self.workspace()
        raw = load_records(workspace)
        ideas = replace(CRITIQUES, name="ideas", heading="Ideas",
                        relations=(checks.RowRelation("Issue", "raises", "idea"),))
        tables = (CRITIQUES, ideas, LEDGER)
        emitted = checks.emit_declared_tables(workspace, raw, tables)
        campaign = RecordRef("campaign", "tires")
        release = RecordRef("release", "r1")
        issue = RecordRef("issue", f"{REPO}#42")
        self.assertEqual(len(emitted.accepted_rows), 5)
        self.assertEqual(len(emitted.relationships), 5)
        self.assertTrue(all(r.declared_membership is True for r in emitted.relationships))
        self.assertEqual(emitted.external_refs, (issue,))
        self.assertEqual(emitted.records, raw.records)
        expected = {
            (campaign, "raises", issue, "critique", "campaigns/tires.md",
             self.line_of(campaign_text, "| #42 | first |")),
            (campaign, "raises", issue, "critique", "campaigns/tires.md",
             self.line_of(campaign_text, f"| {REPO}#42 | second |")),
            (campaign, "raises", issue, "idea", "campaigns/tires.md",
             self.line_of(campaign_text, "| #42 | different role |")),
            (issue, "listed-in", release, "frozen", "releases/r1.md",
             self.line_of(ledger_text, "| #42 | Frozen on 2026-01-01 |")),
            (issue, "listed-in", release, "frozen", "releases/r1.md",
             self.line_of(ledger_text, f"| {REPO}#42 | Frozen on 2026-01-02 |")),
        }
        graph = RelationshipIndex.from_batch(
            emitted, schema=RelationshipSchema.from_workspace(workspace))
        self.assertEqual(len(graph.relationships), 5)
        self.assertEqual({(e.source, e.kind, e.target, e.role, e.source_path,
                           e.source_line) for e in graph.relationships}, expected)
        self.assertTrue(all(e.declared_membership is True for e in graph.relationships))
        self.assertEqual(len(graph.outgoing(campaign, "raises")), 3)
        self.assertEqual(len(graph.incoming(issue, "raises")), 3)
        self.assertEqual(len(graph.outgoing(issue, "listed-in")), 2)
        self.assertEqual(len(graph.incoming(release, "listed-in")), 2)
        self.assertEqual({r for r in graph.records if r.kind == "issue"}, {issue})
        # The ordinary compatibility registry must use that same real graph,
        # not just accept the unindexed emission list.
        registry = checks.workspace_registry(workspace, declared_tables=tables)
        for name in ("declared-tables", "relationship-validity"):
            entry = next(e for e in registry if e.id == name)
            self.assertEqual(entry.run(checks.Context(self.root)), [], name)

        # The production opt-in must also accept the identical five
        # memberships after the ordinary raw-record boundary has run.
        # Keep the compatibility assertions above; do not inject the
        # declarations into this workspace's registry.
        self.write("local_policy.py", LOCAL_POLICY + '''
from otto.checks import DeclaredTable, RowRelation
from otto.core.workspace import FieldBinding
from otto.records import RecordBatch

def read_records(workspace):
    return RecordBatch()

def declared_tables(workspace):
    return (
        DeclaredTable(name="critiques", header=("Issue", "Note"),
            owner_kind="campaign", heading="Critiques",
            columns=(FieldBinding("Issue", type="ref", required=True, ref="issue"),
                     FieldBinding("Note")),
            relations=(RowRelation("Issue", "raises", "critique"),)),
        DeclaredTable(name="ideas", header=("Issue", "Note"),
            owner_kind="campaign", heading="Ideas",
            columns=(FieldBinding("Issue", type="ref", required=True, ref="issue"),
                     FieldBinding("Note")),
            relations=(RowRelation("Issue", "raises", "idea"),)),
        DeclaredTable(name="ledger", header=("Issue", "Stamp"),
            owner_kind="release", heading="Issues",
            columns=(FieldBinding("Issue", type="ref", required=True, ref="issue"),
                     FieldBinding("Stamp", required=True)),
            relations=(RowRelation("Issue", "listed-in", "frozen", direction="in"),),
            owner_emit_states=("Frozen",), gate="local:ledger_frozen"),
    )
''')
        self.write("otto.toml", CONFIG.replace(
            '[adapters]\nmodule = "local_policy.py"\n',
            '[adapters]\nmodule = "local_policy.py"\n'
            'records = "read_records"\ntables = "declared_tables"\n'))
        registered = load_workspace(self.root)
        self.assertIsNotNone(registered._declared_provider)
        served = load_records(registered)
        self.assertIs(load_records(registered), served)
        self.assertEqual(len(served.accepted_rows), 5)
        self.assertEqual(served.external_refs, (issue,))
        self.assertEqual(served.records, raw.records)
        self.assertCountEqual(served.relationships, emitted.relationships)
        self.assertTrue(all(r.declared_membership is True for r in served.relationships))

        # Observe the real production registry's graph without substituting
        # an evaluator or another batch.
        from unittest.mock import patch
        captured = []
        real = RelationshipIndex.from_batch

        def observe(batch, *, schema, enablers=()):
            self.assertIs(batch, served)
            index = real(batch, schema=schema, enablers=enablers)
            captured.append(index)
            return index

        with patch.object(RelationshipIndex, "from_batch", side_effect=observe):
            registry = checks.workspace_registry(registered)
            for name in ("declared-tables", "relationship-validity"):
                entry = next(e for e in registry if e.id == name)
                self.assertEqual(entry.run(checks.Context(self.root)), [], name)
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0].relationships, graph.relationships)
        self.assertEqual(captured[0].records, graph.records)

    def test_issue_to_release_direction_gates_and_no_materialization(self):
        frozen = self.ledger_release("r1", "Frozen", [
            "| #7 | Frozen on 2026-01-01 |\n",
            "| #8 | Draft |\n",
        ])
        self.ledger_release("r2", "Pulled", ["| #9 | Frozen on 2026-01-01 |\n"])
        self.ledger_release("r3", "Final", ["| #10 | Final |\n"])
        workspace = self.workspace()
        batch = load_records(workspace)
        self.assertEqual(checks.check_declared_tables(workspace, batch, (LEDGER,)), [])
        emitted = checks.emit_declared_tables(workspace, batch, (LEDGER,))
        self.assertEqual(
            [(r.source, r.kind, r.target, r.role, r.source_line)
             for r in emitted.relationships],
            [(RecordRef("issue", f"{REPO}#7"), "listed-in",
              RecordRef("release", "r1"), "frozen",
              self.line_of(frozen, "| #7 | Frozen on 2026-01-01 |"))])
        # Gated-off rows materialize no membership and no external record.
        self.assertEqual(emitted.external_refs, (RecordRef("issue", f"{REPO}#7"),))
        self.assertEqual(emitted.records, batch.records)

    def test_missing_local_gate_fails_closed_with_no_emission(self):
        self.ledger_release("r1", "Frozen", ["| #7 | Frozen on 2026-01-01 |\n"])
        workspace = self.workspace()
        batch = load_records(workspace)
        import dataclasses
        broken = dataclasses.replace(LEDGER, gate="local:no_such_hook")
        errors = checks.check_declared_tables(workspace, batch, (broken,))
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("local:no_such_hook", errors[0])
        self.assertIn("does not name a callable export", errors[0])
        self.assertEqual(checks.emit_declared_tables(
            workspace, batch, (broken,)).relationships, ())

    def test_closed_inventory_refuses_unknown_and_open_mode_is_syntax_only(self):
        text = ("# Tires\n\n## Critiques\n\n"
                "| Issue | Note |\n| --- | --- |\n"
                "| #42 | known |\n| #999 | unknown |\n")
        self.write("campaigns/tires.md", text)
        config = CONFIG.replace(f'repository = "{REPO}"\n',
                                f'repository = "{REPO}"\ninventory = ["{REPO}#42"]\n')
        self.write("otto.toml", config)
        workspace = load_workspace(self.root)
        batch = load_records(workspace)
        errors = checks.check_declared_tables(workspace, batch, (CRITIQUES,))
        self.assertEqual(errors, [
            f"campaigns/tires.md:{self.line_of(text, '| #999 | unknown |')}: "
            f"unknown issue issue:{REPO}#999 outside the closed inventory"])
        emitted = checks.emit_declared_tables(workspace, batch, (CRITIQUES,))
        self.assertEqual([r.target for r in emitted.relationships],
                         [RecordRef("issue", f"{REPO}#42")])
        # Open mode: same unknown passes on syntax and identity alone.
        self.write("otto.toml", CONFIG)
        workspace = load_workspace(self.root)
        batch = load_records(workspace)
        self.assertEqual(checks.check_declared_tables(workspace, batch, (CRITIQUES,)), [])
        emitted = checks.emit_declared_tables(workspace, batch, (CRITIQUES,))
        self.assertEqual({r.target for r in emitted.relationships},
                         {RecordRef("issue", f"{REPO}#42"),
                          RecordRef("issue", f"{REPO}#999")})

    def test_all_131_frozen_memberships_preserved_and_graph_dedupes_record(self):
        def rows(numbers):
            return [f"| #{n} | Frozen on 2026-01-01 |\n" for n in numbers]
        self.ledger_release("r14", "Frozen", rows(range(1, 95)))
        text16 = self.ledger_release("r16", "Frozen", rows(list(range(1, 37)) + [579]))
        self.ledger_release("r15", "Pulled", rows(range(200, 210)))
        workspace = self.workspace()
        batch = load_records(workspace)
        self.assertEqual(checks.check_declared_tables(workspace, batch, (LEDGER,)), [])
        emitted = checks.emit_declared_tables(workspace, batch, (LEDGER,))
        frozen = [r for r in emitted.relationships if r.kind == "listed-in"]
        self.assertEqual(len(frozen), 131)
        self.assertEqual(sum(r.target == RecordRef("release", "r14") for r in frozen), 94)
        self.assertEqual(sum(r.target == RecordRef("release", "r16") for r in frozen), 37)
        self.assertEqual(sum(r.target == RecordRef("release", "r15") for r in frozen), 0)
        line579 = [r for r in frozen if r.source == RecordRef("issue", f"{REPO}#579")]
        self.assertEqual(len(line579), 1)
        self.assertEqual(line579[0].source_line,
                         self.line_of(text16, "| #579 | Frozen on 2026-01-01 |"))
        self.assertEqual(line579[0].source_path, "releases/r16.md")
        self.assertEqual(line579[0].role, "frozen")
        # The external record is deduplicated by canonical identity, not its
        # memberships: #1 keeps both located edges, one graph record.
        self.assertEqual(sum(r.source == RecordRef("issue", f"{REPO}#1")
                             for r in frozen), 2)
        schema = RelationshipSchema.from_workspace(workspace)
        index = RelationshipIndex.from_batch(emitted, schema=schema)
        self.assertEqual(len(index.relationships), 131)
        self.assertEqual(sum(1 for ref in index.records if ref.kind == "issue"),
                         len({r.source for r in frozen}))
        self.assertNotIn(RecordRef("issue", f"{REPO}#200"), index.records)

    def test_registry_adds_declared_check_and_graph_serves_emitted_rows(self):
        text = ("# Work\n**Series:** ordinary\n**Channels:**\n\n## Posts\n\n"
                "| Deliverable | Channel | Status |\n| --- | --- | --- |\n"
                "| one | scratch-x | approved |\n")
        self.piece(text)
        workspace = self.workspace()
        tables = (posts_table("ordinary"),)
        registry = checks.workspace_registry(workspace, declared_tables=tables)
        ids = [entry.id for entry in registry]
        self.assertIn("declared-tables", ids)
        self.assertLess(ids.index("relationship-validity"),
                        ids.index("declared-tables"))
        self.assertLess(ids.index("declared-tables"), ids.index("pipeline-conformance"))
        declared = next(e for e in registry if e.id == "declared-tables")
        self.assertEqual(declared.run(checks.Context(self.root)), [])
        validity = next(e for e in registry if e.id == "relationship-validity")
        self.assertEqual(validity.run(checks.Context(self.root)), [])
        # Without supplied declarations the registry is byte-identical in ids.
        plain = [e.id for e in checks.workspace_registry(workspace)]
        self.assertNotIn("declared-tables", plain)
        self.assertEqual(len(plain), len(ids) - 1)

    def test_registry_declared_check_reports_blank_channel_at_row_line(self):
        text = ("# Work\n**Series:** ordinary\n**Channels:**\n\n## Posts\n\n"
                "| Deliverable | Channel | Status |\n| --- | --- | --- |\n"
                "| one | — | draft |\n")
        self.piece(text)
        workspace = self.workspace()
        registry = checks.workspace_registry(
            workspace, declared_tables=(posts_table("ordinary"),))
        declared = next(e for e in registry if e.id == "declared-tables")
        self.assertEqual(declared.run(checks.Context(self.root)), [
            f"pieces/work.md:{self.line_of(text, '| one | — | draft |')}: column "
            f"'Channel' is required and empty in table 'posts'"])

    def test_declaration_shape_validation(self):
        with self.assertRaises(ValueError):
            checks.RowRelation("Channel", "on-channel", "planned", direction="sideways")
        with self.assertRaises(ValueError):
            checks.DeclaredTable(name="x", header=("A", "A"), owner_kind="piece")
        with self.assertRaises(ValueError):
            checks.DeclaredTable(
                name="x", header=("A",), owner_kind="piece",
                columns=(FieldBinding("B"),))
        with self.assertRaises(ValueError):
            checks.DeclaredTable(
                name="x", header=("A",), owner_kind="piece",
                columns=(FieldBinding("A", type="text"),),
                relations=(checks.RowRelation("A", "rel", "role"),))


class MarkdownScanTests(unittest.TestCase):
    def test_registry_reuses_matching_text_and_reads_an_edit_immediately(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "start.md"
            source.write_text("[link](start.md)")
            for name in (".git", ".generated", "tools/skills"):
                folder = root / name
                folder.mkdir(parents=True)
                (folder / "hidden.md").write_text("[dead](absent.md)")
            self.assertEqual(checks._markdown_paths(root, root / "tools/skills"), [Path("start.md")])

            def exercise(context):
                self.assertEqual(checks.local_links(root, Path("start.md")), [])
                self.assertEqual(checks._link_anchors(context, excluded=root / "tools/skills"), [])
                source.write_text("[link](other.md)")
                self.assertIn("missing link target", checks.local_links(root, Path("start.md"))[0])
                (root / "other.md").write_text("now present")
                self.assertEqual(checks.local_links(root, Path("start.md")), [])
                return []

            with patch.object(checks, "_scan_links", wraps=checks._scan_links) as scan:
                check = checks.Check("live", "always", "test edits", exercise)
                self.assertEqual(checks.run_registry(checks.Context(root), [check]), 0)
                self.assertEqual(scan.call_count, 2)
                checks.local_links(root, Path("start.md"))
                self.assertEqual(scan.call_count, 3)

    def test_link_batch_matches_one_file_at_a_time_and_checks_git_once(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", directory], check=True)
            (root / ".gitignore").write_text("private.md\n")
            (root / "private.md").write_text("hidden")
            paths = [Path("one.md"), Path("two.md")]
            for path in paths:
                (root / path).write_text("[a](private.md) [b](missing.md)\n[c](private.md)")
            expected = [error for path in paths for error in checks.local_links(root, path, located=True)]
            self.assertEqual(len(expected), 6)
            with patch.object(checks, "_gitignored_targets", wraps=checks._gitignored_targets) as query:
                actual = checks.local_links_batch(root, iter([*paths, Path("gone.md")]), located=True)
                self.assertEqual(actual, expected + ["gone.md: missing Markdown source"])
                query.assert_called_once()

    def test_links_keep_original_locations_and_anchor_cache_is_per_check(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "source.md").write_text(
                "`[hidden](a.md)`\n\n[one](a.md#yes) [two](a.md#yes)\n"
                "```\n[hidden](a.md)\n```\n[three](a.md#yes)\n")
            target = root / "a.md"
            target.write_text("# Yes\n")
            self.assertEqual(list(checks._live_links(root, Path("source.md"))),
                             [(3, "a.md#yes"), (3, "a.md#yes"), (7, "a.md#yes")])
            with patch.object(checks, "markdown_heading_anchors",
                              wraps=checks.markdown_heading_anchors) as parse:
                self.assertEqual(checks._link_anchors(checks.Context(root)), [])
                self.assertEqual(parse.call_count, 1)
                target.write_text("# No\n")
                self.assertEqual(len(checks._link_anchors(checks.Context(root))), 3)
                self.assertEqual(parse.call_count, 2)
