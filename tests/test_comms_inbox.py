"""CL-3 focused proof: the comms lifecycle and the Turn-1 inbox that cannot alarm.

The lifecycle moves one message ``unread -> acknowledged -> resolved`` in the
locked ``hosts.json`` store, keyed by the transport's ``message_id`` **and** the
binding generation, authenticated by the addressed role **and** session.  A
replayed ``ack`` after a ``resolve`` reloads ``resolved`` and never regresses it;
a resolution written under generation ``N`` is not inherited by ``N+1``; and a
local-only close of an unanswered ``REQUEST`` is refused **however** its
``reply_to`` is spelled -- the posted answer is the board's own record, so
deleting the local cache mid-run reopens no answered request and conceals no
open one.  The inbox renders capped, action-needed first, with the named
``STALE_INTERRUPT_AFTER`` cutoff, a distinct unreadable-board line and one raw
URL escape hatch.
"""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from otto.packs.boards.boards import BoardMessage
from otto.packs.boards.comms_inbox import ACKNOWLEDGED, INBOX_LIMIT, RESOLVED, STALE_INTERRUPT_AFTER, UNREAD, DiscoveredIssue, InboxError, InboxRow, IntakeError, LifecycleRow, acknowledge, discover_intake, lifecycle_key, project_inbox, read_row, render_inbox, resolve, resolve_intake
from otto.config import load_workspace
from otto.core.workspace import IntakeSelector
from otto.hosts.base import BindingStore
from otto.runtime.brief import render_brief
from otto.wake import TriggerComment, TurnOneBrief


class LifecycleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = BindingStore(Path(self.tmp.name))
        self.addCleanup(self.tmp.cleanup)

    def test_one_message_moves_unread_acknowledged_resolved_with_note(self):
        key = lifecycle_key("m-1", 1)
        self.assertEqual(read_row(self.store, "m-1", 1).state, UNREAD)
        acked = acknowledge(self.store, message_id="m-1", generation=1,
                            role="lead", session="s-1")
        self.assertEqual(acked.state, ACKNOWLEDGED)
        self.assertEqual(acked.key, key)
        done = resolve(self.store, message_id="m-1", generation=1, role="lead",
                       session="s-1", note="handled", reply_to="answer-1")
        self.assertEqual(done.state, RESOLVED)
        self.assertEqual(done.note, "handled")
        self.assertEqual(done.reply_to, "answer-1")
        self.assertTrue(done.resolved_at)
        # Retained on a fresh read (the projection survives a new store object).
        self.assertEqual(read_row(BindingStore(Path(self.tmp.name)), "m-1", 1).state,
                         RESOLVED)

    def test_wrong_role_and_wrong_session_are_refused(self):
        acknowledge(self.store, message_id="m-2", generation=1, role="lead", session="s-1")
        with self.assertRaises(InboxError):
            acknowledge(self.store, message_id="m-2", generation=1,
                        role="owner", session="s-1")
        with self.assertRaises(InboxError):
            acknowledge(self.store, message_id="m-2", generation=1,
                        role="lead", session="s-2")

    def test_raced_ack_after_resolve_reloads_resolved_and_never_regresses(self):
        acknowledge(self.store, message_id="m-3", generation=1, role="lead", session="s-1")
        resolve(self.store, message_id="m-3", generation=1, role="lead", session="s-1",
                note="done")
        replayed = acknowledge(self.store, message_id="m-3", generation=1,
                               role="lead", session="s-1")
        self.assertEqual(replayed.state, RESOLVED)
        self.assertEqual(read_row(self.store, "m-3", 1).state, RESOLVED)

    def test_generation_n_resolution_not_inherited_by_n_plus_one(self):
        resolve(self.store, message_id="m-4", generation=1, role="lead", session="s-1",
                note="done")
        self.assertEqual(read_row(self.store, "m-4", 1).state, RESOLVED)
        self.assertEqual(read_row(self.store, "m-4", 2).state, UNREAD)
        self.assertNotEqual(lifecycle_key("m-4", 1), lifecycle_key("m-4", 2))

    def test_local_only_close_of_unanswered_request_is_refused(self):
        with self.assertRaises(InboxError):
            resolve(self.store, message_id="m-5", generation=1, role="lead",
                    session="s-1", note="closing", answered_request=False)
        # The refused close wrote nothing.
        self.assertEqual(read_row(self.store, "m-5", 1).state, UNREAD)
        # With the posted answer linked, the same close succeeds.
        ok = resolve(self.store, message_id="m-5", generation=1, role="lead",
                     session="s-1", note="closed", reply_to="answer-5",
                     answered_request=True)
        self.assertEqual(ok.state, RESOLVED)

    def test_a_reply_to_is_no_substitute_for_the_posted_answer(self):
        # CL-3a: spelling *a* ``reply_to`` does not close a request the caller
        # has not read an answer for -- the posted answer is the board's own
        # record, and a local field never stands in for it.
        with self.assertRaises(InboxError) as raised:
            resolve(self.store, message_id="m-7", generation=1, role="lead",
                    session="s-1", note="closing", reply_to="answer-7",
                    answered_request=False)
        self.assertIn("local-only close", str(raised.exception))
        self.assertEqual(read_row(self.store, "m-7", 1).state, UNREAD)

    def test_bad_generation_is_refused(self):
        with self.assertRaises(InboxError):
            lifecycle_key("m-6", -1)


class InboxRenderTest(unittest.TestCase):
    def _row(self, mid, mtype="STATUS", age_seconds=60, state=UNREAD):
        posted = (datetime(2026, 1, 1, tzinfo=timezone.utc)
                  + timedelta(seconds=0)).isoformat().replace("+00:00", "Z")
        return InboxRow(message_id=mid, message_type=mtype, sender="lead",
                        posted_at=posted, state=state), posted

    def test_empty_inbox_is_exactly_one_line_plus_url(self):
        text = render_inbox([], board_url="https://x/176")
        self.assertIn("no open mail", text)
        self.assertIn("https://x/176", text)
        self.assertEqual(len([ln for ln in text.splitlines() if ln.startswith("  - `")]), 0)

    def test_action_needed_rows_render_first_and_overflow_is_named(self):
        now = datetime(2026, 1, 1, 0, 30, tzinfo=timezone.utc)
        posted = "2026-01-01T00:00:00Z"
        rows = [InboxRow(message_id=f"m-{i}", message_type="STATUS", sender="lead",
                         posted_at=posted) for i in range(INBOX_LIMIT + 2)]
        rows.append(InboxRow(message_id="m-interrupt", message_type="REQUEST",
                             sender="lead", posted_at=posted))
        text = render_inbox(rows, board_url="https://x/176", now=now)
        body = [ln for ln in text.splitlines() if ln.startswith("  - `")]
        self.assertEqual(len(body), INBOX_LIMIT)
        self.assertIn("m-interrupt", body[0])
        self.assertIn(f"+{len(rows) - INBOX_LIMIT} more: otto comms --all", text)

    def test_stale_interrupt_escalates_louder_not_softer_on_both_sides(self):
        # The old "verify still true" softening is gone: an unanswered interrupt
        # at or past its deadline escalates, never tells the reader to doubt it.
        posted = "2026-01-01T00:00:00Z"
        row = InboxRow(message_id="m-9", message_type="REQUEST", sender="lead",
                       posted_at=posted)
        just_before = datetime(2026, 1, 1, tzinfo=timezone.utc) + STALE_INTERRUPT_AFTER \
            - timedelta(seconds=1)
        at_cutoff = datetime(2026, 1, 1, tzinfo=timezone.utc) + STALE_INTERRUPT_AFTER
        early = render_inbox([row], board_url="https://x/176", now=just_before)
        overdue = render_inbox([row], board_url="https://x/176", now=at_cutoff)
        self.assertNotIn("verify still true", early)
        self.assertNotIn("⚠ OVERDUE", early)
        self.assertNotIn("verify still true", overdue)
        self.assertIn("⚠ OVERDUE", overdue)
        self.assertIn("escalate now", overdue)

    def test_unreadable_board_is_distinct_never_empty(self):
        text = render_inbox([], board_url="https://x/176", readable=False)
        self.assertIn("could not read https://x/176", text)
        self.assertNotIn("no open mail", text)
        self.assertIn("https://x/176", text)


class ProjectInboxTest(unittest.TestCase):
    """The board is the truth; the local store is a disposable projection."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = BindingStore(Path(self.tmp.name))
        self.addCleanup(self.tmp.cleanup)

    def _msg(self, mid, *, mtype="REQUEST", frm="lead", to_role="orchestrator",
             to_session=None, reply_to=None):
        return BoardMessage(run="r-1", message_id=mid, from_role=frm, to_role=to_role,
                            message_type=mtype, reply_to=reply_to, body="x",
                            to_session=to_session)

    def _stream(self, *messages):
        return tuple((message, "2026-01-01T00:00:00Z") for message in messages)

    def test_a_deleted_store_loses_no_ask(self):
        stream = self._stream(self._msg("m-ask"), self._msg("m-status", mtype="STATUS"),
                              self._msg("m-bc", to_role="all"),
                              self._msg("m-foreign", to_role="someone-else"))
        rows = project_inbox(stream, self.store, role="orchestrator",
                             session="s-1", generation=1)
        self.assertEqual({row.message_id for row in rows}, {"m-ask", "m-status", "m-bc"})
        self.assertTrue(all(row.state == UNREAD for row in rows))
        self.assertTrue(all(row.sender == "lead" for row in rows))

    def test_a_resolution_type_is_the_board_derived_resolution(self):
        # Only ANSWER/DECISION/RULING/NACK resolve; the resolved row is dropped.
        stream = self._stream(self._msg("m-ask"),
                              self._msg("m-answer", mtype="DECISION", reply_to="m-ask"))
        rows = {row.message_id: row.state for row in project_inbox(
            stream, self.store, role="orchestrator", session="s-1", generation=1)}
        self.assertNotIn("m-ask", rows)  # resolved mail is history, not open mail
        self.assertEqual(rows["m-answer"], UNREAD)

    def test_an_ack_or_status_reply_never_resolves_the_ask(self):
        for kind in ("ACK", "NOTE", "STATUS"):
            stream = self._stream(self._msg("m-ask"),
                                  self._msg("m-ack", mtype=kind, reply_to="m-ask"))
            rows = {row.message_id: row.state for row in project_inbox(
                stream, self.store, role="orchestrator", session="s-1", generation=1)}
            self.assertEqual(rows["m-ask"], UNREAD, f"{kind} resolved the ask")

    def test_the_local_cache_supplies_the_acknowledged_step(self):
        acknowledge(self.store, message_id="m-ask", generation=1,
                    role="orchestrator", session="s-1")
        rows = project_inbox(self._stream(self._msg("m-ask")), self.store,
                             role="orchestrator", session="s-1", generation=1)
        self.assertEqual(rows[0].state, ACKNOWLEDGED)

    def test_a_message_for_another_session_is_not_projected(self):
        stream = self._stream(self._msg("m-1", to_session="s-2"))
        self.assertEqual(
            project_inbox(stream, self.store, role="orchestrator",
                          session="s-1", generation=1), [])


class DurableBoardRecordTest(unittest.TestCase):
    """CL-3a: the local store is a cache -- the board keeps the resolution.

    ``hosts.json`` is rebuilt on demand from the comments it was derived from,
    so deleting it mid-run reopens nothing the board answers and conceals
    nothing the board leaves open."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state_dir = Path(self.tmp.name)

    def _msg(self, mid, *, mtype="REQUEST", frm="lead", to_role="orchestrator",
             reply_to=None):
        return BoardMessage(run="r-1", message_id=mid, from_role=frm, to_role=to_role,
                            message_type=mtype, reply_to=reply_to, body="x")

    def _stream(self, *messages):
        return tuple((message, "2026-01-01T00:00:00Z") for message in messages)

    def test_deleting_the_store_reopens_no_answered_request_and_hides_no_ask(self):
        stream = self._stream(self._msg("ask-1"),
                              self._msg("answer-1", mtype="ANSWER", reply_to="ask-1"),
                              self._msg("ask-2"))
        store = BindingStore(self.state_dir)
        resolve(store, message_id="ask-1", generation=1, role="orchestrator",
                session="s-1", note="closed", reply_to="answer-1")
        self.assertEqual(read_row(store, "ask-1", 1).state, RESOLVED)
        # Mid-run the whole cache disappears.
        store.path.unlink()
        rebuilt = BindingStore(self.state_dir)
        rows = {row.message_id: row.state for row in project_inbox(
            stream, rebuilt, role="orchestrator", session="s-1", generation=1)}
        self.assertNotIn("ask-1", rows)          # the board's answer still closes it
        self.assertEqual(rows["ask-2"], UNREAD)  # and the open ask is not concealed


class RenderSurfaceTest(unittest.TestCase):
    """The one block, rendered into both the brief envelope and the wake seam."""

    def _rows(self):
        return [InboxRow(message_id="m-ask", message_type="REQUEST", sender="lead",
                         posted_at="2026-01-01T00:00:00Z")]

    def _now(self):
        return datetime(2026, 1, 1, 0, 30, tzinfo=timezone.utc)

    def test_brief_envelope_carries_the_block_above_the_directory(self):
        rendered = render_brief(role="worker", reference_docs={"plan": "dev/plan.md"},
                                inbox_rows=self._rows(),
                                inbox_board_url="https://x/176", inbox_now=self._now())
        self.assertTrue(rendered["ok"], rendered.get("reasons"))
        block = rendered["inbox"]
        self.assertIn("**Inbox**", block)
        self.assertIn("m-ask", block)
        envelope = rendered["layers"]["envelope"]
        self.assertIn(block.rstrip("\n"), envelope)
        self.assertLess(envelope.index("**Inbox**"),
                        envelope.index("**Who you can message**"))

    def test_wake_seam_renders_the_same_block(self):
        block = render_inbox(self._rows(), board_url="https://x/176", now=self._now())
        brief = TurnOneBrief(role="worker", session="s-1", account="acct",
                             generation=1, wake_id="w-1",
                             trigger=TriggerComment(comment_id=1, repository="o/r",
                                                    author="lead", body="wake"),
                             inbox=block)
        text = brief.render()
        self.assertIn(block.rstrip("\n"), text)
        self.assertEqual(brief.to_dict()["inbox"], block)
        self.assertLess(text.index("--- turn-1 inbox ---"),
                        text.index("--- who you can message ---"))


class IntakeDiscoveryTest(unittest.TestCase):
    """CL-5: the assignment ``intake`` table is a read-only discovery selector.

    A row names a repository and one label; discovery resolves the immutable
    ``repo_id`` and keeps only the matching observed issues. It is a query, never
    a subscription: it writes no store, moves no lifecycle row and confers no
    wake or approval, so the transport, its cursor and its ACK stay with the
    controller.
    """

    BASE = '''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"

[[role.orchestrator.lines]]
name = "lead"
to = "self"
purpose = "ask"
tier = "standard"
when = "when you need a decision"
reply_within = "3h"
'''

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.store = BindingStore(self.root)

    def issue(self, repo_id, number, labels=("intake",), repo="banodoco/otto"):
        return DiscoveredIssue(repo_id=repo_id, repo=repo, number=number,
                               labels=tuple(labels))

    def workspace(self, repo):
        (self.root / "otto.toml").write_text(
            self.BASE + '\n[bindings.boards-hosts-orchestrator]\n'
            'role = "orchestrator"\nboard = "banodoco/otto#176"\n'
            f'intake = [{{ repo = "{repo}", label = "intake" }}]\n',
            encoding="utf-8")
        return load_workspace(self.root)

    # -- acceptance -------------------------------------------------------- #

    def test_label_filtering_selects_only_matching_issues(self):
        selectors = (IntakeSelector("banodoco/otto", "intake"),)
        issues = [self.issue(99, 1, ("intake", "plan")),
                  self.issue(99, 2, ("plan",)),
                  self.issue(99, 3, ("Intake",)),
                  self.issue(99, 4, ())]
        self.assertEqual([row.number for row in
                          discover_intake(selectors, issues,
                                          repositories={"banodoco/otto": 99})],
                         [1])

    def test_a_wrong_repo_issue_is_isolated_by_the_immutable_repo_id(self):
        # A fork, a mirror or a rename can carry the very same ``owner/name``;
        # identity is the immutable ``repo_id``, so the other repository's #1 is
        # isolated rather than admitted on a shared name.
        selectors = (IntakeSelector("banodoco/otto", "intake"),)
        issues = [self.issue(99, 1), self.issue(100, 2)]
        self.assertEqual([row.number for row in
                          discover_intake(selectors, issues,
                                          repositories={"banodoco/otto": 99})],
                         [1])
        # With no directory entry the name alone selects nothing: the selector
        # is refused rather than matched by name.
        for directory in ({}, {"other/thing": 99}):
            with self.subTest(directory=directory):
                with self.assertRaises(IntakeError):
                    discover_intake(selectors, issues, repositories=directory)

    def test_a_reassignment_re_targets_the_selector(self):
        observed = [self.issue(99, 1), self.issue(101, 2, repo="banodoco/relay")]
        directory = {"banodoco/otto": 99, "banodoco/relay": 101}
        before = self.workspace("banodoco/otto").config.comms.intake_selectors()
        after = self.workspace("banodoco/relay").config.comms.intake_selectors()
        self.assertEqual([row.number for row in
                          discover_intake(before, observed, repositories=directory)],
                         [1])
        self.assertEqual([row.number for row in
                          discover_intake(after, observed, repositories=directory)],
                         [2])
        # The same applies when the directory moves the name to the id the
        # repository now carries: the resolved identity is what selects.
        moved = self.issue(500, 3)
        self.assertEqual([row.number for row in
                          discover_intake(before, observed + [moved],
                                          repositories={"banodoco/otto": 500})],
                         [3])

    def test_a_duplicate_intake_row_is_deduplicated(self):
        row = IntakeSelector("banodoco/otto", "intake")
        issues = [self.issue(99, 1), self.issue(99, 2, ("plan",))]
        self.assertEqual([item.number for item in
                          discover_intake((row, row, row), issues,
                                          repositories={"banodoco/otto": 99})],
                         [1])
        # Two rows of the same repository and different labels both select, and
        # an issue carrying both is still discovered once.
        both = (row, IntakeSelector("banodoco/otto", "plan"))
        self.assertEqual([item.number for item in
                          discover_intake(both, issues,
                                          repositories={"banodoco/otto": 99})],
                         [1, 2])

    def test_the_selector_never_wakes_and_never_approves(self):
        # A lifecycle row is live in the one store this module sanctions; the
        # discovery read must leave it -- and the store -- exactly as it found it.
        acknowledge(self.store, message_id="m-1", generation=1, role="lead",
                    session="s-1")
        before = dict(self.store.data)
        selectors = (IntakeSelector("banodoco/otto", "approve"),)
        issues = [self.issue(99, 1, ("approve",))]
        discovered = discover_intake(selectors, issues,
                                     repositories={"banodoco/otto": 99})
        # Discovery is a pure query: the same answer, no state consulted.
        self.assertEqual(discovered,
                         discover_intake(selectors, issues,
                                         repositories={"banodoco/otto": 99}))
        self.assertEqual([row.number for row in discovered], [1])
        # Nothing was written: no cursor, no ACK, no lifecycle move, no approval.
        self.assertEqual(dict(self.store.data), before)
        self.assertEqual(read_row(self.store, "m-1", 1).state, ACKNOWLEDGED)
        # A discovered issue is discovery facts only -- never a lifecycle or
        # inbox row, so it carries no state and no wake decision.
        self.assertNotIsInstance(discovered[0], (InboxRow, LifecycleRow))
        self.assertEqual(discovered[0].labels, ("approve",))

    def test_an_observed_issue_without_an_immutable_identity_is_refused(self):
        selectors = (IntakeSelector("banodoco/otto", "intake"),)
        for issue in ({"repo": "banodoco/otto", "number": 1, "labels": ["intake"]},
                      {"repo_id": 0, "repo": "banodoco/otto", "number": 1},
                      {"repo_id": 99, "repo": "banodoco/otto"},
                      {"repo_id": 99, "repo": "otto", "number": 1},
                      {"repo_id": 99, "repo": "banodoco/otto", "number": 1,
                       "labels": "intake"}):
            with self.subTest(issue=issue):
                with self.assertRaises(IntakeError):
                    discover_intake(selectors, [issue],
                                    repositories={"banodoco/otto": 99})

    def test_a_mapping_observation_resolves_the_same_way(self):
        selectors = (IntakeSelector("banodoco/otto", "intake"),)
        observed = {"repo_id": 99, "repo": "banodoco/otto", "number": 7,
                    "labels": ["intake"]}
        self.assertEqual(discover_intake(selectors, [observed],
                                         repositories={"banodoco/otto": 99}),
                         [self.issue(99, 7)])
        self.assertEqual(resolve_intake(selectors[0],
                                        repositories={"banodoco/otto": 99}), 99)


if __name__ == "__main__":
    unittest.main()
