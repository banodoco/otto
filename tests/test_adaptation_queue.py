"""PK-11b: the durable adaptation queue, its clock and the generic ``obligation``.

Covers the row's focused proof (pack contract §6, §10, §15): a decline stays
visible until it is reopened; concurrent reads never reset the durable clock;
parallel shards and parallel writers never lose a record; the 24-hour boundary,
a clear and a reopen are each exercised with an injected clock (no sleeping);
and routing reads comms for line and session resolution and the runtime for
wakes and leases through the existing interfaces, adds no second queue or
scheduler, and routes every obligation to exactly one owner — once per cause.

The CLI surface is exercised through ``otto packs status``/``decline``/``reopen``,
which live in ``otto/pack_cli.py``; ``otto/cli.py`` is untouched.
"""
from __future__ import annotations

import ast
import contextlib
import io
import json
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from otto import adaptations as A
from otto.packs.delivery import dispatch_queues as Dq
from otto import wake
from otto.cli import main
from otto.pack_manifest import pack_digest

REPO_ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)


def at(hours: float = 0.0, *, base: datetime = T0) -> datetime:
    return base + timedelta(hours=hours)


def item(semantic: str = "cost-drivers", *, pack: str = "cost-accounting",
         role: str = "orchestrator", due: str = "daily", state: str = "selected",
         causes: tuple[str, ...] = ("select",)) -> A.QueueItem:
    return A.QueueItem(pack=pack, semantic=semantic, role=role, due=due, clear="cleared",
                       state=state, causes=causes)


def shard(semantic: str = "cost-drivers", *, state: str = "selected",
          pack: str = "cost-accounting") -> A.Shard:
    return A.Shard(pack=pack, semantic=semantic, state=state,
                   prior_revision="p" * 40, prior_digest="d" * 64,
                   target_revision="t" * 40, approval="owner:issue#1")


class TempMixin(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()


# --------------------------------------------------------------------------- #
# the durable clock
# --------------------------------------------------------------------------- #

class ClockTests(TempMixin):
    def test_a_new_opening_starts_the_clock_at_now(self):
        queue = A.advance_queue(A.Queue(), [item()], now=T0)
        self.assertEqual(queue.items[0].opened_at, T0.isoformat())
        self.assertEqual(queue.items[0].recorded_at, T0.isoformat())

    def test_the_queue_lives_at_the_plans_one_runtime_path(self):
        self.assertEqual(A.QUEUE_FILE, ".otto/state/queue.toml")
        self.assertEqual(A.queue_path(self.root),
                         self.root / ".otto" / "state" / "queue.toml")
        self.assertTrue(A.is_gitignored(A.QUEUE_FILE))
        self.assertFalse(A.is_tracked(A.QUEUE_FILE))
        # A decline is authored state, so it is tracked rather than gitignored.
        declined = A.shard_path(self.root, "cost-accounting", "cost-drivers")
        self.assertTrue(A.is_tracked(declined.relative_to(self.root)))

    def test_a_repeated_read_never_resets_the_clock(self):
        opened = A.advance_queue(A.Queue(), [item()], now=T0)
        A.write_queue(self.root, opened)
        # A second refresh, a day later, still carries the first clock.
        later = A.advance_queue(A.read_queue(self.root), [item()], now=at(25))
        self.assertEqual(later.items[0].opened_at, T0.isoformat())
        self.assertEqual(A.read_queue(self.root).items[0].opened_at, T0.isoformat())
        self.assertEqual(len(later.items), 1)

    def test_concurrent_readers_and_writers_never_move_the_clock(self):
        A.write_queue(self.root, A.advance_queue(A.Queue(), [item()], now=T0))
        barrier = threading.Barrier(6)

        def refresh(index: int) -> None:
            barrier.wait()
            for _ in range(4):
                previous = A.read_queue(self.root)
                queue = A.advance_queue(previous, [item()], now=at(index + 1))
                A.write_queue(self.root, queue, previous=previous)

        threads = [threading.Thread(target=refresh, args=(index,)) for index in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        stored = A.read_queue(self.root)
        self.assertEqual(len(stored.items), 1)
        self.assertEqual(stored.items[0].opened_at, T0.isoformat())

    def test_a_racing_writer_cannot_move_the_clock_forward(self):
        # Writer A opens at T0 and persists it. Writer B, which read an empty
        # queue before that, opens at T0+1h: the earlier clock wins, so the
        # deadline B would have moved is not moved.
        A.write_queue(self.root, A.advance_queue(A.Queue(), [item()], now=T0))
        stale = A.advance_queue(A.Queue(), [item()], now=at(1))
        A.write_queue(self.root, stale, previous=A.Queue())
        stored = A.read_queue(self.root)
        self.assertEqual(len(stored.items), 1)
        self.assertEqual(stored.items[0].opened_at, T0.isoformat())

    def test_a_writer_that_read_the_record_cannot_move_its_clock_forward(self):
        # A opens at T0+6h and persists it; B reads that record; C, which read an
        # empty queue, persists the same identity at T0+1h. B's later write must
        # keep the *earlier* clock even though B saw the identity in its own read:
        # a writer that may not raise the clock may not lower it either.
        A.write_queue(self.root, A.advance_queue(A.Queue(), [item()], now=at(6)),
                      previous=A.Queue())
        seen = A.read_queue(self.root)
        later = A.advance_queue(seen, [item()], now=at(12))
        A.write_queue(self.root, A.advance_queue(A.Queue(), [item()], now=at(1)),
                      previous=A.Queue())
        A.write_queue(self.root, later, previous=seen)
        stored = A.read_queue(self.root)
        self.assertEqual([entry.opened_at for entry in stored.items], [at(1).isoformat()])
        self.assertEqual(stored.items[0].due_at(), at(1) + timedelta(hours=24))

    def test_a_clear_removes_the_item_and_a_reopen_starts_a_fresh_clock(self):
        first = A.advance_queue(A.Queue(), [item()], now=T0)
        A.write_queue(self.root, first, previous=A.Queue())
        self.assertEqual(A.read_queue(self.root).items, first.items)
        # The cause ended: the item is absent from `raised`, so it is cleared.
        cleared = A.advance_queue(A.read_queue(self.root), [], now=at(2))
        A.write_queue(self.root, cleared, previous=first)
        self.assertEqual(A.read_queue(self.root).items, ())
        # It is due again later, and its clock starts over.
        reopened = A.advance_queue(A.read_queue(self.root), [item()], now=at(3))
        self.assertEqual(reopened.items[0].opened_at, at(3).isoformat())

    def test_a_queue_round_trips_byte_for_byte(self):
        queue = A.advance_queue(A.Queue(), [item(causes=("fact", "update"))], now=T0)
        A.write_queue(self.root, queue)
        self.assertEqual(A.read_queue(self.root), queue)
        self.assertEqual(A.render_queue(A.read_queue(self.root)), A.render_queue(queue))

    def test_an_unreadable_clock_or_rule_is_refused_by_name(self):
        with self.assertRaises(A.AdaptationRefused) as clock:
            A.advance_queue(A.Queue(), [item()], now="2026-01-01 00:00:00")
        self.assertEqual(clock.exception.code, "clock")
        with self.assertRaises(A.AdaptationRefused) as rule:
            A.advance_queue(A.Queue(), [item(due="fortnightly")], now=T0)
        self.assertEqual(rule.exception.code, "due-rule")
        self.assertIn("fortnightly", str(rule.exception))
        with self.assertRaises(A.AdaptationRefused) as state:
            A.advance_queue(A.Queue(), [item(state="nonsense")], now=T0)
        self.assertEqual(state.exception.code, "pass-state")

    def test_a_broken_queue_file_is_refused_rather_than_ignored(self):
        path = A.queue_path(self.root)
        path.parent.mkdir(parents=True)
        path.write_text("[[item]]\nsemantic = 'x'\n", encoding="utf-8")
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.read_queue(self.root)
        self.assertEqual(caught.exception.code, "queue")


# --------------------------------------------------------------------------- #
# the 24-hour boundary and non-duplicated escalation
# --------------------------------------------------------------------------- #

class BoundaryTests(TempMixin):
    def test_daily_is_exact_at_24_hours(self):
        first = A.advance_queue(A.Queue(), [item(causes=("update",))], now=T0)
        just_before = A.advance_queue(first, [item(causes=("update",))],
                                      now=at(24) - timedelta(seconds=1))
        self.assertEqual(just_before.items[0].escalated, ())
        self.assertFalse(first.items[0].overdue(now=at(24) - timedelta(seconds=1)))
        at_boundary = A.advance_queue(first, [item(causes=("update",))], now=at(24))
        self.assertEqual(at_boundary.items[0].escalated, ("update",))
        self.assertTrue(at_boundary.items[0].overdue(now=at(24)))

    def test_the_same_cause_never_escalates_twice(self):
        first = A.advance_queue(A.Queue(), [item(causes=("update",))], now=T0)
        once = A.advance_queue(first, [item(causes=("update",))], now=at(25))
        twice = A.advance_queue(once, [item(causes=("update",))], now=at(100))
        self.assertEqual(once.items[0].escalated, ("update",))
        self.assertEqual(twice.items[0].escalated, ("update",))
        self.assertEqual(len(twice.items), 1)
        self.assertEqual(A.advance_queue(twice, [item(causes=("update",))], now=at(200))
                         .items[0].escalated, ("update",))

    def test_an_unknown_cause_is_refused_by_name(self):
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.winning_cause(["made-up"])
        self.assertEqual(caught.exception.code, "cause")
        self.assertIn("made-up", str(caught.exception))
        with self.assertRaises(A.AdaptationRefused):
            A.advance_queue(A.Queue(), [item(causes=("made-up",))], now=T0)

    def test_periods_are_closed_and_ordered_by_severity(self):
        self.assertEqual(A.period_seconds("hourly"), 3600)
        self.assertEqual(A.period_seconds("daily"), 86400)
        self.assertEqual(A.period_seconds("weekly"), 604800)
        self.assertEqual(A.period_seconds({"seconds": 30}), 30)
        self.assertEqual(A.winning_cause(["fact", "update"]), "update")
        self.assertEqual(A.winning_cause(["update", "fact"]), "update")
        self.assertEqual(A.winning_cause(["select", "missing-history"]), "missing-history")
        self.assertEqual(A.winning_cause([]), "")
        self.assertEqual(set(A.CAUSE_PRECEDENCE), set(A.TRIGGERS))
        self.assertEqual(A.CAUSE_PRECEDENCE[:3], ("missing-history", "remove", "update"))

    def test_an_hourly_period_escalates_on_its_own_boundary(self):
        first = A.advance_queue(A.Queue(), [item(due="hourly", causes=("fact",))], now=T0)
        self.assertEqual(A.advance_queue(first, [item(due="hourly", causes=("fact",))],
                                         now=T0 + timedelta(minutes=59)).items[0].escalated,
                         ())
        self.assertEqual(A.advance_queue(first, [item(due="hourly", causes=("fact",))],
                                         now=T0 + timedelta(hours=1)).items[0].escalated,
                         ("fact",))


# --------------------------------------------------------------------------- #
# parallel shards and parallel writers
# --------------------------------------------------------------------------- #

class ParallelWriterTests(TempMixin):
    def test_separate_shards_never_conflict(self):
        def write(index: int) -> None:
            A.write_shard(self.root, shard(f"pass-{index}", pack=f"pack-{index}"))

        threads = [threading.Thread(target=write, args=(index,)) for index in range(12)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(A.declined_passes(self.root), ())
        for index in range(12):
            loaded = A.load_shard(self.root, f"pack-{index}", f"pass-{index}")
            self.assertEqual(loaded.state, "selected")

    def test_interleaved_writers_never_lose_a_record(self):
        workers = 8
        barrier = threading.Barrier(workers)
        failures: list[BaseException] = []

        def write(index: int) -> None:
            mine = item(f"pass-{index}", pack=f"pack-{index}")
            try:
                barrier.wait()
                for _ in range(4):
                    previous = A.read_queue(self.root)
                    # The caller recomputes its own record from the tree; anything
                    # else on disk is another writer's and must survive the merge.
                    raised = [entry for entry in previous.items
                              if entry.identity != mine.identity]
                    raised.append(mine)
                    A.write_queue(self.root, A.advance_queue(previous, raised, now=T0),
                                  previous=previous)
            except BaseException as exc:  # a writer that fails is a failure, not noise
                failures.append(exc)

        threads = [threading.Thread(target=write, args=(index,)) for index in range(workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(failures, [])
        stored = A.read_queue(self.root)
        self.assertEqual({entry.semantic for entry in stored.items},
                         {f"pass-{index}" for index in range(workers)})
        self.assertEqual(len(stored.items), workers)
        # A racing writer may not move the clock: every record keeps the one
        # opening the first writer observed, and no cause escalated twice.
        self.assertEqual({entry.opened_at for entry in stored.items}, {T0.isoformat()})
        self.assertEqual({entry.escalated for entry in stored.items}, {()})

    def test_a_write_never_leaves_a_partial_file(self):
        # Every reader sees a whole queue (a rename, not a truncate-and-write).
        A.write_queue(self.root, A.advance_queue(A.Queue(), [item()], now=T0))
        observed = []
        stop = threading.Event()

        def reader() -> None:
            while not stop.is_set():
                observed.append(A.read_queue(self.root))

        thread = threading.Thread(target=reader)
        thread.start()
        try:
            for hour in range(1, 6):
                A.write_queue(self.root, A.advance_queue(
                    A.read_queue(self.root), [item()], now=at(hour)))
        finally:
            stop.set()
            thread.join()
        self.assertTrue(observed)
        self.assertEqual({tuple(entry.identity for entry in queue.items)
                          for queue in observed}, {(("cost-accounting", "cost-drivers"),)})


# --------------------------------------------------------------------------- #
# declines: the one legal skip, visible until reopened
# --------------------------------------------------------------------------- #

class DeclineTests(TempMixin):
    def test_a_decline_is_a_visible_shard_with_its_authority(self):
        path = A.decline_pass(self.root, shard(), authority="owner:issue#7")
        self.assertTrue(path.is_file())
        loaded = A.load_shard(self.root, "cost-accounting", "cost-drivers")
        self.assertEqual(loaded.state, "declined")
        self.assertEqual(loaded.approval, "owner:issue#7")
        self.assertEqual([(s.pack, s.semantic) for s in A.declined_passes(self.root)],
                         [("cost-accounting", "cost-drivers")])

    def test_a_decline_survives_a_queue_advance_and_a_clear(self):
        A.decline_pass(self.root, shard(), authority="owner:issue#7")
        first = A.advance_queue(A.Queue(), [item()], now=T0)
        A.write_queue(self.root, first)
        cleared = A.advance_queue(A.read_queue(self.root), [], now=at(30))
        A.write_queue(self.root, cleared, previous=first)
        self.assertEqual(A.read_queue(self.root).items, ())
        # The skip is still visible: nothing silently returns it to work.
        self.assertEqual([s.state for s in A.declined_passes(self.root)], ["declined"])

    def test_an_empty_authority_is_refused(self):
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.decline_pass(self.root, shard(), authority="  ")
        self.assertEqual(caught.exception.code, "decline-authority")

    def test_an_illegal_decline_is_refused_by_the_closed_machine(self):
        A.write_shard(self.root, shard(state="superseded"))
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.decline_pass(self.root, shard(state="superseded"), authority="owner:issue#7")
        self.assertEqual(caught.exception.code, "illegal-transition")

    def test_reopen_returns_the_pass_to_selected(self):
        A.decline_pass(self.root, shard(), authority="owner:issue#7")
        reopened = A.reopen_pass(self.root, "cost-accounting", "cost-drivers")
        self.assertEqual(reopened.state, "selected")
        self.assertEqual(A.declined_passes(self.root), ())
        self.assertEqual(A.load_shard(self.root, "cost-accounting", "cost-drivers").state,
                         "selected")

    def test_reopening_a_missing_shard_is_a_named_integrity_failure(self):
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.reopen_pass(self.root, "cost-accounting", "cost-drivers")
        self.assertEqual(caught.exception.code, "missing-shard")


# --------------------------------------------------------------------------- #
# the generic obligation: one owner, comms and runtime readers, no second queue
# --------------------------------------------------------------------------- #

class RoutingTests(unittest.TestCase):
    """The route is the engine's: one owner per identity, over the one base queue."""

    def escalated(self, hours: float = 25):
        first = A.advance_queue(A.Queue(), [item(causes=("update",))], now=T0)
        return A.advance_queue(first, [item(causes=("update",))], now=at(hours)), first

    def test_exactly_one_owner_per_obligation(self):
        queue, _ = self.escalated(hours=1)
        view = A.route_adaptation_queue(queue, now=at(1))
        self.assertIsInstance(view, A.RoutedQueue)
        self.assertTrue(all(isinstance(entry, A.RoutedPass) for entry in view.entries))
        self.assertEqual([entry.owner_role for entry in view.entries], ["orchestrator"])
        self.assertEqual(len({entry.identity for entry in view.entries}), 1)
        self.assertEqual(view.counts_by_owner(), {"orchestrator": 1})

    def test_the_route_projects_the_queue_payload_the_verb_prints(self):
        queue, _ = self.escalated(hours=1)
        entry = A.route_adaptation_queue(queue, now=at(1)).entries[0]
        self.assertEqual(set(entry.to_dict()), {
            "identity", "obligation_id", "signal_id", "scope", "subject", "owner_role",
            "action", "opened_at", "due_at", "due_basis", "elapsed_opportunities",
            "served_slots", "overdue", "escalated_from", "escalation", "evidence",
            "coverage"})
        self.assertEqual(entry.to_dict()["identity"],
                         ["obligation", "cost-accounting", "cost-drivers", "daily"])
        self.assertEqual(entry.to_dict()["action"], "cleared")  # the declared clear

    def test_a_repeated_read_is_identical_and_escalates_once(self):
        queue, _ = self.escalated()
        readers = dict(escalation=lambda role: ("orchestrator", "lead"))
        first = A.route_adaptation_queue(queue, now=at(25), **readers)
        second = A.route_adaptation_queue(queue, now=at(25), **readers)
        self.assertEqual(first, second)
        copies = [entry for entry in first.for_role("lead") if entry.escalated_from]
        self.assertEqual(len(copies), 1)
        self.assertEqual(copies[0].escalated_from, "orchestrator")
        self.assertEqual(copies[0].owner_role, "orchestrator")
        self.assertEqual(copies[0].identity, ("obligation", "cost-accounting", "cost-drivers",
                                              "daily"))

    def test_escalations_group_the_copies_by_the_role_that_sees_them(self):
        queue, _ = self.escalated()
        view = A.route_adaptation_queue(
            queue, escalation=lambda role: ("orchestrator", "lead", "owner"), now=at(25))
        copies = view.escalations()
        # One level up only: the copy is visibility for `lead`, never a new owner.
        self.assertEqual([copy.escalated_from for copy in copies], ["orchestrator"])
        self.assertEqual([copy.owner_role for copy in copies], ["orchestrator"])
        self.assertEqual({copy.identity for copy in copies},
                         {entry.identity for entry in view.entries})
        self.assertEqual(copies[0].escalation, ("orchestrator", "lead", "owner"))

    def test_a_cause_that_has_not_escalated_raises_no_copy(self):
        queue, _ = self.escalated(hours=1)  # inside the period: nothing escalated
        view = A.route_adaptation_queue(queue, escalation=lambda role: ("lead",), now=at(1))
        self.assertEqual([entry.escalation for entry in view.entries], [()])
        self.assertEqual([entry for entry in view.for_role("lead")
                          if entry.escalated_from], [])

    def test_the_winning_cause_alone_escalates(self):
        causes = ("select", "missing-history", "update")
        first = A.advance_queue(A.Queue(), [item(causes=causes)], now=T0)
        queue = A.advance_queue(first, [item(causes=causes)], now=at(25))
        self.assertEqual(queue.items[0].escalated, ("missing-history",))
        self.assertEqual(queue.items[0].cause, "missing-history")

    def test_routing_reads_comms_for_the_line_and_the_session(self):
        queue, _ = self.escalated()
        calls = []

        def line(role, purpose):
            calls.append(("line", role, purpose))
            return "orchestrator@projects"

        def session(role):
            calls.append(("session", role))
            return "session-orch-1"

        view = A.route_adaptation_queue(
            queue, line=line, session=session, escalation=lambda role: ("lead",), now=at(25))
        self.assertIn(("line", "orchestrator", A.ESCALATION_PURPOSE), calls)
        self.assertIn(("session", "orchestrator"), calls)
        self.assertEqual(view.entries[0].evidence,
                         ("line:orchestrator@projects", "session:session-orch-1"))

    def test_routing_reads_the_runtime_for_a_live_lease_and_a_wake(self):
        queue, _ = self.escalated()
        observed = []

        def lease(role, scope):
            observed.append(("lease", role, scope))
            return object()  # a live lease: the owner is on it

        def wake(role, scope):
            observed.append(("wake", role, scope))
            return "wake-3@1767225600"

        view = A.route_adaptation_queue(
            queue, scope="workspace:demo", lease=lease, wake=wake,
            escalation=lambda role: ("lead",), now=at(25))
        self.assertEqual(observed, [("lease", "orchestrator", "workspace:demo"),
                                    ("wake", "orchestrator", "workspace:demo")])
        self.assertEqual(view.entries[0].evidence, ("wake:wake-3@1767225600",))
        # A leased obligation is not escalated again.
        self.assertEqual(view.entries[0].escalation, ())
        self.assertEqual([entry for entry in view.for_role("lead")
                          if entry.escalated_from], [])

    def test_the_runtime_readers_project_the_one_lease_document(self):
        """One store, two readers: the runtime's own record, read and never written.

        ``otto.wake`` owns the write side, so the read model is bound to the
        document its ``LeaseStore`` actually writes rather than to a copy of it.
        """
        path = Path(tempfile.mkdtemp()) / "leases.json"
        store = wake.LeaseStore(path)
        opened = time.time()
        store.acquire(role="orchestrator", session="session-orch-1", account="acct-1",
                      wake_id="wake-3", now=opened)
        lease, observe = A.runtime_lease_readers(path)
        held = lease("orchestrator", "workspace:demo")
        self.assertIsNotNone(held)
        self.assertEqual((held.role, held.wake_id), ("orchestrator", "wake-3"))
        self.assertEqual(observe("orchestrator", "workspace:demo"),
                         f"wake-3@{int(opened)}")
        # Another role is never the holder, and a lapsed or released hold is not
        # an owner being worked.
        self.assertIsNone(lease("accountant", "workspace:demo"))
        self.assertFalse(A.RuntimeLease("orchestrator", "wake-3", opened - 1000.0,
                                        900.0).live(opened))
        self.assertFalse(A.RuntimeLease("orchestrator", "wake-3", opened, 900.0,
                                        released_at=opened).live(opened))
        # The same document read straight: one record, the runtime's keys.
        self.assertEqual(A.read_runtime_lease(path),
                         A.RuntimeLease("orchestrator", "wake-3", opened, 900.0))
        # A store that cannot be read proves nothing, and invents no reader.
        corrupt = path.parent / "corrupt.json"
        corrupt.write_text("{not json", encoding="utf-8")
        self.assertIsNone(A.read_runtime_lease(corrupt))
        self.assertIsNone(A.read_runtime_lease(path.parent / "absent.json"))
        self.assertIsNone(A.read_runtime_lease(None))
        self.assertEqual(A.runtime_lease_readers(None), (None, None))
        unreadable = A.runtime_lease_readers(corrupt)
        self.assertIsNone(unreadable[0]("orchestrator", "workspace:demo"))
        self.assertIsNone(unreadable[1]("orchestrator", "workspace:demo"))

    def test_the_runtime_readers_observe_nothing_for_a_lapsed_or_released_hold(self):
        """One liveness test for both readers: no hold, no holder and no evidence."""
        path = Path(tempfile.mkdtemp()) / "leases.json"
        store = wake.LeaseStore(path)
        now = time.time()
        store.acquire(role="orchestrator", session="session-orch-1", account="acct-1",
                      wake_id="wake-3", now=now - 1000.0, ttl_seconds=900.0)
        lease, observe = A.runtime_lease_readers(path)
        self.assertIsNone(lease("orchestrator", "workspace:demo"))
        self.assertIsNone(observe("orchestrator", "workspace:demo"))
        # ... and a released hold is nobody's, however recently it was given up.
        store.release(store.read(), now=now)
        lease, observe = A.runtime_lease_readers(path)
        self.assertIsNone(lease("orchestrator", "workspace:demo"))
        self.assertIsNone(observe("orchestrator", "workspace:demo"))

    def test_the_route_scope_contract_matches_the_dispatch_view(self):
        """One scope spelling: this route and the dispatch views agree, by binding."""
        from otto.packs.delivery import dispatch_types as Dt
        for scope in ("workspace:demo", "release:v1.2", "lane:pk-11b", "project:x"):
            self.assertEqual(A.canonical_scope(scope), Dt.canonical_scope(scope))
        for refused in ("nonsense", "workspace:", "workspace:a b", "", None, 7):
            with self.assertRaises(ValueError):
                A.canonical_scope(refused)
            with self.assertRaises(ValueError):
                Dt.canonical_scope(refused)

    def test_a_lapsed_lease_does_not_suppress_the_escalation(self):
        queue, _ = self.escalated()
        view = A.route_adaptation_queue(
            queue, lease=lambda role, scope: None, escalation=lambda role: ("lead",),
            now=at(25))
        self.assertEqual(view.entries[0].escalation, ("lead",))

    def test_a_declined_or_superseded_pass_owes_nothing(self):
        queue = A.Queue((item(state="declined"), item("other", state="superseded")))
        view = A.route_adaptation_queue(queue, now=at(25))
        self.assertEqual(view.entries, ())

    def test_an_unmapped_scope_is_refused(self):
        queue, _ = self.escalated()
        with self.assertRaises(ValueError):
            A.route_adaptation_queue(queue, scope="nonsense", now=at(25))

    def test_the_period_boundary_is_the_routes_own_clock(self):
        queue, _ = self.escalated(hours=1)
        self.assertFalse(A.route_adaptation_queue(queue, now=at(23)).entries[0].overdue)
        self.assertTrue(A.route_adaptation_queue(queue, now=at(24)).entries[0].overdue)


class NoSecondQueueOrSchedulerTests(unittest.TestCase):
    """Routing reuses the one base queue and the due core; nothing ticks."""

    def test_adaptations_defines_no_scheduler(self):
        tree = ast.parse((REPO_ROOT / "otto" / "adaptations.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
        for module in ("sched", "asyncio", "croniter", "apscheduler", "threading",
                       "multiprocessing"):
            self.assertNotIn(module, imported)
        for name in ("Scheduler", "schedule", "cron", "tick", "Timer"):
            self.assertFalse(hasattr(A, name), f"adaptations must not define {name}")

    def test_dispatch_queues_defines_no_second_queue(self):
        for name in ("Queue", "AdaptationQueue", "Scheduler", "schedule", "cron"):
            self.assertFalse(hasattr(Dq, name), f"dispatch_queues must not define {name}")

    def test_pack_cli_owns_the_pack_surface(self):
        source = (REPO_ROOT / "otto" / "pack_cli.py").read_text(encoding="utf-8")
        for verb in ('"status"', '"decline"', '"reopen"'):
            self.assertIn(verb, source)
        cli = (REPO_ROOT / "otto" / "cli" / "__init__.py").read_text(encoding="utf-8")
        self.assertNotIn("adaptations", cli)


# --------------------------------------------------------------------------- #
# the CLI surface, through `otto packs`
# --------------------------------------------------------------------------- #

WORKSPACE = 'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'
SELECTION = ('[[packs]]\nid = "cost-accounting"\norigin = "local"\n'
             'path = ".otto/packs/cost-accounting"\n')
PACK = """version = 1
id = "cost-accounting"
name = "Cost accounting"
applies_to = "*"

# The pack declares the role its obligations name: contract §14 refuses an
# obligation whose role no contribution provides, so a fixture that omitted
# ``[contributes.roles.accountant]`` would describe a held, not a routed, route.
[contributes.roles.accountant]
description = "Portfolio cost reconciliation."

[[contributes.obligations]]
id = "reconcile-daily"
role = "accountant"
due = "daily"
clear = "period-reconciled"

[[contributes.obligations]]
id = "review-weekly"
role = "accountant"
due = "weekly"
clear = "week-reviewed"
"""


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / "otto.toml").write_text(WORKSPACE + SELECTION, encoding="utf-8")
        self.pack = self.root / ".otto" / "packs" / "cost-accounting"
        self.pack.mkdir(parents=True)
        (self.pack / "pack.toml").write_text(PACK, encoding="utf-8")

    def invoke(self, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                status = main(["--root", str(self.root), "packs", *argv])
            except SystemExit as exc:
                status = exc.code
        return status, out.getvalue(), err.getvalue()

    def test_status_routes_each_declared_obligation_to_one_owner(self):
        status, out, err = self.invoke("status", "--now", T0.isoformat(), "--json")
        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["queue"], A.QUEUE_FILE)
        self.assertEqual({entry["owner_role"] for entry in payload["entries"]},
                         {"accountant"})
        self.assertEqual(len(payload["entries"]), 2)
        self.assertEqual(payload["declined"], [])
        self.assertEqual(payload["escalated"], [])
        # The durable clock is on disk and is the injected one.
        stored = A.read_queue(self.root)
        self.assertEqual({entry.opened_at for entry in stored.items}, {T0.isoformat()})

    def test_the_clock_survives_a_later_run_and_escalates_once(self):
        self.invoke("status", "--now", T0.isoformat())
        status, out, err = self.invoke("status", "--now", at(25).isoformat(), "--json")
        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertEqual({entry["opened_at"][:19] for entry in payload["entries"]},
                         {T0.isoformat()[:19]})
        # The daily boundary has passed; the weekly one has not.
        overdue = {entry["obligation_id"]: entry["overdue"] for entry in payload["entries"]}
        self.assertEqual(overdue,
                         {"obligation:cost-accounting:reconcile-daily:daily": True,
                          "obligation:cost-accounting:review-weekly:weekly": False})
        daily = A.read_queue(self.root).get("cost-accounting", "reconcile-daily")
        weekly = A.read_queue(self.root).get("cost-accounting", "review-weekly")
        self.assertEqual(daily.escalated, ("select",))
        self.assertEqual(weekly.escalated, ())  # a weekly period is not due yet
        # Nothing in the payload escalates to nobody: the chain is not declared.
        self.assertEqual(payload["escalated"], [])

    def test_a_declined_pass_stays_visible_and_a_reopen_returns_it(self):
        A.write_shard(self.root, self.recorded(pack_digest(self.pack)))
        status, out, err = self.invoke(
            "decline", "cost-accounting", "cost-drivers",
            "--authority", "owner:issue#7", "--json")
        self.assertEqual(status, 0, err)
        self.assertEqual(json.loads(out)["state"], "declined")
        status, out, err = self.invoke("status", "--json")
        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertEqual([row["pass"] for row in payload["declined"]], ["cost-drivers"])
        self.assertEqual(payload["declined"][0]["authority"], "owner:issue#7")
        # The skipped pass owes no work, so it is absent from the queue itself.
        self.assertEqual(self.recorded_ids(out), [])
        status, out, err = self.invoke("reopen", "cost-accounting", "cost-drivers", "--json")
        self.assertEqual(status, 0, err)
        status, out, err = self.invoke("status", "--json")
        self.assertEqual(json.loads(out)["declined"], [])
        self.assertEqual(self.recorded_ids(out),
                         ["adaptation-due:cost-accounting/cost-drivers"])

    def test_a_declined_pass_owes_nothing_even_when_its_inputs_moved(self):
        # The shard keeps the inputs the pass relied on, so the pack move that
        # would re-open it is still recorded after the skip: the decline wins
        # until a reopen, which is what "stays visible until cleared" means.
        A.decline_pass(self.root, self.recorded("moved", state="selected"),
                       authority="owner:issue#7")
        status, out, err = self.invoke("status", "--now", T0.isoformat(), "--json")
        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertEqual(self.recorded_ids(out), [])
        self.assertEqual([row["pass"] for row in payload["declined"]], ["cost-drivers"])
        # ... and the reopened pass is due by that act alone, at a fresh opening.
        status, out, err = self.invoke("reopen", "cost-accounting", "cost-drivers", "--json")
        self.assertEqual(status, 0, err)
        status, out, err = self.invoke("status", "--now", T0.isoformat(), "--json")
        self.assertEqual(self.recorded_ids(out),
                         ["adaptation-due:cost-accounting/cost-drivers"])

    def test_a_superseded_pass_owes_nothing(self):
        # A retired pass is not work: like a skip it raises no queue record, and
        # unlike a skip it is not even visible as a decline.
        A.write_shard(self.root, self.recorded("moved", state="superseded"))
        status, out, err = self.invoke("status", "--now", T0.isoformat(), "--json")
        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertEqual(self.recorded_ids(out), [])
        self.assertEqual(payload["declined"], [])
        self.assertEqual(len(payload["entries"]), 2)  # the declarations only
        self.assertIsNone(A.read_queue(self.root).get("cost-accounting", "cost-drivers"))

    def test_declining_a_declared_obligation_is_refused(self):
        status, out, err = self.invoke(
            "decline", "cost-accounting", "reconcile-daily",
            "--authority", "owner:issue#7")
        self.assertEqual(status, 1)
        self.assertIn("declared obligation, not a pass", err)

    def test_a_decline_for_an_unselected_pack_is_refused(self):
        status, out, err = self.invoke("decline", "nope", "pass", "--authority", "owner:issue#7")
        self.assertEqual(status, 1)
        self.assertIn("refused", err)

    def test_status_reads_a_lease_store_without_writing_it(self):
        lease = self.root / "leases.json"
        status, out, err = self.invoke("status", "--lease-store", str(lease), "--json")
        self.assertEqual(status, 0, err)
        self.assertFalse(lease.exists())

    def test_a_workspace_with_no_lease_store_yields_no_runtime_reader(self):
        with mock.patch.object(A, "route_adaptation_queue",
                               wraps=A.route_adaptation_queue) as spy:
            status, out, err = self.invoke("status", "--json")
        self.assertEqual(status, 0, err)
        self.assertTrue(spy.called)
        self.assertIsNone(spy.call_args.kwargs["lease"])
        self.assertIsNone(spy.call_args.kwargs["wake"])
        # ... and the comms readers are always the workspace's own projection.
        self.assertTrue(callable(spy.call_args.kwargs["line"]))

    # -- the recomputed sources: declared obligations and recorded passes --- #

    def recorded(self, revision: str, *, semantic: str = "cost-drivers",
                 state: str = "applied") -> A.Shard:
        """A tracked shard recording one pass and the ``pack:`` input it relied on."""
        return A.Shard(
            pack="cost-accounting", semantic=semantic, state=state,
            prior_revision="p" * 40, prior_digest="d" * 64, target_revision="t" * 40,
            approval="owner:issue#1",
            bindings=(A.BindingInputs(
                "reconcile", (A.Input("pack:cost-accounting", revision),)),))

    def recorded_ids(self, out: str) -> list[str]:
        """The queue entries that came from a recorded pass (not a declaration)."""
        return [row["signal_id"] for row in json.loads(out)["entries"]
                if row["signal_id"].startswith("adaptation-due")
                and row["owner_role"] == "orchestrator"]

    def test_a_recorded_pass_whose_inputs_are_unchanged_raises_nothing(self):
        A.write_shard(self.root, self.recorded(pack_digest(self.pack)))
        status, out, err = self.invoke("status", "--now", T0.isoformat(), "--json")
        self.assertEqual(status, 0, err)
        self.assertEqual(self.recorded_ids(out), [])
        self.assertEqual(len(json.loads(out)["entries"]), 2)  # the declarations only

    def test_a_moved_pack_reopens_exactly_the_recorded_pass(self):
        A.write_shard(self.root, self.recorded("moved"))
        status, out, err = self.invoke("status", "--now", T0.isoformat(), "--json")
        self.assertEqual(status, 0, err)
        self.assertEqual(self.recorded_ids(out),
                         ["adaptation-due:cost-accounting/cost-drivers"])
        owners = {row["owner_role"] for row in json.loads(out)["entries"]}
        self.assertEqual(owners, {"accountant", "orchestrator"})
        # The recorded pass keeps the generic adaptation obligation, not a role
        # the pack declared, and its 24h clock is the durable one.
        moved = A.read_queue(self.root).get("cost-accounting", "cost-drivers")
        self.assertEqual((moved.due, moved.clear), ("daily", "adaptation-applied"))
        self.assertEqual(moved.opened_at, T0.isoformat())

    def test_a_shard_whose_bytes_no_longer_match_is_refused(self):
        A.write_shard(self.root, self.recorded("moved"))
        path = A.shard_path(self.root, "cost-accounting", "cost-drivers")
        path.write_text(path.read_text(encoding="utf-8").replace('"applied"', '"rotten"'),
                        encoding="utf-8")
        status, out, err = self.invoke("status", "--json")
        self.assertEqual(status, 1)  # tampered history is refused, never skipped
        self.assertIn("refused", err)


class IdentityTests(unittest.TestCase):
    def test_two_records_may_not_claim_one_identity(self):
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.Queue((item(), item()))
        self.assertEqual(caught.exception.code, "duplicate-identity")
        self.assertIn("cost-accounting/cost-drivers", str(caught.exception))

    def test_one_identity_per_record_is_reported_once_with_its_cause(self):
        queue = A.Queue((item("a"), item("b", pack="other")))
        view = A.route_adaptation_queue(queue, now=T0)
        self.assertEqual(len({entry.identity for entry in view.entries}), 2)
        with self.assertRaises(A.AdaptationRefused):
            A.advance_queue(A.Queue(), [item(), item()], now=T0)


if __name__ == "__main__":
    unittest.main()
