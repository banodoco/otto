"""OC-3: read-only outstanding-mail view for one assignment.

Each focused-proof case is exercised here: a shared root read through two
subscriptions counts once, an old open question survives rollover, and a
missing page, wrong run, changed author evidence or rejected guarded reply
each prevent a false all-clear. The reader composes the existing health
reader and an optional dispatch snapshot and posts nothing.
"""

import io
import json
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

from otto.boards import ACTIONABLE, BoardMessage
from otto.cli import main
from otto.correspondence import (
    CorrespondenceError, guarded_resolutions, outstanding, render_outstanding)
from otto.health import ObservedMessage, health_settings

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


def msg(message_id, *, frm="manager", frm_session=None, to="lead",
        to_session=None, kind="REQUEST", reply_to=None, body="", run="delivery"):
    return BoardMessage(run, message_id, frm, to, kind, reply_to, body,
                        from_session=frm_session, to_session=to_session)


def obs(message, comment_id, when, *, segment=90, author=None,
        classification="fixture"):
    return ObservedMessage(
        message=message, comment_id=comment_id, segment_issue=segment,
        observed_at=when, author=author, classification=classification,
        body=message.body if message else "")


def when(hour, day=17):
    return datetime(2026, 12, day, hour, tzinfo=timezone.utc)


def rows_by_group(report, group):
    return [r for r in report["rows"] if r["group"] == group]


class SharedRootTests(unittest.TestCase):
    def test_same_root_from_two_subscriptions_counts_once(self):
        ask = obs(msg("delivery-1"), 101, when(1))
        # A parent and a peer board each carry the same logical message.
        report = outstanding([ask, ask], health_settings(), role="lead",
                             run="delivery", now=NOW)
        self.assertEqual(len(rows_by_group(report, "needs-reply")), 1)

    def test_ask_the_reader_sent_is_waiting_not_needs_reply(self):
        ask = obs(msg("delivery-9", frm="lead", to="manager"), 110, when(1))
        report = outstanding([ask], health_settings(), role="lead",
                             run="delivery", now=NOW)
        self.assertEqual(rows_by_group(report, "needs-reply"), [])
        waiting = rows_by_group(report, "waiting")
        self.assertEqual([r["message_id"] for r in waiting], ["delivery-9"])


class RolloverTests(unittest.TestCase):
    def test_old_open_question_survives_rollover(self):
        # The ask is on segment 90; ten newer comments and a STATUS roll the
        # board forward to segment 91 and beyond. It must still be reported.
        ask = obs(msg("delivery-1"), 101, when(1), segment=90)
        status = obs(msg("delivery-2", frm="lead", frm_session="lead-1",
                         to="manager", kind="STATUS", reply_to="delivery-1"),
                     102, when(2), segment=91)
        newer = [obs(msg(f"noise-{i}", frm="peer", to="peer"), 200 + i,
                     when(3, day=18), segment=92) for i in range(10)]
        report = outstanding([ask, status, *newer], health_settings(),
                             role="lead", run="delivery", now=NOW)
        self.assertEqual([r["message_id"] for r in rows_by_group(report, "needs-reply")],
                         ["delivery-1"])
        # The original link (segment 90, comment 101) is preserved.
        self.assertEqual(rows_by_group(report, "needs-reply")[0]["root_ref"],
                         "issue 90 comment 101")

    def test_a_declared_answer_clears_the_ask(self):
        ask = obs(msg("delivery-1"), 101, when(1))
        answer = obs(msg("delivery-3", frm="lead", frm_session="lead-1", to="manager",
                         to_session="manager-1", kind="DECISION",
                         reply_to="delivery-1"), 103, when(3), segment=91)
        report = outstanding([ask, answer], health_settings(), role="lead",
                             run="delivery", now=NOW)
        self.assertEqual(report["rows"], [])
        self.assertTrue(report["all_clear"])

    def test_status_progress_does_not_clear_the_ask(self):
        ask = obs(msg("delivery-1"), 101, when(1))
        status = obs(msg("delivery-2", frm="lead", frm_session="lead-1",
                         to="manager", kind="STATUS", reply_to="delivery-1"),
                     102, when(2), segment=91)
        report = outstanding([ask, status], health_settings(), role="lead",
                             run="delivery", now=NOW)
        self.assertEqual(len(rows_by_group(report, "needs-reply")), 1)


class CoverageTests(unittest.TestCase):
    def test_missing_page_prevents_all_clear(self):
        report = outstanding([], health_settings(), role="lead", run="delivery",
                             now=NOW, missing_sources=["parent-board"])
        self.assertEqual(report["coverage"], "partial")
        self.assertFalse(report["all_clear"])
        self.assertTrue(any("parent-board" in n for n in report["notes"]))

    def test_wrong_run_prevents_all_clear(self):
        other = obs(msg("delivery-1", run="other"), 101, when(1))
        report = outstanding([other], health_settings(), role="lead",
                             run="delivery", now=NOW)
        self.assertEqual(report["rows"], [])
        self.assertEqual(report["coverage"], "partial")
        self.assertFalse(report["all_clear"])
        self.assertTrue(any("no observations for run" in n for n in report["notes"]))

    def test_changed_author_evidence_prevents_all_clear(self):
        ask = obs(msg("delivery-1"), 101, when(1), classification=ACTIONABLE,
                  author=None)
        report = outstanding([ask], health_settings(), role="lead", run="delivery",
                             now=NOW)
        row = rows_by_group(report, "needs-reply")[0]
        self.assertFalse(row["verified"])
        self.assertEqual(report["coverage"], "partial")
        self.assertFalse(report["all_clear"])


class GuardedThreadTests(unittest.TestCase):
    def _snapshot(self, state):
        return {"guarded": {"delivery|delivery-1": {"state": state,
                                                    "authority": "lead",
                                                    "coverage": "complete"}}}

    def test_rejected_guarded_reply_keeps_the_ask_open(self):
        ask = obs(msg("delivery-1"), 101, when(1))
        # Health reads an answer, but the guarded thread is not settled.
        answer = obs(msg("delivery-3", frm="lead", frm_session="lead-1", to="manager",
                         to_session="manager-1", kind="DECISION",
                         reply_to="delivery-1"), 103, when(3), segment=91)
        report = outstanding([ask, answer], health_settings(), role="lead",
                             run="delivery", now=NOW,
                             snapshot=self._snapshot("open"))
        self.assertEqual(len(rows_by_group(report, "needs-reply")), 1)
        self.assertTrue(rows_by_group(report, "needs-reply")[0]["guarded"])
        self.assertEqual(len(report["discrepancies"]), 1)
        self.assertFalse(report["all_clear"])

    def test_dispatch_resolution_is_authoritative(self):
        ask = obs(msg("delivery-1"), 101, when(1))
        report = outstanding([ask], health_settings(), role="lead", run="delivery",
                             now=NOW, snapshot=self._snapshot("resolved"))
        self.assertEqual(report["rows"], [])
        self.assertTrue(report["all_clear"])

    def test_guarded_resolutions_accepts_dataclass_and_mapping(self):
        class Signal:
            def __init__(self):
                self.opening_event = type("E", (), {"run": "delivery"})()
                self.subject = type("S", (), {"event_id": "delivery-1"})()
                self.resolution = None
                self.resolution_authority = None
                self.coverage = "complete"

        class Snap:
            scope_signals = (Signal(),)

        self.assertEqual(guarded_resolutions(Snap())["delivery", "delivery-1"]["state"],
                         "open")
        self.assertEqual(
            guarded_resolutions(self._snapshot("resolved"))[("delivery", "delivery-1")]["state"],
            "resolved")


class ReportTests(unittest.TestCase):
    def test_subscribed_report_appears_last(self):
        report_msg = obs(msg("delivery-7", frm="manager", to="lead", kind="STATUS"),
                         107, when(1))
        report = outstanding([report_msg], health_settings(), role="lead",
                             run="delivery", now=NOW)
        self.assertEqual([r["message_id"] for r in rows_by_group(report, "reports")],
                         ["delivery-7"])
        self.assertTrue(render_outstanding(report).startswith("outstanding (lead"))


class CommandTests(unittest.TestCase):
    FIXTURE = (Path(__file__).resolve().parent.parent / "dev" / "projects"
               / "organisational-communication" / "evidence" / "delivery.json")

    def test_missing_role_is_refused(self):
        with self.assertRaises(CorrespondenceError):
            outstanding([], health_settings(), role="", run="delivery", now=NOW)

    def test_cli_reports_the_open_delivery_ask(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["--root", str(self.FIXTURE.parents[3]),
                         "board", "outstanding", "--fixture", str(self.FIXTURE),
                         "--run", "delivery", "--to", "lead", "--now",
                         "2026-12-19T12:00:00Z", "--json"])
        self.assertEqual(code, 1)
        payload = json.loads(out.getvalue())
        self.assertEqual([r["message_id"] for r in payload["rows"]
                          if r["group"] == "needs-reply"], ["delivery-1"])

    def test_cli_campaign_is_all_clear(self):
        campaign = self.FIXTURE.with_name("campaign.json")
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["--root", str(self.FIXTURE.parents[3]),
                         "board", "outstanding", "--fixture", str(campaign),
                         "--run", "campaign", "--to", "approver", "--now",
                         "2026-12-19T12:00:00Z", "--json"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out.getvalue())["all_clear"])


if __name__ == "__main__":
    unittest.main()
