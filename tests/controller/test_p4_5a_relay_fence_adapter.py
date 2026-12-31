"""P4-5a: the personal-relay fence adapter — canonical due-slot identity.

The relay's daemon fenced nothing and, where it fenced, keyed a slot on the poll
instant rather than the schedule's scheduled due instant, so a ``12:00:17`` poll
and the ``12:00:00`` cron occurrence minted two different keys and the fence was
never bilateral. This module proves the adapter fixes that at the interop seam:

* **due-slot identity** — a poll inside an occurrence's window resolves to that
  occurrence's canonical key, byte-identical to ``ScheduleSpec``'s own
  ``due_slots``/``next_slot``; two poll instants inside one window yield one key;
* **shared ref + schema** — the write lands at
  ``refs/otto/coordination/schedules/<id>`` as the same ``schema=1`` document a
  plain ``GitCas`` reads;
* **bilateral uniqueness** — a second host on the same ref can never reserve the
  same ``(schedule_id, canonical_utc_slot)`` twice, even across a takeover;
* **expired-holder takeover** — generation advances, the inherited spent slot
  stays spent;
* **deferral vs ambiguity** — an exit-75 deferral needs ``no_launch_evidence``;
  ambiguity fails closed;
* **ref-namespace refusal** — a colliding remote is refused before any write;
* **import closure** — the adapter pulls in neither ``otto.runtime`` nor
  ``otto.cli``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from otto.controller.cas import (  # noqa: E402
    SCHEMA,
    ControllerRefused,
    GitCas,
    schedule_ref,
)
from otto.controller.fence import (  # noqa: E402
    AMBIGUOUS,
    DEFERRED_NO_LAUNCH,
    FAILED,
    REQUIRES_RECONCILIATION,
    RESERVED,
    SPENT_STATES,
    ReservationRefused,
    ScheduleSlotKey,
)
from otto.controller.relay_fence import (  # noqa: E402
    RelayFenceAdapter,
    RelayFenceRefused,
)
from otto.controller.runner import ScheduleSpec  # noqa: E402

SCHEDULE = "nightly-orchestrator"
HOURLY = "0 * * * *"
SLOT_1200 = "2026-01-01T12:00:00Z"

IDENTITY = {
    "GIT_AUTHOR_NAME": "Relay Fence Test",
    "GIT_AUTHOR_EMAIL": "relay-fence@example.test",
    "GIT_COMMITTER_NAME": "Relay Fence Test",
    "GIT_COMMITTER_EMAIL": "relay-fence@example.test",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, text=True, capture_output=True,
                          check=True, env={**os.environ, **IDENTITY})


def _at(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _hourly(schedule_id: str = SCHEDULE) -> ScheduleSpec:
    return ScheduleSpec(schedule_id=schedule_id, kind="cron", schedule=HOURLY)


class _Clock:
    def __init__(self, moment: str = "2026-01-01T00:00:00Z") -> None:
        self.moment = _at(moment)

    def __call__(self) -> datetime:
        return self.moment


class _AdapterCase(unittest.TestCase):
    """A real bare remote; adapters read the ref fresh — i.e. different hosts."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.remote = self.root / "remote.git"
        _git(self.root, "init", "--bare", "--quiet", str(self.remote))
        self.clock = _Clock()
        self._adapters: list[RelayFenceAdapter] = []

    def adapter(self, *schedule_ids: str, holder: str = "relay-host-a") -> RelayFenceAdapter:
        adapter = RelayFenceAdapter(str(self.remote), list(schedule_ids) or [SCHEDULE],
                                    holder=holder, clock=self.clock)
        self.addCleanup(adapter.close)
        self._adapters.append(adapter)
        return adapter

    def remote_refs(self) -> list[str]:
        listed = subprocess.run(["git", "ls-remote", "--refs", str(self.remote)],
                                text=True, capture_output=True, check=True,
                                env={**os.environ, **IDENTITY})
        return [line.partition("\t")[2] for line in listed.stdout.splitlines() if line]


class DueSlotIdentityTest(_AdapterCase):
    """The core fix: a poll instant maps to the schedule's canonical due slot."""

    def test_a_late_poll_resolves_to_the_scheduled_occurrence(self):
        spec = _hourly()
        adapter = self.adapter()
        resolved = adapter.due_slot(spec, "2026-01-01T12:00:17Z")
        self.assertEqual(SLOT_1200, resolved)
        # Byte-identical to what the schedule's own cadence names: the
        # occurrence ``due_slots`` returns and the one ``next_slot`` from just
        # before the occurrence would reserve.
        self.assertEqual(spec.due_slots(_at("2026-01-01T11:59:59Z"),
                                        _at("2026-01-01T12:00:17Z"))[-1], resolved)
        self.assertEqual(spec.next_slot(_at("2026-01-01T11:59:59Z")), resolved)

    def test_two_poll_instants_inside_one_window_mint_one_key(self):
        spec = _hourly()
        adapter = self.adapter()
        self.assertEqual("2026-01-01T12:00:00Z", adapter.due_slot(spec, "2026-01-01T12:00:17Z"))
        self.assertEqual("2026-01-01T12:00:00Z", adapter.due_slot(spec, "2026-01-01T12:59:59Z"))
        self.assertEqual("2026-01-01T13:00:00Z", adapter.due_slot(spec, "2026-01-01T13:00:00Z"))

    def test_a_once_in_the_future_is_not_due(self):
        spec = ScheduleSpec(schedule_id=SCHEDULE, kind="once", schedule="2026-01-02T00:00:00Z")
        self.assertIsNone(self.adapter().due_slot(spec, "2026-01-01T12:00:17Z"))
        self.assertEqual("2026-01-02T00:00:00Z",
                         self.adapter().due_slot(spec, "2026-01-02T00:00:03Z"))

    def test_a_non_canonical_instant_is_refused(self):
        spec = _hourly()
        adapter = self.adapter()
        for bad in ("2026-01-01T12:00:17+00:00", "2026-01-01 12:00:17", "tomorrow"):
            with self.assertRaises(ControllerRefused):
                adapter.due_slot(spec, bad)


class SharedRefSchemaTest(_AdapterCase):
    """The relay writes the same ref and the same ``schema=1`` document."""

    def test_reserve_due_writes_the_shared_ref_and_document(self):
        adapter = self.adapter()
        reservation = adapter.reserve_due(_hourly(), "2026-01-01T12:00:17Z")
        self.assertIsNotNone(reservation)
        self.assertEqual(RESERVED, reservation.state)
        self.assertEqual(SLOT_1200, reservation.canonical_utc_slot)

        ref = schedule_ref(SCHEDULE)
        self.assertEqual(ref, adapter.ref_for(SCHEDULE))
        self.assertIn(ref, self.remote_refs(), "the reservation lands on the shared ref")

        # The relay's half reads it back with a plain GitCas.
        reader = GitCas(str(self.remote), ref=ref)
        self.addCleanup(reader.close)
        _sha, document = reader.read()
        self.assertEqual(SCHEMA, document["schema"])
        self.assertEqual(1, document["generation"])
        self.assertEqual("relay-host-a", document["ownership"]["holder"])
        row = document["slots"][f"{SCHEDULE}@{SLOT_1200}"]
        self.assertEqual(RESERVED, row["state"])
        self.assertEqual("relay-host-a", row["holder"])


class BilateralUniquenessTest(_AdapterCase):
    """Two hosts on one ref can never reserve the same slot twice."""

    def test_a_second_host_cannot_reserve_the_same_slot(self):
        spec = _hourly()
        winner = self.adapter(holder="relay-host-a")
        self.assertIsNotNone(winner.reserve_due(spec, "2026-01-01T12:00:17Z"))

        later = self.adapter(holder="relay-host-b")
        with self.assertRaises(ReservationRefused) as caught:
            later.reserve_due(spec, "2026-01-01T12:00:42Z")
        # The live incumbent refuses the second writer before the slot is even
        # reached; exactly one reservation exists.
        self.assertIn("live holder", str(caught.exception))
        row = winner.fence_for(SCHEDULE).reservation(ScheduleSlotKey.of(SCHEDULE, SLOT_1200))
        self.assertEqual("relay-host-a", row.holder)

    def test_the_slot_key_is_unique_even_for_the_same_holder(self):
        spec = _hourly()
        host = self.adapter(holder="relay-host-a")
        host.reserve_due(spec, "2026-01-01T12:00:17Z")
        # A second poll inside the same window resolves to the same key and is
        # refused: uniqueness is the slot key, not the writer.
        with self.assertRaises(ReservationRefused) as caught:
            host.reserve_due(spec, "2026-01-01T12:30:00Z")
        self.assertEqual(RESERVED, caught.exception.state)


class ExpiredHolderTakeoverTest(_AdapterCase):
    """A takeover advances ownership; it never un-spends a slot."""

    def test_takeover_adopts_the_expired_holder_but_not_its_spent_slot(self):
        spec = _hourly()
        self.clock.moment = _at("2026-01-01T12:00:17Z")
        host_a = self.adapter(holder="relay-host-a")
        reservation = host_a.reserve_due(spec, "2026-01-01T12:00:17Z")
        self.assertIsNotNone(reservation)
        host_b = self.adapter(holder="relay-host-b")

        # While the incumbent's 900s lease is fresh the takeover is refused.
        self.clock.moment = _at("2026-01-01T12:05:00Z")
        with self.assertRaises(ReservationRefused) as caught:
            host_b.take_over_expired(SCHEDULE, "relay-host-b")
        self.assertIn("live holder", str(caught.exception))

        # Past the lease it is adopted — generation advances, ownership moves.
        self.clock.moment = _at("2026-01-01T12:40:00Z")
        taken = host_b.take_over_expired(SCHEDULE, "relay-host-b")
        self.assertEqual("relay-host-b", taken.holder)
        self.assertEqual(2, taken.generation)

        # ...but the inherited, spent slot stays spent.
        with self.assertRaises(ReservationRefused) as refused:
            host_b.reserve_due(spec, "2026-01-01T12:59:00Z")
        self.assertEqual(RESERVED, refused.exception.state)
        row = host_b.fence_for(SCHEDULE).reservation(ScheduleSlotKey.of(SCHEDULE, SLOT_1200))
        self.assertEqual("relay-host-a", row.holder, "the spent row's vintage is not rewritten")
        self.assertEqual(1, row.generation)

    def test_a_live_foreign_holder_is_not_displaced(self):
        self.clock.moment = _at("2026-01-01T12:00:17Z")
        self.adapter(holder="relay-host-a").reserve_due(_hourly(), "2026-01-01T12:00:17Z")
        host_b = self.adapter(holder="relay-host-b")
        with self.assertRaises(RelayFenceRefused) as caught:
            host_b.take_over_expired(SCHEDULE, "relay-host-b")
        self.assertIn("live holder", str(caught.exception))
        self.assertEqual("relay-host-a", host_b.fence_for(SCHEDULE).ownership().holder)


class DeferralVsAmbiguityTest(_AdapterCase):
    """Only a proven no-launch deferral is re-armable; ambiguity fails closed."""

    def test_defer_requires_evidence_and_is_the_only_rearmable_state(self):
        spec = _hourly()
        adapter = self.adapter()
        reservation = adapter.reserve_due(spec, "2026-01-01T12:00:17Z")
        key = reservation.key

        with self.assertRaises(ReservationRefused):
            adapter.defer_no_launch(key, "relay-host-a", reservation.generation,
                                    intent_id=reservation.intent_id)

        deferred = adapter.defer_no_launch(
            key, "relay-host-a", reservation.generation,
            intent_id=reservation.intent_id,
            no_launch_evidence={"reason": "host lock busy", "returncode": 75})
        self.assertEqual(DEFERRED_NO_LAUNCH, deferred.state)
        self.assertNotIn(DEFERRED_NO_LAUNCH, SPENT_STATES, "a deferral carries proof nothing ran")

        # A retry cannot invent a new verdict for the previous attempt.
        with self.assertRaises(ReservationRefused):
            adapter.reserve_due(spec, "2026-01-01T12:30:00Z",
                                no_launch_evidence={"reason": "retry", "returncode": 0})
        rearmed = adapter.reserve_due(spec, "2026-01-01T12:30:00Z",
                                      no_launch_evidence=deferred.no_launch_evidence)
        self.assertEqual(RESERVED, rearmed.state)

    def test_ambiguity_marks_the_slot_spent_and_is_never_relaunched(self):
        spec = _hourly()
        adapter = self.adapter()
        reservation = adapter.reserve_due(spec, "2026-01-01T12:00:17Z")
        marked = adapter.mark_ambiguous(reservation.key, "relay-host-a", reservation.generation,
                                        {"error": "launcher died"},
                                        intent_id=reservation.intent_id)
        self.assertEqual(AMBIGUOUS, marked.state)
        self.assertIn(AMBIGUOUS, SPENT_STATES)
        self.assertEqual(REQUIRES_RECONCILIATION,
                         adapter.fence_for(SCHEDULE).reconcile_ambiguous(
                             reservation.key, "relay-host-a", reservation.generation))
        with self.assertRaises(ReservationRefused) as caught:
            adapter.reserve_due(spec, "2026-01-01T12:45:00Z")
        self.assertEqual(AMBIGUOUS, caught.exception.state)

    def test_a_known_failure_is_terminal_and_spent(self):
        spec = _hourly()
        adapter = self.adapter()
        reservation = adapter.reserve_due(spec, "2026-01-01T12:00:17Z")
        failed = adapter.fail(reservation.key, "relay-host-a", reservation.generation,
                              {"returncode": 1}, intent_id=reservation.intent_id)
        self.assertEqual(FAILED, failed.state)
        with self.assertRaises(ReservationRefused):
            adapter.reserve_due(spec, "2026-01-01T12:59:00Z")


class RefNamespaceRefusalTest(_AdapterCase):
    """A colliding remote is refused before anything is written."""

    def _seed_ref(self, ref: str) -> None:
        work = self.root / "seed"
        work.mkdir()
        _git(work, "init", "-q")
        (work / "f.txt").write_text("x", encoding="utf-8")
        _git(work, "add", "f.txt")
        _git(work, "commit", "-q", "-m", "seed")
        _git(work, "push", "-q", str(self.remote), f"HEAD:{ref}")

    def test_a_colliding_ancestor_ref_refuses_construction_before_writing(self):
        self._seed_ref("refs/otto/coordination")
        with self.assertRaises(ControllerRefused) as caught:
            RelayFenceAdapter(str(self.remote), [SCHEDULE], holder="relay-host-a",
                              clock=self.clock)
        self.assertIn("cannot coexist", str(caught.exception))
        self.assertNotIn(schedule_ref(SCHEDULE), self.remote_refs(),
                         "the refused adapter must not have written its own ref")

    def test_an_empty_remote_or_schedule_set_is_refused(self):
        with self.assertRaises(ControllerRefused):
            RelayFenceAdapter(None, [SCHEDULE], holder="relay-host-a")
        with self.assertRaises(ControllerRefused):
            RelayFenceAdapter(str(self.remote), [], holder="relay-host-a")
        with self.assertRaises(ControllerRefused):
            RelayFenceAdapter(str(self.remote), [SCHEDULE, SCHEDULE], holder="relay-host-a")


class ImportClosureTest(unittest.TestCase):
    """The adapter stays a leaf: no ``otto.runtime``, no ``otto.cli``."""

    PROBE = r"""
import json, sys
before = set(sys.modules)
import otto.controller.relay_fence
new = set(sys.modules) - before
runtime = sorted(m for m in new if m == "otto.runtime" or m.startswith("otto.runtime."))
cli = sorted(m for m in new if m == "otto.cli" or m.startswith("otto.cli."))
otto = sorted(m for m in new if m.startswith("otto"))
print(json.dumps({"runtime": runtime, "cli": cli, "otto": otto}))
"""

    def test_the_adapter_pulls_in_no_runtime_and_no_cli(self):
        result = subprocess.run([sys.executable, "-c", self.PROBE], capture_output=True,
                                text=True, cwd=str(_REPO_ROOT), check=True)
        seen = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual([], seen["runtime"], "relay_fence must not import otto.runtime.*")
        self.assertEqual([], seen["cli"], "relay_fence must not import otto.cli")
        # The adapter's own modules, the two shared dependency-free leaves the
        # controller delegates to -- the Git transport (``otto.core.git_cas``)
        # and the bounded ``tool_readiness`` record its receipts carry
        # (``otto.core.tool_readiness``, reached through ``otto.controller.runner``)
        # -- and nothing else.
        allowed = ("otto", "otto.core", "otto.core.git_cas", "otto.core.tool_readiness",
                   "otto.core.cron_weekdays", "otto.controller")
        outside = [m for m in seen["otto"] if not (
            m in allowed or m.startswith("otto.controller."))]
        self.assertEqual([], outside, f"the adapter reached outside the leaf: {outside}")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
