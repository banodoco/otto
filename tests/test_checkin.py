"""The one ``check-in:`` line: parse and render, with the relay's own examples.

Otto owns the language; ``personal-relay`` runs the clocks. The grammar here is
the same one already live in ``personal-relay``'s ``otto_tools/aws_tick.py``
(``CHECK_IN``/``render_check_in``/``parse_check_in``), so a line written by
either side parses on the other. The pattern is asserted byte-for-byte, so any
drift between the two copies fails here rather than silently in production.
"""
from __future__ import annotations

import unittest

from otto.packs.boards.checkin import CHECK_IN, CHECK_IN_FIELDS, DEEP_FIELDS, EVIDENCE_FIELDS, blocker_identities, is_unchanged, lint_checkin, lint_flow_lines, normalize_identity, parse_checkin, parse_evidence, parse_flow, parse_pulse, render_checkin, render_dive_brief, render_flow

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


def _pulse(*, state="blocked", slot="s@2026-12-22T18:00Z", did=0, blocked=1,
           ack="none", next_at="2026-12-22T19:00Z", evidence="gate: banodoco/otto#839"):
    """One evidence-bearing pulse body: the machine line plus its evidence below it."""
    line = render_checkin(state=state, slot=slot, did=did, blocked=blocked, ack=ack,
                          next_at=next_at)
    return line + "\n\nWRONG: the release train is stalled; owner=relay\n" + evidence + "\n"


class EvidenceLineTest(unittest.TestCase):
    """BC-3: the optional ``did-ref:``/``gate:``/``ask:`` lines below the line."""

    def test_the_first_line_still_parses_unchanged_with_evidence_below_it(self):
        body = _pulse(blocked=2, evidence="gate: banodoco/otto#839\nask: banodoco/otto#176")
        self.assertEqual(parse_checkin(body), {
            "state": "blocked", "slot": "s@2026-12-22T18:00Z", "did": 0, "blocked": 2,
            "ack": [], "next": "2026-12-22T19:00Z"})

    def test_every_declared_evidence_field_is_read_in_written_order(self):
        body = _pulse(blocked=2, evidence="did-ref: banodoco/otto#932\n"
                                          "gate: banodoco/otto#839\n"
                                          "ask: banodoco/otto#176")
        self.assertEqual(parse_evidence(body), {
            "did-ref": ["banodoco/otto#932"], "gate": ["banodoco/otto#839"],
            "ask": ["banodoco/otto#176"]})
        self.assertEqual(EVIDENCE_FIELDS, ("did-ref", "gate", "ask"))

    def test_a_legacy_line_with_no_evidence_reads_incomplete_not_invented(self):
        self.assertEqual(parse_evidence(_pulse(evidence="")),
                         {"did-ref": [], "gate": [], "ask": []})

    def test_none_declares_no_evidence_rather_than_an_identity_called_none(self):
        evidence = parse_evidence(_pulse(evidence="gate: none\nask: NONE\ndid-ref: none"))
        self.assertEqual(evidence, {"did-ref": [], "gate": [], "ask": []})

    def test_a_bare_field_or_a_prose_mention_is_not_evidence(self):
        self.assertEqual(parse_evidence(_pulse(evidence="gate:\nthe gate: is closed"))["gate"],
                         [])

    def test_blocker_identities_are_normalized_not_verbatim(self):
        self.assertEqual(blocker_identities(_pulse(evidence="gate:   Banodoco/Otto#839  ")),
                         ("banodoco/otto#839",))
        self.assertEqual(normalize_identity("  Banodoco/Otto#839  "), "banodoco/otto#839")

    def test_a_did_ref_evidences_work_done_and_is_never_a_blocker(self):
        self.assertEqual(blocker_identities(_pulse(evidence="did-ref: banodoco/otto#932")), ())


class SemanticPulseTest(unittest.TestCase):
    """BC-3: the comparison excludes the changing ``slot`` and reads evidence."""

    def test_a_changing_slot_and_re_worded_prose_are_not_a_delta(self):
        previous = parse_pulse(_pulse())
        current = parse_pulse(_pulse(slot="s@2026-12-22T21:00Z",
                                     next_at="2026-12-22T22:00Z",
                                     evidence="gate: banodoco/otto#839"))
        self.assertEqual(current["slot"], "s@2026-12-22T21:00Z")
        self.assertTrue(is_unchanged(previous, current))

    def test_a_re_spaced_or_re_cased_evidence_line_is_the_same_blocker(self):
        previous = parse_pulse(_pulse(evidence="gate: banodoco/otto#839"))
        current = parse_pulse(_pulse(evidence="gate:   Banodoco/Otto#839 "))
        self.assertTrue(is_unchanged(previous, current))

    def test_a_different_blocker_of_the_same_count_is_a_delta(self):
        previous = parse_pulse(_pulse())
        current = parse_pulse(_pulse(evidence="gate: banodoco/otto#932"))
        self.assertFalse(is_unchanged(previous, current))

    def test_a_new_failure_blocker_acknowledgement_first_observation_or_terminal_posts(self):
        previous = parse_pulse(_pulse())
        deltas = {
            "new failure": parse_pulse(_pulse(state="failed")),
            "newly discovered blocker": parse_pulse(
                _pulse(blocked=2, evidence="gate: banodoco/otto#839\nask: banodoco/otto#176")),
            "acknowledgement": parse_pulse(_pulse(ack=[7889332493])),
        }
        for name, current in deltas.items():
            with self.subTest(delta=name):
                self.assertFalse(is_unchanged(previous, current))
        self.assertFalse(is_unchanged(None, previous))                       # first observation
        self.assertFalse(is_unchanged(previous, {**previous, "next": None}))  # terminal outcome

    def test_a_new_or_changed_explanation_is_a_semantic_delta(self):
        previous = parse_pulse(_pulse(evidence=""))
        explanation = ("EXPLAINED: unaccounted:project:one | reason=waiting for owner | "
                       "receipt=https://github.com/Owner/Repo/issues/1 | "
                       "recheck=2026-12-22T19:30Z")
        current = parse_pulse(_pulse(evidence=explanation))
        self.assertFalse(is_unchanged(previous, current))
        for field, replacement in (
                ("reason=waiting for owner", "reason=waiting for review"),
                ("https://github.com/Owner/Repo/issues/1",
                 "https://github.com/owner/Repo/issues/1"),
                ("recheck=2026-12-22T19:30Z", "recheck=2026-12-22T20:30Z"),
                ("unaccounted:project:one", "unaccounted:project:two")):
            with self.subTest(field=field):
                changed = parse_pulse(_pulse(evidence=explanation.replace(field, replacement)))
                self.assertFalse(is_unchanged(current, changed))

    def test_identical_or_reordered_explanations_are_not_a_delta(self):
        first = ("EXPLAINED: concern:a | reason=hold A | receipt=https://github.com/a/b/1 | "
                 "recheck=2026-12-22T19:30Z")
        second = ("EXPLAINED: concern:b | reason=hold B | receipt=https://github.com/a/b/2 | "
                  "recheck=2026-12-22T19:30Z")
        previous = parse_pulse(_pulse(evidence=f"{first}\n{second}"))
        reordered = parse_pulse(_pulse(evidence=f"{second}\n{first}"))
        self.assertTrue(is_unchanged(previous, reordered))
        subset = parse_pulse(_pulse(evidence=f"  `{second}`"))
        self.assertTrue(is_unchanged(previous, subset))
        self.assertFalse(is_unchanged(parse_pulse(_pulse(evidence="")), subset))

    def test_missing_later_explanation_lines_do_not_withdraw_or_renew_them(self):
        explanation = ("EXPLAINED: concern:a | reason=waiting for owner | "
                       "receipt=https://github.com/a/b/1 | recheck=2026-12-22T19:30Z")
        previous = parse_pulse(_pulse(evidence=explanation))
        later = parse_pulse(_pulse(slot="s@2026-12-22T20:00Z",
                                   next_at="2026-12-22T21:00Z",
                                   evidence=""))
        self.assertNotIn("explained", later)
        self.assertTrue(is_unchanged(previous, later))


class CheckinLintTest(unittest.TestCase):
    """BC-3: the structural rules an authored check-in body must satisfy."""

    def test_a_clean_routine_check_in_has_no_problems(self):
        self.assertEqual(lint_checkin(_pulse(state="idle", blocked=0, evidence="")), [])
        self.assertEqual(lint_checkin(_pulse()), [])
        self.assertEqual(lint_checkin(_pulse(
            blocked=2, evidence="gate: banodoco/otto#839\nask: banodoco/otto#176")), [])

    def test_a_non_integer_or_negative_count_is_a_problem(self):
        for spelling, field in (("did=2,3", "did"), ("did=-1", "did"),
                                ("blocked=two", "blocked")):
            with self.subTest(count=spelling):
                problems = lint_checkin(
                    f"check-in: ok | slot=s@2026-12-22T18:00Z | did=0 | blocked=0 | "
                    f"ack=none | next=none".replace(f"{field}=0", spelling))
                self.assertTrue(any(f"{field}=" in p and "nonnegative integer" in p
                                    for p in problems), problems)

    def test_a_non_integer_ack_is_a_problem(self):
        problems = lint_checkin("check-in: ok | slot=s@2026-12-22T18:00Z | did=0 | "
                                "blocked=0 | ack=abc | next=none")
        self.assertTrue(any("ack=abc" in p for p in problems), problems)

    def test_a_blocked_count_without_a_gate_or_ask_is_a_problem(self):
        problems = lint_checkin(_pulse(blocked=2, evidence="gate: banodoco/otto#839"))
        self.assertTrue(any("blocked=2" in p and "gate/ask" in p for p in problems), problems)
        # ``did-ref:`` evidences work done, so it never satisfies a blocked count.
        again = lint_checkin(_pulse(blocked=2,
                                   evidence="did-ref: banodoco/otto#839\nask: banodoco/otto#176"))
        self.assertTrue(any("blocked=2" in p for p in again), again)

    def test_a_malformed_line_is_a_problem(self):
        problems = lint_checkin("check-in: ok | slot=s@2026-12-22T18:00Z | did=0 | "
                                "blocked=0 | ack=none | next=soon")
        self.assertTrue(any("declared grammar" in p for p in problems), problems)

    def test_a_slot_claimed_twice_in_one_message_is_a_problem(self):
        line = render_checkin(state="idle", slot="s@2026-12-22T18:00Z")
        problems = lint_checkin(line + "\n\n" + line + "\n")
        self.assertTrue(any("claimed twice" in p for p in problems), problems)

    def test_a_body_that_does_not_open_with_a_check_in_carries_none_to_lint(self):
        self.assertEqual(lint_checkin("Some prose first.\ncheck-in: nonsense\n"), [])
        self.assertEqual(lint_checkin(""), [])
        self.assertEqual(lint_checkin(None), [])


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
