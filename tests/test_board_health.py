"""HB-4: board roster and six health signals over fixture boards.

Every signal is raised on a fixture board, and each threshold is shown to
come from settings (in-module defaults or a --settings JSON file) rather
than being hard-coded in the signal logic. Live-mode collection is proved
through HB-2a's ConditionalBoardReader over a fake transport: a second
collect of an unchanged board is a cache hit.
"""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

from otto import health
from otto.boards import (
    BoardMessage, ConditionalBoardReader, FetchResult, format_message)
from otto.cli import main
from otto.health import (
    CanonicalDependency, HealthError, ObservedMessage, board_health,
    collect_from_board, health_settings, load_fixture, load_settings)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
EXTRA = {"MERGED": "Accepted task integrated.", "REVIEW": "Independent review.",
         "TICK": "Scheduled tick started."}


def msg(message_id, *, frm="worker", frm_session="work-1", to="lead",
        to_session="lead-1", kind="STATUS", reply_to=None, body="tick\n",
        run="run-1"):
    return BoardMessage(run, message_id, frm, to, kind, reply_to, body,
                        from_session=frm_session, to_session=to_session)


def obs(message, comment_id, when, **kwargs):
    return ObservedMessage(message=message, comment_id=comment_id,
                           segment_issue=1, observed_at=when,
                           body=message.body if message else "", **kwargs)


def signals(report, name):
    return [f for f in report["findings"] if f["signal"] == name]


class QuietTests(unittest.TestCase):
    def member(self, **overrides):
        # Half-hourly slots are minute-of-day values every 30 minutes, so
        # due slots actually occur inside a 10:00-12:00 test window.
        base = {"role": "worker", "session": "work-1", "host": "omp-relay",
                "slots": list(range(0, 1440, 30)),
                "scheduler_coverage": "supported"}
        return {**base, **overrides}

    def test_missed_slots_raise_quiet(self):
        settings = health_settings({"members": [self.member()]})
        report = board_health([], settings, now=NOW)
        quiet = signals(report, "quiet")
        self.assertEqual(len(quiet), 1)
        self.assertEqual(quiet[0]["subject"], "worker/work-1")
        self.assertIn("quiet_missed_slots=2", quiet[0]["threshold"])
        self.assertIn("quiet_window_hours=48", quiet[0]["threshold"])
        self.assertIn("slot_lateness_minutes=10", quiet[0]["threshold"])
        self.assertEqual(quiet[0]["config_source"], "default (otto/health.py)")
        self.assertEqual(report["signal_coverage"]["quiet"]["state"],
                         "measured-unhealthy")

    def test_ticks_serving_slots_clear_quiet(self):
        settings = health_settings({"members": [self.member()],
                                    "quiet_window_hours": 2})
        # Due slots 10:00/10:30/11:00/11:30; an explicit TICK ten minutes
        # late on each still serves its own slot.
        ticks = [obs(msg(f"t-{i}", kind="TICK", to="manager",
                         to_session="mgr-1"), i + 1,
                     NOW - timedelta(hours=2) + timedelta(minutes=30 * i + 10))
                 for i in range(4)]
        report = board_health(ticks, settings, now=NOW)
        self.assertEqual(signals(report, "quiet"), [])

    def test_status_posts_do_not_serve_slots(self):
        settings = health_settings({"members": [self.member()],
                                    "quiet_window_hours": 2})
        # Ordinary STATUS activity at slot times is not tick evidence:
        # scheduled execution may have stopped while posts continue.
        posts = [obs(msg(f"s-{i}", kind="STATUS", to="manager",
                         to_session="mgr-1"), i + 1,
                     NOW - timedelta(hours=2) + timedelta(minutes=30 * i + 10))
                 for i in range(4)]
        quiet = signals(board_health(posts, settings, now=NOW), "quiet")
        self.assertEqual(len(quiet), 1)
        self.assertEqual(quiet[0]["coverage"], "complete")

    def test_due_and_lateness_boundaries(self):
        # Single 10:00 slot, 10-minute lateness, missed threshold 1.
        member = self.member(slots=[600])
        settings = health_settings({"members": [member],
                                    "quiet_window_hours": 2,
                                    "quiet_missed_slots": 1,
                                    "slot_lateness_minutes": 10})
        at = lambda hh, mm: NOW.replace(hour=hh, minute=mm)
        # 10:09: deadline 10:10 has not passed, so no slot is due yet.
        self.assertEqual(signals(board_health([], settings, now=at(10, 9)),
                                 "quiet"), [])
        # 10:10 exactly: the slot is due and missed without tick evidence.
        quiet = signals(board_health([], settings, now=at(10, 10)), "quiet")
        self.assertEqual(len(quiet), 1)
        self.assertIn("missed 1 of 1", quiet[0]["observed"])
        # A tick starting exactly at the 10:10 deadline serves the slot.
        tick = obs(msg("t-exact", kind="TICK", to="manager",
                       to_session="mgr-1"), 1, at(10, 10))
        self.assertEqual(signals(board_health([tick], settings, now=at(10, 10)),
                                 "quiet"), [])
        # A 10:40 tick serves the 10:30 slot it owns, not the 10:00 slot.
        half = health_settings({
            "members": [self.member(slots=[600, 630])],
            "quiet_window_hours": 2, "quiet_missed_slots": 1,
            "slot_lateness_minutes": 10})
        late = obs(msg("t-late", kind="TICK", to="manager",
                       to_session="mgr-1"), 1, at(10, 40))
        quiet = signals(board_health([late], half, now=NOW), "quiet")
        self.assertEqual(len(quiet), 1)
        self.assertIn("missed 1 of 2", quiet[0]["observed"])

    def test_unsupported_scheduler_is_unknown_not_conclusively_quiet(self):
        for coverage in ("unsupported", "unknown"):
            with self.subTest(coverage=coverage):
                settings = health_settings({"members": [
                    self.member(scheduler_coverage=coverage)]})
                quiet = signals(board_health([], settings, now=NOW), "quiet")
                self.assertEqual(len(quiet), 1)
                self.assertEqual(quiet[0]["coverage"], "unknown")
                self.assertIn(coverage, quiet[0]["observed"])

    def test_threshold_comes_from_settings(self):
        settings = health_settings({"members": [self.member()],
                                    "quiet_missed_slots": 999})
        report = board_health([], settings, now=NOW)
        self.assertEqual(signals(report, "quiet"), [])

    def test_declared_member_without_slots_is_not_quiet(self):
        settings = health_settings({"members": [self.member(slots=[])]})
        self.assertEqual(signals(board_health([], settings, now=NOW), "quiet"), [])

    def test_undeclared_scheduler_coverage_is_unknown_not_measured_quiet(self):
        # Declared slots alone cannot produce a measured quiet verdict:
        # without an explicit scheduler_coverage declaration the
        # capability stays unknown.
        member = self.member()
        del member["scheduler_coverage"]
        settings = health_settings({"members": [member]})
        self.assertEqual(settings.get("members")[0]["scheduler_coverage"],
                         "unknown")
        report = board_health([], settings, now=NOW)
        quiet = signals(report, "quiet")
        self.assertEqual(len(quiet), 1)
        self.assertEqual(quiet[0]["coverage"], "unknown")
        self.assertIn("unknown", quiet[0]["observed"])
        self.assertEqual(report["signal_coverage"]["quiet"]["state"],
                         "unevaluable")
        entry = report["roster"][0]
        self.assertEqual(entry["scheduler_coverage"], "unknown")
        self.assertEqual(entry["coverage"]["scheduler"], "unknown")

    def test_malformed_tick_timestamp_cannot_serve_or_measure_quiet(self):
        member = self.member(slots=[600])
        settings = health_settings({"members": [member],
                                    "quiet_window_hours": 2,
                                    "quiet_missed_slots": 1,
                                    "slot_lateness_minutes": 10})
        at = lambda hh, mm: NOW.replace(hour=hh, minute=mm)
        # Observed at a serving time, but the explicit tick-started line
        # is malformed: it must not fall back to observed_at, serve the
        # slot, or support a conclusive measured-quiet verdict.
        tick = obs(msg("t-bad", kind="TICK", to="manager",
                       to_session="mgr-1",
                       body="tick-started: not-a-time\n"), 1, at(10, 5))
        quiet = signals(board_health([tick], settings, now=at(10, 10)),
                        "quiet")
        self.assertEqual(len(quiet), 1)
        self.assertEqual(quiet[0]["coverage"], "unknown")
        self.assertNotIn("missed 1 of 1", quiet[0]["observed"])

    def test_ambiguous_slot_identity_cannot_serve_or_measure_quiet(self):
        member = self.member(slots=[600])
        settings = health_settings({"members": [member],
                                    "quiet_window_hours": 2,
                                    "quiet_missed_slots": 1,
                                    "slot_lateness_minutes": 10})
        at = lambda hh, mm: NOW.replace(hour=hh, minute=mm)
        tick = obs(msg("t-amb", kind="TICK", to="manager",
                       to_session="mgr-1",
                       body="scheduled-for: 2026-12-10T10:00:00Z\n"
                            "scheduled-for: 2026-12-10T09:30:00Z\n"
                            "tick-started: 2026-12-10T10:05:00Z\n"),
                   1, at(10, 5))
        quiet = signals(board_health([tick], settings, now=at(10, 10)),
                        "quiet")
        self.assertEqual(len(quiet), 1)
        self.assertEqual(quiet[0]["coverage"], "unknown")

    def test_scheduled_for_binds_tick_to_its_own_slot(self):
        member = self.member(slots=[600])
        settings = health_settings({"members": [member],
                                    "quiet_window_hours": 2,
                                    "quiet_missed_slots": 1,
                                    "slot_lateness_minutes": 10})
        at = lambda hh, mm: NOW.replace(hour=hh, minute=mm)
        # A valid tick explicitly bound to 10:00 serves only that slot.
        bound = obs(msg("t-bound", kind="TICK", to="manager",
                        to_session="mgr-1",
                        body="scheduled-for: 2026-12-10T10:00:00Z\n"
                             "tick-started: 2026-12-10T10:10:00Z\n"),
                    1, at(10, 10))
        self.assertEqual(signals(board_health([bound], settings,
                                              now=at(10, 10)), "quiet"), [])
        # Bound to the previous slot it does not serve 10:00: measured miss.
        wrong = obs(msg("t-wrong", kind="TICK", to="manager",
                        to_session="mgr-1",
                        body="scheduled-for: 2026-12-10T09:30:00Z\n"
                             "tick-started: 2026-12-10T10:05:00Z\n"),
                    1, at(10, 5))
        quiet = signals(board_health([wrong], settings, now=at(10, 10)),
                        "quiet")
        self.assertEqual(len(quiet), 1)
        self.assertEqual(quiet[0]["coverage"], "complete")
        self.assertIn("missed 1 of 1", quiet[0]["observed"])


class AskTests(unittest.TestCase):
    def ask(self, when, message_id="ask-1"):
        return obs(msg(message_id, kind="REQUEST", body="decision please\n"),
                   1, when)

    def test_old_unanswered_ask_to_lead(self):
        report = board_health([self.ask(NOW - timedelta(hours=48))],
                              health_settings(), now=NOW)
        asks = signals(report, "unanswered-ask")
        self.assertEqual(len(asks), 1)
        self.assertEqual(asks[0]["subject"], "ask-1")
        self.assertEqual(asks[0]["responsible_role"], "lead")

    def test_lead_reply_answers_but_a_stranger_reply_does_not(self):
        ask = self.ask(NOW - timedelta(hours=48))
        from_lead = obs(msg("a-1", frm="lead", frm_session="lead-1", to="worker",
                            to_session="work-1", kind="DECISION",
                            reply_to="ask-1", body="ruled\n"),
                        2, NOW - timedelta(hours=1))
        report = board_health([ask, from_lead], health_settings(), now=NOW)
        self.assertEqual(signals(report, "unanswered-ask"), [])
        from_worker = obs(msg("a-2", frm="worker", reply_to="ask-1",
                              body="bumped\n"), 2, NOW - timedelta(hours=1))
        report = board_health([ask, from_worker], health_settings(), now=NOW)
        self.assertEqual(len(signals(report, "unanswered-ask")), 1)

    def test_status_reply_from_addressee_does_not_answer(self):
        # Negative witness: STATUS/progress with the correct reply_to from
        # the exact addressed actor still leaves the ask open.
        ask = self.ask(NOW - timedelta(hours=48))
        progress = obs(msg("a-progress", frm="lead", frm_session="lead-1",
                           to="worker", to_session="work-1", kind="STATUS",
                           reply_to="ask-1", body="investigating\n"),
                       2, NOW - timedelta(hours=1))
        report = board_health([ask, progress], health_settings(), now=NOW)
        subjects = [f["subject"] for f in signals(report, "unanswered-ask")]
        self.assertIn("ask-1", subjects)

    def test_status_supersession_text_does_not_resolve(self):
        ask = self.ask(NOW - timedelta(hours=48))
        incidental = obs(msg("s-1", kind="STATUS",
                             body="supersedes: ask-1\nnever mind\n"),
                         2, NOW - timedelta(hours=47))
        report = board_health([ask, incidental], health_settings(), now=NOW)
        subjects = [f["subject"] for f in signals(report, "unanswered-ask")]
        self.assertIn("ask-1", subjects)

    def test_asker_supersession_resolves(self):
        ask = self.ask(NOW - timedelta(hours=48))
        replacement = obs(msg("ask-2", kind="REQUEST", reply_to="ask-1",
                              body="supersedes: ask-1\nnew ask\n"),
                          2, NOW - timedelta(hours=47))
        report = board_health([ask, replacement], health_settings(), now=NOW)
        subjects = [f["subject"] for f in signals(report, "unanswered-ask")]
        self.assertNotIn("ask-1", subjects)
        self.assertIn("ask-2", subjects)  # the replacement itself is still open

    def test_answer_to_unrelated_participant_does_not_discharge(self):
        # The addressed Lead replies to the exact ask, but addresses the
        # answer to an unrelated participant instead of the asker: the
        # asker's obligation is not discharged.
        ask = self.ask(NOW - timedelta(hours=48))
        sideways = obs(msg("a-side", frm="lead", frm_session="lead-1",
                           to="bystander", to_session="by-1",
                           kind="DECISION", reply_to="ask-1",
                           body="ruled\n"),
                       2, NOW - timedelta(hours=1))
        report = board_health([ask, sideways], health_settings(), now=NOW)
        subjects = [f["subject"] for f in signals(report, "unanswered-ask")]
        self.assertIn("ask-1", subjects)
        # The same answer addressed back to the original asker discharges.
        home = obs(msg("a-home", frm="lead", frm_session="lead-1",
                       to="worker", to_session="work-1", kind="DECISION",
                       reply_to="ask-1", body="ruled\n"),
                   2, NOW - timedelta(hours=1))
        report = board_health([ask, home], health_settings(), now=NOW)
        self.assertEqual(signals(report, "unanswered-ask"), [])

    def test_status_cannot_be_declared_a_resolution_type(self):
        # Progress must never be configurable into resolution.
        for name in ("answer_types", "supersession_types"):
            with self.subTest(setting=name):
                with self.assertRaisesRegex(HealthError, "STATUS"):
                    health_settings({name: ["STATUS", "DECISION"]})

    def test_age_threshold_comes_from_settings(self):
        ask = self.ask(NOW - timedelta(hours=10))
        default = board_health([ask], health_settings(), now=NOW)
        self.assertEqual(signals(default, "unanswered-ask"), [])
        lowered = health_settings({"unanswered_ask_after_hours": 5})
        finding = signals(board_health([ask], lowered, now=NOW),
                          "unanswered-ask")[0]
        self.assertIn("unanswered_ask_after_hours=5", finding["threshold"])
        self.assertEqual(finding["config_source"], "health settings")


class LoadTests(unittest.TestCase):
    def test_total_and_per_actor_thresholds_from_settings(self):
        posts = [obs(msg(f"s-{i}", to="manager", to_session="mgr-1"), i + 1,
                     NOW - timedelta(hours=1)) for i in range(4)]
        settings = health_settings({"load_max_total": 3, "load_max_per_actor": 99})
        findings = signals(board_health(posts, settings, now=NOW), "load")
        self.assertEqual([f["subject"] for f in findings], ["board"])
        raised = health_settings({"load_max_total": 100})
        self.assertEqual(signals(board_health(posts, raised, now=NOW), "load"), [])
        per_actor = health_settings({"load_max_total": 100, "load_max_per_actor": 2})
        findings = signals(board_health(posts, per_actor, now=NOW), "load")
        self.assertEqual([f["subject"] for f in findings], ["worker"])

    def test_untimed_posts_are_unevaluable_never_healthy(self):
        # 100 untimed live posts against a limit of 50: load cannot be
        # measured, so it is unevaluable -- never a healthy zero.
        posts = [obs(msg(f"s-{i}", to="manager", to_session="mgr-1"), i + 1,
                     None) for i in range(100)]
        report = board_health(posts, health_settings(), now=NOW)
        findings = signals(report, "load")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["coverage"], "unevaluable")
        self.assertEqual(report["signal_coverage"]["load"]["state"],
                         "unevaluable")
        self.assertIn("load", report["unevaluable_signals"])

    def test_timed_excess_with_untimed_is_measured_unhealthy_partial(self):
        timed = [obs(msg(f"t-{i}", to="manager", to_session="mgr-1"), i + 1,
                     NOW - timedelta(hours=1)) for i in range(4)]
        untimed = [obs(msg("u-1", to="manager", to_session="mgr-1"), 9, None)]
        settings = health_settings({"load_max_total": 3,
                                    "load_max_per_actor": 99})
        report = board_health(timed + untimed, settings, now=NOW)
        findings = signals(report, "load")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["coverage"], "partial")
        self.assertEqual(report["signal_coverage"]["load"]["state"],
                         "measured-unhealthy")

    def test_posts_outside_window_do_not_count(self):
        old = [obs(msg(f"s-{i}"), i + 1, NOW - timedelta(hours=72))
               for i in range(4)]
        settings = health_settings({"load_max_total": 1})
        self.assertEqual(signals(board_health(old, settings, now=NOW), "load"), [])


class MergeTests(unittest.TestCase):
    def merge(self, body="task: HB-9\nhead: abc123\n"):
        return obs(msg("m-1", kind="MERGED", to="manager", to_session="mgr-1",
                       body=body), 1, NOW - timedelta(hours=2))

    def test_merge_without_review_and_incomplete_close(self):
        report = board_health([self.merge()], health_settings(), now=NOW)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)
        closed = signals(report, "closed-line")
        self.assertEqual(len(closed), 1)
        self.assertIn("evidence", closed[0]["observed"])

    def review(self, comment_id, when, body="task: HB-9\nhead: abc123\nverdict: ACCEPT\nreceipt: rcpt-1\n",
               frm="manager", frm_session="mgr-1"):
        return obs(msg(f"r-{comment_id}", frm=frm, frm_session=frm_session,
                       to="worker", kind="REVIEW", body=body),
                   comment_id, when)

    def test_exact_accepting_review_clears_merge_only(self):
        # Valid PRE-MERGE independent acceptance (normal order) clears.
        settings = health_settings({"reviewer_roles": ["manager"]})
        review = self.review(1, NOW - timedelta(hours=3))
        merge = self.merge("task: HB-9\nhead: abc123\nevidence: proof-1\n")
        merge = obs(merge.message, 2, NOW - timedelta(hours=2))
        report = board_health([review, merge], settings, now=NOW)
        self.assertEqual(signals(report, "merge-without-review"), [])
        self.assertEqual(signals(report, "closed-line"), [])
        # A review posted after the merge is also matching evidence.
        late = self.merge("task: HB-9\nhead: abc123\nevidence: proof-1\n")
        after = self.review(2, NOW - timedelta(hours=1))
        report = board_health([late, after], settings, now=NOW)
        self.assertEqual(signals(report, "merge-without-review"), [])

    def test_empty_reviewer_roles_authorize_nobody(self):
        merge = self.merge("task: HB-9\nhead: abc123\nevidence: proof-1\n")
        review = self.review(2, NOW - timedelta(hours=1))
        report = board_health([merge, review], health_settings(), now=NOW)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)

    def test_missing_candidate_identity_cannot_verify(self):
        settings = health_settings({"reviewer_roles": ["manager"]})
        merge = self.merge("task: HB-9\nevidence: proof-1\n")
        review = self.review(2, NOW - timedelta(hours=1))
        report = board_health([merge, review], settings, now=NOW)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)
        closed = signals(report, "closed-line")
        self.assertEqual(len(closed), 1)
        self.assertIn("head", closed[0]["observed"])

    def test_unrelated_accept_cannot_clear_merge(self):
        settings = health_settings({"reviewer_roles": ["manager"]})
        merge = self.merge("task: HB-9\nhead: abc123\nevidence: proof-1\n")
        unrelated = self.review(
            2, NOW - timedelta(hours=1),
            body="task: HB-9\nhead: other999\nverdict: ACCEPT\n")
        report = board_health([merge, unrelated], settings, now=NOW)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)

    def test_duplicate_head_is_ambiguous_and_cannot_verify(self):
        settings = health_settings({"reviewer_roles": ["manager"]})
        merge = self.merge(
            "task: HB-9\nhead: abc123\nhead: def456\nevidence: proof-1\n")
        review = self.review(2, NOW - timedelta(hours=1))
        report = board_health([merge, review], settings, now=NOW)
        closed = signals(report, "closed-line")
        self.assertEqual(len(closed), 1)
        self.assertIn("ambiguous", closed[0]["observed"])
        self.assertIn("head", closed[0]["observed"])
        self.assertEqual(len(signals(report, "merge-without-review")), 1)

    def test_prose_accept_and_wrong_reviewer_do_not_clear(self):
        merge = self.merge()
        prose = obs(msg("r-1", frm="manager", frm_session="mgr-1", to="worker",
                        kind="REVIEW", body="Looks like ACCEPT to me\n"),
                    2, NOW - timedelta(hours=1))
        settings = health_settings({"reviewer_roles": ["manager"]})
        report = board_health([merge, prose], settings, now=NOW)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)
        wrong_role = obs(msg("r-2", frm="worker", to="lead", kind="REVIEW",
                             body="task: HB-9\nhead: abc123\nverdict: ACCEPT\n"),
                         3, NOW - timedelta(hours=1))
        report = board_health([merge, wrong_role], settings, now=NOW)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)

    def test_required_close_fields_come_from_settings(self):
        settings = health_settings({"close_required_fields": ["task"]})
        report = board_health([self.merge()], settings, now=NOW)
        self.assertEqual(signals(report, "closed-line"), [])

    def test_close_identity_mandatory_even_when_settings_omit_it(self):
        # Omitting head/task from close_required_fields must not let a
        # close with no candidate identity pass.
        settings = health_settings(
            {"close_required_fields": ["task", "evidence"]})
        no_head = self.merge("task: HB-9\nevidence: proof-1\n")
        closed = signals(board_health([no_head], settings, now=NOW),
                         "closed-line")
        self.assertEqual(len(closed), 1)
        self.assertIn("head", closed[0]["observed"])
        settings = health_settings(
            {"close_required_fields": ["head", "evidence"]})
        no_task = self.merge("head: abc123\nevidence: proof-1\n")
        closed = signals(board_health([no_task], settings, now=NOW),
                         "closed-line")
        self.assertEqual(len(closed), 1)
        self.assertIn("task", closed[0]["observed"])

    def _assigned_settings(self, **overrides):
        base = {
            "reviewer_roles": [],
            "review_workflows": {"standard": "required",
                                 "docs-only": "not-required"},
            "review_assignments": [{
                "task": "HB-9", "reviewer_role": "manager",
                "reviewer_session": "mgr-1", "round": "r1",
                "workflow": "standard"}],
        }
        base.update(overrides)
        return health_settings(base)

    def _workflow_merge(self, workflow="standard", round_name="r1"):
        return self.merge(
            f"task: HB-9\nhead: abc123\nevidence: proof-1\n"
            f"workflow: {workflow}\nround: {round_name}\n")

    def test_assigned_review_with_round_workflow_and_receipt_clears(self):
        settings = self._assigned_settings()
        review = self.review(
            1, NOW - timedelta(hours=3),
            body="task: HB-9\nhead: abc123\nverdict: ACCEPT\n"
                 "receipt: rcpt-1\nworkflow: standard\nround: r1\n")
        merge = obs(self._workflow_merge().message, 2,
                    NOW - timedelta(hours=2))
        report = board_health([review, merge], settings, now=NOW)
        self.assertEqual(signals(report, "merge-without-review"), [])
        self.assertEqual(signals(report, "closed-line"), [])

    def test_unassigned_or_unbound_review_cannot_clear_assigned_merge(self):
        settings = self._assigned_settings()
        merge = self._workflow_merge()
        cases = {
            # A globally plausible reviewer who is not the assigned one.
            "unassigned reviewer": self.review(
                2, NOW - timedelta(hours=1), frm="lead",
                frm_session="lead-1",
                body="task: HB-9\nhead: abc123\nverdict: ACCEPT\n"
                     "receipt: rcpt-1\nworkflow: standard\nround: r1\n"),
            # The assigned reviewer, but the wrong review round.
            "wrong round": self.review(
                2, NOW - timedelta(hours=1),
                body="task: HB-9\nhead: abc123\nverdict: ACCEPT\n"
                     "receipt: rcpt-1\nworkflow: standard\nround: r9\n"),
            # The assigned reviewer in an unrelated workflow context.
            "wrong workflow": self.review(
                2, NOW - timedelta(hours=1),
                body="task: HB-9\nhead: abc123\nverdict: ACCEPT\n"
                     "receipt: rcpt-1\nworkflow: expedited\nround: r1\n"),
            # Right reviewer/context but no valid review receipt.
            "missing receipt": self.review(
                2, NOW - timedelta(hours=1),
                body="task: HB-9\nhead: abc123\nverdict: ACCEPT\n"
                     "workflow: standard\nround: r1\n"),
        }
        for label, review in cases.items():
            with self.subTest(case=label):
                report = board_health([merge, review], settings, now=NOW)
                self.assertEqual(
                    len(signals(report, "merge-without-review")), 1)

    def test_workflow_not_requiring_acceptance_needs_no_review(self):
        settings = self._assigned_settings()
        merge = self._workflow_merge(workflow="docs-only")
        report = board_health([merge], settings, now=NOW)
        self.assertEqual(signals(report, "merge-without-review"), [])
        self.assertEqual(signals(report, "closed-line"), [])
        # The same merge under a required workflow still needs acceptance.
        required = self._workflow_merge(workflow="standard")
        report = board_health([required], settings, now=NOW)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)


class MovedDependencyTests(unittest.TestCase):
    def settings(self, pin="aaa111"):
        return health_settings({
            "expected_dependency_pins": {"DT-3b": pin},
            "dependency_consumers": {"DT-3b": "HB-2b"}})

    def canonical(self, pin="bbb222"):
        return [CanonicalDependency(
            name="DT-3b", pin=pin, consumers=("HB-2b",),
            evidence=("deps/dt.md:5",))]

    def test_moved_pin_names_consumer_and_next_mover(self):
        # No board post is needed: current canonical state alone moves it.
        findings = signals(board_health(
            [], self.settings(), now=NOW,
            canonical_dependencies=self.canonical()), "moved-dependency")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["subject"], "DT-3b")
        self.assertIn("HB-2b", findings[0]["scope"])
        self.assertEqual(findings[0]["responsible_role"], "HB-2b")
        self.assertIn("bbb222", findings[0]["observed"])

    def test_current_pin_and_updated_setting_clear_it(self):
        self.assertEqual(signals(board_health(
            [], self.settings("bbb222"), now=NOW,
            canonical_dependencies=self.canonical()), "moved-dependency"), [])
        # Corrected canonical state (pin back to the expected value) clears.
        self.assertEqual(signals(board_health(
            [], self.settings(), now=NOW,
            canonical_dependencies=self.canonical("aaa111")),
            "moved-dependency"), [])

    def test_board_pin_text_alone_is_not_authoritative(self):
        post = obs(msg("d-1", body="dependency-pin: DT-3b=zzz999\n"),
                   1, NOW - timedelta(hours=1))
        self.assertEqual(signals(board_health(
            [post], self.settings(), now=NOW,
            canonical_dependencies=self.canonical("aaa111")),
            "moved-dependency"), [])

    def test_disposable_canonical_record_fixture_derives_consumers(self):
        from otto.ids import RecordRef, SourceLocation
        from otto.records import Record, RecordBatch, RelationshipRow

        def batch(pin):
            dep_ref = RecordRef("dependency", "DT-3b")
            consumer_ref = RecordRef("project", "boards-lane")
            dep = Record(dep_ref, SourceLocation("deps/dt.md", 3),
                         status="active", fields={"Pin": pin},
                         field_locations={
                             "Pin": SourceLocation("deps/dt.md", 5)})
            consumer = Record(consumer_ref,
                              SourceLocation("projects/boards-lane/plan.md", 1),
                              status="active")
            rows = (RelationshipRow(consumer_ref, "depends-on", dep_ref,
                                    "consumer",
                                    "projects/boards-lane/plan.md", 7),)
            return RecordBatch((dep, consumer), rows)

        tasks = (
            "# Tasks\n\n"
            "| Task / outcome | Route | Depends on | Scope | "
            "Focused proof | Progress |\n"
            "|---|---|---|---|---|---|\n"
            "| HB-9 build | N | DT-3b | scope | proof | [ ] |\n"
            "| DT-3b land | N | — | scope | proof | "
            "[x] [MERGED](https://example.test/c/1) |\n")
        deps = health.dependencies_from_canonical(
            batch("bbb222"),
            task_texts={"projects/boards-lane/tasks.md": tasks})
        by_name = {d.name: d for d in deps}
        # Canonical record identity is kind-qualified, not the bare id.
        self.assertEqual(by_name["dependency:DT-3b"].pin, "bbb222")
        self.assertEqual(by_name["dependency:DT-3b"].aliases, ("DT-3b",))
        self.assertTrue(any("HB-9" in c
                            for c in by_name["dependency:DT-3b"].consumers))
        findings = signals(board_health(
            [], self.settings(), now=NOW, canonical_dependencies=deps),
            "moved-dependency")
        self.assertEqual(len(findings), 1)
        self.assertIn("HB-9", findings[0]["scope"])
        # Corrected canonical state clears the finding.
        corrected = health.dependencies_from_canonical(
            batch("aaa111"),
            task_texts={"projects/boards-lane/tasks.md": tasks})
        self.assertEqual(signals(board_health(
            [], self.settings(), now=NOW,
            canonical_dependencies=corrected), "moved-dependency"), [])

    def test_release_movement_via_canonical_release_lane_project_topology(self):
        from otto.ids import RecordRef, SourceLocation
        from otto.records import Record, RecordBatch, RelationshipRow

        release_ref = RecordRef("release", "release-2")
        lane_ref = RecordRef("lane", "lane-1")
        project_ref = RecordRef("project", "dep-proj")
        records = (
            Record(release_ref, SourceLocation("releases/release-2.md", 1),
                   status="active"),
            Record(lane_ref, SourceLocation("releases/release-2/briefs/lane-1.md", 1),
                   status="active"),
            Record(project_ref, SourceLocation("projects/dep-proj/plan.md", 1),
                   status="active", fields={"Pin": "aaa111"}),
        )
        # Canonical direction (dev/otto.toml): has-lane is
        # release -> lane; includes-project is lane -> project.
        rows = (
            RelationshipRow(release_ref, "has-lane", lane_ref, "delivery",
                            "releases/release-2.md", 3),
            RelationshipRow(lane_ref, "includes-project", project_ref,
                            "included", "releases/release-2/briefs/lane-1.md", 3),
        )
        deps = health.dependencies_from_canonical(RecordBatch(records, rows))
        dep = next(d for d in deps if d.matches("dep-proj"))
        self.assertEqual(dep.name, "project:dep-proj")
        self.assertEqual(dep.pin, "aaa111")
        self.assertEqual(dep.release, "release:release-2")
        settings = health_settings({
            "expected_dependency_pins": {"dep-proj": "aaa111"},
            "expected_dependency_releases": {"dep-proj": "release:release-1"}})
        findings = signals(board_health(
            [], settings, now=NOW, canonical_dependencies=deps),
            "moved-dependency")
        # The pin still matches; only the release movement is reported.
        self.assertEqual(len(findings), 1)
        self.assertIn("release", findings[0]["observed"])
        self.assertIn("release:release-2", findings[0]["observed"])
        self.assertIn("project:dep-proj", findings[0]["subject"])

    def test_pin_release_and_state_are_independent_facts(self):
        dep = CanonicalDependency(
            name="dependency:DT-3b", pin="p1", release="release:r2",
            state="blocked", consumers=("HB-2b",), aliases=("DT-3b",),
            evidence=("deps/dt.md:5",))
        settings = health_settings({
            "expected_dependency_pins": {"DT-3b": "p1"},
            "expected_dependency_releases": {"DT-3b": "release:r1"},
            "expected_dependency_states": {"DT-3b": "blocked"}})
        findings = signals(board_health(
            [], settings, now=NOW, canonical_dependencies=[dep]),
            "moved-dependency")
        self.assertEqual(len(findings), 1)
        self.assertIn("release", findings[0]["observed"])
        # A state movement is reported even when pin and release match.
        settings = health_settings({
            "expected_dependency_pins": {"DT-3b": "p1"},
            "expected_dependency_releases": {"DT-3b": "release:r2"},
            "expected_dependency_states": {"DT-3b": "open"}})
        findings = signals(board_health(
            [], settings, now=NOW, canonical_dependencies=[dep]),
            "moved-dependency")
        self.assertEqual(len(findings), 1)
        self.assertIn("state", findings[0]["observed"])
        self.assertIn("blocked", findings[0]["observed"])

    def test_task_state_comes_from_own_pack_not_consumer_local(self):
        from otto.ids import RecordRef, SourceLocation
        from otto.records import Record, RecordBatch

        owner_ref = RecordRef("project", "owner-proj")
        consumer_ref = RecordRef("project", "consumer-proj")
        owner = Record(owner_ref,
                       SourceLocation("projects/owner-proj/plan.md", 1),
                       status="active")
        consumer = Record(consumer_ref,
                          SourceLocation("projects/consumer-proj/plan.md", 1),
                          status="active")
        header = ("# Tasks\n\n"
                  "| Task / outcome | Route | Depends on | Scope | "
                  "Focused proof | Progress |\n"
                  "|---|---|---|---|---|---|\n")
        owner_tasks = header + (
            "| DT-1 land | N | — | scope | proof | [BLOCKED] waiting |\n")
        consumer_tasks = header + (
            "| HB-9 build | N | DT-1 | scope | proof | [ ] |\n"
            "| DT-1 local copy | N | — | scope | proof | [ ] |\n")
        deps = health.dependencies_from_canonical(
            RecordBatch((owner, consumer), ()),
            task_texts={"projects/owner-proj/tasks.md": owner_tasks,
                        "projects/consumer-proj/tasks.md": consumer_tasks})
        dep = next(d for d in deps if d.matches("DT-1"))
        # Current state is the owner pack's BLOCKED, not the consumer
        # pack's stale local "[ ]" row for the same id.
        self.assertEqual(dep.state, "BLOCKED")
        settings = health_settings(
            {"expected_dependency_states": {"DT-1": "open"}})
        findings = signals(board_health(
            [], settings, now=NOW, canonical_dependencies=deps),
            "moved-dependency")
        self.assertEqual(len(findings), 1)
        self.assertIn("BLOCKED", findings[0]["observed"])
        settings = health_settings(
            {"expected_dependency_states": {"DT-1": "BLOCKED"}})
        self.assertEqual(signals(board_health(
            [], settings, now=NOW, canonical_dependencies=deps),
            "moved-dependency"), [])


class RosterTests(unittest.TestCase):
    def test_declared_silent_member_stays_visible_and_waits(self):
        members = [
            {"role": "lead", "session": "lead-1", "host": "omp-relay",
             "slots": [0]},
            {"role": "ghost", "session": "ghost-1", "host": None, "slots": []},
        ]
        ask = obs(msg("ask-1", kind="REQUEST", body="please\n"), 1,
                  NOW - timedelta(hours=1))
        undeclared = obs(msg("u-1", frm="stranger", frm_session="sess-9",
                             to="lead", body="hello\n"), 2,
                         NOW - timedelta(hours=1))
        report = board_health([ask, undeclared], health_settings(
            {"members": members}), now=NOW)
        roster = {e["subject"]: e for e in report["roster"]}
        self.assertTrue(roster["ghost/ghost-1"]["declared"])
        self.assertEqual(roster["ghost/ghost-1"]["host"], "unknown")
        self.assertIsNone(roster["ghost/ghost-1"]["last_post_at"])
        self.assertEqual(roster["stranger/sess-9"]["host"], "unknown")
        self.assertFalse(roster["stranger/sess-9"]["declared"])
        self.assertIn("ask-1", roster["lead/lead-1"]["waiting_on"])
        self.assertEqual(roster["lead/lead-1"]["host"], "omp-relay")
        self.assertEqual(roster["lead/lead-1"]["custody"], "unknown")
        self.assertEqual(roster["lead/lead-1"]["coverage"]["target_activity"],
                         "unknown")

    def test_requested_run_and_board_scope_survive_for_silent_members(self):
        # Scope is what was requested, not reconstructed from senders:
        # a wholly silent board still reports the requested run/board,
        # and a silent declared member carries that scope in its entry.
        members = [{"role": "ghost", "session": "ghost-1", "host": None,
                    "slots": [600], "scheduler_coverage": "supported"}]
        report = board_health([], health_settings({"members": members}),
                              now=NOW, expected_run="run-9",
                              logical_board="boards-1")
        self.assertEqual(report["scope"], "run run-9 board boards-1")
        entry = report["roster"][0]
        self.assertEqual(entry["subject"], "ghost/ghost-1")
        self.assertEqual(entry["runs"], ["run-9"])
        self.assertEqual(entry["boards"], ["boards-1"])
        quiet = signals(report, "quiet")
        self.assertEqual(len(quiet), 1)
        self.assertEqual(quiet[0]["scope"], "run run-9 board boards-1")

    def test_later_discovered_actor_keeps_waiting_obligation(self):
        # The ask precedes the addressed actor's first post in board
        # history; the complete roster is built before obligations resolve.
        ask = obs(msg("ask-late", frm="manager", frm_session="mgr-1",
                      to="late", to_session="late-1", kind="REQUEST",
                      body="please\n"), 1, NOW - timedelta(hours=1))
        later = obs(msg("late-hello", frm="late", frm_session="late-1",
                        to="manager", to_session="mgr-1", kind="STATUS"),
                    2, NOW - timedelta(minutes=30))
        report = board_health([ask, later], health_settings(), now=NOW)
        roster = {e["subject"]: e for e in report["roster"]}
        self.assertIn("ask-late", roster["late/late-1"]["waiting_on"])
        self.assertFalse(roster["late/late-1"]["declared"])

    def test_retired_binding_gets_no_quiet_and_custody_is_preserved(self):
        members = [{"role": "worker", "session": "work-1", "host": "omp-relay",
                    "custody": "retired", "slots": [600],
                    "scheduler_coverage": "supported"}]
        report = board_health([], health_settings({"members": members}),
                              now=NOW)
        self.assertEqual(signals(report, "quiet"), [])
        entry = report["roster"][0]
        self.assertEqual(entry["custody"], "retired")
        self.assertIsNone(entry["next_expected_tick"])


class SettingsTests(unittest.TestCase):
    def test_defaults_name_the_module_as_source(self):
        settings = health_settings()
        self.assertEqual(settings.get("quiet_missed_slots"), 2)
        self.assertEqual(settings.source("load_max_total"),
                         "default (otto/health.py)")

    def test_settings_file_overrides_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp, "health.json")
            settings_path.write_text(json.dumps({
                "quiet_missed_slots": 7,
                "members": [{"role": "lead", "session": "lead-1",
                             "host": "omp-relay", "slots": [0, 30]}]}),
                encoding="utf-8")
            settings = load_settings(Path(tmp), settings_file=settings_path)
            self.assertEqual(settings.get("quiet_missed_slots"), 7)
            self.assertEqual(settings.source("quiet_missed_slots"),
                             "--settings file")
            self.assertEqual(settings.get("members")[0]["host"], "omp-relay")
            defaults = load_settings(Path(tmp))
            self.assertEqual(defaults.source("quiet_missed_slots"),
                             "default (otto/health.py)")

    def test_boards_health_table_is_not_a_valid_workspace_location(self):
        # Ordinary workspace validation (otto check) rejects a health
        # table in otto.toml; health never advertises it as valid, and
        # load_settings ignores the declaration.
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "otto.toml").write_text(
                "version = 1\n\n[workspace]\nname = \"fixture\"\n"
                "skill_namespace = \"fixture-\"\n\n"
                "[boards.health]\nquiet_missed_slots = 7\n",
                encoding="utf-8")
            from otto.config import load_workspace
            with self.assertRaises(Exception) as caught:
                load_workspace(Path(tmp), validate_registrations=False)
            self.assertIn("health", str(caught.exception))
            self.assertEqual(load_settings(Path(tmp)).get("quiet_missed_slots"),
                             2)

    def test_unknown_and_invalid_settings_refuse(self):
        with self.assertRaisesRegex(HealthError, "unknown health setting"):
            health_settings({"quiet_missed_slot": 3})
        with self.assertRaisesRegex(HealthError, "nonnegative integer"):
            health_settings({"load_max_total": -1})
        with self.assertRaisesRegex(HealthError, "slots must be minutes"):
            health_settings({"members": [{"role": "x", "slots": [1440]}]})


class FixtureAndCliTests(unittest.TestCase):
    def write_fixture(self, tmp, items):
        path = Path(tmp, "board.json")
        path.write_text(json.dumps(items), encoding="utf-8")
        return path

    def envelope(self, message):
        return format_message(message, extra_types=EXTRA)

    def test_fixture_loads_timestamps_and_signals(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = self.write_fixture(tmp, [{
                "message": self.envelope(msg("ask-1", kind="REQUEST",
                                             body="decision?\n")),
                "comment_id": 5, "observed_at": "2026-12-08T12:00:00Z"}])
            observations = load_fixture(fixture, extra_types=EXTRA)
            self.assertEqual(observations[0].observed_at,
                             NOW - timedelta(days=2))
            report = board_health(observations, health_settings(), now=NOW)
            self.assertEqual(len(signals(report, "unanswered-ask")), 1)
            self.assertEqual(report["coverage"], "complete")

    def test_cli_fixture_mode_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ask = {"message": self.envelope(msg("ask-1", kind="REQUEST",
                                                 body="decision?\n")),
                   "observed_at": "2026-12-08T12:00:00Z"}
            fixture = self.write_fixture(tmp, [ask])
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["--root", str(root), "board", "health",
                             "--fixture", str(fixture),
                             "--now", "2026-12-10T12:00:00Z", "--json"])
            self.assertEqual(code, 1)
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["signals"]["unanswered-ask"], 1)
            # A fresh ask is inside the default threshold: no findings.
            fresh = self.write_fixture(tmp, [{**ask,
                                              "observed_at": "2026-12-10T11:00:00Z"}])
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["--root", str(root), "board", "health",
                             "--fixture", str(fresh),
                             "--now", "2026-12-10T12:00:00Z", "--json"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.getvalue())["findings"], [])

    def test_cli_settings_file_changes_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings_path = Path(tmp, "health.json")
            settings_path.write_text(json.dumps(
                {"unanswered_ask_after_hours": 1}), encoding="utf-8")
            fixture = self.write_fixture(tmp, [{
                "message": self.envelope(msg("ask-1", kind="REQUEST",
                                             body="decision?\n")),
                "observed_at": "2026-12-10T11:00:00Z"}])
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["--root", str(root), "board", "health",
                             "--fixture", str(fixture),
                             "--settings", str(settings_path),
                             "--now", "2026-12-10T13:30:00Z", "--json"])
            self.assertEqual(code, 1)
            finding = json.loads(out.getvalue())["findings"][0]
            self.assertEqual(finding["config_source"], "--settings file")

    def test_cli_untimed_fixture_load_is_unevaluable_exit_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = self.write_fixture(tmp, [{
                "message": self.envelope(msg("s-1", kind="STATUS")),
                "comment_id": 1}])
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["--root", str(root), "board", "health",
                             "--fixture", str(fixture),
                             "--now", "2026-12-10T12:00:00Z", "--json"])
            self.assertEqual(code, 1)
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["signal_coverage"]["load"]["state"],
                             "unevaluable")
            self.assertIn("load=unevaluable",
                          health.render_report(payload))


class FakeTransport:
    """Minimal conditional transport shaped like test_boards.FakeTransport."""

    def __init__(self, comments):
        self.comments = comments
        self.etags = {}

    def __call__(self, endpoint, etag):
        current = self.etags.get(endpoint, '"v1"')
        if etag is not None and etag == current:
            return FetchResult(304, current, None)
        if "/issues/1/comments" in endpoint:
            payload = self.comments
        elif endpoint.endswith("/issues/1"):
            payload = {"number": 1, "comments": len(self.comments), "body": "board"}
        else:  # pragma: no cover - unexpected endpoint is a test failure
            raise AssertionError(endpoint)
        return FetchResult(200, current, payload)


class LiveReaderTests(unittest.TestCase):
    def test_collect_shares_one_reader_and_unchanged_board_hits_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp, "cache")
            ask = format_message(msg("ask-1", kind="REQUEST", body="please\n"))
            transport = FakeTransport([
                {"id": 11, "body": ask, "user": {"login": "sender"},
                 "html_url": "https://example.test/c/11"}])
            first = ConditionalBoardReader(transport, scope="scope-a",
                                           cache_dir=cache)
            observations, stats = collect_from_board(
                first, repository="example/repo", root_issue=1, run="run-1")
            self.assertEqual([o.message.message_id for o in observations],
                             ["ask-1"])
            self.assertEqual(stats["cache_misses"], 2)
            second = ConditionalBoardReader(transport, scope="scope-a",
                                            cache_dir=cache)
            observations2, stats2 = collect_from_board(
                second, repository="example/repo", root_issue=1, run="run-1")
            self.assertEqual(len(observations2), 1)
            self.assertEqual(stats2["cache_hits"], 2)
            self.assertEqual(stats2["cache_misses"], 0)
            # Live observations carry no timestamps: age coverage is unknown,
            # never an invented healthy or quiet verdict.
            self.assertIsNone(observations2[0].observed_at)
            report = board_health(observations2, health_settings(), now=NOW)
            ask_finding = signals(report, "unanswered-ask")[0]
            self.assertEqual(ask_finding["coverage"], "unknown")


if __name__ == "__main__":
    unittest.main()
