"""C10 — fail-loud adherence and prompt-integrity invariants.

The chunk's proof, in this file:

* ``python3 -m unittest tests.test_adherence`` is green;
* an **early refusal** and a **lock skip** each write their own record, so a
  tick can never vanish;
* a missing, duplicated or gapped ``(lane, window)`` reads ``MISSED``;
* a prompt edited by **one byte** changes ``prompt_sha256`` and fails the tick,
  and a **missing layer marker** fails it;
* a stale artifact warns without turning a served tick into a missed tick;
* an **unreadable** record reads ``UNKNOWN``.
"""

from __future__ import annotations

import io
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from otto import adherence
from otto.adherence import (
    ADHERENCE_NAME,
    SERVED,
    MISSED,
    UNKNOWN,
    Subagent,
    Tick,
    append_tick,
    build_tick,
    evaluate,
    max_concurrency,
    missing_markers,
    prompt_fingerprint,
    read_ticks,
    window_key,
    window_start,
)
from otto.runtime import brief as brief_runtime
from otto.runtime.lanes import acquire_flock, release_flock
from otto.runtime.supervisor import LaneRun, Supervisor

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
WINDOW = 3600  # a one-hour window keeps the arithmetic obvious in the tests


def _window(moment: datetime) -> str:
    return window_key(window_start(moment, width_seconds=WINDOW))


def _brief(text: str, *, model: str = "test-model") -> dict:
    """A ``render_brief`` result shape: the prompt, its digest and four layers."""
    sha, _ = prompt_fingerprint(text)
    return {"ok": True, "refused": False, "brief": text, "brief_sha256": sha,
            "model": model, "layers": {name: f"# {name}\n" for name in
                                       brief_runtime.LAYERS}}


class MarkerParityTests(unittest.TestCase):
    def test_required_markers_are_the_render_layer_keys(self):
        self.assertEqual(adherence.REQUIRED_MARKERS, tuple(brief_runtime.LAYERS))
        self.assertEqual(missing_markers(brief_runtime.LAYERS), [])


class PromptIntegrityTests(unittest.TestCase):
    def test_one_byte_changes_the_digest_and_the_byte_count(self):
        first, size = prompt_fingerprint("the prompt")
        edited, edited_size = prompt_fingerprint("the prompX")
        self.assertNotEqual(first, edited)
        self.assertEqual(size, edited_size)

    def test_a_prompt_is_required_for_an_executed_tick(self):
        tick = build_tick("alpha", "w", "ran", at="2026-01-01T00:00:00Z")
        self.assertFalse(tick.ok)
        self.assertIn("prompt_sha256_missing", tick.reasons)
        self.assertIn("model_id_missing", tick.reasons)

    def test_explicit_digest_mismatch_is_a_failure_not_a_warning(self):
        digest, size = prompt_fingerprint("the prompt")
        tick = build_tick("alpha", "w", "ran", at="2026-01-01T00:00:00Z",
                          model_id="m", prompt="the prompt",
                          prompt_sha256="0" * 64, prompt_bytes=size,
                          markers=brief_runtime.LAYERS)
        self.assertFalse(tick.ok)
        self.assertIn("prompt_sha256_mismatch", tick.reasons)

    def test_prompt_bytes_mismatch_fails(self):
        digest, size = prompt_fingerprint("the prompt")
        tick = build_tick("alpha", "w", "ran", at="2026-01-01T00:00:00Z",
                          model_id="m", prompt="the prompt",
                          prompt_sha256=digest, prompt_bytes=size + 1,
                          markers=brief_runtime.LAYERS)
        self.assertFalse(tick.ok)
        self.assertIn("prompt_bytes_mismatch", tick.reasons)

    def test_a_missing_layer_marker_fails_the_tick(self):
        text = "the four-layer brief"
        partial = _brief(text)
        del partial["layers"]["contract"]
        tick = build_tick("alpha", "w", "ran", at="2026-01-01T00:00:00Z", brief=partial)
        self.assertFalse(tick.ok)
        self.assertIn("markers_missing:contract", tick.reasons)

    def test_a_complete_brief_passes_and_derives_everything(self):
        text = "the four-layer brief"
        tick = build_tick("alpha", "w", "ran", at="2026-01-01T00:00:00Z",
                          brief=_brief(text))
        self.assertTrue(tick.ok, tick.reasons)
        digest, size = prompt_fingerprint(text)
        self.assertEqual(tick.model_id, "test-model")
        self.assertEqual(tick.prompt_sha256, digest)
        self.assertEqual(tick.prompt_bytes, size)
        self.assertEqual(tick.markers, tuple(brief_runtime.LAYERS))

    def test_a_refused_brief_is_a_refusal(self):
        tick = build_tick("alpha", "w", "ran", at="2026-01-01T00:00:00Z",
                          brief={"ok": False, "refused": True})
        self.assertFalse(tick.ok)
        self.assertIn("brief_refused", tick.reasons)

    def test_a_brief_whose_digest_does_not_match_its_text_fails(self):
        forged = _brief("the brief")
        forged["brief"] = "the briefX"  # the text moved; the digest did not
        tick = build_tick("alpha", "w", "ran", at="2026-01-01T00:00:00Z", brief=forged)
        self.assertFalse(tick.ok)
        self.assertIn("brief_sha256_mismatch", tick.reasons)

    def test_a_refusal_needs_no_prompt(self):
        tick = build_tick("alpha", "w", "locked", at="2026-01-01T00:00:00Z")
        self.assertTrue(tick.ok, tick.reasons)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_append_then_read_round_trips(self):
        tick = build_tick("alpha", "w", "locked", at="2026-01-01T00:00:00Z")
        path = append_tick(self.root, tick)
        self.assertEqual(path, self.root / ADHERENCE_NAME)
        ticks, error = read_ticks(self.root)
        self.assertIsNone(error)
        self.assertEqual([t.lane for t in ticks], ["alpha"])
        self.assertEqual(ticks[0].as_dict(), tick.as_dict())

    def test_a_missing_file_is_empty_and_not_an_error(self):
        ticks, error = read_ticks(self.root)
        self.assertEqual(ticks, [])
        self.assertIsNone(error)

    def test_a_malformed_line_reads_unknown(self):
        (self.root / ADHERENCE_NAME).write_text("{not json}\n", encoding="utf-8")
        ticks, error = read_ticks(self.root)
        self.assertEqual(ticks, [])
        self.assertIn("malformed", error)

    def test_a_record_that_cannot_be_decoded_reads_unknown(self):
        (self.root / ADHERENCE_NAME).write_bytes(b"\xff\xfe\x00")
        ticks, error = read_ticks(self.root)
        self.assertEqual(ticks, [])
        self.assertIn("unreadable", error)


class EvaluateTests(unittest.TestCase):
    """The four invariants over an independent ``(lanes, windows)`` grid."""

    def _tick(self, lane, window, outcome="ran", **kwargs):
        return build_tick(lane, window, outcome, at=kwargs.pop("at", "2026-01-01T12:00:00Z"),
                          brief=kwargs.pop("brief", _brief("p")), **kwargs)

    def test_a_missing_window_reads_red(self):
        report = evaluate([], lanes=["alpha"], windows=["w1", "w2"],
                          window_seconds=WINDOW, now=NOW)
        self.assertEqual(report["state"], MISSED)
        self.assertEqual([c["reason"] for c in report["lanes"][0]["windows"]],
                         ["missing", "missing"])

    def test_a_gap_reads_red(self):
        ticks = [self._tick("alpha", "w1"), self._tick("alpha", "w3")]
        report = evaluate(ticks, lanes=["alpha"], windows=["w1", "w2", "w3"],
                          window_seconds=WINDOW, artifact_windows=0, now=NOW)
        states = {c["window"]: c["state"] for c in report["lanes"][0]["windows"]}
        self.assertEqual(states, {"w1": SERVED, "w2": MISSED, "w3": SERVED})

    def test_a_duplicate_reads_red(self):
        ticks = [self._tick("alpha", "w1"), self._tick("alpha", "w1")]
        report = evaluate(ticks, lanes=["alpha"], windows=["w1"],
                          window_seconds=WINDOW, artifact_windows=0, now=NOW)
        self.assertEqual(report["lanes"][0]["windows"][0]["state"], MISSED)
        self.assertIn("duplicate", report["lanes"][0]["windows"][0]["reason"])

    def test_a_lock_skip_is_an_accounted_window_not_a_gap(self):
        ticks = [self._tick("alpha", "w1", outcome="locked")]
        report = evaluate(ticks, lanes=["alpha"], windows=["w1"],
                          window_seconds=WINDOW, artifact_windows=0, now=NOW)
        self.assertEqual(report["lanes"][0]["windows"][0]["state"], SERVED)
        self.assertEqual(report["lanes"][0]["windows"][0]["outcome"], "locked")

    def test_a_failed_run_reads_red(self):
        ticks = [self._tick("alpha", "w1", outcome="failed")]
        report = evaluate(ticks, lanes=["alpha"], windows=["w1"],
                          window_seconds=WINDOW, artifact_windows=0, now=NOW)
        self.assertEqual(report["lanes"][0]["windows"][0]["state"], MISSED)

    def test_an_invalid_record_reads_red(self):
        ticks = [build_tick("alpha", "w1", "ran", at="2026-01-01T12:00:00Z")]
        report = evaluate(ticks, lanes=["alpha"], windows=["w1"],
                          window_seconds=WINDOW, artifact_windows=0, now=NOW)
        self.assertEqual(report["lanes"][0]["windows"][0]["state"], MISSED)
        self.assertIn("invalid", report["lanes"][0]["windows"][0]["reason"])

    def test_serving_a_slot_does_not_prove_output(self):
        ticks = [self._tick("alpha", window_key(window_start(NOW, width_seconds=WINDOW)),
                            artifact_at=window_key(window_start(
                                NOW - timedelta(hours=5), width_seconds=WINDOW)))]
        report = evaluate(ticks, lanes=["alpha"],
                          windows=[window_key(window_start(NOW, width_seconds=WINDOW))],
                          window_seconds=WINDOW, artifact_windows=2, now=NOW)
        lane = report["lanes"][0]
        self.assertEqual(lane["state"], SERVED)
        self.assertIn("artifact_stale", lane["reasons"])
        self.assertGreaterEqual(lane["artifact_age_windows"], 2)

    def test_a_fresh_artifact_is_green(self):
        ticks = [self._tick("alpha", window_key(window_start(NOW, width_seconds=WINDOW)),
                            artifact_at="2026-01-01T12:00:00Z")]
        report = evaluate(ticks, lanes=["alpha"],
                          windows=[window_key(window_start(NOW, width_seconds=WINDOW))],
                          window_seconds=WINDOW, artifact_windows=2, now=NOW)
        self.assertEqual(report["lanes"][0]["state"], SERVED)
        self.assertEqual(report["lanes"][0]["artifact_age_windows"], 0)

    def test_a_valid_record_with_no_artifact_serves_its_slot(self):
        ticks = [self._tick("alpha", window_key(window_start(NOW, width_seconds=WINDOW)))]
        report = evaluate(ticks, lanes=["alpha"],
                          windows=[window_key(window_start(NOW, width_seconds=WINDOW))],
                          window_seconds=WINDOW, artifact_windows=2, now=NOW)
        self.assertEqual(report["lanes"][0]["state"], SERVED)
        self.assertIn("artifact_unknown", report["lanes"][0]["reasons"])

    def test_a_scheduled_lane_that_never_wrote_misses_every_completed_window(self):
        start = datetime(2026, 1, 1, 9, 30, tzinfo=timezone.utc)
        due = adherence.due_windows(start, start.replace(hour=13, minute=15), width_seconds=3600)
        # 09:00 began before the range and 13:00 is still open, so neither is due.
        self.assertEqual(due, ["2026-01-01T10:00:00Z", "2026-01-01T11:00:00Z", "2026-01-01T12:00:00Z"])
        report = adherence.evaluate([], lanes=["alpha"], windows=due, window_seconds=3600)
        self.assertEqual(report["state"], adherence.MISSED)
        self.assertEqual([cell["reason"] for cell in report["lanes"][0]["windows"]], ["missing"] * 3)

    def test_an_empty_grid_is_not_a_pass(self):
        # No lane is known, so nothing was checked: the grid must not read SERVED.
        report = evaluate([], lanes=[], windows=["w1"], window_seconds=WINDOW, now=NOW)
        self.assertEqual(report["state"], UNKNOWN)
        self.assertEqual(report["reasons"], ["no_lanes"])

    def test_a_naive_artifact_stamp_is_read_as_utc(self):
        ticks = [self._tick("alpha", window_key(window_start(NOW, width_seconds=WINDOW)),
                            artifact_at="2026-01-01T12:00:00")]
        report = evaluate(ticks, lanes=["alpha"],
                          windows=[window_key(window_start(NOW, width_seconds=WINDOW))],
                          window_seconds=WINDOW, artifact_windows=2, now=NOW)
        lane = report["lanes"][0]
        self.assertEqual(lane["state"], SERVED)
        self.assertEqual(lane["artifact_age_windows"], 0)

    def test_a_malformed_artifact_stamp_reads_red_not_a_crash(self):
        ticks = [self._tick("alpha", window_key(window_start(NOW, width_seconds=WINDOW)),
                            artifact_at="not-a-timestamp")]
        report = evaluate(ticks, lanes=["alpha"],
                          windows=[window_key(window_start(NOW, width_seconds=WINDOW))],
                          window_seconds=WINDOW, artifact_windows=2, now=NOW)
        lane = report["lanes"][0]
        self.assertEqual(lane["state"], MISSED)
        self.assertIn("artifact_invalid", lane["reasons"])


class SupervisorAdherenceTests(unittest.TestCase):
    """The supervisor writes the record: a lock skip and a refusal are not silent."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.control = self.root / "control"

    def tearDown(self):
        self._tmp.cleanup()

    def _supervisor(self, *, launcher, lanes, window_seconds=WINDOW, **cfg):
        return Supervisor({"lanes": lanes, **cfg}, launch=launcher,
                          control_dir=self.control, session_root=self.root / "sessions",
                          pid=1, model="test-model", window_seconds=window_seconds)

    def _records(self):
        ticks, error = read_ticks(self.control)
        self.assertIsNone(error)
        return ticks

    def test_adherence_is_inert_without_a_window(self):
        launcher = lambda config: LaneRun()  # noqa: E731
        supervisor = self._supervisor(launcher=launcher,
                                      lanes=[{"name": "alpha"}], window_seconds=None)
        supervisor.run_once(now=NOW)
        self.assertFalse((self.control / ADHERENCE_NAME).exists())

    def test_a_lock_skip_writes_its_record(self):
        lanes = [{"name": "alpha"}, {"name": "beta"}]
        supervisor = self._supervisor(launcher=lambda config: LaneRun(), lanes=lanes)
        held = acquire_flock(supervisor.lock_path)
        try:
            document = supervisor.run_once(now=NOW)
        finally:
            release_flock(held)
        self.assertEqual(document["state"], "locked")
        records = self._records()
        self.assertEqual(sorted(t.lane for t in records), ["alpha", "beta"])
        self.assertTrue(all(t.outcome == "locked" for t in records))
        self.assertEqual({t.window for t in records}, {_window(NOW)})

    def test_a_deferred_lane_writes_its_record(self):
        lanes = [{"name": "alpha"}]
        supervisor = self._supervisor(launcher=lambda config: LaneRun(), lanes=lanes)
        supervisor.run_once(now=NOW, free_disk_gib=0.0)  # below the floor
        records = self._records()
        self.assertEqual([t.outcome for t in records], ["deferred"])

    def test_a_run_records_the_prompt_it_sent(self):
        text = "the exact prompt"
        lanes = [{"name": "alpha"}]
        supervisor = self._supervisor(
            launcher=lambda config: LaneRun(brief=_brief(text), artifact_at="2026-01-01T12:00:00Z"),
            lanes=lanes)
        supervisor.run_once(now=NOW)
        records = self._records()
        self.assertEqual([t.outcome for t in records], ["ran"])
        digest, size = prompt_fingerprint(text)
        self.assertEqual(records[0].prompt_sha256, digest)
        self.assertEqual(records[0].prompt_bytes, size)
        self.assertTrue(records[0].ok, records[0].reasons)

    def test_a_second_pass_in_the_same_window_is_a_duplicate_the_grid_catches(self):
        lanes = [{"name": "alpha"}]
        supervisor = self._supervisor(
            launcher=lambda config: LaneRun(brief=_brief("p")), lanes=lanes)
        supervisor.run_once(now=NOW)
        supervisor.run_once(now=NOW)
        report = evaluate(self._records(), lanes=["alpha"], windows=[_window(NOW)],
                          window_seconds=WINDOW, artifact_windows=0, now=NOW)
        self.assertEqual(report["lanes"][0]["windows"][0]["state"], MISSED)

    def test_a_config_declared_window_turns_the_record_on(self):
        supervisor = Supervisor({"lanes": [{"name": "alpha"}],
                                 "adherence": {"windowSeconds": WINDOW}},
                                launch=lambda config: LaneRun(), control_dir=self.control,
                                session_root=self.root / "sessions", pid=1)
        supervisor.run_once(now=NOW)
        self.assertEqual([t.window for t in self._records()], [_window(NOW)])

    def test_an_unusable_declared_window_stays_inert(self):
        for value in (0, -60, True, "3h", None, [3600]):
            with self.subTest(windowSeconds=value):
                supervisor = Supervisor(
                    {"lanes": [{"name": "alpha"}], "adherence": {"windowSeconds": value}},
                    launch=lambda config: LaneRun(), control_dir=self.control,
                    session_root=self.root / "sessions", pid=1)
                self.assertIsNone(supervisor.window_seconds)


class CommandTests(unittest.TestCase):
    """``otto adherence`` prints each lane's window, prompt digests and artifact age."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.record = self.root / "adherence.jsonl"

    def tearDown(self):
        self._tmp.cleanup()

    def _append(self, tick: Tick) -> None:
        append_tick(self.record, tick)

    def _run(self, *argv):
        from otto.cli import main
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(list(argv))
        return code, out.getvalue()

    def test_a_green_grid_exits_zero_and_prints_digests(self):
        text = "the prompt"
        digest, size = prompt_fingerprint(text)
        window = _window(NOW)
        self._append(build_tick("alpha", window, "ran", at="2026-12-20T06:00:00Z",
                                brief=_brief(text), artifact_at="2026-12-20T06:00:00Z"))
        code, out = self._run("adherence", "--record", str(self.record),
                              "--lane", "alpha", "--windows", "1",
                              "--window-seconds", str(WINDOW), "--now", "2026-01-01T12:00:00Z")
        self.assertEqual(code, 0)
        self.assertIn(SERVED, out)
        self.assertIn(window, out)
        self.assertIn(digest[:12], out)
        self.assertIn(f"bytes={size}", out)
        self.assertIn("artifact age 0 window(s)", out)

    def test_a_missing_window_exits_non_zero(self):
        code, out = self._run("adherence", "--record", str(self.record),
                              "--lane", "alpha", "--windows", "1",
                              "--window-seconds", str(WINDOW), "--now", "2026-01-01T12:00:00Z")
        self.assertEqual(code, 1)
        self.assertIn(MISSED, out)
        self.assertIn("missing", out)

    def test_an_unreadable_record_reads_unknown(self):
        self.record.write_bytes(b"\xff\xfe\x00")
        code, out = self._run("adherence", "--record", str(self.record),
                              "--lane", "alpha", "--windows", "1")
        self.assertEqual(code, 1)
        self.assertIn(UNKNOWN, out)
        self.assertIn("unreadable", out)

    def test_json_payload_is_the_report_contract(self):
        code, out = self._run("adherence", "--record", str(self.record),
                              "--lane", "alpha", "--windows", "1", "--json")
        payload = json.loads(out)
        self.assertEqual(payload["kind"], "adherence")
        self.assertEqual(payload["schema_version"], adherence.SCHEMA_VERSION)
        self.assertEqual(payload["state"], MISSED)
        self.assertEqual(code, 1)

    def test_an_empty_record_without_a_lane_reads_unknown(self):
        # The Lead's reproducer: a missing record with no ``--lane`` must not read
        # SERVED just because no lane was named; nothing was checked, so it is unknown.
        code, out = self._run("adherence", "--record", str(self.record), "--windows", "1")
        self.assertEqual(code, 1)
        self.assertIn(UNKNOWN, out)


class TimezoneTests(unittest.TestCase):
    """C10 P1-3: a naive instant is UTC, never the host's local time."""

    def _with_tz(self, name):
        original = os.environ.get("TZ")
        os.environ["TZ"] = name
        time.tzset()

        def restore():
            if original is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = original
            time.tzset()

        self.addCleanup(restore)

    def test_window_start_reads_naive_input_as_utc(self):
        self._with_tz("America/New_York")
        self.assertEqual(window_start(datetime(2026, 1, 1, 12, 0, 0), width_seconds=3600),
                         datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc))

    def test_parse_stamp_reads_naive_input_as_utc(self):
        self.assertEqual(adherence.parse_stamp("2026-01-01T12:00:00"),
                         datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc))


class ReadBackStrictnessTests(unittest.TestCase):
    """C10 P1-4: a record's own ``ok`` cannot hide a dropped field."""

    _BASE = {"lane": "alpha", "window": "w1", "outcome": "ran",
             "at": "2026-01-01T12:00:00Z"}

    def test_a_missing_ok_field_is_not_green(self):
        tick = Tick.from_dict(dict(self._BASE))
        self.assertFalse(tick.ok)
        self.assertIn("ok_invalid", tick.reasons)

    def test_a_non_boolean_ok_is_not_green(self):
        for value in ("false", "true", 0, 1, None):
            with self.subTest(value=value):
                self.assertFalse(Tick.from_dict({**self._BASE, "ok": value}).ok)

    def test_an_ok_true_record_without_its_prompt_fields_is_refused(self):
        tick = Tick.from_dict({**self._BASE, "ok": True})
        self.assertFalse(tick.ok)
        self.assertIn("model_id_missing", tick.reasons)
        self.assertIn("prompt_sha256_missing", tick.reasons)
        report = evaluate([tick], lanes=["alpha"], windows=["w1"],
                          window_seconds=WINDOW, artifact_windows=0, now=NOW)
        self.assertEqual(report["lanes"][0]["windows"][0]["state"], MISSED)

    def test_a_consistent_record_still_reads_green(self):
        digest, size = prompt_fingerprint("p")
        tick = Tick.from_dict({
            **self._BASE, "ok": True, "model_id": "test-model",
            "prompt_sha256": digest, "prompt_bytes": size,
            "markers": list(brief_runtime.LAYERS), "artifact_at": "2026-01-01T12:00:00Z"})
        self.assertTrue(tick.ok, tick.reasons)

class OutcomeAndArtifactStrictnessTests(unittest.TestCase):
    """A record whose outcome or artifact fact cannot be read never reads green."""

    _BASE = {"lane": "alpha", "window": "w1", "outcome": "ran",
             "at": "2026-01-01T12:00:00Z"}

    def _record(self, **overrides):
        digest, size = prompt_fingerprint("p")
        return {**self._BASE, "ok": True, "model_id": "test-model",
                "prompt_sha256": digest, "prompt_bytes": size,
                "markers": list(brief_runtime.LAYERS),
                "artifact_at": "2026-01-01T12:00:00Z", **overrides}

    def test_an_omitted_outcome_is_not_green(self):
        record = self._record()
        record.pop("outcome")
        tick = Tick.from_dict(record)
        self.assertFalse(tick.ok)
        report = evaluate([tick], lanes=["alpha"], windows=["w1"],
                          window_seconds=WINDOW, artifact_windows=0, now=NOW)
        self.assertEqual(report["lanes"][0]["windows"][0]["state"], MISSED)

    def test_an_empty_or_non_string_outcome_is_not_green(self):
        for value in ("", 5, None):
            with self.subTest(value=value):
                self.assertFalse(Tick.from_dict(self._record(outcome=value)).ok)

    def test_an_unknown_outcome_is_not_green(self):
        tick = Tick.from_dict(self._record(outcome="unknown"))
        report = evaluate([tick], lanes=["alpha"], windows=["w1"],
                          window_seconds=WINDOW, artifact_windows=0, now=NOW)
        cell = report["lanes"][0]["windows"][0]
        self.assertEqual(cell["state"], MISSED)
        self.assertEqual(cell["reason"], "outcome_unknown")

    def test_a_non_string_artifact_at_is_flagged(self):
        for value in (12345, True, {"a": 1}, ["x"]):
            with self.subTest(value=value):
                tick = Tick.from_dict(self._record(artifact_at=value))
                self.assertFalse(tick.ok)
                self.assertIn("artifact_at_invalid", tick.reasons)

    def test_a_non_string_artifact_at_cannot_hide_behind_a_fresh_tick(self):
        # The defect: the tick being judged dropped its invalid artifact fact,
        # letting an older tick's fresh stamp read the lane green.
        fresh = Tick.from_dict(self._record(window="w1"))
        invalid = Tick.from_dict(self._record(window="w2", artifact_at=12345))
        report = evaluate([fresh, invalid], lanes=["alpha"], windows=["w1", "w2"],
                          window_seconds=WINDOW, artifact_windows=0, now=NOW)
        self.assertEqual(report["state"], MISSED)

    def test_build_tick_refuses_a_non_string_artifact_at(self):
        tick = build_tick("alpha", "w1", "locked", at="2026-01-01T12:00:00Z",
                          artifact_at=12345)
        self.assertFalse(tick.ok)
        self.assertIn("artifact_at_invalid", tick.reasons)


class SubagentRecordTests(unittest.TestCase):
    """Every wake record lists its subagents' check and observed provider/model.

    The companion to the relay's host machinery: a wake that farmed work out
    names each subagent and the provider/model read from its session file, so a
    subagent silently running on another route makes the record ``MISSED``.
    """

    def _record(self, subagents, *, outcome="ran"):
        return build_tick("alpha", "w1", outcome, at="2026-01-01T12:00:00Z",
                          brief=_brief("p"), subagents=subagents)

    def test_a_wake_lists_each_subagent_with_its_check_and_observed_model(self):
        record = self._record([
            Subagent(role="scout", route="N", observed="provider-a/model-x", check="ok"),
            {"role": "reviewer", "route": "N",
             "observed": "provider-a/model-x", "check": "ok"}])
        self.assertTrue(record.ok, record.reasons)
        self.assertEqual([s.role for s in record.subagents], ["scout", "reviewer"])
        self.assertEqual(record.subagents[0].observed, "provider-a/model-x")

    def test_a_subagent_on_another_route_makes_the_record_red(self):
        record = self._record([
            Subagent(role="scout", route="N",
                     observed="provider-b/model-y", check="mismatch")])
        self.assertFalse(record.ok)
        self.assertIn("subagent_check_failed:scout:mismatch", record.reasons)
        report = evaluate([record], lanes=["alpha"], windows=["w1"],
                          window_seconds=WINDOW, artifact_windows=0, now=NOW)
        cell = report["lanes"][0]["windows"][0]
        self.assertEqual(cell["state"], MISSED)
        self.assertIn("subagent_check_failed", cell["reason"])
        self.assertEqual(cell["subagents"][0]["observed"], "provider-b/model-y")

    def test_an_unreadable_subagent_session_reads_red(self):
        # ``unknown`` is a declared verdict but not a passing one: a session file
        # the reader could not open never proves the subagent ran on its route.
        record = self._record([
            Subagent(role="scout", route="N", observed="unknown", check="unknown")])
        self.assertFalse(record.ok)
        self.assertIn("subagent_check_failed:scout:unknown", record.reasons)

    def test_a_subagent_missing_its_observed_model_fails(self):
        record = self._record([
            Subagent(role="scout", route="N", observed="", check="ok")])
        self.assertFalse(record.ok)
        self.assertIn("subagent_observed_missing:scout", record.reasons)

    def test_a_subagent_with_no_route_named_fails(self):
        record = self._record([
            Subagent(role="scout", route="", observed="m", check="ok")])
        self.assertFalse(record.ok)
        self.assertIn("subagent_route_missing:scout", record.reasons)

    def test_a_blank_verdict_fails_rather_than_defaulting_to_a_pass(self):
        record = self._record([
            Subagent(role="scout", route="N", observed="m", check="")])
        self.assertFalse(record.ok)
        self.assertIn("subagent_check_unknown:scout:", record.reasons)

    def test_a_malformed_subagent_entry_is_not_silently_dropped(self):
        record = self._record([42])
        self.assertFalse(record.ok)
        self.assertIn("subagent_role_missing:0", record.reasons)

    def test_a_locked_tick_with_no_subagents_stays_green(self):
        record = self._record([], outcome="locked")
        self.assertTrue(record.ok, record.reasons)
        self.assertEqual(record.subagents, ())

    def test_the_record_round_trips_through_the_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            record = self._record([
                Subagent(role="scout", route="N", observed="m", check="ok")])
            append_tick(root, record)
            ticks, error = read_ticks(root)
            self.assertIsNone(error)
            self.assertEqual(ticks[0].as_dict(), record.as_dict())
            self.assertEqual(ticks[0].subagents[0].role, "scout")

    def test_read_back_keeps_a_non_ok_subagent_red(self):
        # The C10 P1-4 defect class: a record edited to say ``ok: true`` must not
        # hide a subagent that ran on another route.
        digest, size = prompt_fingerprint("p")
        tick = Tick.from_dict({
            "lane": "alpha", "window": "w1", "outcome": "ran",
            "at": "2026-01-01T12:00:00Z", "ok": True, "model_id": "test-model",
            "prompt_sha256": digest, "prompt_bytes": size,
            "markers": list(brief_runtime.LAYERS),
            "subagents": [{"role": "scout", "route": "N",
                           "observed": "provider-b/model-y",
                           "check": "mismatch"}]})
        self.assertFalse(tick.ok)
        report = evaluate([tick], lanes=["alpha"], windows=["w1"],
                          window_seconds=WINDOW, artifact_windows=0, now=NOW)
        self.assertEqual(report["lanes"][0]["windows"][0]["state"], MISSED)

    def test_a_record_whose_subagent_list_cannot_be_read_is_not_green(self):
        digest, size = prompt_fingerprint("p")
        tick = Tick.from_dict({
            "lane": "alpha", "window": "w1", "outcome": "ran",
            "at": "2026-01-01T12:00:00Z", "ok": True, "model_id": "test-model",
            "prompt_sha256": digest, "prompt_bytes": size,
            "markers": list(brief_runtime.LAYERS), "subagents": {"role": "scout"}})
        self.assertFalse(tick.ok)
        self.assertIn("subagents_invalid", tick.reasons)

    def test_the_supervisor_carries_subagents_into_the_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            supervisor = Supervisor(
                {"lanes": [{"name": "alpha"}], "adherence": {"windowSeconds": WINDOW}},
                launch=lambda config: LaneRun(
                    brief=_brief("p"),
                    subagents=[Subagent(role="scout", route="N", observed="m",
                                        check="mismatch")]),
                control_dir=root / "control", session_root=root / "sessions", pid=1)
            supervisor.run_once(now=NOW)
            ticks, error = read_ticks(root / "control")
            self.assertIsNone(error)
            self.assertEqual([t.subagents[0].check for t in ticks], ["mismatch"])
            self.assertFalse(ticks[0].ok)


class WorkerConcurrencyTests(unittest.TestCase):
    """A wake record shows *whether workers ran together*, not only how many.

    Each subagent carries the instants it ran and the tick carries the largest
    number running at once: three workers sent one after another report ``1``
    and three sent in one call report ``3``, so a busy-looking list of workers
    that in truth ran one at a time can never be read as a fan-out.
    """

    def _record(self, subagents, *, outcome="ran"):
        return build_tick("alpha", "w1", outcome, at="2026-01-01T12:00:00Z",
                          brief=_brief("p"), subagents=subagents)

    def _worker(self, name, started, ended):
        return Subagent(role=name, route="N", observed="provider-a/model-x",
                        check="ok", started=started, ended=ended)

    def test_three_workers_sent_one_after_another_report_one(self):
        record = self._record([
            self._worker("a", "2026-01-01T12:00:00Z", "2026-01-01T12:00:30Z"),
            self._worker("b", "2026-01-01T12:00:30Z", "2026-01-01T12:01:00Z"),
            self._worker("c", "2026-01-01T12:01:00Z", "2026-01-01T12:01:30Z")])
        self.assertTrue(record.ok, record.reasons)
        self.assertEqual(record.max_concurrency, 1)
        self.assertEqual(max_concurrency(record.subagents), 1)

    def test_three_workers_sent_in_one_call_report_three(self):
        record = self._record([
            self._worker(name, "2026-01-01T12:00:00Z", "2026-01-01T12:00:30Z")
            for name in ("a", "b", "c")])
        self.assertTrue(record.ok, record.reasons)
        self.assertEqual(record.max_concurrency, 3)
        self.assertEqual(max_concurrency(record.subagents), 3)

    def test_a_staggered_overlap_reports_the_peak_not_the_total(self):
        # b overlaps a; c starts only after both have ended, so the peak is 2.
        record = self._record([
            self._worker("a", "2026-01-01T12:00:00Z", "2026-01-01T12:00:20Z"),
            self._worker("b", "2026-01-01T12:00:10Z", "2026-01-01T12:00:30Z"),
            self._worker("c", "2026-01-01T12:00:40Z", "2026-01-01T12:00:50Z")])
        self.assertTrue(record.ok, record.reasons)
        self.assertEqual(record.max_concurrency, 2)

    def test_a_worker_the_record_cannot_place_in_time_reads_unknown_not_one(self):
        # No worker carries a placeable interval, so the peak is unknown: a
        # record that placed nothing in time may never claim they ran alone.
        record = self._record([
            Subagent(role="scout", route="N", observed="m", check="ok")])
        self.assertTrue(record.ok, record.reasons)
        self.assertIsNone(record.max_concurrency)
        self.assertNotIn("started", record.as_dict()["subagents"][0])

    def test_an_unplaceable_worker_is_left_out_of_the_peak(self):
        record = self._record([
            self._worker("a", "2026-01-01T12:00:00Z", "2026-01-01T12:00:30Z"),
            self._worker("b", "2026-01-01T12:00:00Z", "2026-01-01T12:00:30Z"),
            Subagent(role="c", route="N", observed="m", check="ok",
                     started="2026-01-01T12:00:00Z")])
        self.assertTrue(record.ok, record.reasons)
        self.assertEqual(record.max_concurrency, 2)

    def test_a_worker_that_ends_before_it_starts_fails(self):
        record = self._record([
            self._worker("a", "2026-01-01T12:00:30Z", "2026-01-01T12:00:00Z")])
        self.assertFalse(record.ok)
        self.assertIn("subagent_ended_before_started:a", record.reasons)

    def test_an_unparseable_stamp_fails_rather_than_reading_as_absent(self):
        record = self._record([
            Subagent(role="a", route="N", observed="m", check="ok",
                     started="not-a-timestamp", ended="2026-01-01T12:00:00Z")])
        self.assertFalse(record.ok)
        self.assertIn("subagent_started_invalid:a", record.reasons)

    def test_the_record_round_trips_with_its_instants_and_peak(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            record = self._record([
                self._worker("a", "2026-01-01T12:00:00Z", "2026-01-01T12:00:30Z"),
                self._worker("b", "2026-01-01T12:00:00Z", "2026-01-01T12:00:30Z")])
            append_tick(root, record)
            ticks, error = read_ticks(root)
            self.assertIsNone(error)
            self.assertEqual(ticks[0].as_dict(), record.as_dict())
            self.assertEqual(ticks[0].max_concurrency, 2)
            self.assertEqual(ticks[0].subagents[0].started, "2026-01-01T12:00:00Z")

    def test_a_record_that_drops_the_peak_its_workers_imply_is_not_green(self):
        record = self._record([
            self._worker("a", "2026-01-01T12:00:00Z", "2026-01-01T12:00:30Z")])
        data = record.as_dict()
        del data["max_concurrency"]
        tick = Tick.from_dict(data)
        self.assertFalse(tick.ok)
        self.assertIn("max_concurrency_missing", tick.reasons)

    def test_a_record_edited_to_a_flattering_peak_is_not_green(self):
        record = self._record([
            self._worker("a", "2026-01-01T12:00:00Z", "2026-01-01T12:00:30Z"),
            self._worker("b", "2026-01-01T12:00:00Z", "2026-01-01T12:00:30Z")])
        data = record.as_dict()
        data["max_concurrency"] = 1
        tick = Tick.from_dict(data)
        self.assertFalse(tick.ok)
        self.assertIn("max_concurrency_mismatch", tick.reasons)

    def test_a_peak_with_no_worker_to_place_it_is_not_green(self):
        data = self._record([
            Subagent(role="a", route="N", observed="m", check="ok")]).as_dict()
        data["max_concurrency"] = 3
        tick = Tick.from_dict(data)
        self.assertFalse(tick.ok)
        self.assertIn("max_concurrency_mismatch", tick.reasons)

    def test_a_record_written_before_this_field_still_reads_green(self):
        # The change is additive: a record with no instants and no peak is
        # exactly what the v1 writer produced and still passes read-back.
        digest, size = prompt_fingerprint("p")
        tick = Tick.from_dict({
            "lane": "alpha", "window": "w1", "outcome": "ran",
            "at": "2026-01-01T12:00:00Z", "ok": True, "model_id": "test-model",
            "prompt_sha256": digest, "prompt_bytes": size,
            "markers": list(brief_runtime.LAYERS),
            "subagents": [{"role": "scout", "route": "N", "observed": "m",
                           "check": "ok"}]})
        self.assertTrue(tick.ok, tick.reasons)
        self.assertIsNone(tick.max_concurrency)

    def test_the_report_carries_the_peak_for_each_window(self):
        record = self._record([
            self._worker(name, "2026-01-01T12:00:00Z", "2026-01-01T12:00:30Z")
            for name in ("a", "b", "c")])
        report = evaluate([record], lanes=["alpha"], windows=["w1"],
                          window_seconds=WINDOW, artifact_windows=0, now=NOW)
        cell = report["lanes"][0]["windows"][0]
        self.assertEqual(cell["state"], SERVED)
        self.assertEqual(cell["max_concurrency"], 3)

    def test_the_command_shows_the_peak_per_window(self):
        stamp = _window(NOW)
        record = build_tick("alpha", stamp, "ran", at=stamp, brief=_brief("p"),
                            subagents=[
                                self._worker(name, stamp, stamp)
                                for name in ("a", "b", "c")],
                            artifact_at=stamp)
        self.assertEqual(record.max_concurrency, 3)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            append_tick(root, record)
            from otto.cli import main
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["adherence", "--record", str(root / ADHERENCE_NAME),
                             "--lane", "alpha", "--windows", "1",
                             "--window-seconds", str(WINDOW),
                             "--now", "2026-01-01T12:00:00Z"])
        self.assertEqual(code, 0)
        self.assertIn("workers=3", out.getvalue())


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
