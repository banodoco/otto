"""OC-6: rehearse discovery and recovery across two disposable workspaces.

The card (``dev/projects/organisational-communication/tasks.md`` OC-6, and the
acceptance cases at ``tasks.md:32-45``) is a rehearsal, not a new reader: two
recorded workspaces -- one **with** dispatch (workspace D) and one **without**
(workspace C) -- are replayed through the landed OC-3/OC-4 readers and each of
the six acceptance cases is checked against its required observation. A judge
could not supply an issue number, so every case is driven from the actor's own
entry point only: the recorded board contents, the accepted bindings and the
declared lines.

Nothing here posts, sends or reaches the network. The transport is a scripted
GitHub REST board chain with ETag/304 conditional reuse, the workspaces are
real ``TemporaryDirectory`` trees, and the readers are the landed
``otto.packs.boards.boards`` / ``otto.packs.boards.health`` / ``otto.packs.boards.correspondence`` code, exercised
exactly as an incoming holder runs ``otto board outstanding``.
"""

import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from otto.packs.boards.boards import BoardMessage, BoardReadError, ConditionalBoardReader, FetchResult, format_message, read_board
from otto.packs.boards.correspondence import CorrespondenceError, Line, Recipient, outstanding, resolve_line
from otto.packs.boards.health import collect_from_board, health_settings
from otto.ids import SourceLocation

REPO = "banodoco/otto"
RUN = "delivery"
BOARD = "dispatch"
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)

#: The selected template each workspace materialises; the OC-4 declared line
#: lives on line 3 and only breaks a tie.
TEMPLATE_TEXT = """\
# Campaign approval

- approve: approver -> campaign
"""


def role_mail(message_id, *, frm="manager", to="lead", kind="REQUEST",
              reply_to=None, body="", run=RUN):
    """A role-addressed message: no exact-session headers."""
    return BoardMessage(run, message_id, frm, to, kind, reply_to, body)


def exact_mail(message_id, *, holder, frm="manager", to="lead", kind="REQUEST",
               reply_to=None, body="", run=RUN):
    """An exact-delivery message: both session headers present."""
    return BoardMessage(run, message_id, frm, to, kind, reply_to, body,
                        from_session=f"{frm}-session", to_session=holder)


def comment(segment, comment_id, message):
    """One GitHub comment object wrapping a formatted board message."""
    return {
        "id": comment_id, "body": format_message(message),
        "user": {"login": "fixture-poster"},
        "html_url": f"https://github.com/{REPO}/issues/{segment}"
                    f"#issuecomment-{comment_id}",
        "issue_url": f"https://api.github.com/repos/{REPO}/issues/{segment}",
        "created_at": "2026-12-17T01:00:00Z",
        "updated_at": "2026-12-17T01:00:00Z",
    }


def rows_by_group(report, group):
    return [r for r in report["rows"] if r["group"] == group]


def links(report):
    """The board-native facts a read must preserve: group, id and original link."""
    return sorted((r["group"], r["message_id"], r["root_ref"]) for r in report["rows"])


class FakeGitHub:
    """A scripted GitHub REST board chain with ETag/304 conditional reuse.

    ``transport`` is the exact ``ConditionalBoardReader`` seam: it is called
    with the endpoint and the caller's cached ETag and returns a ``FetchResult``.
    A denied (403) or missing (404) segment, or a short/incomplete page, is a
    real transport failure the reader must surface -- never an empty board.
    """

    def __init__(self, repository=REPO):
        self.repository = repository
        self._segments = {}
        self._comments = {}
        self.denied = set()
        self.missing = set()
        self.calls = []

    # -- scripting ---------------------------------------------------------
    def segment(self, number, *, successor=None, predecessor=None, comments=(),
                declared=None):
        markers = []
        if predecessor is not None:
            markers.append(self._marker("predecessor", predecessor))
        if successor is not None:
            markers.append(self._marker("successor", successor))
        self._segments[number] = {
            "number": number, "body": "\n".join(markers),
            "comments": len(comments) if declared is None else declared}
        self._comments[number] = list(comments)

    def _marker(self, field, target):
        return (f"otto-board-continuation: {field}={self.repository}#{target} "
                f"board={BOARD} run={RUN}")

    # -- the transport seam the ConditionalBoardReader drives --------------
    def transport(self, endpoint, etag):
        self.calls.append((endpoint, etag))
        path, _, query = endpoint.partition("?")
        rest = path[len(f"/repos/{self.repository}/issues/"):]
        number = int(rest.split("/")[0])
        if number in self.denied:
            return FetchResult(403, None, None)
        if number in self.missing:
            return FetchResult(404, None, None)
        payload = (self._page(number, query) if rest.endswith("/comments")
                   else self._issue(number))
        current = "W/\"%s\"" % hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]
        if etag is not None and etag == current:
            return FetchResult(304, current, None)
        return FetchResult(200, current, payload)

    def _issue(self, number):
        return {"number": number, "id": 9000 + number,
                "title": f"board {number}", "labels": [], "user": {"login": "fixture-poster"},
                "repository_url": f"https://api.github.com/repos/{self.repository}",
                "html_url": f"https://github.com/{self.repository}/issues/{number}",
                **{k: v for k, v in self._segments[number].items() if k != "number"}}

    def _page(self, number, query):
        page = 1
        for pair in query.split("&"):
            if pair.startswith("page="):
                page = int(pair.split("=")[1])
        return self._comments[number][100 * (page - 1):100 * page]

    def reader(self, *, scope="ctx-fixture", cache_dir=None, log=None):
        """A ``ConditionalBoardReader`` over this transport, optionally logging
        every request as ``(scope, endpoint)`` for per-source accounting."""

        def transport(endpoint, etag):
            if log is not None:
                log.append((scope, endpoint))
            return self.transport(endpoint, etag)

        return ConditionalBoardReader(transport, scope=scope, cache_dir=cache_dir)


class OldAskOutsideWindowTests(unittest.TestCase):
    """Case 1: an old decision request survives a later STATUS on the successor."""

    def setUp(self):
        self.board = FakeGitHub()
        self.board.segment(90, successor=92, comments=[comment(90, 101, role_mail("delivery-1"))])
        self.board.segment(92, predecessor=90, comments=[
            comment(92, 201, role_mail("delivery-2", frm="lead", to="manager",
                                       kind="STATUS", reply_to="delivery-1")),
            *[comment(92, 210 + i, role_mail(f"noise-{i}", frm="peer", to="peer"))
              for i in range(4)]])

    def test_one_pending_question_survives_the_successor_and_names_its_owner(self):
        observations, _ = collect_from_board(self.board.reader(), repository=REPO,
                                             root_issue=90, run=RUN)
        report = outstanding(observations, health_settings(), role="lead", run=RUN,
                             now=NOW, sources=("segment-90", "segment-92"))
        rows = rows_by_group(report, "needs-reply")
        # Exactly one pending question, current destination and original link.
        self.assertEqual([r["message_id"] for r in rows], ["delivery-1"])
        self.assertEqual(rows[0]["next_actor"], "lead")
        self.assertEqual(rows[0]["root_ref"],
                         f"https://github.com/{REPO}/issues/90#issuecomment-101")
        # Failure guard: the STATUS does not close it, and nothing mirrors it.
        self.assertFalse(report["all_clear"])
        self.assertEqual(len(rows), 1)


class SharedCampaignApprovalTests(unittest.TestCase):
    """Case 2: one campaign approval shared by two projects resolves independently."""

    APPROVE = Line(purpose="approve", recipient="approver", destination="campaign",
                   forms=("REQUEST",),
                   source=SourceLocation("templates/campaign/README.md", 12))

    def _scope(self, board):
        return {"role": "editor", "board": board,
                "boards": {"campaign": board}, "governs": (board,)}

    def test_each_campaign_resolves_independently_and_publication_is_separate(self):
        a = resolve_line("approve", scope=self._scope("campaign-a"), declared=[self.APPROVE])
        b = resolve_line("approve", scope=self._scope("campaign-b"), declared=[self.APPROVE])
        self.assertEqual((a.recipient, a.destination), ("approver", "campaign-a"))
        self.assertEqual((b.recipient, b.destination), ("approver", "campaign-b"))
        # Publication is a separate action; the approval line does not grant it.
        with self.assertRaises(CorrespondenceError):
            resolve_line("publish", scope=self._scope("campaign-a"), declared=[self.APPROVE])

    def test_the_other_campaigns_decision_never_discharges_the_ask(self):
        board = FakeGitHub()
        board.segment(130, comments=[
            comment(130, 301, role_mail("appr-1", frm="editor", to="approver", run="campaign-a")),
            comment(130, 302, role_mail("appr-9", frm="approver", to="editor",
                                        kind="DECISION", reply_to="appr-8", run="campaign-b")),
        ])
        observations, _ = collect_from_board(board.reader(), repository=REPO,
                                             root_issue=130, run="campaign-a")
        report = outstanding(observations, health_settings(), role="editor",
                             run="campaign-a", now=NOW)
        self.assertEqual([r["message_id"] for r in rows_by_group(report, "waiting")],
                         ["appr-1"])
        self.assertTrue(all(r["run"] == "campaign-a" for r in report["rows"]))

    def test_the_exact_answer_discharges_the_ask_on_the_shared_board(self):
        board = FakeGitHub()
        board.segment(130, comments=[
            comment(130, 301, role_mail("appr-1", frm="editor", to="approver", run="campaign-a")),
            comment(130, 303, role_mail("appr-2", frm="approver", to="editor",
                                        kind="DECISION", reply_to="appr-1", run="campaign-a")),
        ])
        observations, _ = collect_from_board(board.reader(), repository=REPO,
                                             root_issue=130, run="campaign-a")
        report = outstanding(observations, health_settings(), role="editor",
                             run="campaign-a", now=NOW)
        self.assertEqual(rows_by_group(report, "waiting"), [])
        self.assertEqual([r["message_id"] for r in rows_by_group(report, "reports")],
                         ["appr-2"])


class RoleReplacementTests(unittest.TestCase):
    """Case 3: role mail and exact delivery are each seen once, and a conflicting
    holder is diagnosed rather than silently retargeted."""

    def test_role_and_exact_mail_are_each_visible_once_never_lost_or_duplicated(self):
        board = FakeGitHub()
        board.segment(90, comments=[
            comment(90, 110, exact_mail("delivery-5", holder="lead-1")),
            comment(90, 111, role_mail("delivery-6")),
        ])
        observations, _ = collect_from_board(board.reader(), repository=REPO,
                                             root_issue=90, run=RUN)
        report = outstanding(observations, health_settings(), role="lead",
                             session="lead-2", run=RUN, now=NOW)
        rows = rows_by_group(report, "needs-reply")
        self.assertEqual(sorted(r["message_id"] for r in rows),
                         ["delivery-5", "delivery-6"])          # not lost, not duplicated
        exact = next(r for r in rows if r["message_id"] == "delivery-5")
        role = next(r for r in rows if r["message_id"] == "delivery-6")
        # The exact instruction is held and the handoff named; role mail is not.
        self.assertIn("exact session lead-1; confirm handoff to lead-2",
                      exact["reason_open"])
        self.assertNotIn("confirm handoff", role["reason_open"])

    def test_a_conflicting_holder_is_diagnosed_for_each_named_session(self):
        board = FakeGitHub()
        board.segment(90, comments=[
            comment(90, 110, exact_mail("delivery-5", holder="lead-1")),
            comment(90, 111, exact_mail("delivery-7", holder="lead-9")),
        ])
        observations, _ = collect_from_board(board.reader(), repository=REPO,
                                             root_issue=90, run=RUN)
        report = outstanding(observations, health_settings(), role="lead",
                             session="lead-2", run=RUN, now=NOW)
        reasons = {r["message_id"]: r["reason_open"]
                   for r in rows_by_group(report, "needs-reply")}
        self.assertIn("exact session lead-1", reasons["delivery-5"])
        self.assertIn("exact session lead-9", reasons["delivery-7"])
        self.assertTrue(all("confirm handoff to lead-2" in reason
                            for reason in reasons.values()))


class DeniedSourceTests(unittest.TestCase):
    """Case 4: a denied or broken source is a named failure, never an empty inbox.

    Every denial is produced by the real ``ConditionalBoardReader`` over a fake
    transport; the recovery step is derived from that refusal, never passed as a
    bare literal.
    """

    def test_a_denied_parent_board_is_named_and_advances_no_cursor(self):
        board = FakeGitHub()
        board.segment(90, successor=92, comments=[comment(90, 101, role_mail("delivery-1"))])
        board.segment(92, predecessor=90, comments=[comment(92, 201, role_mail("delivery-2"))])
        board.denied.add(90)
        with self.assertRaises(BoardReadError) as caught:
            read_board(board.reader(), repository=REPO, root_issue=92, run=RUN,
                       recipient_role="all")
        self.assertIn(f"issues/90", str(caught.exception))
        self.assertIn("403", str(caught.exception))          # never a returned scan

    def test_a_broken_continuation_is_refused_rather_than_truncated(self):
        board = FakeGitHub()
        board.segment(90, successor=92, comments=[comment(90, 101, role_mail("delivery-1"))])
        # 92 claims a different predecessor, so the verified chain refuses.
        board.segment(92, predecessor=91, comments=[comment(92, 201, role_mail("delivery-2"))])
        with self.assertRaises(BoardReadError) as caught:
            read_board(board.reader(), repository=REPO, root_issue=90, run=RUN,
                       recipient_role="all")
        self.assertIn("does not verify", str(caught.exception))

    def test_an_incomplete_page_is_refused_rather_than_read_short(self):
        board = FakeGitHub()
        board.segment(90, comments=[comment(90, 101, role_mail("delivery-1"))], declared=3)
        with self.assertRaises(BoardReadError) as caught:
            read_board(board.reader(), repository=REPO, root_issue=90, run=RUN,
                       recipient_role="all")
        self.assertIn("incomplete", str(caught.exception))

    def test_a_denied_source_qualifies_the_read_and_names_the_recovery_step(self):
        board = FakeGitHub()
        board.segment(90, comments=[comment(90, 101, role_mail("delivery-1"))])
        # A declared parent board that is denied; its contents never leave the board.
        board.segment(88, comments=[comment(88, 801, role_mail(
            "secret-ask", body="fixture-secret-body"))])
        board.denied.add(88)
        reader = board.reader()
        observations, _ = collect_from_board(reader, repository=REPO, root_issue=90, run=RUN)
        # The recovery step is the reader's own refusal, not a supplied literal.
        missing, refusals = [], []
        for number in (88,):
            try:
                reader.get_issue(REPO, number)
            except BoardReadError as exc:
                refusals.append(str(exc))
                missing.append(f"parent-board={number}")
        self.assertEqual(missing, ["parent-board=88"])
        self.assertTrue(all("403" in r for r in refusals))
        report = outstanding(observations, health_settings(), role="lead", run=RUN, now=NOW,
                             sources=("successor-board=90",), missing_sources=missing)
        self.assertEqual(report["coverage"], "partial")
        self.assertFalse(report["all_clear"])
        self.assertTrue(any("parent-board=88" in note for note in report["notes"]))
        # The readable result is still returned; coverage qualifies it.
        self.assertEqual([r["message_id"] for r in rows_by_group(report, "needs-reply")],
                         ["delivery-1"])
        # No hidden source detail leaked into the refusal or the report.
        self.assertNotIn("fixture-secret-body", json.dumps(report))
        self.assertTrue(all("fixture-secret-body" not in r for r in refusals))

    def test_an_unread_parent_never_yields_an_empty_inbox_claim(self):
        board = FakeGitHub()
        board.segment(90, comments=[])
        observations, _ = collect_from_board(board.reader(), repository=REPO,
                                             root_issue=90, run=RUN)
        report = outstanding(observations, health_settings(), role="lead", run=RUN, now=NOW,
                             missing_sources=["parent-board"])
        # No readable rows, but not an all-clear: coverage is partial and the
        # unread source is named, so the actor cannot read this as empty.
        self.assertEqual(report["rows"], [])
        self.assertFalse(report["all_clear"])
        self.assertEqual(report["coverage"], "partial")
        self.assertTrue(any("parent-board" in n for n in report["notes"]))


class GuardedDiscrepancyTests(unittest.TestCase):
    """Case 5: health reads an answer but guarded verification does not settle it."""

    def _board(self):
        board = FakeGitHub()
        board.segment(90, comments=[
            comment(90, 101, role_mail("delivery-1")),
            comment(90, 103, role_mail("delivery-3", frm="lead", to="manager",
                                       kind="DECISION", reply_to="delivery-1")),
        ])
        return board

    def test_dispatch_workspace_shows_the_discrepancy_and_names_the_owner(self):
        board = self._board()
        observations, _ = collect_from_board(board.reader(), repository=REPO,
                                             root_issue=90, run=RUN)
        snapshot = {"guarded": {"delivery|delivery-1": {
            "state": "open", "authority": "dispatch-lead", "coverage": "complete"}}}
        report = outstanding(observations, health_settings(), role="lead", run=RUN,
                             now=NOW, snapshot=snapshot)
        self.assertEqual(len(report["discrepancies"]), 1)
        self.assertFalse(report["all_clear"])
        row = rows_by_group(report, "needs-reply")[0]
        self.assertTrue(row["guarded"])
        self.assertEqual(report["discrepancies"][0]["authority"], "dispatch-lead")

    def test_no_dispatch_workspace_clears_only_because_nothing_guards_it(self):
        board = self._board()
        observations, _ = collect_from_board(board.reader(), repository=REPO,
                                             root_issue=90, run=RUN)
        report = outstanding(observations, health_settings(), role="lead", run=RUN, now=NOW)
        self.assertEqual(report["rows"], [])
        self.assertTrue(report["all_clear"])


class WorkspaceRehearsalTests(unittest.TestCase):
    """Case 6 and the card's cold/warm, request-accounting and removal checks,
    over two real disposable workspaces materialised in a TemporaryDirectory."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        # The one durable delivery journal, shared by every board writer. A read
        # must never touch it.
        self.store = self.root / "shared-send.sqlite"
        self.store.write_bytes(b"")
        env = mock.patch.dict(os.environ, {
            "OTTO_BOARD_SEND_STORE": str(self.store),
            "OTTO_BOARD_POSTER": "fixture-poster"})
        env.start()
        self.addCleanup(env.stop)
        self.dev = self._workspace("dev", dispatch=True)
        self.campaign = self._workspace("campaign", dispatch=False)

    def _workspace(self, name, *, dispatch):
        workspace = self.root / name
        (workspace / "cache").mkdir(parents=True)
        (workspace / "tasks.md").write_text("| OC-6 | rehearse | X |\n", encoding="utf-8")
        (workspace / "permissions.json").write_text(
            json.dumps({"writer": "fixture-poster"}), encoding="utf-8")
        # The selected template the OC-4 reader consults: a real file in the
        # tree, not a SourceLocation fabricated by the test.
        campaign = workspace / "templates" / "campaign"
        campaign.mkdir(parents=True)
        (campaign / "README.md").write_text(
            TEMPLATE_TEXT, encoding="utf-8")
        if dispatch:
            (workspace / "dispatch.json").write_text(json.dumps({
                "guarded": {"delivery|delivery-1": {
                    "state": "open", "authority": "dispatch-lead",
                    "coverage": "complete"}}}), encoding="utf-8")
        return workspace

    def _declared_line(self, workspace, purpose="approve"):
        """Read the declared OC-4 line from the workspace's materialised template."""
        text = (workspace / "templates" / "campaign" / "README.md").read_text(
            encoding="utf-8")
        for number, row in enumerate(text.splitlines(), start=1):
            prefix = f"- {purpose}:"
            if row.startswith(prefix):
                recipient, destination = (part.strip()
                                          for part in row[len(prefix):].split("->"))
                return Line(purpose=purpose, recipient=recipient,
                            destination=destination,
                            source=SourceLocation("templates/campaign/README.md", number))
        self.fail(f"no declared {purpose!r} line in the materialised template")

    def _dev_board(self):
        """Workspace D: an exact-session delivery ask with a guarded answer."""
        board = FakeGitHub()
        board.segment(90, successor=92, comments=[
            comment(90, 101, exact_mail("delivery-1", holder="lead-1")),
            comment(90, 103, BoardMessage(RUN, "delivery-3", "lead", "manager",
                                          "DECISION", "delivery-1", "",
                                          from_session="lead-1",
                                          to_session="manager-session")),
        ])
        board.segment(92, predecessor=90, comments=[
            comment(92, 201, role_mail("delivery-2", frm="lead", to="manager",
                                       kind="STATUS", reply_to="delivery-1")),
            comment(92, 202, role_mail("delivery-4")),
        ])
        return board

    def _native_links(self, board):
        """The native OC-3/HB-2a read through the pinned entry point."""
        observations, _ = collect_from_board(board.reader(), repository=REPO,
                                             root_issue=90, run=RUN)
        return observations, [(o.message.run, o.message.message_id, o.evidence)
                              for o in observations if o.message is not None]

    # -- the card's cold/warm comparison, over the real reader -------------
    def test_cold_and_warm_reads_agree_and_account_for_every_request(self):
        board = self._dev_board()
        cache = self.dev / "cache"
        log = []
        cold, cold_stats = collect_from_board(
            board.reader(scope="ctx-dev", cache_dir=cache, log=log),
            repository=REPO, root_issue=90, run=RUN)
        cold_requests = list(log)
        log.clear()
        warm, warm_stats = collect_from_board(
            board.reader(scope="ctx-dev", cache_dir=cache, log=log),
            repository=REPO, root_issue=90, run=RUN)
        warm_requests = list(log)
        # The same obligations and native links from both reads.
        cold_report = outstanding(cold, health_settings(), role="lead", run=RUN, now=NOW)
        warm_report = outstanding(warm, health_settings(), role="lead", run=RUN, now=NOW)
        self.assertEqual(links(cold_report), links(warm_report))
        self.assertEqual(cold_report["counts"], warm_report["counts"])
        # Every source is read exactly once per command, and the warm command
        # revalidates conditionally (304) instead of downloading the body again.
        self.assertEqual(sorted(cold_requests), sorted(warm_requests))
        per_source = {}
        for scope, endpoint in cold_requests:
            self.assertEqual(scope, "ctx-dev")            # one trust scope per reader
            per_source[endpoint] = per_source.get(endpoint, 0) + 1
        self.assertEqual(set(per_source.values()), {1})
        self.assertEqual(cold_stats["requests"], len(cold_requests))
        self.assertEqual((cold_stats["cache_hits"], cold_stats["cache_misses"]),
                         (0, len(cold_requests)))
        self.assertEqual((warm_stats["cache_hits"], warm_stats["cache_misses"]),
                         (len(warm_requests), 0))

    def test_the_conditional_cache_is_scoped_to_the_credential_context(self):
        board = self._dev_board()
        cache = self.dev / "cache"
        collect_from_board(board.reader(scope="ctx-dev", cache_dir=cache),
                           repository=REPO, root_issue=90, run=RUN)
        # A different trust scope never reuses another scope's cached body: its
        # own conditional GET is a miss (200), never a cross-scope 304.
        _, stats = collect_from_board(board.reader(scope="ctx-other", cache_dir=cache),
                                      repository=REPO, root_issue=90, run=RUN)
        self.assertEqual(stats["cache_hits"], 0)
        self.assertTrue(stats["cache_misses"] >= 1)

    # -- the case-6 genuine reversal ---------------------------------------
    def test_disabling_the_optional_view_leaves_native_facts_untouched(self):
        board = self._dev_board()
        task_before = (self.dev / "tasks.md").read_bytes()
        perm_before = (self.dev / "permissions.json").read_bytes()
        journal_before = self.store.read_bytes()
        # Baseline: the pre-existing OC-3/HB-2a read through the pinned entry
        # point, with the selected template present -- not the optional view.
        baseline, baseline_links = self._native_links(board)
        # The optional OC-4 line is read from the materialised template and only
        # breaks a tie: the derived resolution is identical with and without it.
        scope = {"role": "editor", "board": "campaign-a",
                 "boards": {"campaign": "campaign-a"}, "governs": ("campaign-a",)}
        derived = [Recipient(recipient="approver", destination="campaign",
                             source=SourceLocation("templates/campaign/README.md", 3))]
        with_line = resolve_line("approve", scope=scope, candidates=derived,
                                 declared=[self._declared_line(self.campaign)])
        without_line = resolve_line("approve", scope=scope, candidates=derived)
        self.assertEqual(with_line.to_dict(), without_line.to_dict())
        self.assertEqual(with_line.via, "derived")
        # Disable the optional view: remove the selected template, then repeat
        # the native read. The native obligations and links are unchanged.
        (self.dev / "templates" / "campaign" / "README.md").unlink()
        _, again_links = self._native_links(board)
        self.assertEqual(again_links, baseline_links)
        # Removing the optional summary leaves the same rows, links and counts.
        bare = outstanding(baseline, health_settings(), role="lead", run=RUN, now=NOW)
        with_sources = outstanding(baseline, health_settings(), role="lead", run=RUN,
                                   now=NOW, sources=("successor-board=90",))
        self.assertEqual(links(bare), links(with_sources))
        self.assertEqual(bare["counts"], with_sources["counts"])
        # Nothing was written: the workspace task state, permissions and the
        # shared delivery journal are all byte-identical after the reads.
        self.assertEqual((self.dev / "tasks.md").read_bytes(), task_before)
        self.assertEqual((self.dev / "permissions.json").read_bytes(), perm_before)
        self.assertEqual(self.store.read_bytes(), journal_before)

    def test_the_two_workspaces_differ_only_in_their_accepted_snapshot(self):
        # D carries an accepted dispatch snapshot; C carries none, so the very
        # same read clears in C only because nothing guards the ask.
        self.assertTrue((self.dev / "dispatch.json").is_file())
        self.assertFalse((self.campaign / "dispatch.json").is_file())
        board = self._dev_board()
        observations, _ = collect_from_board(board.reader(), repository=REPO,
                                             root_issue=90, run=RUN)
        snapshot = json.loads((self.dev / "dispatch.json").read_text(encoding="utf-8"))
        guarded = outstanding(observations, health_settings(), role="lead", run=RUN,
                              now=NOW, snapshot=snapshot)
        unguarded = outstanding(observations, health_settings(), role="lead", run=RUN, now=NOW)
        self.assertEqual(len(guarded["discrepancies"]), 1)   # D: guarded, unsettled
        self.assertFalse(guarded["all_clear"])
        self.assertEqual(unguarded["discrepancies"], [])     # C: nothing guards it
        self.assertEqual([r["message_id"] for r in rows_by_group(unguarded, "needs-reply")],
                         ["delivery-4"])


if __name__ == "__main__":
    unittest.main()
