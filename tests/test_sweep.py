"""WR-4 focused proof: the board escalation vocabulary and the three 10-minute
sweep checks (``otto.runtime.sweep``) — fault dedup/routing, custody timeout and
receipt verification — plus the ``fault_key``/``expect`` header contract."""

from __future__ import annotations

import hashlib
import unittest

from otto.packs.boards import boards
from otto.packs.boards.boards import BoardFormatError, BoardMessage, fault_key, parse_message
from otto.runtime import sweep

EXTRA = {"TOOL-FAULT": "A machinery fault.", "ACK": "Acknowledge.",
         "NACK": "Reject.", "RULING": "Record a ruling (as DECISION)."}


def message(message_type, message_id="m-1", *, run="run-1", to_role="lead",
            to_session=None, reply_to=None, body="body\n", fault_key_=None,
            expect=None, from_role="worker", from_session=None):
    return BoardMessage(run, message_id, from_role, to_role, message_type, reply_to,
                        body, from_session=from_session, to_session=to_session,
                        fault_key=fault_key_, expect=expect)


def text(message):
    return boards.format_message(message, extra_types=EXTRA)


class FaultKey(unittest.TestCase):
    def test_fault_key_is_sha256_of_concatenation(self):
        self.assertEqual(fault_key("host-a", "boom"),
                         hashlib.sha256(b"host-aboom").hexdigest())
        self.assertNotEqual(fault_key("host-a", "boom"), fault_key("host-b", "boom"))
        self.assertNotEqual(fault_key("host-a", "boom"), fault_key("host-a", "bang"))

    def test_fault_key_requires_text_inputs(self):
        with self.assertRaises(BoardFormatError):
            fault_key("host-a", 1)


class HeaderVocabulary(unittest.TestCase):
    def test_fault_key_header_round_trips_on_tool_fault(self):
        key = fault_key("host-a", "boom")
        parsed = parse_message(
            f"run: run-1\nmessage_id: m-1\nfrom: worker\nto: lead\n"
            f"type: TOOL-FAULT\nreply_to: none\nfault_key: {key}\n\nboom\n",
            extra_types=EXTRA)
        self.assertEqual(parsed.fault_key, key)
        self.assertEqual(text(parsed),
                         f"run: run-1\nmessage_id: m-1\nfrom: worker\nto: lead\n"
                         f"type: TOOL-FAULT\nreply_to: none\nfault_key: {key}\n\nboom\n")

    def test_fault_key_only_on_tool_fault(self):
        key = fault_key("host-a", "boom")
        with self.assertRaises(BoardFormatError):
            parse_message(
                f"run: run-1\nmessage_id: m-1\nfrom: worker\nto: lead\n"
                f"type: STATUS\nreply_to: none\nfault_key: {key}\n\nx\n",
                extra_types=EXTRA)

    def test_fault_key_must_be_a_sha256_digest(self):
        with self.assertRaises(BoardFormatError):
            parse_message(
                "run: run-1\nmessage_id: m-1\nfrom: worker\nto: lead\n"
                "type: TOOL-FAULT\nreply_to: none\nfault_key: not-a-digest\n\nx\n",
                extra_types=EXTRA)

    def test_expect_header_only_on_decision(self):
        parsed = parse_message(
            "run: run-1\nmessage_id: m-1\nfrom: lead\nto: manager\n"
            "type: DECISION\nreply_to: none\nexpect: green PR\n\nruling\n",
            extra_types=EXTRA)
        self.assertEqual(parsed.expect, "green PR")
        ruling = parse_message(
            "run: run-1\nmessage_id: m-2\nfrom: lead\nto: manager\n"
            "type: RULING\nreply_to: none\nexpect: green PR\n\nruling\n",
            extra_types=EXTRA)
        self.assertEqual(ruling.expect, "green PR")
        with self.assertRaises(BoardFormatError):
            parse_message(
                "run: run-1\nmessage_id: m-1\nfrom: lead\nto: manager\n"
                "type: STATUS\nreply_to: none\nexpect: green PR\n\nx\n",
                extra_types=EXTRA)

    def test_nack_is_actionable_and_ack_informational(self):
        self.assertIn("NACK", boards._DEFAULT_ACTIONABLE_TYPES)
        self.assertIn("ACK", boards._INFORMATIONAL_TYPES)


class RouteFaults(unittest.TestCase):
    def test_repeated_tool_fault_with_one_key_posts_once_to_chairman(self):
        key = fault_key("host-a", "boom")
        actions = sweep.route_faults([
            message("TOOL-FAULT", "m-1", fault_key_=key),
            message("TOOL-FAULT", "m-2", fault_key_=key),
        ])
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].target, sweep.CHAIRMAN)
        self.assertEqual(actions[0].key, key)

    def test_distinct_fault_keys_each_route(self):
        actions = sweep.route_faults([
            message("TOOL-FAULT", "m-1", fault_key_=fault_key("a", "x")),
            message("TOOL-FAULT", "m-2", fault_key_=fault_key("b", "y")),
        ])
        self.assertEqual([a.key for a in actions],
                         [fault_key("a", "x"), fault_key("b", "y")])

    def test_blocked_stall_routes_to_lead_board(self):
        actions = sweep.route_faults([message("BLOCKED", "m-9")])
        self.assertEqual([(a.target, a.kind) for a in actions], [(sweep.LEAD, sweep.STALL)])

    def test_tool_fault_without_key_is_refused(self):
        with self.assertRaises(BoardFormatError):
            sweep.route_faults([message("TOOL-FAULT", "m-1")])


class VerifyReceipts(unittest.TestCase):
    def _decision(self, mid="d-1"):
        return message("DECISION", mid, expect="green PR")

    def test_nack_escalates(self):
        actions = sweep.verify_receipts(
            [self._decision()], [message("NACK", "r-1", reply_to="d-1")])
        self.assertEqual([(a.kind, a.target) for a in actions], [(sweep.NACK, sweep.LEAD)])

    def test_silence_escalates(self):
        actions = sweep.verify_receipts([self._decision()], [])
        self.assertEqual([a.kind for a in actions], [sweep.SILENT])

    def test_single_ack_is_settled(self):
        actions = sweep.verify_receipts(
            [self._decision()], [message("ACK", "r-1", reply_to="d-1")])
        self.assertEqual(actions, ())

    def test_duplicate_receipts_escalate(self):
        actions = sweep.verify_receipts(
            [self._decision()],
            [message("ACK", "r-1", reply_to="d-1"), message("ACK", "r-2", reply_to="d-1")])
        self.assertEqual([a.kind for a in actions], [sweep.DUPLICATE])

    def test_decision_without_expect_is_not_checked(self):
        d = message("DECISION", "d-1")
        self.assertEqual(sweep.verify_receipts([d], []), ())

    def test_ruling_with_expect_is_verified_by_sweep(self):
        r = message("RULING", "r-dec-1", expect="green PR")
        actions = sweep.sweep([r])
        self.assertEqual([(a.kind, a.key) for a in actions], [(sweep.SILENT, "r-dec-1")])
        self.assertEqual(sweep.sweep([r, message("ACK", "ack-1", reply_to="r-dec-1")]), ())


class _FakeRevert:
    holder = "fallback-lead"
    handoff = "handoff body"


class _FakeStore:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def sweep_expired_custody(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


class CustodyTimeout(unittest.TestCase):
    def test_expired_custody_routes_handoff_to_lead(self):
        store = _FakeStore(_FakeRevert())
        action = sweep.custody_timeout(store, now=1120.0, fallback="fallback-lead",
                                       board="banodoco/otto#590")
        self.assertEqual(action.target, sweep.LEAD)
        self.assertEqual(action.kind, sweep.CUSTODY_TIMEOUT)
        self.assertEqual(action.body, "handoff body")
        self.assertEqual(store.calls, [{"now": 1120.0, "fallback": "fallback-lead",
                                        "board": "banodoco/otto#590"}])

    def test_live_custody_yields_no_action(self):
        self.assertIsNone(sweep.custody_timeout(_FakeStore(None), now=1.0,
                                                fallback="fallback-lead"))


class CombinedSweep(unittest.TestCase):
    def test_sweep_runs_all_checks(self):
        key = fault_key("host-a", "boom")
        actions = sweep.sweep(
            [message("TOOL-FAULT", "m-1", fault_key_=key),
             message("TOOL-FAULT", "m-2", fault_key_=key),
             message("BLOCKED", "m-3"),
             message("DECISION", "d-1", expect="green PR"),
             message("NACK", "r-1", reply_to="d-1")],
            store=_FakeStore(_FakeRevert()), now=99.0, fallback="fallback-lead")
        kinds = sorted(a.kind for a in actions)
        self.assertEqual(kinds, sorted([sweep.FAULT, sweep.STALL, sweep.NACK,
                                        sweep.CUSTODY_TIMEOUT]))

    def test_sweep_without_store_skips_custody(self):
        actions = sweep.sweep([message("BLOCKED", "m-3")])
        self.assertEqual([a.kind for a in actions], [sweep.STALL])


if __name__ == "__main__":
    unittest.main()
