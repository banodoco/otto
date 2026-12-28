"""Focused proof for the packaged ``software.lifecycle`` reader (SW R1.1).

Exercises the Lead's confirmed reader contract (2026-12-20 field map): strip
unedited starter values (``Pending — ...``, ``Unassigned``, template
instructions, a bare dash), map across all three pack documents, derive
``dependencies`` and ``completion`` fallbacks, keep ``Depends on = "—"`` on a
real task row, support multi-line bold blocks, and surface unchecked owner
decisions as findings -- on a real authored pack, not a fixture dict. The
installed-selection tests bind the reader through ``rules = "packaged:software"``
and drive the declared ``project-ready`` transition through the ordinary entry
point.
"""
import io
import re
import subprocess
import tempfile
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from otto.config import load_workspace
from otto.declarations import Invocation, StateRead, load_rule_registry
from otto.packs.delivery.dispatch_commands import CommandInputs, role_pair
from otto.packs.delivery.dispatch_types import ActorBinding, ActorKey
from otto.ids import RecordRef, SourceLocation
from otto.core.records import Record
from otto.packs.delivery.software_lifecycle import _STARTER_BOILERPLATE, bold_fields, is_placeholder, normalise_pack, owner_decision_findings, pack_revision, read_lifecycle, software_lifecycle_reader
from otto.templates import (ORGANISATION_CATALOGUE, create_project,
                            organisation_selection)
from otto.transitions import invoke
from otto import cli

REPO = Path(__file__).resolve().parent.parent
STARTER = REPO / "templates" / "project"

#: The packaged ``software.lifecycle`` manifests a selection does **not**
#: install. ``chunk-admit`` declares ``software.lifecycle`` but binds a ``chunk``
#: record kind the software organisation does not declare, so installing it
#: would strand a dangling binding; the exclusion is the selection's declaration
#: in ``otto/packs/delivery/pack.toml`` (P3-4a), and the test below proves no
#: other lifecycle manifest can ship unaccounted for.
TRANSITION_EXCLUSIONS = ("chunk-admit",)


def installed_transitions() -> tuple[str, ...]:
    """The lifecycle manifests the ``software`` selection installs, from its declaration."""
    return tuple(target.removeprefix("transitions/").removesuffix(".toml")
                 for _, target in ORGANISATION_CATALOGUE["software"].copies
                 if target.startswith("transitions/"))


def _authored(starter: Path, name: str, **values) -> str:
    """The shipped starter document with each named field's value filled in."""
    text = (starter / name).read_text(encoding="utf-8")
    for label, value in values.items():
        pattern = rf"(\*\*{re.escape(label)}:\*\*)[^\n]*"
        text, count = re.subn(pattern, lambda m: f"{m.group(1)} {value}", text, count=1)
        if not count:
            raise AssertionError(f"starter {name} has no {label!r} field")
    return text


class PlaceholderTests(unittest.TestCase):
    def test_unedited_starter_values_are_placeholders(self):
        self.assertTrue(is_placeholder("Pending — No run is authorized."))
        self.assertTrue(is_placeholder("TBD"))
        self.assertTrue(is_placeholder("—"))
        self.assertTrue(is_placeholder(""))
        self.assertFalse(is_placeholder("queued"))

    def test_starter_instruction_values_are_placeholders(self):
        # The Lead's item 3: an unedited draft's instructional values are not
        # evidence, even though they do not start with ``Pending``.
        for value in ("Unassigned", "One sentence on the useful outcome.",
                      "List the ordered task IDs that bound the finish.",
                      "Name the existing checks or tests affected, if any."):
            self.assertTrue(is_placeholder(value), value)
        self.assertFalse(is_placeholder("manager-1"))

    def test_starter_boilerplate_is_pinned_to_the_packaged_starter_pack(self):
        # Every starter value the manifest guards would read as populated must
        # be in the placeholder set, so editing the starter cannot silently let
        # an unedited draft pass a ``field-present`` guard.
        for name in ("plan.md", "tasks.md"):
            for value in bold_fields((STARTER / name).read_text(encoding="utf-8")).values():
                if value == "queued":  # the Status enum member the guards accept
                    continue
                self.assertIn(value, _STARTER_BOILERPLATE, f"{name}: {value!r}")
        plan = (STARTER / "plan.md").read_text(encoding="utf-8")
        completion = plan.split("## Completion", 1)[1].strip()
        self.assertIn(completion, _STARTER_BOILERPLATE)

    def test_starter_plan_and_tasks_expose_no_guarded_field(self):
        for name in ("plan.md", "tasks.md"):
            fields = bold_fields((STARTER / name).read_text(encoding="utf-8"))
            for key in ("owner", "goal", "critical-path", "test-inventory",
                        "task-ids", "dependencies"):
                self.assertNotIn(key, fields, f"{name}: {key}")

    def test_shipped_starter_pack_exposes_no_populated_field(self):
        # The unedited shipped starter must refuse, not populate: every
        # authored value is still a Pending placeholder.
        text = (STARTER / "inputs.md").read_text()
        fields = bold_fields(text)
        for key in ("scope", "prior-art", "completion", "review-rounds", "run-start"):
            self.assertNotIn(key, fields)


class BoldFieldTests(unittest.TestCase):
    def test_multi_line_bold_block_is_one_value(self):
        text = ("# Inputs\n\n"
                "**Scope decision:** Deliver the loader.\n"
                "Second line of the same value.\n\n"
                "**Review rounds:** one\n")
        fields = bold_fields(text)
        self.assertEqual(fields["scope"], "Deliver the loader.\nSecond line of the same value.")
        self.assertEqual(fields["review-rounds"], "one")

    def test_unknown_label_is_slugged_not_dropped(self):
        self.assertEqual(bold_fields("**Owner selected:** yes")["owner-selected"], "yes")

    def test_bare_label_takes_its_bullet_block(self):
        # The real dev/projects packs author a value they cannot fit on the
        # label line: ``**Prior art:**`` followed by a bullet list.
        text = ("# Inputs\n\n"
                "**Prior art:**\n"
                "- the design\n"
                "  - its evidence\n"
                "- the inventory\n\n"
                "**Approach:** the packaged reader\n")
        fields = bold_fields(text)
        self.assertEqual(fields["prior-art"],
                         "- the design\n  - its evidence\n- the inventory")
        self.assertEqual(fields["approach"], "the packaged reader")

    def test_bare_label_without_a_list_exposes_no_field(self):
        # A bare label whose next line is prose is not evidence, so
        # ``field-present`` still refuses a stray or unedited label.
        self.assertNotIn("prior-art", bold_fields("**Prior art:**\nJust prose.\n"))


class NormaliseTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = Path(self._dir.name)
        pack = self.root / "projects" / "alpha"
        pack.mkdir(parents=True)
        (pack / "plan.md").write_text(
            "# Alpha\n\n**Status:** active\n**Owner:** manager-1\n\n"
            "## Completion\n\nConsumer loads the pack.\n")
        (pack / "inputs.md").write_text(
            "# Inputs\n\n**Scope decision:** lib\n**Prior art:** existing interface\n\n"
            "## Owner decisions\n\n- [ ] Choose the integration boundary\n- [x] Done one\n")
        (pack / "tasks.md").write_text(
            "# Tasks\n\n**Test inventory:** unit tests\n\n"
            "| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| A-1 Build | N | — | lib | test build | [ ] |\n"
            "| A-2 Ship | N | A-1 | lib | test ship | [ ] |\n")
        self.pack = pack

    def tearDown(self):
        self._dir.cleanup()

    def test_maps_all_three_documents(self):
        fields, _ = normalise_pack(self.root, "project:alpha")
        self.assertEqual(fields["status"], "active")
        self.assertEqual(fields["owner"], "manager-1")
        self.assertEqual(fields["scope"], "lib")
        self.assertEqual(fields["prior-art"], "existing interface")
        self.assertEqual(fields["test-inventory"], "unit tests")

    def test_depends_on_dash_is_a_valid_populated_value(self):
        fields, _ = normalise_pack(self.root, "project:alpha")
        self.assertEqual(fields["task:A-1:depends"], "—")
        self.assertEqual(fields["task:A-2:depends"], "A-1")

    def test_dependencies_fall_back_to_the_task_rows(self):
        # The plan header carries no `**Waiting on:**`; the populated task
        # rows supply the dependency evidence instead (Lead field map).
        fields, _ = normalise_pack(self.root, "project:alpha")
        self.assertEqual(fields["dependencies"], "—, A-1")

    def test_completion_falls_back_to_the_plan_section(self):
        # inputs.md has no `**Proof and limits:**`, so the plan's authored
        # `## Completion` prose is the fallback.
        fields, _ = normalise_pack(self.root, "project:alpha")
        self.assertEqual(fields["completion"], "Consumer loads the pack.")

    def test_starter_dash_header_does_not_populate_dependencies(self):
        (self.pack / "plan.md").write_text(
            "# Alpha\n\n**Status:** active\n**Waiting on:** —\n")
        (self.pack / "tasks.md").write_text("# Tasks\n")
        fields, _ = normalise_pack(self.root, "project:alpha")
        self.assertNotIn("dependencies", fields)

    def test_starter_completion_instruction_does_not_populate(self):
        (self.pack / "plan.md").write_text(
            "# Alpha\n\n**Status:** active\n\n## Completion\n\n"
            "What observable result, evidence and negative case would show the "
            "chosen outcome works? State the limits of that proof and the "
            "relevant integration boundary without presuming authority.\n")
        (self.pack / "inputs.md").write_text("# Inputs\n")
        fields, _ = normalise_pack(self.root, "project:alpha")
        self.assertNotIn("completion", fields)

    def test_unchecked_owner_decision_is_a_finding(self):
        fields, findings = normalise_pack(self.root, "project:alpha")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].code, "pending-scope")
        self.assertEqual(findings[0].source, "projects/alpha/inputs.md#owner-decisions")

    def test_revision_is_stable_and_content_addressed(self):
        before = pack_revision(self.pack)
        (self.pack / "tasks.md").write_text((self.pack / "tasks.md").read_text() + "\n")
        self.assertNotEqual(before, pack_revision(self.pack))
        self.assertEqual(pack_revision(self.pack), pack_revision(self.pack))


class InstalledSelectionTests(unittest.TestCase):
    """The non-test binding: a workspace selects `packaged:software`, no adapter.

    Exercises the reader the shipped manifests declare, through the ordinary
    ``invoke`` entry point on a real authored pack -- not a fixture dict.
    """

    CONFIG = (
        'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n'
        '[kinds.project]\nname = "projects"\nfolder = "projects"\n'
        '[transitions]\ndirectory = "transitions"\nrules = "packaged:software"\n'
    )
    # The starter pack passes the declared ``pack-shape`` check; a populated
    # pack is the same documents with their recorded values filled in.
    PLAN = _authored(STARTER, "plan.md", Status="active", Owner="manager-1",
                     Estimate="one window")
    INPUTS = _authored(
        STARTER, "inputs.md", **{
            "Scope decision": "lib",
            "Prior art": "existing interface",
            "Approach": "the packaged reader",
            "Challenge": "no material risk",
            "Taste / UX check": "no user-visible surface",
            "Proof and limits": "consumer loads the pack",
            "Review rounds": "one final round",
            "Run start": "start-1",
        })
    TASKS = _authored(STARTER, "tasks.md", **{
        "Critical path": "A-1",
        "Test inventory": "unit tests",
    }).replace("| | | | | | |", "| A-1 Build | N | — | lib | test build | [ ] |")

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = Path(self._dir.name)
        (self.root / "projects").mkdir()
        (self.root / "transitions").mkdir()
        (self.root / "transitions" / "project-ready.toml").write_bytes(
            (REPO / "templates/dispatch/project-ready.toml").read_bytes())
        (self.root / "otto.toml").write_text(self.CONFIG, encoding="utf-8")

    def tearDown(self):
        self._dir.cleanup()

    def write_pack(self, plan=None, inputs=None, tasks=None):
        pack = self.root / "projects" / "alpha"
        pack.mkdir(exist_ok=True)
        for name, text in (("plan.md", plan), ("inputs.md", inputs), ("tasks.md", tasks)):
            if text is not None:
                (pack / name).write_text(text, encoding="utf-8")
        # The workspace fixes its record set at load time, so load after writing.
        self.workspace = load_workspace(self.root)
        return pack

    def test_the_reader_is_bound_by_packaged_code_not_a_fixture(self):
        self.workspace = load_workspace(self.root)
        registry = load_rule_registry(self.workspace)
        # The bound reader is the packaged composition (``software_lifecycle``),
        # never a fixture reader registered by the test.
        self.assertEqual(registry.readers["software.lifecycle"].func.__module__,
                         "otto.packs.delivery.software_lifecycle")

    def test_populated_pack_passes_the_declared_readiness(self):
        self.write_pack(self.PLAN, self.INPUTS, self.TASKS)
        receipt = invoke(self.workspace, "project-ready", ("alpha",))
        self.assertTrue(receipt.ok, receipt.render())

    def test_unedited_starter_refuses_as_a_missing_field(self):
        starter = REPO / "templates/project"
        self.write_pack(*[(starter / name).read_text() for name in
                          ("plan.md", "inputs.md", "tasks.md")])
        receipt = invoke(self.workspace, "project-ready", ("alpha",))
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertIn("field-missing", {g.code for g in receipt.findings}, receipt.render())

    def test_absent_pack_refuses_rather_than_fabricating(self):
        self.workspace = load_workspace(self.root)
        receipt = invoke(self.workspace, "project-ready", ("alpha",))
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertFalse(receipt.changed or receipt.posted, receipt.render())

    def test_unchecked_owner_decision_is_surfaced_before_readiness(self):
        inputs = self.INPUTS.replace(
            "## Owner decisions",
            "## Owner decisions\n\n- [ ] Choose the integration boundary")
        self.write_pack(self.PLAN, inputs, self.TASKS)
        receipt = invoke(self.workspace, "project-ready", ("alpha",))
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertIn("pending-scope", {g.code for g in receipt.findings}, receipt.render())


class CanonicalRowTests(unittest.TestCase):
    """SW R1.1: the installed selection is exercised on a canonical row.

    The R1.1 fix asks for the installed selection to be proved on canonical
    project and lane rows, including an unauthorized clone. The pack under
    ``dev/projects/software-development-template`` is exactly that shape: bare
    bold labels whose value is a bullet block, not an inline run. A clone that
    holds the pack but declares no ``[dispatch]`` can inspect it and still
    cannot claim it.
    """

    CONFIG = (
        'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n'
        '[kinds.project]\nname = "projects"\nfolder = "projects"\n'
        '[transitions]\ndirectory = "transitions"\nrules = "packaged:software"\n'
    )

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = Path(self._dir.name)
        (self.root / "projects").mkdir()
        (self.root / "transitions").mkdir()
        source = REPO / "dev/projects/software-development-template"
        pack = self.root / "projects/software-development-template"
        pack.mkdir()
        for name in ("plan.md", "inputs.md", "tasks.md"):
            (pack / name).write_text((source / name).read_text(encoding="utf-8"),
                                     encoding="utf-8")
        (self.root / "transitions/project-ready.toml").write_bytes(
            (REPO / "templates/dispatch/project-ready.toml").read_bytes())
        (self.root / "otto.toml").write_text(self.CONFIG, encoding="utf-8")
        self.workspace = load_workspace(self.root)

    def test_bullet_block_fields_are_populated_from_the_canonical_pack(self):
        fields, _ = normalise_pack(self.root, "software-development-template")
        for key in ("prior-art", "test-inventory", "completion", "dependencies",
                    "critical-path", "focused-proof"):
            self.assertTrue(fields.get(key), key)
        self.assertIn("\n", fields["prior-art"])
        self.assertIn("\n", fields["test-inventory"])

    def test_installed_selection_inspects_a_canonical_row(self):
        receipt = invoke(self.workspace, "project-ready",
                         ("software-development-template",))
        self.assertTrue(receipt.ok, receipt.render())

    def test_a_clone_without_authority_cannot_claim(self):
        # Inspection is bound and custody is not: the software selection
        # installs no custody command, and a workspace that declares no
        # ``[dispatch]`` binds no dispatch reader.
        registry = load_rule_registry(self.workspace)
        self.assertIn("software.lifecycle", registry.readers)
        self.assertNotIn("dispatch.command", registry.readers)
        self.assertNotIn("dispatch.snapshot", registry.readers)
        for custody in ("task-claim", "task-accept", "task-release"):
            self.assertNotIn(custody, installed_transitions())

class LifecyclePackFactTests(unittest.TestCase):
    """SW R1.1: the reader supplies the pack-local facts the manifests guard.

    A fresh ``otto new --template software`` workspace declares no ``[dispatch]``,
    so authority and custody facts (``actor``, ``allowed``, ``board``,
    ``holder``, ``run-start``) stay unset and the transition fails closed with
    ``authority-unresolved`` -- the ruled behaviour -- while the pack-local
    facts it does own are resolved rather than reported missing.
    """

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.outer = Path(self._dir.name)
        self.root = self.outer / "work"
        subprocess.run(["git", "init", "-q", str(self.outer)], check=True)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["new", str(self.root), "--template", "software"])
        self.assertEqual(code, 0, err.getvalue() + out.getvalue())
        self.workspace = load_workspace(self.root)

    def read(self, command, records=(), **arguments):
        return read_lifecycle(Invocation(command, self.root, arguments,
                                         tuple(records), self.workspace))

    def test_project_new_resolves_the_manifest_bytes_and_is_vacant(self):
        state = self.read("project-new", project="demo", title="Demo")
        fields = state.values["evidence"].record.fields
        self.assertEqual(fields["occupancy"], "vacant")
        pack = state.values["pack"]
        self.assertEqual(set(pack), {"plan", "inputs", "tasks"})
        for stem, document in pack.items():
            self.assertEqual(document["path"], f"projects/demo/{stem}.md")
            self.assertTrue(document["text"].strip(), stem)

    def test_project_new_refuses_on_authority_alone(self):
        receipt = invoke(self.workspace, "project-new", ("demo", "Demo"))
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertEqual({g.code for g in receipt.findings}, {"authority-unresolved"},
                         receipt.render())

    def test_existing_pack_is_occupied_and_the_vacant_guard_denies(self):
        pack = self.root / "projects" / "demo"
        pack.mkdir(parents=True)
        (pack / "plan.md").write_text(
            _authored(STARTER, "plan.md", Project="demo", Status="queued"),
            encoding="utf-8")
        (pack / "inputs.md").write_text(_authored(STARTER, "inputs.md"), encoding="utf-8")
        (pack / "tasks.md").write_text(_authored(STARTER, "tasks.md"), encoding="utf-8")
        self.workspace = load_workspace(self.root)
        self.assertEqual(
            self.read("project-new", project="demo", title="Demo")
            .values["evidence"].record.fields["occupancy"], "occupied")
        receipt = invoke(self.workspace, "project-new", ("demo", "Demo"))
        self.assertIn("field-in-denied", {g.code for g in receipt.findings}, receipt.render())

    def test_task_new_reports_a_free_id_and_a_used_one(self):
        pack = self.root / "projects" / "demo"
        pack.mkdir(parents=True)
        (pack / "tasks.md").write_text(
            "# Tasks\n\n| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| T-1 Build | N | — | lib | test | [ ] |\n", encoding="utf-8")
        self.workspace = load_workspace(self.root)
        free = self.read("task-new", project="demo", task="T-2", lane="lane")
        used = self.read("task-new", project="demo", task="T-1", lane="lane")
        self.assertEqual(free.values["evidence"].record.fields["matches"], "0")
        self.assertEqual(used.values["evidence"].record.fields["matches"], "1")

    def test_project_move_reports_no_live_lane_for_an_unallocated_project(self):
        state = self.read("project-move", project="demo", **{"from": "old", "to": "new"})
        self.assertEqual(state.values["evidence"].record.fields["current-lanes"], "0")

    def test_project_complete_surfaces_incomplete_rows_as_findings(self):
        pack = self.root / "projects" / "demo"
        pack.mkdir(parents=True)
        (pack / "tasks.md").write_text(
            "# Tasks\n\n| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| T-1 Build | N | — | lib | test | [ ] |\n", encoding="utf-8")
        record = Record(RecordRef("project", "demo"),
                        SourceLocation("projects/demo/inputs.md", 1),
                        status="active", fields={})
        state = self.read("project-complete", records=(record,), project="demo")
        self.assertIn("completion-errors", state.values["evidence"].record.fields)
        self.assertIn("incomplete", {finding.code for finding in state.findings})

    def test_project_ref_is_the_canonical_project_ref(self):
        state = self.read("task-new", project="demo", task="T-1", lane="lane")
        self.assertEqual(state.values["project_ref"], "project:demo")





class GoverningBriefTests(unittest.TestCase):
    """SW R1.1: ``task-new``'s ``brief`` resolves from the live lane's documents.

    ``#accepted-brief`` compares the brief the pack records against the
    revision of the release and lane brief the project's live lane runs under,
    so a task admitted on a superseded brief is refused. A project with no live
    lane resolves no brief, and the guard refuses rather than fabricating one.
    """

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.outer = Path(self._dir.name)
        self.root = self.outer / "work"
        subprocess.run(["git", "init", "-q", str(self.outer)], check=True)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["new", str(self.root), "--template", "software"])
        self.assertEqual(code, 0, err.getvalue() + out.getvalue())
        self.workspace = load_workspace(self.root)
        create_project(self.workspace, "alpha")
        self.workspace = load_workspace(self.root)

    def lane(self, release="current", lane="alpha", status="active", project="alpha"):
        folder = self.root / "releases" / release / "briefs"
        folder.mkdir(parents=True, exist_ok=True)
        (self.root / f"releases/{release}.md").write_text(
            f"# Release\n\n**Status:** {status}\n\n## Relationships\n\n"
            "| Relation | Target | Role |\n| --- | --- | --- |\n"
            f"| has-lane | lane:{lane} | delivery |\n", encoding="utf-8")
        path = folder / f"{lane}.md"
        path.write_text(
            f"# Lane\n\n**Status:** {status}\n\n## Relationships\n\n"
            "| Relation | Target | Role |\n| --- | --- | --- |\n"
            f"| includes-project | project:{project} | included |\n", encoding="utf-8")
        self.workspace = load_workspace(self.root)
        return path

    def read(self, command, **arguments):
        return read_lifecycle(Invocation(command, self.root, arguments, (), self.workspace))

    def test_brief_is_the_live_lane_brief_revision(self):
        lane = self.lane()
        release = self.root / "releases" / "current.md"
        expected = sha256(release.read_bytes() + b"\0" + lane.read_bytes()).hexdigest()
        state = self.read("task-new", project="alpha", task="T-1", lane="alpha")
        self.assertEqual(state.values["brief"], expected)

    def test_an_advanced_brief_changes_the_revision(self):
        lane = self.lane()
        first = self.read("task-new", project="alpha", task="T-1", lane="alpha").values["brief"]
        lane.write_text(lane.read_text() + "\n## Scope\n\nInclude alpha/T-1.\n", encoding="utf-8")
        self.workspace = load_workspace(self.root)
        second = self.read("task-new", project="alpha", task="T-1", lane="alpha").values["brief"]
        self.assertNotEqual(first, second)

    def test_a_historical_lane_resolves_no_brief(self):
        self.lane(status="historical")
        state = self.read("task-new", project="alpha", task="T-1", lane="alpha")
        self.assertNotIn("brief", state.values)

    def test_no_live_lane_resolves_no_brief(self):
        state = self.read("task-new", project="alpha", task="T-1", lane="alpha")
        self.assertNotIn("brief", state.values)

    def test_two_live_lanes_resolve_no_brief(self):
        # Ambiguity fails closed: the project is reached by two live lanes, so
        # no single brief is identifiable and the guard must refuse, not admit
        # a task on whichever lane happened to be visited first.
        self.lane(release="current", lane="alpha", status="active", project="alpha")
        self.lane(release="second", lane="beta", status="active", project="alpha")
        state = self.read("task-new", project="alpha", task="T-1", lane="alpha")
        self.assertNotIn("brief", state.values)

    def test_one_lane_with_two_current_releases_resolves_no_brief(self):
        # Two current releases both carry the same live lane: the pair the lane
        # was launched from is ambiguous, so fail closed rather than return the
        # first edge's brief. The lane brief is authored once, so the two
        # releases differ only in which carries the lane edge.
        self.lane(release="current", lane="alpha", status="active", project="alpha")
        (self.root / "releases" / "second.md").write_text(
            "# Release\n\n**Status:** active\n\n## Relationships\n\n"
            "| Relation | Target | Role |\n| --- | --- | --- |\n"
            "| has-lane | lane:alpha | delivery |\n", encoding="utf-8")
        self.workspace = load_workspace(self.root)
        state = self.read("task-new", project="alpha", task="T-1", lane="alpha")
        self.assertNotIn("brief", state.values)


class SoftwareSelectionBindingTests(unittest.TestCase):
    """SW R1.1: the installed software selection binds the packaged reader.

    ``otto new --template software`` composes the declared operating model,
    which names ``[transitions] rules = "packaged:software"`` and installs the
    packaged lifecycle manifests. So a created workspace -- not a hand-written
    config -- resolves ``software.lifecycle`` from packaged code, with no
    adapter module of its own.
    """

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.outer = Path(self._dir.name)
        self.root = self.outer / "work"
        subprocess.run(["git", "init", "-q", str(self.outer)], check=True)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["new", str(self.root), "--template", "software"])
        self.assertEqual(code, 0, err.getvalue() + out.getvalue())
        self.workspace = load_workspace(self.root)

    def test_installed_transitions_are_the_lifecycle_manifests(self):
        manifests: dict[str, set[str]] = {}
        for path in sorted((REPO / "templates/dispatch").glob("*.toml")):
            reader = tomllib.loads(path.read_text(encoding="utf-8"))["state"]["reader"]
            manifests.setdefault(reader, set()).add(path.stem)
        installed = installed_transitions()
        # Every packaged lifecycle manifest is installed or explicitly excluded,
        # so a new one cannot ship uninstalled and unaccounted for.
        self.assertEqual(set(installed) | set(TRANSITION_EXCLUSIONS),
                         manifests["software.lifecycle"])
        self.assertFalse(set(installed) & set(TRANSITION_EXCLUSIONS))
        for name in installed:
            self.assertTrue((self.root / "transitions" / f"{name}.toml").is_file(), name)
        for name in TRANSITION_EXCLUSIONS:
            self.assertFalse((self.root / "transitions" / f"{name}.toml").exists(), name)

    def test_installed_selection_binds_the_packaged_reader(self):
        registry = load_rule_registry(self.workspace)
        self.assertEqual(registry.readers["software.lifecycle"].func.__module__,
                         "otto.packs.delivery.software_lifecycle")

    def test_installed_selection_refuses_absent_evidence(self):
        receipt = invoke(self.workspace, "project-ready", ("alpha",))
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertIn("field-missing", {g.code for g in receipt.findings}, receipt.render())

    def test_installed_selection_passes_check(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["--root", str(self.root), "check"])
        self.assertEqual(code, 0, err.getvalue() + out.getvalue())


class OrganisationSelectionInterfaceTests(unittest.TestCase):
    """SW R1.1: the #587 ``[organisation]`` interface binds the packaged reader.

    The Lead asked for the installed-selection proof through the ``[organisation]``
    interface, not only ``otto new --template``: a workspace that selects the
    software organisation in its ``otto.toml`` must resolve ``software.lifecycle``
    from packaged code. Manifest materialisation for a *later* selection is
    tracked separately (see the SW R1.1 STATUS on #133); this pins the reader
    binding the interface already provides.
    """

    def test_later_organisation_selection_binds_the_packaged_reader(self):
        selection = organisation_selection("software")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "projects").mkdir()
            (root / "otto.toml").write_text(
                'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n'
                '[kinds.project]\nname = "projects"\nfolder = "projects"\n'
                f'[organisation]\nname = "{selection.name}"\n'
                f'version = "{selection.version}"\nsha256 = "{selection.sha256}"\n')
            workspace = load_workspace(root)
            self.assertEqual(workspace.config.transitions.packaged, "software")
            self.assertEqual(
                load_rule_registry(workspace).readers["software.lifecycle"].func.__module__,
                "otto.packs.delivery.software_lifecycle")

    def test_selection_bundle_declares_the_transitions_binding_and_manifests(self):
        # #587 composes the [transitions] table as a default and shipments the
        # manifests as copies; both are what makes the reader reachable.
        selection = organisation_selection("software")
        self.assertIn("templates/delivery/transitions.toml",
                      ORGANISATION_CATALOGUE[selection.name].declarations)
        targets = {target for _, target in ORGANISATION_CATALOGUE[selection.name].copies}
        for name in installed_transitions():
            self.assertIn(f"transitions/{name}.toml", targets)


class TaskCloseJoinTests(unittest.TestCase):
    """SW R1.1 (b): the packaged factory composes the ``task-close`` TD join.

    ``task-close`` joins the authored pack to the workspace's declared
    ``[dispatch]`` snapshot through ``software_close_state``, using the
    workspace's ``software_proofs`` export. Without the declared dispatch
    binding or that export the reader refuses with a located
    ``software-closure`` gate; it never fabricates the accepted task, its
    landing or its review disposition.
    """

    CONFIG = (
        'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n'
        '[kinds.project]\nname = "projects"\nfolder = "projects"\n'
        '[transitions]\ndirectory = "transitions"\nrules = "packaged:software"\n'
    )

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = Path(self._dir.name)
        (self.root / "projects").mkdir()
        (self.root / "transitions").mkdir()
        (self.root / "transitions/task-close.toml").write_bytes(
            (REPO / "templates/dispatch/task-close.toml").read_bytes())
        (self.root / "otto.toml").write_text(self.CONFIG, encoding="utf-8")
        self.workspace = load_workspace(self.root)

    def reader(self):
        return load_rule_registry(self.workspace).readers["software.lifecycle"].func

    def invocation(self, command, **arguments):
        return Invocation(command, self.root, arguments, workspace=self.workspace)

    def test_the_join_is_bound_by_packaged_code(self):
        self.assertEqual(self.reader().__module__, "otto.packs.delivery.software_lifecycle")

    def test_task_close_without_dispatch_refuses_closure(self):
        state = self.reader()(self.invocation("task-close", project="alpha", task="A-1"))
        self.assertIn("software-closure", {g.code for g in state.findings})
        # The join invented no accepted task, landing or review disposition.
        self.assertNotIn("task", state.values)
        self.assertNotIn("merged", state.values)

    def test_task_close_without_the_proofs_export_refuses_closure(self):
        from otto.packs.delivery.software_lifecycle import software_lifecycle_reader
        # A bound snapshot with no ``software_proofs`` export still fails closed.
        reader = software_lifecycle_reader(self.workspace, snapshot_reader=lambda _: None)
        state = reader(self.invocation("task-close", project="alpha", task="A-1"))
        self.assertIn("software-closure", {g.code for g in state.findings})
        self.assertTrue(any("software_proofs" in g.message for g in state.findings))

    def test_pack_commands_are_not_gated_by_the_close_join(self):
        state = self.reader()(self.invocation("project-ready", project="alpha"))
        self.assertNotIn("software-closure", {g.code for g in state.findings})


class InstalledReleaseCompositionTests(unittest.TestCase):
    """SW R1.1 (c): the reader, the SW-4 checks and the SW-5 release commands
    compose on an installed ``otto new --template software`` workspace.

    The packaged ``software.lifecycle`` reader, the automatic SW-4 decision
    checks and a consumer adapter that registers ``software_release_transitions``
    load together with zero name or registration clash.
    """

    BINDING = (
        "from otto.packs.delivery.delivery import software_release_transitions\n\n\n"
        "def commands(workspace):\n"
        "    return software_release_transitions(workspace, evidence='local:observe',\n"
        "                                        publication='local:verify')\n\n\n"
        "def observe(ref):\n    return None\n\n\n"
        "def verify(ref, cut, receipt):\n    return False\n"
    )

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.outer = Path(self._dir.name)
        self.root = self.outer / "work"
        subprocess.run(["git", "init", "-q", str(self.outer)], check=True)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["new", str(self.root), "--template", "software"])
        self.assertEqual(code, 0, err.getvalue() + out.getvalue())
        config = (self.root / "otto.toml").read_text(encoding="utf-8").replace(
            '[transitions]\ndirectory = "transitions"\nrules = "packaged:software"\n',
            '[adapters]\nmodule = "binding.py"\n'
            '[transitions]\ndirectory = "transitions"\nrules = "packaged:software"\n'
            'register = "commands"\n')
        (self.root / "otto.toml").write_text(config, encoding="utf-8")
        (self.root / "binding.py").write_text(self.BINDING, encoding="utf-8")
        self.workspace = load_workspace(self.root)

    def test_sw4_checks_and_sw5_release_compose_with_the_reader(self):
        from otto import checks, transitions
        from otto.packs.delivery.delivery_guards import delivery_selected, register_checks, register_transitions
        self.assertTrue(delivery_selected(self.workspace))
        # SW-4 decision checks are automatically active through the delivery seam.
        self.assertLessEqual({"delivery-invariants", "delivery-qualification-policy"},
                             {c.id for c in register_checks(self.workspace)})
        self.assertLessEqual(
            {"delivery-invariants", "delivery-qualification-policy"},
            {c.id for c in checks.workspace_registry(self.workspace)})
        # The common release rails and the consumer adapter compose with no clash.
        self.assertTrue(register_transitions(self.workspace))
        entries = {t.name for t in transitions.workspace_registry(self.workspace)}
        self.assertLessEqual({"release-finalize", "release-publication"}, entries)
        # The packaged lifecycle reader loads in the same rules registry.
        self.assertIn("software.lifecycle", load_rule_registry(self.workspace).readers)


class DispatchAuthorityTests(unittest.TestCase):
    """SW R1.1 (Option A): the reader composes the dispatch authority facts.

    With ``[dispatch]`` declared the reader supplies ``actor``/``allowed`` (and
    the ``session``/``snapshot``/``dispatch``/``dispatch_ports`` handles) from
    the workspace's dispatch binding. A project-scoped manifest names no task,
    so ``allowed`` is the set of actors bound to the invocation's project scope.
    """

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = Path(self._dir.name)
        pack = self.root / "projects/alpha"
        pack.mkdir(parents=True)
        for name in ("plan.md", "inputs.md", "tasks.md"):
            (pack / name).write_text("# alpha\n", encoding="utf-8")
        self.key = ActorKey("role:example/dispatcher", "s1", 1)
        self.binding = ActorBinding(self.key, (), "example-author", "dispatcher",
                                    "s1", ("project:alpha",), "authority:example")
        self.ports = SimpleNamespace(
            manifest=SimpleNamespace(bindings={"command_inputs": "example.command-inputs"}),
            rules={"example.command-inputs": lambda _: CommandInputs(self.key)})
        self.snapshot = SimpleNamespace(actors=(self.binding,))
        self.workspace = SimpleNamespace(root=self.root, _module=SimpleNamespace())

    def reader(self):
        snapshot_reader = lambda invocation: StateRead(
            {"snapshot": self.snapshot, "dispatch_ports": self.ports})
        return software_lifecycle_reader(self.workspace, snapshot_reader)

    def invocation(self, command, **arguments):
        return Invocation(command, self.root, arguments, workspace=self.workspace)

    def test_project_scoped_command_gets_actor_and_scoped_allow(self):
        state = self.reader()(self.invocation("project-claim", project="alpha"))
        self.assertEqual(state.values["actor"], role_pair(self.key))
        self.assertEqual(state.values["allowed"], (role_pair(self.key),))
        self.assertEqual(state.values["snapshot"], self.snapshot)

    def test_allow_excludes_actors_outside_the_project_scope(self):
        other = ActorBinding(ActorKey("role:example/orchestrator", "s2", 1), (),
                             "example-author", "orchestrator", "s2",
                             ("lane:elsewhere",), "authority:example")
        self.snapshot = SimpleNamespace(actors=(self.binding, other))
        state = self.reader()(self.invocation("project-claim", project="alpha"))
        self.assertEqual(state.values["allowed"], (role_pair(self.key),))

    def test_prefixed_project_ref_resolves_the_same_allow(self):
        # ``project_name`` accepts an already-prefixed ``project:alpha``; the
        # scope must not become ``project:project:alpha`` and silently empty it.
        bare = self.reader()(self.invocation("project-claim", project="alpha"))
        prefixed = self.reader()(self.invocation("project-claim", project="project:alpha"))
        self.assertEqual(prefixed.values["allowed"], (role_pair(self.key),))
        self.assertEqual(prefixed.values["allowed"], bare.values["allowed"])

    def test_no_dispatch_binding_leaves_authority_unset(self):
        reader = software_lifecycle_reader(self.workspace)
        state = reader(self.invocation("project-claim", project="alpha"))
        self.assertNotIn("actor", state.values)
        self.assertNotIn("allowed", state.values)


class SoftwarePolicyTests(unittest.TestCase):
    """SW R1.1 (Option A): the reader merges ``software_policy`` and fails closed.

    A workspace supplies the policy/review state the ``task-close`` and
    ``review-*`` guards read through ``software_policy(invocation, session)``.
    Packaged code never fabricates it: a policy-reading command with no export
    refuses with a located ``software-policy`` gate, and a command that reads no
    policy state is never gated by it.
    """

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = Path(self._dir.name)
        (self.root / "projects/alpha").mkdir(parents=True)
        self.ports = SimpleNamespace(
            manifest=SimpleNamespace(bindings={"command_inputs": "example.command-inputs"}),
            rules={"example.command-inputs": lambda _: CommandInputs(
                ActorKey("role:example/dispatcher", "s1", 1))})

    def reader(self, policy):
        module = SimpleNamespace() if policy is None else SimpleNamespace(software_policy=policy)
        workspace = SimpleNamespace(root=self.root, _module=module)
        snapshot_reader = lambda invocation: StateRead(
            {"snapshot": SimpleNamespace(actors=()), "dispatch_ports": self.ports})
        return software_lifecycle_reader(workspace, snapshot_reader)

    def invocation(self, command, **arguments):
        return Invocation(command, self.root, arguments)

    def test_policy_reading_command_without_export_refuses(self):
        state = self.reader(None)(self.invocation("task-close", project="alpha", task="A-1"))
        self.assertIn("software-policy", {g.code for g in state.findings})
        self.assertTrue(all(g.source for g in state.findings))

    def test_command_that_reads_no_policy_is_never_gated(self):
        state = self.reader(None)(self.invocation("project-ready", project="alpha"))
        self.assertNotIn("software-policy", {g.code for g in state.findings})

    def test_failing_export_refuses_rather_than_fabricating(self):
        def policy(invocation, session):
            raise ValueError("no policy source in this workspace")
        state = self.reader(policy)(self.invocation("review-start", project="alpha", task="R"))
        self.assertIn("software-policy", {g.code for g in state.findings})
        self.assertNotIn("required_review", state.values)


class AttestedSourceTests(unittest.TestCase):
    """SW R1.1 (item d): ``#current-source`` is non-vacuous under the reader.

    A pack cannot embed its own digest, so ``read_lifecycle`` defaults the
    evidence record's ``source`` to the live ``pack_revision``. A workspace that
    keeps the revision it attested the pack at exports it through
    ``software_policy``; the reader then overrides the record field only, so the
    installed ``#current-source`` guard compares the attested revision (the
    record field) against the live ``pack_revision`` (the state value) instead
    of a value against itself.
    """

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = Path(self._dir.name)
        self.pack = self.root / "projects/alpha"
        self.pack.mkdir(parents=True)
        for name in ("plan.md", "inputs.md", "tasks.md"):
            (self.pack / name).write_text(f"# alpha {name}\n", encoding="utf-8")
        from otto.packs.delivery.dispatch_capacity import CapacityStore
        # The policy export is called with a TD ``Session``; only the store
        # port's type identity is read here, so an uninitialised instance is
        # enough to satisfy ``command_port``'s isinstance check.
        self.store = object.__new__(CapacityStore)
        self.ports = SimpleNamespace(
            manifest=SimpleNamespace(bindings={
                "command_inputs": "example.command-inputs",
                "command_store": "example.command-store"}),
            rules={"example.command-inputs": lambda _: CommandInputs(
                       ActorKey("role:example/dispatcher", "s1", 1)),
                   "example.command-store": lambda _: self.store})

    def reader(self, policy):
        module = SimpleNamespace() if policy is None else SimpleNamespace(software_policy=policy)
        workspace = SimpleNamespace(root=self.root, _module=module)
        snapshot_reader = lambda invocation: StateRead(
            {"snapshot": SimpleNamespace(actors=()), "dispatch_ports": self.ports})
        return software_lifecycle_reader(workspace, snapshot_reader)

    def invocation(self, command, **arguments):
        return Invocation(command, self.root, arguments)

    def current_source_guard(self, state):
        # The installed ``templates/dispatch/project-ready.toml#current-source``
        # guard, evaluated over the reader's own state.
        from otto.builtins import guard
        return guard("field-in",
                     {"record": state.values["evidence"], "field": "source",
                      "values": [state.values["source"]]},
                     "templates/dispatch/project-ready.toml#current-source")

    def test_no_export_keeps_the_live_default_and_passes(self):
        state = self.reader(None)(self.invocation("project-ready", project="alpha"))
        self.assertEqual(state.values["source"],
                         state.values["evidence"].record.fields["source"])
        self.assertEqual(self.current_source_guard(state), [])

    def test_an_attested_revision_denies_a_changed_pack(self):
        def policy(invocation, session):
            return {"source": "f" * 64}

        state = self.reader(policy)(self.invocation("project-ready", project="alpha"))
        self.assertEqual(state.values["source"], pack_revision(self.pack))
        self.assertEqual(state.values["evidence"].record.fields["source"], "f" * 64)
        denied = self.current_source_guard(state)
        self.assertEqual([gate.code for gate in denied], ["field-in-denied"])
        self.assertEqual(denied[0].source,
                         "templates/dispatch/project-ready.toml#current-source")

    def test_a_matching_attested_revision_passes(self):
        def policy(invocation, session):
            return {"source": pack_revision(self.pack)}

        state = self.reader(policy)(self.invocation("project-ready", project="alpha"))
        self.assertEqual(self.current_source_guard(state), [])


class SoftwareBoardReaderSeamTests(unittest.TestCase):
    """SW R1.1 (Option A, item (d)): the packaged factory forwards the seam.

    ``bind_dispatch_rules`` accepts an invocation-local ``hb_reader`` factory
    so a workspace can drive the packaged dispatch composition over a non-``gh``
    transport. The packaged software factory has no adapter seam of its own, so
    it reads the optional ``software_board_reader`` adapter export and passes it
    through; absent, ``bind_dispatch_rules`` keeps its production default.
    """

    def workspace(self, module):
        config = SimpleNamespace(
            dispatch=SimpleNamespace(manifest="transitions/manifest.toml"),
            adapters=SimpleNamespace(module="reader.py"))
        return SimpleNamespace(config=config, _module=module, root=Path("."))

    def captured_reader(self, module):
        from unittest.mock import patch

        from otto import declarations
        seen = {}

        def fake_bind(workspace, registry, **kwargs):
            seen.update(kwargs)
            return registry

        with patch("otto.packs.delivery.dispatch_ports.bind_dispatch_rules", fake_bind), \
             patch("otto.packs.delivery.dispatch_commands.bind_command_rules", lambda registry: registry):
            declarations._packaged_software_rules(self.workspace(module))
        return seen.get("hb_reader")

    def test_exported_board_reader_is_forwarded_as_hb_reader(self):
        sentinel = lambda: "reader"  # noqa: E731 - the factory identity is the point
        module = SimpleNamespace(software_board_reader=sentinel)
        self.assertIs(self.captured_reader(module), sentinel)

    def test_absent_export_keeps_the_production_default(self):
        self.assertIsNone(self.captured_reader(SimpleNamespace()))


if __name__ == "__main__":
    unittest.main()
