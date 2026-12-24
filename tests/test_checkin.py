"""The one ``check-in:`` line: parse and render, with the relay's own examples.

Otto owns the language; ``personal-relay`` runs the clocks. The grammar here is
the same one already live in ``personal-relay``'s ``otto_tools/aws_tick.py``
(``CHECK_IN``/``render_check_in``/``parse_check_in``), so a line written by
either side parses on the other. The pattern is asserted byte-for-byte, so any
drift between the two copies fails here rather than silently in production.
"""
from __future__ import annotations

import unittest

from otto.checkin import (CARRY_OVER_STATES, CHECK_IN, CHECK_IN_FIELDS, DEEP_FIELDS,
                          carry_over, is_unchanged, lint_flow_lines, parse_checkin,
                          parse_flow, render_checkin, render_dive_brief, render_flow)

#: The single line, exactly as ``personal-relay``'s ``aws_tick.CHECK_IN`` spells it.
RELAY_PATTERN = (
    r"^check-in: (ok|idle|blocked|failed) \| slot=(\S+) \| did=(\d+) \| blocked=(\d+)"
    r" \| ack=(none|\d+(?:,\d+)*) \| next=(none|\d{4}-\d\d-\d\dT\d\d:\d\dZ)$")
#: The architecture's illustrative line (§6.2).
EXAMPLE = ("check-in: ok | slot=timeline-fit@2026-12-22T18:10Z | did=3 | "
           "blocked=1 | ack=7889332493,7889332501 | next=2026-12-22T19:10Z")


class CheckInGrammarTest(unittest.TestCase):
    def test_the_grammar_is_byte_for_byte_the_relay_pattern(self):
        self.assertEqual(CHECK_IN.pattern, RELAY_PATTERN)
        self.assertEqual(CHECK_IN.flags & 8, 8)  # re.M, the line anchor
        self.assertEqual(CHECK_IN_FIELDS,
                         ("state", "slot", "did", "blocked", "ack", "next"))


class ParseTest(unittest.TestCase):
    def test_the_illustrative_line_parses(self):
        self.assertEqual(parse_checkin(EXAMPLE), {
            "state": "ok",
            "slot": "timeline-fit@2026-12-22T18:10Z",
            "did": 3,
            "blocked": 1,
            "ack": [7889332493, 7889332501],
            "next": "2026-12-22T19:10Z",
        })

    def test_it_is_read_off_the_top_of_a_body(self):
        body = EXAMPLE + "\n\nSome prose below the line.\n"
        self.assertEqual(parse_checkin(body)["slot"], "timeline-fit@2026-12-22T18:10Z")

    def test_none_ack_and_finished_next(self):
        line = ("check-in: idle | slot=w@2026-12-22T18:00Z | did=0 | blocked=0 "
                "| ack=none | next=none")
        self.assertEqual(parse_checkin(line), {
            "state": "idle", "slot": "w@2026-12-22T18:00Z", "did": 0,
            "blocked": 0, "ack": [], "next": None})

    def test_every_declared_state_parses(self):
        for state in ("ok", "idle", "blocked", "failed"):
            with self.subTest(state=state):
                line = (f"check-in: {state} | slot=x@2026-12-22T18:00Z | did=1 | "
                        "blocked=0 | ack=none | next=2026-12-22T19:00Z")
                self.assertEqual(parse_checkin(line)["state"], state)

    def test_absent_or_malformed_lines_are_none(self):
        for text in ("", None, "no line here", "check-in: ok\n",
                     # A statement (not a header field): never a check-in.
                     "STATUS: check-in: ok | slot=x@2026-12-22T18:00Z | did=0 "
                     "| blocked=0 | ack=none | next=none",
                     # Unknown state.
                     "check-in: green | slot=x@2026-12-22T18:00Z | did=0 | "
                     "blocked=0 | ack=none | next=none",
                     # A missing field (no ``next=``).
                     "check-in: ok | slot=x@2026-12-22T18:00Z | did=0 | "
                     "blocked=0 | ack=none",
                     # A ``next`` that is neither ``none`` nor a Z-minute stamp.
                     "check-in: ok | slot=x@2026-12-22T18:00Z | did=0 | "
                     "blocked=0 | ack=none | next=soon",
                     # A non-numeric ack.
                     "check-in: ok | slot=x@2026-12-22T18:00Z | did=0 | "
                     "blocked=0 | ack=abc | next=none"):
            with self.subTest(text=text):
                self.assertIsNone(parse_checkin(text))

    def test_the_illustrative_line_renders_exactly(self):
        self.assertEqual(
            render_checkin(state="ok", slot="timeline-fit@2026-12-22T18:10Z", did=3,
                   blocked=1, ack=[7889332493, 7889332501],
                   next_at="2026-12-22T19:10Z"), EXAMPLE)

    def test_none_defaults(self):
        self.assertEqual(
            render_checkin(state="idle", slot="w@2026-12-22T18:00Z"),
            "check-in: idle | slot=w@2026-12-22T18:00Z | did=0 | blocked=0 "
            "| ack=none | next=none")

    def test_render_then_parse_round_trips(self):
        line = render_checkin(state="blocked", slot="orchestrator@2026-12-22T18:00Z",
                      did=2, blocked=3, ack="none", next_at=None)
        self.assertEqual(parse_checkin(line), {
            "state": "blocked", "slot": "orchestrator@2026-12-22T18:00Z",
            "did": 2, "blocked": 3, "ack": [], "next": None})

    def test_a_rendered_line_re_parses_to_its_fields(self):
        line = render_checkin(state="OK", slot="s@2026-12-22T18:00Z", did=1, blocked=0,
                      ack=(7,), next_at="2026-12-22T19:00Z")
        self.assertEqual(parse_checkin(line)["state"], "ok")  # state is lower-cased
        self.assertEqual(parse_checkin(line)["ack"], [7])


_PREV = {"state": "idle", "slot": "s@2026-12-22T18:00Z", "did": 0, "blocked": 0,
         "ack": [], "next": "2026-12-22T19:00Z"}


class UnchangedTest(unittest.TestCase):
    def test_no_previous_is_changed(self):
        for previous in (None, {}):
            with self.subTest(previous=previous):
                self.assertFalse(is_unchanged(previous, dict(_PREV)))

    def test_identical_quiet_pulse_is_unchanged(self):
        self.assertTrue(is_unchanged(_PREV, dict(_PREV)))

    def test_a_real_count_is_a_delta(self):
        self.assertFalse(is_unchanged(_PREV, {**_PREV, "did": 1}))

    def test_a_handled_ask_is_a_delta(self):
        self.assertFalse(is_unchanged(_PREV, {**_PREV, "ack": [7889332493]}))

    def test_state_and_blocked_must_match(self):
        self.assertFalse(is_unchanged(_PREV, {**_PREV, "state": "blocked"}))
        self.assertFalse(is_unchanged(_PREV, {**_PREV, "blocked": 1}))


class CarryOverTest(unittest.TestCase):
    """``carry_over`` settles each prior item into one of the four states."""

    def test_the_four_states_are_declared_once(self):
        self.assertEqual(CARRY_OVER_STATES,
                         ("VERIFIED_MOVING", "PENDING", "RE_STALLED", "DROPPED"))

    def test_missing_prior_history_is_unknown_not_misconduct(self):
        result = carry_over("", "NOW: banodoco/otto#900 landed in 0abc123")
        self.assertFalse(result["known"])
        for state in ("verified_moving", "pending", "re_stalled", "dropped"):
            self.assertEqual(result[state], [])

    def test_verified_moving_needs_a_receipt(self):
        prev = "NOW: banodoco/otto#900 | expect 2026-12-24T04:00Z"
        cur = "LAST: banodoco/otto#900 | VERIFIED_MOVING | merged 0abc1234"
        result = carry_over(prev, cur, now="2026-12-24T03:00Z")
        self.assertTrue(result["known"])
        self.assertEqual(result["verified_moving"], ["banodoco/otto#900"])
        self.assertEqual(result["re_stalled"], [])

    def test_a_comment_or_nudge_alone_is_not_movement(self):
        prev = "NOW: banodoco/otto#900 | expect 2026-12-24T04:00Z"
        for nudge in ("LAST: banodoco/otto#900 commented on the PR",
                      "LAST: banodoco/otto#900 nudged the holder",
                      "LAST: banodoco/otto#900 pinged and bumped"):
            with self.subTest(nudge=nudge):
                result = carry_over(prev, nudge, now="2026-12-24T03:00Z")
                self.assertEqual(result["verified_moving"], [])
                self.assertEqual(result["re_stalled"], ["banodoco/otto#900"])

    def test_pending_before_expect_stays_pending(self):
        prev = "NOW: banodoco/otto#901 | expect 2026-12-24T05:00Z"
        cur = "LAST: banodoco/otto#901 | PENDING"
        result = carry_over(prev, cur, now="2026-12-24T04:00Z")
        self.assertEqual(result["pending"], ["banodoco/otto#901"])
        self.assertEqual(result["re_stalled"], [])

    def test_pending_past_expect_is_promoted_to_re_stalled(self):
        prev = "NOW: banodoco/otto#901 | expect 2026-12-24T05:00Z"
        cur = "LAST: banodoco/otto#901 | PENDING"
        result = carry_over(prev, cur, now="2026-12-24T06:00Z")
        self.assertEqual(result["pending"], [])
        self.assertEqual(result["re_stalled"], ["banodoco/otto#901"])

    def test_explicit_re_stalled_reads_as_re_stalled(self):
        prev = "NOW: banodoco/otto#902 | expect 2026-12-24T05:00Z"
        cur = "LAST: banodoco/otto#902 | RE_STALLED | holder changed"
        result = carry_over(prev, cur, now="2026-12-24T04:00Z")
        self.assertEqual(result["re_stalled"], ["banodoco/otto#902"])

    def test_an_item_missing_from_cur_is_dropped(self):
        prev = ("NOW: banodoco/otto#903 | expect 2026-12-24T05:00Z\n"
                "NOW: banodoco/otto#904 | expect 2026-12-24T05:00Z")
        cur = "LAST: banodoco/otto#903 | VERIFIED_MOVING | closed 9bcd1234"
        result = carry_over(prev, cur, now="2026-12-24T04:00Z")
        self.assertEqual(result["verified_moving"], ["banodoco/otto#903"])
        self.assertEqual(result["dropped"], ["banodoco/otto#904"])

    def test_prior_re_stalled_items_are_tracked_even_if_not_in_now(self):
        prev = ("RIGHT: banodoco/otto#905 | RE_STALLED | nudge ignored\n"
                "NOW: banodoco/otto#906 | expect 2026-12-24T05:00Z")
        cur = "LAST: banodoco/otto#906 | VERIFIED_MOVING | landed be1234"
        result = carry_over(prev, cur, now="2026-12-24T04:00Z")
        self.assertEqual(result["dropped"], ["banodoco/otto#905"])
        self.assertEqual(result["verified_moving"], ["banodoco/otto#906"])

    def test_a_claim_of_movement_without_a_receipt_is_refused(self):
        prev = "NOW: banodoco/otto#907 | expect 2026-12-24T05:00Z"
        cur = "LAST: banodoco/otto#907 | VERIFIED_MOVING"
        result = carry_over(prev, cur, now="2026-12-24T04:00Z")
        self.assertEqual(result["verified_moving"], [])
        self.assertEqual(result["re_stalled"], ["banodoco/otto#907"])

    def test_items_is_the_per_item_state_map(self):
        prev = ("NOW: banodoco/otto#908 | expect 2026-12-24T05:00Z\n"
                "NOW: banodoco/otto#909 | expect 2026-12-24T05:00Z")
        cur = ("LAST: banodoco/otto#908 | VERIFIED_MOVING | merged abc1234\n"
               "LAST: banodoco/otto#909 | PENDING")
        result = carry_over(prev, cur, now="2026-12-24T04:00Z")
        self.assertEqual(result["items"]["banodoco/otto#908"], "VERIFIED_MOVING")
        self.assertEqual(result["items"]["banodoco/otto#909"], "PENDING")

    def test_a_stall_past_expect_on_a_moved_item_is_still_movement(self):
        # A receipt outranks the clock: a settled item is never re-stalled.
        prev = "NOW: banodoco/otto#910 | expect 2026-12-24T03:00Z"
        cur = "LAST: banodoco/otto#910 | VERIFIED_MOVING | closed deadbeef"
        result = carry_over(prev, cur, now="2026-12-24T09:00Z")
        self.assertEqual(result["verified_moving"], ["banodoco/otto#910"])
        self.assertEqual(result["re_stalled"], [])

    def test_range_duplicates_count_once(self):
        prev = "NOW: banodoco/otto#911 | expect 2026-12-24T05:00Z"
        cur = ("LAST: banodoco/otto#911 | VERIFIED_MOVING | merged \
abc1234\n"
               "RIGHT: banodoco/otto#911 | merged abc1234")
        result = carry_over(prev, cur, now="2026-12-24T04:00Z")
        self.assertEqual(result["verified_moving"], ["banodoco/otto#911"])

    def test_one_state_lists_every_item_settled_into_it(self):
        prev = ("NOW: a/b#1 | expect 2026-12-24T05:00Z\n"
                "NOW: a/b#2 | expect 2026-12-24T05:00Z\n"
                "NOW: a/b#3 | expect 2026-12-24T05:00Z")
        cur = ("LAST: a/b#1 | VERIFIED_MOVING | merged abc1234\n"
               "LAST: a/b#2 | PENDING")
        result = carry_over(prev, cur, now="2026-12-24T04:00Z")
        self.assertEqual(sorted(result["verified_moving"]), ["a/b#1"])
        self.assertEqual(sorted(result["pending"]), ["a/b#2"])
        self.assertEqual(sorted(result["dropped"]), ["a/b#3"])

    def test_an_unreadable_now_stamp_is_unknown(self):
        result = carry_over("", "NOW: a/b#1 | expect 2026-12-24T05:00Z")
        self.assertFalse(result["known"])


class FlowLineTest(unittest.TestCase):
    GOOD = ("FLOW: FEED | evidence=runway=9h, 2 idle slots | "
            "ask=choose an accepted pack | reply-by=2026-12-22T21:00Z")

    def test_render_then_parse_round_trips(self):
        line = render_flow(decision="DRAIN", evidence="drain=11h", ask="finish the queue first",
                           reply_by="2026-12-23T06:00Z")
        self.assertEqual(parse_flow(line)["decision"], "DRAIN")
        self.assertEqual(parse_flow(line)["reply_by"], "2026-12-23T06:00Z")

    def test_a_malformed_decision_is_refused(self):
        with self.assertRaises(ValueError):
            render_flow(decision="HOLD", evidence="e", ask="a", reply_by="2026-12-23T06:00Z")

    def test_vague_or_multiline_lines_do_not_parse(self):
        # A two-line prompt is not the one-line FLOW the lint requires.
        self.assertIsNone(parse_flow("FLOW: FEED | evidence=runway=9h |\nask=go | "
                                     "reply-by=2026-12-22T21:00Z"))
        self.assertIsNone(parse_flow("FLOW: FEED | evidence= | ask=go | "
                                     "reply-by=2026-12-22T21:00Z"))

    def test_lint_reports_only_malformed_flow_lines(self):
        body = "Some prose.\n" + self.GOOD + "\nFLOW: FEED | evidence= | ask=x | reply-by=none\n"
        problems = lint_flow_lines(body)
        self.assertEqual(len(problems), 1)
        self.assertIn("line 3", problems[0])

    def test_lint_ignores_prose_that_merely_mentions_flow(self):
        self.assertEqual(lint_flow_lines("The FLOW: value is a dispatch payload field."), [])


class DiveBriefTest(unittest.TestCase):
    def test_pass_1_refuses_the_log_address(self):
        with self.assertRaises(ValueError):
            render_dive_brief(pass_no=1, scope="s", boards=["a/b#1"], window="w",
                              log="banodoco/otto#839")

    def test_pass_1_without_a_log_and_pass_2_with_one(self):
        brief = render_dive_brief(pass_no=1, scope="lane", boards=["a/b#1"], window="24h")
        self.assertIn("Pass 1 — blind", brief)
        self.assertIn("- a/b#1", brief)
        self.assertNotIn("deep dive log:", brief)
        overlay = render_dive_brief(pass_no=2, scope="lane", boards=["a/b#1"], window="24h",
                                    log="banodoco/otto#839")
        self.assertIn("deep dive log: banodoco/otto#839", overlay)

    def test_pass_2_needs_the_log(self):
        with self.assertRaises(ValueError):
            render_dive_brief(pass_no=2, scope="s", boards=[], window="w")

    def test_only_pass_1_or_2(self):
        with self.assertRaises(ValueError):
            render_dive_brief(pass_no=3, scope="s", boards=[], window="w")


if __name__ == "__main__":
    unittest.main()
