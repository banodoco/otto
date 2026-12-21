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
    CorrespondenceError, Line, Recipient, guarded_resolutions, outstanding,
    render_outstanding, resolve_line)
from otto.health import ObservedMessage, health_settings
from otto.ids import SourceLocation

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


class LineResolutionTests(unittest.TestCase):
    """OC-4: resolve a purpose to a relative recipient and destination.

    Derivation is preferred; a declared line breaks a genuine tie only. The
    focused proof is that two campaigns with the same approver role resolve
    independently, removing the line restores prior behaviour, and ambiguity,
    cycles and authority widening each fail with the responsible source named.
    """

    # One declaration, resolved against two different campaign scopes.
    APPROVE = Line(purpose="approve", recipient="approver", destination="campaign",
                   forms=("REQUEST",),
                   source=SourceLocation("templates/campaign/README.md", 12))

    def _campaign(self, board):
        return {"role": "editor", "board": board,
                "boards": {"campaign": board}, "governs": (board,)}

    def test_two_campaigns_with_same_approver_role_resolve_independently(self):
        a = resolve_line("approve", scope=self._campaign("campaign-a"),
                         declared=[self.APPROVE])
        b = resolve_line("approve", scope=self._campaign("campaign-b"),
                         declared=[self.APPROVE])
        self.assertEqual(a.recipient, b.recipient)
        self.assertEqual(a.recipient, "approver")
        self.assertEqual(a.destination, "campaign-a")
        self.assertEqual(b.destination, "campaign-b")
        self.assertEqual(a.via, "declared")

    def test_removing_the_line_restores_prior_behaviour(self):
        scope = {"role": "lead", "board": "preview",
                 "boards": {"own": "preview"}, "governs": ("preview",)}
        self.assertIsNone(resolve_line("report", scope=scope))
        self.assertIsNone(resolve_line("report", scope=scope, declared=[]))

    def test_unambiguous_derivation_needs_no_declared_line(self):
        scope = {"role": "manager", "board": "preview",
                 "roles": {"parent": "lead"}, "boards": {"own": "preview"},
                 "governs": ("preview",)}
        derived = [Recipient(recipient="parent", destination="own",
                             source=SourceLocation("roster.md", 4))]
        resolved = resolve_line("report", scope=scope, candidates=derived)
        self.assertEqual((resolved.recipient, resolved.destination, resolved.via),
                         ("lead", "preview", "derived"))
        # A declared line is ignored while the derivation stays unambiguous.
        other = Line(purpose="report", recipient="owner", destination="own",
                     source=SourceLocation("template.md", 3))
        self.assertEqual(resolve_line("report", scope=scope, candidates=derived,
                                      declared=[other]).to_dict(),
                         resolved.to_dict())

    def _rights_scope(self):
        return {"role": "editor", "board": "piece",
                "roles": {"peer:rights": "rights-lead"},
                "boards": {"shared": "rights"}, "governs": ("piece", "rights")}

    def test_ambiguous_derivation_names_its_sources(self):
        candidates = [Recipient("peer:rights", "shared", source=SourceLocation("a.md", 3)),
                      Recipient("owner", "shared", source=SourceLocation("b.md", 7))]
        with self.assertRaises(CorrespondenceError) as caught:
            resolve_line("exception", scope=self._rights_scope(), candidates=candidates)
        self.assertIn("a.md:3", str(caught.exception))
        self.assertIn("b.md:7", str(caught.exception))

    def test_a_declared_line_breaks_a_genuine_tie(self):
        candidates = [Recipient("peer:rights", "shared", source=SourceLocation("a.md", 3)),
                      Recipient("owner", "shared", source=SourceLocation("b.md", 7))]
        pick = Line(purpose="exception", recipient="owner", destination="shared",
                    source=SourceLocation("template.md", 20))
        resolved = resolve_line("exception", scope=self._rights_scope(),
                                candidates=candidates, declared=[pick])
        self.assertEqual((resolved.recipient, resolved.via), ("owner", "declared"))

    def test_self_escalation_cycle_is_refused(self):
        scope = {"role": "editor", "board": "piece",
                 "boards": {"own": "piece"}, "governs": ("piece",)}
        candidates = [Recipient("self", "own", source=SourceLocation("x.md", 2))]
        with self.assertRaises(CorrespondenceError) as caught:
            resolve_line("ask", scope=scope, candidates=candidates)
        self.assertIn("escalate to the sender", str(caught.exception))
        self.assertIn("x.md:2", str(caught.exception))

    def test_widening_authority_is_refused(self):
        scope = {"role": "editor", "board": "piece", "governs": ("piece",)}
        candidates = [Recipient("owner", "owner-board",
                                source=SourceLocation("y.md", 9))]
        with self.assertRaises(CorrespondenceError) as caught:
            resolve_line("ask", scope=scope, candidates=candidates)
        self.assertIn("outside the sender's governed boards", str(caught.exception))
        self.assertIn("y.md:9", str(caught.exception))

    def test_unknown_relative_term_names_its_source(self):
        scope = {"role": "editor", "board": "piece",
                 "boards": {"shared": "rights"}, "governs": ("rights",)}
        candidates = [Recipient("peer:unknown", "shared",
                                source=SourceLocation("z.md", 1))]
        with self.assertRaises(CorrespondenceError) as caught:
            resolve_line("coordinate", scope=scope, candidates=candidates)
        self.assertIn("unknown recipient", str(caught.exception))
        self.assertIn("z.md:1", str(caught.exception))

    def test_explicit_empty_governs_fails_closed(self):
        scope = {"role": "editor", "board": "piece",
                 "boards": {"own": "piece"}, "governs": ()}
        candidates = [Recipient("owner", "own", source=SourceLocation("w.md", 5))]
        with self.assertRaises(CorrespondenceError) as caught:
            resolve_line("report", scope=scope, candidates=candidates)
        self.assertIn("outside the sender's governed boards", str(caught.exception))
        self.assertIn("w.md:5", str(caught.exception))

    def test_unmapped_reserved_terms_are_refused(self):
        scope = {"role": "editor", "board": "piece", "governs": ("piece",)}
        with self.assertRaises(CorrespondenceError) as caught:
            resolve_line("report", scope=scope,
                         candidates=[Recipient("parent", "piece",
                                               source=SourceLocation("r.md", 8))])
        self.assertIn("unknown recipient 'parent'", str(caught.exception))
        self.assertIn("r.md:8", str(caught.exception))
        with self.assertRaises(CorrespondenceError) as caught:
            resolve_line("report", scope=scope,
                         candidates=[Recipient("owner", "campaign",
                                               source=SourceLocation("d.md", 9))])
        self.assertIn("unknown destination rule 'campaign'", str(caught.exception))
        self.assertIn("d.md:9", str(caught.exception))

    def test_unknown_purpose_is_refused(self):
        with self.assertRaises(CorrespondenceError):
            resolve_line("publish", scope={"role": "editor"}, declared=[self.APPROVE])


class SafeResponseTests(unittest.TestCase):
    """OC-5: make a safe response easy.

    The reader links the summary from the existing brief and the check-in
    procedure and leaves the send to the existing checked post, so no new
    command is added. The focused proof is that a draft references the
    original, a row whose exact session no longer holds custody is flagged
    rather than silently retargeted, and the send form still refuses to retry
    an unknown outcome under a fresh id.
    """

    def test_the_brief_links_the_read_view(self):
        from otto.runtime.brief import DEFAULT_COMMANDS
        self.assertIn("otto board outstanding", DEFAULT_COMMANDS["outstanding"])

    def test_the_envelope_renders_the_outstanding_link(self):
        from otto.runtime.brief import _render_layer_envelope
        text = _render_layer_envelope(
            role="orchestrator", route="N", worktree="w", branch="b",
            repo_dir=None, base_sha="deadbeef", standing_grant=None,
            lead_board="banodoco/otto#174", rulings=[], board="banodoco/otto#176",
            lane="boards-and-hosts", model="m")
        self.assertIn("otto board outstanding banodoco/otto#176", text)

    def test_a_row_references_the_original(self):
        ask = obs(msg("delivery-1", frm="manager", to="lead"), 101, when(1))
        report = outstanding([ask], health_settings(), role="lead",
                             run="delivery", now=NOW)
        row = rows_by_group(report, "needs-reply")[0]
        # A draft is addressed back to the original: its stable id and link.
        self.assertEqual(row["message_id"], "delivery-1")
        self.assertEqual(row["next_actor"], "lead")
        self.assertTrue(row["root_ref"])

    def test_a_changed_exact_session_is_flagged_not_retargeted(self):
        ask = obs(msg("delivery-1", frm="manager", to="lead", to_session="lead-1"),
                  101, when(1))
        report = outstanding([ask], health_settings(), role="lead",
                             session="lead-2", run="delivery", now=NOW)
        row = rows_by_group(report, "needs-reply")[0]
        self.assertIn("lead-1", row["reason_open"])
        self.assertIn("handoff", row["reason_open"])

    def test_the_checked_post_documents_the_unknown_outcome_rule(self):
        import contextlib
        out, err = io.StringIO(), io.StringIO()
        with self.assertRaises(SystemExit), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            main(["board", "post", "--help"])
        self.assertIn("Never change message_id to retry an unknown outcome",
                      out.getvalue() + err.getvalue())


if __name__ == "__main__":
    unittest.main()
