"""P4-5a F2 proof: the per-schedule fence is wired into every dispatch path.

Three things this module exists to prove, none of which the earlier leaf suite
covered:

* **an expired incumbent stops authorising writes and is adopted by a
  takeover** — ``generation`` frames ownership only, so the takeover cannot
  re-launch the spent slot it inherits;
* **``refs/otto/coordination`` and its ``/schedules/...`` children cannot
  coexist** on a conventional Git ref store, and the refusal happens *before*
  the first write;
* **the dispatch path is never handed ``fence=None``** — the store builds a real
  fence per schedule, and a runner without one is refused where it is built.
"""

from __future__ import annotations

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
    ControllerRefused,
    ref_ancestors,
    ref_namespace_collisions,
)
from otto.controller.fence import (  # noqa: E402
    FAILED,
    RESERVED,
    GitCasScheduleFence,
    ReservationRefused,
    ScheduleSlotKey,
    ScheduleStore,
)
from otto.controller.runner import ControllerRunner  # noqa: E402

SCHEDULE = "nightly-orchestrator"
SLOT = "2026-01-01T03:00:00Z"
SLOT_2 = "2026-01-01T04:00:00Z"

IDENTITY = {
    "GIT_AUTHOR_NAME": "Controller Test",
    "GIT_AUTHOR_EMAIL": "controller@example.test",
    "GIT_COMMITTER_NAME": "Controller Test",
    "GIT_COMMITTER_EMAIL": "controller@example.test",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, text=True, capture_output=True,
                          check=True, env={**os.environ, **IDENTITY})


def _at(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


class _Clock:
    def __init__(self, moment: str = "2026-01-01T00:00:00Z") -> None:
        self.moment = _at(moment)

    def __call__(self) -> datetime:
        return self.moment


class RefNamespaceTest(unittest.TestCase):
    def test_ancestors_of_a_schedule_ref_are_its_directory_paths(self):
        self.assertEqual(["refs", "refs/otto", "refs/otto/coordination",
                          "refs/otto/coordination/schedules"],
                         ref_ancestors("refs/otto/coordination/schedules/x"))
        self.assertIn("refs/otto/coordination",
                      ref_ancestors("refs/otto/coordination/schedules/x"))

    def test_a_bare_ancestor_collides_with_its_children_in_both_directions(self):
        child = "refs/otto/coordination/schedules/x"
        root = "refs/otto/coordination"
        self.assertEqual([(root, child)], ref_namespace_collisions(child, [root]))
        self.assertEqual([(root, child)], ref_namespace_collisions(root, [child]))

    def test_unrelated_siblings_do_not_collide(self):
        self.assertEqual([], ref_namespace_collisions(
            "refs/otto/coordination/schedules/x",
            ["refs/otto/coordination/schedules/y", "refs/heads/main"]))

    def test_a_deeper_ancestor_collides_too(self):
        self.assertEqual(
            [("refs/otto/coordination/schedules", "refs/otto/coordination/schedules/x")],
            ref_namespace_collisions("refs/otto/coordination/schedules/x",
                                     ["refs/otto/coordination/schedules"]))


class ScheduleStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.remote = self.root / "remote.git"
        _git(self.root, "init", "--bare", "--quiet", str(self.remote))
        self.stores: list[ScheduleStore] = []

    def store(self, *ids: str) -> ScheduleStore:
        store = ScheduleStore(str(self.remote), list(ids) or ["s"])
        self.addCleanup(store.close)
        self.stores.append(store)
        return store

    def _seed_ref(self, ref: str) -> None:
        work = self.root / "seed"
        work.mkdir()
        _git(work, "init", "-q")
        (work / "f.txt").write_text("x", encoding="utf-8")
        _git(work, "add", "f.txt")
        _git(work, "commit", "-q", "-m", "seed")
        _git(work, "push", "-q", str(self.remote), f"HEAD:{ref}")

    def test_the_store_builds_one_real_fence_per_schedule(self):
        store = self.store("alpha", "beta")
        self.assertEqual(("alpha", "beta"), store.schedule_ids)
        store.bind("alpha")
        store.claim_ownership("host-a")
        store.bind("beta")
        self.assertIsNone(store.ownership(), "beta is a different ref and has no owner")
        store.claim_ownership("host-a")
        # The two schedules fence independently: alpha keeps generation 1.
        self.assertEqual(1, store.fence_for("alpha").ownership().generation)
        self.assertEqual(1, store.fence_for("beta").ownership().generation)

    def test_the_store_refuses_an_empty_or_duplicated_or_unfenced_set(self):
        with self.assertRaises(ControllerRefused):
            ScheduleStore(str(self.remote), [])
        with self.assertRaises(ControllerRefused):
            ScheduleStore(str(self.remote), ["a", "a"])
        with self.assertRaises(ControllerRefused):
            ScheduleStore(None, ["a"])

    def test_binding_an_unknown_schedule_is_refused(self):
        store = self.store("alpha")
        with self.assertRaises(ControllerRefused):
            store.bind("gamma")

    def test_the_namespace_collision_is_refused_before_any_write(self):
        # A conventional ref store cannot hold ``refs/otto/coordination`` and
        # ``refs/otto/coordination/schedules/x`` at once; the store refuses the
        # collision and writes nothing.
        self._seed_ref("refs/otto/coordination")
        with self.assertRaises(ControllerRefused) as caught:
            self.store(SCHEDULE)
        self.assertIn("cannot coexist", str(caught.exception))
        listed = subprocess.run(["git", "ls-remote", "--refs", str(self.remote)],
                                text=True, capture_output=True, check=True,
                                env={**os.environ, **IDENTITY}).stdout
        self.assertNotIn("refs/otto/coordination/schedules", listed,
                         "the refused store must not have written its own ref")


class ExpiredHolderTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.remote = self.root / "remote.git"
        _git(self.root, "init", "--bare", "--quiet", str(self.remote))
        self.clock = _Clock()
        self.fences: list[GitCasScheduleFence] = []

    def fence(self) -> GitCasScheduleFence:
        fence = GitCasScheduleFence(str(self.remote), SCHEDULE, clock=self.clock)
        self.addCleanup(fence.close)
        self.fences.append(fence)
        return fence

    def test_an_expired_incumbent_cannot_keep_reserving(self):
        self.fence().claim_ownership("host-a", ttl_s=60)
        self.fence().reserve_slot(ScheduleSlotKey.of(SCHEDULE, SLOT), "host-a", 1, "intent-1")
        self.clock.moment = _at("2026-01-01T00:05:00Z")  # past the 60s lease
        with self.assertRaises(ReservationRefused) as caught:
            self.fence().reserve_slot(ScheduleSlotKey.of(SCHEDULE, SLOT_2), "host-a", 1,
                                      "intent-2")
        self.assertIn("expired", str(caught.exception))

    def test_a_takeover_adopts_an_expired_foreign_holder(self):
        self.fence().claim_ownership("host-a", ttl_s=60)
        self.clock.moment = _at("2026-01-01T00:05:00Z")
        taken = self.fence().take_over("host-b")
        self.assertEqual("host-b", taken.holder)
        self.assertEqual(2, taken.generation)
        fresh = self.fence().reserve_slot(ScheduleSlotKey.of(SCHEDULE, SLOT_2), "host-b", 2,
                                          "intent-b")
        self.assertEqual(RESERVED, fresh.state)

    def test_a_takeover_cannot_launch_the_spent_slot_it_inherits(self):
        self.fence().claim_ownership("host-a", ttl_s=60)
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        self.fence().record_dispatch(key, "host-a", 1, {"pid": 1}, intent_id="intent-a")
        self.fence().record_outcome(key, "host-a", 1, FAILED, {"exit": 1}, intent_id="intent-a")
        self.clock.moment = _at("2026-01-01T00:05:00Z")
        takeover = self.fence().take_over("host-b")
        self.assertEqual(2, takeover.generation)
        with self.assertRaises(ReservationRefused) as caught:
            self.fence().reserve_slot(key, "host-b", 2, "intent-b")
        self.assertEqual(FAILED, caught.exception.state)
        row = self.fence().reservation(key)
        self.assertEqual("host-a", row.holder, "the spent row's vintage is not rewritten")
        self.assertEqual(1, row.generation)

    def test_a_live_foreign_holder_is_not_displaced_by_a_takeover(self):
        self.fence().claim_ownership("host-a", ttl_s=900)
        with self.assertRaises(ReservationRefused) as caught:
            self.fence().take_over("host-b")
        self.assertIn("live holder", str(caught.exception))
        self.assertEqual("host-a", self.fence().ownership().holder)


class DispatchPathFenceTest(unittest.TestCase):
    def test_a_runner_without_a_fence_is_refused(self):
        with self.assertRaises(ControllerRefused):
            ControllerRunner([{"id": SCHEDULE, "kind": "once", "schedule": SLOT}], fence=None,
                             mode="live")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
