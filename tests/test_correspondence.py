"""OC-3: read-only outstanding-mail view for one assignment.

Each focused-proof case is exercised here: a shared root read through two
subscriptions counts once, an old open question survives rollover, and a
missing page, wrong run, changed author evidence or rejected guarded reply
each prevent a false all-clear. The reader composes the existing health
reader and an optional dispatch snapshot and posts nothing.
"""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from otto import effects
from otto.packs.boards import boards
from otto.packs.boards.boards import ACTIONABLE, BoardMessage, ConditionalBoardReader, FetchResult
from otto.cli import main
from otto.packs.boards.correspondence import REROUTED, CorrespondenceError, Line, Recipient, guarded_resolutions, held_checkins, message_semantics, outstanding, render_directory, render_outstanding, reroute_chain, rerouted_entries, resolve_line, role_directory
from otto.packs.boards.health import ObservedMessage, collect_from_board, health_settings
from otto.ids import SourceLocation
from tests.dev_candidate import candidate_dev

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


@dataclass(frozen=True)
class _ReroutedObservation(ObservedMessage):
    """An ``ObservedMessage`` carrying the observed delivery ``status``."""

    status: str | None = None


def rerouted_obs(message, comment_id, when, *, status=REROUTED, segment=90):
    return _ReroutedObservation(
        message=message, comment_id=comment_id, segment_issue=segment,
        observed_at=when, body=message.body if message else "", status=status)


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

    def test_to_session_all_ask_is_cleared_by_concrete_session_answer(self):
        ask = obs(msg("delivery-all-1", frm="contributor",
                      frm_session="contrib-1", to="lead", to_session="all"),
                  101, when(1))
        open_report = outstanding([ask], health_settings(), role="lead",
                                  session="lead-1", run="delivery", now=NOW)
        self.assertEqual(len(rows_by_group(open_report, "needs-reply")), 1)
        self.assertNotIn("exact session all",
                         rows_by_group(open_report, "needs-reply")[0]["reason_open"])
        answer = obs(msg("delivery-all-2", frm="lead", frm_session="lead-1",
                         to="contributor", to_session="contrib-1",
                         kind="DECISION", reply_to="delivery-all-1"),
                     102, when(2))
        report = outstanding([ask, answer], health_settings(), role="lead",
                             session="lead-1", run="delivery", now=NOW)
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

    def test_answer_and_ruling_types_clear_ask_by_message_id_or_comment_id(self):
        # Workspace ANSWER replying by comment_id with exact to_session clears.
        ask = obs(msg("req-8134083372", frm="release-19-lead",
                      frm_session="i-lead", to="molten-workspace-orchestrator",
                      to_session="i-molten"), 8134083372, when(1))
        answer = obs(msg("ans-1", frm="molten-workspace-orchestrator",
                         frm_session="i-molten", to="release-19-lead",
                         to_session="i-lead", kind="ANSWER",
                         reply_to="8134083372"), 8230634367, when(2))
        report = outstanding([ask, answer], health_settings(),
                             role="molten-workspace-orchestrator",
                             session="i-molten", run="delivery", now=NOW)
        self.assertEqual(report["rows"], [])
        self.assertTrue(report["all_clear"])

        # ANSWER addressed back to original from_role with to_session="all" clears.
        owner_ask = obs(msg("req-8190826339", frm="owner",
                            frm_session="peteromallet",
                            to="molten-workspace-orchestrator",
                            to_session="i-molten"), 8190826339, when(1))
        owner_ans = obs(msg("ans-2", frm="molten-workspace-orchestrator",
                            frm_session="i-molten", to="owner",
                            to_session="all", kind="ANSWER",
                            reply_to="8190826339"), 8194147677, when(2))
        report = outstanding([owner_ask, owner_ans], health_settings(),
                             role="molten-workspace-orchestrator",
                             session="i-molten", run="delivery", now=NOW)
        self.assertEqual(report["rows"], [])
        self.assertTrue(report["all_clear"])

        # RULING replying by message_id clears.
        ruling = obs(msg("rul-1", frm="molten-workspace-orchestrator",
                         frm_session="i-molten", to="release-19-lead",
                         to_session="i-lead", kind="RULING",
                         reply_to="req-8134083372"), 8230634368, when(2))
        report = outstanding([ask, ruling], health_settings(),
                             role="molten-workspace-orchestrator",
                             session="i-molten", run="delivery", now=NOW)
        self.assertEqual(report["rows"], [])
        self.assertTrue(report["all_clear"])

        # Negative witnesses: STATUS by comment_id and ANSWER to wrong concrete
        # session still leave the ask open.
        status = obs(msg("st-1", frm="molten-workspace-orchestrator",
                         frm_session="i-molten", to="release-19-lead",
                         to_session="i-lead", kind="STATUS",
                         reply_to="8134083372"), 8230634369, when(2))
        wrong_sess = obs(msg("ans-wrong", frm="molten-workspace-orchestrator",
                             frm_session="i-molten", to="release-19-lead",
                             to_session="i-other", kind="ANSWER",
                             reply_to="8134083372"), 8230634370, when(2))
        report = outstanding([ask, status, wrong_sess], health_settings(),
                             role="molten-workspace-orchestrator",
                             session="i-molten", run="delivery", now=NOW)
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

    def _object_snapshot(self, *, event_id, native, resolution=None):
        return {"scope_signals": [{
            "subject": {"event_id": event_id},
            "opening_event": {"run": "delivery",
                              "evidence": {"native": native}},
            "resolution": resolution, "resolution_authority": None,
            "coverage": "complete"}]}

    def test_distinct_ids_still_hold_the_guarded_ask(self):
        # R finding 3: the dispatch ``subject.event_id`` (``evt-7f3``) is a
        # different ID system from the board ``message_id`` (``delivery-1``); the
        # guard joins through the explicit native evidence reference, never by
        # assuming the two coincide.
        ask = obs(msg("delivery-1"), 101, when(1))
        answer = obs(msg("delivery-3", frm="lead", frm_session="lead-1", to="manager",
                         to_session="manager-1", kind="DECISION",
                         reply_to="delivery-1"), 103, when(3), segment=91)
        snapshot = self._object_snapshot(
            event_id="evt-7f3",
            native={"repository": "banodoco/otto", "issue": 90, "comment": 101})
        report = outstanding([ask, answer], health_settings(), role="lead",
                             run="delivery", now=NOW, snapshot=snapshot)
        self.assertEqual(len(rows_by_group(report, "needs-reply")), 1)
        self.assertEqual(len(report["discrepancies"]), 1)
        self.assertFalse(report["all_clear"])

    def test_object_form_resolution_is_authoritative(self):
        ask = obs(msg("delivery-1"), 101, when(1))
        snapshot = self._object_snapshot(
            event_id="evt-7f3",
            native={"repository": "banodoco/otto", "issue": 90, "comment": 101},
            resolution={"event_id": "evt-resolved"})
        report = outstanding([ask], health_settings(), role="lead", run="delivery",
                             now=NOW, snapshot=snapshot)
        self.assertEqual(report["rows"], [])
        self.assertTrue(report["all_clear"])

    def test_guarded_resolutions_joins_by_evidence_not_subject_id(self):
        class Signal:
            def __init__(self):
                self.opening_event = type("E", (), {
                    "run": "delivery",
                    "evidence": type("V", (), {"native": type("N", (), {
                        "repository": "banodoco/otto", "issue": 90,
                        "comment": 101})()})(),
                })()
                self.subject = type("S", (), {"event_id": "evt-7f3"})()
                self.resolution = None
                self.resolution_authority = None
                self.coverage = "complete"

        index = guarded_resolutions(type("Snap", (), {"scope_signals": (Signal(),)})())
        self.assertEqual(index[("delivery", "native", 90, 101)]["state"], "open")
        self.assertEqual(index.unmapped, ())

    def test_guarded_resolutions_holds_when_the_mapping_is_unavailable(self):
        class Signal:
            opening_event = type("E", (), {"run": "delivery"})()
            subject = type("S", (), {"event_id": "evt-7f3"})()
            resolution = None
            resolution_authority = None
            coverage = "complete"

        index = guarded_resolutions(type("Snap", (), {"scope_signals": (Signal(),)})())
        self.assertEqual(dict(index), {})
        self.assertEqual(len(index.unmapped), 1)

    def test_an_unmapped_guard_holds_even_a_health_answered_ask(self):
        # Health would clear this ask, but the snapshot guards a subject it cannot
        # align to a board thread: the reader must hold, never all-clear.
        ask = obs(msg("delivery-1"), 101, when(1))
        answer = obs(msg("delivery-3", frm="lead", frm_session="lead-1", to="manager",
                         to_session="manager-1", kind="DECISION",
                         reply_to="delivery-1"), 103, when(3), segment=91)
        snapshot = {"scope_signals": [{"subject": {"event_id": "evt-7f3"},
                                       "opening_event": {"run": "delivery"}}]}
        report = outstanding([ask, answer], health_settings(), role="lead",
                             run="delivery", now=NOW, snapshot=snapshot)
        self.assertEqual(report["coverage"], "partial")
        self.assertTrue(any("no evidence mapping" in n for n in report["notes"]))
        self.assertEqual(len(report["discrepancies"]), 1)
        self.assertFalse(report["all_clear"])

    def test_flat_map_is_the_callers_declared_board_identity(self):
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


class WorkspaceRootTests(unittest.TestCase):
    """RM#22/8296591248: ``--root`` must name an existing workspace.

    Reading a root that is not a directory as if it declared no board types of its
    own silently drops the types a workspace declares (``ANSWER`` among them), so a
    settled assignment reads as still owing a reply. The reader refuses by name
    instead, and a workspace that does declare the type settles the same fixture.
    """

    ASK = ("run: campaign\nmessage_id: campaign-1\nfrom: editor\n"
           "from_session: editor-1\nto: approver\nto_session: approver-1\n"
           "type: REQUEST\nreply_to: none\n\nMay we publish the crop on Friday?\n")
    ANSWER = ("run: campaign\nmessage_id: campaign-2\nfrom: approver\n"
              "from_session: approver-1\nto: editor\nto_session: editor-1\n"
              "type: ANSWER\nreply_to: campaign-1\n\n"
              "Friday is approved for the licensed square crop only.\n")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.fixture = self.temp / "campaign.json"
        self.fixture.write_text(json.dumps([
            {"segment_issue": 90, "comment_id": 101,
             "observed_at": "2026-12-17T01:00:00Z", "message": self.ASK},
            {"segment_issue": 91, "comment_id": 102,
             "observed_at": "2026-12-17T03:00:00Z", "message": self.ANSWER}]))

    def _workspace(self, declaration):
        root = self.temp / "ws"
        root.mkdir()
        (root / "otto.toml").write_text(declaration, encoding="utf-8")
        return root

    def run_command(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_a_declared_answer_type_settles_the_ask_the_fixture_shows(self):
        root = self._workspace('[boards.types]\nANSWER = "A guarded dispatch answer."\n')
        code, out, _ = self.run_command(
            ["--root", str(root), "board", "outstanding", "--fixture", str(self.fixture),
             "--run", "campaign", "--to", "approver", "--now", "2026-12-19T12:00:00Z",
             "--json"])
        report = json.loads(out)
        self.assertEqual((code, report["coverage"], report["counts"]["needs-reply"],
                          report["all_clear"]), (0, "complete", 0, True))

    def test_a_root_that_is_not_a_directory_is_refused_by_name(self):
        missing = self.temp / "ws" / "dev"
        code, out, err = self.run_command(
            ["--root", str(missing), "board", "outstanding", "--fixture", str(self.fixture),
             "--run", "campaign", "--to", "approver", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertEqual(err.strip(),
                         f"workspace root is not an existing directory: {missing}")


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


REPO = "example/board-repo"


class _FakeResponse:
    def __init__(self, status, payload):
        self.status = status
        self._payload = json.dumps(payload).encode()

    def read(self):
        return self._payload


class CheckedPostTests(unittest.TestCase):
    """OC-5: the safe response is the real checked board post.

    A draft is formed from the read view and sent through the existing
    ``otto board post`` form over a fake GitHub REST transport and a durable
    send store, so the proof is the send itself rather than its ``--help``.
    An unknown outcome is refused a retry under a changed payload and is
    recovered by ``reconcile`` without a second post; a due check-in posts
    once and is read back by the parent under the same reference.
    """

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.store_path = self.root / "shared-send.sqlite"
        self.comments = []
        self.calls = []
        self.next_comment = 500
        self.lose_comment = False
        env = patch.dict(os.environ, {
            "OTTO_BOARD_SEND_STORE": str(self.store_path),
            "OTTO_BOARD_POSTER": "fixture-poster",
            "GH_TOKEN": "fixture-token"})
        env.start()
        self.addCleanup(env.stop)
        transport = patch.object(effects.http.client, "HTTPSConnection",
                                 side_effect=self._connection)
        transport.start()
        self.addCleanup(transport.stop)

    # -- the fake GitHub REST transport the checked post writes through -------
    def _connection(self, host, timeout):
        test = self

        class HTTPS:
            def request(self, method, endpoint, body=None, headers=None):
                status, payload = test._respond(
                    method, endpoint, json.loads(body) if body is not None else None)
                self._response = _FakeResponse(status, payload)

            def getresponse(self):
                return self._response

            def close(self):
                pass

        return HTTPS()

    def _issue(self):
        return {"number": 7, "id": 9007, "body": "Board root", "title": "Board",
                "labels": [], "comments": len(self.comments),
                "repository_url": "https://api.github.com/repos/" + REPO,
                "html_url": f"https://github.com/{REPO}/issues/7",
                "user": {"login": "fixture-poster"}}

    def _comment(self, comment_id, body):
        return {"id": comment_id, "body": body, "user": {"login": "fixture-poster"},
                "html_url": f"https://github.com/{REPO}/issues/7#issuecomment-{comment_id}",
                "issue_url": f"https://api.github.com/repos/{REPO}/issues/7",
                "created_at": "2026-12-17T01:00:00Z",
                "updated_at": "2026-12-17T01:00:00Z"}

    def _respond(self, method, endpoint, payload):
        self.calls.append((method, endpoint))
        path, _, query = endpoint.partition("?")
        if method == "GET":
            if path == "/user":
                return 200, {"login": "fixture-poster"}
            if path == f"/repos/{REPO}/issues/7":
                return 200, self._issue()
            if path == f"/repos/{REPO}/issues/7/comments":
                page = 1
                for pair in query.split("&"):
                    if pair.startswith("page="):
                        page = int(pair.split("=")[1])
                return 200, self.comments[100 * (page - 1):100 * page]
            parts = path.rsplit("/", 1)
            readback = (f"/repos/{REPO}/issues/comments",
                        f"/repos/{REPO}/issues/7/comments")
            if len(parts) == 2 and parts[0] in readback:
                native = int(parts[1])
                for item in self.comments:
                    if item["id"] == native:
                        return 200, dict(item)
                return 404, {}
            self.fail(f"unexpected GET {endpoint}")
        self.assertEqual(method, "POST")
        self.assertEqual(path, f"/repos/{REPO}/issues/7/comments")
        item = self._comment(self.next_comment, payload["body"])
        self.next_comment += 1
        self.comments.append(item)
        if self.lose_comment:  # the provider created it; the reply was lost
            self.lose_comment = False
            return 503, {}
        return 201, dict(item)

    # -- the checked post form ----------------------------------------------
    def _message(self, message_id, body):
        return BoardMessage("run-1", message_id, "worker", "manager", "REQUEST",
                            None, body, from_session="worker-session",
                            to_session="manager-session")

    def _effect(self, message_id, body="due check-in\n", *, reconcile=False):
        return boards.post_message(REPO, 7, self._message(message_id, body),
                                   run="run-1", actor="worker",
                                   actor_session="worker-session",
                                   logical_board="logical-1", reconcile=reconcile)

    def _post(self, message_id, body="due check-in\n", **kwargs):
        effect = self._effect(message_id, body, **kwargs)
        self.assertTrue(effect.needed())
        result = effect.apply()
        self.assertIsNotNone(effect.confirmed_result())
        return result, effect.confirmed_result()

    def _posts(self):
        return sum(method == "POST" for method, _ in self.calls)

    def _reader(self):
        creds = effects.board_credentials(effects.Destination(
            "github", f"/repos/{REPO}/issues/7", "fixture-poster", "fixture-poster"))
        return ConditionalBoardReader(
            lambda endpoint, etag: FetchResult(
                200, None, effects.github_api("GET", endpoint, credentials=creds)),
            scope="oc5", cache_dir=None)

    def test_unknown_outcome_retry_is_refused_and_reconcile_does_not_resend(self):
        self._post("fault-1")
        self.assertEqual(len(self.comments), 1)
        # An unknown outcome: the provider created the comment, the reply was lost.
        self.lose_comment = True
        first = self._effect("fault-2")
        with self.assertRaises(ValueError):
            first.apply()
        self.assertIsNone(first.confirmed_result())
        self.assertEqual(len(self.comments), 2)
        posts = self._posts()
        # Retrying the unknown outcome under a changed payload is refused
        # before any network call.
        with self.assertRaisesRegex(ValueError, "operation-collision"):
            self._effect("fault-2", "changed\n").apply()
        self.assertEqual(self._posts(), posts)
        # Reconcile recovers the exact original without a second post.
        replay, confirmed = self._post("fault-2", reconcile=True)
        self.assertIsNone(replay)
        self.assertIn("/issues/7#issuecomment-", confirmed["url"])
        self.assertEqual(self._posts(), posts)
        self.assertEqual(len(self.comments), 2)

    def test_a_due_check_in_posts_once_and_the_parent_reads_the_same_reference(self):
        _, confirmed = self._post("checkin-1")
        self.assertEqual(self._posts(), 1)
        # The identical message re-issued is the same operation: no second post.
        replay, again = self._post("checkin-1", reconcile=True)
        self.assertIsNone(replay)
        self.assertEqual(again["url"], confirmed["url"])
        self.assertEqual(self._posts(), 1)
        self.assertEqual(len(self.comments), 1)
        # The parent reads the exact original reference back through the reader.
        observations, _ = collect_from_board(self._reader(), repository=REPO,
                                             root_issue=7, run="run-1",
                                             logical_board="logical-1")
        report = outstanding(observations, health_settings(), role="manager",
                             run="run-1", now=NOW)
        rows = rows_by_group(report, "needs-reply")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["message_id"], "checkin-1")
        self.assertEqual(rows[0]["root_ref"],
                         f"https://github.com/{REPO}/issues/7#issuecomment-500")
        self.assertEqual(rows[0]["next_actor"], "manager")


class SafeResponseTests(unittest.TestCase):
    """OC-5: make a safe response easy — the read view and the repeated fault."""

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

    def test_a_repeated_fault_creates_no_second_escalation(self):
        # One guarded fault — one run plus its opening message id — observed
        # on two segments collapses to a single obligation: the repair is
        # escalated once, never mirrored as a second row or a second guard.
        first = obs(msg("fault-1", frm="worker", to="manager"), 201, when(1))
        again = obs(msg("fault-1", frm="worker", to="manager"), 251, when(2),
                    segment=91)
        snapshot = {"guarded": {"delivery|fault-1": {
            "state": "open", "authority": "machinery", "coverage": "complete"}}}
        report = outstanding([first, again], health_settings(), role="manager",
                             run="delivery", now=NOW, snapshot=snapshot)
        rows = rows_by_group(report, "needs-reply")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["message_id"], "fault-1")
        self.assertEqual(rows[0]["guarded"], "open")
        self.assertEqual(report["counts"]["needs-reply"], 1)
        self.assertEqual(report["discrepancies"], [])


class AdmissibilityTests(unittest.TestCase):
    """R finding 2: an inadmissible or future reply is not evidence and cannot
    discharge the recipient's ask; an eligible, timely reply still can."""

    def test_a_reply_observed_after_now_cannot_discharge_the_ask(self):
        ask = obs(msg("delivery-1"), 101, when(1))
        future = obs(msg("delivery-3", frm="lead", frm_session="lead-1", to="manager",
                         to_session="manager-1", kind="DECISION",
                         reply_to="delivery-1"), 103,
                     datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc), segment=91)
        report = outstanding([ask, future], health_settings(), role="lead",
                             run="delivery", now=NOW)
        self.assertEqual(
            [r["message_id"] for r in rows_by_group(report, "needs-reply")],
            ["delivery-1"])

    def test_an_inadmissible_reply_cannot_discharge_the_ask(self):
        ask = obs(msg("delivery-1"), 101, when(1))
        bad = obs(msg("delivery-3", frm="lead", frm_session="lead-1", to="manager",
                      to_session="manager-1", kind="DECISION",
                      reply_to="delivery-1"), 103, when(3), segment=91,
                  classification=boards.FILTERED_WRONG_RUN)
        report = outstanding([ask, bad], health_settings(), role="lead",
                             run="delivery", now=NOW)
        self.assertEqual(
            [r["message_id"] for r in rows_by_group(report, "needs-reply")],
            ["delivery-1"])

    def test_an_eligible_timely_reply_still_discharges_the_ask(self):
        ask = obs(msg("delivery-1"), 101, when(1))
        answer = obs(msg("delivery-3", frm="lead", frm_session="lead-1", to="manager",
                         to_session="manager-1", kind="DECISION",
                         reply_to="delivery-1"), 103, when(3), segment=91)
        report = outstanding([ask, answer], health_settings(), role="lead",
                             run="delivery", now=NOW)
        self.assertEqual(report["rows"], [])


class UnboundReaderTests(unittest.TestCase):
    """R finding 4: an unbound reader sees the exact session restriction and an
    explicit hold, never an instruction to answer a session it does not hold."""

    def test_unbound_reader_sees_the_original_session_and_a_hold(self):
        ask = obs(msg("delivery-1", to_session="lead-1"), 101, when(1))
        report = outstanding([ask], health_settings(), role="lead", run="delivery",
                             now=NOW)
        row = rows_by_group(report, "needs-reply")[0]
        self.assertIn("lead-1", row["reason_open"])
        self.assertIn("unbound", row["reason_open"])
        self.assertIn("hold", row["reason_open"])


class RenderedCommandTests(unittest.TestCase):
    """R finding 1: the run brief's rendered read command must parse and reach the
    reader with the intended assignment, not just the opening link."""

    def test_the_rendered_command_parses_and_reaches_the_reader(self):
        from otto.runtime.brief import _render_layer_envelope
        text = _render_layer_envelope(
            role="orchestrator", route="N", worktree="w", branch="b",
            repo_dir=None, base_sha="deadbeef", standing_grant=None,
            lead_board="banodoco/otto#174", rulings=[], board="banodoco/otto#176",
            lane="boards-and-hosts", model="m")
        line = next(ln for ln in text.splitlines() if "board outstanding" in ln)
        # The exact spelling the brief renders: a positional owner/repo#number ref.
        self.assertIn("otto board outstanding banodoco/otto#176", line)

        captured = {}
        observed = [obs(msg("delivery-1"), 101, when(1))]

        def fake_collect(reader, **kwargs):
            captured.update(kwargs)
            return observed, {}

        root = candidate_dev(self)
        out = io.StringIO()
        with patch("otto.packs.boards.boards.default_board_reader", lambda **k: object()), \
                patch("otto.packs.boards.health.collect_from_board", fake_collect), \
                redirect_stdout(out):
            code = main(["--root", str(root), "board", "outstanding",
                         "banodoco/otto#176", "--to", "lead", "--run", "delivery",
                         "--json"])
        self.assertEqual(captured.get("repository"), "banodoco/otto")
        self.assertEqual(captured.get("root_issue"), 176)
        self.assertEqual(code, 1)
        payload = json.loads(out.getvalue())
        self.assertEqual([r["message_id"] for r in payload["rows"]
                          if r["group"] == "needs-reply"], ["delivery-1"])

    def test_a_ref_conflicting_with_flags_is_refused(self):
        from otto.packs.boards.correspondence import _resolve_board_target
        args = type("A", (), {"ref": "banodoco/otto#176", "repo": "other/repo",
                              "issue": 1})()
        with self.assertRaises(CorrespondenceError):
            _resolve_board_target(args)


class PhaseBDirectoryTests(unittest.TestCase):
    """Phase B: the role directory, the bounded reroute chain and held check-ins.

    A fresh session discovers recipients from the projection alone; an addressed
    interrupt reaches a live session, a ``to: all`` or check-in type never does;
    a paused target reroutes loop-free to the Chairman and then BLOCKED; and a
    held check-in survives a handoff, deduplicated by board-native identity.
    """

    SCOPE = {"roles": {"parent": "otto-lead"},
             "boards": {"parent": "banodoco/otto#174"}}
    ROUTES = {"version": 1, "routes": [
        {"role": "orchestrator", "binding_id": "b1", "generation": 1,
         "session": "orch", "board": "banodoco/otto#176", "wake": True},
        {"role": "manager", "binding_id": "b2", "generation": 1,
         "session": "mgr", "board": "banodoco/otto#132", "wake": False}]}

    def test_message_semantics_splits_interrupt_from_check_in(self):
        self.assertEqual(message_semantics("REQUEST", to_role="otto-lead"),
                         "interrupt")
        self.assertEqual(message_semantics("DECISION", to_role="otto-lead"),
                         "interrupt")
        self.assertEqual(message_semantics("STATUS", to_role="otto-lead"),
                         "check-in")
        self.assertEqual(message_semantics("DECISION", to_role="all"), "check-in")
        self.assertIsNone(message_semantics("FROBNICATE", to_role="otto-lead"))

    def test_reroute_chain_is_bounded_and_loop_free(self):
        self.assertEqual(reroute_chain("manager", lead_of={"manager": "otto-lead"}),
                         ("manager", "otto-lead", "chairman", "BLOCKED"))
        # A cyclic or self-referential relation cannot loop.
        self.assertEqual(reroute_chain("chairman", lead_of={"chairman": "chairman"}),
                         ("chairman", "BLOCKED"))
        self.assertEqual(reroute_chain("manager", lead_of={"manager": "manager"}),
                         ("manager", "chairman", "BLOCKED"))

    def test_reroute_chain_follows_parents_transitively(self):
        """A climb follows the parent links up to the Initiative Lead, not one hop."""
        self.assertEqual(
            reroute_chain("orchestrator", lead_of={
                "orchestrator": "release-18-lead",
                "release-18-lead": "astrid-initiative-lead"}),
            ("orchestrator", "release-18-lead", "astrid-initiative-lead",
             "chairman", "BLOCKED"))
        # A cycle among the parents still terminates, never loops.
        self.assertEqual(reroute_chain("a", lead_of={"a": "b", "b": "a"}),
                         ("a", "b", "chairman", "BLOCKED"))
        # A parent that names the Chairman ends the climb there, then BLOCKED.
        self.assertEqual(
            reroute_chain("x", lead_of={"x": "otto-lead", "otto-lead": "chairman"}),
            ("x", "otto-lead", "chairman", "BLOCKED"))

    def test_role_directory_joins_routes_scope_and_delivery(self):
        directory = role_directory(
            self.ROUTES, scope=self.SCOPE,
            observed=[{"binding_id": "b1", "generation": 1,
                       "state": "LIVE_INTERRUPT"}])
        by_role = {row["role"]: row for row in directory["rows"]}
        self.assertEqual(by_role["orchestrator"]["board"], "banodoco/otto#176")
        self.assertEqual(by_role["orchestrator"]["reach"], "interrupt")
        self.assertEqual(by_role["orchestrator"]["delivery"], "LIVE_INTERRUPT")
        self.assertEqual(by_role["manager"]["reach"], "check-in")
        self.assertEqual(by_role["manager"]["delivery"], "UNKNOWN")
        self.assertEqual(by_role["manager"]["reroute"],
                         ["manager", "otto-lead", "chairman", "BLOCKED"])
        self.assertIn("role directory: 2 role(s)", render_directory(directory))

    def test_held_check_in_broadcast_surfaces_once(self):
        broadcast = obs(msg("delivery-3", frm="lead", to="all", kind="STATUS"),
                        105, when(2))
        rows = held_checkins([broadcast, broadcast], role="manager",
                             run="delivery", repo=None)
        self.assertEqual([row["message_id"] for row in rows], ["delivery-3"])
        self.assertEqual(rows[0]["group"], "held")

    def test_held_check_in_skips_other_roles_and_seen_identities(self):
        other = obs(msg("delivery-5", frm="manager", to="someone", kind="STATUS"),
                    107, when(2))
        self.assertEqual(held_checkins([other], role="manager", run="delivery"), [])
        mine = obs(msg("delivery-4", frm="lead", to="all", kind="STATUS"), 106, when(2))
        self.assertEqual(
            held_checkins([mine], role="manager", run="delivery",
                          seen={("delivery", "delivery-4")}), [])

    def test_a_malformed_guard_entry_is_surfaced_never_dropped(self):
        index = guarded_resolutions({"scope_signals": ["not-a-mapping"]})
        self.assertEqual(len(index.unmapped), 1)
        self.assertNotIn(None, index.unmapped)

    def test_outstanding_carries_and_renders_held_check_ins(self):
        broadcast = obs(msg("delivery-3", frm="lead", to="all", kind="STATUS"),
                        105, when(2))
        report = outstanding([broadcast], health_settings(), role="manager",
                             run="delivery", now=NOW)
        self.assertEqual([row["message_id"] for row in report["held_checkins"]],
                         ["delivery-3"])
        self.assertIn("held check-in delivery-3", render_outstanding(report))


class RerouteStatusTests(unittest.TestCase):
    """Invariant 2: a rerouted entry stays in the sender's outstanding view.

    A timed-out recipient's interrupt reroutes once along ``target ->
    accountable Lead -> Chairman -> BLOCKED``; the sender must still see the
    entry, carrying ``status: rerouted`` and the chain it took, so a reroute
    never silently drops the sender's mail.
    """

    def test_a_rerouted_entry_appears_in_the_sender_outstanding(self):
        entry = rerouted_obs(
            msg("delivery-11", frm="manager", to="lead", kind="REQUEST"),
            111, when(1))
        report = outstanding([entry], health_settings(), role="manager",
                             run="delivery", now=NOW,
                             lead_of={"lead": "otto-lead"})
        self.assertFalse(report["all_clear"])
        self.assertEqual([row["message_id"] for row in report["rerouted"]],
                         ["delivery-11"])
        self.assertEqual(report["rerouted"][0]["status"], "rerouted")
        self.assertEqual(report["rerouted"][0]["reroute"],
                         ["lead", "otto-lead", "chairman", "BLOCKED"])
        text = render_outstanding(report)
        self.assertIn("status: rerouted", text)
        self.assertIn("delivery-11", text)

    def test_a_rerouted_entry_is_reported_once_not_as_a_stale_wait(self):
        entry = rerouted_obs(
            msg("delivery-12", frm="manager", to="lead", kind="REQUEST"),
            112, when(1))
        report = outstanding([entry], health_settings(), role="manager",
                             run="delivery", now=NOW)
        self.assertEqual(rows_by_group(report, "waiting"), [])
        self.assertEqual([row["message_id"] for row in report["rerouted"]],
                         ["delivery-12"])

    def test_a_settled_entry_is_never_reported_as_rerouted(self):
        settled = obs(msg("delivery-13", frm="manager", to="lead"), 113, when(1))
        report = outstanding([settled], health_settings(), role="manager",
                             run="delivery", now=NOW)
        self.assertEqual(report["rerouted"], [])


if __name__ == "__main__":
    unittest.main()
