"""LS-6 focused proof: execute the predeclared cross-workspace oracle.

The oracle is fixed data (``tests/fixtures/ls6/oracle.toml``), declared before
it is executed and never derived from the readers it checks. Three witnesses
are executed against it:

* **otto-dev** -- the live ``dev/`` records with the source catalogue in memory.
* **astrid-dev** -- the second **real** software workspace
  (``banodoco/astrid-dev`` @ ``6641fd24``), made reproducible as a committed
  fixture derived from the real checkout (``tests/fixtures/ls6/astrid-dev/``,
  with its own ``PROVENANCE.md`` recording the source revision and the exact
  derivation). It is a named real workspace, not an unspecified fixture.
* **non-software** -- the committed ``tests/fixtures/marketing`` workspace,
  whose organisation declares no release, lane or delivery selection.

Three claims are executed, and nothing else:

1. **Identical neutral semantics.** The neutral typed-row grammar
   (``otto.views``), the supply read and ``FEED``/``DRAIN`` routing
   (``otto.packs.delivery.work_supply``, ``otto.packs.boards.checkin``) and trusted effective authority
   (``otto.packs.delivery.software_lifecycle`` over ``otto.permissions``) produce the declared
   outcome on **every** witness. ``FEED`` is a non-authorizing signal,
   ``DRAIN`` wins, an unknown measurement authorizes nothing, a missing or
   unknown actor binding is refused, and a carried but unenrolled ledger is
   inert. The routing is read twice per witness -- over the workspace's own
   supply read, where no delegation is live, and over the same read carrying
   the declared live bounded delegation -- so ``FEED`` alone authorizes
   nothing, the same ``FEED`` under live authority places the next eligible
   reference, and ``DRAIN`` wins in both.
2. **Equal software behaviour** between the two software witnesses: the
   canonical delivery guards the software organisation template dispatches are
   active on both.
3. **Absence** of that behaviour on the non-software witness: no active
   delivery guard, no delivery selection, no personal or host literal.

Limits. The oracle is declared at one recorded revision; ``dev/`` is read
live, so a later change to its records is a genuine failure here, not drift.
``astrid-dev`` is read through a committed fixture derived from the real
workspace because its own declaration delegates records to workspace-local code
pinned to a different Otto revision; the fixture records exactly which bytes
are verbatim and which are re-expressed.
"""
from __future__ import annotations

import functools
import re
import shutil
import tempfile
import tomllib
import unittest
from dataclasses import replace
from pathlib import Path

from otto import checks, permissions
from otto.packs.delivery import delivery_guards
from otto.packs.boards.checkin import FLOW_DECISIONS
from otto.config import load_workspace
from otto.packs.delivery.software_lifecycle import LEAD_ACTIONS, Delegation, bounded_delegation, trusted_delegation
from otto.views import _DECISION_BINDINGS, _open_decisions
from otto.packs.delivery.work_supply import ApprovedReference, SupplyCandidate, SupplyRead, read_order, read_supply, route_flow
from tests.dev_candidate import DEV, load_candidate_dev

REPO = Path(__file__).resolve().parents[1]
ORACLE_PATH = REPO / "tests/fixtures/ls6/oracle.toml"
ORACLE = tomllib.loads(ORACLE_PATH.read_text(encoding="utf-8"))

WITNESSES = ("otto-dev", "astrid-dev", "non-software")
SOFTWARE_WITNESSES = ("otto-dev", "astrid-dev")
NON_SOFTWARE = "non-software"
#: The clauses this module executes; the oracle declares exactly these.
EXECUTED = ("row-grammar", "supply-order", "feedback-routing", "delegation")
SOFTWARE_CLAUSES = ("software-behaviour", "non-software-literals")
DECISION_HEADING = "## Owner decisions"
LEDGER_PATH = ".otto/permissions.toml"
NONE = "none"
SELECTION_KINDS = {"release", "lane", "project"}
SELECTION_RELATIONS = {"has-lane", "includes-project"}


def witness_root(name: str) -> Path:
    return REPO / ORACLE["witnesses"][name]["root"]


def witness_text(name: str, key: str) -> str:
    return (REPO / ORACLE["witnesses"][name][key]).read_text(encoding="utf-8")


def with_probe_row(text: str, row: str) -> str:
    """One witness's own decisions document with one probe row appended.

    The row is authored at the end of the witness's own ``## Owner decisions``
    section, so the reader is executed over that workspace's real document and
    the probe is the section's last row.
    """
    lines = text.splitlines()
    start = lines.index(DECISION_HEADING)
    end = next((number for number in range(start + 1, len(lines))
                if lines[number].startswith("## ")), len(lines))
    return "\n".join([*lines[:end], "", f"- [ ] {row}", "", *lines[end:]]) + "\n"


def row_outcome(text: str, row: str):
    """The reader's outcome for one probe row: a binding, ``untyped`` or ``refused``."""
    try:
        probe = _open_decisions(with_probe_row(text, row))[-1]
    except ValueError:
        return "refused"
    if not probe.typed:
        return "untyped"
    return {"actor": probe.actor, "blocks": probe.blocks, "status": probe.status}


@functools.cache
def row_grammar(name: str) -> dict:
    text = witness_text(name, "decision_document")
    outcomes = {"bindings": list(_DECISION_BINDINGS)}
    outcomes.update({probe: row_outcome(text, row)
                     for probe, row in ORACLE["probes"]["row-grammar"].items()})
    return outcomes


@functools.cache
def supply_order(name: str) -> dict:
    """The declared order text through the reader every witness reads."""
    writer, references = read_order(ORACLE["probes"]["supply-order"]["text"])
    return {"writer": writer, "projects": [reference.project for reference in references]}


def declared_ledger(probe: str) -> str:
    """One declared ledger probe, with the declared base rule's address filled in.

    The content address is the address of the declared rule, not an expectation:
    the expectation (refused or authorized) is declared in the oracle.
    """
    probes = ORACLE["probes"]["delegation"]
    address = permissions.rule_content_hash(permissions.parse_source(probes["base_rule"]).rules[0])
    return probes["base_rule"] + "\n" + probes[probe].replace("{base_hash}", address)


def delegated_supply(name: str) -> SupplyRead:
    """The witness's own supply read carrying the declared live bounded authority.

    Anchored on the witness's own writer and order, so the delegated probes are
    routed over that workspace's read; only the delegation and the one declared
    eligible candidate are supplied.
    """
    declaration = ORACLE["probes"]["delegated-candidate"]
    rules = bounded_delegation(permissions.parse_source(declared_ledger("bounded")))
    reference = ApprovedReference(1, declaration["project"], declaration["reference"])
    candidate = SupplyCandidate(reference, declaration["project"], declaration["scope"],
                                None, (), (), declaration["custody"], True, True)
    return replace(read_supply(witness_root(name)), candidates=(candidate,),
                   delegation=Delegation(rules=rules, error=None))


@functools.cache
def feedback_routing(name: str) -> dict:
    """Each declared measurement routed over the witness's own supply read."""
    supply = read_supply(witness_root(name))
    declared = ORACLE["probes"]["feedback-routing"]
    outcomes = {"words": list(FLOW_DECISIONS)}

    def route(line, read):
        outcome = route_flow(line, supply=read)
        return {"signal": outcome.signal or NONE, "placement": outcome.placement or NONE}

    for probe in ("feed", "drain", "unknown"):
        outcomes[probe] = route(declared[probe], supply)
    for probe, word in (("feed_delegated", "feed"), ("drain_delegated", "drain")):
        outcomes[probe] = route(declared[word], delegated_supply(name))
    return outcomes


def carried_ledger_outcome(name: str) -> str:
    """The declared ledger carried beside the witness's own declaration.

    The file is written and the declaration is not enrolled, so the reader must
    resolve the packaged defaults and never this file.
    """
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        shutil.copyfile(witness_root(name) / "otto.toml", root / "otto.toml")
        (root / ".otto").mkdir()
        declared = ORACLE["probes"]["delegation"]["carried"]
        (root / LEDGER_PATH).write_text(declared, encoding="utf-8")
        delegation = trusted_delegation(root)
    return "inert" if not delegation.authorized and delegation.error is None else "live"


@functools.cache
def trusted_authority(name: str) -> dict:
    """The declared grant probes, then the witness's own carried ledger."""
    outcomes = {"declared_actions": list(LEAD_ACTIONS)}
    for probe in ("absent_grant", "expired", "unbounded", "revoked", "bounded"):
        try:
            # A grant bound to a hash the base rule does not have is refused
            # where it is parsed, so the refusal is read there too.
            rules = bounded_delegation(permissions.parse_source(declared_ledger(probe)))
        except permissions.PermissionError:
            rules = ()
        outcomes[probe] = "authorized" if rules else "refused"
    outcomes["carried_unenrolled"] = carried_ledger_outcome(name)
    return outcomes


@functools.cache
def semantics(name: str) -> dict:
    """Every neutral clause's outcome on one witness."""
    return {"row-grammar": row_grammar(name),
            "supply-order": supply_order(name),
            "feedback-routing": feedback_routing(name),
            "delegation": trusted_authority(name)}


@functools.cache
def software_behaviour(name: str) -> dict:
    """The canonical software behaviour one witness dispatches, or its absence."""
    declared = set(ORACLE["software"]["checks"])
    root = witness_root(name)
    workspace = load_candidate_dev() if root == DEV else load_workspace(root)
    return {
        "delivery_selected": delivery_guards.delivery_selected(workspace),
        "selection_problem": delivery_guards._selection_problem(workspace) or NONE,
        "checks": [entry.id for entry in checks.workspace_registry(workspace)
                   if entry.id in declared],
        "selection_kinds": sorted({kind.name for kind in workspace.record_kinds}
                                  & SELECTION_KINDS),
        "selection_relations": sorted({rule["name"] for rule in workspace.relation_kinds}
                                      & SELECTION_RELATIONS),
    }


@functools.cache
def content(name: str) -> dict:
    """What one real workspace authors on the surfaces the clauses read."""
    declared = ORACLE["witnesses"][name]["content"]
    writer, references = read_order(witness_text(name, "strategy"))
    rows = _open_decisions(witness_text(name, "decision_document"))
    return {
        "order_section": writer is not None,
        "order_writer_contains": [fragment for fragment in declared["order_writer_contains"]
                                  if writer is not None and fragment in writer],
        "order_projects": [reference.project for reference in references],
        "decision_rows": len(rows),
        "decision_rows_typed": sum(1 for row in rows if row.typed),
        "carries_ledger": (witness_root(name) / LEDGER_PATH).is_file(),
    }


@functools.cache
def literal_hits(name: str) -> tuple:
    """Every personal or host literal the witness carries, over its whole tree."""
    forbidden = ORACLE["literals"]["forbidden"]
    patterns = [re.compile(pattern) for pattern in ORACLE["literals"]["patterns"]]
    hits = []
    for path in sorted(witness_root(name).rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace").lower()
        for token in forbidden:
            if token in text:
                hits.append(f"{path.relative_to(REPO)}: {token}")
        hits.extend(f"{path.relative_to(REPO)}: {pattern.pattern}"
                    for pattern in patterns if pattern.search(text))
    return tuple(hits)


class OracleDeclarationTests(unittest.TestCase):
    """The oracle is fixed, committed data, declared before it is executed."""

    def test_the_oracle_is_committed_data_declared_before_execution(self):
        self.assertTrue(ORACLE_PATH.is_file(), ORACLE_PATH)
        self.assertEqual(ORACLE_PATH.relative_to(REPO).as_posix(),
                         "tests/fixtures/ls6/oracle.toml")
        self.assertTrue(ORACLE["declared_before_execution"])
        self.assertRegex(ORACLE["declared_against"], r"^banodoco/otto@[0-9a-f]{40}$")

    def test_the_declared_clauses_are_exactly_the_executed_clauses(self):
        self.assertEqual(set(ORACLE["clauses"]), set(EXECUTED) | set(SOFTWARE_CLAUSES))

    def test_every_witness_is_a_committed_workspace_inside_this_repository(self):
        self.assertEqual(set(ORACLE["witnesses"]), set(WITNESSES))
        for name in WITNESSES:
            with self.subTest(witness=name):
                root = witness_root(name)
                self.assertTrue(root.is_dir(), root)
                self.assertTrue(root.resolve().is_relative_to(REPO.resolve()), root)
                self.assertTrue((root / "otto.toml").is_file(), root)
        self.assertEqual(len({witness_root(name) for name in WITNESSES}), len(WITNESSES))


class NeutralSemanticsTests(unittest.TestCase):
    """The declared neutral semantics hold identically on every witness."""

    def test_every_witness_matches_the_declared_semantics(self):
        for name in WITNESSES:
            for clause, observed in semantics(name).items():
                with self.subTest(witness=name, clause=clause):
                    self.assertEqual(observed, ORACLE["semantics"][clause])

    def test_the_software_witnesses_agree_on_every_neutral_clause(self):
        self.assertEqual(semantics("otto-dev"), semantics("astrid-dev"))

    def test_the_non_software_witness_reads_the_same_neutral_semantics(self):
        self.assertEqual(semantics("otto-dev"), semantics(NON_SOFTWARE))


class SoftwareBehaviourTests(unittest.TestCase):
    """Equal software behaviour between the software witnesses, absent outside."""

    def test_both_software_witnesses_show_the_declared_active_behaviour(self):
        for name in SOFTWARE_WITNESSES:
            with self.subTest(witness=name):
                self.assertEqual(software_behaviour(name), ORACLE["software"]["active"])

    def test_the_non_software_witness_shows_no_active_software_behaviour(self):
        self.assertEqual(software_behaviour(NON_SOFTWARE), ORACLE["software"]["inactive"])


class NonSoftwareLiteralTests(unittest.TestCase):
    """The non-software witness carries no personal or host literal."""

    def test_the_non_software_witness_carries_none(self):
        self.assertEqual(literal_hits(NON_SOFTWARE), ())


class WitnessContentTests(unittest.TestCase):
    """Each witness authors what the oracle declares for it."""

    def test_each_witness_matches_its_declared_content(self):
        for name in WITNESSES:
            with self.subTest(witness=name):
                self.assertEqual(content(name),
                                 ORACLE["witnesses"][name]["content"])


if __name__ == "__main__":
    unittest.main()
