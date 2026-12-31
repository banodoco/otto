"""LS-3 focused proof: continuous approved-work supply to the Lead.

The owner writes one **ordered** approved-project reference list in
``strategy.md`` and names its accountable writer; the supply read joins that
order to the workspace's accepted scope, current lane membership,
prerequisites, holds and custody, and resolves it against **trusted effective
authority** (``otto.permissions`` through ``otto.packs.delivery.software_lifecycle``) -- never
a ledger file the declaration does not enrol. The existing ``FEED`` check-in
word is routed as a **non-authorizing signal and ask**: ``DRAIN`` wins, an
unknown measurement authorizes nothing, and a missing, expired or revoked
delegation refuses a launch with no silent default.

The reusable software-template procedure (``guidance/workstreams/supply-the-lead``)
is then proved with an isolated replacement-removal rehearsal: one target's
local delta is removed and the packaged default resolves again, while another
target's delta is untouched -- the per-target common-base/delta and
deletability rule, with consumer adoption kept separate.
"""
import shutil
import tempfile
import unittest
from pathlib import Path

from otto.packs.boards.checkin import render_flow
from otto.config import load_skill_config, load_workspace
from otto.permissions import parse_source, rule_content_hash
from otto.skills.documents import (discover_documents, read_document,
                                   validate_documents)
from otto.packs.delivery.work_supply import ORDER_HEADING, read_order, read_supply, route_flow
from tests.dev_candidate import candidate_dev

REPO = Path(__file__).resolve().parents[1]
DEVELOPMENT = REPO / "dev"
PACKAGE = REPO
LEDGER_PATH = ".otto/permissions.toml"
FLOW = render_flow(decision="FEED", evidence="lane idle for a window",
                   ask="place the next approved reference",
                   reply_by="2027-01-10T12:00Z")

DECLARATION = """\
version = 1
[workspace]
name = "witness"
skill_namespace = "witness-"
[kinds.project]
name = "projects"
folder = "projects"
"""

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


def ledger_text(*, expires="2099-01-01T00:00:00Z", digest=None) -> str:
    """The packaged-shaped ledger carrying one explicit, bounded lead grant.

    ``expires`` is the bound the grant carries (``None`` models an explicit but
    **unbounded** grant); ``digest`` is the base-rule content hash it supersedes,
    so a stale one models a **revoked** delegation (the base rule changed after
    the grant was authored).
    """
    bound = digest or rule_content_hash(parse_source(BASE_LEDGER).rules[0])
    lines = [BASE_LEDGER, "", "[[rules]]", 'id = "lead-delegation"',
             'actor = "lead"', 'action = "*"', 'decision = "go"', 'notify = "silent"']
    if expires is not None:
        lines.append(f'expires = "{expires}"')
    lines += [f'supersedes = "lead-core"', f'supersedes_hash = "{bound}"', "revision = 1"]
    return "\n".join(lines) + "\n"


PLAN = """\
# Plan — {title}

**Project:** {title}

**Status:** {status}

**Owner:** manager-1

**Estimate:** one window

**Waiting on:** —
"""

INPUTS = """\
# Inputs — {title}

[Plan](plan.md)

## Owner decisions

{decisions}
"""


def strategy_text(*projects, writer="the owner") -> str:
    body = "\n".join(f"{index}. [{name}](projects/{name}/plan.md) — reference {index}."
                     for index, name in enumerate(projects, 1))
    return (f"# Strategy\n\n## {ORDER_HEADING}\n\n"
            f"**Accountable writer:** {writer}.\n\n{body}\n")


class Witness:
    """One isolated witness: a declaration, an order and its projects."""

    def __init__(self, test, *, projects=(("alpha", "active"),), permissions=None,
                 ledger=None, strategy=None, decisions=None):
        folder = tempfile.TemporaryDirectory()
        test.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        decisions = decisions or {}
        for name, status in projects:
            pack = self.root / "projects" / name
            pack.mkdir(parents=True)
            (pack / "plan.md").write_text(PLAN.format(title=name.title(), status=status),
                                          encoding="utf-8")
            row = decisions.get(name)
            (pack / "inputs.md").write_text(
                INPUTS.format(title=name.title(),
                              decisions=f"- [ ] {row}\n" if row else ""),
                encoding="utf-8")
            (pack / "tasks.md").write_text(f"# Tasks — {name.title()}\n", encoding="utf-8")
        if ledger is not None:
            (self.root / ".otto").mkdir()
            (self.root / LEDGER_PATH).write_text(ledger, encoding="utf-8")
        head = DECLARATION
        if permissions is not None:
            head = head.replace("version = 1\n", f'version = 1\npermissions = "{permissions}"\n', 1)
        (self.root / "otto.toml").write_text(head, encoding="utf-8")
        (self.root / "strategy.md").write_text(
            strategy if strategy is not None else strategy_text(*(n for n, _ in projects)),
            encoding="utf-8")

    def read(self):
        return read_supply(self.root)


class OrderTests(unittest.TestCase):
    """The order is read in authored order, with its accountable writer named."""

    def test_the_order_preserves_position_and_names_the_writer(self):
        writer, order = read_order(strategy_text("beta", "alpha", writer="the owner"))
        self.assertEqual(writer, "the owner.")
        self.assertEqual([(ref.position, ref.project) for ref in order],
                         [(1, "beta"), (2, "alpha")])

    def test_an_absent_section_reads_as_no_order(self):
        self.assertEqual(read_order("# Strategy\n\nNothing here.\n"), (None, ()))


class RealWorkspaceJoinTests(unittest.TestCase):
    """The real dev order joins to records, and its unenrolled ledger is inert."""

    def test_the_dev_order_joins_to_scope_lane_prerequisites_and_custody(self):
        read = read_supply(candidate_dev(self))
        self.assertEqual(read.writer.split()[0:2], ["the", "owner"])
        self.assertEqual([ref.project for ref in read.order],
                         ["organisation-templates", "software-development-template",
                          "structured-sense-checks", "unified-role-schedules"])
        first = read.candidates[0]
        self.assertEqual(first.scope, "active")
        self.assertEqual(first.lane, "lane:templates")
        self.assertEqual(first.prerequisites, ())
        self.assertTrue(first.custody)
        self.assertTrue(first.eligible)

    def test_the_dev_declaration_stays_unenrolled_and_authorizes_nothing(self):
        import tomllib

        self.assertNotIn("permissions",
                         tomllib.loads((DEVELOPMENT / "otto.toml").read_text(encoding="utf-8")))
        read = read_supply(candidate_dev(self))
        self.assertFalse(read.authorized)
        self.assertIsNone(read.authorized_candidate)
        route = route_flow(FLOW, supply=read)
        self.assertEqual(route.signal, "FEED")
        self.assertIsNone(route.placement)


class RoutingTests(unittest.TestCase):
    """FEED is a non-authorizing ask, DRAIN wins, and unknown authorizes nothing."""

    def test_feed_with_eligible_work_places_only_under_a_live_delegation(self):
        witness = Witness(self, permissions=LEDGER_PATH, ledger=ledger_text())
        read = witness.read()
        self.assertTrue(read.authorized)
        self.assertEqual(read.authorized_candidate.project, "alpha")
        route = route_flow(FLOW, supply=read)
        self.assertEqual(route.signal, "FEED")
        self.assertIn("alpha", route.ask)
        self.assertEqual(route.placement, "alpha")

    def test_feed_with_no_authorized_candidate_authorizes_nothing(self):
        # (a) An eligible reference exists, but the workspace has no enrolled
        # delegation: the ask is non-authorizing and no launch follows.
        unenrolled = Witness(self)
        self.assertTrue(unenrolled.read().eligible_candidate)
        route = route_flow(FLOW, supply=unenrolled.read())
        self.assertEqual(route.signal, "FEED")
        self.assertIsNone(route.placement)
        self.assertIn("no live", route.reason)
        # (b) The delegation is live, but the order holds no eligible reference.
        witness = Witness(self, projects=(("alpha", "done"),), permissions=LEDGER_PATH,
                          ledger=ledger_text())
        read = witness.read()
        self.assertTrue(read.authorized)
        self.assertIsNone(read.eligible_candidate)
        route = route_flow(FLOW, supply=read)
        self.assertEqual(route.signal, "FEED")
        self.assertIsNone(route.placement)
        self.assertIn("no eligible reference", route.ask)

    def test_drain_wins_over_eligible_work_and_a_live_delegation(self):
        witness = Witness(self, permissions=LEDGER_PATH, ledger=ledger_text())
        read = witness.read()
        self.assertEqual(read.authorized_candidate.project, "alpha")
        drain = render_flow(decision="DRAIN", evidence="lane complete",
                            ask="stop the lane", reply_by="2027-01-10T12:00Z")
        route = route_flow(drain, supply=read)
        self.assertEqual(route.signal, "DRAIN")
        self.assertIsNone(route.ask)
        self.assertIsNone(route.placement)

    def test_an_unknown_or_absent_measurement_authorizes_nothing(self):
        witness = Witness(self, permissions=LEDGER_PATH, ledger=ledger_text())
        read = witness.read()
        for measurement in (None, "FLOW: MAYBE | evidence=x | ask=y | reply-by=2027-01-10T12:00Z",
                            "no flow line here", {"decision": "MAYBE"}):
            with self.subTest(measurement=measurement):
                route = route_flow(measurement, supply=read)
                self.assertIsNone(route.signal)
                self.assertIsNone(route.placement)
                self.assertIn("unknown or absent", route.reason)

    def test_a_mapping_carrying_feed_is_read_as_feed(self):
        witness = Witness(self, permissions=LEDGER_PATH, ledger=ledger_text())
        route = route_flow({"decision": "FEED"}, supply=witness.read())
        self.assertEqual(route.signal, "FEED")
        self.assertEqual(route.placement, "alpha")


LEAD_HOLD = ("[actor: lead, blocks: project:alpha, status: open] Place A-1 in the "
             "current lane")
OWNER_HOLD = ("[actor: owner, blocks: project:alpha, status: open] Confirm the "
              "published scope")


class HoldJoinTests(unittest.TestCase):
    """An open decision row joins the candidate's eligibility, read the LS-2 way."""

    def test_a_lead_row_under_a_live_delegation_does_not_hold_the_project(self):
        witness = Witness(self, permissions=LEDGER_PATH, ledger=ledger_text(),
                          decisions={"alpha": LEAD_HOLD})
        candidate = witness.read().eligible_candidate
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate.holds, ())

    def test_the_same_lead_row_without_a_delegation_holds_the_project(self):
        witness = Witness(self, decisions={"alpha": LEAD_HOLD})
        candidate = witness.read().candidates[0]
        self.assertTrue(candidate.holds)
        self.assertFalse(candidate.eligible)
        self.assertIsNone(route_flow(FLOW, supply=witness.read()).placement)

    def test_an_owner_row_holds_the_project_even_under_a_delegation(self):
        witness = Witness(self, permissions=LEDGER_PATH, ledger=ledger_text(),
                          decisions={"alpha": OWNER_HOLD})
        candidate = witness.read().candidates[0]
        self.assertTrue(candidate.holds)
        self.assertFalse(candidate.eligible)


class DelegationTests(unittest.TestCase):
    """Trusted effective authority alone resolves the delegation; refusals stick."""

    def test_an_enrolled_witness_resolves_the_bounded_delegation_while_the_ledger_file_alone_does_not(self):
        enrolled = Witness(self, permissions=LEDGER_PATH, ledger=ledger_text())
        self.assertTrue(enrolled.read().authorized)
        # The same ledger file, carried but not enrolled, is inert.
        inert = Witness(self, ledger=ledger_text())
        self.assertFalse(inert.read().authorized)
        self.assertEqual(route_flow(FLOW, supply=inert.read()).placement, None)

    def test_an_absent_delegation_refuses(self):
        witness = Witness(self)
        self.assertFalse(witness.read().authorized)
        self.assertIsNone(route_flow(FLOW, supply=witness.read()).placement)

    def test_an_expired_delegation_refuses(self):
        witness = Witness(self, permissions=LEDGER_PATH,
                          ledger=ledger_text(expires="2000-01-01T00:00:00Z"))
        self.assertFalse(witness.read().authorized)
        self.assertIsNone(route_flow(FLOW, supply=witness.read()).placement)

    def test_an_unbounded_delegation_refuses(self):
        witness = Witness(self, permissions=LEDGER_PATH, ledger=ledger_text(expires=None))
        self.assertFalse(witness.read().authorized)

    def test_a_revoked_delegation_refuses_a_launch(self):
        witness = Witness(self, permissions=LEDGER_PATH, ledger=ledger_text(digest="0" * 64))
        read = witness.read()
        self.assertFalse(read.authorized)
        self.assertIsNone(route_flow(FLOW, supply=read).placement)


LOCAL_SUPPLY = """\
---
description: Replace the packaged supply procedure locally in the witness.
applies_to: leader
---

# Supply the lead with approved work

## When to use
When the witness consults its own supply body for one target.

## Outcome
The local body resolves for its target, and only that target changes.

## Inputs
The witness workspace itself.

## Procedure
Follow the local body; remove it to reveal the packaged default again.

## Completion
The local body resolved, or the packaged default resolved after removal.
"""

LOCAL_RELEASE = """\
---
description: Replace the packaged release procedure locally in the witness.
applies_to: leader
---

# Release and lane delivery

## When to use
When the witness consults its own release body for one target.

## Outcome
The second local body resolves independently of the first.

## Inputs
The witness workspace itself.

## Procedure
Follow the local release body; it is never touched by the other target.

## Completion
The local release body resolved, unchanged by the other target.
"""

REPLACEMENTS = """\
[guidance.replacements]
"otto:workstreams/supply-the-lead" = "workspace:witness:shared/workstreams/supply-the-lead"
"otto:workstreams/release-lane-delivery" = "workspace:witness:shared/workstreams/release-lane-delivery"
"""


class ReplacementRemovalRehearsalTests(unittest.TestCase):
    """Prove the placement/pause guidance is per-target replaceable and removable.

    An isolated witness declares local deltas for two targets. Removing one
    target's delta -- its file and its replacement entry -- re-runs green with
    the packaged default resolving in its place, while the other target's delta
    is untouched. Consumer adoption is a separate decision and is not taken here.
    """

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "agent/shared/workstreams").mkdir(parents=True)
        (self.root / "agent/shared/workstreams/supply-the-lead.md").write_text(
            LOCAL_SUPPLY, encoding="utf-8")
        (self.root / "agent/shared/workstreams/release-lane-delivery.md").write_text(
            LOCAL_RELEASE, encoding="utf-8")
        self.declaration = (self.root / "otto.toml")
        self.declaration.write_text(
            "version = 1\n[workspace]\nname = \"witness\"\nskill_namespace = \"witness-\"\n"
            + REPLACEMENTS, encoding="utf-8")

    def _config(self):
        return load_skill_config(self.root)

    def _effective_ids(self):
        return {doc.canonical_id for doc in discover_documents(self.root, self._config())}

    def _remove_supply_delta(self):
        (self.root / "agent/shared/workstreams/supply-the-lead.md").unlink()
        text = self.declaration.read_text(encoding="utf-8")
        self.declaration.write_text(
            "\n".join(line for line in text.splitlines()
                      if "supply-the-lead" not in line) + "\n", encoding="utf-8")

    def test_one_targets_delta_is_removable_without_touching_another(self):
        # Placed: both packaged targets resolve their local delta.
        self.assertEqual(validate_documents(self.root, self._config()), [])
        self.assertIn("workspace:witness:shared/workstreams/supply-the-lead",
                      self._effective_ids())
        self.assertIn("workspace:witness:shared/workstreams/release-lane-delivery",
                      self._effective_ids())
        self.assertEqual(
            read_document(self.root, self._config(),
                          "otto:workstreams/supply-the-lead").replaced_by,
            "workspace:witness:shared/workstreams/supply-the-lead")
        # Remove one target's delta only.
        self._remove_supply_delta()
        # Green again: the packaged default resolves for the removed target, and
        # no copied or dangling override is left behind.
        self.assertEqual(validate_documents(self.root, self._config()), [])
        ids = self._effective_ids()
        self.assertIn("otto:workstreams/supply-the-lead", ids)
        self.assertNotIn("workspace:witness:shared/workstreams/supply-the-lead", ids)
        self.assertIsNone(read_document(self.root, self._config(),
                                        "otto:workstreams/supply-the-lead").replaced_by)
        # The other target's delta is untouched and still resolves.
        self.assertIn("workspace:witness:shared/workstreams/release-lane-delivery", ids)
        self.assertEqual(
            read_document(self.root, self._config(),
                          "otto:workstreams/release-lane-delivery").replaced_by,
            "workspace:witness:shared/workstreams/release-lane-delivery")

    def test_the_packaged_placement_procedure_is_the_one_the_rehearsal_removes(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "otto.toml").write_text(
            "version = 1\n[workspace]\nname = \"plain\"\nskill_namespace = \"plain-\"\n",
            encoding="utf-8")
        base = read_document(root, load_skill_config(root),
                             "otto:workstreams/supply-the-lead")
        self.assertEqual(base.origin, "otto")
        self.assertIn("placement", base.body)
        self.assertIn("replenish", base.body.lower())


if __name__ == "__main__":
    unittest.main()
