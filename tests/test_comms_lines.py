"""CL-1 focused proof: the declared line policy and its assignment bindings.

``templates/hub/declarations.toml`` gains ``[[role.<abstract_role>.lines]]``
policy fields and the workspace carries the concrete facts as
``[bindings.<assignment>]``. The loader refuses a role that is unbound, a role
bound by no assignment, an unknown ``to``, a fourth tier, a missing or empty
``when``, a missing or zero ``reply_within`` on a ``standard`` line that expects
an answer, an unknown or empty ``interrupt_kinds``, ``wake_owner`` on a line, a
duplicate line name, and an unknown or missing ``purpose`` — all at
instantiation, never at send time. A workspace that declares neither table keeps
today's behaviour exactly.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from otto.config import load_workspace
from otto.ids import LocatedError
from otto.packs.boards.correspondence import CorrespondenceError, Recipient, binding_for_session, resolve_declared_line

BASE = '''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"
'''

LINE = '''
[[role.orchestrator.lines]]
name = "lead"
to = "self"
purpose = "ask"
tier = "standard"
when = "when you need a decision"
reply_within = "3h"
interrupt_kinds = ["DECISION", "REQUEST"]
'''

BINDING = '''
[bindings.boards-hosts-orchestrator]
role = "orchestrator"
board = "banodoco/otto#176"
wake_owner = "relay"
'''

GOOD = BASE + LINE + BINDING


class CommsLinesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.config = self.root / "otto.toml"

    def load(self, text):
        self.config.write_text(text, encoding="utf-8")
        return load_workspace(self.root)

    def at(self, text, needle, *, occurrence=1):
        found = [number for number, line in enumerate(text.splitlines(), 1)
                 if needle in line]
        if len(found) < occurrence:
            raise AssertionError(f"{needle!r} occurrence {occurrence} not found")
        return found[occurrence - 1]

    def refuse(self, text, needle, message, *, occurrence=1):
        with self.assertRaises(LocatedError) as raised:
            self.load(text)
        line = self.at(text, needle, occurrence=occurrence)
        self.assertEqual(str(raised.exception), f"otto.toml:{line}: {message}")
        return raised.exception

    # -- acceptance -------------------------------------------------------- #

    def test_a_declared_line_and_its_binding_load(self):
        workspace = self.load(GOOD)
        lines = workspace.config.comms.lines["orchestrator"]
        self.assertEqual(len(lines), 1)
        self.assertEqual((lines[0].name, lines[0].to, lines[0].purpose),
                         ("lead", "self", "ask"))
        self.assertEqual((lines[0].tier, lines[0].when, lines[0].reply_within),
                         ("standard", "when you need a decision", "3h"))
        self.assertEqual(lines[0].interrupt_kinds, ("DECISION", "REQUEST"))
        binding = workspace.config.comms.bindings["boards-hosts-orchestrator"]
        self.assertEqual((binding.role, binding.board, binding.wake_owner),
                         ("orchestrator", "banodoco/otto#176", "relay"))

    def test_a_workspace_that_declares_nothing_keeps_today_behaviour(self):
        workspace = self.load(BASE)
        self.assertEqual(dict(workspace.config.comms.lines), {})
        self.assertEqual(dict(workspace.config.comms.bindings), {})

    def test_one_abstract_role_may_be_bound_twice_on_two_boards(self):
        text = BASE + '''
[[role.manager.lines]]
name = "lane"
to = "self"
purpose = "report"
tier = "standard"
when = "a check-in"
reply_within = "3h"

[bindings.lane-a]
role = "manager"
board = "banodoco/otto#130"

[bindings.lane-b]
role = "manager"
board = "banodoco/otto#176"
'''
        workspace = self.load(text)
        self.assertEqual(set(workspace.config.comms.bindings), {"lane-a", "lane-b"})
        self.assertEqual(workspace.config.comms.bindings["lane-b"].role, "manager")

    def test_a_manual_wake_owner_binding_loads(self):
        workspace = self.load(GOOD.replace('"relay"', '"manual"'))
        self.assertEqual(workspace.config.comms.bindings["boards-hosts-orchestrator"].wake_owner,
                         "manual")

    # -- refusals ---------------------------------------------------------- #

    def test_an_unbound_role_is_refused(self):
        self.refuse(BASE + LINE, "[[role.orchestrator.lines]]",
                    "role 'orchestrator' declares lines but no assignment binds it")

    def test_a_binding_naming_an_unknown_role_is_refused(self):
        self.refuse(GOOD.replace('role = "orchestrator"', 'role = "chief"'),
                    'role = "chief"',
                    "assignment 'boards-hosts-orchestrator' names unknown role 'chief'; "
                    "declare it as [role.<name>] or fix the name")

    def test_an_unknown_to_is_refused(self):
        self.refuse(GOOD.replace('to = "self"', 'to = "nobody"'), 'to = "nobody"',
                    "unknown recipient 'nobody'; expected a declared role or a "
                    "relative term (self, parent, peer:<name>)")

    def test_a_fourth_tier_is_refused(self):
        self.refuse(GOOD.replace('tier = "standard"', 'tier = "urgent"'), 'tier = "urgent"',
                    "unknown tier 'urgent'; expected one of standard, peer, escalation")

    def test_an_empty_when_is_refused(self):
        self.refuse(GOOD.replace('when = "when you need a decision"', 'when = ""'),
                    'when = ""', "role.orchestrator.lines.when must be a nonempty string")

    def test_a_missing_reply_within_on_a_standard_ask_is_refused(self):
        self.refuse(GOOD.replace('reply_within = "3h"\n', ''),
                    "[[role.orchestrator.lines]]",
                    "a standard 'ask' line expects an answer: declare a "
                    "machine-readable reply_within")
    def test_a_zero_reply_within_is_refused(self):
        self.refuse(GOOD.replace('reply_within = "3h"', 'reply_within = "0h"'),
                    'reply_within = "0h"',
                    "reply_within must be a duration such as '3h' or '30m'")

    def test_an_unknown_interrupt_kind_is_refused(self):
        self.refuse(GOOD.replace('"DECISION", "REQUEST"', '"DECISION", "GOSSIP"'),
                    'interrupt_kinds',
                    "unknown interrupt kind 'GOSSIP'; expected one of "
                    "DECISION, REQUEST, RULING, ANSWER, BLOCKED, TOOL-FAULT, NACK")

    def test_an_empty_interrupt_kinds_is_refused(self):
        self.refuse(GOOD.replace('["DECISION", "REQUEST"]', '[]'),
                    'interrupt_kinds = []',
                    "role.orchestrator.lines.interrupt_kinds must name at least one kind")

    def test_wake_owner_on_a_line_is_refused(self):
        self.refuse(GOOD.replace('purpose = "ask"', 'purpose = "ask"\nwake_owner = "relay"'),
                    'wake_owner = "relay"',
                    "wake_owner is an instance fact: declare it on the assignment "
                    "binding, never on a line")

    def test_a_duplicate_line_name_is_refused(self):
        text = BASE + '''
[[role.orchestrator.lines]]
name = "lead"
to = "self"
purpose = "report"
tier = "standard"
when = "first"
reply_within = "3h"

[[role.orchestrator.lines]]
name = "lead"
to = "self"
purpose = "report"
tier = "standard"
when = "second"
reply_within = "3h"

[bindings.b]
role = "orchestrator"
'''
        self.refuse(text, 'name = "lead"',
                    "duplicate line name 'lead' for role 'orchestrator'", occurrence=2)

    def test_an_unknown_purpose_is_refused(self):
        self.refuse(GOOD.replace('purpose = "ask"', 'purpose = "gossip"'),
                    'purpose = "gossip"',
                    "unknown purpose 'gossip'; expected one of report, ask, coordinate, "
                    "exception, approve")

    def test_an_assignment_binding_two_roles_is_refused(self):
        self.refuse(GOOD.replace('role = "orchestrator"', 'role = ["orchestrator", "chief"]'),
                    'role = ["orchestrator", "chief"]',
                    "assignment 'boards-hosts-orchestrator' binds exactly one abstract "
                    "role, named as one string")

    def test_an_unknown_wake_owner_on_a_binding_is_refused(self):
        self.refuse(GOOD.replace('wake_owner = "relay"', 'wake_owner = "otto"'),
                    'wake_owner = "otto"',
                    "unknown wake_owner 'otto'; expected one of relay, controller, manual")


RESOLVER = '''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"

[[role.lead.lines]]
name = "self-report"
to = "self"
purpose = "report"
tier = "standard"
when = "a check-in"
reply_within = "3h"

[[role.ops.lines]]
name = "self-report"
to = "self"
purpose = "report"
tier = "standard"
when = "a check-in"
reply_within = "3h"

[[role.orchestrator.lines]]
name = "lead"
to = "parent"
purpose = "ask"
tier = "standard"
when = "when you need a decision"
reply_within = "3h"
interrupt_kinds = ["DECISION", "REQUEST"]

[[role.orchestrator.lines]]
name = "ops"
to = "peer:ops"
purpose = "ask"
tier = "standard"
when = "when operations must know"
reply_within = "3h"

[bindings.orch]
role = "orchestrator"
board = "banodoco/otto#176"
session = "orch-session"

[bindings.lead]
role = "lead"
board = "banodoco/otto#174"
session = "lead-session"

[bindings.ops]
role = "ops"
board = "banodoco/otto#130"
session = "ops-session"
'''

SCOPE = {"roles": {"parent": "lead", "peer:ops": "ops"}}


class CommsResolutionTests(unittest.TestCase):
    """CL-1 part 2: the declared lines resolve over the bindings, loudly."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.config = self.root / "otto.toml"

    def comms(self, text):
        self.config.write_text(text, encoding="utf-8")
        return load_workspace(self.root).config.comms

    def test_a_declared_line_resolves_to_one_recipient_and_destination(self):
        comms = self.comms(RESOLVER)
        resolved = resolve_declared_line("lead", config=comms,
                                         role="orchestrator", scope=SCOPE)
        self.assertEqual((resolved.recipient, resolved.destination),
                         ("lead", "banodoco/otto#174"))
        self.assertEqual((resolved.name, resolved.purpose, resolved.tier),
                         ("lead", "ask", "standard"))
        self.assertEqual(resolved.reply_within, "3h")
        self.assertEqual(resolved.interrupt_kinds, ("DECISION", "REQUEST"))

    def test_two_lines_of_one_purpose_resolve_to_their_own_targets(self):
        comms = self.comms(RESOLVER)
        lead = resolve_declared_line("lead", config=comms,
                                     role="orchestrator", scope=SCOPE)
        ops = resolve_declared_line("ops", config=comms,
                                    role="orchestrator", scope=SCOPE)
        self.assertEqual((lead.recipient, ops.recipient), ("lead", "ops"))
        self.assertNotEqual(lead.destination, ops.destination)

    def test_an_out_of_scope_selected_name_is_refused_before_resolution(self):
        comms = self.comms(RESOLVER)
        with self.assertRaises(CorrespondenceError) as raised:
            resolve_declared_line("nope", config=comms,
                                  role="orchestrator", scope=SCOPE)
        self.assertIn("declares no line 'nope'", str(raised.exception))

    def test_a_governed_scope_is_enforced(self):
        comms = self.comms(RESOLVER.replace(
            'role = "orchestrator"\nboard = "banodoco/otto#176"\nsession = "orch-session"',
            'role = "orchestrator"\nboard = "banodoco/otto#176"\n'
            'session = "orch-session"\ngoverns = ["banodoco/otto#130"]'))
        with self.assertRaises(CorrespondenceError) as raised:
            resolve_declared_line("lead", config=comms, role="orchestrator",
                                  binding=comms.bindings["orch"], scope=SCOPE)
        self.assertIn("outside the sender's governed boards", str(raised.exception))

    def test_a_recipient_role_binding_no_board_is_refused(self):
        text = RESOLVER.replace(
            '[bindings.ops]\nrole = "ops"\nboard = "banodoco/otto#130"\n'
            'session = "ops-session"',
            '[bindings.ops]\nrole = "ops"\nsession = "ops-session"')
        comms = self.comms(text)
        with self.assertRaises(CorrespondenceError) as raised:
            resolve_declared_line("ops", config=comms,
                                  role="orchestrator", scope=SCOPE)
        self.assertIn("binds to no board", str(raised.exception))

    def test_a_recipient_role_binding_two_boards_is_refused(self):
        text = RESOLVER + '''
[bindings.lead-b]
role = "lead"
board = "banodoco/otto#999"
session = "lead-b-session"
'''
        comms = self.comms(text)
        with self.assertRaises(CorrespondenceError) as raised:
            resolve_declared_line("lead", config=comms,
                                  role="orchestrator", scope=SCOPE)
        self.assertIn("binds to 2 boards", str(raised.exception))

    def test_a_declared_to_that_disagrees_with_the_resolver_is_refused(self):
        comms = self.comms(RESOLVER)
        with self.assertRaises(CorrespondenceError) as raised:
            resolve_declared_line(
                "lead", config=comms, role="orchestrator",
                scope={**SCOPE, "boards": {"own": "banodoco/otto#999"}},
                candidates=(Recipient("parent", "own"),))
        self.assertIn("but the resolver derives", str(raised.exception))

    def test_a_session_resolves_to_exactly_one_binding(self):
        comms = self.comms(RESOLVER)
        self.assertEqual(binding_for_session(comms, "orch-session").assignment, "orch")
        with self.assertRaises(CorrespondenceError) as raised:
            binding_for_session(comms, "missing-session")
        self.assertIn("0 assignments", str(raised.exception))

    def test_a_session_naming_two_assignments_is_refused(self):
        text = RESOLVER + '''
[bindings.orch-b]
role = "orchestrator"
board = "banodoco/otto#177"
session = "orch-session"
'''
        comms = self.comms(text)
        with self.assertRaises(CorrespondenceError) as raised:
            binding_for_session(comms, "orch-session")
        self.assertIn("2 assignments", str(raised.exception))

    def test_the_delivery_template_references_the_hub_line_policy(self):
        package = Path(__file__).resolve().parent.parent
        delivery = (package / "templates/delivery/declarations.toml").read_text(
            encoding="utf-8")
        self.assertIn("templates/hub/declarations.toml", delivery)
        self.assertIn("BY REFERENCE", delivery)



if __name__ == "__main__":
    unittest.main()
