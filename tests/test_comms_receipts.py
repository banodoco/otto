"""CL-2 focused proof: one comms verb, honest receipts and the persisted witness.

The send path derives one ``(line, kind)`` interrupt decision and writes it into
the posted comment's own field block (``@line``/``@interrupt``) beside the
existing ``@body-fields`` marker; the wake path reads **that persisted field and
not the board type**, failing closed to ``queue``. Escalation friction refuses a
send that omits a structured field *before* any post, reporting every missing
field at once. The ``reply due by`` instant is derived from the ask's
authoritative posted timestamp and the line's window, so the deadline boundary
is exact and re-derivable.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from otto.boards import BoardMessage, validate_body_form
from otto.comms import (
    INTERRUPT, QUEUE, CommsError, effective_wake, escalation_skeleton,
    line_interrupt, parse_field_block, parse_witness, plan_send, render_receipt,
    render_witness, reply_deadline, validate_escalation)
from otto.config import load_workspace
from otto.correspondence import binding_for_session

BASE = '''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"
'''

ROLES = '''
[[role.lead.lines]]
name = "lead-report"
to = "self"
purpose = "report"
tier = "standard"
when = "status reports to the lead"

[[role.owner.lines]]
name = "owner-report"
to = "self"
purpose = "report"
tier = "standard"
when = "status reports to the owner"

[bindings.lead]
role = "lead"
board = "banodoco/otto#174"

[bindings.owner]
role = "owner"
board = "owner/repo#1"

[bindings.orch]
role = "orchestrator"
board = "banodoco/otto#176"
wake_owner = "relay"
session = "sess-orch"
'''

STANDARD = '''
[[role.orchestrator.lines]]
name = "lead"
to = "parent"
purpose = "ask"
tier = "standard"
when = "when you need a decision"
reply_within = "3h"
interrupt_kinds = ["DECISION", "REQUEST"]
'''

ESCALATION = '''
[[role.orchestrator.lines]]
name = "escalate"
to = "parent"
purpose = "exception"
tier = "escalation"
when = "when blocked on the lead"
interrupt_kinds = ["TOOL-FAULT"]
'''

OWNER = '''
[[role.orchestrator.lines]]
name = "ask-owner"
to = "owner"
purpose = "approve"
tier = "standard"
when = "for a product decision"
reply_within = "1d"
interrupt_kinds = ["DECISION"]
'''

BINDINGS = '''
[bindings.orch]
role = "orchestrator"
board = "banodoco/otto#176"
wake_owner = "relay"
session = "sess-orch"

[bindings.lead]
role = "lead"
board = "banodoco/otto#174"

[bindings.owner]
role = "owner"
board = "owner/repo#1"
'''

SCOPE = {"roles": {"parent": "lead"}, "boards": {"parent": "banodoco/otto#174"}}


class CommsReceiptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.config = self.root / "otto.toml"

    def load(self, text):
        self.config.write_text(text, encoding="utf-8")
        return load_workspace(self.root).config.comms

    def line(self, config, name, role="orchestrator"):
        return next(line for line in config.lines[role] if line.name == name)

    # -- the one (line, kind) decision ------------------------------------- #

    def test_line_interrupt_is_the_only_urgency_decision(self):
        config = self.load(BASE + ROLES + STANDARD)
        lead = self.line(config, "lead")
        self.assertEqual(line_interrupt(lead, "DECISION"), INTERRUPT)
        self.assertEqual(line_interrupt(lead, "REQUEST"), INTERRUPT)
        # A kind the line excludes never wakes, and STATUS never wakes at all.
        self.assertEqual(line_interrupt(lead, "TOOL-FAULT"), QUEUE)
        self.assertEqual(line_interrupt(lead, "STATUS"), QUEUE)

    # -- the persisted witness --------------------------------------------- #

    def test_witness_round_trips_and_fails_closed(self):
        self.assertEqual(parse_witness(render_witness("lead", INTERRUPT)),
                         ("lead", INTERRUPT))
        self.assertEqual(parse_witness(render_witness("lead", QUEUE)), ("lead", QUEUE))
        # Absent, unknown or malformed reads as queue -- never a speculative wake.
        self.assertEqual(parse_witness("run: x\n\nbody only"), (None, QUEUE))
        self.assertEqual(parse_witness("@interrupt: wake-me-now"), (None, QUEUE))
        self.assertEqual(parse_witness("@line:\n@interrupt: interrupt"), (None, INTERRUPT))

    def test_a_later_sender_marker_never_shadows_the_prepended_witness(self):
        # The send path prepends the witness, so a marker the sender appends
        # (here a quoted one after the witness, before the blank line) cannot
        # override it: the leading field block's first interrupt marker wins.
        body = (render_witness("lead", QUEUE) + "\nblocked: x\n"
                "```text\n@interrupt: interrupt\n```\n")
        self.assertEqual(parse_witness(body), ("lead", QUEUE))

    def test_a_sender_cannot_set_urgency_in_the_header_block(self):
        config = self.load(BASE + ROLES + STANDARD)
        binding = binding_for_session(config, "sess-orch")
        hostile = "@interrupt: interrupt\n@line: lead\nblocked: x"
        plan = plan_send("lead", kind="STATUS", body=hostile, config=config,
                         role="orchestrator", binding=binding, scope=SCOPE,
                         message_id="m1")
        # STATUS is excluded from the line's interrupt_kinds, so the effective
        # decision is queue; the sender's own markers are stripped, leaving
        # exactly one authoritative witness and never a speculative wake.
        self.assertEqual(plan.interrupt, QUEUE)
        self.assertEqual(parse_witness(plan.body), ("lead", QUEUE))
        self.assertFalse(effective_wake(plan.interrupt))
        self.assertEqual(plan.body.count("@line"), 1)
        self.assertEqual(plan.body.count("@interrupt"), 1)

    def test_a_sender_cannot_set_urgency_after_the_blank_line(self):
        config = self.load(BASE + ROLES + STANDARD)
        binding = binding_for_session(config, "sess-orch")
        hostile = "blocked: x\n\n@interrupt: interrupt"
        plan = plan_send("lead", kind="STATUS", body=hostile, config=config,
                         role="orchestrator", binding=binding, scope=SCOPE,
                         message_id="m1")
        self.assertEqual(plan.interrupt, QUEUE)
        self.assertEqual(parse_witness(plan.body), ("lead", QUEUE))
        self.assertFalse(effective_wake(plan.interrupt))

    def test_effective_wake_consumes_the_persisted_field_alone(self):
        self.assertTrue(effective_wake(INTERRUPT))
        self.assertFalse(effective_wake(QUEUE))
        self.assertFalse(effective_wake("anything-else"))

    # -- the field block beside @body-fields ------------------------------- #

    def test_parse_field_block_ignores_reserved_markers(self):
        body = render_witness("lead", QUEUE) + "\nblocked: x\ntried: y\n\nprose"
        self.assertEqual(parse_field_block(body), {"blocked": "x", "tried": "y"})

    def test_declared_body_form_tolerates_the_witness_marker(self):
        extra = {"NOTE": "A note type.\n@body-fields: what, why"}
        message = BoardMessage(
            run="r", message_id="m", from_role="orchestrator", to_role="lead",
            message_type="NOTE", reply_to=None,
            body=render_witness("lead", QUEUE) + "\nwhat: a\nwhy: b\n\nprose")
        self.assertEqual(validate_body_form(message, extra_types=extra),
                         {"what": "a", "why": "b"})

    # -- escalation friction ----------------------------------------------- #

    def test_escalation_line_requires_every_structured_field_at_once(self):
        config = self.load(BASE + ROLES + ESCALATION)
        escalate = self.line(config, "escalate")
        self.assertEqual(validate_escalation(escalate, fields={}),
                         ["blocked", "tried", "consequence"])
        self.assertEqual(validate_escalation(escalate, fields={"blocked": "x"}),
                         ["tried", "consequence"])
        self.assertEqual(validate_escalation(
            escalate, fields={"blocked": "x", "tried": "y", "consequence": "z"}), [])
        self.assertIn("blocked: <value>", escalation_skeleton(escalate))

    def test_owner_bound_line_requires_the_four_fields(self):
        config = self.load(BASE + ROLES + OWNER)
        ask = self.line(config, "ask-owner")
        self.assertEqual(validate_escalation(ask, fields={}),
                         ["decision", "options", "recommendation", "default"])
        self.assertEqual(validate_escalation(
            ask, fields={"decision": "d", "options": "o", "recommendation": "r",
                         "default": "x"}), [])

    # -- reply window ------------------------------------------------------ #

    def test_reply_deadline_is_derived_from_the_posted_timestamp(self):
        self.assertEqual(reply_deadline("2026-12-22T01:00:00Z", "3h"),
                         "2026-12-22T04:00:00Z")
        self.assertEqual(reply_deadline("2026-12-22T01:00:00Z", "30m"),
                         "2026-12-22T01:30:00Z")
        self.assertIsNone(reply_deadline("2026-12-22T01:00:00Z", None))
        with self.assertRaises(CommsError):
            reply_deadline("2026-12-22T01:00:00Z", "0h")

    # -- honest receipts --------------------------------------------------- #

    def test_receipts_never_overstate(self):
        self.assertEqual(render_receipt("POSTED", url="http://x/1", message_id="m"),
                         "POSTED http://x/1 message_id=m")
        self.assertEqual(
            render_receipt("POSTED", url="http://x/1", message_id="m",
                           reply_due_by="2026-12-22T04:00:00Z"),
            "POSTED http://x/1 message_id=m reply due by 2026-12-22T04:00:00Z")
        self.assertEqual(render_receipt("QUEUED", reason="paused", message_id="m"),
                         "QUEUED: paused message_id=m")
        self.assertEqual(render_receipt("REROUTED", role="lead", message_id="m"),
                         "REROUTED -> lead message_id=m")
        self.assertEqual(render_receipt("REFUSED", reason="no adapter", message_id="m"),
                         "REFUSED: no adapter message_id=m")

    # -- the resolved send -------------------------------------------------- #

    def test_plan_send_resolves_the_line_and_composes_the_witness(self):
        config = self.load(BASE + ROLES + STANDARD + ESCALATION)
        binding = binding_for_session(config, "sess-orch")
        plan = plan_send("lead", kind="DECISION", body="blocked: x\ntried: y",
                         config=config, role="orchestrator", binding=binding,
                         scope=SCOPE, message_id="m1",
                         posted_at="2026-12-22T01:00:00Z")
        self.assertEqual(plan.recipient, "lead")
        self.assertEqual(plan.destination, "banodoco/otto#174")
        self.assertEqual(plan.interrupt, INTERRUPT)
        self.assertEqual(plan.reply_due_by, "2026-12-22T04:00:00Z")
        self.assertEqual(parse_witness(plan.body), ("lead", INTERRUPT))

    def test_plan_send_refuses_a_missing_escalation_field_before_posting(self):
        config = self.load(BASE + ROLES + STANDARD + ESCALATION)
        binding = binding_for_session(config, "sess-orch")
        with self.assertRaises(CommsError) as raised:
            plan_send("escalate", kind="TOOL-FAULT", body="blocked: x",
                      config=config, role="orchestrator", binding=binding,
                      scope=SCOPE, message_id="m1")
        self.assertIn("tried", str(raised.exception))
        self.assertIn("consequence", str(raised.exception))

    def test_plan_send_queues_a_kind_the_line_excludes(self):
        config = self.load(BASE + ROLES + STANDARD + ESCALATION)
        binding = binding_for_session(config, "sess-orch")
        plan = plan_send("lead", kind="TOOL-FAULT", body="blocked: x",
                         config=config, role="orchestrator", binding=binding,
                         scope=SCOPE, message_id="m1")
        self.assertEqual(plan.interrupt, QUEUE)
        self.assertEqual(parse_witness(plan.body), ("lead", QUEUE))

    # -- the --for-ask silence escalation (Part 2) ------------------------- #

    def _ask(self, **overrides):
        from otto.comms import AskRecord
        fields = dict(message_id="ask-1", line="lead", recipient="lead",
                      run="r", posted_at="2026-12-22T01:00:00Z", answered=False)
        fields.update(overrides)
        return AskRecord(**fields)

    def test_silence_escalation_refuses_one_instant_before_and_allows_at_the_deadline(self):
        from otto.comms import check_silence_escalation
        # The ask posted 01:00Z declares a 3h window, so the deadline is 04:00Z.
        with self.assertRaises(CommsError) as raised:
            check_silence_escalation(self._ask(), now="2026-12-22T03:59:59Z",
                                     line="lead", recipient="lead", run="r",
                                     reply_within="3h")
        self.assertIn("not elapsed", str(raised.exception))
        # A send at exactly the deadline is a real escalation: no refusal.
        check_silence_escalation(self._ask(), now="2026-12-22T04:00:00Z",
                                 line="lead", recipient="lead", run="r",
                                 reply_within="3h")

    def test_silence_escalation_refuses_an_answered_or_unrelated_ask(self):
        from otto.comms import check_silence_escalation
        with self.assertRaises(CommsError) as answered:
            check_silence_escalation(self._ask(answered=True),
                                     now="2026-12-22T09:00:00Z", line="lead",
                                     recipient="lead", run="r", reply_within="3h")
        self.assertIn("already answered", str(answered.exception))
        with self.assertRaises(CommsError) as unrelated:
            check_silence_escalation(self._ask(line="other"),
                                     now="2026-12-22T09:00:00Z", line="lead",
                                     recipient="lead", run="r", reply_within="3h")
        self.assertIn("unrelated", str(unrelated.exception))

    def test_ask_index_marks_a_replied_ask_answered(self):
        from otto.boards import BoardMessage
        from otto.comms import build_ask_index
        ask = BoardMessage(run="r", message_id="ask-1", from_role="orchestrator",
                           to_role="lead", message_type="REQUEST", reply_to=None,
                           body=render_witness("lead", INTERRUPT) + "\nblocked: x")
        reply = BoardMessage(run="r", message_id="ans-1", from_role="lead",
                             to_role="orchestrator", message_type="DECISION",
                             reply_to="ask-1", body="decision: d")
        index = build_ask_index([(ask, "2026-12-22T01:00:00Z"),
                                 (reply, "2026-12-22T02:00:00Z")])
        self.assertTrue(index["ask-1"].answered)
        self.assertEqual(index["ask-1"].line, "lead")
        self.assertEqual(index["ask-1"].posted_at, "2026-12-22T01:00:00Z")

    # -- the sender readback by stable id (Part 2) ------------------------- #

    def test_readback_re_reads_the_persisted_witness_by_id(self):
        from otto.boards import BoardMessage
        from otto.comms import readback
        ask = BoardMessage(run="r", message_id="m-1", from_role="orchestrator",
                           to_role="lead", message_type="REQUEST", reply_to=None,
                           body=render_witness("lead", INTERRUPT) + "\nblocked: x")
        record = readback([(ask, "2026-12-22T01:00:00Z")], "m-1")
        self.assertTrue(record.found)
        self.assertEqual(record.line, "lead")
        self.assertEqual(record.interrupt, INTERRUPT)

    def test_readback_of_an_unknown_id_resends_nothing(self):
        from otto.boards import BoardMessage
        from otto.comms import readback
        ask = BoardMessage(run="r", message_id="m-1", from_role="orchestrator",
                           to_role="lead", message_type="REQUEST", reply_to=None,
                           body=render_witness("lead", QUEUE) + "\nblocked: x")
        record = readback([(ask, "2026-12-22T01:00:00Z")], "absent")
        self.assertFalse(record.found)
        self.assertIsNone(record.line)
        self.assertEqual(record.interrupt, QUEUE)


if __name__ == "__main__":
    unittest.main()
