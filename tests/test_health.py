"""HB-4: board roster and health signals with workspace-settings thresholds."""
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import tempfile
import unittest

from otto.packs.boards.boards import BoardMessage, ConditionalBoardReader, FetchResult, format_message
from otto.cli import main
from otto.packs.boards.health import DEFAULT_SETTINGS, CanonicalDependency, HealthError, ObservedMessage, board_health, collect_from_board, health_settings, load_fixture, load_settings

NOW = "2026-12-10T12:00:00+00:00"
EXTRA_TYPES = {"MERGED": "Accepted task integrated.", "REVIEW": "Review round.",
               "TICK": "Scheduled tick started."}


def msg(mid, *, frm="worker", frm_session="w-1", to="manager", to_session="m-1",
        mtype="STATUS", reply_to=None, body="ok\n", run="run-1"):
    return BoardMessage(run, mid, frm, to, mtype, reply_to, body,
                        from_session=frm_session, to_session=to_session)


def obs(message, comment_id, at, segment=132):
    return ObservedMessage(message=message, comment_id=comment_id,
                           segment_issue=segment, author="poster",
                           observed_at=None, url=f"https://example.test/c/{comment_id}",
                           body=message.body) if at is None else ObservedMessage(
        message=message, comment_id=comment_id, segment_issue=segment,
        author="poster", observed_at=_t(at.replace(" ", "T") + "+00:00") if "T" not in at else _t(at),
        url=f"https://example.test/c/{comment_id}", body=message.body)


def _t(value):
    from datetime import datetime, timezone
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def fixture_observations():
    """One board exercising every signal at NOW=2026-12-10T12:00Z."""
    items = []
    cid = 0

    def add(message, at):
        nonlocal cid
        cid += 1
        items.append(obs(message, cid, at))

    # Worker serves its daily 10:00 slot on Dec 9 and Dec 10 (late tick 10:05).
    # Only explicit TICK evidence serves a slot; ordinary STATUS would not.
    add(msg("w-dec9", mtype="TICK", body="tick\n"), "2026-12-09 10:05")
    add(msg("w-dec10", mtype="TICK", body="tick\n"), "2026-12-10 10:05")
    add(msg("lead-dec9", frm="lead", frm_session="lead-1", to="manager",
            mtype="TICK", body="binding-generation: 3\n"), "2026-12-09 10:06")
    add(msg("lead-dec10", frm="lead", frm_session="lead-1", to="manager",
            mtype="TICK", body="binding-generation: 3\n"), "2026-12-10 10:06")
    # Unanswered ask to the lead (36h old); a bystander's reply does not answer it.
    add(msg("ask-lead", frm="manager", frm_session="m-1", to="lead",
            to_session="lead-1", mtype="REQUEST", body="decide please\n"),
        "2026-12-09 00:00")
    add(msg("not-an-answer", frm="worker", to="lead", to_session="lead-1",
            mtype="STATUS", reply_to="ask-lead"), "2026-12-09 01:00")
    # Negative witness: the addressed Lead's STATUS/progress reply_to does
    # NOT answer the ask, and the asker's incidental STATUS supersession
    # text does not supersede it either.
    add(msg("lead-progress", frm="lead", frm_session="lead-1", to="manager",
            mtype="STATUS", reply_to="ask-lead",
            body="still investigating\n"), "2026-12-09 05:00")
    add(msg("asker-status-supersede", frm="manager", frm_session="m-1",
            to="lead", to_session="lead-1", mtype="STATUS",
            body="supersedes: ask-lead\nnever mind\n"), "2026-12-09 06:00")
    # Answered ask: the addressed worker answers with a DONE reply_to.
    add(msg("ask-worker", frm="manager", frm_session="m-1", to="worker",
            to_session="w-1", mtype="REQUEST"), "2026-12-09 02:00")
    add(msg("ans-worker", to="manager", mtype="DONE", reply_to="ask-worker"),
        "2026-12-09 03:00")
    # Superseded ask: the original asker supersedes it by exact body line
    # in a declared supersession type.
    add(msg("ask-old", frm="manager", frm_session="m-1", to="worker",
            to_session="w-1", mtype="REQUEST"), "2026-12-08 00:00")
    add(msg("ask-new", frm="manager", frm_session="m-1", to="worker",
            to_session="w-1", mtype="REQUEST", body="supersedes: ask-old\nnew wording\n"),
        "2026-12-08 01:00")
    add(msg("ans-new", to="manager", mtype="DONE", reply_to="ask-new"),
        "2026-12-08 02:00")
    # Merge without an accepting review and missing the evidence close field.
    add(msg("merge-bad", mtype="MERGED", to="manager",
            body="task: HB-9\nhead: deadbeef\n"), "2026-12-10 09:00")
    # Prose mentioning ACCEPT is not an accepting review.
    add(msg("prose-review", frm="manager", frm_session="m-1", mtype="REVIEW",
            to="worker", body="looks like we ACCEPT this overall\n"),
        "2026-12-10 09:30")
    # Valid PRE-MERGE independent acceptance, then the merge it accepts.
    add(msg("review-good", frm="manager", frm_session="m-1", mtype="REVIEW",
            to="worker", body="task: HB-4\nhead: abc123\nverdict: ACCEPT\n"
            "receipt: review-receipt-1\n"),
        "2026-12-10 10:00")
    add(msg("merge-good", mtype="MERGED", to="manager",
            body="task: HB-4\nhead: abc123\nevidence: tests pass\n"),
        "2026-12-10 10:30")
    # Moved dependency pin.
    add(msg("dep-note", body="dependency-pin: DT-3b=xyz999\n"), "2026-12-10 08:00")
    return items


MEMBERS = [
    {"role": "lead", "session": "lead-1", "host": "omp", "binding_generation": 3,
     "slots": [600], "scheduler_coverage": "supported", "slot_lateness_minutes": 10,
     "schedule_applicable_from": "2026-12-08T00:00:00Z"},
    {"role": "worker", "session": "w-1", "host": "omp", "slots": [600],
     "scheduler_coverage": "supported", "slot_lateness_minutes": 10,
     "schedule_applicable_from": "2026-12-08T00:00:00Z"},
    {"role": "quiet-role", "session": "q-1", "slots": [600],
     "scheduler_coverage": "supported", "slot_lateness_minutes": 10,
     "schedule_applicable_from": "2026-12-08T00:00:00Z"},
]


def settings(**overrides):
    base = {"members": MEMBERS, "reviewer_roles": ["manager"],
            "expected_dependency_pins": {"DT-3b": "abc123"},
            "dependency_consumers": {"DT-3b": "boards lane"}}
    base.update(overrides)
    return health_settings(base, source_label="test settings")


def signals(report, name):
    return [f for f in report["findings"] if f["signal"] == name]


class SignalTests(unittest.TestCase):
    def test_every_signal_raised_on_fixture_board(self):
        # Moved dependency comes from canonical state, not the board's
        # dependency-pin text (the dep-note post alone would prove nothing).
        canonical = [CanonicalDependency(
            name="DT-3b", pin="xyz999", consumers=("boards lane",),
            evidence=("canonical DT-3b record",))]
        report = board_health(fixture_observations(), settings(), now=NOW,
                              canonical_dependencies=canonical)
        self.assertEqual({name: report["signals"][name] for name in
                          ("quiet", "unanswered-ask", "merge-without-review",
                           "closed-line", "moved-dependency")},
                         {"quiet": 1, "unanswered-ask": 1,
                          "merge-without-review": 1, "closed-line": 1,
                          "moved-dependency": 1})
        quiet = signals(report, "quiet")[0]
        self.assertEqual(quiet["subject"], "quiet-role/q-1")
        self.assertIn("missed 2", quiet["observed"])
        ask = signals(report, "unanswered-ask")[0]
        self.assertEqual(ask["subject"], "ask-lead")
        self.assertEqual(ask["responsible_role"], "lead")
        bad_merge = signals(report, "merge-without-review")[0]
        self.assertEqual(bad_merge["subject"], "merge-bad")
        closed = signals(report, "closed-line")[0]
        self.assertIn("evidence", closed["observed"])
        moved = signals(report, "moved-dependency")[0]
        self.assertEqual(moved["subject"], "DT-3b")
        self.assertIn("xyz999", moved["observed"])
        self.assertIn("boards lane", moved["scope"])
        self.assertIn("boards lane", moved["next_action"])

    def test_answered_and_superseded_asks_are_not_finding(self):
        report = board_health(fixture_observations(), settings(), now=NOW)
        subjects = {f["subject"] for f in signals(report, "unanswered-ask")}
        self.assertNotIn("ask-worker", subjects)
        self.assertNotIn("ask-old", subjects)

    def test_accepting_review_and_complete_close_pass(self):
        report = board_health(fixture_observations(), settings(), now=NOW)
        merge_subjects = {f["subject"] for f in signals(report, "merge-without-review")}
        closed_subjects = {f["subject"] for f in signals(report, "closed-line")}
        self.assertNotIn("merge-good", merge_subjects)
        self.assertNotIn("merge-good", closed_subjects)

    def test_load_signal_and_its_thresholds(self):
        report = board_health(fixture_observations(),
                              settings(load_max_per_actor=2, load_max_total=1000),
                              now=NOW)
        load = signals(report, "load")
        self.assertTrue(load)
        self.assertIn("load_max_per_actor=2", load[0]["threshold"])
        self.assertEqual(load[0]["config_source"], "test settings")
        self.assertEqual(report["signal_coverage"]["load"]["state"],
                         "measured-unhealthy")
        relaxed = board_health(fixture_observations(),
                               settings(load_max_per_actor=1000,
                                        load_max_total=1000), now=NOW)
        self.assertEqual(signals(relaxed, "load"), [])
        self.assertEqual(relaxed["signal_coverage"]["load"]["state"],
                         "measured-healthy")

    def test_thresholds_come_from_settings(self):
        # Raising quiet_missed_slots above the two missed slots clears quiet.
        report = board_health(fixture_observations(),
                              settings(quiet_missed_slots=3), now=NOW)
        self.assertEqual(signals(report, "quiet"), [])
        self.assertEqual(report["settings"]["quiet_missed_slots"],
                         {"value": 3, "source": "test settings"})
        # A longer unanswered-ask window clears the 36h-old ask.
        report = board_health(fixture_observations(),
                              settings(unanswered_ask_after_hours=100), now=NOW)
        self.assertEqual(signals(report, "unanswered-ask"), [])
        # Declaring different required close fields changes closed-line findings.
        report = board_health(fixture_observations(),
                              settings(close_required_fields=["task", "head"]),
                              now=NOW)
        self.assertEqual(signals(report, "closed-line"), [])

    def test_defaults_name_every_setting_not_in_dev_declaration(self):
        self.assertEqual(set(DEFAULT_SETTINGS), {
            "quiet_missed_slots", "quiet_window_hours", "slot_lateness_minutes",
            "unanswered_ask_after_hours", "ask_types", "answer_types",
            "supersession_types", "tick_types", "load_window_hours",
            "load_max_total", "load_max_per_actor", "merge_types",
            "review_types", "reviewer_roles", "review_workflows", "task_workflows",
            "review_assignments", "close_required_fields",
            "members", "expected_dependency_pins", "expected_dependency_releases",
            "expected_dependency_states", "dependency_consumers"})
        report = board_health([], health_settings(), now=NOW, expected_run="run-1")
        for name in DEFAULT_SETTINGS:
            self.assertEqual(report["settings"][name]["source"],
                             "default (otto/health.py)")

    def test_roster_shows_declared_and_observed_actors(self):
        report = board_health(fixture_observations(), settings(), now=NOW)
        by_subject = {e["subject"]: e for e in report["roster"]}
        quiet = by_subject["quiet-role/q-1"]  # declared, no activity: still listed
        self.assertEqual(quiet["host"], "unknown")
        self.assertIsNone(quiet["last_post_at"])
        self.assertEqual(quiet["next_expected_tick"], "2026-12-11T10:10:00+00:00")
        lead = by_subject["lead/lead-1"]
        self.assertEqual(lead["host"], "omp")
        self.assertEqual(lead["binding_generation"], 3)
        self.assertEqual(lead["waiting_on"], ["ask-lead"])
        # last_tick_at comes only from explicit TICK evidence, never from
        # the member's latest ordinary post.
        self.assertEqual(lead["last_tick_at"], "2026-12-10T10:06:00+00:00")
        self.assertEqual(lead["coverage"]["target_activity"], "unknown")
        worker = by_subject["worker/w-1"]
        self.assertEqual(worker["last_post_at"], "2026-12-10T10:30:00+00:00")
        self.assertEqual(worker["last_tick_at"], "2026-12-10T10:05:00+00:00")
        self.assertFalse(any(e["declared"] is False and e["role"] == "worker"
                             for e in report["roster"]))

    def test_parsed_unknown_wake_type_remains_eligible_evidence(self):
        # HB-2a's unknown-type fallback for a parsed message means only
        # "no declared wake semantics", after its run matched; such a
        # MERGED post is still health evidence (unlike wrong-run posts).
        message = msg("merge-x", mtype="MERGED", body="task: HB-1\nhead: abc\n")
        item = ObservedMessage(
            message=message, comment_id=1, segment_issue=132,
            observed_at=_t("2026-12-10T11:00:00+00:00"), body=message.body,
            classification="filtered_unknown_type",
            reason="type 'MERGED' has no declared wake semantics")
        report = board_health([item], health_settings(), now=NOW)
        subjects = {f["subject"] for f in signals(report, "merge-without-review")}
        self.assertIn("merge-x", subjects)
        self.assertEqual(report["diagnostics"], [])

    def test_live_untimed_ticks_report_unknown_coverage_not_quiet(self):
        live = obs(msg("w-live", mtype="TICK"), 1, None)
        declared = settings(members=[{"role": "worker", "session": "w-1",
                                      "slots": [600]}])
        report = board_health([live], declared, now=NOW)
        quiet = signals(report, "quiet")
        self.assertEqual(len(quiet), 1)
        self.assertEqual(quiet[0]["coverage"], "unknown")

    def test_settings_validation_is_strict(self):
        for bad in ({"nope": 1}, {"quiet_missed_slots": 0},
                    {"load_max_total": -1}, {"ask_types": "REQUEST"},
                    {"members": [{"session": "x"}]},
                    {"members": [{"role": "r", "slots": [1440]}]},
                    {"expected_dependency_pins": {"dep": 3}}):
            with self.subTest(bad=bad):
                with self.assertRaises(HealthError):
                    health_settings(bad)


class SettingsSourceTests(unittest.TestCase):
    def test_settings_file_over_defaults_and_declaration_is_not_health(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # A boards.health table is NOT a supported workspace location:
            # ordinary workspace validation rejects it, and health settings
            # loading ignores the declaration entirely.
            (root / "otto.toml").write_text(
                "version = 1\n\n[boards.health]\nquiet_missed_slots = 7\n",
                encoding="utf-8")
            from_settings = load_settings(root)
            self.assertEqual(from_settings.get("quiet_missed_slots"),
                             DEFAULT_SETTINGS["quiet_missed_slots"])
            self.assertEqual(from_settings.source("quiet_missed_slots"),
                             "default (otto/health.py)")
            from otto.config import load_workspace
            with self.assertRaises(Exception):
                load_workspace(root, validate_registrations=False)
            override = root / "override.json"
            override.write_text(json.dumps({"quiet_missed_slots": 9}),
                                encoding="utf-8")
            merged = load_settings(root, settings_file=override)
            self.assertEqual(merged.get("quiet_missed_slots"), 9)
            self.assertEqual(merged.source("quiet_missed_slots"), "--settings file")
            self.assertEqual(merged.source("load_max_total"),
                             "default (otto/health.py)")


class Transport:
    """Minimal conditional GETs shaped like test_boards.FakeTransport."""

    def __init__(self, comments):
        self.comments = comments
        self.requests = 0

    def __call__(self, endpoint, etag):
        self.requests += 1
        if etag == '"v1"':
            return FetchResult(304, '"v1"', None)
        if endpoint.endswith("/issues/132"):
            return FetchResult(200, '"v1"', {"number": 132, "comments": 1,
                                             "body": "board"})
        if "/comments?" in endpoint:
            return FetchResult(200, '"v1"', self.comments)
        raise AssertionError(endpoint)


class LiveBoardTests(unittest.TestCase):
    def test_unchanged_board_costs_no_quota_on_second_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            transport = Transport([{"id": 5, "body": format_message(
                msg("live-1", mtype="REQUEST", to="lead", to_session="lead-1")),
                "user": {"login": "poster"},
                "html_url": "https://example.test/c/5"}])
            # First read: 200s populate the scoped cache.
            reader = ConditionalBoardReader(transport, scope="s", cache_dir=cache)
            observations, stats = collect_from_board(
                reader, repository="example/repo", root_issue=132, run="run-1")
            self.assertEqual(len(observations), 1)
            self.assertEqual(observations[0].message.message_id, "live-1")
            self.assertIsNone(observations[0].observed_at)
            self.assertGreater(stats["cache_misses"], 0)
            first_requests = transport.requests
            # Same reader again: memoized, no new transport request at all.
            again, _ = collect_from_board(
                reader, repository="example/repo", root_issue=132, run="run-1")
            self.assertEqual(transport.requests, first_requests)
            self.assertEqual([o.comment_id for o in again], [5])
            # Fresh reader over the same cache: conditional requests get 304,
            # so the read is served from cache with no quota-costing 200.
            fresh = ConditionalBoardReader(transport, scope="s", cache_dir=cache)
            cached, fresh_stats = collect_from_board(
                fresh, repository="example/repo", root_issue=132, run="run-1")
            self.assertEqual([o.comment_id for o in cached], [5])
            self.assertEqual(fresh_stats["cache_misses"], 0)
            self.assertGreater(fresh_stats["cache_hits"], 0)

    def test_wrong_run_messages_are_diagnostics_only_never_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"

            def comment(cid, message):
                return {"id": cid, "body": format_message(message),
                        "user": {"login": "poster"},
                        "html_url": f"https://example.test/c/{cid}"}

            comments = [
                comment(5, msg("ask-1", frm="manager", frm_session="m-1",
                               to="lead", to_session="lead-1",
                               mtype="REQUEST")),
                # Wrong-run DECISION replying to ask-1: must not discharge it.
                comment(6, msg("wrong-answer", frm="lead", frm_session="lead-1",
                               to="manager", to_session="m-1", mtype="DECISION",
                               reply_to="ask-1", run="run-2")),
                # Same-run message to another participant stays eligible.
                comment(7, msg("peer-note", frm="stranger", frm_session="s-9",
                               to="lead", to_session="lead-1")),
                comment(8, msg("ghost-note", frm="ghost2", frm_session="g-2",
                               to="lead", to_session="lead-1", run="run-2")),
            ]
            reader = ConditionalBoardReader(Transport(comments), scope="s",
                                            cache_dir=cache)
            observations, _ = collect_from_board(
                reader, repository="example/repo", root_issue=132, run="run-1")
            by_id = {o.message.message_id: o for o in observations if o.message}
            self.assertEqual(by_id["wrong-answer"].classification,
                             "filtered_wrong_run")
            self.assertIn("run-2", by_id["wrong-answer"].reason)
            report = board_health(observations, health_settings(), now=NOW,
                                  expected_run="run-1")
            ask_subjects = {f["subject"] for f in signals(report, "unanswered-ask")}
            self.assertIn("ask-1", ask_subjects)
            roster_subjects = {e["subject"] for e in report["roster"]}
            self.assertNotIn("ghost2/g-2", roster_subjects)
            self.assertIn("stranger/s-9", roster_subjects)
            diagnostic_ids = {d["message_id"] for d in report["diagnostics"]}
            self.assertEqual(diagnostic_ids, {"wrong-answer", "ghost-note"})
            # Untimed live load is unevaluable, never healthy.
            self.assertEqual(report["signal_coverage"]["load"]["state"],
                             "unevaluable")
            self.assertEqual(signals(report, "load")[0]["coverage"],
                             "unevaluable")


class FixtureAndCliTests(unittest.TestCase):
    def test_a_root_that_is_not_a_directory_is_refused_by_name(self):
        # RM#22/8296591248: a ``--root`` naming no directory would otherwise read as a
        # workspace declaring no board types, silently dropping the declared types its
        # posts carry. The read refuses and names the directory instead.
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "dev" / "dev"
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = main(["--root", str(missing), "board", "health", "--json"])
            self.assertEqual(code, 1)
            self.assertEqual(out.getvalue(), "")
            self.assertEqual(err.getvalue().strip(),
                             f"workspace root is not an existing directory: {missing}")

    def write_fixture(self, root, observations):
        path = root / "board.json"
        path.write_text(json.dumps([{
            "message": format_message(o.message, extra_types=EXTRA_TYPES),
            "comment_id": o.comment_id, "segment_issue": o.segment_issue,
            "observed_at": o.observed_at.isoformat()} for o in observations]),
            encoding="utf-8")
        return path

    def test_load_fixture_round_trip_and_strictness(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = self.write_fixture(root, fixture_observations())
            loaded = load_fixture(path, extra_types=EXTRA_TYPES)
            self.assertEqual(len(loaded), 18)
            report = board_health(loaded, settings(), now=NOW)
            self.assertEqual(report["signals"]["unanswered-ask"], 1)
            bad = root / "bad.json"
            bad.write_text(json.dumps([{"message": "not a board post"}]),
                           encoding="utf-8")
            with self.assertRaises(HealthError):
                load_fixture(bad, extra_types=EXTRA_TYPES)

    def test_cli_fixture_json_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "otto.toml").write_text(
                'version = 1\n\n[boards.types]\nMERGED = "merged"\n'
                'REVIEW = "review"\nTICK = "scheduled tick"\n', encoding="utf-8")
            fixture = self.write_fixture(root, fixture_observations())
            settings_file = root / "health.json"
            settings_file.write_text(json.dumps({
                "members": MEMBERS, "reviewer_roles": ["manager"],
                "expected_dependency_pins": {"DT-3b": "abc123"},
                "dependency_consumers": {"DT-3b": "boards lane"}}),
                encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                status = main(["--root", str(root), "board", "health",
                               "--fixture", str(fixture),
                               "--settings", str(settings_file),
                               "--now", NOW, "--json"])
            report = json.loads(out.getvalue())
            self.assertEqual(status, 1)
            self.assertEqual(report["signals"]["quiet"], 1)
            self.assertEqual(report["settings"]["quiet_missed_slots"]["source"],
                             "default (otto/health.py)")
            healthy = self.write_fixture(root, [obs(msg("only"), 1,
                                                     "2026-12-10 11:00")])
            out = io.StringIO()
            with redirect_stdout(out):
                status = main(["--root", str(root), "board", "health",
                               "--fixture", str(healthy), "--now", NOW])
            self.assertEqual(status, 0)
            self.assertIn("0 finding(s)", out.getvalue())

    def test_cli_live_mode_requires_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            status = main(["--root", tmp, "board", "health"])
            self.assertEqual(status, 1)


if __name__ == "__main__":
    unittest.main()
