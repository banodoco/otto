"""Focused proof for the four comms/idle/shrinkage fixes.

1. **Typed ask resolution** (``otto/comms.py``, ``otto/comms_inbox.py``): only
   ``ANSWER``/``DECISION``/``RULING``/``NACK`` resolve a ``REQUEST``; an
   ``ACK``/``NOTE``/``STATUS`` carrying a ``reply_to`` never marks an ask
   answered and never disables ``check_silence_escalation``.
2. **Inbox ordering, escalation & wiring** (``otto/comms_inbox.py``): resolved
   rows are dropped; ordering is overdue-first then oldest (never by
   ``message_id``); an interrupt at/past its deadline escalates louder rather
   than being softened; ``project_inbox`` is reached through ``inbox_view``.
3. **Product vs records activity** (``otto/idle_detection.py``, ``otto/health.py``):
   records-only churn is ``STALLED_CHATTER``, never material delivery;
   ``assess_session_activity`` is reached through ``session_activity_findings``.
4. **PR shrinkage check** (``otto/shrinkage.py``): deleted tests, added skip
   markers and weakened acceptance criteria are flagged; normal edits are clean.
"""
from __future__ import annotations

import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto.packs.boards.boards import BoardMessage
from otto.packs.boards.checkin import is_unchanged, parse_evidence, parse_pulse, render_checkin
from otto.packs.boards.health import session_activity_findings
from otto.packs.boards.health import health_settings, board_health, load_fixture
from otto.hosts.worker_health import (Child, HealthState, Observation, RoleWait,
                                      Source, assess)
from otto.idle_detection import (ActivityState, PROGRESS_OUTPUT_KINDS,
                                 PRODUCT_OUTPUT_KINDS, ProgressSample,
                                 RECORDS_OUTPUT_KINDS, assess_session_activity,
                                 material_delta, records_delta)
from otto.shrinkage import analyze_diff, render_report
from otto.packs.boards.comms import RESOLUTION_MESSAGE_TYPES, AskRecord, CommsError, build_ask_index, check_silence_escalation

NOW = 1_700_000_000.0
HOUR = 3600.0


class _Msg:
    """The minimal board message the ask index / inbox read."""

    def __init__(self, mid, *, mtype="REQUEST", frm="lead", to_role="worker",
                 run="r-1", reply_to=None, to_session=None, body="@line: tell\n@interrupt: interrupt"):
        self.run = run
        self.message_id = mid
        self.from_role = frm
        self.to_role = to_role
        self.message_type = mtype
        self.reply_to = reply_to
        self.to_session = to_session
        self.body = body


def _records(*messages):
    return tuple((message, "2026-01-01T00:00:00Z") for message in messages)


class TypedAskResolutionTest(unittest.TestCase):
    """Fix 1: only a resolution type marks an ask answered."""

    def test_resolution_types_are_exactly_answer_decision_ruling_nack(self):
        self.assertEqual(set(RESOLUTION_MESSAGE_TYPES),
                         {"ANSWER", "DECISION", "RULING", "NACK"})
        for non_resolution in ("ACK", "NOTE", "STATUS"):
            self.assertNotIn(non_resolution, RESOLUTION_MESSAGE_TYPES)

    def test_ack_note_status_reply_never_marks_the_ask_answered(self):
        for kind in ("ACK", "NOTE", "STATUS"):
            index = build_ask_index(_records(
                _Msg("ask-1"), _Msg("reply-1", mtype=kind, reply_to="ask-1")))
            self.assertFalse(index["ask-1"].answered, f"{kind} resolved the ask")

    def test_resolution_types_mark_the_ask_answered(self):
        for kind in ("ANSWER", "DECISION", "RULING", "NACK"):
            index = build_ask_index(_records(
                _Msg("ask-1"), _Msg("reply-1", mtype=kind, reply_to="ask-1")))
            self.assertTrue(index["ask-1"].answered, f"{kind} did not resolve the ask")

    def test_lowercase_status_reply_is_not_admitted(self):
        index = build_ask_index(_records(
            _Msg("ask-1"), _Msg("reply-1", mtype="status", reply_to="ask-1")))
        self.assertFalse(index["ask-1"].answered)

    def test_check_silence_escalation_still_fires_on_a_status_reply(self):
        index = build_ask_index(_records(
            _Msg("ask-1", run="r-1"), _Msg("reply-1", mtype="STATUS", reply_to="ask-1")))
        ask = index["ask-1"]
        # An ACK/STATUS reply leaves the ask open, so the escalation is allowed
        # once the reply window has elapsed -- it must NOT refuse as "answered".
        check_silence_escalation(
            ask, now="2026-01-01T05:00:00Z", line="tell", recipient="worker", run="r-1",
            reply_within="3h")

    def test_check_silence_escalation_refuses_on_a_real_resolution(self):
        index = build_ask_index(_records(
            _Msg("ask-1", run="r-1"), _Msg("reply-1", mtype="DECISION", reply_to="ask-1")))
        with self.assertRaises(CommsError):
            check_silence_escalation(
                index["ask-1"], now="2026-01-01T05:00:00Z", line="tell",
                recipient="worker", run="r-1", reply_within="3h")


class ProductVsRecordsActivityTest(unittest.TestCase):
    """Fix 3: records churn is not material delivery."""

    def _health(self, *, state, at=NOW):
        observations = [Observation(Source.CHILD, at, Child.RUNNING)]
        if state == HealthState.ACTIVE:
            observations.append(Observation(Source.HEARTBEAT, at, "beating"))
        elif state == HealthState.QUIET:
            observations.append(Observation(Source.ROLE_WAIT, at, RoleWait.WAITING))
        return assess(observations, now=at)

    def test_product_and_records_kinds_are_disjoint_and_partition_material(self):
        self.assertFalse(set(PRODUCT_OUTPUT_KINDS) & set(RECORDS_OUTPUT_KINDS))
        self.assertTrue(set(PRODUCT_OUTPUT_KINDS) <= PROGRESS_OUTPUT_KINDS)
        self.assertFalse(set(RECORDS_OUTPUT_KINDS) & PROGRESS_OUTPUT_KINDS)

    def test_material_delta_ignores_records_and_counts_product(self):
        before = ProgressSample(NOW - HOUR, "worker", {"cards-ticked": 1, "stage-1-merges": 0})
        after = ProgressSample(NOW, "worker", {"cards-ticked": 5, "stage-1-merges": 1})
        self.assertEqual(material_delta(before, after), 1)
        self.assertEqual(records_delta(before, after), 4)

    def test_records_only_churn_is_stalled_chatter_not_active(self):
        health = self._health(state=HealthState.ACTIVE)
        samples = [ProgressSample(at=NOW - (2 - i) * HOUR, role="worker",
                                  counts={"cards-ticked": i, "status-posts": i})
                   for i in range(3)]
        verdict = assess_session_activity(health=health, progress=samples, now=NOW)
        self.assertEqual(verdict.state, ActivityState.STALLED_CHATTER)
        self.assertTrue(verdict.records_only_chatter)
        self.assertIn("records", verdict.reason)

    def test_real_product_delivery_is_active(self):
        health = self._health(state=HealthState.QUIET)
        samples = [ProgressSample(NOW - HOUR, "worker", {"stage-1-merges": 0}),
                   ProgressSample(NOW, "worker", {"stage-1-merges": 1})]
        verdict = assess_session_activity(health=health, progress=samples, now=NOW)
        self.assertEqual(verdict.state, ActivityState.ACTIVE)
        self.assertFalse(verdict.records_only_chatter)

    def test_session_activity_findings_reports_a_records_only_stall(self):
        health = self._health(state=HealthState.ACTIVE)
        samples = [ProgressSample(at=NOW - (2 - i) * HOUR, role="worker",
                                  counts={"cards-ticked": i})
                   for i in range(3)]
        findings = session_activity_findings([("worker:s-1", health, samples)], now=NOW,
                                             assess=assess_session_activity)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].signal, "no-output-delta")
        self.assertIn("records-only chatter", findings[0].observed)

    def test_session_activity_findings_is_empty_for_a_delivering_session(self):
        health = self._health(state=HealthState.QUIET)
        samples = [ProgressSample(NOW - HOUR, "worker", {"stage-1-merges": 0}),
                   ProgressSample(NOW, "worker", {"stage-1-merges": 1})]
        self.assertEqual(session_activity_findings([("worker:s-1", health, samples)],
                                                    now=NOW,
                                                    assess=assess_session_activity), [])


class InboxOrderingAndWiringTest(unittest.TestCase):
    """Fix 2: resolved rows dropped, overdue->oldest ordering, inbox_view wired."""

    def _row(self, mid, *, mtype="STATUS", state="unread", posted_at=None, due_at=None):
        from otto.packs.boards.comms_inbox import InboxRow
        return InboxRow(message_id=mid, message_type=mtype, sender="lead",
                        posted_at=posted_at, state=state, due_at=due_at)

    def test_overdue_rows_come_first_then_oldest_never_by_uuid(self):
        from datetime import datetime, timezone
        from otto.packs.boards.comms_inbox import render_inbox
        now = datetime(2026, 1, 2, tzinfo=timezone.utc)
        rows = [
            # A newer interrupt with a UUID that sorts before the older one.
            self._row("aaa-new", mtype="REQUEST", posted_at="2026-01-01T23:00:00Z"),
            self._row("zzz-old", mtype="REQUEST", posted_at="2026-01-01T01:00:00Z"),
        ]
        text = render_inbox(rows, board_url="https://x/176", now=now)
        self.assertLess(text.index("zzz-old"), text.index("aaa-new"))

    def test_overdue_rank_beats_age(self):
        from datetime import datetime, timezone
        from otto.packs.boards.comms_inbox import render_inbox
        now = datetime(2026, 1, 2, tzinfo=timezone.utc)
        rows = [
            self._row("m-fresh", mtype="REQUEST", posted_at="2026-01-01T23:59:00Z",
                      due_at="2026-01-02T02:00:00Z"),   # not yet due
            self._row("m-overdue", mtype="REQUEST", posted_at="2026-01-01T23:00:00Z",
                      due_at="2026-01-01T23:30:00Z"),   # overdue
        ]
        text = render_inbox(rows, board_url="https://x/176", now=now)
        self.assertLess(text.index("m-overdue"), text.index("m-fresh"))
        self.assertIn("⚠ OVERDUE", text)

    def test_a_resolution_typed_reply_drops_the_ask_and_inbox_view_projects(self):
        import tempfile
        from otto.packs.boards.comms_inbox import inbox_view, project_inbox
        from otto.hosts.base import BindingStore
        with tempfile.TemporaryDirectory() as tmp:
            store = BindingStore(Path(tmp))
            records = _records(_Msg("ask-1"), _Msg("ans-1", mtype="ANSWER", reply_to="ask-1"))
            rows = {row.message_id for row in project_inbox(
                records, store, role="worker", session="s-1", generation=1)}
            self.assertNotIn("ask-1", rows)  # the resolved ask is dropped
            self.assertIn("ans-1", rows)     # the answer is its own open message
            block = inbox_view(records, store, role="worker", session="s-1",
                               generation=1, board_url="https://x/176")
            self.assertIn("ans-1", block)
            self.assertNotIn("`ask-1`", block)

    def test_inbox_view_projects_open_mail(self):
        import tempfile
        from otto.packs.boards.comms_inbox import inbox_view
        from otto.hosts.base import BindingStore
        with tempfile.TemporaryDirectory() as tmp:
            store = BindingStore(Path(tmp))
            block = inbox_view(_records(_Msg("ask-1")), store, role="worker",
                               session="s-1", generation=1, board_url="https://x/176")
            self.assertIn("ask-1", block)
            self.assertIn("1 open message", block)


class ShrinkageTest(unittest.TestCase):
    """Fix 4: the pure diff analyzer flags only real shrink moves."""

    def _diff(self, body):
        return f"diff --git a/x b/x\n--- a/x\n+++ b/x\n{body}"

    def test_deleted_test_function_is_flagged(self):
        diff = ("diff --git a/tests/test_a.py b/tests/test_a.py\n"
                "--- a/tests/test_a.py\n+++ b/tests/test_a.py\n"
                "@@ -1,3 +1,1 @@\n"
                "-def test_removed():\n-    assert True\n def test_kept():\n")
        report = analyze_diff(diff)
        kinds = {f.kind for f in report.findings}
        self.assertIn("deleted-test-function", kinds)
        self.assertTrue(all(f.needs_reviewer and f.needs_ruling for f in report.findings))

    def test_added_skip_marker_is_flagged(self):
        diff = ("diff --git a/tests/test_b.py b/tests/test_b.py\n"
                "--- a/tests/test_b.py\n+++ b/tests/test_b.py\n"
                "@@ -1,1 +1,2 @@\n"
                "+@pytest.mark.skip(reason=\"flaky\")\n def test_x():\n")
        report = analyze_diff(diff)
        self.assertEqual([f.kind for f in report.findings], ["added-skip-marker"])

    def test_weakened_acceptance_criteria_is_flagged(self):
        diff = ("diff --git a/dev/projects/p/tasks.md b/dev/projects/p/tasks.md\n"
                "--- a/dev/projects/p/tasks.md\n+++ b/dev/projects/p/tasks.md\n"
                "@@ -1,2 +1,1 @@\n"
                "-[ ] AC1: the recovery path is proved end to end\n"
                " # Tasks\n")
        report = analyze_diff(diff)
        self.assertEqual([f.kind for f in report.findings],
                         ["weakened-acceptance-criteria"])

    def test_normal_edits_are_clean(self):
        # Adding a test, renaming prose in plan.md, adding a docstring line.
        diff = ("diff --git a/tests/test_c.py b/tests/test_c.py\n"
                "--- a/tests/test_c.py\n+++ b/tests/test_c.py\n"
                "@@ -1,1 +1,3 @@\n"
                " def test_existing():\n"
                "+def test_added():\n+    assert 1 == 1\n"
                "diff --git a/dev/projects/p/plan.md b/dev/projects/p/plan.md\n"
                "--- a/dev/projects/p/plan.md\n+++ b/dev/projects/p/plan.md\n"
                "@@ -1,1 +1,2 @@\n"
                " # Plan\n+just some refreshed prose about the release\n")
        report = analyze_diff(diff)
        self.assertTrue(report.clean, report.findings)
        self.assertIn("clean", render_report(report))

    def test_renamed_test_function_is_not_a_deletion(self):
        diff = ("diff --git a/tests/test_d.py b/tests/test_d.py\n"
                "--- a/tests/test_d.py\n+++ b/tests/test_d.py\n"
                "@@ -1,1 +1,1 @@\n"
                "-def test_old_name():\n+def test_new_name():\n")
        self.assertTrue(analyze_diff(diff).clean)

    def test_deleted_test_file_is_flagged(self):
        diff = ("diff --git a/tests/test_gone.py b/tests/test_gone.py\n"
                "deleted file mode 100644\n--- a/tests/test_gone.py\n+++ /dev/null\n"
                "@@ -1,2 +0,0 @@\n-def test_a():\n-    assert True\n")
        report = analyze_diff(diff)
        self.assertIn("deleted-test-file", {f.kind for f in report.findings})

    def test_reworded_prose_bullet_is_not_a_criterion(self):
        # A tasks.md/plan.md is full of ordinary bullets and numbered lists;
        # rewording one is a prose edit, never a weakened acceptance criterion.
        for old, new in (("- the comms R owner pin is cleared",
                          "- the comms R owner pin is now pending"),
                         ("* scope wording about the pack here",
                          "* scope wording about the pack revised"),
                         ("1. Ship SP-1 then SP-2 then SP-3",
                          "1. Ship SP-1 then SP-2 then SP-3 (reordered)")):
            diff = ("diff --git a/dev/projects/p/tasks.md b/dev/projects/p/tasks.md\n"
                    "--- a/dev/projects/p/tasks.md\n+++ b/dev/projects/p/tasks.md\n"
                    f"@@ -1,1 +1,1 @@\n-{old}\n+{new}\n")
            self.assertTrue(analyze_diff(diff).clean,
                            f"prose bullet flagged: {old!r}")

    def test_a_checkbox_criterion_removal_is_still_flagged(self):
        diff = ("diff --git a/dev/projects/p/tasks.md b/dev/projects/p/tasks.md\n"
                "--- a/dev/projects/p/tasks.md\n+++ b/dev/projects/p/tasks.md\n"
                "@@ -1,1 +1,1 @@\n"
                "-- [ ] AC1: the recovery path is proved end to end\n"
                "+ # Tasks\n")
        self.assertEqual([f.kind for f in analyze_diff(diff).findings],
                         ["weakened-acceptance-criteria"])


class AnswerPostedResolutionTest(unittest.TestCase):
    """Fix 1 (continued): ``comms resolve`` counts only a resolution-type reply."""

    def _patch_records(self, *messages):
        from otto import cli
        original = cli._comms_records
        cli._comms_records = lambda args: _records(*messages)
        self.addCleanup(lambda: setattr(cli, "_comms_records", original))

    def test_a_non_resolution_reply_never_answers_the_ask(self):
        from otto import cli
        for kind in ("ACK", "NOTE", "STATUS"):
            self._patch_records(_Msg("ask-1"),
                                _Msg("reply-1", mtype=kind, reply_to="ask-1"))
            self.assertFalse(cli._answer_posted(None, "reply-1"),
                             f"{kind} counted as an answer")

    def test_a_resolution_type_reply_answers_the_ask(self):
        from otto import cli
        for kind in ("ANSWER", "DECISION", "RULING", "NACK"):
            self._patch_records(_Msg("ask-1"),
                                _Msg("reply-1", mtype=kind, reply_to="ask-1"))
            self.assertTrue(cli._answer_posted(None, "reply-1"),
                            f"{kind} not counted as an answer")

    def test_an_absent_reply_id_is_not_an_answer(self):
        from otto import cli
        self._patch_records(_Msg("ask-1"))
        self.assertFalse(cli._answer_posted(None, "missing"))


class AuthoredCheckinEvidenceTest(unittest.TestCase):
    """BC-3: a handled ask is a delta, and the evidence adds no second reader."""

    def _pulse(self, *, ack="none", blocked=0, evidence=""):
        return (render_checkin(state="ok", slot="s@2026-12-22T18:00Z", did=0, blocked=blocked,
                              ack=ack, next_at="2026-12-22T19:00Z")
                + "\nWRONG: none\n" + evidence + "\n")

    def test_the_one_check_in_reader_reads_the_evidence_lines(self):
        body = self._pulse(blocked=1, evidence="ask: 7889332493")
        self.assertEqual(parse_evidence(body)["ask"], ["7889332493"])
        self.assertEqual(parse_pulse(body)["blockers"], ("7889332493",))

    def test_a_pulse_that_handled_an_ask_is_never_silent(self):
        previous = parse_pulse(self._pulse())
        self.assertTrue(is_unchanged(previous, parse_pulse(self._pulse())))
        self.assertFalse(is_unchanged(previous, parse_pulse(self._pulse(ack="7889332493"))))
        named = parse_pulse(self._pulse(blocked=1, evidence="ask: 7889332493"))
        self.assertFalse(is_unchanged(previous, named))

    def test_a_check_in_is_never_read_as_an_ask_by_the_one_outstanding_view(self):
        # The evidence lines add no second reader: OC-3's index still reads one
        # record per message, and an ``ask:`` line never resolves or opens one.
        records = _records(_Msg("checkin-1", mtype="STATUS", reply_to=None,
                                body=self._pulse(blocked=1, evidence="ask: 7889332493")))
        index = build_ask_index(records)
        self.assertEqual(list(index), ["checkin-1"])
        self.assertFalse(index["checkin-1"].answered)


class DueAtDerivationTest(unittest.TestCase):
    """Fix 2 (continued): the ask's own ``reply_within`` populates ``due_at``."""

    def _store(self):
        import tempfile
        from otto.hosts.base import BindingStore
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return BindingStore(Path(tmp.name))

    def test_due_at_is_the_ask_own_declared_deadline(self):
        from otto.packs.boards.comms_inbox import project_inbox
        rows = project_inbox(_records(_Msg("ask-1", body="@line: ask\n@interrupt: interrupt\nx")),
                             self._store(), role="worker", session="s-1", generation=1,
                             reply_windows={"ask": "3h"})
        self.assertEqual(rows[0].due_at, "2026-01-01T03:00:00Z")

    def test_no_window_or_unknown_line_leaves_due_at_none(self):
        from otto.packs.boards.comms_inbox import project_inbox
        for windows in ({}, {"other": "3h"}):
            rows = project_inbox(_records(_Msg("ask-1")), self._store(),
                                 role="worker", session="s-1", generation=1,
                                 reply_windows=windows)
            self.assertIsNone(rows[0].due_at)

    def test_declared_deadline_escalates_rather_than_the_stale_window(self):
        from datetime import datetime, timezone
        from otto.packs.boards.comms_inbox import project_inbox, render_inbox
        rows = project_inbox(_records(_Msg("ask-1", body="@line: ask\n@interrupt: interrupt\nx")),
                             self._store(), role="worker", session="s-1", generation=1,
                             reply_windows={"ask": "3h"})
        # 2h after the post: inside the declared 3h window (and inside the 4h
        # stale window), so it is not yet overdue.
        early = render_inbox(rows, board_url="x#1",
                             now=datetime(2026, 1, 1, 2, 0, tzinfo=timezone.utc))
        self.assertNotIn("OVERDUE", early)
        # 4h after the post: past the declared 3h deadline, so it escalates.
        late = render_inbox(rows, board_url="x#1",
                            now=datetime(2026, 1, 1, 4, 0, tzinfo=timezone.utc))
        self.assertIn("OVERDUE", late)
        self.assertIn("2026-01-01T03:00:00Z", late)


if __name__ == "__main__":
    unittest.main()
