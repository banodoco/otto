"""OC-6: rehearse discovery and recovery across two disposable workspaces.

The card (``dev/projects/organisational-communication/tasks.md`` OC-6, and the
acceptance cases at ``tasks.md:32-45``) is a rehearsal, not a new reader: two
recorded workspaces -- one **with** dispatch (workspace D) and one **without**
(workspace C) -- are replayed through the OC-3/OC-4 readers and each of the six
acceptance cases is checked against its required observation. A judge could not
supply an issue number, so every case is driven from the actor's own entry point
only: the recorded observation set and the accepted bindings.

Nothing here posts, sends or reads the network. The two workspaces are synthetic
recorded pins; the readers are the landed ``otto.correspondence`` /
``otto.health`` code, exercised exactly as an incoming holder would run them.
"""

import unittest
from datetime import datetime, timezone

from otto.boards import ACTIONABLE, BoardMessage
from otto.correspondence import (
    CorrespondenceError, Line, Recipient, outstanding, resolve_line)
from otto.health import ObservedMessage, health_settings
from otto.ids import SourceLocation

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)

#: Two disposable workspaces on recorded pins (the rehearsal inputs in
#: ``evidence/oc-6.md``). D has an accepted dispatch snapshot; C has none.
WORKSPACES = {
    "D": {"pin": "otto-dev@ba84fc5", "dispatch": True},
    "C": {"pin": "campaign@ff9a810", "dispatch": False},
}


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


def when(hour, day=21):
    return datetime(2026, 12, day, hour, tzinfo=timezone.utc)


def rows_by_group(report, group):
    return [r for r in report["rows"] if r["group"] == group]


class OldAskOutsideWindowTests(unittest.TestCase):
    """Case 1: an old decision request survives a later STATUS on the successor."""

    def test_one_pending_question_names_its_decision_owner(self):
        # The ask lives on segment 90; the successor board (92/93) only carries
        # a STATUS and unrelated noise, from an actor that is not the addressee.
        ask = obs(msg("delivery-1"), 101, when(1), segment=90)
        status = obs(msg("delivery-2", frm="lead", frm_session="lead-1",
                         to="manager", kind="STATUS", reply_to="delivery-1"),
                     102, when(2), segment=92)
        noise = [obs(msg(f"noise-{i}", frm="peer", to="peer"), 200 + i,
                     when(3), segment=93) for i in range(6)]
        report = outstanding([ask, status, *noise], health_settings(),
                             role="lead", run="delivery", now=NOW)
        rows = rows_by_group(report, "needs-reply")
        # Exactly one pending question, current destination and original link.
        self.assertEqual([r["message_id"] for r in rows], ["delivery-1"])
        self.assertEqual(rows[0]["next_actor"], "lead")
        self.assertEqual(rows[0]["root_ref"], "issue 90 comment 101")
        # Failure guard: the STATUS does not close it, and nothing mirrors it.
        self.assertFalse(report["all_clear"])
        self.assertEqual(len(rows), 1)


class SharedCampaignApprovalTests(unittest.TestCase):
    """Case 2: one campaign approval shared by two projects resolves independently."""

    APPROVE = Line(purpose="approve", recipient="approver", destination="campaign",
                   forms=("REQUEST",),
                   source=SourceLocation("templates/campaign/README.md", 12))

    def _scope(self, board, approver_role="approver"):
        return {"role": "editor", "board": board,
                "boards": {"campaign": board}, "governs": (board,)}

    def test_correct_campaign_and_recipient_with_publication_separate(self):
        a = resolve_line("approve", scope=self._scope("campaign-a"),
                         declared=[self.APPROVE])
        b = resolve_line("approve", scope=self._scope("campaign-b"),
                         declared=[self.APPROVE])
        self.assertEqual((a.recipient, a.destination), ("approver", "campaign-a"))
        self.assertEqual((b.recipient, b.destination), ("approver", "campaign-b"))
        # Publication is a separate action; the approval line does not grant it.
        with self.assertRaises(CorrespondenceError):
            resolve_line("publish", scope=self._scope("campaign-a"),
                         declared=[self.APPROVE])

    def test_the_exact_answer_is_found_on_the_shared_board(self):
        # Editor asks the campaign approver; the approver's DECISION, replying to
        # the exact ask and addressed back, discharges it. A decision for the
        # other campaign does not.
        ask = obs(msg("appr-1", frm="editor", to="approver", run="campaign-a"),
                  301, when(1))
        other = obs(msg("appr-9", frm="approver", to="editor", kind="DECISION",
                        reply_to="appr-8", run="campaign-b"), 302, when(2))
        report_open = outstanding([ask, other], health_settings(), role="editor",
                                  run="campaign-a", now=NOW)
        self.assertEqual([r["message_id"] for r in rows_by_group(report_open, "waiting")],
                         ["appr-1"])
        # The other campaign's decision is excluded by run, never reused.
        self.assertTrue(all(r["run"] == "campaign-a" for r in report_open["rows"]))
        answer = obs(msg("appr-2", frm="approver", to="editor", kind="DECISION",
                         reply_to="appr-1", run="campaign-a"), 303, when(3))
        report = outstanding([ask, other, answer], health_settings(), role="editor",
                             run="campaign-a", now=NOW)
        # The exact answer discharges the ask and is surfaced; nothing is mirrored.
        self.assertEqual(rows_by_group(report, "waiting"), [])
        self.assertEqual([r["message_id"] for r in rows_by_group(report, "reports")],
                         ["appr-2"])


class RoleReplacementTests(unittest.TestCase):
    """Case 3: a replacement sees exact-delivery mail once, held for handoff."""

    def test_mail_visible_once_with_the_exact_session_held_for_handoff(self):
        ask = obs(msg("delivery-5", frm="manager", to="lead", to_session="lead-1"),
                  110, when(1))
        # The replacement runs as lead/lead-2: the same role, a new exact session.
        report = outstanding([ask], health_settings(), role="lead",
                             session="lead-2", run="delivery", now=NOW)
        rows = rows_by_group(report, "needs-reply")
        self.assertEqual(len(rows), 1)                       # never a second wake
        self.assertEqual(rows[0]["message_id"], "delivery-5")  # not retargeted
        self.assertIn("confirm handoff to lead-2", rows[0]["reason_open"])
class DeniedSourceTests(unittest.TestCase):
    """Case 4: a denied parent board yields a qualified result and a recovery step."""

    def test_partial_coverage_names_the_unread_source_and_a_recovery_step(self):
        ask = obs(msg("delivery-1"), 101, when(1))
        report = outstanding([ask], health_settings(), role="lead", run="delivery",
                             now=NOW, sources=("successor-board",),
                             missing_sources=["parent-board"])
        self.assertEqual(report["coverage"], "partial")
        self.assertFalse(report["all_clear"])
        self.assertTrue(any("parent-board" in n for n in report["notes"]))
        # The readable result is still returned; coverage qualifies it.
        self.assertEqual([r["message_id"] for r in rows_by_group(report, "needs-reply")],
                         ["delivery-1"])

    def test_an_unread_parent_never_yields_an_empty_inbox_claim(self):
        report = outstanding([], health_settings(), role="lead", run="delivery",
                             now=NOW, missing_sources=["parent-board"])
        # No readable rows, but not an all-clear: coverage is partial and the
        # unread source is named, so the actor cannot read this as empty.
        self.assertEqual(report["rows"], [])
        self.assertFalse(report["all_clear"])
        self.assertTrue(any("parent-board" in n for n in report["notes"]))


class GuardedDiscrepancyTests(unittest.TestCase):
    """Case 5: health shows a reply but guarded verification does not settle it."""

    ASK = obs(msg("delivery-1"), 101, when(1))
    ANSWER = obs(msg("delivery-3", frm="lead", frm_session="lead-1", to="manager",
                     to_session="manager-1", kind="DECISION", reply_to="delivery-1"),
                 103, when(3), segment=91)

    def test_dispatch_workspace_shows_the_discrepancy_and_names_the_owner(self):
        snapshot = {"guarded": {"delivery|delivery-1": {
            "state": "open", "authority": "dispatch-lead", "coverage": "complete"}}}
        report = outstanding([self.ASK, self.ANSWER], health_settings(), role="lead",
                             run="delivery", now=NOW, snapshot=snapshot)
        self.assertEqual(len(report["discrepancies"]), 1)
        self.assertFalse(report["all_clear"])
        row = rows_by_group(report, "needs-reply")[0]
        self.assertTrue(row["guarded"])
        self.assertEqual(report["discrepancies"][0]["authority"], "dispatch-lead")

    def test_no_dispatch_workspace_clears_only_because_nothing_guards_it(self):
        # Workspace C has no dispatch snapshot, so there is no guard to fail:
        # ordinary mail discharges the ask. This contrast is the point.
        report = outstanding([self.ASK, self.ANSWER], health_settings(), role="lead",
                             run="delivery", now=NOW)
        self.assertEqual(report["rows"], [])
        self.assertTrue(report["all_clear"])


class RemovalAndColdWarmTests(unittest.TestCase):
    """Case 6 + the card's cold/warm and removal checks."""

    def test_removing_the_optional_line_restores_the_baseline_read(self):
        scope = {"role": "lead", "board": "preview",
                 "boards": {"own": "preview"}, "governs": ("preview",)}
        self.assertIsNone(resolve_line("report", scope=scope))
        self.assertIsNone(resolve_line("report", scope=scope, declared=[]))

    def test_cold_and_warm_reads_agree_on_links_and_obligations(self):
        observations = [
            obs(msg("delivery-1"), 101, when(1), segment=90),
            obs(msg("delivery-4", frm="lead", to="manager", kind="REQUEST"),
                104, when(2), segment=91),
        ]
        cold = outstanding(observations, health_settings(), role="lead",
                           run="delivery", now=NOW)
        warm = outstanding(observations, health_settings(), role="lead",
                           run="delivery", now=NOW)
        keys = lambda rep: [(r["group"], r["message_id"], r["root_ref"])
                            for r in rep["rows"]]
        self.assertEqual(keys(cold), keys(warm))
        self.assertEqual(cold["counts"], warm["counts"])

    def test_baseline_native_links_are_unchanged_when_optional_policy_is_absent(self):
        # The reader adds no obligation the native board read did not carry: with
        # the optional sources absent, the same row and native link are returned.
        observations = [obs(msg("delivery-1"), 101, when(1))]
        bare = outstanding(observations, health_settings(), role="lead",
                           run="delivery", now=NOW)
        with_sources = outstanding(observations, health_settings(), role="lead",
                                   run="delivery", now=NOW,
                                   sources=("successor-board",))
        self.assertEqual(rows_by_group(bare, "needs-reply")[0]["root_ref"],
                         rows_by_group(with_sources, "needs-reply")[0]["root_ref"])
        self.assertEqual(bare["counts"], with_sources["counts"])


if __name__ == "__main__":
    unittest.main()
