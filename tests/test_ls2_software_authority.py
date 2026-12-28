"""LS-2 focused proof: the software template's own decision authority.

A decision row under ``## Owner decisions`` carries its actor, the card or phase
it holds (``blocks``) and its ``status`` (LS-1's neutral grammar). The two
matched dispatch manifests declare a ``decision-authority`` guard, and the
``software.lifecycle`` reader resolves the deciding role of the hold that
applies to the invocation: the lead's own placement, sequencing and
review-budget decisions are acted on under the workspace's **explicit, bounded**
delegation, while spend, permissions, credentials and security, scope add/drop,
irreversible deletion and publication stay with the owner. A hold is scoped
strictly to the ``blocks`` target it names -- the project, one of its cards, or
the phase the pack declares it is working in with ``**Phase:**`` -- so an
unresolved later-phase credential decision cannot refuse authorized earlier
work, while a target in no known namespace, or a phase no pack declares, is
refused at its own file and line rather than silently holding nothing.

Authority is read only as the workspace's trusted effective ledger
(``otto.permissions``, ``SP``): while the declaration does not enrol one, the
packaged defaults resolve and an enrolled-file-shaped ``.otto/permissions.toml``
the workspace merely carries is inert. Every scenario authors a real witness --
a declaration, the packaged manifests and an authored pack -- and drives it
through ``invoke``; none enrols the real ``dev/otto.toml``.
"""
import re
import shutil
import tempfile
import tomllib
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from otto import templates
from otto.config import load_workspace, upgrade_declaration
from otto.declarations import Invocation, load_rule_registry
from otto.permissions import parse_source, rule_content_hash
from otto.software_lifecycle import (DECISION_AUTHORITY, LEAD_ROLE, OWNER_ROLE,
                                     bounded_delegation, invocation_scope,
                                     owner_decision_findings, read_lifecycle,
                                     trusted_delegation)
from otto.transitions import invoke
from otto.views import _open_decisions, render_now_lifecycle

REPO = Path(__file__).resolve().parents[1]
DISPATCH = REPO / "templates/dispatch"
STARTER = REPO / "templates/project"
DEVELOPMENT = REPO / "dev"
#: A real non-software organisation shape: the adapter-backed marketing
#: vocabulary, whose kinds are piece/series/channel/campaign/project.
MARKETING = REPO / "tests/fixtures/marketing"
#: The two matched manifests this card scopes.
MANIFESTS = ("project-ready", "project-claim")
LEDGER_PATH = ".otto/permissions.toml"
README = ("# Witness\n\n"
          "<!-- block:now-lifecycle:start -->\nOld lifecycle now\n"
          "<!-- block:now-lifecycle:end -->\n")

INPUTS = {
    "Scope decision": "lib",
    "Prior art": "the packaged reader",
    "Approach": "consume the ledger read-only",
    "Challenge": "no material risk",
    "Taste / UX check": "no user-visible surface",
    "Proof and limits": "the consumer loads the pack",
    "Review rounds": "one final round",
}
LEAD_ROW = ("[actor: lead, blocks: project:alpha, status: open] Place A-1 in the "
            "current lane")
CREDENTIAL_ROW = ("[actor: owner, blocks: phase:credentials, status: open] Rotate "
                  "the deployment credential")
CARD_ROW = ("[actor: owner, blocks: task:alpha/A-2, status: open] Approve the "
            "credential rotation for A-2")
TWO_CARD_ROW = ("[actor: owner, blocks: task:alpha/A-2, task:alpha/A-3, "
                "status: open] Approve both credential rotations")
PROJECT_OWNER_ROW = ("[actor: owner, blocks: project:alpha, status: open] Confirm "
                     "the published scope")
PHASE_LEAD_ROW = ("[actor: lead, blocks: phase:credentials, status: open] Place the "
                  "credential rotation in the run")
#: The phase every witness pack declares it is working in unless a test says
#: otherwise: the earlier phase, so the later credential hold is recorded but
#: does not hold the invocation.
EARLY_PHASE = "build"
NONSENSE_ROW = ("[actor: owner, blocks: blocs:credentials, status: open] Rotate "
                "the deployment credential")

#: The base rule a delegation amends. It resolves ``go`` for nobody by itself:
#: the grant below is what carries the lead's programme authority.
BASE_LEDGER = """\
schema = 1
default = "ask_lead"

[[rules]]
id = "lead-core"
actor = "lead"
action = "*"
decision = "ask_lead"
notify = "silent"
"""


def ledger_text(*, expires='2099-01-01T00:00:00Z', ceiling=None, digest=None,
                revision=1) -> str:
    """The packaged-shaped ledger with one explicit grant for the lead's actions.

    ``expires``/``ceiling`` are the bounds the grant carries; ``digest`` is the
    canonical content hash it is bound to, so a stale one models a **revoked**
    delegation (the base rule changed after the grant was authored).
    """
    base = parse_source(BASE_LEDGER)
    bound = digest or rule_content_hash(base.rules[0])
    lines = [BASE_LEDGER, "", "[[rules]]", 'id = "lead-delegation"',
             'actor = "lead"', 'action = "*"', 'decision = "go"',
             'notify = "silent"']
    if expires is not None:
        lines.append(f'expires = "{expires}"')
    if ceiling is not None:
        lines.append(f"ceiling = {ceiling}")
    lines += [f'supersedes = "lead-core"', f'supersedes_hash = "{bound}"',
              f"revision = {revision}"]
    return "\n".join(lines) + "\n"


def declaration(*, permissions=None) -> str:
    """One witness declaration: the software selection binds its own manifests."""
    head = "version = 1\n"
    if permissions is not None:
        head += f'permissions = "{permissions}"\n'
    return head + (
        '[workspace]\nname = "witness"\nskill_namespace = "witness-"\n'
        '[kinds.project]\nname = "projects"\nfolder = "projects"\n'
        '[transitions]\ndirectory = "transitions"\nrules = "packaged:software"\n')


def authored(name: str, **values) -> str:
    """The packaged starter document with each named ``**Label:**`` filled in."""
    text = (STARTER / name).read_text(encoding="utf-8")
    for label, value in values.items():
        pattern = rf"(\*\*{re.escape(label)}:\*\*)[^\n]*"
        text, count = re.subn(pattern, lambda m: f"{m.group(1)} {value}", text, count=1)
        if not count:
            raise AssertionError(f"starter {name} has no {label!r} field")
    return text


def pack_documents(*rows: str, phase: str | None = EARLY_PHASE) -> tuple[str, str, str]:
    """An authored ``projects/alpha`` pack carrying exactly ``rows`` as decisions.

    ``phase`` is the ``**Phase:**`` the pack declares it is working in, read by
    the reader as the invocation's phase identity; ``None`` leaves the starter's
    ``Pending — ...`` placeholder in place, so the pack declares no phase.
    """
    values = dict(INPUTS)
    if phase is not None:
        values["Phase"] = phase
    inputs = authored("inputs.md", **values)
    if rows:
        decisions = "".join(f"- [ ] {row}\n" for row in rows)
        inputs = inputs.replace("## Owner decisions",
                                f"## Owner decisions\n\n{decisions}", 1)
    plan = authored("plan.md", Status="active", Owner="manager-1",
                    Estimate="one window")
    tasks = authored("tasks.md", **{"Critical path": "A-1",
                                    "Test inventory": "unit tests"}).replace(
        "| | | | | | |", "| A-1 Build | N | — | lib | test build | [ ] |")
    return plan, inputs, tasks


class Witness:
    """One isolated witness: a declaration, the manifests and an authored pack."""

    def __init__(self, test, *, rows=(), permissions=None, ledger=None,
                 phase: str | None = EARLY_PHASE):
        folder = tempfile.TemporaryDirectory()
        test.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "projects/alpha").mkdir(parents=True)
        (self.root / "transitions").mkdir()
        for name in MANIFESTS:
            (self.root / "transitions" / f"{name}.toml").write_bytes(
                (DISPATCH / f"{name}.toml").read_bytes())
        if ledger is not None:
            (self.root / ".otto").mkdir()
            (self.root / LEDGER_PATH).write_text(ledger, encoding="utf-8")
        (self.root / "otto.toml").write_text(declaration(permissions=permissions),
                                             encoding="utf-8")
        for name, text in zip(("plan.md", "inputs.md", "tasks.md"),
                              pack_documents(*rows, phase=phase)):
            (self.root / "projects/alpha" / name).write_text(text, encoding="utf-8")
        self.refresh()

    def line_of(self, row: str) -> int:
        """The authored line number of one decision row, as a refusal names it."""
        text = (self.root / "projects/alpha/inputs.md").read_text(encoding="utf-8")
        return text.splitlines().index(f"- [ ] {row}") + 1

    def refresh(self):
        self.workspace = load_workspace(self.root)
        return self.workspace

    def ready(self):
        self.refresh()
        return invoke(self.workspace, "project-ready", ("alpha",))

    def read(self, command, **arguments):
        return read_lifecycle(Invocation(command, self.root, arguments,
                                         workspace=self.workspace))


class AuthorizedEarlyPhaseTests(unittest.TestCase):
    """An authorized early phase proceeds despite a later credential hold."""

    def test_an_enrolled_delegation_lets_the_early_phase_proceed(self):
        witness = Witness(self, rows=(LEAD_ROW, CREDENTIAL_ROW),
                          permissions=LEDGER_PATH, ledger=ledger_text())
        receipt = witness.ready()
        self.assertTrue(receipt.ok, receipt.render())
        # The lead decision is recorded, and acted on without an owner turn.
        self.assertNotIn("pending-scope", {g.code for g in receipt.findings},
                         receipt.render())
        # The later credential hold is recorded but scoped to its own phase.
        self.assertNotIn("delegation-refused", {g.code for g in receipt.findings},
                         receipt.render())

    def test_an_unauthorized_early_start_is_refused(self):
        # The same pack, with no enrolled delegation: the effective ledger is
        # the packaged defaults, which carry no grant. The early start is
        # refused rather than read as the lead's blanket ``go``.
        witness = Witness(self, rows=(LEAD_ROW, CREDENTIAL_ROW))
        receipt = witness.ready()
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertIn("delegation-refused", {g.code for g in receipt.findings},
                      receipt.render())


class LeadOwnerBoundaryTests(unittest.TestCase):
    """A lead decision is acted on; an owner decision still requires the owner."""

    def test_a_lead_row_is_acted_on_under_delegation(self):
        witness = Witness(self, permissions=LEDGER_PATH, ledger=ledger_text())
        read = owner_decision_findings(
            "## Owner decisions\n\n- [ ] " + LEAD_ROW + "\n", "projects/alpha/inputs.md",
            delegation=trusted_delegation(witness.root), scope="project:alpha")
        self.assertEqual(read.findings, ())
        self.assertEqual(read.authority, LEAD_ROLE)

    def test_an_owner_row_still_needs_the_owner(self):
        read = owner_decision_findings(
            "## Owner decisions\n\n- [ ] " + PROJECT_OWNER_ROW + "\n",
            "projects/alpha/inputs.md", scope="project:alpha")
        self.assertEqual([f.code for f in read.findings], ["pending-scope"])
        self.assertEqual(read.findings[0].deciding_role, OWNER_ROLE)
        self.assertEqual(read.authority, OWNER_ROLE)

    def test_the_template_declares_the_boundary_and_refuses_an_owner_hold(self):
        witness = Witness(self, rows=(PROJECT_OWNER_ROW,))
        receipt = witness.ready()
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertIn(("field-in-denied",
                       "templates/dispatch/project-ready.toml#decision-authority"),
                      {(g.code, g.source) for g in receipt.findings}, receipt.render())


class HoldScopingTests(unittest.TestCase):
    """A hold is scoped strictly to the card or phase its row ``blocks``."""

    def test_a_card_scoped_hold_does_not_refuse_the_project(self):
        witness = Witness(self, rows=(CARD_ROW,))
        receipt = witness.ready()
        self.assertTrue(receipt.ok, receipt.render())
        self.assertEqual(witness.read("project-ready", project="alpha")
                         .values["evidence"].record.fields[DECISION_AUTHORITY], "")

    def test_the_same_hold_still_refuses_the_card_it_names(self):
        witness = Witness(self, rows=(CARD_ROW,))
        state = witness.read("task-new", project="alpha", task="A-2", lane="alpha")
        self.assertEqual([f.code for f in state.findings], ["pending-scope"])
        self.assertEqual(state.values["evidence"].record.fields[DECISION_AUTHORITY],
                         OWNER_ROLE)
        self.assertEqual(invocation_scope(Invocation("task-new", witness.root,
                                                     {"project": "alpha",
                                                      "task": "A-2"})),
                         "task:alpha/A-2")

    def test_a_project_scoped_hold_refuses_every_card_in_it(self):
        witness = Witness(self, rows=(PROJECT_OWNER_ROW,))
        self.assertEqual(witness.ready().status, "refused")
        state = witness.read("task-new", project="alpha", task="A-2", lane="alpha")
        self.assertIn("pending-scope", {f.code for f in state.findings})

    def test_one_row_naming_two_cards_holds_only_those_cards(self):
        witness = Witness(self, rows=(TWO_CARD_ROW,))
        receipt = witness.ready()
        self.assertTrue(receipt.ok, receipt.render())
        for held in ("A-2", "A-3"):
            with self.subTest(task=held):
                state = witness.read("task-new", project="alpha", task=held,
                                     lane="alpha")
                self.assertEqual([f.code for f in state.findings], ["pending-scope"])
        free = witness.read("task-new", project="alpha", task="A-4", lane="alpha")
        self.assertEqual(free.findings, ())
        self.assertEqual(free.values["evidence"].record.fields[DECISION_AUTHORITY], "")


class PhaseScopedHoldTests(unittest.TestCase):
    """A phase-scoped hold is enforced on the phase it names.

    The pack declares the phase it is working in with ``**Phase:**`` in its own
    ``inputs.md``; a row that ``blocks`` a phase holds the invocation exactly
    while the pack is in that phase, so the later-phase credential hold the
    template advertises leaves authorized earlier work able to proceed. A row
    that names a phase no pack declares, or a target in no known namespace, is
    refused at its own file and line rather than silently holding nothing.
    """

    def test_a_later_phase_hold_leaves_the_earlier_phase_alone(self):
        witness = Witness(self, rows=(CREDENTIAL_ROW,), phase=EARLY_PHASE)
        receipt = witness.ready()
        self.assertTrue(receipt.ok, receipt.render())
        self.assertEqual(witness.read("project-ready", project="alpha")
                         .values["evidence"].record.fields[DECISION_AUTHORITY], "")
        card = witness.read("task-new", project="alpha", task="A-2", lane="alpha")
        self.assertEqual(card.findings, ())
        self.assertEqual(card.values["evidence"].record.fields[DECISION_AUTHORITY], "")

    def test_the_same_hold_refuses_the_phase_it_names(self):
        witness = Witness(self, rows=(CREDENTIAL_ROW,), phase="credentials")
        receipt = witness.ready()
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertIn("pending-scope", {g.code for g in receipt.findings},
                      receipt.render())
        self.assertIn(("field-in-denied",
                       "templates/dispatch/project-ready.toml#decision-authority"),
                      {(g.code, g.source) for g in receipt.findings}, receipt.render())
        state = witness.read("task-new", project="alpha", task="A-2", lane="alpha")
        self.assertEqual([f.code for f in state.findings], ["pending-scope"])
        self.assertEqual(state.values["evidence"].record.fields[DECISION_AUTHORITY],
                         OWNER_ROLE)

    def test_a_lead_hold_on_a_phase_is_acted_on_only_under_a_delegation(self):
        authorised = Witness(self, rows=(PHASE_LEAD_ROW,), phase="credentials",
                             permissions=LEDGER_PATH, ledger=ledger_text())
        receipt = authorised.ready()
        self.assertTrue(receipt.ok, receipt.render())
        self.assertEqual(authorised.read("project-ready", project="alpha")
                         .values["evidence"].record.fields[DECISION_AUTHORITY],
                         LEAD_ROLE)
        refused = Witness(self, rows=(PHASE_LEAD_ROW,), phase="credentials")
        receipt = refused.ready()
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertIn("delegation-refused", {g.code for g in receipt.findings},
                      receipt.render())

    def test_a_phase_hold_a_pack_does_not_declare_is_refused_at_its_line(self):
        witness = Witness(self, rows=(CREDENTIAL_ROW,), phase=None)
        receipt = witness.ready()
        self.assertEqual(receipt.status, "refused", receipt.render())
        message = " ".join(g.message for g in receipt.findings)
        self.assertIn(f"projects/alpha/inputs.md: line {witness.line_of(CREDENTIAL_ROW)}",
                      message)
        self.assertIn("names a phase this pack does not declare", message)

    def test_a_nonsense_namespace_is_refused_at_its_file_and_line(self):
        witness = Witness(self, rows=(NONSENSE_ROW,), phase=EARLY_PHASE)
        receipt = witness.ready()
        self.assertEqual(receipt.status, "refused", receipt.render())
        message = " ".join(g.message for g in receipt.findings)
        self.assertIn(f"projects/alpha/inputs.md: line {witness.line_of(NONSENSE_ROW)}",
                      message)
        self.assertIn("'blocs:credentials'", message)
        self.assertIn("not in a known namespace", message)


class NonSoftwareNeutralityTests(unittest.TestCase):
    """No software behaviour is active outside the software template.

    The same directives read through the shared grammar on a real non-software
    organisation shape: a ``phase:`` target and a nonsense namespace read as the
    typed rows they are and nothing refuses, because no software template is
    selected and no ``decision-authority`` guard is installed there.
    """

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "marketing"
        shutil.copytree(MARKETING, self.root)
        (self.root / "README.md").write_text(README, encoding="utf-8")
        pack = self.root / "projects" / "typed-note"
        pack.mkdir()
        (pack / "plan.md").write_text("# Typed note\n", encoding="utf-8")
        (pack / "tasks.md").write_text("# Tasks — Typed note\n", encoding="utf-8")
        self.text = (f"# Inputs — Typed note\n\n[Plan](plan.md)\n\n"
                     f"## Owner decisions\n\n- [ ] {CREDENTIAL_ROW}\n")
        (pack / "inputs.md").write_text(self.text, encoding="utf-8")
        self.workspace = load_workspace(self.root)

    def test_the_same_directives_read_as_the_same_neutral_rows(self):
        neutral = [(row.actor, row.blocks, row.status)
                   for row in _open_decisions(self.text)]
        self.assertEqual(neutral, [("owner", "phase:credentials", "open")])
        witness = Witness(self, rows=(CREDENTIAL_ROW,), phase=EARLY_PHASE)
        software = _open_decisions(
            (witness.root / "projects/alpha/inputs.md").read_text(encoding="utf-8"))
        self.assertEqual([(row.actor, row.blocks, row.status) for row in software],
                         neutral)
        # The non-software renderer keeps the binding observable, unchanged.
        rendered = render_now_lifecycle(self.workspace, self.root)
        self.assertIn("actor owner, blocks phase:credentials, status open", rendered)

    def test_no_software_reader_or_guard_is_active_there(self):
        self.assertNotIn("software.lifecycle",
                         load_rule_registry(self.workspace).readers)
        for name in MANIFESTS:
            self.assertFalse((self.root / "transitions" / f"{name}.toml").exists())
        # A nonsense namespace is not a software refusal here: it is a target
        # only the software template resolves, and that template is not bound.
        self.assertEqual([row.blocks for row in _open_decisions(
            f"## Owner decisions\n\n- [ ] {NONSENSE_ROW}\n")], ["blocs:credentials"])


class TrustedEffectiveAuthorityTests(unittest.TestCase):
    """The ledger is consumed through trusted effective authority, read-only."""

    def test_an_unenrolled_workspace_reads_the_packaged_defaults(self):
        # The witness *carries* an enrolled-shaped ledger; the  declaration does
        # not enrol it, so it is inert and the early start is refused.
        witness = Witness(self, rows=(LEAD_ROW,), ledger=ledger_text())
        self.assertNotIn("permissions", tomllib.loads(
            (witness.root / "otto.toml").read_text()))
        receipt = witness.ready()
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertIn("delegation-refused", {g.code for g in receipt.findings},
                      receipt.render())
        self.assertEqual(trusted_delegation(witness.root).rules, ())

    def test_an_enrolled_witness_reads_its_own_ledger(self):
        witness = Witness(self, rows=(LEAD_ROW,), permissions=LEDGER_PATH,
                          ledger=ledger_text())
        delegation = trusted_delegation(witness.root)
        self.assertTrue(delegation.authorized, delegation)
        self.assertEqual([rule.id for rule in delegation.rules], ["lead-delegation"])
        self.assertEqual(bounded_delegation(parse_source(ledger_text())), delegation.rules)

    def test_an_expired_delegation_is_refused(self):
        witness = Witness(self, rows=(LEAD_ROW,), permissions=LEDGER_PATH,
                          ledger=ledger_text(expires="2000-01-01T00:00:00Z"))
        self.assertEqual(trusted_delegation(witness.root).rules, ())
        self.assertIn("delegation-refused",
                      {g.code for g in witness.ready().findings})

    def test_a_revoked_delegation_is_refused(self):
        # The grant is bound to a base-rule hash that no longer matches, so
        # ``otto.permissions`` refuses the ledger rather than widening it.
        witness = Witness(self, rows=(LEAD_ROW,), permissions=LEDGER_PATH,
                          ledger=ledger_text(digest="0" * 64))
        delegation = trusted_delegation(witness.root)
        self.assertFalse(delegation.authorized)
        self.assertTrue(delegation.error, delegation)
        self.assertIn("delegation-refused",
                      {g.code for g in witness.ready().findings})

    def test_an_unbounded_delegation_is_refused(self):
        witness = Witness(self, rows=(LEAD_ROW,), permissions=LEDGER_PATH,
                          ledger=ledger_text(expires=None))
        self.assertEqual(trusted_delegation(witness.root).rules, ())
        self.assertIn("delegation-refused",
                      {g.code for g in witness.ready().findings})

    def test_the_real_dev_declaration_stays_unenrolled(self):
        # Enrollment of the real workspace is a deferred pin-change item; this
        # card exercises an isolated witness instead.
        self.assertNotIn("permissions",
                         tomllib.loads((DEVELOPMENT / "otto.toml").read_text()))


class SelectionAndUpgradeTests(unittest.TestCase):
    """Explicit software-template selection, proved against a pinned upgrade."""

    def test_the_software_selection_is_explicit_and_carries_the_scoped_templates(self):
        bundle = templates.organisation_bundle("software")
        copies = {target for _, target in bundle.entry.copies}
        for name in MANIFESTS:
            self.assertIn(f"transitions/{name}.toml", copies)
            text = bundle.contents[f"templates/dispatch/{name}.toml"]
            self.assertIn("decision-authority", text)
        # The Foundation entry ships none of it: the software vocabulary is
        # selected explicitly, never inherited implicitly.
        foundation = templates.organisation_bundle("projects")
        self.assertNotIn("transitions/project-ready.toml",
                         {target for _, target in foundation.entry.copies})

    def test_only_an_explicit_selection_binds_the_software_reader(self):
        selection = templates.organisation_selection("software")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "projects").mkdir()
        base = ('version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n'
                '[kinds.project]\nname = "projects"\nfolder = "projects"\n')
        declaration_path = root / "otto.toml"
        declaration_path.write_text(base, encoding="utf-8")
        plain = load_workspace(root)
        self.assertIsNone(getattr(plain.config.transitions, "packaged", None))
        self.assertNotIn("software.lifecycle", load_rule_registry(plain).readers)
        declaration_path.write_text(
            base + f'[organisation]\nname = "{selection.name}"\n'
                   f'version = "{selection.version}"\nsha256 = "{selection.sha256}"\n',
            encoding="utf-8")
        selected = load_workspace(root)
        self.assertEqual(selected.config.transitions.packaged, "software")
        self.assertEqual(load_rule_registry(selected).readers["software.lifecycle"]
                         .func.__module__, "otto.software_lifecycle")

    def test_a_pinned_upgrade_moves_the_pin_and_keeps_the_scope(self):
        current = templates.organisation_bundle("software")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "projects").mkdir()
        declaration_path = root / "otto.toml"
        declaration_path.write_text(
            'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n'
            '[kinds.project]\nname = "projects"\nfolder = "projects"\n'
            f'[organisation]\nname = "{current.selection.name}"\n'
            f'version = "{current.selection.version}"\n'
            f'sha256 = "{current.selection.sha256}"\n', encoding="utf-8")
        # A pin bump that changes an inherited procedure is visible, and the
        # upgraded declaration resolves the scoped templates the new pin ships.
        landed = replace(templates._SOFTWARE_V1, version="2")
        with patch.object(templates, "ORGANISATION_CATALOGUE",
                          {**templates.ORGANISATION_CATALOGUE, "software": landed}):
            proposed = templates.organisation_bundle("software")
        self.assertEqual(proposed.selection.version, "2")
        self.assertNotEqual(proposed.selection.sha256, current.selection.sha256)
        before, after, edited = upgrade_declaration(
            root, declaration_path.read_text(), current, proposed, None)
        self.assertEqual(before.config.organisation.version, "1")
        self.assertEqual(after.config.organisation.version, "2")
        self.assertIn(b'version = "2"', edited)
        self.assertIn(proposed.selection.sha256.encode(), edited)
        declaration_path.write_text(edited.decode("utf-8"), encoding="utf-8")
        with patch.object(templates, "ORGANISATION_CATALOGUE",
                          {**templates.ORGANISATION_CATALOGUE, "software": landed}):
            upgraded = load_workspace(root)
        self.assertEqual(upgraded.config.organisation.version, "2")
        self.assertEqual(load_rule_registry(upgraded).readers["software.lifecycle"]
                         .func.__module__, "otto.software_lifecycle")
        for name in MANIFESTS:
            self.assertIn("decision-authority",
                          proposed.contents[f"templates/dispatch/{name}.toml"])

    def test_both_matched_templates_declare_the_boundary_guard(self):
        for name in MANIFESTS:
            data = tomllib.loads((DISPATCH / f"{name}.toml").read_text(encoding="utf-8"))
            self.assertEqual(data["state"]["reader"], "software.lifecycle")
            guard = next(g for g in data["guards"] if g["id"] == "decision-authority")
            self.assertEqual(guard["builtin"], "field-in")
            self.assertEqual(guard["source"],
                             f"templates/dispatch/{name}.toml#decision-authority")
            self.assertEqual(guard["inputs"]["field"], {"literal": DECISION_AUTHORITY})
            self.assertEqual(guard["inputs"]["values"], {"literal": ["", LEAD_ROLE]})


if __name__ == "__main__":
    unittest.main()
