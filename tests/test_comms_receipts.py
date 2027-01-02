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

import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from otto import effects
from otto.packs.boards import boards
from otto.packs.boards.boards import BoardMessage, DeliveryOutcome, NoBoardAdapter, RecipientState, validate_body_form, wake_decision
from otto.packs.boards.checkin import lint_flow_lines, parse_checkin, parse_flow, render_flow
from otto.packs.boards.comms import GATE_CLEARED, GATE_PENDING, GATE_UNKNOWN, INTERRUPT, QUEUE, CommsError, checkin_preface_end, effective_wake, escalation_skeleton, evaluate_gate, evaluate_recorded_gates, gate_report, line_interrupt, lint_authored_checkin, lint_authored_request, parse_field_block, parse_witness, plan_checkin, plan_dive_record, plan_send, recorded_gates_for, render_checkin, render_receipt, render_witness, reply_deadline, require_log_home, strip_redundant_checkin_line, validate_escalation
from otto.config import load_workspace
from otto.packs.boards.correspondence import BLOCKED, LineResolution, binding_for_session, reroute_chain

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

    def test_parse_field_block_reads_past_a_check_in_preface(self):
        # RM#22: the terminal check-in line, with the ``subagents:`` count and its
        # bullets beside it, may stand as the post's own first paragraph.
        line = ("check-in: ok | slot=s@2027-01-01T13:16:00Z | did=3 | blocked=0 | ack=none"
                " | next=2027-01-01T13:46Z")
        envelope = ("run: r19-portable-generation\nmessage_id: m-1\nfrom: alpha-orchestrator\n"
                    "from_session: i-0eb4\nto: otto-lead\ntype: STATUS")
        prefaces = (f"{line}\nsubagents: 0",
                    f"{line}\nsubagents: 2\n- role=worker-a session=i-1\n- role=worker-b session=i-2")
        for preface in prefaces:
            with self.subTest(preface=preface):
                self.assertEqual(
                    parse_field_block(f"{preface}\n\n{envelope}\n\nRIGHT: nothing held."),
                    {"run": "r19-portable-generation", "message_id": "m-1",
                     "from": "alpha-orchestrator", "from_session": "i-0eb4",
                     "to": "otto-lead", "type": "STATUS"})

    def test_parse_field_block_reads_only_the_paragraph_after_a_check_in_preface(self):
        line = ("check-in: ok | slot=s@2027-01-01T13:16:00Z | did=3 | blocked=0 | ack=none"
                " | next=2027-01-01T13:46Z")
        # Ordinary prose after the preface carries no envelope, and the block still
        # ends at the blank line that opened it: a later paragraph's fields are never read.
        self.assertEqual(parse_field_block(f"{line}\nsubagents: 0\n\nnothing to report\n\nblocked: x"), {})

    def test_parse_field_block_reads_a_contiguous_check_in_envelope(self):
        # The live shape of banodoco/otto#590#issuecomment-8279297608: the terminal
        # check-in line, its ``subagents:`` count and the envelope share ONE paragraph,
        # with no blank line before ``from:``, so that paragraph *is* the envelope.
        line = ("check-in: ok | slot=s@2027-01-01T13:16:00Z | did=3 | blocked=0 | ack=none"
                " | next=2027-01-01T13:46Z")
        body = (f"{line}\nsubagents: 2\n- role=worker-a session=i-1\nrun: r19-portable-generation\n"
                "message_id: m-1\nfrom: alpha-orchestrator\nfrom_session: i-0eb4\nto: otto-lead\n"
                "type: STATUS\n\nRIGHT: nothing held.")
        self.assertEqual(checkin_preface_end(body), 0)
        fields = parse_field_block(body)
        self.assertEqual({name: fields[name] for name in ("run", "message_id", "from", "from_session",
                                                          "to", "type")},
                         {"run": "r19-portable-generation", "message_id": "m-1",
                          "from": "alpha-orchestrator", "from_session": "i-0eb4",
                          "to": "otto-lead", "type": "STATUS"})
        self.assertNotIn("RIGHT", fields)

    def test_parse_field_block_skips_a_run_of_blank_lines_after_a_preface(self):
        line = ("check-in: ok | slot=s@2027-01-01T13:16:00Z | did=3 | blocked=0 | ack=none"
                " | next=2027-01-01T13:46Z")
        envelope = ("run: r19-portable-generation\nmessage_id: m-1\nfrom: alpha-orchestrator\n"
                    "to: otto-lead\ntype: STATUS")
        expected = {"run": "r19-portable-generation", "message_id": "m-1",
                    "from": "alpha-orchestrator", "to": "otto-lead", "type": "STATUS"}
        for gap in ("\n\n", "\n\n\n", "\n \n\t\n"):
            with self.subTest(gap=gap):
                self.assertEqual(parse_field_block(f"{line}\nsubagents: 0{gap}{envelope}{gap}prose"),
                                 expected)
        # Nothing but blank lines after the preface: no envelope to open, so the block
        # is read from the top exactly as an unprefaced post reads it.
        self.assertEqual(checkin_preface_end(f"{line}\nsubagents: 0\n\n\n"), 0)
        self.assertEqual(parse_field_block(f"{line}\nsubagents: 0\n\n\n"),
                         {"check-in": "ok | slot=s@2027-01-01T13:16:00Z | did=3 | blocked=0"
                                      " | ack=none | next=2027-01-01T13:46Z", "subagents": "0"})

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
        from otto.packs.boards.comms import AskRecord
        fields = dict(message_id="ask-1", line="lead", recipient="lead",
                      run="r", posted_at="2026-12-22T01:00:00Z", answered=False)
        fields.update(overrides)
        return AskRecord(**fields)

    def test_silence_escalation_refuses_one_instant_before_and_allows_at_the_deadline(self):
        from otto.packs.boards.comms import check_silence_escalation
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
        from otto.packs.boards.comms import check_silence_escalation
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
        from otto.packs.boards.boards import BoardMessage
        from otto.packs.boards.comms import build_ask_index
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
        from otto.packs.boards.boards import BoardMessage
        from otto.packs.boards.comms import readback
        ask = BoardMessage(run="r", message_id="m-1", from_role="orchestrator",
                           to_role="lead", message_type="REQUEST", reply_to=None,
                           body=render_witness("lead", INTERRUPT) + "\nblocked: x")
        record = readback([(ask, "2026-12-22T01:00:00Z")], "m-1")
        self.assertTrue(record.found)
        self.assertEqual(record.line, "lead")
        self.assertEqual(record.interrupt, INTERRUPT)

    def test_readback_of_an_unknown_id_resends_nothing(self):
        from otto.packs.boards.boards import BoardMessage
        from otto.packs.boards.comms import readback
        ask = BoardMessage(run="r", message_id="m-1", from_role="orchestrator",
                           to_role="lead", message_type="REQUEST", reply_to=None,
                           body=render_witness("lead", QUEUE) + "\nblocked: x")
        record = readback([(ask, "2026-12-22T01:00:00Z")], "absent")
        self.assertFalse(record.found)
        self.assertIsNone(record.line)
        self.assertEqual(record.interrupt, QUEUE)


class RecipientReceiptMatrixTests(unittest.TestCase):
    """CL-2: the recipient-state receipt matrix and the forwarded escalation.

    ``wake_decision`` may only **downgrade** an interrupt to a queued delivery:
    a paused recipient and a live-but-not-wakeable holder are queued, an
    ``UNKNOWN`` observation posts but never speculatively wakes, and a
    ``completed`` holder is not wakeable. NoBoardAdapter reports ``unsupported``
    rather than looking sent, and an escalation forwarded to the owner through
    the loop-free chain still needs all four owner fields."""

    def test_a_live_recipient_may_be_woken(self):
        self.assertEqual(wake_decision(RecipientState("running"))[0], True)
        self.assertEqual(wake_decision(RecipientState("active"))[0], True)

    def test_paused_and_completed_holders_are_never_woken(self):
        for state in ("paused", "completed", "STOPPED_WAKEABLE"):
            wake, reason = wake_decision(RecipientState(state))
            self.assertFalse(wake, state)
            self.assertIn("not wakeable", reason)

    def test_unknown_posts_but_never_speculatively_wakes(self):
        wake, reason = wake_decision(RecipientState("UNKNOWN", age_seconds=125))
        self.assertFalse(wake)
        self.assertIn("UNKNOWN @2m", reason)
        self.assertIn("no speculative wake", reason)

    def test_no_board_adapter_is_unsupported_and_never_looks_sent(self):
        self.assertEqual(NoBoardAdapter().deliver(()),
                         DeliveryOutcome("unsupported",
                                         reason="no board adapter is configured"))

    def test_a_forwarded_escalation_still_needs_the_owner_fields(self):
        # The lead is paused, so the escalation is forwarded to the owner via the
        # loop-free chain; the owner's four fields are still required, reported
        # beside the three escalation fields in one refusal.
        chain = reroute_chain("lead", lead_of={"lead": "owner"})
        self.assertEqual(chain, ("lead", "owner", "chairman", BLOCKED))
        forwarded = LineResolution(
            name="escalate", purpose="exception", tier="escalation",
            recipient="owner", destination="owner/repo#1", reply_within=None,
            interrupt_kinds=("TOOL-FAULT",))
        self.assertEqual(validate_escalation(forwarded, fields={}),
                         ["blocked", "tried", "consequence", "decision",
                          "options", "recommendation", "default"])


class _FakeResponse:
    def __init__(self, status, payload):
        self.status = status
        self._payload = json.dumps(payload).encode()

    def read(self):
        return self._payload


class SendStoreReplayTests(unittest.TestCase):
    """CL-2: a replayed ``message_id`` posts once, so the wake path wakes once.

    ``OTTO_BOARD_SEND_STORE`` is the operation authority: one ``message_id`` is
    one operation, so a re-issued id never creates a second comment. The single
    persisted ``@line``/``@interrupt`` witness is therefore the only decision the
    wake path can read -- a replay adds no second post and no second wake."""

    REPO = "example/replay"
    ISSUE = 7

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.comments = []
        self.posts = 0
        self.next_comment = 500
        env = patch.dict(os.environ, {
            "OTTO_BOARD_SEND_STORE": str(self.root / "shared-send.sqlite"),
            "OTTO_BOARD_POSTER": "fixture-poster",
            "GH_TOKEN": "fixture-token"})
        env.start()
        self.addCleanup(env.stop)
        transport = patch.object(effects.http.client, "HTTPSConnection",
                                 side_effect=self._connection)
        transport.start()
        self.addCleanup(transport.stop)

    def _connection(self, host, timeout):
        test = self

        class HTTPS:
            def request(self, method, endpoint, body=None, headers=None):
                status, payload = test._respond(
                    method, endpoint, json.loads(body) if body else None)
                self._response = _FakeResponse(status, payload)

            def getresponse(self):
                return self._response

            def close(self):
                pass

        return HTTPS()

    def _respond(self, method, endpoint, payload):
        path, _, query = endpoint.partition("?")
        repo, issue = self.REPO, self.ISSUE
        if method == "GET":
            if path == "/user":
                return 200, {"login": "fixture-poster"}
            if path == f"/repos/{repo}/issues/{issue}":
                return 200, {"number": issue, "id": 9007, "body": "Board root",
                             "title": "Board", "labels": [],
                             "comments": len(self.comments),
                             "repository_url": f"https://api.github.com/repos/{repo}",
                             "html_url": f"https://github.com/{repo}/issues/{issue}",
                             "user": {"login": "fixture-poster"}}
            if path == f"/repos/{repo}/issues/{issue}/comments":
                page = 1
                for pair in query.split("&"):
                    if pair.startswith("page="):
                        page = int(pair.split("=")[1])
                return 200, self.comments[100 * (page - 1):100 * page]
            parts = path.rsplit("/", 1)
            if len(parts) == 2 and parts[0] in (
                    f"/repos/{repo}/issues/comments",
                    f"/repos/{repo}/issues/{issue}/comments"):
                native = int(parts[1])
                for item in self.comments:
                    if item["id"] == native:
                        return 200, dict(item)
                return 404, {}
            raise AssertionError(f"unexpected GET {endpoint}")
        self.assertEqual(method, "POST")
        self.assertEqual(path, f"/repos/{repo}/issues/{issue}/comments")
        self.posts += 1
        item = {"id": self.next_comment, "body": payload["body"],
                "user": {"login": "fixture-poster"},
                "html_url": f"https://github.com/{repo}/issues/{issue}"
                            f"#issuecomment-{self.next_comment}",
                "issue_url": f"https://api.github.com/repos/{repo}/issues/{issue}",
                "created_at": "2026-12-22T01:00:00Z",
                "updated_at": "2026-12-22T01:00:00Z"}
        self.next_comment += 1
        self.comments.append(item)
        return 201, dict(item)

    def _post(self, message_id, *, reconcile=False):
        message = BoardMessage(
            run="run-1", message_id=message_id, from_role="orchestrator",
            to_role="lead", message_type="REQUEST", reply_to=None,
            body=render_witness("lead", INTERRUPT) + "\nwork the next card",
            from_session="orch-session", to_session="lead-session")
        effect = boards.post_message(
            self.REPO, self.ISSUE, message, run="run-1", actor="orchestrator",
            actor_session="orch-session", logical_board="logical-1",
            reconcile=reconcile)
        if effect.needed():
            effect.apply()
        return effect

    def test_a_replayed_message_id_posts_once_and_so_wakes_once(self):
        self._post("req-1")
        self.assertEqual((self.posts, len(self.comments)), (1, 1))
        self._post("req-1", reconcile=True)
        # The replayed message_id is the same operation: no second comment, so
        # the one persisted witness is the only wake the wake path can read.
        self.assertEqual((self.posts, len(self.comments)), (1, 1))
        posted = boards.parse_message(self.comments[0]["body"])
        self.assertEqual(parse_witness(posted.body), ("lead", INTERRUPT))
        self.assertTrue(effective_wake(parse_witness(posted.body)[1]))


class CheckinPlanTests(unittest.TestCase):
    """CL-4: the check-in and dive-record plans, and the DEEP home guard."""

    def _checkin_record(self, role, line):
        return (BoardMessage(run="r", message_id="m-" + role, from_role=role,
                             to_role=role, message_type="STATUS", reply_to=None, body=line),
                "2026-12-22T01:00:00Z")

    def test_message_id_is_namespaced_by_workspace_role_and_slot(self):
        plan = plan_checkin((), workspace="otto-dev", role="lead", slot="s@2026-12-22T18:00Z",
                            fields={"state": "ok", "slot": "s@2026-12-22T18:00Z", "did": 1},
                            body="progress")
        self.assertEqual(plan.message_id, "checkin:otto-dev:lead:s@2026-12-22T18:00Z")

    def test_a_changing_slot_and_a_re_worded_body_are_not_a_delta(self):
        """BC-3: the comparison excludes the changing ``slot`` and the wording."""
        prev = render_checkin(state="idle", slot="s@2026-12-22T18:00Z",
                              next_at="2026-12-22T19:00Z")
        records = (self._checkin_record("lead", prev),)
        fields = {"state": "idle", "slot": "s@2026-12-22T21:00Z", "did": 0, "blocked": 0,
                  "ack": "none", "next": "2026-12-22T22:00Z"}
        plan = plan_checkin(records, workspace="w", role="lead", slot="s@2026-12-22T21:00Z",
                            fields=fields, body="The same pass, re-worded; nothing new.")
        self.assertFalse(plan.post)
        self.assertEqual(plan.reason, "unchanged since s@2026-12-22T18:00Z")
        # The receipt still carries the **current** slot, so silence closes it.
        self.assertIn("slot=s@2026-12-22T21:00Z", plan.line)

    def test_checkin_delivers_new_explanation_once_even_if_counts_are_unchanged(self):
        prev = render_checkin(state="idle", slot="s1")
        explanation = ("EXPLAINED: handoff:project:checkout | reason=Venue reserved | "
                       "receipt=https://github.com/acme/app/issues/9#issuecomment-42 | "
                       "recheck=2026-12-22T18:00Z")

        def plan(last, slot, body):
            return plan_checkin((self._checkin_record("lead", last),), workspace="w",
                                role="lead", slot=slot, fields={"slot": slot, "state": "idle"},
                                body=body)

        changed = plan(prev, "s2", explanation)
        self.assertTrue(changed.post)
        self.assertIn(explanation, changed.body)
        self.assertFalse(plan(changed.body, "s3", explanation).post)
        self.assertTrue(plan(changed.body, "s3", explanation.replace("-42", "-43")).post)

    def test_a_declared_delta_posts_even_under_an_otherwise_unchanged_pulse(self):
        """BC-3: a failure, blocker, acknowledgement, terminal outcome or first wake posts."""
        prev = render_checkin(state="idle", slot="s@2026-12-22T18:00Z",
                              next_at="2026-12-22T19:00Z")
        records = (self._checkin_record("lead", prev),)
        base = {"state": "idle", "slot": "s@2026-12-22T21:00Z", "did": 0, "blocked": 0,
                "ack": "none", "next": "2026-12-22T22:00Z"}
        deltas = (
            ("a new failure", {"state": "failed"}, ""),
            ("a newly discovered blocker", {"blocked": 1}, "gate: banodoco/otto#932\n"),
            ("an acknowledgement", {"ack": "7889332493"}, ""),
            ("a terminal outcome", {"next": None}, ""),
        )
        for name, delta, body in deltas:
            with self.subTest(delta=name):
                plan = plan_checkin(records, workspace="w", role="lead",
                                    slot="s@2026-12-22T21:00Z", fields={**base, **delta},
                                    body=body)
                self.assertTrue(plan.post, plan.reason)
        self.assertTrue(plan_checkin((), workspace="w", role="lead", slot="s@2026-12-22T21:00Z",
                                     fields=base, body="").post)   # a first observation

    def test_the_evidence_identifies_the_blocker_not_only_its_count(self):
        """BC-3: a re-spaced gate is silent; a different gate of the same count posts."""
        previous = (self._checkin_record(
            "lead", render_checkin(state="blocked", slot="s@2026-12-22T18:00Z", blocked=1,
                                   next_at="2026-12-22T19:00Z")
            + "\ngate: banodoco/otto#839"),)
        fields = {"state": "blocked", "slot": "s@2026-12-22T21:00Z", "did": 0, "blocked": 1,
                  "ack": "none", "next": "2026-12-22T22:00Z"}
        same = plan_checkin(previous, workspace="w", role="lead", slot="s@2026-12-22T21:00Z",
                            fields=fields, body="gate:   Banodoco/Otto#839 \n")
        self.assertFalse(same.post)
        moved = plan_checkin(previous, workspace="w", role="lead", slot="s@2026-12-22T21:00Z",
                             fields=fields, body="gate: banodoco/otto#932\n")
        self.assertTrue(moved.post, moved.reason)

    def test_a_failed_read_is_never_an_empty_one(self):
        # An empty tuple means "no prior line" (post); a caller whose read failed
        # must let that exception propagate rather than pass () here.
        plan = plan_checkin((), workspace="w", role="lead", slot="s@2026-12-22T18:00Z",
                            fields={"state": "ok", "slot": "s@2026-12-22T18:00Z", "did": 0},
                            body="")
        self.assertTrue(plan.post)

    def test_dive_record_requires_the_configured_log(self):
        with self.assertRaises(CommsError) as raised:
            plan_dive_record("window: w", workspace="w", role="chairman", slot="s",
                             log=None)
        self.assertIn("[boards] deep_dive_log", str(raised.exception))

    def test_dive_record_fields_must_be_in_order_and_within_ten_lines(self):
        body = ("window: 2026-12-22\npattern: p\nevidence: e\nchange made: c\nescalation: none")
        plan = plan_dive_record(body, workspace="otto-dev", role="chairman", slot="d",
                                log="banodoco/otto#839")
        self.assertEqual((plan.repo, plan.issue), ("banodoco/otto", 839))
        self.assertEqual(plan.message_id, "deep:otto-dev:chairman:d")
        reordered = "pattern: p\nwindow: 2026-12-22\nevidence: e\nchange made: c\nescalation: none"
        with self.assertRaises(CommsError):
            plan_dive_record(reordered, workspace="w", role="chairman", slot="d",
                             log="banodoco/otto#839")
        eleven = "window: w\n" + "\n".join(f"pattern: {i}" for i in range(10))
        with self.assertRaises(CommsError):
            plan_dive_record(eleven, workspace="w", role="chairman", slot="d",
                             log="banodoco/otto#839")

    def test_require_log_home_refuses_a_deep_record_off_the_log(self):
        require_log_home("DEEP", "banodoco/otto#839", "banodoco/otto#839")  # home is allowed
        with self.assertRaises(CommsError):
            require_log_home("DEEP", "other/repo#1", "banodoco/otto#839")
        require_log_home("REQUEST", "other/repo#1", "banodoco/otto#839")  # non-DEEP untouched

    def test_flow_lint_runs_only_on_authored_requests(self):
        bad = "FLOW: FEED | evidence= | ask=x | reply-by=none"
        self.assertTrue(lint_authored_request("REQUEST", bad))
        # A typed dispatch payload that merely carries a FLOW value is untouched.
        self.assertEqual(lint_authored_request("RESERVED", bad), [])
        self.assertEqual(lint_authored_request("STATUS", bad), [])

    def test_authored_request_is_refused_before_any_write(self):
        from types import SimpleNamespace
        from otto.cli import _check_authored_body

        workspace = SimpleNamespace(config=SimpleNamespace(deep_dive_log="banodoco/otto#839"))
        def message(kind, body):
            return BoardMessage(run="r", message_id="m-1", from_role="lead", to_role="lead",
                                message_type=kind, reply_to=None, body=body)
        with self.assertRaises(ValueError) as raised:
            _check_authored_body(workspace, message("REQUEST", "FLOW: FEED | evidence= | ask=x "
                                                    "| reply-by=none"), "banodoco/otto#1")
        self.assertIn("malformed FLOW", str(raised.exception))
        # A typed dispatch payload carrying the same value is untouched.
        _check_authored_body(workspace, message("RESERVED", "FLOW: FEED | evidence= | ask=x"),
                             "banodoco/otto#1")
        # A DEEP record off its configured home is refused; on it, allowed.
        with self.assertRaises(CommsError):
            _check_authored_body(workspace, message("DEEP", "window: w"), "other/repo#9")
        _check_authored_body(workspace, message("DEEP", "window: w"), "banodoco/otto#839")


class CheckinLeadingLineDedupTests(unittest.TestCase):
    """A body-file that repeats the rendered ``check-in:`` line is one check-in, not two.

    ``otto comms check-in --slot ... --body-file ...`` composes ``<line>\\n\\n<body>``,
    so the receipt a caller pastes back in used to be written a second time and
    refused as ``slot ... is claimed twice in one message``. Only an *exact*
    leading duplicate is dropped: every conflicting or malformed line, and every
    second line further down, survives to be refused by the lint.
    """

    SLOT = "s@2026-12-22T18:00Z"
    FIELDS = {"state": "ok", "slot": SLOT, "did": 1, "blocked": 0, "ack": "none",
              "next": None}

    def setUp(self):
        from types import SimpleNamespace
        self.workspace = SimpleNamespace(
            config=SimpleNamespace(deep_dive_log="banodoco/otto#839"))

    def _line(self, **overrides):
        """The one line the flags render, as ``plan_checkin`` renders it."""
        fields = {**self.FIELDS, **overrides}
        return render_checkin(state=fields["state"], slot=fields["slot"], did=fields["did"],
                              blocked=fields["blocked"], ack=fields["ack"],
                              next_at=fields["next"])

    def _plan(self, body, **overrides):
        return plan_checkin((), workspace="w", role="lead", slot=self.SLOT,
                            fields={**self.FIELDS, **overrides}, body=body)

    def _check(self, body):
        from otto.cli import _check_authored_body

        message = BoardMessage(run="r", message_id="m-1", from_role="lead", to_role="lead",
                               message_type="STATUS", reply_to=None, body=body)
        return _check_authored_body(self.workspace, message, "banodoco/otto#174")

    def test_an_exact_leading_duplicate_is_written_once_and_passes_the_seam(self):
        line = self._line()
        for name, body, expected in (
                ("no remainder", line + "\n", line),
                ("empty remainder", line, line),
                ("prose below", f"{line}\n\nPass 3 landed the dedup helper.\n",
                 f"{line}\n\nPass 3 landed the dedup helper.\n"),
                ("evidence below", f"{line}\ngate: banodoco/otto#1444\n",
                 f"{line}\n\ngate: banodoco/otto#1444\n")):
            with self.subTest(shape=name):
                plan = self._plan(body)
                self.assertEqual(plan.body, expected)
                self.assertEqual(plan.body.count("check-in:"), 1)
                self.assertEqual(parse_checkin(plan.body), parse_checkin(line))
                self.assertEqual(lint_authored_checkin(plan.body), [])
                self._check(plan.body)      # the routine-status seam accepts it

    def test_a_blank_run_ahead_of_the_duplicate_is_consumed_with_it(self):
        line = self._line()
        plan = self._plan(f"\n\n{line}\n\n\nPass 3 landed the dedup helper.\n")
        self.assertEqual(plan.body, f"{line}\n\nPass 3 landed the dedup helper.\n")
        self.assertNotIn("\n\n\n", plan.body)     # no blank run survives the strip
        self.assertEqual(lint_authored_checkin(plan.body), [])
        self._check(plan.body)

    def test_a_body_without_a_leading_check_in_line_is_untouched(self):
        line = self._line()
        body = "Pass 3 landed the dedup helper.\n\nmore prose\n"
        self.assertEqual(self._plan(body).body, f"{line}\n\n{body}")
        self.assertEqual(strip_redundant_checkin_line(body, line), body)

    def test_a_second_check_in_line_for_the_same_slot_is_still_refused(self):
        line = self._line()
        for name, second in (("the same line again", line),
                             ("a different count", self._line(did=9))):
            with self.subTest(second=name):
                plan = self._plan(f"{line}\n\n{second}\n")
                self.assertEqual(plan.body.count("check-in:"), 2)
                with self.assertRaises(ValueError) as raised:
                    self._check(plan.body)
                self.assertIn(f"slot {self.SLOT!r} is claimed twice", str(raised.exception))

    def test_a_conflicting_leading_line_is_left_in_place_and_still_refused(self):
        for name, overrides in (("state", {"state": "failed"}),
                                ("did", {"did": 7}),
                                ("blocked", {"blocked": 1}),
                                ("ack", {"ack": "7889332493"}),
                                ("next", {"next": "2026-12-22T19:00Z"})):
            with self.subTest(field=name):
                authored = self._line(**overrides)
                plan = self._plan(f"{authored}\n\nthe pass\n")
                self.assertEqual(plan.body, f"{self._line()}\n\n{authored}\n\nthe pass\n")
                self.assertIn(authored, plan.body)      # never silently rewritten
                with self.assertRaises(ValueError) as raised:
                    self._check(plan.body)
                self.assertIn(f"slot {self.SLOT!r} is claimed twice", str(raised.exception))

    def test_a_different_slot_is_not_silently_dropped_either(self):
        authored = self._line(slot="s@2026-12-22T21:00Z")
        plan = self._plan(f"{authored}\n\nthe pass\n")
        self.assertEqual(plan.body, f"{self._line()}\n\n{authored}\n\nthe pass\n")
        self.assertEqual(plan.body.count("check-in:"), 2)

    def test_a_malformed_leading_check_in_line_is_left_for_the_lint(self):
        for name, authored in (("a count that is not an integer",
                                "check-in: ok | slot=s@2026-12-22T18:00Z | did=2,3 "
                                "| blocked=0 | ack=none | next=none"),
                               ("a line that is not the grammar", "check-in: what")):
            with self.subTest(malformed=name):
                plan = self._plan(f"{authored}\nthe pass\n")
                self.assertIn(authored, plan.body)
                with self.assertRaises(ValueError) as raised:
                    self._check(plan.body)
                self.assertIn("REFUSED: malformed check-in", str(raised.exception))

    def test_the_cli_body_file_path_writes_one_check_in_line(self):
        import contextlib
        import io

        from otto import cli
        from otto.bootstrap import comms as comms_dispatch

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name).resolve()
        (root / "otto.toml").write_text(BASE + ROLES + STANDARD, encoding="utf-8")
        args = _CheckinArgs(root)
        line = render_checkin(state=args.state, slot=args.slot, did=args.did)
        note = root / "checkin.md"
        note.write_text(f"{line}\n\nevidence: did-ref: banodoco/otto#1444\n", encoding="utf-8")
        args.body_file = note
        workspace = load_workspace(root)
        captured = {}

        def fake_prepare(message, **kwargs):
            captured["message"] = message
            return object()

        out = io.StringIO()
        with patch.object(boards, "read_messages", return_value=()), \
                patch.object(boards, "default_board_reader", return_value=object()), \
                patch.object(comms_dispatch.board_post, "prepare", side_effect=fake_prepare), \
                patch.object(comms_dispatch.board_post, "confirm",
                             return_value=(None, {"url": "https://example.test/1"})), \
                contextlib.redirect_stdout(out):
            self.assertEqual(cli._comms_check_in(args, workspace, workspace.config.comms), 0)
        body = captured["message"].body
        self.assertEqual(body.count("check-in:"), 1)
        self.assertEqual(body.splitlines()[0], line)
        self.assertIn("evidence: did-ref: banodoco/otto#1444", body)


class AuthoredCheckinLintTest(unittest.TestCase):
    """BC-3: the advisory lint at the shared authored-body seam."""

    def setUp(self):
        from types import SimpleNamespace
        self.workspace = SimpleNamespace(
            config=SimpleNamespace(deep_dive_log="banodoco/otto#839"))

    def _message(self, kind, body, message_id="m-1"):
        return BoardMessage(run="r", message_id=message_id, from_role="lead", to_role="lead",
                            message_type=kind, reply_to=None, body=body)

    def test_a_structurally_invalid_routine_check_in_is_refused_before_any_write(self):
        from otto.cli import _check_authored_body

        line = render_checkin(state="blocked", slot="s@2026-12-22T18:00Z", blocked=2,
                              next_at="2026-12-22T19:00Z")
        refusals = {
            "a blocked count with no gate or ask": line + "\ngate: banodoco/otto#839\n",
            "a non-integer count": ("check-in: ok | slot=s@2026-12-22T18:00Z | did=2,3 "
                                    "| blocked=0 | ack=none | next=none"),
            "one slot claimed twice": line + "\n\n" + line + "\n",
        }
        for name, body in refusals.items():
            with self.subTest(problem=name):
                with self.assertRaises(ValueError) as raised:
                    _check_authored_body(self.workspace, self._message("STATUS", body),
                                         "banodoco/otto#174")
                self.assertIn("REFUSED: malformed check-in", str(raised.exception))

    def test_a_valid_routine_check_in_carrying_its_evidence_passes(self):
        from otto.cli import _check_authored_body

        line = render_checkin(state="blocked", slot="s@2026-12-22T18:00Z", blocked=1,
                              next_at="2026-12-22T19:00Z")
        _check_authored_body(self.workspace,
                             self._message("STATUS", line + "\ngate: banodoco/otto#839\n"),
                             "banodoco/otto#174")

    def test_every_interrupt_type_and_a_deep_record_is_warned_about_and_posted(self):
        import contextlib
        import io
        from otto.cli import _check_authored_body

        broken = ("check-in: ok | slot=s@2026-12-22T18:00Z | did=2,3 | blocked=0 | "
                  "ack=none | next=none")
        for kind in ("DECISION", "REQUEST", "RULING", "ANSWER", "BLOCKED", "TOOL-FAULT",
                     "NACK", "DEEP"):
            with self.subTest(kind=kind):
                error = io.StringIO()
                with contextlib.redirect_stderr(error):
                    _check_authored_body(self.workspace, self._message(kind, broken),
                                         "banodoco/otto#839")
                self.assertIn("check-in lint warning", error.getvalue())
                self.assertIn("did=2,3", error.getvalue())


class ReconcileContentTests(unittest.TestCase):
    """Astra #4: an existing marker never silently discards a changed body."""

    def _record(self, message_id, body):
        return (BoardMessage(run="r", message_id=message_id, from_role="lead",
                             to_role="lead", message_type="STATUS", reply_to=None,
                             body=body), "2026-12-22T01:00:00Z")

    def test_an_identical_body_is_an_idempotent_replay(self):
        from otto.packs.boards.comms import reconcile_posted
        line = render_checkin(state="ok", slot="s@2026-12-22T18:00Z", did=1)
        result = reconcile_posted((self._record("m-1", line),), "m-1", line)
        self.assertTrue(result.found)
        self.assertTrue(result.same)

    def test_a_changed_body_under_the_same_id_is_a_conflict(self):
        from otto.packs.boards.comms import reconcile_posted
        posted = render_checkin(state="ok", slot="s@2026-12-22T18:00Z", did=1)
        intended = render_checkin(state="ok", slot="s@2026-12-22T18:00Z", did=9)
        result = reconcile_posted((self._record("m-1", posted),), "m-1", intended)
        self.assertTrue(result.found)
        self.assertFalse(result.same)

    def test_trailing_blank_lines_and_crlf_are_not_a_change(self):
        from otto.packs.boards.comms import reconcile_posted
        line = render_checkin(state="ok", slot="s@2026-12-22T18:00Z", did=1)
        result = reconcile_posted((self._record("m-1", line + "\r\n\r\n"),), "m-1", line)
        self.assertTrue(result.same)

    def test_an_absent_id_is_never_read_as_a_replay(self):
        from otto.packs.boards.comms import reconcile_posted
        result = reconcile_posted((), "m-1", "anything")
        self.assertFalse(result.found)


class CanonicalIssueRefTests(unittest.TestCase):
    """Astra #5: case variants and issue URLs name the same GitHub issue."""

    def test_case_variants_and_urls_normalize_to_one_form(self):
        from otto.packs.boards.comms import canonical_issue_ref
        want = "banodoco/otto#839"
        for spelling in ("banodoco/otto#839", "Banodoco/Otto#839",
                         "https://github.com/banodoco/otto/issues/839",
                         "https://github.com/Banodoco/Otto/issues/839/",
                         "http://github.com/banodoco/otto/issues/839#issuecomment-1"):
            with self.subTest(spelling=spelling):
                self.assertEqual(canonical_issue_ref(spelling), want)

    def test_a_non_issue_board_name_is_never_mistaken_for_a_reference(self):
        from otto.packs.boards.comms import canonical_issue_ref
        self.assertIsNone(canonical_issue_ref("operational-board"))
        self.assertIsNone(canonical_issue_ref(""))
        self.assertIsNone(canonical_issue_ref("owner/repo"))


class FlowValidationTests(unittest.TestCase):
    """Astra #6: whitespace-only evidence/ask and impossible instants refuse."""

    def test_whitespace_only_evidence_or_ask_do_not_parse(self):
        self.assertIsNone(parse_flow(
            "FLOW: FEED | evidence=   | ask=x | reply-by=2026-12-22T21:00Z"))
        self.assertIsNone(parse_flow(
            "FLOW: FEED | evidence=e | ask=\t  | reply-by=2026-12-22T21:00Z"))

    def test_impossible_instants_do_not_parse(self):
        for stamp in ("2026-13-01T00:00Z", "2026-12-99T00:00Z",
                      "2026-12-22T24:00Z", "2026-12-22T00:60Z"):
            with self.subTest(stamp=stamp):
                self.assertIsNone(parse_flow(
                    f"FLOW: FEED | evidence=e | ask=x | reply-by={stamp}"))

    def test_a_real_instant_still_round_trips(self):
        line = render_flow(decision="FEED", evidence="runway=9h", ask="go",
                           reply_by="2026-12-22T21:00Z")
        self.assertEqual(parse_flow(line)["reply_by"], "2026-12-22T21:00Z")

    def test_render_refuses_a_blank_field_or_impossible_instant(self):
        with self.assertRaises(ValueError):
            render_flow(decision="FEED", evidence="  ", ask="go",
                        reply_by="2026-12-22T21:00Z")
        with self.assertRaises(ValueError):
            render_flow(decision="FEED", evidence="e", ask="go",
                        reply_by="2026-12-99T00:00Z")

    def test_lint_reports_a_whitespace_only_field_line(self):
        problems = lint_flow_lines(
            "FLOW: FEED | evidence=  | ask=x | reply-by=2026-12-22T21:00Z")
        self.assertEqual(len(problems), 1)
        self.assertIn("line 1", problems[0])


class _CheckinArgs:
    """The argument surface :func:`otto.cli._comms_check_in` reads."""

    def __init__(self, root):
        self.root = root
        self.state = "ok"
        self.slot = "s@2026-12-22T18:00Z"
        self.did = 1
        self.blocked = 0
        self.ack = "none"
        self.next_at = None
        self.role = "lead"
        self.body_file = None
        self.to = "self"
        self.repo = "banodoco/otto"
        self.issue = 174
        self.run = "run-1"
        self.actor = "lead"
        self.actor_session = "lead-session"
        self.json = False


class CheckinReaderFailureTests(unittest.TestCase):
    """Astra #7: a failing board read raises and prints NO check-in line."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        (self.root / "otto.toml").write_text(BASE + ROLES + STANDARD, encoding="utf-8")

    def test_a_failing_reader_raises_and_prints_no_line(self):
        import contextlib
        import io
        from otto import cli

        class Boom(boards.BoardReadError):
            pass

        def failing_reader(*args, **kwargs):
            raise Boom("board read failed")

        args = _CheckinArgs(self.root)
        workspace = load_workspace(self.root)
        buffer = io.StringIO()
        with patch.object(boards, "read_messages", side_effect=failing_reader), \
                patch.object(boards, "default_board_reader", return_value=object()), \
                contextlib.redirect_stdout(buffer), self.assertRaises(Boom):
            cli._comms_check_in(args, workspace, workspace.config.comms)
        # The failure is in no way read as an empty board: no line printed and
        # nothing on stdout that could be mistaken for a closed slot.
        self.assertEqual(buffer.getvalue(), "")

    def test_a_changed_check_in_under_the_same_id_refuses_and_prints_no_line(self):
        import contextlib
        import io
        from otto import cli

        args = _CheckinArgs(self.root)
        workspace = load_workspace(self.root)
        # The board already carries this id's record, but with a *different*
        # count: the id matches, the content does not -- a conflict, not a replay.
        posted = render_checkin(state="ok", slot=args.slot, did=7)
        record = (BoardMessage(run=args.run, message_id=f"checkin:sample:{args.role}:{args.slot}",
                               from_role=args.role, to_role="self", message_type="STATUS",
                               reply_to=None, body=posted), "2026-12-22T01:00:00Z")
        buffer = io.StringIO()
        with patch.object(boards, "read_messages", return_value=(record,)), \
                patch.object(boards, "default_board_reader", return_value=object()), \
                contextlib.redirect_stdout(buffer):
            with self.assertRaises(ValueError) as raised:
                cli._comms_check_in(args, workspace, workspace.config.comms)
        self.assertIn("different body", str(raised.exception))
        # The new, unposted check-in line is never printed as if it had posted.
        self.assertNotIn("check-in:", buffer.getvalue())

    def test_an_unchanged_pulse_with_a_body_writes_nothing_and_prints_its_receipt(self):
        import contextlib
        import io
        from otto import cli

        args = _CheckinArgs(self.root)
        args.did = 0
        note = self.root / "note.txt"
        note.write_text("The same idle pass, re-worded; even the slot moved.\n",
                        encoding="utf-8")
        args.body_file = note
        workspace = load_workspace(self.root)
        posted = render_checkin(state="ok", slot="s@2026-12-22T18:00Z")
        record = (BoardMessage(run=args.run, message_id=f"checkin:sample:{args.role}:{args.slot}",
                               from_role=args.role, to_role="self", message_type="STATUS",
                               reply_to=None, body=posted), "2026-12-22T01:00:00Z")
        out, err = io.StringIO(), io.StringIO()
        with patch.object(boards, "read_messages", return_value=(record,)), \
                patch.object(boards, "default_board_reader", return_value=object()), \
                patch.object(boards, "post_message",
                             side_effect=AssertionError("must not post")), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cli._comms_check_in(args, workspace, workspace.config.comms), 0)
        # The receipt prints, carrying the current slot, and nothing was written.
        self.assertIn(f"slot={args.slot}", out.getvalue())
        self.assertIn("declares nothing new", err.getvalue())

    def test_a_structurally_invalid_routine_check_in_writes_nothing_and_prints_nothing(self):
        import contextlib
        import io
        from otto import cli

        args = _CheckinArgs(self.root)
        args.blocked = 1        # a blocked count with no gate/ask evidence line
        workspace = load_workspace(self.root)
        out = io.StringIO()
        with patch.object(boards, "read_messages", return_value=()), \
                patch.object(boards, "default_board_reader", return_value=object()), \
                patch.object(boards, "post_message",
                             side_effect=AssertionError("must not post")), \
                contextlib.redirect_stdout(out):
            with self.assertRaises(ValueError) as raised:
                cli._comms_check_in(args, workspace, workspace.config.comms)
        self.assertIn("REFUSED: malformed check-in", str(raised.exception))
        self.assertEqual(out.getvalue(), "")

    def test_an_identical_replayed_check_in_returns_the_receipt_without_posting(self):
        import contextlib
        import io
        from otto import cli

        args = _CheckinArgs(self.root)
        workspace = load_workspace(self.root)
        line = render_checkin(state=args.state, slot=args.slot, did=args.did)
        record = (BoardMessage(run=args.run, message_id=f"checkin:sample:{args.role}:{args.slot}",
                               from_role=args.role, to_role="self", message_type="STATUS",
                               reply_to=None, body=line), "2026-12-22T01:00:00Z")
        buffer = io.StringIO()
        with patch.object(boards, "read_messages", return_value=(record,)), \
                patch.object(boards, "default_board_reader", return_value=object()), \
                patch.object(boards, "post_message",
                             side_effect=AssertionError("must not post")), \
                contextlib.redirect_stdout(buffer):
            self.assertEqual(cli._comms_check_in(args, workspace, workspace.config.comms), 0)
        self.assertIn("reconciled, not resent", buffer.getvalue())
        self.assertIn(line, buffer.getvalue())


class _DiveBriefArgs:
    """The argument surface :func:`otto.cli._comms_dive_brief` reads."""

    def __init__(self, boards, pass_no=1):
        self.pass_no = pass_no
        self.scope = "lane"
        self.board = list(boards)
        self.window = "24h"
        self.json = False


class PassOneExclusionTests(unittest.TestCase):
    """Astra #5: the Deep Dive log is excluded however it is spelled."""

    def setUp(self):
        from types import SimpleNamespace
        self.workspace = SimpleNamespace(
            config=SimpleNamespace(deep_dive_log="banodoco/otto#839"))

    def test_case_variant_and_url_spellings_of_the_log_are_both_rejected(self):
        from otto.cli import _comms_dive_brief

        for spelling in ("banodoco/otto#839", "Banodoco/Otto#839",
                         "https://github.com/banodoco/otto/issues/839"):
            with self.subTest(spelling=spelling):
                with self.assertRaises(ValueError) as raised:
                    _comms_dive_brief(_DiveBriefArgs(["a/b#1", spelling]), self.workspace)
                self.assertIn("Pass 2 only link", str(raised.exception))

    def test_an_unrelated_board_is_allowed_in_pass_one(self):
        from otto.cli import _comms_dive_brief

        self.assertEqual(
            _comms_dive_brief(_DiveBriefArgs(["other/repo#7"]), self.workspace), 0)


class DiveRecordEnvelopeTests(unittest.TestCase):
    """astrid-dev#5476: a DEEP record's envelope must round-trip the real codec.

    ``_comms_dive_record`` built its ``BoardMessage`` with ``from_session`` set
    and ``to_session`` hardcoded ``None``, so ``format_message`` refused every
    record -- ``missing board header field 'to_session' for session routing`` --
    before a single provider call. These pin the symmetric default that
    ``comms check-in`` already uses and prove the produced envelope parses back
    unchanged (a mocked ``board_post.post`` never reached the codec).
    """

    DEEP = ("window: 2026-12-22\npattern: p\nevidence: e\n"
            "change made: c\nescalation: none")

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()

    def _workspace(self):
        from types import SimpleNamespace
        return SimpleNamespace(config=SimpleNamespace(
            name="otto-dev", deep_dive_log="banodoco/otto#839",
            board_type_extensions=None))

    def _args(self, *, to, to_session):
        from types import SimpleNamespace
        path = self.root / "deep.txt"
        path.write_text(self.DEEP, encoding="utf-8")
        return SimpleNamespace(
            root=self.root, slot="d@2026-12-22T18:00Z", role="chairman",
            body_file=path, run="run-1", actor="chairman",
            actor_session="chair-session", to=to, to_session=to_session, json=False)

    def _run(self, *, to, to_session):
        from otto.bootstrap import comms as comms_dispatch
        from otto.cli import emitter
        from otto.packs.boards.boards import format_message, parse_message

        # The moved use case renders through the shared emitter the CLI wires at
        # import; wire it here so this test also stands alone.
        comms_dispatch.wire(emitter)
        captured = {}

        def fake_post(message, **kwargs):
            captured["message"] = message
            return None, {"url": "https://example.test/1"}

        args = self._args(to=to, to_session=to_session)
        with patch.object(comms_dispatch.board_post, "post", side_effect=fake_post):
            self.assertEqual(
                comms_dispatch._comms_dive_record(args, self._workspace(), None,
                                                  records=lambda probe: ()),
                0)
        message = captured["message"]
        # The real codec -- not the mocked post -- is what the failing path skipped.
        wire = format_message(message)
        self.assertEqual(parse_message(wire), message)
        return message

    def test_a_broadcast_default_routes_the_session_as_all(self):
        message = self._run(to="all", to_session=None)
        self.assertEqual(message.to_session, "all")

    def test_a_self_default_routes_the_session_to_the_actor_session(self):
        message = self._run(to="self", to_session=None)
        self.assertEqual(message.to_session, "chair-session")

    def test_an_explicit_to_session_overrides_the_default(self):
        message = self._run(to="all", to_session="custom-sess")
        self.assertEqual(message.to_session, "custom-sess")


class GateFactsTests(unittest.TestCase):
    """BC-4a: gate facts from the one shared predicate, with the honest verdict.

    Every fixture is **evidence-bearing**: it carries its original full body, its
    board envelope (``BoardMessage``), its bound assignment (workspace, role,
    board, run) and the authoritative observation at evaluation time -- never a
    synthesised summary of one.
    """

    WORKSPACE = "otto-dev"
    ROLE = "lead"
    BOARD = "banodoco/otto#174"
    RUN = "run-1"

    def record(self, body, *, role=None, run=None):
        """One prior board record: its full body in its envelope, under its assignment."""
        role = role or self.ROLE
        run = run or self.RUN
        message = BoardMessage(
            run=run, message_id=f"checkin:{self.WORKSPACE}:{role}:s0", from_role=role,
            to_role=role, message_type="STATUS", reply_to=None, body=body)
        return (message, "2026-12-22T18:00:00Z")

    def observation(self, *, merged=None, state="closed", merged_at=None):
        """The authoritative observation at evaluation time, as the provider returns it."""
        payload = {"state": state}
        if merged is not None:
            payload["merged"] = merged
        if merged_at is not None:
            payload["merged_at"] = merged_at
        return payload

    def test_a_merged_prerequisite_is_cleared_with_its_merge_time_and_evidence(self):
        verdict = evaluate_gate(
            "banodoco/otto#935",
            self.observation(merged=True, merged_at="2026-12-22T17:03:11Z"))
        self.assertEqual(verdict.verdict, GATE_CLEARED)
        self.assertTrue(verdict.cleared)
        self.assertTrue(verdict.due)
        self.assertEqual(verdict.merged_at, "2026-12-22T17:03:11Z")
        self.assertEqual(verdict.evidence, "banodoco/otto#935")
        self.assertEqual(
            verdict.render(),
            "gate banodoco/otto#935: cleared — merged (2026-12-22T17:03:11Z); "
            "evidence banodoco/otto#935; the next action is due")

    def test_an_issue_shaped_page_carries_the_merge_through_its_pull_request(self):
        verdict = evaluate_gate("banodoco/otto#935", {
            "state": "closed", "pull_request": {"merged_at": "2026-12-22T17:03:11Z"}})
        self.assertEqual(verdict.verdict, GATE_CLEARED)
        self.assertEqual(verdict.merged_at, "2026-12-22T17:03:11Z")

    def test_a_closed_but_unmerged_prerequisite_stays_pending(self):
        for name, payload in (("closed, not merged", self.observation(merged=False)),
                              ("still open", self.observation(state="open"))):
            with self.subTest(case=name):
                verdict = evaluate_gate("banodoco/otto#935", payload)
                self.assertEqual(verdict.verdict, GATE_PENDING)
                self.assertFalse(verdict.cleared)
                self.assertFalse(verdict.due)

    def test_an_api_failure_missing_page_or_permission_is_unknown_never_cleared(self):
        from otto.gh import GitHubUnavailable

        cases = {
            "api failure": RuntimeError("gh api GET /repos/... failed (exit 1)"),
            "missing page": None,
            "insufficient permission": PermissionError(
                "Resource not accessible by integration"),
            "budget unavailable": GitHubUnavailable("gh read pr-checks incomplete"),
            "unreadable payload": "not-a-mapping",
        }
        for name, observed in cases.items():
            with self.subTest(case=name):
                verdict = evaluate_gate("banodoco/otto#935", observed)
                self.assertEqual(verdict.verdict, GATE_UNKNOWN)
                self.assertFalse(verdict.cleared)
                self.assertTrue(
                    verdict.render().startswith("gate banodoco/otto#935: unknown —"))

    def test_a_reader_that_raises_and_a_caller_with_no_reader_are_both_unknown(self):
        def observe(_reference):
            raise PermissionError("Resource not accessible by integration")

        raised = evaluate_recorded_gates(("banodoco/otto#935",), observe=observe)
        self.assertEqual([v.verdict for v in raised], [GATE_UNKNOWN])
        self.assertFalse(raised[0].cleared)
        bare = evaluate_recorded_gates(("banodoco/otto#935",), observe=None)
        self.assertEqual([v.verdict for v in bare], [GATE_UNKNOWN])
        self.assertFalse(bare[0].cleared)

    def test_a_value_that_is_not_a_repository_qualified_gate_is_unknown_not_guessed(self):
        verdicts = evaluate_recorded_gates(("see the design doc",), observe=lambda ref: {})
        self.assertEqual([v.verdict for v in verdicts], [GATE_UNKNOWN])

    def test_the_obligation_is_derived_from_the_prior_record_not_a_refusal(self):
        """The recorded gate already carries the obligation: nothing must be refused.

        The prior record is on the board and the later, unrelated authored body is
        planned against it, so the gate facts -- and the obligation -- come from
        the record, with no post attempted and no refusal produced.
        """
        prior = (render_checkin(state="blocked", slot="s0", blocked=1,
                                next_at="2026-12-23T00:00Z")
                 + "\ngate: banodoco/otto#935\n")
        records = (self.record(prior),)
        plan = plan_checkin(
            records, workspace=self.WORKSPACE, role=self.ROLE,
            slot="s@2026-12-22T21:00Z",
            fields={"state": "idle", "slot": "s@2026-12-22T21:00Z", "did": 0,
                    "blocked": 0, "ack": "none", "next": "2026-12-22T22:00Z"},
            body="a fresh, unrelated pass")
        self.assertEqual(plan.gate_facts, ("banodoco/otto#935",))
        self.assertEqual(recorded_gates_for(records, role=self.ROLE),
                         ("banodoco/otto#935",))
        report = gate_report(plan.gate_facts, observe=lambda ref: self.observation(
            merged=True, merged_at="2026-12-22T17:03:11Z"))
        self.assertEqual(report, (
            "gate banodoco/otto#935: cleared — merged (2026-12-22T17:03:11Z); "
            "evidence banodoco/otto#935; the next action is due",))

    def test_no_second_outstanding_view_scanner_or_ledger_was_added(self):
        """Asks stay with ``otto.packs.boards.correspondence.outstanding``; the gate reader is not one."""
        import ast
        from pathlib import Path

        import otto
        import otto.packs.boards.comms as comms_module

        source = Path(comms_module.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        defined = {node.name for node in ast.walk(tree)
                   if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
        self.assertNotIn("outstanding", defined)
        self.assertNotIn("scan_requests", defined)
        self.assertNotIn("Ledger", defined)
        reached = {alias.name for node in ast.walk(tree)
                   if isinstance(node, ast.ImportFrom)
                   and node.module in ("correspondence", ".correspondence")
                   for alias in node.names}
        self.assertEqual(reached, {"CorrespondenceError", "resolve_declared_line"})
        # The one outstanding view in the whole package is OC-3's.
        package = Path(otto.__file__).parent
        definers = sorted(path.name for path in package.rglob("*.py")
                          if "def outstanding(" in path.read_text(encoding="utf-8"))
        self.assertEqual(definers, ["correspondence.py"])


class PredecessorSelectionTests(unittest.TestCase):
    """RC-1: the comparison reads the latest record of the authorized run.

    The records come through the **real board read** (``read_messages`` over a
    transport carrying the board's own comments), so the chain the selector walks
    is the one ``otto comms check-in`` posts against: an old ``idle`` followed by
    a newer ``blocked``, with the exclusion cases beside it.
    """

    REPOSITORY = "banodoco/otto"
    ISSUE = 174
    RUN = "run-1"
    ROLE = "lead"
    IDENTITY = "lead"
    OLD_IDLE = render_checkin(state="idle", slot="s@2026-12-22T18:00Z",
                              next_at="2026-12-22T19:00Z")
    NEWER_BLOCKED = (render_checkin(state="blocked", slot="s@2026-12-22T20:00Z", blocked=1,
                                    next_at="2026-12-22T21:00Z")
                     + "\ngate: banodoco/otto#935\n")

    def comment(self, comment_id, run, body, *, message_type="STATUS", role=None):
        """One board comment as the transport returns it."""
        from otto.packs.boards.boards import format_message

        return {"id": comment_id, "created_at": "2026-12-22T18:00:00Z",
                "user": {"login": "sender"},
                "body": format_message(BoardMessage(
                    run=run, message_id=f"m-{comment_id}", from_role=role or self.ROLE,
                    to_role=self.ROLE, message_type=message_type, reply_to=None, body=body))}

    def read(self, *comments):
        """The board's records, in chain order, as the check-in verb reads them."""
        from otto.packs.boards.boards import read_messages

        case = self

        class Transport:
            def get_issue(self, repository, issue):
                case.assertEqual((repository, issue), (case.REPOSITORY, case.ISSUE))
                return {"comments": len(comments), "body": ""}

            def get_comments_page(self, repository, issue, page):
                case.assertEqual((repository, issue, page),
                                 (case.REPOSITORY, case.ISSUE, 1))
                return list(comments)

        return read_messages(Transport(), repository=self.REPOSITORY,
                             root_issue=self.ISSUE, run=self.RUN)

    def plan(self, records, *, slot="s@2026-12-22T21:00Z"):
        """The idle pulse being planned against ``records``."""
        return plan_checkin(records, workspace="sample", role=self.ROLE, slot=slot,
                            fields={"state": "idle", "slot": slot, "did": 0, "blocked": 0,
                                    "ack": "none", "next": "2026-12-22T22:00Z"},
                            body="", run=self.RUN, identity=self.IDENTITY)

    def test_the_newer_blocked_record_is_the_predecessor_not_the_old_idle(self):
        """The old ``idle`` can no longer evaluate the wrong gates.

        Board order is old ``idle`` -> newer ``blocked``, and the pulse being
        planned is idle again: reading the **first** match would compare it with
        the old idle, stay silent, and evaluate that record's (empty) gates.
        """
        records = self.read(self.comment(101, self.RUN, self.OLD_IDLE),
                            self.comment(102, self.RUN, self.NEWER_BLOCKED))
        plan = self.plan(records)
        self.assertTrue(plan.post, plan.reason)
        self.assertEqual(plan.gate_facts, ("banodoco/otto#935",))
        self.assertEqual(recorded_gates_for(records, role=self.ROLE, run=self.RUN,
                                            identity=self.IDENTITY),
                         ("banodoco/otto#935",))

    def test_a_predecessor_line_from_another_run_is_not_compared(self):
        records = self.read(self.comment(101, "run-2", self.NEWER_BLOCKED))
        self.assertEqual(recorded_gates_for(records, role=self.ROLE, run=self.RUN,
                                            identity=self.IDENTITY), ())
        self.assertEqual(self.plan(records).gate_facts, ())

    def test_a_non_status_record_whose_body_parses_is_not_the_routine_predecessor(self):
        """A ``REQUEST`` carrying a check-in line is not the routine predecessor."""
        records = self.read(self.comment(101, self.RUN, self.NEWER_BLOCKED,
                                        message_type="REQUEST"))
        self.assertEqual(recorded_gates_for(records, role=self.ROLE, run=self.RUN,
                                            identity=self.IDENTITY), ())

    def test_a_malformed_predecessor_line_yields_no_comparison(self):
        records = self.read(self.comment(
            101, self.RUN,
            "check-in: state=idle slot=oops did=zero blocked=0 ack=none next=none"))
        self.assertEqual(recorded_gates_for(records, role=self.ROLE, run=self.RUN), ())
        # No comparison at all -- not a crash, and not an empty board read.
        self.assertTrue(self.plan(records).post)

    def test_a_raising_read_propagates_instead_of_posting(self):
        from otto.packs.boards.boards import read_messages

        class Transport:
            def get_issue(self, repository, issue):
                return {"comments": 1, "body": ""}

            def get_comments_page(self, repository, issue, page):
                raise boards.BoardReadError("board read failed")

        with self.assertRaises(boards.BoardReadError):
            self.plan(read_messages(Transport(), repository=self.REPOSITORY,
                                    root_issue=self.ISSUE, run=self.RUN))


class CommsSenderEffectTests(unittest.TestCase):
    """The comms write path posts a fresh id, reconciles an identical one, and
    resolves a provisioned host sender profile with no environment pair.

    ``reconcile`` must reach the board effect as ``False`` on a fresh write: both
    verbs already return on ``reconciliation.found``, so the ``board_post.post``
    call is only ever reached for a *new* id, where the effect is a ``post`` and
    never a ``change``. A provisioned host must find its
    ``~/.config/otto/board-senders/<role>.toml`` without
    ``OTTO_BOARD_POSTER``/``OTTO_BOARD_SEND_STORE``."""

    REPO = "banodoco/otto"
    ISSUE = 174
    DEEP = ("window: 2026-12-22\npattern: p\nevidence: e\n"
            "change made: c\nescalation: none")
    LINES = '''
[[role.orchestrator.lines]]
name = "report"
to = "self"
purpose = "report"
tier = "standard"
when = "status reports to the lead"
'''

    def setUp(self):
        from otto.bootstrap import comms as comms_dispatch
        from otto.cli import emitter

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        (self.root / "otto.toml").write_text(BASE + ROLES + self.LINES, encoding="utf-8")
        (self.root / "body.txt").write_text("blocked: x\ntried: y", encoding="utf-8")
        self.config = load_workspace(self.root, validate_registrations=False).config.comms
        self.dispatch = comms_dispatch
        comms_dispatch.wire(emitter)

    # -- the send path ------------------------------------------------------ #

    def _send_args(self, **overrides):
        fields = dict(
            comms_command="send", root=self.root, line_name="report", kind="DECISION",
            body_file=self.root / "body.txt", repo=self.REPO, issue=self.ISSUE,
            run="run-1", actor="orchestrator", actor_session="sess-orch",
            message_id="orch-1", reply_to=None, for_ask=None, json=False)
        fields.update(overrides)
        return SimpleNamespace(**fields)

    def _send_record(self, args):
        from otto.packs.boards.comms import plan_send

        binding = binding_for_session(self.config, args.actor_session)
        plan = plan_send(
            args.line_name, kind=args.kind,
            body=args.body_file.read_text(encoding="utf-8"), config=self.config,
            role=binding.role, binding=binding,
            scope=self.dispatch._comms_scope(self.config, binding),
            message_id=args.message_id)
        message = BoardMessage(
            run=args.run, message_id=plan.message_id, from_role=args.actor,
            to_role=plan.recipient, message_type=plan.kind, reply_to=None,
            body=plan.body, from_session=args.actor_session, to_session=None)
        return (message, "2026-12-22T01:00:00Z")

    def test_a_fresh_send_posts_and_never_reconciles(self):
        with patch.object(self.dispatch.board_post, "post",
                          return_value=(None, {"url": "https://example.test/1"})) as post:
            self.assertEqual(
                self.dispatch.run(self._send_args(), records=lambda probe: ()), 0)
        self.assertEqual(post.call_count, 1)
        self.assertIs(post.call_args.kwargs["reconcile"], False)

    def test_an_identical_send_reconciles_without_posting(self):
        args = self._send_args()
        record = self._send_record(args)
        with patch.object(self.dispatch.board_post, "post") as post:
            self.assertEqual(
                self.dispatch.run(args, records=lambda probe: (record,)), 0)
        post.assert_not_called()

    def test_a_conflicting_send_is_refused_before_any_post(self):
        args = self._send_args()
        record = self._send_record(args)
        conflict = (replace(record[0], body=record[0].body + "\nchanged"), record[1])
        with patch.object(self.dispatch.board_post, "post") as post:
            with self.assertRaises(ValueError):
                self.dispatch.run(args, records=lambda probe: (conflict,))
        post.assert_not_called()

    # -- the dive-record path ----------------------------------------------- #

    def _dive_args(self, **overrides):
        path = self.root / "deep.txt"
        path.write_text(self.DEEP, encoding="utf-8")
        fields = dict(root=self.root, slot="d@2026-12-22T18:00Z", role="orchestrator",
                      body_file=path, run="run-1", actor="orchestrator",
                      actor_session="sess-orch", to="self", to_session=None, json=False)
        fields.update(overrides)
        return SimpleNamespace(**fields)

    def _dive_workspace(self):
        return SimpleNamespace(config=SimpleNamespace(
            name="sample", deep_dive_log="banodoco/otto#839",
            board_type_extensions=None))

    def _dive_record(self, args):
        from otto.packs.boards.comms import plan_dive_record

        plan = plan_dive_record(self.DEEP, workspace="sample", role=args.role,
                                slot=args.slot, log="banodoco/otto#839")
        message = BoardMessage(
            run=args.run, message_id=plan.message_id, from_role=args.actor,
            to_role=args.to, message_type="DEEP", reply_to=None, body=plan.body,
            from_session=args.actor_session, to_session=args.actor_session)
        return (message, "2026-12-22T18:00:00Z")

    def test_a_fresh_dive_record_posts_and_never_reconciles(self):
        with patch.object(self.dispatch.board_post, "post",
                          return_value=(None, {"url": "https://example.test/1"})) as post:
            self.assertEqual(
                self.dispatch._comms_dive_record(
                    self._dive_args(), self._dive_workspace(), self.config,
                    records=lambda probe: ()), 0)
        self.assertEqual(post.call_count, 1)
        self.assertIs(post.call_args.kwargs["reconcile"], False)

    def test_an_identical_dive_record_reconciles_without_posting(self):
        args = self._dive_args()
        record = self._dive_record(args)
        with patch.object(self.dispatch.board_post, "post") as post:
            self.assertEqual(
                self.dispatch._comms_dive_record(
                    args, self._dive_workspace(), self.config,
                    records=lambda probe: (record,)), 0)
        post.assert_not_called()

    # -- a provisioned host resolves its profile with no environment -------- #

    def _provision(self, name, *, session, repo, poster, store):
        from otto.send import SQLiteStore

        home = self.root / "home"
        directory = home / ".config" / "otto" / "board-senders"
        directory.mkdir(parents=True, exist_ok=True)
        SQLiteStore(store).initialize()
        profile = directory / f"{name}.toml"
        profile.write_text(
            f'version = 1\nsession = "{session}"\nrepo = "{repo}"\n'
            f'poster = "{poster}"\nstore = "{store}"\n', encoding="utf-8")
        profile.chmod(0o600)
        return home, Path(store)

    def test_a_provisioned_host_resolves_the_sender_without_env(self):
        store = self.root / "shared-send.sqlite3"
        home, expected = self._provision(
            "orch", session="sess-orch", repo=self.REPO,
            poster="fixture-poster", store=store)
        env = {key: value for key, value in os.environ.items() if key not in (
            "OTTO_BOARD_POSTER", "OTTO_BOARD_SEND_STORE", "OTTO_LANE_ROLE")}
        env["HOME"] = str(home)
        args = self._send_args()
        with patch.dict(os.environ, env, clear=True):
            with self.dispatch._comms_sender(self.config, args):
                binding = effects.board_binding(self.REPO)
        self.assertEqual(binding, (expected.resolve(), "fixture-poster"))

    def test_the_send_path_resolves_the_profile_without_env(self):
        store = self.root / "shared-send.sqlite3"
        home, expected = self._provision(
            "orch", session="sess-orch", repo=self.REPO,
            poster="fixture-poster", store=store)
        env = {key: value for key, value in os.environ.items() if key not in (
            "OTTO_BOARD_POSTER", "OTTO_BOARD_SEND_STORE", "OTTO_LANE_ROLE")}
        env["HOME"] = str(home)
        seen = {}

        def fake_post(message, **kwargs):
            seen["binding"] = effects.board_binding(self.REPO)
            return None, {"url": "https://example.test/1"}

        with patch.dict(os.environ, env, clear=True):
            with patch.object(self.dispatch.board_post, "post", side_effect=fake_post):
                self.assertEqual(
                    self.dispatch.run(self._send_args(), records=lambda probe: ()), 0)
        self.assertEqual(seen["binding"], (expected.resolve(), "fixture-poster"))


class SendSessionRoutingTests(unittest.TestCase):
    """AF-D1 RC-2: ``comms send`` resolves the recipient session for the codec.

    ``run`` built its ``BoardMessage`` with ``to_session`` hardcoded ``None``, so
    ``board_codec`` refused every send -- ``missing board header field
    'to_session' for session routing`` -- before a single provider call. The
    resolution keys off the **resolved recipient role**, not the line's raw
    ``to`` spelling: ``plan_send`` returns the sender's own role for a line that
    resolves back to it (``to = "self"``), and the concrete recipient role for
    anyone else. These drive the real ``run()`` send path and prove the produced
    envelope parses back unchanged through the real codec.
    """

    LINES = '''
[[role.orchestrator.lines]]
name = "report"
to = "self"
purpose = "report"
tier = "standard"
when = "status reports to the lead"

[[role.orchestrator.lines]]
name = "brief-lead"
to = "lead"
purpose = "report"
tier = "standard"
when = "for a lead-facing brief"
'''

    def setUp(self):
        from otto.bootstrap import comms as comms_dispatch
        from otto.cli import emitter

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        (self.root / "otto.toml").write_text(BASE + ROLES + self.LINES, encoding="utf-8")
        (self.root / "body.txt").write_text("decision: d", encoding="utf-8")
        self.config = load_workspace(self.root, validate_registrations=False).config.comms
        self.dispatch = comms_dispatch
        comms_dispatch.wire(emitter)

    def _send_args(self, line_name):
        return SimpleNamespace(
            comms_command="send", root=self.root, line_name=line_name, kind="DECISION",
            body_file=self.root / "body.txt", repo="banodoco/otto", issue=174,
            run="run-1", actor="orchestrator", actor_session="sess-orch",
            message_id="orch-1", reply_to=None, for_ask=None, json=False)

    def _run(self, line_name):
        from otto.packs.boards.boards import format_message, parse_message

        captured = {}

        def fake_post(message, **kwargs):
            captured["message"] = message
            return None, {"url": "https://example.test/1"}

        with patch.object(self.dispatch.board_post, "post", side_effect=fake_post):
            self.assertEqual(
                self.dispatch.run(self._send_args(line_name), records=lambda probe: ()), 0)
        message = captured["message"]
        # The real codec -- not the mocked post -- is what the failing path skipped.
        self.assertEqual(parse_message(format_message(message)), message)
        return message

    def test_a_line_resolving_back_to_the_sender_routes_its_own_session(self):
        message = self._run("report")
        # ``plan_send`` returns the sender's own role here, never the literal "self".
        self.assertEqual(message.to_role, "orchestrator")
        self.assertEqual(message.to_session, "sess-orch")

    def test_a_line_to_another_role_routes_the_broadcast_session(self):
        message = self._run("brief-lead")
        self.assertEqual(message.to_role, "lead")
        self.assertEqual(message.to_session, "all")


if __name__ == "__main__":
    unittest.main()
