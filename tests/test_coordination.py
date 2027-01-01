"""WR-2 focused proof: the durable Git coordination ref.

The module is ``otto/coordination.py``. It keeps live coordination state -- the
generation-fenced TTL claims a role holds, the interactive Lead's 60-minute
custody lease and the durable spent delivery IDs -- on one dedicated Git ref,
written with a compare-and-swap conditional push. What is asserted here, in the
order the card names it:

* a claim is readable after a simulated host move (a fresh store re-reads the
  ref from the configured remote);
* a claim is taken, renewed and released by CAS, and a stale generation and an
  expired TTL are refused and named;
* an expired custody lease reverts to the fallback Lead with a rendered
  ``otto/hosts/issue_handoff.py`` handoff;
* a conditional-push conflict (a CAS mismatch, including a lost custody take)
  refuses rather than overwrites;
* a spent delivery ID is recorded once and re-read without a second host signal;
* a route's durable cursor -- the run and the last handled message/comment id --
  is read back after a simulated host move, a replay handles nothing twice, a
  rewind and a stale expectation are refused, and a malformed cursor refuses in
  the seam's own vocabulary;
* the cursor *consumer* seam reads that position from the ref alone: an
  unadvanced route is never advanced rather than an error, an advance read back
  by another seam is the ref's, a replayed advance bumps no generation, and a
  new run starts a fresh watermark it was never fenced at;
* a lease or ``READY`` count is never read from, or written to, an issue comment;
* a record carrying a machine identity is refused, not read.

Every remote read is a real ``git ls-remote``/``fetch``/``push`` against a
disposable local bare repository: no network, no credential and no AWS call.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from otto.coordination import (
    CUSTODY_ROLE,
    CUSTODY_TTL_SECONDS,
    DEFAULT_BLOB,
    DEFAULT_REF,
    SCHEMA,
    CoordinationConflict,
    CoordinationDocument,
    CoordinationRefused,
    CoordinationStore,
    RoutePosition,
)

ROLE = "runtime-and-allocation-orchestrator"
BOARD = "banodoco/otto#590"

IDENTITY = {
    "GIT_AUTHOR_NAME": "Coordination Test",
    "GIT_AUTHOR_EMAIL": "coordination@example.test",
    "GIT_COMMITTER_NAME": "Coordination Test",
    "GIT_COMMITTER_EMAIL": "coordination@example.test",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, text=True, capture_output=True,
                          check=True, env={**os.environ, **IDENTITY})


class CoordinationTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.remote = self.root / "remote.git"
        _git(self.root, "init", "--bare", "--quiet", str(self.remote))

    def store(self) -> CoordinationStore:
        store = CoordinationStore(str(self.remote), board=BOARD)
        self.addCleanup(store.close)
        return store

    def remote_sha(self) -> str | None:
        result = subprocess.run(["git", "ls-remote", str(self.remote), DEFAULT_REF],
                                text=True, capture_output=True, check=True,
                                env={**os.environ, **IDENTITY})
        for line in result.stdout.splitlines():
            sha, _, name = line.partition("\t")
            if name == DEFAULT_REF:
                return sha
        return None


class ReadTestCase(CoordinationTestCase):
    def test_an_absent_ref_reads_as_an_empty_document(self):
        doc = self.store().read()
        self.assertEqual(doc.generation, 0)
        self.assertEqual(dict(doc.claims), {})
        self.assertIsNone(doc.custody)
        self.assertEqual(doc.receipts, ())
        self.assertIsNone(self.remote_sha())

    def test_the_ref_is_dedicated_and_not_a_branch(self):
        self.assertEqual(DEFAULT_REF, "refs/otto/coordination")
        self.assertFalse(DEFAULT_REF.startswith("refs/heads/"))

    def test_a_claim_is_readable_after_a_simulated_host_move(self):
        store = self.store()
        store.acquire_claim(ROLE, "session:one", "acct", "wake-1", now=1000.0)
        # A fresh store is a new process on a new host: it holds no local state
        # and must recover the claim from the configured remote alone.
        recovered = self.store().read()
        self.assertEqual(recovered.generation, 1)
        self.assertEqual(recovered.claims[ROLE].session, "session:one")
        self.assertEqual(recovered.claims[ROLE].generation, 1)


class ClaimsTestCase(CoordinationTestCase):
    def test_a_claim_is_taken_renewed_and_released_by_cas(self):
        store = self.store()
        lease = store.acquire_claim(ROLE, "session:one", "acct", "wake-1",
                                    now=1000.0, ttl_seconds=60.0)
        self.assertEqual(lease.generation, 1)
        self.assertEqual(store.read().generation, 1)

        renewed = store.renew_claim(lease, now=1030.0)
        self.assertEqual(renewed.generation, 1)
        self.assertEqual(renewed.acquired_at, 1030.0)
        self.assertEqual(store.read().generation, 2)

        released = store.release_claim(renewed, now=1040.0)
        self.assertEqual(released.released_at, 1040.0)
        self.assertFalse(released.live(1041.0))
        self.assertEqual(store.read().generation, 3)

    def test_a_superseded_holder_is_refused_and_named(self):
        store = self.store()
        first = store.acquire_claim(ROLE, "session:one", "acct", "wake-1",
                                    now=1000.0, ttl_seconds=10.0)
        second = store.acquire_claim(ROLE, "session:two", "acct", "wake-2",
                                     now=2000.0, ttl_seconds=10.0, wake_generation=2)
        self.assertEqual(second.generation, 2)
        with self.assertRaises(CoordinationRefused) as caught:
            store.renew_claim(first, now=2001.0)
        self.assertIn("superseded", str(caught.exception))
        self.assertIn("session:two", str(caught.exception))

    def test_an_expired_ttl_is_refused_and_named(self):
        store = self.store()
        lease = store.acquire_claim(ROLE, "session:one", "acct", "wake-1",
                                    now=1000.0, ttl_seconds=10.0)
        with self.assertRaises(CoordinationRefused) as caught:
            store.renew_claim(lease, now=1011.0)
        self.assertIn("ended at", str(caught.exception))

    def test_a_live_incumbent_is_not_displaced_without_a_verdict(self):
        store = self.store()
        store.acquire_claim(ROLE, "session:one", "acct", "wake-1", now=1000.0, ttl_seconds=600.0)
        with self.assertRaises(CoordinationRefused) as caught:
            store.acquire_claim(ROLE, "session:two", "acct", "wake-2",
                                now=1001.0, ttl_seconds=600.0, wake_generation=2)
        self.assertIn("RT-1", str(caught.exception))


class CustodyTestCase(CoordinationTestCase):
    def test_a_live_custody_is_never_overwritten(self):
        store = self.store()
        store.take_custody("interactive-lead", now=1000.0)
        with self.assertRaises(CoordinationRefused) as caught:
            store.take_custody("other-lead", now=1001.0)
        self.assertIn("never overwritten", str(caught.exception))

    def test_an_expired_custody_reverts_to_the_fallback_lead_with_a_rendered_handoff(self):
        store = self.store()
        store.take_custody("interactive-lead", now=1000.0, ttl_seconds=60.0)

        # While custody is live the sweep changes nothing.
        self.assertIsNone(store.sweep_expired_custody(now=1030.0, fallback="fallback-lead"))

        revert = store.sweep_expired_custody(now=1100.0, fallback="fallback-lead")
        self.assertIsNotNone(revert)
        self.assertEqual(revert.previous.session, "interactive-lead")
        self.assertEqual(revert.holder, "fallback-lead")
        self.assertEqual(revert.lease.generation, 2)
        self.assertIn("custody", revert.handoff.lower())
        self.assertIn("fallback-lead", revert.handoff)
        self.assertIn("expired", revert.handoff)

        # Custody on the ref is now the fallback Lead's, read back from the remote.
        self.assertEqual(store.read().custody.session, "fallback-lead")

    def test_a_top_level_custody_is_60_minutes_by_default(self):
        self.assertEqual(CUSTODY_TTL_SECONDS, 3600.0)
        self.assertEqual(CUSTODY_ROLE, "lead-custody")

    def test_a_reverted_custody_admits_the_fallback_lead(self):
        store = self.store()
        store.take_custody("interactive-lead", now=1000.0, ttl_seconds=60.0)
        revert = store.sweep_expired_custody(now=1100.0, fallback="fallback-lead")
        self.assertIsNotNone(revert)
        # The reverted lease's account names the fallback holder, so the fallback
        # Lead is admitted rather than locked out by the departed holder's account.
        self.assertEqual(revert.lease.account, "fallback-lead")
        lease = store.take_custody("fallback-lead", now=1101.0)
        self.assertEqual(lease.account, "fallback-lead")
        self.assertEqual(store.read().custody.session, "fallback-lead")

    def test_a_released_custody_is_not_swept_as_expired(self):
        store = self.store()
        lease = store.take_custody("interactive-lead", now=1000.0, ttl_seconds=160.0)
        released = store.release_custody(lease, now=1120.0)  # before expires_at = 1160
        self.assertEqual(released.released_at, 1120.0)
        # An explicitly released lease is not an expiry: the sweep reverts nothing.
        self.assertIsNone(store.sweep_expired_custody(now=1125.0, fallback="fallback-lead"))
        self.assertEqual(store.read().custody.session, "interactive-lead")

    def test_renewing_with_an_invalid_ttl_or_now_refuses_in_the_seam_vocabulary(self):
        store = self.store()
        lease = store.take_custody("interactive-lead", now=1000.0)
        for kwargs in ({"now": 1001.0, "ttl_seconds": 0.0}, {"now": "soon"}):
            with self.assertRaises(CoordinationRefused):
                store.renew_custody(lease, **kwargs)


class ConflictTestCase(CoordinationTestCase):
    def test_a_conditional_push_conflict_refuses_rather_than_overwrites(self):
        store = self.store()
        lease = store.acquire_claim(ROLE, "session:one", "acct", "wake-1",
                                    now=1000.0, ttl_seconds=600.0)
        stale = self.remote_sha()             # the ref as this writer first read it
        store.renew_claim(lease, now=1001.0)  # another writer moves the ref on
        document = store.read()
        with self.assertRaises(CoordinationConflict):
            store._push(replace(document, generation=document.generation + 1), expected=stale)
        # The later write was refused, not overwritten: the renewed claim survives.
        self.assertEqual(store.read().generation, 2)

    def test_a_lost_custody_take_refuses_rather_than_overwrites(self):
        taker = self.store()
        loser = self.store()
        taker.take_custody("interactive-lead", now=1000.0)
        # ``loser`` based its take on the pre-custody ref (no custody yet) and
        # only then pushed; the ref has moved, so the CAS push is refused.
        stale = (None, CoordinationDocument())
        with mock.patch.object(loser, "_load", return_value=stale):
            with self.assertRaises(CoordinationConflict):
                loser.take_custody("other-lead", now=1001.0)
        self.assertEqual(taker.read().custody.session, "interactive-lead")


class ReceiptTestCase(CoordinationTestCase):
    def test_a_spent_delivery_is_recorded_once_and_re_read(self):
        store = self.store()
        self.assertTrue(store.record_delivery("delivery-1", now=1000.0))
        self.assertFalse(store.record_delivery("delivery-1", now=1001.0))
        # A second host reads the receipt from the ref alone, with no new signal.
        self.assertTrue(self.store().spent("delivery-1"))
        self.assertFalse(self.store().spent("delivery-2"))

    def test_receipts_are_durable_across_writers(self):
        self.store().record_delivery("delivery-1", now=1000.0)
        self.store().record_delivery("delivery-2", now=1000.0)
        self.assertEqual(self.store().read().receipts, ("delivery-1", "delivery-2"))


class CursorTestCase(CoordinationTestCase):
    OTHER_ROUTE = "chatgpt-orchestrator"
    RUN = "run-1"

    def test_a_cursor_is_readable_after_a_simulated_host_move(self):
        store = self.store()
        advanced = store.advance_cursor(ROLE, run=self.RUN, position=41, now=1000.0)
        self.assertEqual((advanced.run, advanced.position), (self.RUN, 41))
        # A fresh store is a new process on a new host with no local state: the
        # board position comes back from the configured remote alone.
        recovered = self.store().cursor(ROLE)
        self.assertEqual((recovered.run, recovered.position), (self.RUN, 41))
        self.assertEqual(self.store().read().cursors[ROLE].position, 41)

    def test_a_replayed_advance_is_idempotent_and_handles_nothing_twice(self):
        store = self.store()
        first = store.advance_cursor(ROLE, run=self.RUN, position=41, now=1000.0)
        replayed = store.advance_cursor(ROLE, run=self.RUN, position=41, now=1001.0)
        self.assertEqual(replayed, first)
        # One handled position, in one record, written once: a replay is neither a
        # second handling nor an error.
        self.assertEqual(len(store.read().cursors), 1)
        self.assertEqual(store.read().generation, 1)

    def test_a_replayed_advance_that_lost_the_push_never_handles_a_message_twice(self):
        winner, loser = self.store(), self.store()
        winner.advance_cursor(ROLE, run=self.RUN, position=41, now=1000.0)
        # ``loser`` read the ref before that write and only then advanced, so its
        # push leases on a ref that has moved: the CAS is lost -- and a lost push
        # asking for a position already handled is read back, never re-applied.
        with mock.patch.object(loser, "_load", return_value=(None, CoordinationDocument())):
            settled = loser.advance_cursor(ROLE, run=self.RUN, position=41, now=1001.0)
        self.assertEqual((settled.run, settled.position), (self.RUN, 41))
        self.assertEqual(winner.read().generation, 1)

    def test_a_cursor_never_rewinds(self):
        store = self.store()
        store.advance_cursor(ROLE, run=self.RUN, position=41, now=1000.0)
        with self.assertRaises(CoordinationRefused) as caught:
            store.advance_cursor(ROLE, run=self.RUN, position=40, now=1001.0)
        self.assertIn("41", str(caught.exception))
        self.assertIn("40", str(caught.exception))
        # The refused advance changed nothing: the recorded position stands.
        self.assertEqual(store.cursor(ROLE).position, 41)
        self.assertEqual(store.read().generation, 1)

    def test_a_stale_expected_position_refuses_rather_than_overwrites(self):
        stale, store = self.store(), self.store()
        store.advance_cursor(ROLE, run=self.RUN, position=41, now=1000.0)
        # ``stale`` read position 40, then this writer carried the ref to 42: the
        # expectation no longer matches, so the advance is a conflict, not a write.
        store.advance_cursor(ROLE, run=self.RUN, position=42, now=1001.0)
        with self.assertRaises(CoordinationConflict):
            stale.advance_cursor(ROLE, run=self.RUN, position=43, now=1002.0, expected=40)
        self.assertEqual(store.cursor(ROLE).position, 42)

    def test_a_concurrent_advance_loses_the_conditional_push_rather_than_overwriting(self):
        winner, loser = self.store(), self.store()
        winner.advance_cursor(ROLE, run=self.RUN, position=41, now=1000.0)
        with mock.patch.object(loser, "_load", return_value=(None, CoordinationDocument())):
            with self.assertRaises(CoordinationConflict):
                loser.advance_cursor(ROLE, run=self.RUN, position=43, now=1001.0)
        self.assertEqual(winner.cursor(ROLE).position, 41)
        self.assertEqual(winner.read().generation, 1)

    def test_an_unadvanced_route_reads_as_never_advanced(self):
        # An empty document -- no ref at all -- answers "never advanced", not an error.
        self.assertIsNone(self.store().cursor(ROLE))
        store = self.store()
        store.advance_cursor(ROLE, run=self.RUN, position=41, now=1000.0)
        store.advance_cursor(self.OTHER_ROUTE, run="run-2", position=7, now=1001.0)
        # Two routes, two keys, one document: neither position is the other's.
        self.assertIsNone(self.store().cursor("never-advanced-route"))
        self.assertEqual(self.store().cursor(ROLE).position, 41)
        self.assertEqual(self.store().cursor(self.OTHER_ROUTE).position, 7)
        self.assertEqual(len(self.store().read().cursors), 2)

    def test_a_document_written_before_the_cursor_existed_still_parses(self):
        store = self.store()
        store.acquire_claim(ROLE, "session:one", "acct", "wake-1", now=1000.0)
        legacy = store.read().to_dict()
        del legacy["cursors"]                 # the document exactly as WR-2 wrote it
        store.write_raw({DEFAULT_BLOB: json.dumps(legacy, sort_keys=True).encode("utf-8")},
                        expected=self.remote_sha())
        recovered = self.store()
        self.assertEqual(dict(recovered.read().cursors), {})
        self.assertEqual(recovered.read().claims[ROLE].session, "session:one")
        self.assertIsNone(recovered.cursor(ROLE))
        # And a legacy document takes its first advance like any other.
        self.assertEqual(recovered.advance_cursor(ROLE, run=self.RUN, position=41,
                                                 now=1001.0).position, 41)
        self.assertEqual(self.store().cursor(ROLE).position, 41)

    def test_a_malformed_cursor_is_refused_in_the_seam_vocabulary(self):
        store = self.store()
        for route, kwargs in (("", {"run": self.RUN, "position": 41}),
                              (ROLE, {"run": "", "position": 41}),
                              (ROLE, {"run": self.RUN, "position": 0}),
                              (ROLE, {"run": self.RUN, "position": "41"}),
                              (ROLE, {"run": self.RUN, "position": True})):
            with self.assertRaises(CoordinationRefused):
                store.advance_cursor(route, now=1000.0, **kwargs)
        self.assertIsNone(self.remote_sha())   # nothing was written, not even a ref
        self.assertEqual(store.read().generation, 0)

    def test_a_document_cursor_mismatched_with_its_key_is_refused(self):
        store = self.store()
        store.advance_cursor(ROLE, run=self.RUN, position=41, now=1000.0)
        raw = store.read().to_dict()
        raw["cursors"] = {self.OTHER_ROUTE: raw["cursors"][ROLE]}
        with self.assertRaises(CoordinationRefused) as caught:
            CoordinationDocument.from_dict(raw)
        self.assertIn("names route", str(caught.exception))


class RoutePositionTestCase(CoordinationTestCase):
    """The read path a dispatcher takes: this seam asks the ref, and holds nothing."""

    RUN = "run-1"

    def seam(self) -> RoutePosition:
        return RoutePosition(self.store(), ROLE)

    def test_an_unadvanced_route_reads_as_never_advanced(self):
        seam = self.seam()
        self.assertIsNone(seam.read())
        self.assertIsNone(seam.resume(self.RUN))
        # Reading is an answer about an untouched ref, not a write that makes one.
        self.assertIsNone(self.remote_sha())

    def test_an_advance_reads_back_on_a_seam_that_carried_no_local_state(self):
        advanced = self.seam().advance(run=self.RUN, position=41, now=1000.0)
        self.assertEqual((advanced.run, advanced.position), (self.RUN, 41))
        # A fresh store is a new process on a new host: the position it resumes
        # after comes from the configured remote alone.
        moved = self.seam()
        self.assertEqual(moved.read(), advanced)
        self.assertEqual(moved.resume(self.RUN).position, 41)

    def test_the_seam_never_serves_a_copy_of_the_record(self):
        seam = self.seam()
        seam.advance(run=self.RUN, position=41, now=1000.0)
        # Another host carries the same route forward; this seam, which has held
        # no copy, reads the ref again and answers with what moved.
        self.store().advance_cursor(ROLE, run=self.RUN, position=42, now=1001.0)
        self.assertEqual(seam.read().position, 42)
        self.assertEqual(seam.resume(self.RUN).position, 42)

    def test_a_replayed_advance_is_idempotent_and_bumps_no_generation(self):
        store, seam = self.store(), self.seam()
        first = seam.advance(run=self.RUN, position=41, now=1000.0)
        self.assertEqual(seam.advance(run=self.RUN, position=41, now=1001.0), first)
        self.assertEqual(len(store.read().cursors), 1)
        self.assertEqual(store.read().generation, 1)

    def test_a_rewind_inside_one_run_is_refused(self):
        store, seam = self.store(), self.seam()
        seam.advance(run=self.RUN, position=41, now=1000.0)
        with self.assertRaises(CoordinationRefused):
            seam.advance(run=self.RUN, position=40, now=1001.0)
        self.assertEqual(seam.read().position, 41)
        self.assertEqual(store.read().generation, 1)

    def test_a_stale_expected_position_is_refused(self):
        seam = self.seam()
        seam.advance(run=self.RUN, position=41, now=1000.0)
        self.seam().advance(run=self.RUN, position=42, now=1001.0)
        with self.assertRaises(CoordinationConflict):
            seam.advance(run=self.RUN, position=43, now=1002.0, expected=41)
        self.assertEqual(seam.read().position, 42)

    def test_a_new_run_starts_a_fresh_watermark_read_from_the_ref(self):
        store = self.store()
        store.advance_cursor(ROLE, run="run-1", position=41, now=1000.0)
        # A successor host reads the same ref and is told it has handled nothing:
        # its predecessor's board is not its watermark, and the ref is not asked
        # to remember a run for it.
        successor = self.seam()
        self.assertIsNone(successor.resume("run-2"))
        self.assertEqual(successor.resume("run-1").position, 41)
        # Never fenced by that board: the successor's first handled message is its
        # own, even below the position its predecessor reached.
        self.assertEqual(successor.advance(run="run-2", position=3, now=1001.0).position, 3)
        self.assertEqual(self.seam().resume("run-2").position, 3)
        # One record per route, naming one run at a time.
        self.assertIsNone(self.seam().resume("run-1"))
        self.assertEqual(store.read().generation, 2)

    def test_a_malformed_seam_is_refused_in_the_seam_vocabulary(self):
        store = self.store()
        for route in ("", "  ", 41):
            with self.assertRaises(CoordinationRefused):
                RoutePosition(store, route)
        with self.assertRaises(CoordinationRefused):
            RoutePosition(None, ROLE)
        with self.assertRaises(CoordinationRefused):
            RoutePosition(store, ROLE).resume("")
        self.assertIsNone(self.remote_sha())    # refusing wrote nothing, not even a ref


class BoundaryTestCase(CoordinationTestCase):
    def test_a_record_carrying_a_machine_identity_is_refused(self):
        store = self.store()
        store.acquire_claim(ROLE, "session:one", "acct", "wake-1", now=1000.0)
        document = store.read().to_dict()
        document["claims"][ROLE]["host"] = "i-0a04cbb936d0732fe"
        with self.assertRaises(CoordinationRefused):
            CoordinationDocument.from_dict(document)

    def test_a_wrong_schema_is_refused(self):
        with self.assertRaises(CoordinationRefused):
            CoordinationDocument.from_dict({"schema": SCHEMA + 1})

    def test_the_store_never_reads_or_writes_an_issue_comment(self):
        import otto.coordination as module

        source = Path(module.__file__).read_text(encoding="utf-8")
        self.assertNotIn("/comments", source)
        self.assertNotIn("gh api", source)
        self.assertNotIn("import requests", source)


if __name__ == "__main__":
    unittest.main()
