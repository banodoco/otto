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

from otto.packs.boards import health
from otto.packs.boards.boards import BoardMessage, ConditionalBoardReader, FetchResult, format_message
from otto.cli import main
from otto.packs.boards.health import CanonicalDependency, HealthError, ObservedMessage, board_health, collect_from_board, health_settings, load_fixture, load_settings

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
                "scheduler_coverage": "supported", "slot_lateness_minutes": 10,
                # Explicit evidence that this fixture's current binding,
                # schedule and deadline bound cover the historical window.
                "schedule_applicable_from": "2026-12-08T00:00:00Z"}
        return {**base, **overrides}

    def test_run_scope_is_resolved_before_tick_and_roster_reduction(self):
        at = lambda mm: NOW.replace(hour=10, minute=mm)
        settings = health_settings({"members": [self.member(slots=[600, 630])],
                                    "quiet_window_hours": 2, "quiet_missed_slots": 1})

        def receipt(run, cid, minute):
            return obs(msg("tick", kind="TICK", run=run, body=(
                f"scheduled_for: {at(minute).isoformat()}\n"
                f"tick_started_at: {at(minute + 5).isoformat()}\n")),
                cid, at(minute + 5))

        first, second = receipt("run-A", 1, 0), receipt("run-B", 2, 30)
        for order in ([first, second], [second, first]):
            with self.assertRaisesRegex(HealthError, "multiple eligible runs.*run-A.*run-B.*--run"):
                board_health(order, settings, now=at(40))
        for selected, foreign in ((first, second), (second, first)):
            with self.subTest(run=selected.message.run):
                report = board_health([first, second], settings, now=at(40),
                                      expected_run=selected.message.run)
                self.assertEqual(report["signal_coverage"]["quiet"]["state"], "measured-unhealthy")
                self.assertIn("missed 1 of 2", signals(report, "quiet")[0]["observed"])
                self.assertEqual(report["scope"], "run " + selected.message.run)
                entry = report["roster"][0]
                self.assertEqual(entry["runs"], [selected.message.run])
                self.assertEqual(entry["last_tick_at"], selected.observed_at.isoformat())
                self.assertEqual([d["run"] for d in report["diagnostics"]], [foreign.message.run])
                # A uniquely eligible run is inferred and is equivalent to
                # explicitly selecting it, including the declared roster scope.
                inferred = board_health([selected], settings, now=at(40))
                explicit = board_health([selected], settings, now=at(40),
                                        expected_run=selected.message.run)
                self.assertEqual(inferred, explicit)
        # Inadmissible and future observations cannot establish another run.
        from dataclasses import replace
        rejected = replace(second, classification=health.FILTERED_WRONG_RUN)
        future = replace(second, observed_at=at(41))
        for foreign in (rejected, future):
            inferred = board_health([first, foreign], settings, now=at(40))
            self.assertEqual(inferred["scope"], "run run-A")
            self.assertEqual(inferred["roster"][0]["last_tick_at"], at(5).isoformat())
            self.assertEqual(inferred["roster"][0]["runs"], ["run-A"])
            self.assertIn("missed 1 of 2", signals(inferred, "quiet")[0]["observed"])
            self.assertEqual(len(inferred["diagnostics"]), 1)
        # An empty or entirely inadmissible fixture cannot establish run
        # identity. A silent *explicitly scoped* board remains measurable.
        for observations in ([], [rejected], [future]):
            with self.assertRaisesRegex(HealthError, "no eligible observations.*--run"):
                board_health(observations, settings, now=at(40))
        silent = board_health([], settings, now=at(40), expected_run="run-A")
        self.assertIn("missed 2 of 2", signals(silent, "quiet")[0]["observed"])
        self.assertEqual(silent["roster"][0]["runs"], ["run-A"])
        self.assertIsNone(silent["roster"][0]["last_tick_at"])

    def test_invalid_run_scope_is_refused_before_observations_are_read(self):
        def unreadable():
            self.fail("invalid explicit run must be rejected before filtering")
            yield  # iterable, but must never be consumed

        settings = health_settings()
        for invalid in ("", "   ", "\t", " run-A", "run-A ", "run\nA", "run\tA",
                        "run\x07A", False, 7):
            with self.subTest(run=invalid), self.assertRaisesRegex(
                    HealthError, "invalid board header field 'run'"):
                board_health(unreadable(), settings, now=NOW, expected_run=invalid)
        # Inference uses the same identity contract, even for synthetic
        # observations that did not pass through the board envelope parser.
        with self.assertRaisesRegex(HealthError, "invalid board header field 'run'"):
            board_health([obs(msg("synthetic", run=""), 1, NOW)], settings, now=NOW)

    def test_missed_slots_raise_quiet(self):
        settings = health_settings({"members": [self.member()]})
        report = board_health([], settings, now=NOW, expected_run="run-1")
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
        self.assertEqual(signals(board_health([], settings, now=at(10, 9), expected_run="run-1"),
                                 "quiet"), [])
        # 10:10 exactly: the slot is due and missed without tick evidence.
        quiet = signals(board_health([], settings, now=at(10, 10), expected_run="run-1"), "quiet")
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
                quiet = signals(board_health([], settings, now=NOW, expected_run="run-1"), "quiet")
                self.assertEqual(len(quiet), 1)
                self.assertEqual(quiet[0]["coverage"], "unknown")
                self.assertIn(coverage, quiet[0]["observed"])

    def test_threshold_comes_from_settings(self):
        settings = health_settings({"members": [self.member()],
                                    "quiet_missed_slots": 999})
        report = board_health([], settings, now=NOW, expected_run="run-1")
        self.assertEqual(signals(report, "quiet"), [])

    def test_declared_member_without_slots_is_not_quiet(self):
        settings = health_settings({"members": [self.member(slots=[])]})
        self.assertEqual(signals(board_health([], settings, now=NOW, expected_run="run-1"), "quiet"), [])

    def test_undeclared_scheduler_coverage_is_unknown_not_measured_quiet(self):
        # Declared slots alone cannot produce a measured quiet verdict:
        # without an explicit scheduler_coverage declaration the
        # capability stays unknown.
        member = self.member()
        del member["scheduler_coverage"]
        settings = health_settings({"members": [member]})
        self.assertEqual(settings.get("members")[0]["scheduler_coverage"],
                         "unknown")
        report = board_health([], settings, now=NOW, expected_run="run-1")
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

    def _single_slot_settings(self):
        return health_settings({
            "members": [self.member(slots=[600])],
            "quiet_window_hours": 2, "quiet_missed_slots": 1,
            "slot_lateness_minutes": 10})

    def test_empty_tick_fields_cannot_serve_or_measure_quiet(self):
        # An empty tick-started:/scheduled-for: occurrence is malformed
        # evidence preserved by the parser, never an absent field that
        # falls back to observed_at.
        settings = self._single_slot_settings()
        at = lambda hh, mm: NOW.replace(hour=hh, minute=mm)
        for body in ("tick-started:\n",
                     "scheduled-for:\ntick-started: 2026-12-10T10:05:00Z\n"):
            with self.subTest(body=body):
                tick = obs(msg("t-empty", kind="TICK", to="manager",
                               to_session="mgr-1", body=body), 1, at(10, 5))
                quiet = signals(board_health([tick], settings,
                                             now=at(10, 10)), "quiet")
                self.assertEqual(len(quiet), 1)
                self.assertEqual(quiet[0]["coverage"], "unknown")
                self.assertNotIn("missed 1 of 1", quiet[0]["observed"])

    def test_contradictory_tick_metadata_cannot_serve_quiet(self):
        # Fixture metadata that would serve the slot cannot silently win
        # over a contradictory body tick-started timestamp.
        settings = self._single_slot_settings()
        at = lambda hh, mm: NOW.replace(hour=hh, minute=mm)
        tick = obs(msg("t-contra", kind="TICK", to="manager",
                       to_session="mgr-1",
                       body="tick-started: 2026-12-10T09:55:00Z\n"),
                   1, at(10, 5), tick_started_at=at(10, 5))
        quiet = signals(board_health([tick], settings, now=at(10, 10)),
                        "quiet")
        self.assertEqual(len(quiet), 1)
        self.assertEqual(quiet[0]["coverage"], "unknown")

    def test_future_tick_start_cannot_clear_missed_slot(self):
        # Observed 10:05 claiming a 10:20 start, evaluated 10:10: the
        # future tick must not serve/clear the already missed 10:00
        # slot, whether claimed in the body or in fixture metadata.
        settings = self._single_slot_settings()
        at = lambda hh, mm: NOW.replace(hour=hh, minute=mm)
        cases = [
            obs(msg("t-future", kind="TICK", to="manager",
                    to_session="mgr-1",
                    body="tick-started: 2026-12-10T10:20:00Z\n"),
                1, at(10, 5)),
            obs(msg("t-future-meta", kind="TICK", to="manager",
                    to_session="mgr-1"), 1, at(10, 5),
                tick_started_at=at(10, 20)),
        ]
        for tick in cases:
            with self.subTest(tick=tick.message.message_id):
                quiet = signals(board_health([tick], settings,
                                             now=at(10, 10)), "quiet")
                self.assertEqual(len(quiet), 1)
                self.assertEqual(quiet[0]["coverage"], "unknown")
                self.assertNotIn("missed 1 of 1", quiet[0]["observed"])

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


    def test_tick_type_setting_cannot_promote_ordinary_activity(self):
        at = lambda hh, mm: NOW.replace(hour=hh, minute=mm)
        status = obs(msg("progress", kind="STATUS", body="still working\n"),
                     1, at(10, 5))
        settings = self._single_slot_settings()
        for kind in ("STATUS", "ACK", "REQUEST", "DONE", "DECISION", "BLOCKED"):
            with self.subTest(kind=kind):
                with self.assertRaisesRegex(HealthError, "tick_types.*ordinary board"):
                    health_settings({"tick_types": [kind]})
        # Even a direct settings instance bypassing normalisation cannot
        # make a progress post serve the slot or appear as last_tick_at.
        unsafe = health.HealthSettings(
            {**settings.values, "tick_types": ["STATUS"]}, settings.sources)
        report = board_health([status], unsafe, now=at(10, 10))
        self.assertIsNone(report["roster"][0]["last_tick_at"])
        self.assertEqual(signals(report, "quiet")[0]["coverage"], "complete")
        self.assertIn("missed 1 of 1", signals(report, "quiet")[0]["observed"])
        # A configurable extension can carry explicit evidence, but its
        # name alone cannot turn an ordinary timestamp into a tick receipt.
        extension = health_settings({**settings.values, "tick_types": ["CHECK-IN"]})
        bare = obs(msg("check", kind="CHECK-IN", body="progress\n"), 1, at(10, 5))
        report = board_health([bare], extension, now=at(10, 10))
        self.assertIsNone(report["roster"][0]["last_tick_at"])
        self.assertEqual(len(signals(report, "quiet")), 1)
        explicit = obs(msg("check", kind="CHECK-IN",
                           body="tick-started: 2026-12-10T10:05:00Z\n"),
                       1, at(10, 5))
        report = board_health([explicit], extension, now=at(10, 10))
        self.assertEqual(signals(report, "quiet"), [])
        self.assertEqual(report["roster"][0]["last_tick_at"], at(10, 5).isoformat())

    def test_future_and_conflicting_tick_evidence_never_enters_roster(self):
        settings = self._single_slot_settings()
        at = lambda hh, mm: NOW.replace(hour=hh, minute=mm)
        cases = [
            ("tick-started: 2026-12-10T10:20:00Z\n", {}),
            ("slot: s1\nslot-id: s2\n", {}),
            ("scheduled-for: 2026-12-10T10:00:00Z\n"
             "tick-started: 2026-12-10T10:05:00Z\n",
             {"scheduled_for": at(9, 30)}),
            ("tick-started: 2026-12-10T10:05:00Z\n"
             "tick-started:\n", {}),
        ]
        for body, metadata in cases:
            for now in (at(10, 10), at(10, 30)):
                with self.subTest(body=body, now=now):
                    tick = obs(msg("bad-tick", kind="TICK", body=body),
                               1, at(10, 5), **metadata)
                    report = board_health([tick], settings, now=now)
                    self.assertIsNone(report["roster"][0]["last_tick_at"])
                    self.assertEqual(report["signal_coverage"]["quiet"]["state"],
                                     "unevaluable")

    def test_fixture_tick_metadata_cannot_silently_override(self):
        settings = self._single_slot_settings()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "ticks.json")
            tick = {"message": format_message(
                        msg("t", kind="TICK", body=""), extra_types=EXTRA),
                    "observed_at": "2026-12-10T10:05:00Z",
                    "tick": {"started_at": "2026-12-10T10:05:00Z"}}
            for flat in ("", "nonsense", "2026-12-10T09:55:00Z"):
                with self.subTest(flat=flat):
                    path.write_text(json.dumps([{**tick, "tick_started_at": flat}]),
                                    encoding="utf-8")
                    report = board_health(load_fixture(path, extra_types=EXTRA),
                                          settings, now=NOW.replace(hour=10, minute=10))
                    self.assertEqual(signals(report, "quiet")[0]["coverage"], "unknown")
                    self.assertIsNone(report["roster"][0]["last_tick_at"])
            # Identical explicit sources are not a conflict.
            path.write_text(json.dumps([{**tick, "tick_started_at":
                                        "2026-12-10T10:05:00Z"}]), encoding="utf-8")
            report = board_health(load_fixture(path, extra_types=EXTRA), settings,
                                  now=NOW.replace(hour=10, minute=10))
            self.assertEqual(signals(report, "quiet"), [])
            self.assertEqual(report["roster"][0]["last_tick_at"],
                             "2026-12-10T10:05:00+00:00")

    def test_supported_scheduler_defaults_latency_to_twice_declared_cadence(self):
        """A supported scheduler with a declared cadence gets a verdict, not ``unknown``.

        Glaring blockages B: ``slot_lateness_minutes`` defaults to 2× the declared
        cadence. A single daily slot is a 1440-minute cadence, so the bound is
        2880 minutes and the member is judged rather than left unevaluable.
        """
        member = self.member(slots=[600], slot_lateness_minutes=None)
        at = lambda mm: NOW.replace(hour=10, minute=mm)
        raw = {"members": [member], "quiet_window_hours": 2,
               "quiet_missed_slots": 1}
        report = board_health([], health_settings(raw), now=at(10), expected_run="run-1")
        # The 10:00 slot carries a 2880-minute bound: not yet due at 10:10, so
        # this is measured-healthy, never unevaluable.
        self.assertEqual(report["signal_coverage"]["quiet"]["state"], "measured-healthy")
        self.assertEqual(signals(report, "quiet"), [])
        entry = report["roster"][0]
        self.assertEqual(entry["coverage"]["scheduler"], "supported")
        self.assertEqual(entry["coverage"]["scheduler_latency"], "declared")
        self.assertEqual(entry["slot_lateness_minutes"], 2 * 1440)
        self.assertIsNotNone(entry["next_expected_tick"])
        # A half-hourly cadence derives a 60-minute bound that does fire: with no
        # ticks, the 08:30 and 09:00 slots are past their bound at 10:10.
        half = self.member(slots=list(range(0, 1440, 30)), slot_lateness_minutes=None)
        fired = board_health([], health_settings({**raw, "members": [half]}),
                             now=at(10), expected_run="run-1")
        self.assertEqual(fired["roster"][0]["slot_lateness_minutes"], 60)
        self.assertIn("missed", signals(fired, "quiet")[0]["observed"])
        # A member that declares no cadence has no evidenced bound; the helper
        # returns None rather than inventing one (a slotless member is simply not
        # judged on cadence at all).
        import otto.packs.boards.health as health_module
        cadenceless = {**self.member(slots=[], slot_lateness_minutes=None),
                       "role": "worker", "session": "work-1"}
        self.assertIsNone(health_module._lateness_bound(cadenceless, health_settings()))
        # An explicitly configured applicable global bound wins over the default.
        known = health_settings({**raw, "slot_lateness_minutes": 7})
        self.assertEqual(signals(board_health([], known, now=at(6), expected_run="run-1"), "quiet"),
                         [])
        report = board_health([], known, now=at(7), expected_run="run-1")
        self.assertIn("missed 1 of 1", signals(report, "quiet")[0]["observed"])
        self.assertEqual(report["roster"][0]["slot_lateness_minutes"], 7)
        self.assertEqual(report["roster"][0]["coverage"]["scheduler_latency"], "declared")
        # The binding-specific bound takes precedence over that global bound.
        local = health_settings({**raw, "slot_lateness_minutes": 7,
                                 "members": [self.member(slots=[600])]})
        self.assertEqual(signals(board_health([], local, now=at(7), expected_run="run-1"), "quiet"), [])
        self.assertIn("missed 1 of 1", signals(board_health([], local, now=at(10), expected_run="run-1"),
                                              "quiet")[0]["observed"])

    def test_quoted_tick_fields_do_not_turn_status_into_execution(self):
        settings = self._single_slot_settings()
        status = obs(msg("example", body="Example:\n```\n"
                         "tick-started: 2026-12-10T10:05:00Z\n```\n"),
                     1, NOW.replace(hour=10, minute=5))
        report = board_health([status], settings, now=NOW.replace(hour=10, minute=10))
        self.assertIsNone(report["roster"][0]["last_tick_at"])
        self.assertIn("missed 1 of 1", signals(report, "quiet")[0]["observed"])

    def test_replayed_tick_receipt_serves_only_original_slot(self):
        at = lambda mm: NOW.replace(hour=10, minute=mm)
        settings = health_settings({"members": [self.member(slots=[600, 630])],
                                    "quiet_window_hours": 2, "quiet_missed_slots": 1})
        receipt = msg("same-tick", kind="TICK", body="started\n")
        first = obs(receipt, 100, at(5))
        replay = obs(receipt, 102, at(35))
        report = board_health([replay, first], settings, now=at(40))
        self.assertIn("missed 1 of 2", signals(report, "quiet")[0]["observed"])
        self.assertEqual(report["roster"][0]["last_tick_at"], at(5).isoformat())
        self.assertEqual(report["roster"][0]["last_post_at"], at(35).isoformat())
        self.assertEqual(report["diagnostics"][0]["classification"], "logical-replay")
        self.assertIn("logical-replay", health.render_report(report))
        self.assertEqual(report["signal_coverage"]["load"]["timed_observations"], 2)
        # Contradictory explicit fixture evidence under one ID is not a tick.
        different = obs(receipt, 102, at(35), tick_started_at=at(35), scheduled_for=at(30))
        report = board_health([first, different], settings, now=at(40))
        self.assertEqual(signals(report, "quiet")[0]["coverage"], "unknown")
        self.assertIsNone(report["roster"][0]["last_tick_at"])
        self.assertEqual({d["classification"] for d in report["diagnostics"]},
                         {"logical-conflict"})


    def test_explicit_slot_id_cannot_serve_two_occurrences(self):
        at = lambda mm: NOW.replace(hour=10, minute=mm)
        settings = health_settings({"members": [self.member(slots=[600, 630])],
                                    "quiet_window_hours": 2, "quiet_missed_slots": 1})
        def receipt(mid, cid, minute, slot, scheduled=None):
            body = f"slot-id: {slot}\n"
            if scheduled is not None:
                body += f"scheduled-for: {at(scheduled).isoformat()}\n"
            return obs(msg(mid, kind="TICK", body=body), cid, at(minute))

        first = receipt("tick-1", 100, 5, "slot-1000")
        second = receipt("tick-2", 101, 35, "slot-1000")
        # Distinct logical IDs, same opaque slot ID, no explicit mapping:
        # neither start may silently be allocated to a different slot.
        for order in ([first, second], [second, first]):
            report = board_health(order, settings, now=at(40))
            self.assertEqual(signals(report, "quiet")[0]["coverage"], "unknown")
            self.assertEqual(report["signal_coverage"]["quiet"]["state"], "unevaluable")
            entry = report["roster"][0]
            self.assertIsNone(entry["last_tick_at"])
            self.assertEqual(entry["coverage"]["tick_slot"], "unknown")
            self.assertEqual({d["slot_id"] for d in report["diagnostics"]}, {"slot-1000"})
            self.assertIn("slot=slot-1000", health.render_report(report))
        # An explicit mapping establishes which occurrence both receipts
        # name. The later duplicate cannot serve 10:30 or advance last tick.
        bound = receipt("tick-1", 100, 5, "slot-1000", 0)
        report = board_health([second, bound], settings, now=at(40))
        self.assertIn("missed 1 of 2", signals(report, "quiet")[0]["observed"])
        self.assertEqual(signals(report, "quiet")[0]["coverage"], "complete")
        entry = report["roster"][0]
        self.assertEqual(entry["last_tick_at"], at(5).isoformat())
        self.assertEqual(entry["last_tick_slot_id"], "slot-1000")
        self.assertEqual(entry["last_tick_scheduled_for"], at(0).isoformat())
        self.assertIn("last_tick_slot=slot-1000", health.render_report(report))
        # Different explicit mappings of one ID are contradictory.
        conflicting = receipt("tick-2", 101, 35, "slot-1000", 30)
        report = board_health([bound, conflicting], settings, now=at(40))
        self.assertEqual(signals(report, "quiet")[0]["coverage"], "unknown")
        self.assertIsNone(report["roster"][0]["last_tick_at"])
        # Two IDs bound to the same occurrence cannot establish two slots.
        alias = receipt("tick-2", 101, 35, "slot-other", 0)
        report = board_health([bound, alias], settings, now=at(40))
        self.assertEqual(signals(report, "quiet")[0]["coverage"], "unknown")
        # Distinct explicitly bound occurrences are still valid evidence.
        other = receipt("tick-2", 101, 35, "slot-1030", 30)
        report = board_health([bound, other], settings, now=at(40))
        self.assertEqual(signals(report, "quiet"), [])
        self.assertEqual(report["roster"][0]["last_tick_slot_id"], "slot-1030")

    def test_slot_id_fixture_metadata_is_preserved_and_checked(self):
        settings = self._single_slot_settings()
        at = lambda mm: NOW.replace(hour=10, minute=mm)
        wire = format_message(msg("tick-id", kind="TICK", body="slot: id-1\n"),
                              extra_types=EXTRA)
        item = {"message": wire, "observed_at": at(5).isoformat(),
                "tick": {"slot_id": "id-1", "scheduled_for": at(0).isoformat(),
                         "started_at": at(5).isoformat()}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "ticks.json")
            for flat in ("", "id-2"):
                with self.subTest(flat=flat):
                    path.write_text(json.dumps([{**item, "slot_id": flat}]), encoding="utf-8")
                    report = board_health(load_fixture(path, extra_types=EXTRA), settings, now=at(10))
                    self.assertEqual(signals(report, "quiet")[0]["coverage"], "unknown")
                    self.assertIsNone(report["roster"][0]["last_tick_at"])
            path.write_text(json.dumps([item]), encoding="utf-8")
            ticks = load_fixture(path, extra_types=EXTRA)
            self.assertEqual(ticks[0].slot_id, "id-1")
            report = board_health(ticks, settings, now=at(10))
            self.assertEqual(signals(report, "quiet"), [])
            self.assertEqual(report["roster"][0]["last_tick_slot_id"], "id-1")
            # Different fixture metadata on identical native bytes must
            # remain a logical conflict, even though the envelope matches.
            replay = {**item, "tick": {**item["tick"], "slot_id": "id-2"}}
            path.write_text(json.dumps([item, replay]), encoding="utf-8")
            report = board_health(load_fixture(path, extra_types=EXTRA), settings, now=at(10))
            self.assertEqual(signals(report, "quiet")[0]["coverage"], "unknown")
            self.assertEqual({d["classification"] for d in report["diagnostics"]},
                             {"logical-conflict"})

    def test_inline_comment_tick_fields_are_not_evidence(self):
        settings = self._single_slot_settings()
        tick = obs(msg("commented", body="Explanation <!-- hidden\n"
                       "tick-started: 2026-12-10T10:05:00Z\n-->\n"),
                   1, NOW.replace(hour=10, minute=5))
        report = board_health([tick], settings, now=NOW.replace(hour=10, minute=10))
        self.assertIsNone(report["roster"][0]["last_tick_at"])
        self.assertIn("missed 1 of 1", signals(report, "quiet")[0]["observed"])

    def test_tick_binding_and_schedule_must_match_current_declaration(self):
        at = lambda mm: NOW.replace(hour=10, minute=mm)
        member = self.member(slots=[600], binding_generation=2,
                             binding_id="bind-2", schedule_version="v2")
        settings = health_settings({"members": [member], "quiet_window_hours": 2,
                                    "quiet_missed_slots": 1})

        def receipt(mid, cid, generation=2, binding="bind-2", version="v2", minute=5):
            lines = ["slot-id: slot-1000", "scheduled-for: " + at(0).isoformat()]
            for field, value in (("binding-generation", generation),
                                 ("binding-id", binding), ("schedule-version", version)):
                if value is not None:
                    lines.append(f"{field}: {value}")
            return obs(msg(mid, kind="TICK", body="\n".join(lines) + "\n"), cid, at(minute))

        old = receipt("old", 1, generation=1, binding="bind-1", version="v1")
        other_version = receipt("old-schedule", 2, version="v1")
        for item in (old, other_version,
                     receipt("different-binding", 4, binding="bind-other")):
            with self.subTest(message=item.message.message_id):
                report = board_health([item], settings, now=at(10))
                self.assertEqual(len(signals(report, "quiet")), 1)
                self.assertIsNone(report["roster"][0]["last_tick_at"])
                self.assertEqual(report["diagnostics"][0]["classification"], "other-binding")
        # No identity component may be inferred from actor/session alone.
        for kwargs in ({"generation": None, "binding": None}, {"binding": None},
                       {"version": None}, {"generation": 1}):
            with self.subTest(missing=kwargs):
                report = board_health([receipt("missing", 1, **kwargs)], settings, now=at(10))
                self.assertEqual(signals(report, "quiet")[0]["coverage"], "unknown")
                self.assertIsNone(report["roster"][0]["last_tick_at"])
                self.assertEqual(report["diagnostics"][0]["classification"], "unresolved-binding")
        # HB-1's exact binding ID and schedule version identify the current
        # generation even if the receipt does not repeat the generation.
        exact = receipt("exact-binding", 5, generation=None)
        self.assertEqual(signals(board_health([exact], settings, now=at(10)), "quiet"), [])
        current = receipt("current", 5, minute=6)
        # Historical receipts using the same slot ID do not poison or
        # supply the active binding's execution. Arrival order is irrelevant.
        for order in ([old, other_version, current], [current, other_version, old]):
            report = board_health(order, settings, now=at(10))
            self.assertEqual(signals(report, "quiet"), [])
            entry = report["roster"][0]
            self.assertEqual(entry["binding_id"], "bind-2")
            self.assertEqual(entry["schedule_version"], "v2")
            self.assertEqual(entry["last_tick_at"], at(6).isoformat())
            self.assertEqual(entry["last_tick_binding_id"], "bind-2")
            self.assertEqual(entry["last_tick_binding_generation"], 2)
            self.assertEqual(entry["last_tick_schedule_version"], "v2")
            self.assertIn("last_tick_schedule_version=v2", health.render_report(report))
        # The exact review witness also works with only generation declared.
        generation_only = health_settings({"members": [self.member(slots=[600],
            binding_generation=2)], "quiet_window_hours": 2, "quiet_missed_slots": 1})
        for body in ("binding-generation: 1\n", "tick\n"):
            report = board_health([obs(msg("unbound", kind="TICK", body=body), 1, at(5))],
                                  generation_only, now=at(10))
            self.assertEqual(len(signals(report, "quiet")), 1)
            self.assertIsNone(report["roster"][0]["last_tick_at"])
        valid = obs(msg("generation-2", kind="TICK", body="binding-generation: 2\n"), 1, at(5))
        self.assertEqual(signals(board_health([valid], generation_only, now=at(10)), "quiet"), [])
        # Reusing a slot ID under a different schedule version must not
        # poison its new explicit occurrence mapping. Both current slots
        # have their own receipts; the historical one supplies neither.
        half_hourly = health_settings({"members": [{**member, "slots": [600, 630]}],
                                       "quiet_window_hours": 2, "quiet_missed_slots": 1})
        current_first = obs(msg("first", kind="TICK", body=(
            "slot-id: different-id\nscheduled-for: " + at(0).isoformat() + "\n"
            "binding-id: bind-2\nschedule-version: v2\n")), 6, at(5))
        current_second = obs(msg("second", kind="TICK", body=(
            "slot-id: slot-1000\nscheduled-for: " + at(30).isoformat() + "\n"
            "binding-id: bind-2\nschedule-version: v2\n")), 7, at(35))
        report = board_health([old, other_version, current_first, current_second],
                              half_hourly, now=at(40))
        self.assertEqual(signals(report, "quiet"), [])
        self.assertEqual(report["roster"][0]["last_tick_at"], at(35).isoformat())
        retired = health_settings({"members": [{**member, "custody": "retired"}]})
        report = board_health([current], retired, now=at(10))
        self.assertEqual(signals(report, "quiet"), [])
        self.assertIsNone(report["roster"][0]["last_tick_at"])

    def test_binding_and_schedule_fixture_metadata_and_payload_reconciliation(self):
        at = lambda mm: NOW.replace(hour=10, minute=mm)
        member = self.member(slots=[600], binding_generation=2,
                             binding_id="bind-2", schedule_version="v2")
        settings = health_settings({"members": [member], "quiet_window_hours": 2,
                                    "quiet_missed_slots": 1})
        # The HB-1 snake_case vocabulary is recognized in exact body fields.
        wire = format_message(msg("tick-id", kind="TICK", body=(
            "slot_id: slot-1\nscheduled_for: " + at(0).isoformat() + "\n"
            "binding_id: bind-2\nbinding_generation: 2\nschedule_version: v2\n"
            "tick_started_at: " + at(5).isoformat() + "\n")), extra_types=EXTRA)
        tick = {"binding_id": "bind-2", "binding_generation": 2,
                "schedule_version": "v2", "slot_id": "slot-1"}
        item = {"message": wire, "observed_at": at(7).isoformat(), "tick": tick}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "ticks.json")
            def report(items):
                path.write_text(json.dumps(items), encoding="utf-8")
                return board_health(load_fixture(path, extra_types=EXTRA), settings, now=at(10))
            valid = report([item])
            self.assertEqual(signals(valid, "quiet"), [])
            self.assertEqual(valid["roster"][0]["last_tick_at"], at(5).isoformat())
            for name, value in (("binding_id", "wrong"), ("binding_generation", 1),
                                ("schedule_version", "v1"), ("schedule_version", "")):
                with self.subTest(name=name, value=value):
                    # Contradictory nested/flat metadata, even on identical
                    # native bytes, never supplies current execution.
                    result = report([{**item, name: value}])
                    self.assertEqual(signals(result, "quiet")[0]["coverage"], "unknown")
                    self.assertIsNone(result["roster"][0]["last_tick_at"])
                    result = report([item, {**item, "tick": {**tick, name: value}}])
                    self.assertEqual(signals(result, "quiet")[0]["coverage"], "unknown")
                    self.assertEqual({d["classification"] for d in result["diagnostics"]},
                                     {"logical-conflict"})
            # Repeated aliases and a missing/empty body version cannot
            # be hidden by otherwise valid metadata.
            for body in ("schedule-version: v2\n", "binding-id:\n"):
                result = report([{**item, "message": wire + body}])
                self.assertEqual(signals(result, "quiet")[0]["coverage"], "unknown")
                self.assertIsNone(result["roster"][0]["last_tick_at"])

    def test_canonical_tick_start_alias_uses_exact_validated_timestamp(self):
        at = lambda mm: NOW.replace(hour=10, minute=mm)
        member = self.member(slots=[600], binding_generation=2,
                             binding_id="bind-2", schedule_version="v2")
        settings = health_settings({"members": [member], "quiet_window_hours": 2,
                                    "quiet_missed_slots": 1})
        prefix = ("binding_id: bind-2\nbinding_generation: 2\nschedule_version: v2\n"
                  "slot_id: slot-1000\nscheduled_for: " + at(0).isoformat() + "\n")

        def report(fields, *, metadata=None, kind="TICK", now=at(10)):
            item = obs(msg("tick", kind=kind, body=prefix + fields), 1, at(5),
                       tick_started_at=metadata)
            return board_health([item], settings, now=now)

        # All existing and canonical aliases must use the asserted start,
        # not the later native observation time. Explicit STATUS evidence
        # is still admitted only for a real, validated tick-start field.
        for alias in ("tick_started_at", "tick-started-at", "tick_started", "tick-started"):
            with self.subTest(alias=alias):
                valid = report(f"{alias}: {at(3).isoformat()}\n")
                self.assertEqual(signals(valid, "quiet"), [])
                self.assertEqual(valid["roster"][0]["last_tick_at"], at(3).isoformat())
        valid = report(f"tick_started_at: {at(3).isoformat()}\n", kind="STATUS")
        self.assertEqual(signals(valid, "quiet"), [])
        self.assertEqual(valid["roster"][0]["last_tick_at"], at(3).isoformat())
        # Review witness: 10:20 asserted, 10:05 observed, 10:10 evaluated.
        # Also refuse starts after observation but before evaluation, and
        # a later evaluation cannot retrospectively validate that claim.
        for fields, metadata in (
                (f"tick_started_at: {at(20).isoformat()}\n", None),
                (f"tick_started_at: {at(8).isoformat()}\n", None),
                ("tick_started_at:\n", None),
                ("tick_started_at: not-a-time\n", None),
                (f"tick_started_at: {at(3).isoformat()}\ntick-started:\n", None),
                (f"tick_started_at: {at(3).isoformat()}\ntick-started: {at(3).isoformat()}\n", None),
                (f"tick_started_at: {at(3).isoformat()}\ntick_started: {at(4).isoformat()}\n", None),
                (f"tick_started_at: {at(3).isoformat()}\ntick_started_at: {at(3).isoformat()}\n", None),
                (f"tick_started_at: {at(3).isoformat()}\n", at(5)),
                ("tick_started_at: 2026-12-10T09:59:00Z\n", None)):
            with self.subTest(fields=fields, metadata=metadata):
                for now in (at(10), at(25)):
                    invalid = report(fields, metadata=metadata, now=now)
                    self.assertEqual(signals(invalid, "quiet")[0]["coverage"], "unknown")
                    self.assertIsNone(invalid["roster"][0]["last_tick_at"])

    def test_canonical_nested_fixture_start_metadata_is_not_ignored(self):
        at = lambda mm: NOW.replace(hour=10, minute=mm)
        settings = self._single_slot_settings()
        wire = format_message(msg("tick", kind="TICK", body="started\n"), extra_types=EXTRA)
        item = {"message": wire, "observed_at": at(5).isoformat(),
                "tick": {"tick_started_at": at(3).isoformat()}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "ticks.json")
            def report(row):
                path.write_text(json.dumps([row]), encoding="utf-8")
                return board_health(load_fixture(path, extra_types=EXTRA), settings, now=at(10))
            valid = report(item)
            self.assertEqual(signals(valid, "quiet"), [])
            self.assertEqual(valid["roster"][0]["last_tick_at"], at(3).isoformat())
            for row in ({**item, "tick": {"tick_started_at": at(20).isoformat()}},
                        {**item, "tick": {"tick_started_at": ""}},
                        {**item, "tick": {"tick_started_at": "not-a-time"}},
                        {**item, "tick_started_at": at(4).isoformat()},
                        {**item, "tick": {**item["tick"], "started_at": at(3).isoformat()}},
                        {**item, "message": wire + f"tick-started: {at(4).isoformat()}\n"}):
                with self.subTest(row=row):
                    invalid = report(row)
                    self.assertEqual(signals(invalid, "quiet")[0]["coverage"], "unknown")
                    self.assertIsNone(invalid["roster"][0]["last_tick_at"])
            # Equal nested and flat explicit metadata remains acceptable.
            valid = report({**item, "tick_started_at": at(3).isoformat()})
            self.assertEqual(signals(valid, "quiet"), [])
            self.assertEqual(valid["roster"][0]["last_tick_at"], at(3).isoformat())

    def test_binding_activation_bounds_historical_slots_in_default_quiet_window(self):
        at = lambda day, hh, mm: NOW.replace(day=day, hour=hh, minute=mm)
        activation = at(10, 9, 55)
        member = self.member(slots=[600, 630], binding_generation=2,
                             binding_id="bind-2", schedule_version="v2",
                             schedule_applicable_from=activation.isoformat())
        # Deliberately keep the default 48h window and two-missed threshold.
        settings = health_settings({"members": [member]})

        def receipt(day, minute, generation, cid):
            scheduled = at(day, 10, minute)
            started = scheduled + timedelta(minutes=5)
            return obs(msg(f"tick-{cid}", kind="TICK", body=(
                f"slot_id: slot-{minute}\nscheduled_for: {scheduled.isoformat()}\n"
                f"binding_id: bind-{generation}\nbinding_generation: {generation}\n"
                f"schedule_version: v{generation}\ntick_started_at: {started.isoformat()}\n")),
                cid, started + timedelta(minutes=1))

        old = [receipt(9, minute, 1, i + 1) for i, minute in enumerate((0, 30))]
        current = [receipt(10, minute, 2, i + 3) for i, minute in enumerate((0, 30))]
        now = at(10, 10, 40)
        # Exact reviewed failure: both old and both current occurrences
        # served, but only the latter belong to the declaration's scope.
        report = board_health(old + current, settings, now=now)
        self.assertEqual(signals(report, "quiet"), [])
        self.assertEqual(report["signal_coverage"]["quiet"]["state"], "measured-healthy")
        self.assertEqual({d["classification"] for d in report["diagnostics"]}, {"other-binding"})
        entry = report["roster"][0]
        self.assertEqual(entry["schedule_applicable_from"], activation.isoformat())
        self.assertEqual(entry["coverage"]["schedule_applicability"], "declared")
        self.assertEqual(entry["last_tick_at"], at(10, 10, 35).isoformat())
        self.assertIn(f"schedule_applicable_from={activation.isoformat()}", health.render_report(report))
        # One missing current occurrence is below threshold; both missing
        # produces a measured two-of-two result, not a four-of-four result.
        self.assertEqual(signals(board_health(old + current[:1], settings, now=now), "quiet"), [])
        missed = signals(board_health(old, settings, now=now), "quiet")[0]
        self.assertEqual(missed["coverage"], "complete")
        self.assertIn("missed 2 of 2", missed["observed"])
        self.assertIn(f"pinned deadline {now.isoformat()}", missed["observed"])
        self.assertIn(f"schedule_applicable_from={activation.isoformat()}", missed["threshold"])
        self.assertTrue(any("pinned delay 10 minutes" in e for e in missed["evidence"]))
        # A known binding identity alone does not establish when its
        # schedule/deadline became applicable, even if observed ticks match.
        for unknown_member in ({**member, "schedule_applicable_from": None},
                               self.member(slots=[600, 630], schedule_applicable_from=None),
                               {**member, "schedule_applicable_from": at(10, 11, 0).isoformat()}):
            with self.subTest(member=unknown_member):
                report = board_health(old + current, health_settings({"members": [unknown_member]}), now=now)
                quiet = signals(report, "quiet")[0]
                self.assertEqual(quiet["coverage"], "unknown")
                self.assertIn("historical slot expectations are unevaluable", quiet["observed"])
                self.assertEqual(report["signal_coverage"]["quiet"]["state"], "unevaluable")
                self.assertEqual(report["roster"][0]["coverage"]["schedule_applicability"], "unknown")
                self.assertIsNone(report["roster"][0]["next_expected_tick"])

    def test_schedule_scope_pins_deadlines_and_rejects_pre_scope_receipts(self):
        at = lambda mm: NOW.replace(hour=10, minute=mm)
        # Same binding, new version/cadence or lateness expectation at
        # 10:15. Only slots on/after that instant use the new 20-minute bound.
        member = self.member(slots=[600, 630], binding_generation=2,
                             binding_id="bind-2", schedule_version="v2",
                             schedule_applicable_from=at(15).isoformat(),
                             slot_lateness_minutes=20)
        settings = health_settings({"members": [member], "quiet_missed_slots": 1})
        def receipt(mid, cid, scheduled, started):
            return obs(msg(mid, kind="TICK", body=(
                "binding_id: bind-2\nbinding_generation: 2\nschedule_version: v2\n"
                "slot_id: reused\n"
                f"scheduled_for: {at(scheduled).isoformat()}\n"
                f"tick_started_at: {at(started).isoformat()}\n")), cid, at(started))
        # A late pre-scope slot, even with exact current identity, cannot
        # become a current occurrence or update the roster's last tick.
        prior = receipt("prior", 1, 0, 25)
        report = board_health([prior], settings, now=at(40))
        self.assertEqual(signals(report, "quiet"), [])  # 10:30 deadline is 10:50
        self.assertIsNone(report["roster"][0]["last_tick_at"])
        self.assertEqual(report["diagnostics"][0]["classification"], "other-schedule-scope")
        self.assertEqual(health._slot_occurrences(settings.get("members")[0], settings, at(40)),
                         [(at(30), at(50))])
        self.assertEqual(signals(board_health([prior], settings, now=at(49)), "quiet"), [])
        missed = signals(board_health([prior], settings, now=at(50)), "quiet")[0]
        self.assertEqual(missed["coverage"], "complete")
        self.assertIn("missed 1 of 1", missed["observed"])
        self.assertIn(f"pinned deadline {at(50).isoformat()}", missed["observed"])
        # Pre-scope evidence may not poison a current slot with the same ID.
        current = receipt("current", 2, 30, 50)
        report = board_health([prior, current], settings, now=at(50))
        self.assertEqual(signals(report, "quiet"), [])
        self.assertEqual(report["roster"][0]["last_tick_at"], at(50).isoformat())
        # Inclusive applicability boundary: slot exactly at effective start.
        boundary = health_settings({"members": [{**member, "schedule_applicable_from": at(30).isoformat()}],
                                    "quiet_missed_slots": 1})
        self.assertEqual(signals(board_health([current], boundary, now=at(50)), "quiet"), [])
        self.assertIn("missed 1 of 1", signals(board_health([], boundary, now=at(50), expected_run="run-1"), "quiet")[0]["observed"])
        # A scope after the 10:30 slot cannot give that slot a new deadline.
        after = health_settings({"members": [{**member, "schedule_applicable_from": at(31).isoformat()}],
                                 "quiet_missed_slots": 1})
        self.assertEqual(health._slot_occurrences(after.get("members")[0], after, at(50)), [])
        self.assertEqual(signals(board_health([], after, now=at(50), expected_run="run-1"), "quiet"), [])

    def test_historical_slot_mapping_disambiguates_partially_identified_current_receipts(self):
        at = lambda mm: NOW.replace(hour=10, minute=mm)
        member = self.member(slots=[600, 630], binding_generation=2,
                             binding_id="bind-2", schedule_version="v2",
                             schedule_applicable_from=at(15).isoformat())
        settings = health_settings({"members": [member], "quiet_missed_slots": 1})

        def receipt(mid, cid, scheduled, started):
            body = ("binding_id: bind-2\nbinding_generation: 2\nschedule_version: v2\n"
                    "slot_id: slot-A\n")
            if scheduled is not None:
                body += f"scheduled_for: {at(scheduled).isoformat()}\n"
            if started is not None:
                body += f"tick_started_at: {at(started).isoformat()}\n"
            return obs(msg(mid, kind="TICK", body=body), cid,
                       at(started) if started is not None else None)

        historical = receipt("historical", 1, 0, 5)
        ambiguous = receipt("partially-identified", 2, None, 35)
        current_untimed = receipt("current-untimed", 3, 30, None)
        # Review witness: the 10:35 start could still be a late receipt for
        # 10:00. The untimed current mapping proves no current execution.
        for order in ([historical, ambiguous, current_untimed],
                      [current_untimed, ambiguous, historical],
                      [ambiguous, historical]):
            with self.subTest(order=[o.message.message_id for o in order]):
                report = board_health(order, settings, now=at(40))
                quiet = signals(report, "quiet")
                self.assertEqual(len(quiet), 1)
                self.assertEqual(quiet[0]["coverage"], "unknown")
                self.assertEqual(report["signal_coverage"]["quiet"]["state"], "unevaluable")
                entry = report["roster"][0]
                self.assertIsNone(entry["last_tick_at"])
                self.assertIsNone(entry["last_tick_scheduled_for"])
                self.assertEqual(entry["coverage"]["tick_slot"], "unknown")
                diagnostics = {d["message_id"]: d for d in report["diagnostics"]}
                self.assertEqual(diagnostics["historical"]["classification"], "other-schedule-scope")
                self.assertEqual(diagnostics["historical"]["scheduled_for"], at(0).isoformat())
                self.assertEqual(diagnostics["partially-identified"]["classification"],
                                 "unresolved-schedule-scope")
                self.assertIsNone(diagnostics["partially-identified"]["scheduled_for"])
                self.assertIn("unresolved-schedule-scope", health.render_report(report))

        # An independently and explicitly timed current receipt still
        # serves its occurrence; the ambiguous later start cannot replace it.
        current = receipt("current", 4, 30, 32)
        for extra in ([], [ambiguous], [ambiguous, current_untimed]):
            with self.subTest(extra=[o.message.message_id for o in extra]):
                report = board_health([current, historical, *extra], settings, now=at(40))
                self.assertEqual(signals(report, "quiet"), [])
                self.assertEqual(report["signal_coverage"]["quiet"]["state"], "measured-healthy")
                entry = report["roster"][0]
                self.assertEqual(entry["last_tick_at"], at(32).isoformat())
                self.assertEqual(entry["last_tick_scheduled_for"], at(30).isoformat())
                self.assertEqual(entry["last_tick_slot_id"], "slot-A")
                self.assertEqual(entry["coverage"]["tick_slot"], "unknown" if extra else "resolved")

        # Without evidence of historical use, the unique explicit current
        # mapping may still resolve the partially identified current receipt.
        old_version = obs(msg("old-version", kind="TICK", body=(
            historical.message.body.replace("schedule_version: v2", "schedule_version: v1"))),
            5, at(5))
        for extra in ([], [old_version]):
            with self.subTest(unrelated=[o.message.message_id for o in extra]):
                report = board_health([current_untimed, ambiguous, *extra], settings, now=at(40))
                self.assertEqual(signals(report, "quiet"), [])
                self.assertEqual(report["roster"][0]["last_tick_at"], at(35).isoformat())
                self.assertEqual(report["roster"][0]["last_tick_scheduled_for"], at(30).isoformat())

        # Quarantined conflicting logical receipts are not execution proof,
        # but their historical claims cannot make an opaque mapping unique.
        conflict = receipt("historical", 6, 0, 6)
        report = board_health([historical, conflict, ambiguous, current_untimed],
                              settings, now=at(40))
        self.assertEqual(signals(report, "quiet")[0]["coverage"], "unknown")
        self.assertIsNone(report["roster"][0]["last_tick_at"])
        self.assertEqual({d["classification"] for d in report["diagnostics"]},
                         {"logical-conflict", "unresolved-schedule-scope"})
        report = board_health([historical, conflict, current], settings, now=at(40))
        self.assertEqual(signals(report, "quiet"), [])
        self.assertEqual(report["roster"][0]["last_tick_at"], at(32).isoformat())

    def test_applicable_scope_settings_file_round_trip_and_refusal(self):
        member = self.member(slots=[600], schedule_applicable_from="2026-12-10T10:55:00+01:00")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "health.json")
            path.write_text(json.dumps({"members": [member]}), encoding="utf-8")
            loaded = load_settings(Path(tmp), settings_file=path)
            self.assertEqual(loaded.get("members")[0]["schedule_applicable_from"],
                             "2026-12-10T09:55:00+00:00")
            self.assertEqual(loaded.source("members"), "--settings file")
            report = board_health([], loaded, now=NOW, expected_run="run-1")
            json.dumps(report)  # normalized scope remains JSON serializable
            self.assertEqual(report["roster"][0]["schedule_applicable_from"],
                             "2026-12-10T09:55:00+00:00")
            for bad in ("", "not-a-time", "2026-12-10", "2026-12-10T09:55:00",
                        123, True):
                with self.subTest(bad=bad), self.assertRaisesRegex(HealthError, "schedule_applicable_from"):
                    health_settings({"members": [{**member, "schedule_applicable_from": bad}]})

    def test_nested_list_tick_example_does_not_serve_slot(self):
        settings = self._single_slot_settings()
        for example in ("- ```\n  tick-started: 2026-12-10T10:05:00Z\n  ```\n",
                        "1. Example\n   ~~~\n   tick-started: 2026-12-10T10:05:00Z\n   ~~~\n"):
            status = obs(msg("example", body=example), 1, NOW.replace(hour=10, minute=5))
            report = board_health([status], settings, now=NOW.replace(hour=10, minute=10))
            self.assertIsNone(report["roster"][0]["last_tick_at"])
            self.assertIn("missed 1 of 1", signals(report, "quiet")[0]["observed"])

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

    def test_answer_type_and_comment_id_reply_to_discharge_unanswered_ask(self):
        ask = obs(msg("ask-cid", frm="worker", frm_session="work-1",
                      to="lead", to_session="lead-1", kind="REQUEST"),
                  5551234, NOW - timedelta(hours=48))
        wrong_session = obs(msg("ans-wrong", frm="lead", frm_session="lead-1",
                                to="worker", to_session="work-9",
                                kind="ANSWER", reply_to="5551234"),
                            5551235, NOW - timedelta(hours=1))
        report = board_health([ask, wrong_session], health_settings(), now=NOW)
        self.assertEqual([f["subject"] for f in signals(report, "unanswered-ask")],
                         ["ask-cid"])
        answer = obs(msg("ans-ok", frm="lead", frm_session="lead-1",
                         to="worker", to_session="all",
                         kind="ANSWER", reply_to="5551234"),
                     5551236, NOW - timedelta(hours=1))
        report = board_health([ask, answer], health_settings(), now=NOW)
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


    def test_replayed_ask_cannot_reopen_after_answer_and_load_counts_native(self):
        ask = self.ask(NOW - timedelta(hours=48))
        answer = obs(msg("answer", frm="lead", frm_session="lead-1", to="worker",
                         to_session="work-1", kind="DECISION", reply_to="ask-1"),
                     101, NOW - timedelta(hours=30))
        replay = obs(ask.message, 102, NOW - timedelta(hours=25))
        settings = health_settings({"load_window_hours": 72, "load_max_total": 2})
        report = board_health([replay, answer, ask], settings, now=NOW)
        self.assertEqual(signals(report, "unanswered-ask"), [])
        lead = next(e for e in report["roster"] if e["subject"] == "lead/lead-1")
        self.assertEqual(lead["waiting_on"], [])
        self.assertEqual(len(signals(report, "load")), 1)
        self.assertIn("3 timed message", signals(report, "load")[0]["observed"])
        self.assertEqual(report["diagnostics"][0]["comment_id"], 102)
        self.assertEqual(report["diagnostics"][0]["classification"], "logical-replay")
        # Conflicting payloads under the answer ID cannot establish resolution.
        conflict = obs(msg("answer", frm="lead", frm_session="lead-1", to="other",
                           to_session="other-1", kind="DECISION", reply_to="ask-1"),
                       103, NOW - timedelta(hours=24))
        report = board_health([ask, answer, replay, conflict], settings, now=NOW)
        self.assertEqual([f["subject"] for f in signals(report, "unanswered-ask")], ["ask-1"])
        lead = next(e for e in report["roster"] if e["subject"] == "lead/lead-1")
        self.assertEqual(lead["waiting_on"], ["ask-1"])
        self.assertEqual(sum(d["classification"] == "logical-conflict"
                             for d in report["diagnostics"]), 2)

    def test_quoted_supersession_is_not_asserted(self):
        ask = self.ask(NOW - timedelta(hours=48))
        examples = ("```\nsupersedes: ask-1\n```\n",
                    "~~~text\nsupersedes: ask-1\n~~~\n",
                    "> supersedes: ask-1\n", "> Example:\nsupersedes: ask-1\n",
                    "    supersedes: ask-1\n", "<!--\nsupersedes: ask-1\n-->\n",
                    "Example <!-- hidden\nsupersedes: ask-1\n-->\n",
                    "Example <!-- first --> prose <!-- second\nsupersedes: ask-1\n-->\n",
                    "Example <!--\n```\nsupersedes: ask-1\n-->\n",
                    "- ```\n  supersedes: ask-1\n  ```\n",
                    "1. ~~~text\n   supersedes: ask-1\n   ~~~\n",
                    "- Example\n  ```\n  supersedes: ask-1\n  ```\n",
                    "- Example\n  - ```\n    supersedes: ask-1\n    ```\n",
                    "- > Example\n  supersedes: ask-1\n",
                    "- Example\nsupersedes: ask-1\n")
        for example in examples:
            with self.subTest(example=example):
                replacement = obs(msg("ask-2", kind="REQUEST",
                                      body="Example of format:\n\n" + example),
                                  2, NOW - timedelta(hours=47))
                report = board_health([ask, replacement], health_settings(), now=NOW)
                self.assertIn("ask-1", [f["subject"] for f in signals(report, "unanswered-ask")])
                # Real asserted supersession alongside a quoted example still works.
                actual = obs(msg("ask-2", kind="REQUEST", body=example +
                                 "\nsupersedes: ask-1\n"), 2, NOW - timedelta(hours=47))
                report = board_health([ask, actual], health_settings(), now=NOW)
                self.assertNotIn("ask-1", [f["subject"] for f in signals(report, "unanswered-ask")])
        # A comment must not truncate an asserted value to the target ID.
        different = obs(msg("ask-2", kind="REQUEST",
                            body="supersedes: ask-1 <!-- note --> different\n"),
                        2, NOW - timedelta(hours=47))
        report = board_health([ask, different], health_settings(), now=NOW)
        self.assertIn("ask-1", [f["subject"] for f in signals(report, "unanswered-ask")])


    def test_genuine_fields_after_nested_fence_remain_asserted(self):
        ask = self.ask(NOW - timedelta(hours=48))
        example = "- ```\n  supersedes: other\n  ```\n"
        # A dedented line after a closed nested fence is a genuine field;
        # a blank separator must also preserve the existing 1-space form.
        for assertion in ("supersedes: ask-1\n", "\n supersedes: ask-1\n"):
            replacement = obs(msg("ask-2", kind="REQUEST", body=example + assertion),
                              2, NOW - timedelta(hours=47))
            report = board_health([ask, replacement], health_settings(), now=NOW)
            self.assertNotIn("ask-1", [f["subject"] for f in signals(report, "unanswered-ask")])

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

    def test_ambiguous_merge_round_cannot_be_cleared_by_r1_review(self):
        # A merge claiming both round r1 and round r2 is ambiguous
        # merge context: the assigned r1 acceptance cannot clear it by
        # skipping the round comparison.
        settings = self._assigned_settings()
        merge = self.merge(
            "task: HB-9\nhead: abc123\nevidence: proof-1\n"
            "workflow: standard\nround: r1\nround: r2\n")
        review = self.review(
            2, NOW - timedelta(hours=1),
            body="task: HB-9\nhead: abc123\nverdict: ACCEPT\n"
                 "receipt: rcpt-1\nworkflow: standard\nround: r1\n")
        report = board_health([merge, review], settings, now=NOW)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)
        # An empty round: occurrence is likewise not a matchable round.
        merge = self.merge(
            "task: HB-9\nhead: abc123\nevidence: proof-1\n"
            "workflow: standard\nround:\n")
        report = board_health([merge, review], settings, now=NOW)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)

    def test_repeated_empty_head_close_is_invalid(self):
        # head: abc123 followed by an empty head: -- the empty second
        # occurrence is preserved and fails validity and exactly-once,
        # even when settings omit head from the required-fields list.
        settings = health_settings(
            {"close_required_fields": ["task", "evidence"]})
        merge = self.merge(
            "task: HB-9\nhead: abc123\nhead:\nevidence: proof-1\n")
        closed = signals(board_health([merge], settings, now=NOW),
                         "closed-line")
        self.assertEqual(len(closed), 1)
        self.assertIn("head", closed[0]["observed"])
        self.assertIn("ambiguous", closed[0]["observed"])
        self.assertIn("empty", closed[0]["observed"])
        # A sole empty head: is present-but-invalid, not a pass.
        merge = self.merge("task: HB-9\nhead:\nevidence: proof-1\n")
        report = board_health([merge], settings, now=NOW)
        closed = signals(report, "closed-line")
        self.assertEqual(len(closed), 1)
        self.assertIn("head", closed[0]["observed"])
        self.assertIn("empty", closed[0]["observed"])
        self.assertEqual(len(signals(report, "merge-without-review")), 1)

    def test_workflow_not_requiring_acceptance_needs_no_review(self):
        # The exemption comes from an independent task/workflow declaration,
        # not the close itself. An unrelated assignment does not block it.
        settings = self._assigned_settings(
            task_workflows={"HB-10": "docs-only"})
        merge = self.merge("task: HB-10\nhead: abc123\nevidence: proof-1\n"
                           "workflow: docs-only\n")
        report = board_health([merge], settings, now=NOW)
        self.assertEqual(signals(report, "merge-without-review"), [])
        self.assertEqual(signals(report, "closed-line"), [])
        # The same task cannot change its workflow by posting a different close.
        required = self.merge("task: HB-10\nhead: abc123\nevidence: proof-1\n"
                              "workflow: standard\n")
        report = board_health([required], settings, now=NOW)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)

    def test_merge_cannot_exempt_itself_from_assigned_or_undeclared_review(self):
        claimed = self._workflow_merge(workflow="docs-only")
        for settings in (self._assigned_settings(),
                         self._assigned_settings(task_workflows={"HB-9": "docs-only"}),
                         self._assigned_settings(review_assignments=[]),
                         self._assigned_settings(review_assignments=[],
                                                 task_workflows={"HB-9": "standard"})):
            with self.subTest(settings=settings.values):
                report = board_health([claimed], settings, now=NOW)
                self.assertEqual(len(signals(report, "merge-without-review")), 1)
                self.assertEqual(signals(report, "closed-line"), [])
        # Wrong head/round in the self-described exemption cannot evade an
        # assignment that names an exact candidate and round.
        settings = self._assigned_settings(review_assignments=[{
            "task": "HB-9", "head": "other-head", "reviewer_role": "manager",
            "round": "r2", "workflow": "standard"}])
        self.assertEqual(len(signals(board_health([claimed], settings, now=NOW),
                                     "merge-without-review")), 1)
        with self.assertRaisesRegex(HealthError, "undeclared review_workflows"):
            health_settings({"task_workflows": {"HB-9": "docs-only"}})


    def test_missing_round_and_empty_review_context_are_not_wildcards(self):
        settings = self._assigned_settings()
        review = self.review(
            2, NOW - timedelta(hours=1),
            body="task: HB-9\nhead: abc123\nverdict: ACCEPT\n"
                 "receipt: rcpt-1\nworkflow: standard\nround: r1\n")
        merge = self.merge("task: HB-9\nhead: abc123\nevidence: proof-1\n"
                           "workflow: standard\n")
        self.assertEqual(len(signals(board_health([merge, review], settings,
                         now=NOW), "merge-without-review")), 1)
        # Named workflow/round cannot be verified solely by global roles.
        roles = health_settings({"reviewer_roles": ["manager"],
                                 "review_workflows": {"standard": "required"}})
        self.assertEqual(len(signals(board_health(
            [self._workflow_merge(), review], roles, now=NOW),
            "merge-without-review")), 1)
        # An empty candidate must never match another empty candidate.
        merge = self.merge("task: HB-9\nhead:\nevidence: proof-1\n")
        review = self.review(
            2, NOW - timedelta(hours=1),
            body="task: HB-9\nhead:\nverdict: ACCEPT\nreceipt: rcpt-1\n")
        report = board_health([merge, review], roles, now=NOW)
        self.assertEqual(len(signals(report, "closed-line")), 1)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)

    def test_quoted_fields_cannot_verify_review_or_close(self):
        settings = health_settings({"reviewer_roles": ["manager"]})
        close_body = "task: HB-9\nhead: abc123\nevidence: proof-1\n"
        merge = self.merge(close_body)
        review_body = "task: HB-9\nhead: abc123\nverdict: ACCEPT\nreceipt: rcpt-1\n"
        review = self.review(2, NOW - timedelta(hours=1),
                             body="Example only:\n```text\n" + review_body + "```\n")
        report = board_health([merge, review], settings, now=NOW)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)
        self.assertEqual(signals(report, "closed-line"), [])
        quoted = self.merge("~~~\n" + close_body + "~~~\n")
        report = board_health([quoted], settings, now=NOW)
        self.assertEqual(len(signals(report, "closed-line")), 1)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)
        # Quoted duplicate does not contaminate an otherwise valid asserted form.
        actual = self.merge(close_body + "```\nhead: other\n```\n")
        valid = self.review(2, NOW - timedelta(hours=1), body=review_body)
        self.assertEqual(signals(board_health([actual, valid], settings, now=NOW),
                                 "closed-line"), [])
        # One-to-three leading spaces do not turn repeated fields into code.
        malformed = self.merge(close_body + " head:\n")
        report = board_health([malformed, valid], settings, now=NOW)
        self.assertEqual(len(signals(report, "closed-line")), 1)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)
        # A conflicting logical review cannot verify an otherwise valid close.
        contrary = obs(msg(valid.message.message_id, frm="manager", frm_session="mgr-1",
                           to="worker", kind="REVIEW", body=review_body.replace("ACCEPT", "CHANGES")),
                       3, NOW - timedelta(minutes=30))
        report = board_health([actual, valid, contrary], settings, now=NOW)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)
        self.assertEqual({d["classification"] for d in report["diagnostics"]},
                         {"logical-conflict"})


    def test_inline_comments_cannot_assert_review_or_close_fields(self):
        settings = health_settings({"reviewer_roles": ["manager"]})
        close = "task: HB-9\nhead: abc123\nevidence: proof-1\n"
        review = "task: HB-9\nhead: abc123\nverdict: ACCEPT\nreceipt: rcpt-1\n"
        merge = self.merge(close)
        commented_review = self.review(2, NOW - timedelta(hours=1),
                                       body="Example <!--\n" + review + "-->\n")
        report = board_health([merge, commented_review], settings, now=NOW)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)
        hidden_close = self.merge("Example <!--\n" + close + "-->\n")
        report = board_health([hidden_close], settings, now=NOW)
        self.assertEqual(len(signals(report, "closed-line")), 1)
        valid = self.review(2, NOW - timedelta(hours=1), body=review)
        # Hidden fields do not count as duplicates. Comment markers within
        # an actual code fence must not hide a later asserted field.
        for hidden in ("Example <!--\nhead: other\n-->\n",
                       "```\nexample <!--\nhead: other\n```\n"):
            with self.subTest(hidden=hidden):
                actual = self.merge(hidden + close)
                report = board_health([actual, valid], settings, now=NOW)
                self.assertEqual(signals(report, "closed-line"), [])
                self.assertEqual(signals(report, "merge-without-review"), [])
        # Empty asserted identity remains an invalid occurrence even when
        # its value was commented out, including a duplicate empty field.
        malformed = self.merge(close + "head: <!-- hidden value -->\n")
        report = board_health([malformed, valid], settings, now=NOW)
        self.assertEqual(len(signals(report, "closed-line")), 1)
        self.assertEqual(len(signals(report, "merge-without-review")), 1)

    def test_exact_native_payload_digest_survives_fixture_and_reader_boundary(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from otto.packs.boards.boards import ClassifiedComment, _payload_digest, parse_message

        settings = health_settings({"reviewer_roles": ["manager"]})
        merge = self.merge("task: HB-9\nhead: abc123\nevidence: proof-1\n")
        review = self.review(2, NOW - timedelta(hours=1))
        merged_wire = format_message(merge.message, extra_types=EXTRA)
        wire = format_message(review.message, extra_types=EXTRA)
        header, body = wire.split("\n\n", 1)
        variants = (wire.replace("run: run-1", "run:  run-1", 1),
                    "\n".join(reversed(header.splitlines())) + "\n\n" + body)
        for altered in variants:
            with self.subTest(altered=altered):
                self.assertEqual(parse_message(wire, extra_types=EXTRA),
                                 parse_message(altered, extra_types=EXTRA))
                self.assertNotEqual(_payload_digest(wire), _payload_digest(altered))
                # Identical native bytes replay; different bytes conflict.
                for second, classification in ((wire, "logical-replay"),
                                               (altered, "logical-conflict")):
                    payloads = [merged_wire, wire, second]
                    with tempfile.TemporaryDirectory() as tmp:
                        path = Path(tmp, "board.json")
                        path.write_text(json.dumps([
                            {"message": value, "comment_id": i + 1,
                             "observed_at": NOW.isoformat()}
                            for i, value in enumerate(payloads)]), encoding="utf-8")
                        fixture = load_fixture(path, extra_types=EXTRA)
                    self.assertEqual([o.payload_digest for o in fixture],
                                     [_payload_digest(value) for value in payloads])
                    native = tuple(ClassifiedComment(i + 1, 1, "sender", None,
                        "filtered_wrong_recipient", "same run", _payload_digest(value),
                        value, parse_message(value, extra_types=EXTRA))
                        for i, value in enumerate(payloads))
                    # Exercise the actual health adapter at the HB-2a seam;
                    # a separate transport test exercises the real reader.
                    with patch.object(health, "read_board", return_value=SimpleNamespace(
                            messages=native, cache_stats={}, segments=(1,))):
                        live, _ = collect_from_board(None, repository="example/repo",
                                                     root_issue=1, run="run-1")
                    self.assertEqual([o.payload_digest for o in live], [m.digest for m in native])
                    for observations in (fixture, live):
                        report = board_health(observations, settings, now=NOW)
                        self.assertEqual({d["classification"] for d in report["diagnostics"]},
                                         {classification})
                        self.assertEqual(len(signals(report, "merge-without-review")),
                                         int(classification == "logical-conflict"))
                        self.assertEqual(report["signal_coverage"]["load"]["timed_observations"]
                                         + report["signal_coverage"]["load"]["untimed_observations"], 3)

    def test_nested_list_examples_cannot_assert_review_or_close_forms(self):
        settings = health_settings({"reviewer_roles": ["manager"]})
        close = "task: HB-9\nhead: abc123\nevidence: proof-1\n"
        review = "task: HB-9\nhead: abc123\nverdict: ACCEPT\nreceipt: rcpt-1\n"
        def nested(form):
            return "- ```\n" + "".join("  " + line for line in form.splitlines(True)) + "  ```\n"
        merge = self.merge(close)
        hidden = self.review(2, NOW - timedelta(hours=1), body=nested(review))
        self.assertEqual(len(signals(board_health([merge, hidden], settings, now=NOW),
                                     "merge-without-review")), 1)
        bad = self.merge(nested(close))
        self.assertEqual(len(signals(board_health([bad], settings, now=NOW), "closed-line")), 1)
        valid = self.review(2, NOW - timedelta(hours=1), body=review)
        for suffix in ("", "head:\n", " head: other\n"):
            # A hidden duplicate cannot invalidate a genuine form. A
            # genuine empty or repeated field after the list still must.
            actual = self.merge(nested("head: hidden\n") + close + suffix)
            result = board_health([actual, valid], settings, now=NOW)
            self.assertEqual(len(signals(result, "closed-line")), int(bool(suffix)))
            self.assertEqual(len(signals(result, "merge-without-review")), int(bool(suffix)))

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
            [], self.settings(), now=NOW, expected_run="run-1",
            canonical_dependencies=self.canonical()), "moved-dependency")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["subject"], "DT-3b")
        self.assertIn("HB-2b", findings[0]["scope"])
        self.assertEqual(findings[0]["responsible_role"], "HB-2b")
        self.assertIn("bbb222", findings[0]["observed"])

    def test_current_pin_and_updated_setting_clear_it(self):
        self.assertEqual(signals(board_health(
            [], self.settings("bbb222"), now=NOW, expected_run="run-1",
            canonical_dependencies=self.canonical()), "moved-dependency"), [])
        # Corrected canonical state (pin back to the expected value) clears.
        self.assertEqual(signals(board_health(
            [], self.settings(), now=NOW, expected_run="run-1",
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
        from otto.core.records import Record, RelationshipRow
        from otto.records import RecordBatch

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
            [], self.settings(), now=NOW, expected_run="run-1", canonical_dependencies=deps),
            "moved-dependency")
        self.assertEqual(len(findings), 1)
        self.assertIn("HB-9", findings[0]["scope"])
        # Corrected canonical state clears the finding.
        corrected = health.dependencies_from_canonical(
            batch("aaa111"),
            task_texts={"projects/boards-lane/tasks.md": tasks})
        self.assertEqual(signals(board_health(
            [], self.settings(), now=NOW, expected_run="run-1",
            canonical_dependencies=corrected), "moved-dependency"), [])

    def test_release_movement_via_canonical_release_lane_project_topology(self):
        from otto.ids import RecordRef, SourceLocation
        from otto.core.records import Record, RelationshipRow
        from otto.records import RecordBatch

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
            [], settings, now=NOW, expected_run="run-1", canonical_dependencies=deps),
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
            [], settings, now=NOW, expected_run="run-1", canonical_dependencies=[dep]),
            "moved-dependency")
        self.assertEqual(len(findings), 1)
        self.assertIn("release", findings[0]["observed"])
        # A state movement is reported even when pin and release match.
        settings = health_settings({
            "expected_dependency_pins": {"DT-3b": "p1"},
            "expected_dependency_releases": {"DT-3b": "release:r2"},
            "expected_dependency_states": {"DT-3b": "open"}})
        findings = signals(board_health(
            [], settings, now=NOW, expected_run="run-1", canonical_dependencies=[dep]),
            "moved-dependency")
        self.assertEqual(len(findings), 1)
        self.assertIn("state", findings[0]["observed"])
        self.assertIn("blocked", findings[0]["observed"])

    def test_task_state_comes_from_own_pack_not_consumer_local(self):
        from otto.ids import RecordRef, SourceLocation
        from otto.core.records import Record
        from otto.records import RecordBatch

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
        # A typed dependency record beside the owning task table is
        # canonical ownership evidence; a consumer's use is not.
        dependency = Record(RecordRef("dependency", "DT-1"),
                            SourceLocation("projects/owner-proj/dt-1.md", 1))
        deps = health.dependencies_from_canonical(
            RecordBatch((owner, consumer, dependency), ()),
            task_texts={"projects/owner-proj/tasks.md": owner_tasks,
                        "projects/consumer-proj/tasks.md": consumer_tasks})
        dep = next(d for d in deps if d.matches("DT-1"))
        # Current state is the owner pack's BLOCKED, not the consumer
        # pack's stale local "[ ]" row for the same id.
        self.assertEqual(dep.state, "BLOCKED")
        settings = health_settings(
            {"expected_dependency_states": {"DT-1": "open"}})
        findings = signals(board_health(
            [], settings, now=NOW, expected_run="run-1", canonical_dependencies=deps),
            "moved-dependency")
        self.assertEqual(len(findings), 1)
        self.assertIn("BLOCKED", findings[0]["observed"])
        settings = health_settings(
            {"expected_dependency_states": {"DT-1": "BLOCKED"}})
        self.assertEqual(signals(board_health(
            [], settings, now=NOW, expected_run="run-1", canonical_dependencies=deps),
            "moved-dependency"), [])

    def _task_pack_fixture(self, records_order):
        from otto.ids import RecordRef, SourceLocation
        from otto.core.records import Record

        owner_ref = RecordRef("project", "owner-proj")
        consumer_ref = RecordRef("project", "consumer-proj")
        dep_ref = RecordRef("dependency", "DT-1")
        by_ref = {
            "owner": Record(owner_ref,
                            SourceLocation("projects/owner-proj/plan.md", 1),
                            status="active"),
            "consumer": Record(consumer_ref,
                               SourceLocation(
                                   "projects/consumer-proj/plan.md", 1),
                               status="active"),
            "dep": Record(dep_ref,
                          SourceLocation("projects/owner-proj/dt-1.md", 1),
                          status="active", fields={"Pin": "pin-owner"}),
        }
        header = ("# Tasks\n\n"
                  "| Task / outcome | Route | Depends on | Scope | "
                  "Focused proof | Progress |\n"
                  "|---|---|---|---|---|---|\n")
        texts = {
            "projects/owner-proj/tasks.md": header + (
                "| DT-1 land | N | — | scope | proof | "
                "[BLOCKED] waiting |\n"
                "| DT-2 build | N | DT-1 | scope | proof | [ ] |\n"),
            "projects/consumer-proj/tasks.md": header + (
                "| HB-9 build | N | DT-1 | scope | proof | [ ] |\n"
                "| DT-1 local copy | N | — | scope | proof | [ ] |\n"),
        }
        records = tuple(by_ref[name] for name in records_order)
        return records, texts

    def test_task_ownership_independent_of_record_order_both_ways(self):
        # Reversing record order must not let the consumer's stale
        # DT-1 row (state open) win over the owner's BLOCKED row:
        # ownership comes from the typed record's canonical table, not
        # consumer context or iteration order (owner itself consumes DT-1).
        from otto.records import RecordBatch

        for order in (("owner", "consumer", "dep"),
                      ("consumer", "dep", "owner"),
                      ("dep", "consumer", "owner")):
            with self.subTest(order=order):
                records, texts = self._task_pack_fixture(order)
                deps = health.dependencies_from_canonical(
                    RecordBatch(records, ()), task_texts=texts)
                dep = next(d for d in deps if d.matches("DT-1"))
                self.assertEqual(dep.state, "BLOCKED")
                self.assertEqual(dep.pin, "pin-owner")
                settings = health_settings({
                    "expected_dependency_states": {"DT-1": "open"},
                    "expected_dependency_pins": {"DT-1": "pin-stale"}})
                findings = signals(board_health(
                    [], settings, now=NOW, expected_run="run-1", canonical_dependencies=deps),
                    "moved-dependency")
                observed = " ".join(f["observed"] for f in findings)
                self.assertIn("BLOCKED", observed)
                self.assertIn("pin-owner", observed)

    def test_ambiguous_duplicate_task_ownership_is_unknown_both_orders(self):
        # Two non-consuming packs define DT-9 with different states and
        # a third pack consumes it: ownership is ambiguous, so state
        # stays explicitly unknown (no candidate clears an expectation)
        # in either record order.
        from otto.ids import RecordRef, SourceLocation
        from otto.core.records import Record
        from otto.records import RecordBatch

        def proj(name):
            return Record(RecordRef("project", name),
                          SourceLocation(f"projects/{name}/plan.md", 1),
                          status="active")

        alpha, beta, gamma = proj("alpha-proj"), proj("beta-proj"), \
            proj("gamma-proj")
        header = ("# Tasks\n\n"
                  "| Task / outcome | Route | Depends on | Scope | "
                  "Focused proof | Progress |\n"
                  "|---|---|---|---|---|---|\n")
        texts = {
            "projects/alpha-proj/tasks.md": header + (
                "| DT-9 land | N | — | scope | proof | [BLOCKED] waiting |\n"),
            "projects/beta-proj/tasks.md": header + (
                "| DT-9 land | N | — | scope | proof | [ ] |\n"),
            "projects/gamma-proj/tasks.md": header + (
                "| HB-9 build | N | DT-9 | scope | proof | [ ] |\n"),
        }
        for records in ((alpha, beta, gamma), (gamma, beta, alpha)):
            with self.subTest(first=records[0].ref.id):
                deps = health.dependencies_from_canonical(
                    RecordBatch(records, ()), task_texts=texts)
                dep = next(d for d in deps if d.matches("DT-9"))
                self.assertIsNone(dep.state)
                joined = " ".join(dep.evidence)
                self.assertIn("ambiguous task ownership for DT-9", joined)
                self.assertIn("alpha-proj/tasks.md", joined)
                self.assertIn("beta-proj/tasks.md", joined)
                for want in ("BLOCKED", "open"):
                    settings = health_settings(
                        {"expected_dependency_states": {"DT-9": want}})
                    findings = signals(board_health(
                        [], settings, now=NOW, expected_run="run-1", canonical_dependencies=deps),
                        "moved-dependency")
                    self.assertEqual(len(findings), 1)
                    self.assertEqual(findings[0]["coverage"], "unknown")

    def _topology_batch(self, rows):
        from otto.ids import RecordRef, SourceLocation
        from otto.core.records import Record
        from otto.records import RecordBatch

        def rec(kind, name, path, **kw):
            return Record(RecordRef(kind, name),
                          SourceLocation(path, 1), status="active", **kw)

        records = (
            rec("release", "release-1", "releases/release-1.md"),
            rec("release", "release-2", "releases/release-2.md"),
            rec("lane", "lane-1", "releases/release-1/briefs/lane-1.md"),
            rec("lane", "lane-2", "releases/release-2/briefs/lane-2.md"),
            rec("project", "dep-proj", "projects/dep-proj/plan.md",
                fields={"Pin": "aaa111"}),
        )
        return RecordBatch(records, tuple(rows))

    def test_multiple_releases_for_lane_ambiguous_both_orders(self):
        # A continuing lane referenced by two releases: every release
        # is preserved, none is selected, in either row order.
        from otto.ids import RecordRef
        from otto.core.records import RelationshipRow

        r1 = RecordRef("release", "release-1")
        r2 = RecordRef("release", "release-2")
        lane = RecordRef("lane", "lane-1")
        proj = RecordRef("project", "dep-proj")
        has = [
            RelationshipRow(r1, "has-lane", lane, "delivery",
                            "releases/release-1.md", 3),
            RelationshipRow(r2, "has-lane", lane, "delivery",
                            "releases/release-2.md", 3),
        ]
        inc = RelationshipRow(lane, "includes-project", proj, "included",
                              "releases/release-1/briefs/lane-1.md", 3)
        for rows in (has + [inc], list(reversed(has)) + [inc]):
            with self.subTest(order=[r.source.id for r in rows[:2]]):
                deps = health.dependencies_from_canonical(
                    self._topology_batch(rows))
                dep = next(d for d in deps if d.matches("dep-proj"))
                self.assertIsNone(dep.release)
                self.assertEqual(dep.releases,
                                 ("release:release-1", "release:release-2"))
                self.assertEqual(dep.lanes, ("lane:lane-1",))
                self.assertTrue(any("ambiguous releases" in e
                                    for e in dep.evidence))
                settings = health_settings({
                    "expected_dependency_releases":
                        {"dep-proj": "release:release-1"}})
                findings = signals(board_health(
                    [], settings, now=NOW, expected_run="run-1", canonical_dependencies=deps),
                    "moved-dependency")
                self.assertEqual(len(findings), 1)
                self.assertEqual(findings[0]["coverage"], "unknown")
                self.assertIn("ambiguous", findings[0]["observed"])
                self.assertIn("release:release-1", findings[0]["observed"])
                self.assertIn("release:release-2", findings[0]["observed"])

    def test_multiple_lanes_for_project_ambiguous_both_orders(self):
        # A project included by two lanes pointing at different
        # releases is ambiguous in either row order; two lanes pointing
        # at the same single release stay unambiguous.
        from otto.ids import RecordRef
        from otto.core.records import RelationshipRow

        def build(lane_release):
            # lane_release: {"lane-1": "release-1"|"release-2", ...}
            rows = []
            refs = {}
            for lane_name, rel_name in sorted(lane_release.items()):
                lane = RecordRef("lane", lane_name)
                rel = RecordRef("release", rel_name)
                refs[lane_name] = lane
                rows.append(RelationshipRow(
                    rel, "has-lane", lane, "delivery",
                    f"releases/{rel_name}.md", 3))
                rows.append(RelationshipRow(
                    lane, "includes-project",
                    RecordRef("project", "dep-proj"), "included",
                    f"releases/{rel_name}/briefs/{lane_name}.md", 3))
            return rows

        proj = "dep-proj"
        for rows in (build({"lane-1": "release-1", "lane-2": "release-2"}),
                     list(reversed(
                         build({"lane-1": "release-1",
                                "lane-2": "release-2"})))):
            with self.subTest(rows=len(rows)):
                deps = health.dependencies_from_canonical(
                    self._topology_batch(rows))
                dep = next(d for d in deps if d.matches(proj))
                self.assertIsNone(dep.release)
                self.assertEqual(dep.lanes, ("lane:lane-1", "lane:lane-2"))
                self.assertEqual(dep.releases,
                                 ("release:release-1", "release:release-2"))
        same = build({"lane-1": "release-1", "lane-2": "release-1"})
        for rows in (same, list(reversed(same))):
            deps = health.dependencies_from_canonical(
                self._topology_batch(rows))
            dep = next(d for d in deps if d.matches(proj))
            self.assertEqual(dep.release, "release:release-1")
            self.assertEqual(dep.releases, ("release:release-1",))
            self.assertEqual(dep.lanes, ("lane:lane-1", "lane:lane-2"))


    def test_kind_qualified_records_do_not_collapse_under_bare_alias(self):
        from otto.ids import RecordRef, SourceLocation
        from otto.core.records import Record
        from otto.records import RecordBatch

        a = Record(RecordRef("dependency", "DT-1"),
                   SourceLocation("deps/dt.md", 1), fields={"Pin": "a"})
        b = Record(RecordRef("project", "DT-1"),
                   SourceLocation("projects/dt/plan.md", 1), fields={"Pin": "b"})
        for records in ((a, b), (b, a)):
            deps = health.dependencies_from_canonical(RecordBatch(records, ()))
            self.assertEqual({d.name: d.pin for d in deps},
                             {"dependency:DT-1": "a", "project:DT-1": "b"})
            report = board_health([], health_settings({
                "expected_dependency_pins": {"DT-1": "a",
                                             "dependency:DT-1": "a",
                                             "project:DT-1": "b"}}),
                now=NOW, expected_run="run-1", canonical_dependencies=deps)
            findings = signals(report, "moved-dependency")
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0]["coverage"], "unknown")
            self.assertIn("ambiguous canonical dependency identity",
                          findings[0]["observed"])

    def test_ambiguous_task_owner_cannot_retain_record_state_or_release(self):
        from otto.ids import RecordRef, SourceLocation
        from otto.core.records import Record, RelationshipRow
        from otto.records import RecordBatch

        records, texts = self._task_pack_fixture(("owner", "consumer", "dep"))
        owner, consumer, dependency = records
        # This stale record is not located in a defining pack, so it
        # supplies no canonical ownership evidence for the duplicate rows.
        stale = Record(dependency.ref, SourceLocation("deps/dt-1.md", 1),
                       status="open",
                       fields={"Pin": "pin-owner", "release": "release:r1"})
        alternate = Record(RecordRef("project", "alternate"),
                           SourceLocation("projects/alternate/plan.md", 1),
                           status="active")
        texts["projects/alternate/tasks.md"] = texts["projects/owner-proj/tasks.md"]
        lane = RecordRef("lane", "owner-lane")
        relations = [
            RelationshipRow(RecordRef("release", release), "has-lane", lane,
                            "delivery", f"releases/{release}.md", 1)
            for release in ("r1", "r2")]
        relations.append(RelationshipRow(lane, "includes-project", owner.ref,
                                         "included", "lane.md", 1))
        for order, edges in (((owner, consumer, stale, alternate), relations),
                             ((alternate, stale, consumer, owner),
                              list(reversed(relations)))):
            deps = health.dependencies_from_canonical(
                RecordBatch(order, tuple(edges)), task_texts=texts)
            dep = next(d for d in deps if d.name == "dependency:DT-1")
            self.assertIsNone(dep.state)
            self.assertIsNone(dep.release)
            self.assertEqual(dep.pin, "pin-owner")
            self.assertEqual(dep.releases, ("release:r1", "release:r2"))
            report = board_health([], health_settings({
                "expected_dependency_states": {"DT-1": "open"},
                "expected_dependency_releases": {"DT-1": "release:r1"},
                "expected_dependency_pins": {"DT-1": "pin-owner"}}),
                now=NOW, expected_run="run-1", canonical_dependencies=deps)
            self.assertEqual(len(signals(report, "moved-dependency")), 2)
            self.assertTrue(all(f["coverage"] == "unknown"
                                for f in signals(report, "moved-dependency")))
        # With one defining table the state is known, but two releases
        # still cannot select the stale explicit release from the record.
        # Remove the consumer's duplicate definition, not its dependency.
        texts["projects/consumer-proj/tasks.md"] = "\n".join(
            line for line in texts["projects/consumer-proj/tasks.md"].splitlines()
            if "DT-1 local copy" not in line)
        deps = health.dependencies_from_canonical(
            RecordBatch((owner, consumer, stale), tuple(relations)),
            task_texts=texts)
        dep = next(d for d in deps if d.name == "dependency:DT-1")
        self.assertEqual(dep.state, "BLOCKED")
        self.assertIsNone(dep.release)
        self.assertEqual(dep.releases, ("release:r1", "release:r2"))

    def test_consuming_owner_does_not_make_nonconsuming_stale_copy_authoritative(self):
        from otto.ids import RecordRef, SourceLocation
        from otto.core.records import Record
        from otto.records import RecordBatch

        (owner, consumer, dependency), texts = self._task_pack_fixture(
            ("owner", "consumer", "dep"))
        stale_copy = Record(RecordRef("project", "stale-copy"),
                            SourceLocation("projects/stale-copy/plan.md", 1))
        detached = Record(dependency.ref, SourceLocation("deps/dt-1.md", 1),
                          status="open", fields={"Pin": "pin-owner"})
        consumer_text = texts["projects/consumer-proj/tasks.md"]
        texts["projects/stale-copy/tasks.md"] = "\n".join(
            line for line in consumer_text.splitlines() if "HB-9 build" not in line)
        texts["projects/consumer-proj/tasks.md"] = "\n".join(
            line for line in consumer_text.splitlines() if "DT-1 local copy" not in line)
        records = (owner, stale_copy, consumer, detached)
        for order in (records, tuple(reversed(records))):
            deps = health.dependencies_from_canonical(RecordBatch(order, ()),
                                                       task_texts=texts)
            dep = next(d for d in deps if d.name == "dependency:DT-1")
            self.assertIsNone(dep.state)
            self.assertIsNone(dep.release)
            self.assertIn("projects/owner-proj/tasks.md", " ".join(dep.evidence))
            self.assertIn("projects/stale-copy/tasks.md", " ".join(dep.evidence))
            report = board_health([], health_settings({
                "expected_dependency_states": {"dependency:DT-1": "open"}}),
                now=NOW, expected_run="run-1", canonical_dependencies=deps)
            self.assertEqual(len(signals(report, "moved-dependency")), 1)
            self.assertEqual(signals(report, "moved-dependency")[0]["coverage"], "unknown")

    def test_relationship_only_dependency_joins_current_typed_task_facts(self):
        from otto.ids import RecordRef, SourceLocation
        from otto.core.records import Record, RelationshipRow
        from otto.records import RecordBatch

        (owner, consumer, dependency), texts = self._task_pack_fixture(
            ("owner", "consumer", "dep"))
        # No task row consumes DT-1, and the relationship source has no
        # task table. Neither condition may exclude the typed edge target.
        texts = {"projects/owner-proj/tasks.md": "\n".join(
            line for line in texts["projects/owner-proj/tasks.md"].splitlines()
            if "DT-2 build" not in line)}
        detached = Record(dependency.ref, SourceLocation("deps/dt-1.md", 1),
                          status="open", fields={"Pin": "pin-owner"})
        colliding = Record(RecordRef("project", "DT-1"),
                           SourceLocation("projects/unrelated/plan.md", 1), status="open")
        lane = RecordRef("lane", "owner-lane")
        release = RecordRef("release", "r2")
        edges = (
            RelationshipRow(consumer.ref, "depends-on", detached.ref, "consumer",
                            "projects/consumer-proj/plan.md", 7),
            RelationshipRow(release, "has-lane", lane, "delivery", "release.md", 3),
            RelationshipRow(lane, "includes-project", owner.ref, "included", "lane.md", 4),
        )
        records = (owner, consumer, detached, colliding)
        for order, rows in ((records, edges), (tuple(reversed(records)), tuple(reversed(edges)))):
            deps = health.dependencies_from_canonical(RecordBatch(order, rows), task_texts=texts)
            by_name = {d.name: d for d in deps}
            dep = by_name["dependency:DT-1"]
            self.assertEqual(dep.state, "BLOCKED")
            self.assertEqual(dep.release, "release:r2")
            self.assertEqual(dep.pin, "pin-owner")
            self.assertIn("project:consumer-proj", dep.consumers)
            self.assertIn("projects/consumer-proj/plan.md:7", dep.evidence)
            self.assertIn("projects/owner-proj/tasks.md:5", dep.evidence)
            self.assertEqual(by_name["project:DT-1"].state, "open")
            report = board_health([], health_settings({
                "expected_dependency_states": {"dependency:DT-1": "open"},
                "expected_dependency_releases": {"dependency:DT-1": "release:r1"}}),
                now=NOW, expected_run="run-1", canonical_dependencies=deps)
            findings = signals(report, "moved-dependency")
            self.assertEqual(len(findings), 2)
            self.assertTrue(all(f["coverage"] == "complete" for f in findings))


    def test_typed_relationship_does_not_borrow_other_typed_task_table(self):
        from otto.ids import RecordRef, SourceLocation
        from otto.core.records import Record, RelationshipRow
        from otto.records import RecordBatch

        dependency = Record(RecordRef("dependency", "DT-1"),
                            SourceLocation("deps/dt-1.md", 1), status="BLOCKED")
        other = Record(RecordRef("task", "DT-1"),
                       SourceLocation("tasks/other/dt-1.md", 1), status="open")
        consumer = Record(RecordRef("project", "consumer"),
                          SourceLocation("projects/consumer/plan.md", 1))
        records = (dependency, other, consumer)
        edges = tuple(RelationshipRow(consumer.ref, "depends-on", target.ref,
                                     "consumer", "consumer.md", n)
                      for n, target in enumerate((dependency, other), 1))
        header = ("| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n"
                  "|---|---|---|---|---|---|\n")
        texts = {"tasks/other/tasks.md": header + "| DT-1 work | N | — | s | p | [ ] |\n"}
        for order in (records, tuple(reversed(records))):
            deps = health.dependencies_from_canonical(RecordBatch(order, edges), task_texts=texts)
            by_name = {d.name: d for d in deps}
            self.assertIsNone(by_name["dependency:DT-1"].state)
            self.assertEqual(by_name["task:DT-1"].state, "open")
            report = board_health([], health_settings({"expected_dependency_states":
                {"dependency:DT-1": "open", "task:DT-1": "open"}}),
                now=NOW, expected_run="run-1", canonical_dependencies=deps)
            findings = signals(report, "moved-dependency")
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0]["subject"], "dependency:DT-1")
            self.assertEqual(findings[0]["coverage"], "unknown")
        # Direct, disjoint typed ownership permits both exact states.
        texts["deps/tasks.md"] = header + "| DT-1 work | N | — | s | p | [BLOCKED] |\n"
        by_name = {d.name: d for d in health.dependencies_from_canonical(
            RecordBatch(records, edges), task_texts=texts)}
        self.assertEqual(by_name["dependency:DT-1"].state, "BLOCKED")
        self.assertEqual(by_name["task:DT-1"].state, "open")

    def test_unreadable_canonical_task_source_never_defaults_to_stale_state(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from otto.ids import RecordRef, SourceLocation
        from otto.core.records import Record, RelationshipRow
        from otto.records import RecordBatch

        owner = Record(RecordRef("project", "owner"),
                       SourceLocation("projects/owner/plan.md", 1))
        consumer = Record(RecordRef("project", "consumer"),
                          SourceLocation("projects/consumer/plan.md", 1))
        for source in ("projects/owner/dt-1.md", "deps/dt-1.md"):
            dependency = Record(RecordRef("dependency", "DT-1"),
                                SourceLocation(source, 1), status="open", fields={"Pin": "p1"})
            edge = RelationshipRow(consumer.ref, "depends-on", dependency.ref,
                                   "consumer", "consumer.md", 7)
            batch = RecordBatch((owner, dependency, consumer), (edge,))
            settings = health_settings({"expected_dependency_states": {"dependency:DT-1": "open"},
                                        "expected_dependency_pins": {"dependency:DT-1": "p1"}})
            with self.subTest(source=source), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                table = root / "projects/owner/tasks.md"
                table.parent.mkdir(parents=True)
                body = ("| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n"
                        "|---|---|---|---|---|---|\n"
                        "| DT-1 work | N | — | s | p | [BLOCKED] |\n")
                table.write_text(body, encoding="utf-8")
                with patch("otto.config.load_workspace", return_value=SimpleNamespace(root=root)), \
                        patch("otto.records.load_records", return_value=batch):
                    def report():
                        return board_health([], settings, now=NOW, expected_run="run-1",
                                            canonical_dependencies=health.canonical_dependencies(root))
                    original_read = Path.read_text
                    def fail_read(path, *args, **kwargs):
                        if path == table:
                            raise PermissionError("fixture unavailable")
                        return original_read(path, *args, **kwargs)
                    with patch.object(Path, "read_text", fail_read):
                        failed = report()
                    table.write_bytes(b"\xff\xfe")
                    for result in (failed, report()):
                        findings = signals(result, "moved-dependency")
                        self.assertEqual(len(findings), 1)
                        self.assertEqual(findings[0]["coverage"], "unknown")
                        self.assertIn("unreadable canonical task source: projects/owner/tasks.md",
                                      findings[0]["evidence"])
                    table.write_text(body, encoding="utf-8")
                    current = signals(report(), "moved-dependency")
                    self.assertEqual(len(current), 1)
                    self.assertEqual(current[0]["coverage"], "complete")
                    self.assertIn("BLOCKED", current[0]["observed"])
                    # A genuinely absent table differs from an unreadable one.
                    table.unlink()
                    self.assertEqual(signals(report(), "moved-dependency"), [])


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

    def test_named_silent_recipient_is_not_replaced_by_role_only_binding(self):
        settings = health_settings({"members": [{"role": "lead"}]})
        exact = obs(msg("ask-exact", to="lead", to_session="lead-9", kind="REQUEST"),
                    1, NOW - timedelta(hours=2))
        generic = obs(msg("ask-role", frm_session=None, to="lead",
                          to_session=None, kind="REQUEST"),
                      2, NOW - timedelta(hours=1))
        report = board_health([exact, generic], settings, now=NOW,
                              expected_run="run-1", logical_board="board-1")
        roster = {entry["subject"]: entry for entry in report["roster"]}
        self.assertEqual(roster["lead"]["waiting_on"], ["ask-role"])
        entry = roster["lead/lead-9"]
        self.assertEqual(entry["waiting_on"], ["ask-exact"])
        self.assertEqual(entry["runs"], ["run-1"])
        self.assertEqual(entry["boards"], ["board-1"])
        self.assertFalse(entry["declared"])
        self.assertIsNone(entry["last_post_at"])

    def test_retired_binding_gets_no_quiet_and_custody_is_preserved(self):
        members = [{"role": "worker", "session": "work-1", "host": "omp-relay",
                    "custody": "retired", "slots": [600],
                    "scheduler_coverage": "supported"}]
        report = board_health([], health_settings({"members": members}),
                              now=NOW, expected_run="run-1")
        self.assertEqual(signals(report, "quiet"), [])
        entry = report["roster"][0]
        self.assertEqual(entry["custody"], "retired")
        self.assertIsNone(entry["next_expected_tick"])


class ContinuationOrderTests(unittest.TestCase):
    def witnesses(self):
        ask = msg("ask-1", kind="REQUEST", body="please decide\n")
        answer = msg("decision-1", frm="lead", frm_session="lead-1", to="worker",
                     to_session="work-1", kind="DECISION", reply_to="ask-1")
        progress = msg("later-status", body="done waiting\n")
        return ask, answer, progress

    def assert_chain(self, observations):
        # Shuffled input must preserve an already verified segment order.
        for order in (observations, list(reversed(observations))):
            report = board_health(order, health_settings(), now=NOW, expected_run="run-1")
            self.assertEqual(signals(report, "unanswered-ask"), [])
            roster = {e["subject"]: e for e in report["roster"]}
            self.assertEqual(roster["lead/lead-1"]["waiting_on"], [])
            self.assertEqual(roster["worker/work-1"]["segments"], [200, 190])
            self.assertEqual(roster["worker/work-1"]["last_comment_id"], 12)
            replays = [d for d in report["diagnostics"] if d["classification"] == "logical-replay"]
            self.assertEqual(len(replays), 1)
            self.assertEqual(replays[0]["segment_issue"], 190)
            self.assertEqual(replays[0]["segment_position"], 1)
            self.assertEqual(replays[0]["comment_id"], 11)
            self.assertIn("issue 200 comment 100", replays[0]["reason"])
            self.assertEqual(report["signal_coverage"]["load"]["timed_observations"]
                             + report["signal_coverage"]["load"]["untimed_observations"], 4)

    def test_fixture_explicit_and_declared_continuation_order(self):
        ask, answer, progress = self.witnesses()
        data = [{"message": format_message(m), "segment_issue": issue,
                 "comment_id": cid, "observed_at": NOW.isoformat()}
                for m, issue, cid in ((ask, 200, 100), (answer, 190, 10),
                                      (ask, 190, 11), (progress, 190, 12))]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "board.json")
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assert_chain(load_fixture(path))
            explicit = [{**item, "segment_position": 0 if item["segment_issue"] == 200 else 1}
                        for item in data]
            path.write_text(json.dumps(list(reversed(explicit))), encoding="utf-8")
            self.assert_chain(load_fixture(path))
            explicit[1]["segment_position"] = 0
            path.write_text(json.dumps(explicit), encoding="utf-8")
            with self.assertRaisesRegex(HealthError, "inconsistent board continuation"):
                load_fixture(path)

    def test_verified_reader_continuation_resolves_ask_and_replay(self):
        ask, answer, progress = self.witnesses()
        def comment(cid, message):
            return {"id": cid, "body": format_message(message), "user": {"login": "sender"}}

        class Reader:
            # Only transport is fake. HB-2a verifies both links, then reads
            # the real continuation stream in root-to-successor order.
            stats = {}
            def get_issue(self, repository, issue):
                if issue == 200:
                    return {"comments": 1, "body": (
                        "otto-board-continuation: successor=example/repo#190 board=b run=run-1")}
                if issue == 190:
                    return {"comments": 3, "body": (
                        "otto-board-continuation: predecessor=example/repo#200 board=b run=run-1")}
                raise AssertionError(issue)

            def get_comments_page(self, repository, issue, page):
                self_case.assertEqual(page, 1)
                return ([comment(100, ask)] if issue == 200 else
                        [comment(10, answer), comment(11, ask), comment(12, progress)])

        self_case = self
        observations, _ = collect_from_board(Reader(), repository="example/repo",
            root_issue=200, run="run-1", logical_board="b")
        self.assertEqual([(o.segment_issue, o.segment_position) for o in observations],
                         [(200, 0), (190, 1), (190, 1), (190, 1)])
        self.assert_chain(observations)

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

    def test_supported_settings_path_coexists_with_valid_workspace(self):
        # The health settings file is not a declaration table. Prove a
        # normal workspace validates with the settings file present and
        # the actual health CLI consumes the configured threshold.
        from otto.config import load_workspace
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "otto.toml").write_text(
                "version = 1\n\n[workspace]\nname = \"fixture\"\n"
                "skill_namespace = \"fixture-\"\n", encoding="utf-8")
            settings_path = root / "health.json"
            settings_path.write_text(json.dumps({"unanswered_ask_after_hours": 1}),
                                     encoding="utf-8")
            self.assertEqual(load_workspace(root).name, "fixture")
            fixture = root / "board.json"
            fixture.write_text(json.dumps([{
                "message": format_message(msg("ask", kind="REQUEST")),
                "observed_at": "2026-12-10T10:00:00Z"}]), encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                exit_code = main(["--root", str(root), "board", "health",
                                  "--fixture", str(fixture), "--settings",
                                  str(settings_path), "--run", "run-1",
                                  "--now", NOW.isoformat(), "--json"])
            self.assertEqual(exit_code, 1)
            finding = signals(json.loads(out.getvalue()), "unanswered-ask")[0]
            self.assertEqual(finding["config_source"], "--settings file")
            self.assertIn("unanswered_ask_after_hours=1", finding["threshold"])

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

    def test_cli_mixed_run_ticks_require_explicit_scope(self):
        from contextlib import redirect_stderr
        at = lambda mm: NOW.replace(hour=10, minute=mm)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings_path = root / "health.json"
            settings_path.write_text(json.dumps({
                "members": [{"role": "worker", "session": "work-1", "slots": [600, 630],
                             "scheduler_coverage": "supported", "slot_lateness_minutes": 10,
                             "schedule_applicable_from": at(0).isoformat()}],
                "quiet_window_hours": 2, "quiet_missed_slots": 1}), encoding="utf-8")
            # STATUS with an explicit validated tick start is an admitted
            # receipt, unlike ordinary STATUS. No type extension is needed.
            items = [{"message": self.envelope(msg("tick", run=run, body=(
                f"scheduled_for: {at(minute).isoformat()}\n"
                f"tick_started_at: {at(minute + 5).isoformat()}\n"))),
                "observed_at": at(minute + 5).isoformat(), "comment_id": cid}
                for cid, (run, minute) in enumerate((("run-A", 0), ("run-B", 30)), 1)]
            fixture = self.write_fixture(root, items)
            args = ["--root", str(root), "board", "health", "--fixture", str(fixture),
                    "--settings", str(settings_path), "--now", at(40).isoformat()]

            def invoke(*options):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    code = main(args + list(options))
                return code, out.getvalue(), err.getvalue()

            # The actual offline CLI must refuse both output modes without
            # reporting any cross-run health or roster state.
            for options in ((), ("--json",)):
                code, out, err = invoke(*options)
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertRegex(err, "multiple eligible runs.*run-A.*run-B.*--run")
            for run, minute, item in (("run-A", 5, items[0]), ("run-B", 35, items[1])):
                self.write_fixture(root, items)
                code, out, err = invoke("--run", run, "--json")
                self.assertEqual(code, 1)
                self.assertEqual(err, "")
                report = json.loads(out)
                self.assertEqual(report["scope"], f"run {run}")
                self.assertEqual(report["signal_coverage"]["quiet"]["state"], "measured-unhealthy")
                self.assertIn("missed 1 of 2", signals(report, "quiet")[0]["observed"])
                self.assertEqual(report["roster"][0]["runs"], [run])
                self.assertEqual(report["roster"][0]["last_tick_at"], at(minute).isoformat())
                self.assertEqual(len(report["diagnostics"]), 1)
                # The single-run file works unchanged without --run.
                self.write_fixture(root, [item])
                code, out, err = invoke("--json")
                self.assertEqual(code, 1)
                self.assertEqual(err, "")
                self.assertEqual(json.loads(out)["scope"], f"run {run}")
                self.assertEqual(json.loads(out)["roster"][0]["last_tick_at"], at(minute).isoformat())
            self.write_fixture(root, [])
            code, out, err = invoke("--json")
            self.assertEqual(code, 1)
            self.assertEqual(out, "")
            self.assertRegex(err, "no eligible observations.*--run")
            code, out, err = invoke("--run", "run-A", "--json")
            self.assertEqual(code, 1)
            self.assertIn("missed 2 of 2", signals(json.loads(out), "quiet")[0]["observed"])

    def test_cli_invalid_explicit_run_cannot_create_a_healthy_silent_board(self):
        from contextlib import redirect_stderr
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            items = [{"message": self.envelope(msg(f"post-{i}", run=run)),
                      "observed_at": NOW.isoformat(), "comment_id": i}
                     for i, run in enumerate(("run-A", "run-B"), 1)]
            fixture = self.write_fixture(root, items)
            args = ["--root", str(root), "board", "health", "--fixture", str(fixture),
                    "--now", NOW.isoformat()]

            def invoke(run, mode):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    code = main(args + ["--run", run, *mode])
                return code, out.getvalue(), err.getvalue()

            # An empty shell expansion is not an omitted --run, and an
            # invalid identity cannot turn excluded traffic into silence.
            for observations in (items, []):
                self.write_fixture(root, observations)
                for mode in ([], ["--json"]):
                    for invalid in ("", "   ", "\t", " run-A", "run-A ",
                                    "run\nA", "run\tA", "run\x07A"):
                        with self.subTest(mode=mode, run=invalid, posts=len(observations)):
                            code, out, err = invoke(invalid, mode)
                            self.assertEqual(code, 1)
                            self.assertEqual(out, "")
                            self.assertIn("invalid board header field 'run'", err)
                    # A valid, explicitly scoped silent board still passes.
                    # Interior spaces are permitted by the shared contract.
                    for valid in ("run-C", "silent run"):
                        with self.subTest(mode=mode, run=valid, posts=len(observations)):
                            code, out, err = invoke(valid, mode)
                            self.assertEqual(code, 0)
                            self.assertEqual(err, "")
                            if mode:
                                report = json.loads(out)
                                self.assertEqual(report["scope"], f"run {valid}")
                                self.assertEqual(report["findings"], [])
                                self.assertEqual(report["roster"], [])
                                self.assertEqual(report["signal_coverage"]["load"]["state"],
                                                 "measured-healthy")
                                self.assertEqual(len(report["diagnostics"]), len(observations))
                            else:
                                self.assertIn(f"run {valid}", out)
                                self.assertIn("load=measured-healthy", out)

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
    def test_native_header_bytes_conflict_through_real_reader(self):
        from otto.packs.boards.boards import _payload_digest
        close = format_message(msg("m", kind="MERGED",
            body="task: HB-9\nhead: abc123\nevidence: proof-1\n"), extra_types=EXTRA)
        review = format_message(msg("r", frm="manager", frm_session="mgr-1",
            to="worker", to_session="work-1", kind="REVIEW",
            body="task: HB-9\nhead: abc123\nverdict: ACCEPT\nreceipt: rcpt-1\n"), extra_types=EXTRA)
        header, body = review.split("\n\n", 1)
        altered = "\n".join(reversed(header.splitlines())) + "\n\n" + body
        with tempfile.TemporaryDirectory() as tmp:
            reader = ConditionalBoardReader(FakeTransport([
                {"id": i + 11, "body": value, "user": {"login": "sender"},
                 "html_url": f"https://example.test/c/{i + 11}"}
                for i, value in enumerate((close, review, altered))]),
                scope="scope-digest", cache_dir=Path(tmp))
            observations, _ = collect_from_board(reader, repository="example/repo",
                root_issue=1, run="run-1", extra_types=EXTRA)
        self.assertEqual(observations[1].message, observations[2].message)
        self.assertEqual([o.payload_digest for o in observations],
                         [_payload_digest(value) for value in (close, review, altered)])
        report = board_health(observations, health_settings({"reviewer_roles": ["manager"]}),
                              now=NOW, expected_run="run-1")
        self.assertEqual(len(signals(report, "merge-without-review")), 1)
        self.assertEqual({d["classification"] for d in report["diagnostics"]},
                         {"logical-conflict"})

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
