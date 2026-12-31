"""Task event refs: real Git compare-and-swap, projection and the tasks.md bridge."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import shlex
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from otto import cli
from otto.builtins import _status_effect
from otto.declarations import RowHandle
from otto.runtime.brief import render_brief
from otto.task_events import (
    PROJECTION_MARKER, TaskEvent, TaskEventConflictError, TaskEventError,
    TaskEventRefusedError, TaskEventStore, card_status, live_task_states, new_event,
    project_task_states, projection_violations, refuse_committed_execution_projections,
)


def git(root, *args, data: bytes | None = None) -> str:
    return subprocess.run(["git", "-C", str(root), *args], input=data, check=True,
                          capture_output=True).stdout.decode().strip()


MERGED = "[x] [MERGED](https://github.com/o/r/pull/1)"


def tick(task: str, actor: str = "worker", **fields) -> TaskEvent:
    fields.setdefault("meta", {"status": MERGED})
    return new_event("plan-a", task, "tick", actor, **fields)


class TwoClones(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.origin = self.base / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.origin)], check=True)
        self.a = self.clone("a")
        self.b = self.clone("b")

    def clone(self, name: str) -> TaskEventStore:
        path = self.base / name
        subprocess.run(["git", "clone", "-q", str(self.origin), str(path)], check=True,
                       capture_output=True)
        return TaskEventStore(path, "plan-a", remote="origin")

    def remote_tip(self) -> str:
        return git(self.origin, "rev-parse", "refs/otto/tasks/plan-a")

    def remote_log(self) -> bytes:
        return subprocess.run(["git", "-C", str(self.origin), "cat-file", "blob",
                               "refs/otto/tasks/plan-a:events.jsonl"],
                              check=True, capture_output=True).stdout

    def remote_ids(self) -> list[str]:
        return [event.event_id for event in self.a.read(self.a.remote_head())]


class CompareAndSwapTests(TwoClones):
    def test_creation_is_a_cas_on_absence(self):
        first = self.a.append([tick("A-1", event_id="a1")], expected=None)
        self.assertEqual((self.remote_tip(), self.a.head()), (first, first))
        with self.assertRaises(TaskEventConflictError):
            self.b.append([tick("A-2", event_id="b1")], expected=None)
        self.assertEqual(self.remote_tip(), first)
        self.assertIsNone(self.b.head())

    def test_local_only_cas_refuses_absent_or_stale_expectation(self):
        store = TaskEventStore(self.a.repo_dir, "plan-a")
        first = store.append([tick("A-1", event_id="1")], expected=None)
        with self.assertRaises(TaskEventConflictError):
            store.append([tick("A-2", event_id="2")], expected=None)
        second = store.append([tick("A-2", event_id="2")], expected=first)
        with self.assertRaises(TaskEventConflictError):
            store.append([tick("A-3", event_id="3")], expected=first)
        self.assertEqual(store.head(), second)
        self.assertEqual([e.event_id for e in store.read()], ["1", "2"])

    def test_append_keeps_history_and_unknown_fields_byte_for_byte(self):
        first = self.a.append([tick("A-1", event_id="1")], expected=None)
        # A newer writer adds a field and a kind this version does not know.
        newer = (b'{"actor":"next","event_id":"n","future_field":{"x":[1]},"kind":"teleport",'
                 b'"plan":"plan-a","schema_version":2,"task_id":"A-1",'
                 b'"ts":"2026-01-01T00:00:00+00:00"}\n')
        log = self.remote_log() + newer
        blob = git(self.a.repo_dir, "hash-object", "-w", "--stdin", data=log)
        tree = git(self.a.repo_dir, "mktree", data=f"100644 blob {blob}\tevents.jsonl\n".encode())
        second = git(self.a.repo_dir, "-c", "user.name=n", "-c", "user.email=n@example.invalid",
                     "commit-tree", tree, "-p", first, "-m", "newer")
        git(self.a.repo_dir, "push", "-q", "origin", f"{second}:refs/otto/tasks/plan-a")

        third = self.b.append_with_retry([tick("A-2", event_id="2")])

        self.assertTrue(self.remote_log().startswith(log))
        self.assertEqual(git(self.origin, "rev-list", "--first-parent", third).split(),
                         [third, second, first])
        read = self.b.read()
        self.assertEqual([e.event_id for e in read], ["1", "n", "2"])
        self.assertEqual(read[1].extra, {"future_field": {"x": [1]}})

    def test_contention_refuses_then_retry_merges_both_writers(self):
        base = self.a.append([tick("A-1", event_id="base")], expected=None)
        seen_by_b = self.b.tip()
        self.assertEqual(seen_by_b, base)
        won = self.a.append([tick("A-2", event_id="from-a")], expected=base)
        mine = tick("A-3", event_id="from-b")

        with self.assertRaises(TaskEventConflictError):
            self.b.append([mine], expected=seen_by_b)
        self.assertEqual(self.remote_tip(), won)
        self.assertIsNone(self.b.head())

        merged = self.b.append_with_retry([mine])
        self.assertEqual(self.remote_ids(), ["base", "from-a", "from-b"])
        self.assertEqual(git(self.origin, "rev-parse", f"{merged}^"), won)
        self.assertEqual(self.b.head(), merged)

    def test_retry_loop_recovers_from_a_race_between_read_and_push(self):
        self.a.append([tick("A-1", event_id="base")], expected=None)
        read_tip, raced = self.b.tip, []

        def tip_then_lose():
            """Twice, another writer lands between this writer's read and push."""
            oid = read_tip()
            if len(raced) < 2:
                raced.append(self.a.append([tick("A-2", event_id=f"a{len(raced)}")],
                                           expected=oid))
            return oid

        with patch.object(self.b, "tip", tip_then_lose):
            with self.assertRaises(TaskEventConflictError):
                self.b.append_with_retry([tick("A-3", event_id="from-b")], attempts=1)
            self.b.append_with_retry([tick("A-3", event_id="from-b")], attempts=2)
        self.assertEqual(self.remote_ids(), ["base", "a0", "a1", "from-b"])

    def test_parallel_writers_lose_nothing(self):
        stores = [self.a, self.b, self.clone("c")]
        start, failures = threading.Barrier(len(stores)), []

        def write(index, store):
            try:
                start.wait()
                for number in range(3):
                    store.append_with_retry([tick("A-1", event_id=f"{index}-{number}")],
                                            attempts=40)
            except BaseException as exc:  # surfaced by the assertion below
                failures.append(exc)

        threads = [threading.Thread(target=write, args=item) for item in enumerate(stores)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(failures, [])
        self.assertEqual(sorted(self.remote_ids()),
                         sorted(f"{i}-{n}" for i in range(3) for n in range(3)))

    def test_replayed_event_is_idempotent_and_a_rewrite_is_refused(self):
        event = tick("A-1", event_id="same")
        first = self.a.append_with_retry([event])
        self.assertEqual(self.b.append_with_retry([event]), first)
        with self.assertRaises(TaskEventError):
            self.b.append_with_retry([tick("A-2", event_id="same")])
        self.assertEqual(self.remote_tip(), first)

    def test_a_checked_retry_is_a_duplicate_only_when_its_content_matches(self):
        def write(store, kind, actor):
            return store.append_with_retry(
                [new_event("plan-a", "A-1", kind, actor, event_id="one")],
                check=lambda _: True)

        write(self.a, "claim", "x")
        self.assertIsNone(write(self.b, "claim", "x"))  # the same write, made later
        with self.assertRaisesRegex(TaskEventRefusedError, "different content"):
            write(self.b, "release", "x")
        self.assertEqual(self.remote_ids(), ["one"])

    def test_unpublished_events_block_a_shared_write_until_sync_publishes_them(self):
        base = self.a.append([tick("A-1", event_id="base")], expected=None)
        self.b.sync()
        offline = TaskEventStore(self.b.repo_dir, "plan-a")
        offline.append([tick("A-2", event_id="offline")], expected=base)
        self.a.append_with_retry([tick("A-3", event_id="from-a")])

        with self.assertRaisesRegex(TaskEventRefusedError, "task-events sync"):
            self.b.append_with_retry([tick("A-4", event_id="from-b")])
        self.assertEqual(self.remote_ids(), ["base", "from-a"])

        self.b.sync()  # no card the remote moved: nothing is superseded
        self.assertEqual(self.remote_ids(), ["base", "from-a", "offline"])
        self.assertEqual(self.b.head(), self.remote_tip())
        self.b.append_with_retry([tick("A-4", event_id="from-b")])
        self.assertEqual(self.remote_ids(), ["base", "from-a", "offline", "from-b"])

    def test_a_stale_local_claim_never_overrides_a_newer_remote_release(self):
        base = self.a.append([new_event("plan-a", "A-1", "claim", "old", event_id="base")],
                             expected=None)
        self.b.sync()
        offline = TaskEventStore(self.b.repo_dir, "plan-a")
        stale = offline.append(
            [new_event("plan-a", "A-1", "claim", "old", event_id="stale"),
             new_event("plan-a", "A-1", "evidence", "old", event_id="note"),
             new_event("plan-a", "A-2", "claim", "old", event_id="other-card")],
            expected=base)
        self.a.append_with_retry([new_event("plan-a", "A-1", "release", "lead",
                                            event_id="release")])

        with self.assertRaisesRegex(TaskEventRefusedError, "claim A-1"):
            self.b.sync()

        self.assertEqual(self.remote_ids(), ["base", "release", "note", "other-card"])
        self.assertEqual(self.b.head(), self.remote_tip())
        self.assertIsNone(project_task_states(self.b.read())["A-1"].claimer)
        self.assertEqual(git(self.b.repo_dir, "rev-parse",
                             f"refs/otto/superseded/plan-a/{stale}"), stale)
        self.b.sync()  # reconciled: nothing left to refuse or publish
        self.assertEqual(self.b.head(), self.remote_tip())

    def test_a_stale_offline_verdict_is_quarantined_not_published(self):
        base = self.a.append(
            [new_event("plan-a", "A-1", "evidence", "worker", meta={"status": "[ ] [PR](u)"},
                       event_id="base")], expected=None)
        self.b.sync()
        offline = TaskEventStore(self.b.repo_dir, "plan-a")
        stale = offline.append(
            [new_event("plan-a", "A-1", "evidence", "reviewer", meta={"verdict": "HOLD"},
                       event_id="verdict"),
             new_event("plan-a", "A-1", "evidence", "reviewer", meta={"note": "n"},
                       event_id="note")],
            expected=base)
        self.a.append_with_retry([new_event("plan-a", "A-1", "claim", "new", event_id="claim")])

        with self.assertRaisesRegex(TaskEventRefusedError, "evidence A-1"):
            self.b.sync()

        self.assertEqual(self.remote_ids(), ["base", "claim", "note"])
        state = project_task_states(self.b.read())["A-1"]
        self.assertEqual((state.verdict, state.review_consumed, state.status),
                         (None, False, "[ ] [PR](u)"))
        self.assertEqual(git(self.b.repo_dir, "rev-parse",
                             f"refs/otto/superseded/plan-a/{stale}"), stale)

    def test_a_read_moves_no_ref_that_a_configured_fetch_refspec_maps(self):
        base = self.a.append([tick("A-1", event_id="base")], expected=None)
        self.b.sync()
        git(self.b.repo_dir, "config", "--add", "remote.origin.fetch",
            "+refs/otto/tasks/*:refs/otto/tasks/*")
        local = TaskEventStore(self.b.repo_dir, "plan-a").append(
            [tick("A-2", event_id="local-only")], expected=base)
        self.a.append_with_retry([tick("A-3", event_id="remote-only")])
        published = self.remote_tip()

        states = live_task_states(self.b.repo_dir, "plan-a", remote="origin")

        self.assertEqual(sorted(states), ["A-1", "A-2", "A-3"])
        self.assertEqual((self.b.head(), self.remote_tip()), (local, published))

    def test_an_unreachable_remote_refuses_where_an_absent_ref_is_just_empty(self):
        self.assertIsNone(self.a.remote_head())  # reachable, not created yet
        self.a.preflight()
        self.origin.rename(self.base / "gone.git")
        for write in (self.a.preflight, lambda: self.a.append_with_retry([tick("A-1")]),
                      self.a.sync):
            with self.assertRaisesRegex(TaskEventError, "unavailable"):
                write()
        self.assertIsNone(self.a.head())

    def test_preflight_refuses_outside_a_repository(self):
        with self.assertRaisesRegex(TaskEventError, "not a git repository"):
            TaskEventStore(self.base, "plan-a").preflight()

    def test_invalid_events_are_refused_before_any_write(self):
        for bad in (dict(kind="done"), dict(ts="2026-01-01T00:00:00"),
                    dict(ts="2026-01-01T00:00:00+02:00"), dict(commit="HEAD"),
                    dict(kind="board_ref"), dict(task_id="a b")):
            with self.subTest(bad=bad), self.assertRaises(TaskEventError):
                new_event("plan-a", **{"task_id": "A-1", "kind": "claim", "actor": "w", **bad})
        with self.assertRaises(TaskEventError):
            self.a.append([new_event("plan-b", "A-1", "claim", "w")], expected=None)
        for plan in ("../x", "a/b", "x.lock", ""):
            with self.subTest(plan=plan), self.assertRaises(TaskEventError):
                TaskEventStore(self.base, plan)
        self.assertIsNone(self.a.remote_head())


class CardTransitionTests(TwoClones):
    """Declared card writes, bound to the card as their preflight observed it."""

    def prepare(self, store, kind, holder, *, task="A-1", status=None, names_holder=True):
        observed = store.tip()
        states = project_task_states(store.read(observed)) if observed else {}
        cell = card_status("[ ]", states.get(task), "plan-a")
        target = RowHandle("card", None, "tasks.md", ("Task", "Progress"), ("Task",), (task,),
                           {"Task": task, "Progress": cell},
                           card=("plan-a", task, "[ ]", observed))
        return _status_effect(store.repo_dir, target, status or f"[ ] claimed by {holder}",
                              kind, holder, holder if names_holder else None,
                              remote=store.remote)

    def claim(self, store, holder, **options):
        return self.prepare(store, "claim", holder, **options)

    def release(self, store, holder, **options):
        return self.prepare(store, "release", holder, status="[ ]", **options)

    def claimer(self, task="A-1"):
        return project_task_states(self.a.read(self.a.remote_head()))[task].claimer

    def test_a_prepared_release_never_clears_a_newer_holder(self):
        self.claim(self.a, "x").apply()
        stale = self.release(self.a, "x")
        self.release(self.b, "x").apply()
        self.claim(self.b, "y").apply()
        self.assertIsNone(stale.apply())  # that release is recorded; y came after
        self.assertEqual(self.claimer(), "y")
        with self.assertRaisesRegex(Exception, "claimed by y, not x"):
            self.release(self.a, "x")

    def test_a_release_prepared_before_the_card_moved_is_refused(self):
        self.claim(self.a, "x").apply()
        stale = self.release(self.a, "x")
        self.b.append_with_retry([new_event("plan-a", "A-1", "hold", "lead", reason="ruling")])
        with self.assertRaisesRegex(ValueError, "changed since preflight"):
            stale.apply()
        self.assertEqual(self.claimer(), "x")

    def test_competing_claims_give_one_holder(self):
        first, second = self.claim(self.a, "x"), self.claim(self.b, "y")
        self.assertIsNotNone(first.apply())
        with self.assertRaisesRegex(ValueError, "changed since preflight"):
            second.apply()
        self.assertEqual(self.claimer(), "x")
        with self.assertRaisesRegex(Exception, "claimed by x, not y"):
            self.claim(self.b, "y")

    def test_another_actors_identical_write_is_not_this_writers_retry(self):
        options = dict(status="[ ]", names_holder=False)
        first = self.prepare(self.a, "claim", "x", **options)
        self.prepare(self.b, "claim", "y", **options).apply()
        with self.assertRaisesRegex(ValueError, "changed since preflight"):
            first.apply()
        self.assertEqual(self.claimer(), "y")

    def test_the_same_status_after_release_and_reclaim_is_not_the_observed_card(self):
        self.claim(self.a, "x").apply()
        stale = self.prepare(self.a, "evidence", "x", status="[ ] [PR](url)")
        self.release(self.b, "x").apply()
        self.claim(self.b, "x").apply()  # same status and holder as observed
        with self.assertRaisesRegex(ValueError, "changed since preflight"):
            stale.apply()
        self.assertEqual(self.claimer(), "x")

    def test_a_race_inside_the_write_is_rechecked_against_the_new_tip(self):
        for card, moved, lands in (("A-1", "A-2", True), ("A-3", "A-3", False)):
            with self.subTest(moved=moved):
                effect = self.claim(self.a, "x", task=card)
                read_tip, raced = TaskEventStore.tip, []

                def tip_then_lose(store):
                    oid = read_tip(store)
                    if store.repo_dir == self.a.repo_dir and not raced:
                        raced.append(True)
                        self.claim(self.b, "y", task=moved).apply()
                    return oid

                with patch.object(TaskEventStore, "tip", tip_then_lose):
                    if lands:
                        self.assertIsNotNone(effect.apply())
                    else:
                        with self.assertRaisesRegex(ValueError, "changed since preflight"):
                            effect.apply()
                self.assertEqual(self.claimer(card), "x" if lands else "y")

    def test_a_duplicate_retry_records_once_and_keeps_one_identity(self):
        first = self.claim(self.a, "x")
        first.apply()
        self.claim(self.b, "y", task="A-2").apply()  # an unrelated card
        again = self.claim(self.a, "x")
        self.assertEqual(again.payload, first.payload)
        self.assertFalse(again.needed())
        self.assertIsNone(again.apply())
        self.assertEqual([e.task_id for e in self.a.read(self.a.remote_head())],
                         ["A-1", "A-2"])


class ProjectionTests(unittest.TestCase):
    def test_log_order_not_clock_time_decides_and_replays_count_once(self):
        def event(kind, number, task="A-1", **fields):
            if kind == "tick":
                fields["meta"] = {"status": MERGED}
            return new_event("plan-a", task, kind, f"actor-{number}", event_id=str(number),
                             ts=f"2026-01-01T00:00:{number:02d}+00:00", **fields)

        log = [
            event("claim", 9), event("tick", 1, commit="abc1234"), event("untick", 2),
            event("tick", 3, commit="def5678"), event("hold", 4, reason="owner"),
            event("route_override", 5, route="X"), event("board_ref", 6, board="o/r#1"),
            event("evidence", 7), event("hold", 8, task="A-2"), event("unhold", 10, task="A-2"),
            event("route_override", 11, task="A-2", route="N"),
            event("route_override", 12, task="A-2"),
        ]
        replayed = log + [log[2]]  # a repeated untick must not undo the later tick
        states = project_task_states(replayed)
        self.assertEqual(states, project_task_states(log))
        first = states["A-1"]
        self.assertEqual(
            (first.done, first.commit, first.held, first.hold_reason, first.route,
             first.claimer, first.board_ref, first.last_event_ts),
            (True, "def5678", True, "owner", "X", "actor-9", "o/r#1",
             "2026-01-01T00:00:07+00:00"))
        second = states["A-2"]
        self.assertEqual((second.done, second.held, second.route), (None, False, None))

    def test_custody_and_evidence_never_complete_and_release_keeps_completion(self):
        def event(kind, task="A-1", **meta):
            return new_event("plan-a", task, kind, "lead", meta=meta or None)

        states = project_task_states([
            event("claim", holder="worker-1", status="[ ] reserved 1/1"),
            event("evidence", status="[ ] [PR](u)"), event("release"),
            event("claim", "A-2"), event("tick", "A-2", status=MERGED), event("release", "A-2"),
            event("evidence", "A-2", status="[ ] stale note"),
            event("evidence", "A-3", verdict="HOLD", status="[ ] [HOLD 1/1](r.md)"),
            event("release", "A-3"),
        ])
        first, second, held = states["A-1"], states["A-2"], states["A-3"]
        self.assertEqual((first.claimer, first.status, first.done), (None, None, None))
        self.assertEqual((second.claimer, second.status, second.done), (None, MERGED, True))
        # A consumed round survives the reviewer's release and is not a completion.
        self.assertEqual((held.status, held.done), ("[ ] [HOLD 1/1](r.md)", None))

    def test_contradictory_kind_and_status_pairs_are_refused(self):
        for kind, meta in (
                ("claim", {"status": MERGED}), ("release", {"status": MERGED}),
                ("evidence", {"status": MERGED}), ("evidence", {"status": "[x] [HOLD 1/1](r)"}),
                ("hold", {"status": "[x] done"}), ("untick", {"status": MERGED}),
                ("tick", {}), ("tick", {"status": "[ ] [PR](u)"}), ("tick", {"status": "[x]"}),
                ("tick", {"status": "[x] [PR](u)"}), ("tick", {"status": "[x] [HOLD 1/1](r)"}),
                ("tick", {"status": MERGED, "verdict": "HOLD"}),
                ("claim", {"verdict": "HOLD"}), ("release", {"verdict": "ACCEPT"}),
                ("unhold", {"verdict": "REJECT"}),
                ("evidence", {"verdict": "HOLD", "status": "[ ] pending"}),
                ("evidence", {"verdict": "MAYBE"}), ("evidence", {"status": "done"}),
                ("evidence", {"status": "a | b"}), ("evidence", {"status": "two\nlines"}),
                ("evidence", {"status": " "})):
            with self.subTest(kind=kind, meta=meta), self.assertRaises(ValueError):
                new_event("plan-a", "A-1", kind, "w", meta=meta or None)

    def test_a_contradiction_already_on_the_log_never_changes_completion(self):
        def logged(number, kind, task="A-1", status=None):
            return TaskEvent(1, str(number), "2026-01-01T00:00:00+00:00", "plan-a", task, kind,
                             "old-writer", meta=None if status is None else {"status": status})

        states = project_task_states([
            logged(1, "tick"), logged(2, "claim", status=MERGED),
            logged(3, "evidence", status=MERGED), logged(4, "tick", status="[x] [PR](u)"),
            logged(5, "tick", "A-2", MERGED), logged(6, "claim", "A-2", "[ ] reserved"),
            logged(7, "tick", "A-2", "[x] [PR](u)"),
        ])
        self.assertEqual((states["A-1"].done, states["A-1"].status), (None, None))
        self.assertEqual((states["A-2"].done, states["A-2"].status), (True, MERGED))

    def test_a_typed_verdict_spends_the_round_without_prose(self):
        def event(task, kind, **meta):
            return new_event("plan-a", task, kind, "reviewer", meta=meta or None)

        states = project_task_states([
            event("A-1", "evidence", verdict="HOLD"),
            event("A-1", "release"), event("A-1", "untick"),
            event("A-2", "evidence", verdict="REJECT"),
            event("A-2", "evidence", status="[ ] [PR](u)"),
            event("A-3", "evidence", verdict="ACCEPT"), event("A-3", "release"),
        ])
        first, resubmitted, accepted = states["A-1"], states["A-2"], states["A-3"]
        self.assertEqual((first.status, first.verdict, first.review_consumed),
                         ("[ ] [HOLD 1/1]", "HOLD", True))
        # Later wording replaces the status, never the spent round.
        self.assertEqual((resubmitted.status, resubmitted.verdict, resubmitted.review_consumed),
                         ("[ ] [PR](u)", "REJECT", True))
        self.assertEqual((accepted.status, accepted.done, accepted.review_consumed),
                         ("[ ] [ACCEPT 1/1]", None, True))

    def test_a_new_status_column_is_refused_and_a_historical_one_kept(self):
        old = "| Task / outcome | Focused proof | Progress |\n|---|---|---|\n| A-1 x | p | [ ] |\n"
        new = "| Task / outcome | Focused proof |\n|---|---|\n| A-1 x | p |\n"
        self.assertEqual(refuse_committed_execution_projections(old, base_text=old), [])
        self.assertEqual(refuse_committed_execution_projections(new, new_pack=True), [])
        for case in (dict(new_pack=True), dict(base_text=new)):
            with self.subTest(case=case):
                (error,) = refuse_committed_execution_projections(old, "p/tasks.md", **case)
                self.assertEqual(error.source.line, 1)
                self.assertIn("refs/otto/tasks/", str(error))

    def test_generated_status_is_refused_in_tasks_md(self):
        row = f"| A-1 x | N | — | s | p | [x] ({PROJECTION_MARKER} refs/otto/tasks/plan-a) |\n"
        fence = "\x60\x60\x60\n"
        found = projection_violations("# Tasks\n" + row + fence + row + fence, "p/tasks.md")
        self.assertEqual([error.source.line for error in found], [2])
        self.assertEqual(projection_violations("| A-1 x | N | — | s | p | [x] |\n"), [])


HEADER = "| Task | Route | Depends on | Scope | Focused proof | Progress |\n" \
         "|---|---|---|---|---|---|\n"


class BriefBridgeTests(TwoClones):
    def setUp(self):
        super().setUp()
        self.projects = self.a.repo_dir / "projects"
        for name, rows in (("plan-a", "| C1 | N | — | first | proof | [ ] |\n"
                                      "| C2 | N | C1 | second | proof | [ ] |\n"),
                           ("plan-b", "| C9 | N | plan-a:C1 | consumer | proof | [ ] |\n")):
            (self.projects / name).mkdir(parents=True)
            (self.projects / name / "tasks.md").write_text(HEADER + rows, encoding="utf-8")
        home = patch.object(Path, "home", staticmethod(lambda: self.base))
        home.start()
        self.addCleanup(home.stop)

    def brief(self, task="C2", project="plan-a", **fields):
        return render_brief(
            role="worker", project=project, task=task, projects_root=self.projects,
            tasks_text=(self.projects / project / "tasks.md").read_text(encoding="utf-8"),
            **fields)

    def record(self, task, kind, **fields):
        if kind == "tick":
            fields.setdefault("meta", {"status": MERGED})
        self.a.append_with_retry([new_event("plan-a", task, kind, "lead", **fields)])

    def test_only_a_verified_acceptance_releases_a_dependent(self):
        unmet = ["unmet dependencies for C2: C1"]
        for kind, meta in (("claim", {"status": "[ ] reserved"}),
                           ("evidence", {"status": "[ ] [PR](u)"}),
                           ("evidence", {"verdict": "HOLD", "status": "[ ] [HOLD 1/1](r.md)"})):
            self.record("C1", kind, meta=meta)
            with self.subTest(kind=kind, meta=meta):
                self.assertEqual(self.brief()["reasons"], unmet)
        self.record("C1", "tick")
        result = self.brief()
        self.assertTrue(result["ok"], result.get("reasons"))

    def test_a_committed_hold_or_malformed_status_does_not_release_a_dependent(self):
        tasks = self.projects / "plan-a" / "tasks.md"
        for cell in ("[x] [HOLD 1/1](r.md)", "[x]done", "see [x]"):
            tasks.write_text(HEADER + f"| C1 | N | — | first | proof | {cell} |\n"
                             "| C2 | N | C1 | second | proof | [ ] |\n", encoding="utf-8")
            with self.subTest(cell=cell):
                self.assertEqual(self.brief()["reasons"], ["unmet dependencies for C2: C1"])

    def test_a_hold_releases_its_fix_rows_and_then_the_rest_once_they_land(self):
        tasks = self.projects / "plan-a" / "tasks.md"
        tasks.write_text(HEADER + "| R | N | — | review | proof | [ ] |\n"
                         "| R.1 | N | R | fix | proof | [ ] |\n"
                         "| C2 | N | R | next | proof | [ ] |\n", encoding="utf-8")
        self.record("R", "evidence", meta={"verdict": "HOLD", "status": "[ ] [HOLD 1/1](r.md)"})
        self.assertTrue(self.brief("R.1")["ok"])
        self.assertEqual(self.brief()["reasons"], ["unmet dependencies for C2: R"])
        self.record("R.1", "tick")
        self.assertTrue(self.brief()["ok"])

    def test_without_a_ref_tasks_md_alone_decides(self):
        self.assertIsNone(live_task_states(self.projects, "plan-a"))
        result = self.brief()
        self.assertEqual(result["reasons"], ["unmet dependencies for C2: C1"])

    def test_ref_overlays_completion_route_hold_and_claim(self):
        self.record("C1", "tick")
        self.record("C2", "route_override", route="X")
        self.record("C2", "claim")
        result = self.brief()
        self.assertTrue(result["ok"], result.get("reasons"))
        self.assertEqual((result["task"]["route"], result["task"]["claimer"]), ("X", "lead"))
        self.assertFalse(result["task"]["done"])  # untouched by claim and override

        self.record("C2", "hold", reason="owner")
        held = self.brief()
        self.assertEqual(held["reasons"], [
            "card C2 is held on refs/otto/tasks/plan-a (owner) and override_hold is not set"])
        self.assertTrue(self.brief(override_hold=True)["ok"])

        self.record("C1", "untick")
        self.assertIn("unmet dependencies for C2: C1", self.brief(override_hold=True)["reasons"])

    def test_cross_plan_dependency_uses_the_producers_recorded_commit(self):
        """A producer's one terminal tick, from anywhere, releases a consumer whose base holds its commit.

        Nothing is copied back: the plan row stays ``[ ]``, no progress branch or PR exists, and the
        reader that never fetched the event ref still admits on the recorded commit — and refuses
        on a base that does not contain it. Recording the outcome is not a second decision.
        """
        commit = ("-c", "user.name=f", "-c", "user.email=f@example.invalid", "commit", "-q",
                  "--allow-empty", "-m")
        git(self.a.repo_dir, *commit, "base")
        base = git(self.a.repo_dir, "rev-parse", "HEAD")
        git(self.a.repo_dir, *commit, "work")
        head = git(self.a.repo_dir, "rev-parse", "HEAD")
        kwargs = dict(task="C9", project="plan-b", repo_dir=self.a.repo_dir)
        # Before any tick even the right base releases nothing.
        self.assertFalse(self.brief(pr_base=head, **kwargs)["ok"])

        # The one terminal tick is published from another clone; reader A holds no local event ref.
        self.b.append_with_retry([new_event("plan-a", "C1", "tick", "lead", commit=head,
                                            meta={"status": MERGED})])
        self.assertIsNone(self.a.head())

        def untouched():
            return (self.remote_tip(), self.a.head(),
                    git(self.a.repo_dir, "for-each-ref", "--format=%(refname) %(objectname)"),
                    {path.parent.name: path.read_text(encoding="utf-8")
                     for path in self.projects.glob("*/tasks.md")})

        before = untouched()
        wrong = self.brief(pr_base=base, **kwargs)
        self.assertFalse(wrong["ok"])
        self.assertIn("dependency_not_on_integration_base", wrong["reasons"])
        for _ in range(2):                      # and again: reading never advances or spends anything
            result = self.brief(pr_base=head, **kwargs)
            self.assertTrue(result["ok"], result.get("reasons"))
        self.assertEqual(untouched(), before)
        self.assertIn("[ ]", before[3]["plan-a"])   # the stale row is still unticked

    def test_a_clone_without_the_ref_observes_a_remote_hold_and_publishes_nothing(self):
        self.b.append_with_retry([new_event("plan-a", "C1", "hold", "lead", reason="owner"),
                                  new_event("plan-a", "C2", "evidence", "lead",
                                            meta={"verdict": "HOLD"})])
        published = self.remote_tip()
        self.assertIsNone(self.a.head())
        held = self.brief("C1")
        self.assertEqual(held["reasons"], [
            "card C1 is held on refs/otto/tasks/plan-a (owner) and override_hold is not set"])
        # A local event this clone never published counts, and stays unpublished.
        local = TaskEventStore(self.a.repo_dir, "plan-a")
        local.append([new_event("plan-a", "C1", "unhold", "lead")], expected=None)
        unpublished = local.head()
        self.assertEqual(self.brief("C2")["reasons"], ["unmet dependencies for C2: C1"])
        self.assertEqual((self.remote_tip(), local.head()), (published, unpublished))

        self.record_remote("C1", "tick")
        result = self.brief("C2")
        self.assertTrue(result["ok"], result.get("reasons"))
        self.assertIn("[ ] [HOLD 1/1]", result["task"]["raw_status"])

    def record_remote(self, task, kind):
        meta = {"status": MERGED} if kind == "tick" else None
        self.b.append_with_retry([new_event("plan-a", task, kind, "lead", meta=meta)])

    def declare(self, table):
        (self.a.repo_dir / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "w"\nskill_namespace = "w-"\n'
            f"[task_events]\n{table}\n", encoding="utf-8")

    def submit(self, brief):
        """Run the brief's own submission command, from outside the planning checkout."""
        line = next(line for line in brief.splitlines() if "task-events emit" in line)
        argv = shlex.split(line.split("`")[1])
        replace = {"<you>": "worker", "<sha>": "abc1234"}
        argv = [replace.get(arg, arg.replace("<pr url>", "u")) for arg in argv[1:]]
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as error:
            self.assertEqual(cli.main(argv), 0, error.getvalue())

    def test_the_brief_reads_and_publishes_only_on_the_declared_remote(self):
        planning = self.base / "planning.git"
        subprocess.run(["git", "init", "-q", "--bare", str(planning)], check=True)
        git(self.a.repo_dir, "remote", "add", "planning", str(planning))
        git(self.b.repo_dir, "remote", "add", "planning", str(planning))
        self.declare('remote = "planning"')
        elsewhere = TaskEventStore(self.b.repo_dir, "plan-a", remote="planning")
        elsewhere.append_with_retry([new_event("plan-a", "C1", "hold", "lead")])
        self.assertIn("card C1 is held", self.brief("C1")["reasons"][0])

        result = self.brief("C1", override_hold=True)
        self.submit(result["brief"])
        self.assertEqual([e.kind for e in elsewhere.read(elsewhere.remote_head())],
                         ["hold", "evidence"])
        self.assertIsNone(self.a.remote_head())

        planning.rename(self.base / "gone.git")
        refused = self.brief("C1", override_hold=True)
        self.assertFalse(refused["ok"])
        self.assertIn("cannot be verified", refused["reasons"][0])

    def test_a_local_workspace_reads_and_records_in_the_checkout_only(self):
        self.declare("local = true")
        self.origin.rename(self.base / "gone.git")
        result = self.brief("C1")
        self.assertTrue(result["ok"], result.get("reasons"))
        self.submit(result["brief"])
        self.assertEqual([e.kind for e in TaskEventStore(self.a.repo_dir, "plan-a").read()],
                         ["evidence"])

    def test_unreadable_ref_is_an_error_not_a_silent_fallback(self):
        blob = git(self.a.repo_dir, "hash-object", "-w", "--stdin", data=b"not json\n")
        tree = git(self.a.repo_dir, "mktree", data=f"100644 blob {blob}\tevents.jsonl\n".encode())
        commit = git(self.a.repo_dir, "-c", "user.name=f", "-c", "user.email=f@example.invalid",
                     "commit-tree", tree, "-m", "bad")
        git(self.a.repo_dir, "update-ref", "refs/otto/tasks/plan-a", commit)
        with self.assertRaises(TaskEventError):
            self.brief()


if __name__ == "__main__":
    unittest.main()
