"""WS-3a focused proof: bound helper work under one parent grant.

Design rationale
================
``otto/hosts/worker_helpers.py`` joins the approved helper interface
(``programmatic-dispatch`` ``PD-19``) with OMP ``task`` launches.  A root worker
that delegates gets *evidence only* back; the parent stays the sole submitter.
Every helper is linked to its parent before it starts, and it draws its slot
from the same durable pool (``otto/hosts/worker_limits.py``) as the parent's own
launches, so concurrent helpers cannot exceed the grant's last slot.

The mandated scenarios
----------------------
===========================  ==================================================
scenario                     expected outcome
===========================  ==================================================
N default                    a request with no route uses the binding route
justified X                  a different route needs a recorded reason
approved escalation          only a route the grant approves is reachable
distinct helper identity     a new launch cannot reuse a live capacity slot
parent exclusions            a helper brief keeps the parent's exclusions
permitted delegation         a binding with no ``delegate_to`` cannot delegate
same-call siblings           one call spawns several linked helpers
restricted writes            paths outside the parent grant are refused
recursive grants             a helper may not itself delegate
missing host capability      a host that cannot start helpers starts nothing
expired parent               a lapsed parent grant refuses every helper
one winner for a final slot  a 50-caller race admits exactly one helper
===========================  ==================================================

Evidence only
-------------
The launch record has no submit, merge or verdict field, and the rendered brief
carries the fixed PD-19 policy in one place, so a helper can never write an
independent branch or record a review verdict.  The proof asserts both.
"""

import hashlib
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto.hosts.worker_helpers import (
    HELPER_POLICY,
    HelperError,
    HelperHost,
    HelperLaunch,
    HelperLauncher,
    HelperRequest,
    HelperStore,
    ParentGrant,
    helper_route,
    launch_id_for,
)
from otto.hosts.worker_limits import Access, ProviderLimits

#: A full Git object name for the brief base.
_BASE = "a" * 40

_BRIEF = {
    "creator": "fleet-orchestrator",
    "reply_to": "banodoco/otto#422",
    "outcome": "placeholder",
    "repository": "banodoco/otto",
    "base_sha": _BASE,
    "branch": "fleet-operations/ws3a-helpers",
    "commit_policy": "commits only",
    "proof": ["tests.test_worker_helpers"],
    "role_ref": "worker",
    "role_revision": "ws3a",
    "role_text": "You are a bounded helper.",
    "lane_ref": "lane:fleet-operations",
    "lane_revision": "ws3a",
    "lane_text": "Do exactly this scoped outcome.",
    "escalation": "Return to the parent.",
    "stop_rules": "Stop at the scope edge.",
    "helper_policy": HELPER_POLICY,
}

#: The helper route the workspace routing file names for ``delegate_to`` (N).
_HELPER = "N"


def request(name, **kwargs):
    kwargs.setdefault("outcome", f"do {name}")
    return HelperRequest(name=name, **kwargs)


class Rig(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def limits(self, *, slots=4, expires_at=10_000.0, pool="helpers"):
        return ProviderLimits(self.root / "limits", Access(pool=pool, slots=slots,
                                                          expires_at=expires_at))

    def grant(self, **kwargs):
        kwargs.setdefault("parent_id", "op-root")
        kwargs.setdefault("root_id", "op-root")
        kwargs.setdefault("session", "session-root")
        kwargs.setdefault("route", "X")
        kwargs.setdefault("helper_route", _HELPER)
        kwargs.setdefault("approved_routes", ("X",))
        kwargs.setdefault("scope", ("otto/hosts/", "tests/"))
        kwargs.setdefault("expires_at", 10_000.0)
        return ParentGrant(**kwargs)

    def launcher(self, *, limits=None, grant=None, host=None, brief=None, clock=None):
        return HelperLauncher(
            store=HelperStore(self.root / "launches"),
            limits=limits or self.limits(),
            grant=grant or self.grant(),
            host=host or HelperHost("i-test", True),
            brief=brief if brief is not None else dict(_BRIEF),
            clock=clock or (lambda: 100.0))


class RouteResolution(Rig):
    def test_helper_defaults_to_the_binding_route(self):
        launcher = self.launcher()
        (launch,) = launcher.delegate([request("survey")], tool_call="call-1")
        self.assertEqual(launch.route, _HELPER)
        self.assertEqual(launch.requested_route, "")

    def test_a_different_route_requires_a_recorded_reason(self):
        launcher = self.launcher()
        with self.assertRaises(HelperError) as caught:
            launcher.delegate([request("race", route="X")], tool_call="call-1")
        self.assertIn("helper-route-justification-required", str(caught.exception))
        (launch,) = launcher.delegate(
            [request("race", route="X", reason="reproduce a crash race")], tool_call="call-2")
        self.assertEqual(launch.route, "X")
        self.assertEqual(launch.reason, "reproduce a crash race")

    def test_a_route_the_grant_does_not_approve_is_refused(self):
        # ``S`` is a real route, and the request even carries a reason, but this
        # grant approves only ``X`` for escalation: a reason is not a permission.
        launcher = self.launcher()
        with self.assertRaises(HelperError) as caught:
            launcher.delegate([request("design", route="S", reason="hard problem")],
                              tool_call="call-1")
        self.assertIn("helper-route-not-approved", str(caught.exception))
        self.assertEqual(launcher.limits.occupancy(), 0)
        self.assertEqual(launcher.store.children("op-root"), ())

    def test_each_approved_escalation_route_is_reachable(self):
        launcher = self.launcher(grant=self.grant(approved_routes=("S",)))
        (launch,) = launcher.delegate(
            [request("design", route="S", reason="the plan needs judgement")],
            tool_call="call-1")
        self.assertEqual(launch.route, "S")
        self.assertEqual(launch.reason, "the plan needs judgement")

    def test_the_helper_route_needs_no_separate_approval(self):
        # The declared helper route is approved by declaration alone, even when
        # the grant approves no other route at all.
        grant = self.grant(approved_routes=())
        self.assertTrue(grant.approves(_HELPER))
        self.assertFalse(grant.approves("X"))
        (launch,) = self.launcher(grant=grant).delegate(
            [request("survey")], tool_call="call-1")
        self.assertEqual(launch.route, _HELPER)

    def test_an_unapproved_route_is_refused_before_a_sibling_is_charged(self):
        launcher = self.launcher()
        with self.assertRaises(HelperError) as caught:
            launcher.delegate([request("survey"),
                               request("design", route="S", reason="hard problem")],
                              tool_call="call-1")
        self.assertIn("helper-route-not-approved", str(caught.exception))
        self.assertEqual(launcher.limits.occupancy(), 0,
                         "a refused call leaves no slot charged")
        self.assertEqual(launcher.store.children("op-root"), ())

    def test_a_parent_without_delegate_to_may_not_delegate(self):
        launcher = self.launcher(grant=self.grant(helper_route=None))
        with self.assertRaises(HelperError) as caught:
            launcher.delegate([request("survey")], tool_call="call-1")
        self.assertIn("delegation-not-permitted", str(caught.exception))

    def test_helper_route_reads_the_binding_delegate_to(self):
        self.assertEqual(helper_route({"role": "X", "delegate_to": "N"}), "N")
        self.assertIsNone(helper_route({"role": "N"}))
        self.assertIsNone(helper_route({"role": "N", "delegate_to": "  "}))

    def test_grant_resolves_from_a_binding(self):
        grant = ParentGrant.from_binding({"role": "X", "delegate_to": "N"},
                                         parent_id="op-1", root_id="op-1",
                                         session="s-1", scope=("otto/",),
                                         expires_at=500.0)
        self.assertEqual((grant.route, grant.helper_route), ("X", "N"))
        self.assertTrue(grant.is_root)

    def test_a_binding_may_name_the_routes_the_grant_approves(self):
        grant = ParentGrant.from_binding(
            {"role": "X", "delegate_to": "N", "approved_routes": ["X", "S"]},
            parent_id="op-1", root_id="op-1", session="s-1", scope=("otto/",),
            expires_at=500.0)
        self.assertEqual(grant.approved_routes, ("X", "S"))
        self.assertTrue(grant.approves("S"))
        # An explicit argument wins over the binding's own list.
        explicit = ParentGrant.from_binding(
            {"role": "X", "delegate_to": "N", "approved_routes": ["S"]},
            parent_id="op-1", root_id="op-1", session="s-1", scope=("otto/",),
            expires_at=500.0, approved_routes=["X"])
        self.assertEqual(explicit.approved_routes, ("X",))


class SiblingLaunches(Rig):
    def test_one_call_spawns_siblings_sharing_a_call_id(self):
        launcher = self.launcher()
        launches = launcher.delegate(
            [request("left"), request("right", route="X", reason="hard subproblem")],
            tool_call="call-7")
        self.assertEqual([l.slot for l in launches], [0, 1])
        self.assertEqual({l.tool_call_id for l in launches}, {"call-7"})
        self.assertEqual({l.parent_id for l in launches}, {"op-root"})
        self.assertEqual(len({l.launch_id for l in launches}), 2)
        self.assertEqual(launcher.store.siblings("call-7"), launches)
        self.assertEqual(launcher.store.children("op-root"), launches)

    def test_a_lost_reply_records_one_intent(self):
        launcher = self.launcher()
        first = launcher.delegate([request("survey")], tool_call="call-1")[0]
        # The store is the record of the start; reading it back is the reply.
        self.assertEqual(launcher.store.read(first.launch_id), first)
        self.assertEqual(first.launch_id, launch_id_for("op-root", "call-1", 0))

    def test_a_conflicting_helper_launch_is_refused(self):
        store = HelperStore(self.root / "launches")
        first = HelperLaunch(
            launch_id="fixed", parent_id="op-root", root_id="op-root", session="s",
            tool_call_id="call-1", slot=0, name="survey", route="N", requested_route="",
            reason="", brief_sha256="0" * 64, allowed_paths=(), capacity_key="k",
            generation=1)
        store.record(first)
        changed = HelperLaunch(**{**first.to_dict(), "name": "other"})
        with self.assertRaises(HelperError) as caught:
            store.record(changed)
        self.assertIn("conflicting helper launch", str(caught.exception))

    def test_an_identical_replay_returns_the_recorded_launch(self):
        store = HelperStore(self.root / "launches")
        launch = HelperLaunch(
            launch_id="fixed", parent_id="op-root", root_id="op-root", session="s",
            tool_call_id="call-1", slot=0, name="survey", route="N", requested_route="",
            reason="", brief_sha256="0" * 64, allowed_paths=("otto/hosts/",),
            capacity_key="k", generation=1)
        self.assertEqual(store.record(launch), launch)
        # A lost reply re-sends the identical intent.  It must be idempotent even
        # though JSON decodes ``allowed_paths`` back as a list, not a tuple.
        self.assertEqual(store.record(launch), launch)
        self.assertEqual(store.read("fixed"), launch)


class BoundedGrant(Rig):
    def test_a_helper_may_not_write_outside_its_scope(self):
        launcher = self.launcher()
        with self.assertRaises(HelperError) as caught:
            launcher.delegate([request("escape", allowed_paths=("secrets/",))],
                              tool_call="call-1")
        self.assertIn("scope-exceeds-grant", str(caught.exception))

    def test_a_helper_brief_carries_its_scoped_paths(self):
        launcher = self.launcher()
        (launch,) = launcher.delegate(
            [request("survey", allowed_paths=("otto/hosts/",),
                     excluded_paths=("otto/boards.py",), proof=["tests.test_helpers"])],
            tool_call="call-1")
        self.assertEqual(launch.allowed_paths, ("otto/hosts/",))
        self.assertEqual(len(launch.brief_sha256), 64)

    def test_a_helper_brief_keeps_the_parent_exclusions(self):
        # A helper may narrow its parent's exclusions, never drop them: the
        # rendered brief carries the union of the parent's and the request's.
        launcher = self.launcher(brief={**_BRIEF, "excluded_paths": ("otto/boards.py",)})
        rendered = launcher._render(
            request("survey", excluded_paths=("otto/hosts/base.py", "otto/boards.py")))
        self.assertIn("otto/boards.py", rendered.text)
        self.assertIn("otto/hosts/base.py", rendered.text)
        # A union, not a concatenation: the shared exclusion is rendered once.
        self.assertEqual(rendered.text.count("otto/boards.py"), 1)
        (launch,) = launcher.delegate(
            [request("survey", excluded_paths=("otto/hosts/base.py",))], tool_call="call-1")
        self.assertEqual(launch.brief_sha256, rendered.sha256)

    def test_a_helper_may_not_delegate_further(self):
        nested = self.grant(parent_id="op-helper-1", root_id="op-root")
        launcher = self.launcher(grant=nested)
        with self.assertRaises(HelperError) as caught:
            launcher.delegate([request("survey")], tool_call="call-1")
        self.assertIn("recursive-grant-refused", str(caught.exception))

    def test_a_host_without_helper_capability_starts_nothing(self):
        launcher = self.launcher(host=HelperHost("i-blind", False, "no task tool"))
        with self.assertRaises(HelperError) as caught:
            launcher.delegate([request("survey")], tool_call="call-1")
        self.assertIn("host-capability-missing", str(caught.exception))
        self.assertIn("no task tool", str(caught.exception))

    def test_an_expired_parent_refuses_helpers(self):
        launcher = self.launcher(clock=lambda: 500.0)
        expired = self.grant(expires_at=400.0)
        with self.assertRaises(HelperError) as caught:
            self.launcher(grant=expired, clock=lambda: 500.0).delegate(
                [request("survey")], tool_call="call-1")
        self.assertIn("parent-expired", str(caught.exception))
        # A live clock the other side of the expiry is accepted.
        self.assertEqual(len(launcher.delegate([request("survey")], tool_call="call-2")), 1)


class CapacityCharge(Rig):
    def test_capacity_is_charged_then_released_exactly_once(self):
        launcher = self.launcher(limits=self.limits(slots=1))
        (launch,) = launcher.delegate([request("survey")], tool_call="call-1")
        self.assertEqual(launcher.limits.occupancy(), 1)
        self.assertEqual(launch.capacity_key, "op-root/survey/1")
        self.assertTrue(launcher.release(launch, now=110.0))
        self.assertFalse(launcher.release(launch, now=111.0))
        self.assertEqual(launcher.limits.occupancy(), 0)

    def test_a_replayed_call_keeps_one_slot(self):
        launcher = self.launcher(limits=self.limits(slots=2))
        first = launcher.delegate([request("survey")], tool_call="call-1")
        # The lost-reply retry of the same call is idempotent: one launch, one
        # slot, and no false release of the live helper's slot.
        second = launcher.delegate([request("survey")], tool_call="call-1")
        self.assertEqual([l.launch_id for l in second], [l.launch_id for l in first])
        self.assertEqual(launcher.limits.occupancy(), 1)

    def test_a_reused_slot_is_not_released_by_a_later_refusal(self):
        launcher = self.launcher(limits=self.limits(slots=1))
        launcher.delegate([request("survey")], tool_call="call-1")
        self.assertEqual(launcher.limits.occupancy(), 1)
        # This call replays the live launch (reused, so nothing newly charged)
        # and adds one the full pool cannot take.  The refusal releases only what
        # the call charged -- nothing -- so the live helper keeps its slot.
        with self.assertRaises(HelperError) as caught:
            launcher.delegate([request("survey"), request("extra")], tool_call="call-1")
        self.assertIn("capacity-full", str(caught.exception))
        self.assertEqual(launcher.limits.occupancy(), 1,
                         "a replayed admission must not free the live helper's slot")

    def test_one_winner_for_a_final_slot(self):
        launcher = self.launcher(limits=self.limits(slots=1))
        barrier = threading.Barrier(50)
        wins, refused = [], []
        lock = threading.Lock()

        def run(index):
            barrier.wait()
            try:
                launcher.delegate([request(f"helper-{index}")], tool_call=f"call-{index}")
                with lock:
                    wins.append(index)
            except HelperError as error:
                with lock:
                    refused.append(str(error))

        threads = [threading.Thread(target=run, args=(i,)) for i in range(50)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(wins), 1, f"expected one winner, got {wins}")
        self.assertEqual(len(refused), 49)
        self.assertTrue(all("capacity-full" in reason for reason in refused))
        self.assertEqual(launcher.limits.occupancy(), 1)

    def test_a_call_that_cannot_be_charged_launches_nothing(self):
        launcher = self.launcher(limits=self.limits(slots=1))
        with self.assertRaises(HelperError) as caught:
            launcher.delegate([request("left"), request("right")], tool_call="call-1")
        self.assertIn("capacity-full", str(caught.exception))
        self.assertEqual(launcher.limits.occupancy(), 0, "a refused call releases its charge")
        self.assertEqual(launcher.store.children("op-root"), ())

    def test_same_named_siblings_in_one_call_are_refused(self):
        # Two siblings named alike at one generation would share the capacity key
        # ``{root}/{name}/{generation}`` -- one live slot for two launches.  The
        # call is refused before anything is charged.
        launcher = self.launcher()
        with self.assertRaises(HelperError) as caught:
            launcher.delegate([request("survey"), request("survey")], tool_call="call-1")
        self.assertIn("duplicate-helper-identity", str(caught.exception))
        self.assertEqual(launcher.limits.occupancy(), 0)
        self.assertEqual(launcher.store.children("op-root"), ())

    def test_same_named_siblings_at_distinct_generations_get_their_own_slots(self):
        launcher = self.launcher(limits=self.limits(slots=2))
        launches = launcher.delegate(
            [request("survey"), request("survey", generation=2)], tool_call="call-1")
        self.assertEqual([l.capacity_key for l in launches],
                         ["op-root/survey/1", "op-root/survey/2"])
        self.assertEqual(launcher.limits.occupancy(), 2)

    def test_a_distinct_launch_cannot_reuse_a_live_capacity_key(self):
        launcher = self.launcher()
        (first,) = launcher.delegate([request("survey")], tool_call="call-1")
        self.assertEqual(first.capacity_key, "op-root/survey/1")
        # A later call -- and so a distinct launch id -- that lands on the same
        # live key is refused: it would otherwise run as a second helper on the
        # first helper's slot.  Only this attempt's own replay may reuse a key.
        with self.assertRaises(HelperError) as caught:
            launcher.delegate([request("survey")], tool_call="call-2")
        self.assertIn("capacity-key-reused", str(caught.exception))
        self.assertEqual(launcher.limits.occupancy(), 1)
        self.assertEqual([l.launch_id for l in launcher.store.children("op-root")],
                         [first.launch_id])


class _RacingHelperStore(HelperStore):
    """A store whose first ``record`` pauses, widening the publication race.

    The pause lands between a call's capacity charge and its intent write -- the
    exact window in which a second call on the same task call can observe a
    held-but-unrecorded key.
    """

    def __init__(self, root, *, pause=0.4):
        super().__init__(root)
        self._pause = pause
        self._first = True
        self._guard = threading.Lock()

    def record(self, launch):
        with self._guard:
            first = self._first
            self._first = False
        if first:
            time.sleep(self._pause)
        return super().record(launch)


class AtomicCall(Rig):
    def test_a_store_conflict_charges_no_slot(self):
        # Pre-record a launch that reuses call-1/slot-1's identity but differs in
        # content.  The call must be refused before any slot is charged, so a
        # refused call can never leak the pool it touched.
        store = HelperStore(self.root / "launches")
        launcher = HelperLauncher(
            store=store, limits=self.limits(slots=4), grant=self.grant(),
            host=HelperHost("i-test", True), brief=dict(_BRIEF), clock=lambda: 100.0)
        colliding = HelperLaunch(
            launch_id=launch_id_for("op-root", "call-1", 1), parent_id="op-root",
            root_id="op-root", session="session-root", tool_call_id="call-1", slot=1,
            name="other", route="N", requested_route="", reason="",
            brief_sha256="0" * 64, allowed_paths=(), capacity_key="k", generation=1)
        store.record(colliding)

        with self.assertRaises(HelperError) as caught:
            launcher.delegate([request("left"), request("right")], tool_call="call-1")
        self.assertIn("conflict", str(caught.exception))
        self.assertEqual(launcher.limits.occupancy(), 0,
                         "a refused call must leave no slot charged")
        self.assertEqual(launcher.store.children("op-root"), (colliding,),
                         "the conflicting record is the only intent stored")

    def test_overlapping_calls_on_one_task_call_serialize_publication(self):
        # The store-conflict check, the charge and the record are one critical
        # section per store.  Without it two overlapping calls on one task call
        # interleave: the first has charged the identity but not yet recorded
        # it, so the second sees the key held but the launch unrecorded and
        # refuses with ``capacity-key-reused`` -- a spurious refusal of a
        # legitimate sibling.  Serialized, both replay onto one intent.
        store = _RacingHelperStore(self.root / "launches")
        launcher = HelperLauncher(
            store=store, limits=self.limits(slots=2), grant=self.grant(),
            host=HelperHost("i-test", True), brief=dict(_BRIEF), clock=lambda: 100.0)
        outcomes, guard = [], threading.Lock()

        def run():
            try:
                (launch,) = launcher.delegate([request("survey")], tool_call="call-1")
                value = launch.launch_id
            except HelperError as error:
                value = error
            with guard:
                outcomes.append(value)

        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        refusals = [o for o in outcomes if isinstance(o, HelperError)]
        self.assertEqual(refusals, [], f"a concurrent call spuriously refused: {refusals}")
        self.assertEqual(len(set(outcomes)), 1, "one task call, one helper identity")
        self.assertEqual(launcher.limits.occupancy(), 1)
        self.assertEqual(len(launcher.store.children("op-root")), 1)


class StoreBoundary(Rig):
    def test_a_launch_id_cannot_escape_the_store_root(self):
        store = HelperStore(self.root / "launches")
        for launch_id in ("../escape", "nested/escape", "/etc/passwd", ".."):
            escaping = HelperLaunch(
                launch_id=launch_id, parent_id="op-root", root_id="op-root",
                session="s", tool_call_id="c", slot=0, name="x", route="N",
                requested_route="", reason="", brief_sha256="0" * 64,
                allowed_paths=(), capacity_key="k", generation=1)
            with self.assertRaises(HelperError):
                store.record(escaping)
            with self.assertRaises(HelperError):
                store.read(launch_id)
        self.assertFalse((self.root / "escape.json").exists())
        self.assertFalse((self.root / "launches" / "nested").exists())


class EvidenceOnly(Rig):
    def test_the_parent_remains_the_sole_submitter(self):
        launcher = self.launcher()
        launches = launcher.delegate([request("left"), request("right")], tool_call="c")
        self.assertTrue(all(l.evidence_only for l in launches))
        for forbidden in ("submit", "merge", "verdict", "delegate"):
            self.assertFalse(hasattr(launches[0], forbidden), forbidden)

    def test_the_brief_carries_the_helper_policy(self):
        launcher = self.launcher()
        (launch,) = launcher.delegate([request("survey")], tool_call="call-1")
        brief = launcher._render(request("survey"))
        self.assertEqual(launch.brief_sha256, brief.sha256)
        self.assertEqual(brief.sha256, hashlib.sha256(brief.text.encode()).hexdigest())
        self.assertIn("Return evidence only", brief.text)
        self.assertIn("sole submitter", brief.text)


if __name__ == "__main__":
    unittest.main()
