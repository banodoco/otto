"""Focused proof for HC-4b.4 -- bounded on-demand worker admission, live-holder
queueing and fenced takeover (``otto/runtime/admission.py``).

What is asserted here, in the order the card names it:

* **concurrent sends** -- a second send while a holder runs is *queued* on it,
  never given a second worker;
* **a quiet live job** -- a live but silent holder still queues, because
  ``running_job`` names it;
* **unknown ownership** -- an unobservable fleet ``waits`` and names the next
  mover; nothing is admitted and no second holder is started;
* **host loss** -- a takeover of an unheld route is an ordinary fresh admission,
  never a displacement;
* **a safe takeover** -- a holder is displaced only with an RT-1 ``may_terminate``
  verdict *and* an RT-3 confirmed stop, and only then is the coordination
  generation bumped by CAS;
* **a stale write** -- the authority refuses a claimant presenting a superseded
  generation, and the admission surfaces a refused claim as a refusal;
* **budget exhaustion** -- a full (or lapsed) provider pool refuses and starts
  nothing;
* **cleanup** -- after a confirmed stop the predecessor's slot is freed and the
  successor admitted, so the pool holds exactly one holder throughout.

Every seam is injected (observation, authority, pool, stopper), so no token,
socket, provider or account is touched.  The real ``GitHubBackedAuthority`` and
``ProviderLimits`` are exercised over an in-memory ref and a temp store, so the
CAS fence and the slot bound are the production ones.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from otto import wake  # noqa: E402
from otto.hosts.worker_limits import Access, LimitRequest, ProviderLimits  # noqa: E402
from otto.runtime.admission import (  # noqa: E402
    LAUNCH,
    QUEUE,
    REFUSED,
    TAKEOVER,
    WAIT,
    SlotIdentity,
    WorkerAdmission,
)
from otto.runtime.github_authority import GitHubBackedAuthority, lease_key  # noqa: E402
from otto.runtime.store import StoreConflict  # noqa: E402

KEY = lease_key(100200300, 7)
EMPTY_DOC = json.dumps({"version": 1, "leases": [], "asks": [], "resolutions": []})


class MemoryRef:
    """An in-memory coordination ref: ``fetch`` plus a compare-and-swap ``push``."""

    def __init__(self, text=EMPTY_DOC):
        self._text = text
        self._version = 0

    def fetch(self):
        return self._text, f"etag-{self._version}"

    def push(self, text, *, expected_etag):
        if expected_etag != f"etag-{self._version}":
            raise StoreConflict("the coordination ref moved under this writer")
        self._text = text
        self._version += 1
        return f"etag-{self._version}"


class FakeObservation:
    """A ``JobObservation`` whose answer is fixed for one test."""

    def __init__(self, running=None):
        self.running = running

    def running_job(self, route):
        return self.running

    def job_state(self, job_id):
        return wake.JOB_UNKNOWN


class FakeStopper:
    """An RT-3 stop double: returns the configured outcome and records the call."""

    def __init__(self, outcome="stopped"):
        self.outcome = outcome
        self.calls = []

    def stop(self, identity, *, reason, requested_by):
        self.calls.append((identity, reason, requested_by))
        return SimpleNamespace(outcome=self.outcome, identity=identity)


def route(identity="repo#7"):
    return SimpleNamespace(identity=identity, binding_id=identity, role="quick-chat",
                           issue=7, generation=1)


def op(name, generation=1):
    return SlotIdentity(operation_id=name, attempt_id=name, generation=generation)


def health(may_terminate, reason="idle beyond grace"):
    return SimpleNamespace(may_terminate=may_terminate, reason=reason)

def pool_key(identity):
    """The provider pool's own key for one identity (``op/attempt/generation``)."""
    return LimitRequest(identity.operation_id, identity.attempt_id,
                        identity.generation).key


def admission_for(temporary, *, running=None, slots=3, expires_at=None,
                  stopper_outcome="stopped", now=1000.0):
    ref = MemoryRef()
    authority = GitHubBackedAuthority(ref, clock=lambda: now)
    pool = ProviderLimits(str(temporary),
                          Access(pool="workers", slots=slots,
                                 expires_at=1e12 if expires_at is None else expires_at))
    stopper = FakeStopper(stopper_outcome)
    admit = WorkerAdmission(observation=FakeObservation(running), authority=authority,
                            limits=pool, stopper=stopper, holder_label="holder",
                            clock=lambda: now)
    return admit, authority, pool, stopper


class QueueTests(unittest.TestCase):
    def test_a_concurrent_send_queues_on_the_live_holder(self):
        with tempfile.TemporaryDirectory() as temporary:
            admit, _, pool, _ = admission_for(temporary, running="job-1")
            decision = admit.decide(route(), operation=op("new"))
            self.assertEqual(decision.action, QUEUE)
            self.assertEqual(decision.holder, "job-1")
            self.assertEqual(pool.occupancy(), 0)  # nothing was admitted

    def test_a_quiet_live_job_still_queues(self):
        with tempfile.TemporaryDirectory() as temporary:
            admit, _, _, _ = admission_for(temporary, running="job-quiet")
            decision = admit.decide(route(), operation=op("new"))
            self.assertEqual(decision.action, QUEUE)
            self.assertEqual(decision.holder, "job-quiet")


class UnknownTests(unittest.TestCase):
    def test_an_unobservable_fleet_waits_and_names_the_next_mover(self):
        with tempfile.TemporaryDirectory() as temporary:
            admit, authority, pool, _ = admission_for(temporary,
                                                      running=wake.JOB_UNKNOWN)
            decision = admit.decide(route(), operation=op("new"))
            self.assertEqual(decision.action, WAIT)
            self.assertTrue(decision.next_mover)
            self.assertEqual(pool.occupancy(), 0)
            self.assertEqual(authority.generation(KEY), 0)


class LaunchTests(unittest.TestCase):
    def test_a_free_slot_admits_one_bounded_worker(self):
        with tempfile.TemporaryDirectory() as temporary:
            admit, _, pool, _ = admission_for(temporary)
            decision = admit.decide(route(), operation=op("worker-a"))
            self.assertEqual(decision.action, LAUNCH)
            self.assertEqual(decision.occupancy, 1)
            self.assertIn(pool_key(op("worker-a")), pool.resources())

    def test_a_full_pool_refuses_and_starts_nothing(self):
        with tempfile.TemporaryDirectory() as temporary:
            admit, _, pool, _ = admission_for(temporary, slots=1)
            pool.admit(LimitRequest("held", "held", 1), now=1000.0)
            decision = admit.decide(route(), operation=op("worker-b"))
            self.assertEqual(decision.action, REFUSED)
            self.assertIn("capacity-full", decision.reason)
            self.assertEqual(pool.occupancy(), 1)  # the held slot is untouched

    def test_a_lapsed_grant_refuses(self):
        with tempfile.TemporaryDirectory() as temporary:
            admit, _, pool, _ = admission_for(temporary, expires_at=500.0)
            decision = admit.decide(route(), operation=op("worker-c"))
            self.assertEqual(decision.action, REFUSED)
            self.assertIn("access-expired", decision.reason)
            self.assertEqual(pool.occupancy(), 0)


class TakeoverTests(unittest.TestCase):
    def test_a_takeover_needs_a_terminable_health_verdict(self):
        with tempfile.TemporaryDirectory() as temporary:
            admit, authority, pool, stopper = admission_for(temporary, running="job-1")
            decision = admit.takeover(route(), key=KEY, operation=op("successor"),
                                      predecessor=op("job-1-holder"),
                                      health=health(False, "no heartbeat evidence"),
                                      reason="cancellation-deadline",
                                      requested_by="orchestrator")
            self.assertEqual(decision.action, REFUSED)
            self.assertEqual(stopper.calls, [])          # never stopped blind
            self.assertEqual(authority.generation(KEY), 0)  # never bumped

    def test_a_safe_takeover_stops_first_then_bumps_the_generation(self):
        with tempfile.TemporaryDirectory() as temporary:
            admit, authority, pool, stopper = admission_for(temporary, running="job-1")
            predecessor = op("job-1-holder")
            pool.admit(LimitRequest(predecessor.operation_id, predecessor.attempt_id,
                                    predecessor.generation), now=1000.0)
            decision = admit.takeover(route(), key=KEY, operation=op("successor"),
                                      predecessor=predecessor,
                                      health=health(True),
                                      reason="cancellation-deadline",
                                      requested_by="orchestrator")
            self.assertEqual(decision.action, TAKEOVER)
            self.assertEqual(decision.generation, 1)
            # The stop was issued for the exact predecessor identity...
            self.assertEqual([call[0] for call in stopper.calls], [predecessor])
            # ...the coordination generation moved by CAS...
            self.assertEqual(authority.generation(KEY), 1)
            # ...and the pool holds exactly the one successor (predecessor freed).
            self.assertEqual(pool.occupancy(), 1)
            resources = pool.resources()
            self.assertIn(pool_key(op("successor")), resources)
            self.assertTrue(resources[pool_key(predecessor)].confirmed_stopped)

    def test_an_unresolved_drain_never_bumps_the_generation(self):
        with tempfile.TemporaryDirectory() as temporary:
            admit, authority, pool, _ = admission_for(temporary, running="job-1",
                                                      stopper_outcome="unresolved")
            decision = admit.takeover(route(), key=KEY, operation=op("successor"),
                                      predecessor=op("job-1-holder"),
                                      health=health(True),
                                      reason="cancellation-deadline",
                                      requested_by="orchestrator")
            self.assertEqual(decision.action, WAIT)
            self.assertEqual(authority.generation(KEY), 0)
            self.assertEqual(pool.occupancy(), 0)

    def test_a_host_loss_is_a_fresh_admission_not_a_displacement(self):
        with tempfile.TemporaryDirectory() as temporary:
            admit, authority, pool, stopper = admission_for(temporary, running=None)
            decision = admit.takeover(route(), key=KEY, operation=op("successor"),
                                      predecessor=op("job-1-holder"),
                                      health=health(False),
                                      reason="cancellation-deadline",
                                      requested_by="orchestrator")
            self.assertEqual(decision.action, LAUNCH)
            self.assertEqual(stopper.calls, [])
            self.assertEqual(authority.generation(KEY), 0)


class FenceTests(unittest.TestCase):
    def test_a_stale_claimant_is_refused_by_the_authority(self):
        ref = MemoryRef()
        authority = GitHubBackedAuthority(ref, clock=lambda: 1000.0)
        authority.claim(KEY, "holder-1", "op-1", expected_generation=0, now=1000.0)
        # A claimant still holding the pre-move generation is refused, not served.
        with self.assertRaises(StoreConflict):
            authority.claim(KEY, "holder-2", "op-2", expected_generation=0, now=1000.0)

    def test_a_refused_claim_surfaces_as_a_refusal(self):
        class RefusingAuthority:
            def generation(self, key):
                return 0

            def claim(self, *args, **kwargs):
                raise StoreConflict("the coordination ref moved under this writer")

        with tempfile.TemporaryDirectory() as temporary:
            pool = ProviderLimits(str(temporary),
                                  Access(pool="workers", slots=2, expires_at=1e12))
            admit = WorkerAdmission(observation=FakeObservation("job-1"),
                                    authority=RefusingAuthority(), limits=pool,
                                    stopper=FakeStopper("stopped"), clock=lambda: 1000.0)
            decision = admit.takeover(route(), key=KEY, operation=op("successor"),
                                      predecessor=op("job-1-holder"),
                                      health=health(True),
                                      reason="cancellation-deadline",
                                      requested_by="orchestrator")
            self.assertEqual(decision.action, REFUSED)
            self.assertEqual(pool.occupancy(), 0)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
