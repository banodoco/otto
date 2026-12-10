"""HB-4: board roster and six health signals over fixture boards.

Every signal is raised on a fixture board, and each threshold is shown to
come from settings (in-module defaults, otto.toml [boards.health], or a
--settings JSON file) rather than being hard-coded in the signal logic.
Live-mode collection is proved through HB-2a's ConditionalBoardReader over
a fake transport: a second collect of an unchanged board is a cache hit.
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
    HealthError, ObservedMessage, board_health, collect_from_board,
    health_settings, load_fixture, load_settings)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
EXTRA = {"MERGED": "Accepted task integrated.", "REVIEW": "Independent review."}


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
        base = {"role": "worker", "session": "work-1", "host": "omp-relay",
                "slots": [0, 30]}
        return {**base, **overrides}

    def test_missed_slots_raise_quiet(self):
        settings = health_settings({"members": [self.member()]})
        report = board_health([], settings, now=NOW)
        quiet = signals(report, "quiet")
        self.assertEqual(len(quiet), 1)
        self.assertEqual(quiet[0]["subject"], "worker/work-1")
        self.assertIn("quiet_missed_slots=2", quiet[0]["threshold"])
        self.assertEqual(quiet[0]["config_source"], "default (otto/health.py)")

    def test_ticks_serving_slots_clear_quiet(self):
        settings = health_settings({"members": [self.member()],
                                    "quiet_window_hours": 2})
        # Slots at 10:00/10:30/11:00/11:30 in window; tick ten minutes late
        # on the 11:30 slot still serves it.
        ticks = [obs(msg(f"t-{i}", to="manager", to_session="mgr-1"), i + 1,
                     NOW - timedelta(hours=2) + timedelta(minutes=30 * i + 10))
                 for i in range(4)]
        report = board_health(ticks, settings, now=NOW)
        self.assertEqual(signals(report, "quiet"), [])

    def test_threshold_comes_from_settings(self):
        settings = health_settings({"members": [self.member()],
                                    "quiet_missed_slots": 999})
        report = board_health([], settings, now=NOW)
        self.assertEqual(signals(report, "quiet"), [])

    def test_lateness_adjusts_the_deadline(self):
        # 12:00 slot, evaluated 12:05: with 10m lateness it is not yet due.
        member = self.member(slots=[720])
        relaxed = health_settings({"members": [member], "quiet_window_hours": 2,
                                   "quiet_missed_slots": 1,
                                   "slot_lateness_minutes": 10})
        self.assertEqual(signals(board_health([], relaxed, now=NOW), "quiet"), [])
        strict = health_settings({"members": [member], "quiet_window_hours": 2,
                                  "quiet_missed_slots": 1,
                                  "slot_lateness_minutes": 0})
        later = NOW + timedelta(minutes=5)
        quiet = signals(board_health([], strict, now=later), "quiet")
        self.assertEqual(len(quiet), 1)
        self.assertIn("missed 1", quiet[0]["observed"])

    def test_declared_member_without_slots_is_not_quiet(self):
        settings = health_settings({"members": [self.member(slots=[])]})
        self.assertEqual(signals(board_health([], settings, now=NOW), "quiet"), [])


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

    def test_asker_supersession_resolves(self):
        ask = self.ask(NOW - timedelta(hours=48))
        replacement = obs(msg("ask-2", kind="REQUEST", reply_to="ask-1",
                              body="supersedes: ask-1\nnew ask\n"),
                          2, NOW - timedelta(hours=47))
        report = board_health([ask, replacement], health_settings(), now=NOW)
        subjects = [f["subject"] for f in signals(report, "unanswered-ask")]
        self.assertNotIn("ask-1", subjects)
        self.assertIn("ask-2", subjects)  # the replacement itself is still open

    def test_age_threshold_comes_from_settings(self):
        ask = self.ask(NOW - timedelta(hours=10))
        default = board_health([ask], health_settings(), now=NOW)
        self.assertEqual(signals(default, "unanswered-ask"), [])
        lowered = health_settings({"unanswered_ask_after_hours": 5})
        finding = signals(board_health([ask], lowered, now=NOW),
                          "unanswered-ask")[0]
        self.assertIn("unanswered_ask_after_hours=5", finding["threshold"])
        self.assertEqual(finding["config_source"], "boards.health")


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

    def test_exact_accepting_review_clears_merge_only(self):
        merge = self.merge("task: HB-9\nhead: abc123\nevidence: proof-1\n")
        review = obs(msg("r-1", frm="manager", frm_session="mgr-1", to="worker",
                         kind="REVIEW",
                         body="task: HB-9\nhead: abc123\nverdict: ACCEPT\n"),
                     2, NOW - timedelta(hours=1))
        report = board_health([merge, review], health_settings(), now=NOW)
        self.assertEqual(signals(report, "merge-without-review"), [])
        self.assertEqual(signals(report, "closed-line"), [])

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


class MovedDependencyTests(unittest.TestCase):
    def settings(self, pin="aaa111"):
        return health_settings({
            "expected_dependency_pins": {"DT-3b": pin},
            "dependency_consumers": {"DT-3b": "HB-2b"}})

    def test_moved_pin_names_consumer_and_next_mover(self):
        post = obs(msg("d-1", body="dependency-pin: DT-3b=bbb222\n"),
                   1, NOW - timedelta(hours=1))
        findings = signals(board_health([post], self.settings(), now=NOW),
                           "moved-dependency")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["subject"], "DT-3b")
        self.assertEqual(findings[0]["scope"], "consumer HB-2b")
        self.assertEqual(findings[0]["responsible_role"], "HB-2b")

    def test_current_pin_and_updated_setting_clear_it(self):
        post = obs(msg("d-1", body="dependency-pin: DT-3b=bbb222\n"),
                   1, NOW - timedelta(hours=1))
        self.assertEqual(signals(board_health([post], self.settings("bbb222"),
                                               now=NOW), "moved-dependency"), [])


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


class SettingsTests(unittest.TestCase):
    def test_defaults_name_the_module_as_source(self):
        settings = health_settings()
        self.assertEqual(settings.get("quiet_missed_slots"), 2)
        self.assertEqual(settings.source("load_max_total"),
                         "default (otto/health.py)")

    def test_toml_boards_health_overrides_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "otto.toml").write_text(
                "[boards.health]\nquiet_missed_slots = 7\n"
                "[[boards.health.members]]\nrole = \"lead\"\n"
                "session = \"lead-1\"\nhost = \"omp-relay\"\nslots = [0, 30]\n",
                encoding="utf-8")
            settings = load_settings(Path(tmp))
            self.assertEqual(settings.get("quiet_missed_slots"), 7)
            self.assertEqual(settings.source("quiet_missed_slots"), "boards.health")
            self.assertEqual(settings.get("members")[0]["host"], "omp-relay")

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

