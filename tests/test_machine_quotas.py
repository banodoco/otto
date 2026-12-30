"""MQ-1 focused proof: one machine, one slot at every level.

Two controllers, one durable store, one counting provider and one controlled
clock (``dev/projects/project-machine-quotas/tasks.md``). Every number is a test
fixture. None is an approved limit.

"Zero mutations" is always asserted the same way: the store file's bytes, the
file names beside it and the provider's effect counters are unchanged.
"""

import hashlib
import sys
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto.core.machine_quotas import (
    COUNTED_STATES,
    LAUNCH_WINDOW_SECONDS,
    ActorClaim,
    ActorRoleBinding,
    ControlledClock,
    CostBounds,
    DemandKey,
    FakeMachineProvider,
    MachineAsk,
    ProjectAssignment,
    QuotaController,
    QuotaError,
    QuotaPolicy,
    QuotaRefused,
    QuotaRequest,
    QuotaReservationStore,
    RoleGrant,
    RoleRule,
    ScopePath,
    illustrative_pilot_policy,
    render_preview,
)

HOUR = 3600
START = 1_800_000_000.0
COST = CostBounds(host_class="medium", hourly_rate_usd=0.05, storage_gib_month_usd=0.08,
                  max_machine_hours=400, max_storage_gib=4000, max_lease_seconds=2 * HOUR,
                  max_total_lifetime_seconds=8 * HOUR)
ASK = MachineAsk(host_class="medium", lease_seconds=2 * HOUR, lifetime_seconds=8 * HOUR, storage_gib=50)
ZERO_ROLES = ("manager", "dispatcher", "worker", "helper")

PORTFOLIO = ScopePath("acme", None)
WORKSPACE = ScopePath("acme", "studio")
RELEASE = ScopePath("acme", "studio", "r1")
LANE_A = ScopePath("acme", "studio", "r1", "A")
LANE_B = ScopePath("acme", "studio", "r1", "B")


def policy(workspace=4, release=3, lanes=None, *, portfolio=40, version=1, **changes):
    ceilings = {"portfolio:acme": portfolio, "workspace:studio": workspace, "release:studio/r1": release}
    ceilings.update({f"lane:studio/{name}": n for name, n in (lanes or {"A": 2, "B": 2}).items()})
    settings = dict(
        version=version, enabled=True, expires_at=START + 1000 * HOUR,
        ceilings={key: n for key, n in ceilings.items() if n is not None},
        roles=(RoleRule("chairman", "portfolio", 40), RoleRule("initiative-lead", "workspace", 24),
               RoleRule("release-lead", "release", 16), RoleRule("orchestrator", "lane", 12),
               *(RoleRule(role, "lane", 0) for role in ZERO_ROLES)),
        cost=COST, approver="Chairman", consult="Release Lead")
    return QuotaPolicy(**{**settings, **changes})


class FixtureAuthority:
    """The trusted records, held in memory. Tests change them as their owners would."""

    def __init__(self):
        self.assignments, self.bindings = {}, {}

    def assignment(self, demand):
        return self.assignments.get((demand.workspace, demand.project_run))

    def binding(self, actor_id):
        return self.bindings.get(actor_id)

    def assign(self, run, scope, state="runnable", **changes):
        self.assignments[(scope.workspace, run)] = ProjectAssignment(**{
            "workspace": scope.workspace, "project_run": run, "project_slug": run, "scope": scope,
            "state": state, "assigned_lane": scope.lane, "direct_lead_allowed": scope.lane is None,
            **changes})

    def appoint(self, actor, *grants, session="s1", generation=1):
        self.bindings[actor] = ActorRoleBinding(actor, tuple(
            RoleGrant(role, scope, epoch, sponsor) for role, scope, epoch, sponsor in grants),
            session, generation)

    def copy(self):
        other = FixtureAuthority()
        other.assignments, other.bindings = dict(self.assignments), dict(self.bindings)
        return other


class QuotaCase(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "quota.json"
        self.clock, self.provider = ControlledClock(START), FakeMachineProvider()
        self.authority = FixtureAuthority()
        self.authority.appoint("cleo", ("chairman", PORTFOLIO, 1, None))
        self.authority.appoint("ines", ("initiative-lead", WORKSPACE, 1, "cleo"))
        self.authority.appoint("rita", ("release-lead", RELEASE, 1, "ines"))
        self.authority.appoint("orla", ("orchestrator", LANE_A, 1, "rita"))
        self.authority.appoint("omar", ("orchestrator", LANE_B, 1, "rita"))
        self.open(policy())

    def open(self, active):
        """Start again with an empty store under ``active``; two controllers share it."""

        self.path.unlink(missing_ok=True)
        self.store = QuotaReservationStore.provision(self.path, active)
        self.one = self.controller()
        self.two = self.controller()

    def controller(self, authority=None):
        return QuotaController(QuotaReservationStore(self.path), self.provider,
                               authority or self.authority, self.clock)

    def claim(self, actor, role=None, **changes):
        binding = self.authority.bindings[actor]
        grant = next(g for g in binding.roles if role in (None, g.role))
        return replace(ActorClaim(actor, grant.role, binding.session_id, binding.generation,
                                  grant.holder_epoch), **changes)

    def ask(self, actor, run, scope=LANE_A, *, op=None, attempt="a1", claim=None, assign=True, **changes):
        """A request; by default its run is also accepted and assigned to ``scope``."""

        if assign and (scope.workspace, run) not in self.authority.assignments:
            self.authority.assign(run, scope)
        return QuotaRequest(**{
            "demand": DemandKey(scope.workspace, run), "scope": scope, "claim": claim or self.claim(actor),
            "operation_id": op or f"op-{run}", "attempt_id": attempt, "ask": ASK, **changes})

    def grant(self, actor, run, scope=LANE_A, **changes):
        decision = self.one.request(self.ask(actor, run, scope, **changes))
        self.assertEqual((decision.outcome, decision.code), ("granted", None), decision.detail)
        return decision.reservation

    def release(self, reservation, actor="ines", *, disk=0):
        self.provider.set_state(reservation.provider_token, "terminated", storage_gib=disk)
        return self.one.confirm_released(self.claim(actor), reservation.reservation_id)

    def usage(self):
        return self.one.inspect(workspace="studio").usage_summary

    def fingerprint(self):
        return (hashlib.sha256(self.path.read_bytes()).hexdigest(), self.store.snapshot().revision,
                sorted(p.name for p in self.path.parent.iterdir()),
                self.provider.launch_calls, self.provider.purchases)

    def assert_refused(self, request, code, *, outcome="refused", by=None):
        """Refused for ``code``, identically in preview, with zero mutations."""

        before = self.fingerprint()
        controller = by or self.one
        preview = controller.inspect(request)
        self.assertEqual((preview.decision.outcome, preview.limiting_reason), (outcome, code),
                         preview.decision.detail)
        decision = controller.request(request)
        self.assertEqual(decision, preview.decision)
        self.assertIsNone(decision.reservation)
        self.assertEqual(self.fingerprint(), before)
        return preview

    def race(self, *calls):
        """Run the calls from one starting line and return their results in order."""

        line, results = threading.Barrier(len(calls)), [None] * len(calls)

        def run(index, call):
            line.wait()
            results[index] = call()

        threads = [threading.Thread(target=run, args=item) for item in enumerate(calls)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return results


class SharedLane(QuotaCase):
    def test_lead_and_orchestrator_fill_one_lane_and_one_retry_wins(self):
        first = self.grant("rita", "run-1")
        self.grant("orla", "run-2")
        self.assertIn("A 2/2", self.usage())
        third, fourth = self.ask("orla", "run-3"), self.ask("rita", "run-4")
        for waiting in (third, fourth):
            view = self.assert_refused(waiting, "ceiling-reached", outcome="waiting")
            self.assertEqual(view.limiting_scope, "lane:studio/A")

        self.assertTrue(self.release(first).freed)
        results = self.race(lambda: self.one.request(third), lambda: self.two.request(fourth))
        self.assertEqual(sorted(d.outcome for d in results), ["granted", "waiting"])
        self.assertIn("A 2/2", self.usage())
        self.assertEqual(self.provider.launch_calls, 3)

    def test_worked_two_lane_example(self):
        """``allocation.md``: ceilings 4/3/2; the exhausted release refuses B despite lane space."""

        self.open(policy(portfolio=None))       # This workspace uses three levels.
        lane_a, lane_b = (replace(lane, portfolio=None) for lane in (LANE_A, LANE_B))
        started_by_lead = self.grant("rita", "run-a1", lane_a)
        self.one.hand_over(self.claim("rita"), started_by_lead.reservation_id, "orla")
        self.grant("orla", "run-a2", lane_a)
        self.grant("omar", "run-b1", lane_b)
        self.assertEqual(self.usage(), "workspace 3/4, release 3/3, A 2/2, B 1/2")

        waiting = self.ask("omar", "run-b2", lane_b)
        for request in (waiting, self.ask("ines", "run-b2", lane_b)):
            view = self.assert_refused(request, "ceiling-reached", outcome="waiting")
            self.assertEqual(view.limiting_scope, "release:studio/r1")
            self.assertEqual(str(view.current_usage), "release 3/3")

        self.release(started_by_lead)
        self.assertEqual(self.two.request(waiting).outcome, "granted")
        self.assertEqual(self.usage(), "workspace 3/4, release 3/3, A 1/2, B 2/2")

    def test_handover_keeps_one_charge_and_moves_the_holder(self):
        held = self.grant("rita", "run-1")
        budget = self.one.inspect().machine_hours_committed
        moved = self.one.hand_over(self.claim("rita"), held.reservation_id, "orla")
        self.assertEqual((moved.requester, moved.holder, moved.scope), ("rita", "orla", held.scope))
        self.assertEqual(moved.provider_token, held.provider_token)
        self.assertEqual(self.one.request(self.ask("orla", "run-1", op="op-mine")).reservation.reservation_id,
                         held.reservation_id)
        self.assertIn("A 1/2", self.usage())
        self.assertEqual(self.one.inspect().machine_hours_committed, budget)
        self.assertEqual(self.provider.launch_calls, 1)
        with self.assertRaises(QuotaRefused) as caught:
            self.one.hand_over(self.claim("rita"), held.reservation_id, "omar")
        self.assertEqual(caught.exception.code, "outside-role-scope")

    def test_lane_keeps_one_allowance_across_releases(self):
        self.open(policy(ceilings={"portfolio:acme": 9, "workspace:studio": 9, "release:studio/r1": 9,
                                   "release:studio/r2": 9, "lane:studio/A": 2}))
        next_release = replace(LANE_A, release="r2")
        self.grant("orla", "run-1")
        self.grant("orla", "run-2", next_release)
        view = self.assert_refused(self.ask("orla", "run-3", next_release), "ceiling-reached",
                                   outcome="waiting")
        self.assertEqual(view.limiting_scope, "lane:studio/A")
        self.assertEqual(view.usage_summary,
                         "portfolio 2/9, workspace 2/9, release r1 1/9, release r2 1/9, A 2/2")


class PilotMatrix(QuotaCase):
    def setUp(self):
        super().setUp()
        self.pilot = illustrative_pilot_policy(
            portfolio="acme", workspace="studio", release="r1", lanes=("A", "B"),
            roles={"portfolio": "chairman", "workspace": "initiative-lead", "release": "release-lead",
                   "lane": "orchestrator"},
            zero_roles=ZERO_ROLES, cost=COST, expires_at=START + 100 * HOUR)
        self.open(self.pilot)

    def test_matrix_values(self):
        self.assertEqual({(r.role, r.level): r.allowance for r in self.pilot.roles if r.allowance},
                         {("chairman", "portfolio"): 40, ("initiative-lead", "workspace"): 24,
                          ("release-lead", "release"): 16, ("orchestrator", "lane"): 12})

    def test_direct_use_by_chairman_and_both_leads(self):
        self.assertEqual(self.grant("cleo", "run-c", WORKSPACE).scope.level, "workspace")
        self.grant("ines", "run-i", WORKSPACE)
        self.grant("rita", "run-r", RELEASE)
        self.assertEqual(self.usage(), "portfolio 3/40, workspace 3/24, release 1/16, A 0/12, B 0/12")

    def test_each_broader_role_can_equip_the_scope_beneath_it(self):
        for actor, scope, holder in (("cleo", WORKSPACE, "ines"), ("cleo", RELEASE, "rita"),
                                     ("ines", LANE_A, "orla"), ("rita", LANE_B, "omar")):
            with self.subTest(actor=actor, scope=scope.key):
                held = self.grant(actor, f"run-{actor}-{holder}", scope)
                moved = self.one.hand_over(self.claim(actor), held.reservation_id, holder)
                self.assertEqual((moved.requester, moved.holder), (actor, holder))
        self.assertEqual(self.usage(), "portfolio 4/40, workspace 4/24, release 3/16, A 1/12, B 1/12")

    def test_zero_roles_cannot_provision_even_as_holders(self):
        held = self.grant("orla", "run-held")
        for role in ZERO_ROLES:
            with self.subTest(role=role):
                self.authority.appoint(f"{role}-1", (role, LANE_A, 1, "orla"))
                self.assert_refused(self.ask(f"{role}-1", f"run-{role}"), "role-zero-allowance")
        self.assertEqual(self.one.hand_over(self.claim("orla"), held.reservation_id, "worker-1").holder,
                         "worker-1")
        self.assert_refused(self.ask("worker-1", "run-more"), "role-zero-allowance")

    def test_delegation_ends_with_the_delegator(self):
        self.grant("orla", "run-1")
        del self.authority.bindings["cleo"]     # The root of cleo -> ines -> rita -> orla.
        self.assert_refused(self.ask("orla", "run-2"), "delegation-invalid")

    def test_a_peer_cannot_delegate(self):
        self.authority.appoint("olga", ("orchestrator", LANE_A, 2, "orla"))
        self.assert_refused(self.ask("olga", "run-1"), "delegation-invalid")

    def test_twelve_held_thirteenth_waits_until_one_verified_release(self):
        held = [self.grant("orla", f"run-{n}") for n in range(12)]
        thirteenth, fourteenth = self.ask("orla", "run-13"), self.ask("rita", "run-14")
        self.assert_refused(thirteenth, "ceiling-reached", outcome="waiting")

        self.provider.set_state(held[0].provider_token, "stopped")
        self.one.mark_stopped_assigned(self.claim("orla"), held[0].reservation_id)
        self.clock.advance(9 * HOUR)            # Past the lease and the lifetime.
        self.assert_refused(thirteenth, "ceiling-reached", outcome="waiting")

        self.assertTrue(self.release(held[0], "orla").freed)
        results = self.race(lambda: self.one.request(thirteenth), lambda: self.two.request(fourteenth))
        self.assertEqual(sorted(d.outcome for d in results), ["granted", "waiting"])
        self.assertIn("A 12/12", self.usage())


class RolesResolveByScope(QuotaCase):
    def test_one_person_with_two_roles_is_charged_once(self):
        self.authority.appoint("dana", ("initiative-lead", WORKSPACE, 5, None), ("release-lead", RELEASE, 2, None))
        self.open(policy(workspace=2, release=1, lanes={"A": 1}))
        as_release = self.ask("dana", "run-1", claim=self.claim("dana", "release-lead"))
        as_initiative = replace(as_release, operation_id="op-other-hat",
                                claim=self.claim("dana", "initiative-lead"))
        granted = self.one.request(as_release)
        again = self.two.request(as_initiative)
        self.assertEqual((granted.outcome, again.outcome), ("granted", "existing"))
        self.assertEqual(again.reservation.reservation_id, granted.reservation.reservation_id)
        view = self.one.inspect()
        self.assertEqual(view.usage_summary, "portfolio 1/40, workspace 1/2, release 1/1, A 1/1")
        self.assertEqual((view.machine_hours_committed, view.storage_gib_committed), (8, 50))
        for role in ("initiative-lead", "release-lead"):    # Holding both adds no room under either.
            self.assert_refused(self.ask("dana", "run-2", claim=self.claim("dana", role)),
                                "ceiling-reached", outcome="waiting")

    def test_one_role_name_at_two_levels_is_two_rules(self):
        self.authority.appoint("dana", ("lead", WORKSPACE, 5, None), ("lead", RELEASE, 2, None))
        self.open(policy(workspace=9, release=9, lanes={"A": 9},
                         roles=(RoleRule("lead", "workspace", 2), RoleRule("lead", "release", 1))))
        narrow = self.claim("dana", holder_epoch=2)
        self.grant("dana", "run-1", claim=narrow)
        view = self.assert_refused(self.ask("dana", "run-2", claim=narrow), "role-allowance-reached",
                                   outcome="waiting")
        self.assertEqual(view.limiting_scope, "release:studio/r1")
        wide = self.claim("dana", level="workspace", holder_epoch=5)
        self.grant("dana", "run-2", claim=wide)
        self.assert_refused(self.ask("dana", "run-3", claim=wide), "role-allowance-reached", outcome="waiting")
        self.assert_refused(self.ask("dana", "run-3", claim=replace(wide, level="release")),
                            "stale-holder-epoch")

    def test_roles_a_policy_does_not_map(self):
        self.authority.appoint("orla", ("orchestrator", LANE_A, 1, None), ("curator", LANE_A, 1, None),
                               ("orchestrator", RELEASE, 1, None))
        self.assert_refused(self.ask("orla", "run-1", claim=self.claim("orla", "curator")), "unknown-role")
        self.assert_refused(self.ask("orla", "run-1", claim=self.claim("orla", level="release")), "unknown-role")


class FailsClosed(QuotaCase):
    def test_limits_and_policy(self):
        request = self.ask("orla", "run-1")
        for label, active, code in (
                ("no policy", None, "policy-missing"),
                ("disabled", policy(enabled=False), "policy-disabled"),
                ("expired", policy(expires_at=START), "policy-expired"),
                ("missing lane", policy(lanes={"B": 2}), "missing-ceiling"),
                ("missing parent", policy(portfolio=None), "missing-ceiling"),
                ("zero lane", policy(lanes={"A": 0}), "zero-ceiling"),
                ("zero parent", policy(workspace=0), "zero-ceiling"),
                ("other host class", policy(cost=replace(COST, host_class="small")), "host-class-not-allowed"),
                ("short lease", policy(cost=replace(COST, max_lease_seconds=60)), "lease-too-long"),
                ("short life", policy(cost=replace(COST, max_total_lifetime_seconds=2 * HOUR)),
                 "lifetime-too-long")):
            with self.subTest(label):
                self.open(active)
                self.assert_refused(request, code)

    def test_negative_or_untyped_ceilings_are_not_a_policy(self):
        for bad in (-1, True, 2.0, None):
            with self.subTest(bad=bad), self.assertRaises(QuotaError):
                policy(ceilings={"lane:studio/A": bad})

    def test_incomplete_inventory(self):
        self.provider.inventory_complete = False
        self.assert_refused(self.ask("orla", "run-1"), "inventory-incomplete")

    def test_an_assignment_cannot_skip_a_limited_level(self):
        for scope in (ScopePath("acme", "studio", None, "A"), ScopePath(None, "studio", "r1", "A")):
            with self.subTest(scope=scope):
                self.authority.assign("run-1", scope)
                self.authority.appoint("orla", ("orchestrator", LANE_A, 1, None))
                self.assert_refused(self.ask("orla", "run-1", scope), "scope-incomplete")

    def test_a_flat_workspace_needs_only_its_own_ceiling(self):
        flat = ScopePath(None, "solo")
        self.authority.appoint("sam", ("maker", flat, 1, None))
        self.open(policy(ceilings={"workspace:solo": 1}, roles=(RoleRule("maker", "workspace", 1),)))
        self.grant("sam", "run-1", flat)
        self.assertEqual(self.one.inspect().usage_summary, "workspace 1/1")

    def test_only_eligible_runs_create_demand(self):
        self.authority.assign("run-blocked", LANE_A, "blocked", blocked_reason="needs review")
        self.assert_refused(self.ask("orla", "run-blocked"), "project-blocked")
        self.assert_refused(self.ask("orla", "run-draft", assign=False), "unapproved-run")
        self.authority.assign("run-ready", LANE_A, "waiting_machine")
        self.grant("orla", "run-ready")

    def test_a_lost_store_is_never_an_empty_one(self):
        self.grant("orla", "run-1")
        self.path.unlink()
        for call in (lambda: self.one.request(self.ask("orla", "run-2")), self.one.inspect):
            with self.assertRaises(QuotaError) as caught:
                call()
            self.assertEqual(caught.exception.code, "store-unusable")
        self.assertFalse(self.path.exists())
        self.assertEqual(self.provider.launch_calls, 1)

    def test_provisioning_never_resets_a_store(self):
        self.grant("orla", "run-1")
        before = self.fingerprint()
        with self.assertRaises(QuotaError):
            QuotaReservationStore.provision(self.path, policy())
        self.assertEqual(self.fingerprint(), before)


class StaleAuthority(QuotaCase):
    """RS1 challenge: a superseded session, generation or holder."""

    def test_claims_that_disagree_with_the_live_appointment(self):
        self.authority.appoint("orla", ("orchestrator", LANE_A, 3, None), session="s2", generation=2)
        for change, code in (({"generation": 1}, "stale-generation"), ({"generation": 3}, "stale-generation"),
                             ({"session_id": "s1"}, "stale-session"), ({"holder_epoch": 2}, "stale-holder-epoch"),
                             ({"role": "release-lead"}, "fabricated-role")):
            with self.subTest(**change):
                self.assert_refused(self.ask("orla", "run-1", claim=replace(self.claim("orla"), **change)), code)
        ghost = replace(self.claim("orla"), actor_id="ghost")
        self.assert_refused(self.ask("orla", "run-1", claim=ghost), "unknown-actor")

    def test_the_store_fences_a_controller_with_a_lagging_authority(self):
        lagging = self.controller(self.authority.copy())
        old_session = self.claim("orla")
        self.authority.appoint("orla", ("orchestrator", LANE_A, 1, "rita"), session="s2", generation=2)
        self.grant("orla", "run-1")
        delayed = self.ask("orla", "run-2", claim=old_session)
        lagging._authority.assignments = self.authority.assignments
        self.assert_refused(delayed, "stale-generation", by=lagging)

        old_holder = self.controller(self.authority.copy())
        delayed = self.ask("orla", "run-2")
        self.authority.appoint("olga", ("orchestrator", LANE_A, 2, "rita"))
        del self.authority.bindings["orla"]
        self.grant("olga", "run-3")
        self.assert_refused(delayed, "stale-holder-epoch", by=old_holder)

    def test_a_stale_holder_cannot_release_or_hand_over(self):
        held = self.grant("orla", "run-1")
        old = self.claim("orla")
        self.authority.appoint("orla", ("orchestrator", LANE_A, 1, "rita"), session="s2", generation=2)
        self.provider.set_state(held.provider_token, "terminated")
        before = self.fingerprint()
        for step in (lambda: self.one.confirm_released(old, held.reservation_id),
                     lambda: self.one.hand_over(old, held.reservation_id, "rita")):
            with self.assertRaises(QuotaRefused) as caught:
                step()
            self.assertEqual(caught.exception.code, "stale-generation")
        self.assertEqual(self.fingerprint(), before)

    def test_replaying_as_the_old_session_reveals_no_allocation(self):
        request = self.ask("orla", "run-1")
        self.one.request(request)
        self.authority.appoint("orla", ("orchestrator", LANE_A, 1, "rita"), session="s2", generation=2)
        self.assert_refused(request, "stale-generation")


class SupersededDelegation(QuotaCase):
    """RS1-3: one newer session retires everything read under the older one."""

    def setUp(self):
        super().setUp()
        self.elsewhere = {"rita": ("release-lead", ScopePath("acme", "studio", "r2")),
                          "ines": ("initiative-lead", ScopePath("acme", "lab")),
                          "orla": ("orchestrator", LANE_B)}
        active = policy(workspace=9, release=9, lanes={"A": 9, "B": 9})
        self.open(replace(active, ceilings={**active.ceilings, "release:studio/r2": 9, "workspace:lab": 9}))

    def advance(self, actor, *, session="s2", generation=2):
        """The actor's newer session completes a request in an unrelated role slot."""

        role, scope = self.elsewhere[actor]
        self.authority.appoint(actor, (role, scope, 1, None), session=session, generation=generation)
        self.grant(actor, f"run-{actor}-elsewhere", scope)

    def test_a_lagging_controller_cannot_use_a_retired_sponsor(self):
        for sponsor in ("rita", "ines"):        # orla's direct sponsor, then the one above it.
            with self.subTest(sponsor=sponsor):
                self.setUp()
                self.authority.assign("run-1", LANE_A)
                lagging = self.controller(self.authority.copy())
                self.advance(sponsor)
                self.assertNotIn(f"release-lead@{RELEASE.key}", self.store.snapshot().holders)
                view = self.assert_refused(self.ask("orla", "run-1"), "stale-generation", by=lagging)
                self.assertIn(sponsor, view.decision.detail)

    def test_a_second_session_at_one_generation_cannot_sponsor(self):
        self.authority.assign("run-1", LANE_A)
        lagging = self.controller(self.authority.copy())
        self.advance("rita", session="s9", generation=1)
        self.assert_refused(self.ask("orla", "run-1"), "stale-session", by=lagging)

    def test_a_sponsor_in_its_current_session_still_delegates(self):
        self.grant("rita", "run-1")
        self.authority.appoint("rita", ("release-lead", RELEASE, 1, "ines"), session="s2", generation=2)
        self.grant("rita", "run-2")
        self.grant("orla", "run-3")

    def test_a_retired_recipient_cannot_be_handed_a_machine(self):
        held = self.grant("rita", "run-1")
        lagging = self.controller(self.authority.copy())
        self.advance("orla")
        before = self.fingerprint()
        with self.assertRaises(QuotaRefused) as caught:
            lagging.hand_over(self.claim("rita"), held.reservation_id, "orla")
        self.assertEqual(caught.exception.code, "stale-generation")
        self.assertEqual(self.fingerprint(), before)


class MovedProject(QuotaCase):
    """RS1-1: an allocation serves only the scope it is charged to."""

    def move(self, run, scope, held):
        """Reassign ``run`` and check that no caller in the new scope can reach ``held``."""

        self.authority.assign(run, scope)
        usage = self.usage()
        for request in (self.ask("omar", run, scope), self.ask("ines", run, scope, op="op-new", attempt="a9")):
            view = self.assert_refused(request, "scope-moved", by=self.two)
            self.assertEqual(view.limiting_scope, held.scope.key)
            text = " ".join(render_preview(view).split())
            self.assertIn("existing allocation must be settled first", text)
            self.assertIn("Do not use or launch it for the new scope.", text)
            self.assertNotIn("Retry the request", text)
        self.assertEqual(self.store.snapshot().reservations[held.reservation_id], held)
        self.assertEqual(self.usage(), usage)

    def test_an_active_allocation_stays_with_its_original_lane(self):
        self.open(policy(lanes={"A": 2, "B": 1}))
        self.grant("omar", "run-b", LANE_B)
        held = self.grant("orla", "run-1")
        self.move("run-1", LANE_B, held)
        self.assertIn("A 1/2, B 1/1", self.usage())
        self.assertEqual(self.provider.launch_calls, 2)

        self.assertTrue(self.release(held, "orla").freed)       # Its own holder can still settle it.
        self.assert_refused(self.ask("omar", "run-1", LANE_B, attempt="a2"), "ceiling-reached",
                            outcome="waiting")

    def test_an_uncertain_allocation_is_not_launched_for_the_new_lane(self):
        self.open(policy(lanes={"A": 2, "B": 1}))
        self.grant("omar", "run-b", LANE_B)
        self.provider.inject("lost_before_launch")
        held = self.one.request(self.ask("orla", "run-1")).reservation
        self.assertEqual(held.state, "uncertain")
        self.move("run-1", LANE_B, held)
        self.assertIn("A 1/2, B 1/1", self.usage())
        self.assertEqual((self.provider.launch_calls, self.provider.purchases), (2, 1))

    def test_a_new_release_is_a_new_scope(self):
        active = policy()
        self.open(replace(active, ceilings={**active.ceilings, "release:studio/r2": 9}))
        held = self.grant("omar", "run-1", LANE_B)
        self.move("run-1", replace(LANE_B, release="r2"), held)


class FabricatedScope(QuotaCase):
    """RS1 challenge: a caller, or a record, naming a scope the run does not have."""

    def test_the_claimed_target_must_be_the_assigned_one(self):
        self.authority.assign("run-1", LANE_A)
        for scope in (WORKSPACE, RELEASE, LANE_B, ScopePath("acme", "studio", "r2", "A"),
                      ScopePath("other", "studio", "r1", "A")):
            with self.subTest(scope=scope):
                self.assert_refused(self.ask("ines", "run-1", scope, assign=False), "fabricated-scope")

    def test_a_lane_project_cannot_be_recorded_as_direct_lead_work(self):
        self.authority.assign("run-1", RELEASE, assigned_lane="A", direct_lead_allowed=True)
        self.assert_refused(self.ask("rita", "run-1", RELEASE), "fabricated-scope")

    def test_direct_work_needs_its_own_approval(self):
        self.authority.assign("run-1", RELEASE, direct_lead_allowed=False)
        self.assert_refused(self.ask("rita", "run-1", RELEASE), "direct-work-not-approved")

    def test_a_role_cannot_reach_a_sibling_or_parent_scope(self):
        self.assert_refused(self.ask("orla", "run-b", LANE_B), "outside-role-scope")
        self.assert_refused(self.ask("orla", "run-r", RELEASE), "outside-role-scope")

    def test_nothing_the_requester_varies_mints_a_second_slot(self):
        first = self.grant("orla", "run-1")
        original = self.ask("orla", "run-1")
        for label, other in (
                ("operation", replace(original, operation_id="op-2")),
                ("attempt", replace(original, attempt_id="a2")),
                ("purpose", replace(original, purpose="urgent and different")),
                ("requester", self.ask("rita", "run-1", op="op-3")),
                ("bigger", replace(original, operation_id="op-4", ask=replace(ASK, storage_gib=500)))):
            with self.subTest(label):
                decision = self.two.request(other)
                self.assertEqual(decision.outcome, "existing")
                self.assertEqual((decision.reservation.reservation_id, decision.reservation.ask),
                                 (first.reservation_id, ASK))
        self.assert_refused(replace(original, operation_id="op-5",
                                    demand=DemandKey("studio", "run-1", "second")), "unknown-slot")
        self.assertEqual((self.provider.launch_calls, self.provider.purchases), (1, 1))
        self.assertIn("A 1/2", self.usage())

    def test_an_operation_id_names_one_machine(self):
        original = self.ask("orla", "run-1")
        self.one.request(original)
        self.assert_refused(self.ask("orla", "run-2", op="op-run-1"), "operation-conflict")
        self.assert_refused(replace(original, ask=replace(ASK, storage_gib=60)), "operation-conflict")


class Budget(QuotaCase):
    """RS1 challenge: doubled, leaked or forgotten cost."""

    def committed(self):
        view = self.one.inspect()
        return view.machine_hours_committed, view.storage_gib_committed

    def test_replays_charge_once(self):
        request = self.ask("orla", "run-1")
        for controller in (self.one, self.two, self.one):
            controller.request(request)
        self.assertEqual(self.committed(), (8, 50))

    def test_the_full_lifetime_is_reserved_against_the_total(self):
        self.open(policy(cost=replace(COST, max_machine_hours=15)))
        self.grant("orla", "run-1")
        view = self.assert_refused(self.ask("orla", "run-2"), "machine-hours-exhausted", outcome="waiting")
        self.assertIsNone(view.limiting_scope)

    def test_release_settles_hours_and_keeps_the_disk_charged(self):
        self.open(policy(cost=replace(COST, max_machine_hours=20, max_storage_gib=90)))
        held = self.grant("orla", "run-1")
        self.clock.advance(3 * HOUR)
        self.release(held, disk=50)
        self.assertIn("A 0/2", self.usage())
        self.assertEqual(self.committed(), (3, 50))
        view = self.assert_refused(self.ask("orla", "run-2"), "storage-exhausted", outcome="waiting")
        self.assertEqual([(c.reservation_id, c.owner) for c in view.pending_cleanup],
                         [(held.reservation_id, "orla")])
        with self.assertRaises(QuotaRefused) as caught:
            self.one.confirm_storage_cleaned(self.claim("orla"), held.reservation_id)
        self.assertEqual(caught.exception.code, "disposition-unverified")

        self.provider.set_state(held.provider_token, "terminated", storage_gib=0)
        self.one.confirm_storage_cleaned(self.claim("orla"), held.reservation_id)
        self.assertEqual(self.committed(), (3, 0))
        self.grant("orla", "run-2")

    def test_a_pooled_machine_returns_its_slot_but_still_costs(self):
        held = self.grant("orla", "run-1")
        self.clock.advance(HOUR)
        self.provider.set_state(held.provider_token, "pooled")
        self.assertTrue(self.one.confirm_released(self.claim("orla"), held.reservation_id).freed)
        self.assertIn("A 0/2", self.usage())
        self.assertEqual(self.committed(), (8, 50))
        self.clock.advance(9 * HOUR)
        self.assertEqual(self.committed(), (10, 50))

    def test_an_overrun_is_charged_while_the_machine_is_held(self):
        self.grant("orla", "run-1")
        self.clock.advance(11 * HOUR)
        view = self.one.inspect()
        self.assertEqual(view.machine_hours_committed, 11)
        self.assertEqual(view.pending_cleanup[0].reason, "lease expired, machine still held")

    def test_a_rejected_launch_returns_the_slot_and_cost(self):
        self.provider.inject("fail_before_launch")
        request = self.ask("orla", "run-1")
        failed = self.one.request(request)
        self.assertEqual((failed.outcome, failed.reservation.state),
                         ("launch_failed", "cancelled_before_launch"))
        self.assertEqual(self.committed(), (0, 0))
        self.assertIn("A 0/2", self.usage())
        self.assert_refused(request, "attempt-finished")
        self.assertEqual(self.one.request(replace(request, attempt_id="a2")).outcome, "granted")
        self.assertEqual(self.provider.purchases, 1)


class LostReplies(QuotaCase):
    """RS1 challenge: the provider acted, or may have, and nobody heard."""

    def test_a_retry_recovers_the_original_machine_and_token(self):
        self.provider.inject("crash_after_launch_lost_reply")
        request = self.ask("orla", "run-1")
        lost = self.one.request(request).reservation
        self.assertEqual(lost.state, "uncertain")
        self.assertIn("A 1/2", self.usage())
        self.clock.advance(100 * HOUR)          # Time alone resolves nothing.
        self.assertIn("A 1/2", self.usage())

        found = self.two.request(request)
        self.assertEqual((found.outcome, found.reservation.state), ("existing", "active"))
        self.assertEqual((found.reservation.reservation_id, found.reservation.provider_token),
                         (lost.reservation_id, lost.provider_token))
        self.assertEqual((self.provider.launch_calls, self.provider.purchases), (1, 1))

    def test_a_request_lost_on_the_way_is_repeated_with_the_same_token(self):
        self.provider.inject("lost_before_launch")
        request = self.ask("orla", "run-1")
        self.assertEqual(self.one.request(request).reservation.state, "uncertain")
        self.assertEqual(self.two.request(request).reservation.state, "active")
        self.assertEqual((self.provider.launch_calls, self.provider.purchases), (2, 1))
        self.assertEqual(self.one.inspect().machine_hours_committed, 8)

    def test_a_later_rejection_does_not_prove_the_first_call_failed(self):
        self.provider.inject("lost_before_launch", "fail_before_launch")
        request = self.ask("orla", "run-1")
        self.one.request(request)
        self.assertEqual(self.one.request(request).reservation.state, "uncertain")
        self.assertIn("A 1/2", self.usage())

    def test_uncertain_work_is_never_released_without_a_readback(self):
        self.provider.inject("lost_before_launch")
        lost = self.one.request(self.ask("orla", "run-1")).reservation
        for step, code in ((self.one.confirm_released, "disposition-unverified"), (self.one.cancel, "wrong-state")):
            with self.assertRaises(QuotaRefused) as caught:
                step(self.claim("orla"), lost.reservation_id)
            self.assertEqual(caught.exception.code, code)
        self.assertIn("A 1/2", self.usage())

    def crash(self, request, when):
        """Kill the first controller's process just before or just after the provider acts."""

        class Killed(BaseException):
            pass

        real = self.provider.launch

        def dying(*args):
            if when == "after":
                real(*args)
            raise Killed

        self.provider.launch = dying
        with self.assertRaises(Killed):
            self.one.request(request)
        self.provider.launch = real

    def test_a_dead_controller_is_recovered_after_its_launch_window(self):
        for when, purchases in (("before", 1), ("after", 1)):
            with self.subTest(when=when):
                self.provider = FakeMachineProvider()
                self.open(policy())
                request = self.ask("orla", "run-1")
                self.crash(request, when)
                waiting = self.two.request(request)     # The first caller might still be alive.
                self.assertEqual(waiting.reservation.state, "booting")
                self.clock.advance(LAUNCH_WINDOW_SECONDS)
                self.assertEqual(self.two.request(request).reservation.state, "active")
                self.assertEqual((self.provider.launch_calls, self.provider.purchases), (1, purchases))

    def test_recovery_reads_under_a_paused_policy_but_buys_nothing(self):
        self.provider.inject("lost_before_launch")
        request = self.ask("orla", "run-1")
        self.one.request(request)
        self.store.activate_policy(policy(version=2, enabled=False))
        held = self.one.request(request)
        self.assertEqual((held.outcome, held.code, held.reservation.state),
                         ("existing", "policy-disabled", "uncertain"))
        self.assertEqual(self.provider.launch_calls, 1)

        self.provider.launch(held.reservation.provider_token, "medium", 50)     # The lost call lands late.
        self.assertEqual(self.one.request(request).reservation.state, "active")
        self.assertEqual(self.provider.purchases, 1)

    def test_a_launch_that_outlives_its_window_still_buys_one_machine(self):
        request, real = self.ask("orla", "run-1"), self.provider.launch

        def slow(*args):
            self.provider.launch = real
            self.clock.advance(LAUNCH_WINDOW_SECONDS)
            self.assertEqual(self.two.request(request).reservation.state, "active")
            return real(*args)

        self.provider.launch = slow
        first = self.one.request(request)
        self.assertEqual(first.reservation.state, "active")
        self.assertEqual((self.provider.launch_calls, self.provider.purchases), (2, 1))


class WithheldRecovery(QuotaCase):
    """RS1-2: a retry may record the original machine, but buys only what is still approved."""

    def lifetime_over(self):
        self.clock.advance(8 * HOUR)

    def pages_missing(self):
        self.provider.inventory_complete = False

    CASES = (("lifetime_over", "lifetime-over"), ("pages_missing", "inventory-incomplete"))

    def lose(self, fault):
        self.provider = FakeMachineProvider()
        self.open(policy())
        self.provider.inject(fault)
        request = self.ask("orla", "run-1")
        return request, self.one.request(request).reservation

    def test_the_original_machine_is_adopted(self):
        for change, _ in self.CASES:
            with self.subTest(change):
                request, lost = self.lose("crash_after_launch_lost_reply")
                getattr(self, change)()
                self.assertIsNone(self.two.inspect(request).limiting_reason)
                found = self.two.request(request)
                self.assertEqual((found.code, found.reservation.state), (None, "active"))
                self.assertEqual(found.reservation.provider_token, lost.provider_token)
                self.assertEqual((self.provider.launch_calls, self.provider.purchases), (1, 1))

    def test_nothing_new_is_bought(self):
        for change, code in self.CASES:
            with self.subTest(change):
                request, lost = self.lose("lost_before_launch")
                getattr(self, change)()
                before = self.fingerprint()
                view = self.two.inspect(request)
                held = self.two.request(request)
                self.assertEqual((held.outcome, held.code, held.reservation), ("existing", code, lost))
                self.assertEqual(view.decision, held)
                self.assertEqual(self.fingerprint(), before)
                self.assertEqual((self.provider.launch_calls, self.provider.purchases), (1, 0))
                self.assertIn("A 1/2", self.usage())
                self.assertEqual(self.one.inspect().machine_hours_committed, 8)
                text = render_preview(view)
                self.assertIn(f"[{code}]", text)
                self.assertNotIn("settle the launch", text)

    def test_a_reservation_that_never_launched_obeys_the_same_limits(self):
        for change, code in self.CASES:
            with self.subTest(change):
                self.provider = FakeMachineProvider()
                self.open(policy())
                request = self.ask("orla", "run-1")
                self.one._settle = lambda reservation, *_: reservation      # Died after reserving.
                self.one.request(request)
                getattr(self, change)()
                self.assertEqual(self.two.inspect(request).limiting_reason, code)
                held = self.two.request(request)
                self.assertEqual((held.code, held.reservation.state), (code, "reserved"))
                self.assertEqual(self.provider.launch_calls, 0)


class Lifecycle(QuotaCase):
    def test_only_a_verified_release_frees_the_slot_and_only_once(self):
        held = self.grant("orla", "run-1")
        claim, rid = self.claim("orla"), held.reservation_id
        with self.assertRaises(QuotaRefused):
            self.one.confirm_released(claim, rid)               # Still running.
        self.one.mark_draining(claim, rid)
        self.provider.set_state(held.provider_token, "stopped")
        self.assertEqual(self.one.mark_stopped_assigned(claim, rid).state, "stopped_assigned")
        with self.assertRaises(QuotaRefused):
            self.one.confirm_released(claim, rid)               # Stopped is not released.
        self.assertIn("A 1/2", self.usage())

        self.provider.set_state(held.provider_token, "terminated", storage_gib=0)
        results = self.race(*[lambda c=c: c.confirm_released(claim, rid) for c in (self.one, self.two)])
        self.assertEqual(sorted(r.freed for r in results), [False, True])
        before = self.fingerprint()
        self.assertFalse(self.one.confirm_released(claim, rid).freed)
        self.assertEqual(self.fingerprint(), before)
        self.assertIn("A 0/2", self.usage())
        self.assertEqual([entry[1] for entry in self.store.snapshot().reservations[rid].history],
                         ["reserved", "booting", "active", "draining", "stopped_assigned", "released"])

    def test_a_replacement_needs_a_new_attempt_and_fences_the_old(self):
        first = self.ask("orla", "run-1")
        old = self.one.request(first).reservation
        joined = replace(first, operation_id="op-retry", attempt_id="a7")
        self.one.request(joined)
        self.release(old, "orla")
        for late in (first, joined):                            # Redelivered after the release.
            self.assert_refused(late, "attempt-finished")
        second = replace(first, attempt_id="a2")
        new = self.one.request(second).reservation
        self.assertNotIn(new.provider_token, (None, old.provider_token))
        self.assert_refused(first, "attempt-finished")          # Never answered with the new machine.
        self.assertFalse(self.one.confirm_released(self.claim("orla"), old.reservation_id).freed)
        self.assertIn("A 1/2", self.usage())

    def test_every_open_state_holds_a_slot(self):
        held = self.grant("orla", "run-1")
        for name in COUNTED_STATES:
            with self.subTest(name):
                self.store.transact(lambda s: s.put(replace(held, state=name)))
                view = self.one.inspect(workspace="studio")
                self.assertIn("A 1/2", view.usage_summary)
                self.assertEqual(view.by_state[name], 1)

    def test_a_reservation_blocked_before_launch_can_be_withdrawn(self):
        request, real = self.ask("orla", "run-1"), self.one._settle

        def blocked_meanwhile(*args):
            self.authority.assign("run-1", LANE_A, "blocked", blocked_reason="ruling withdrawn")
            return real(*args)

        self.one._settle = blocked_meanwhile
        decision = self.one.request(request)
        self.assertEqual((decision.code, decision.reservation.state), ("project-blocked", "reserved"))
        self.assertEqual(self.provider.launch_calls, 0)
        self.assertIn("A 1/2", self.usage())
        self.one.cancel(self.claim("orla"), decision.reservation.reservation_id)
        view = self.one.inspect(workspace="studio")
        self.assertIn("A 0/2", view.usage_summary)
        self.assertEqual(view.machine_hours_committed, 0)

    def test_strangers_cannot_manage_an_allocation(self):
        held = self.grant("orla", "run-1")
        self.authority.appoint("wim", ("worker", LANE_A, 1, None))
        for actor, code in (("omar", "outside-role-scope"), ("wim", "not-authorised")):
            with self.subTest(actor), self.assertRaises(QuotaRefused) as caught:
                self.one.mark_draining(self.claim(actor), held.reservation_id)
            self.assertEqual(caught.exception.code, code)

    def test_cleanup_works_after_the_policy_expires(self):
        held = self.grant("orla", "run-1")
        self.clock.advance(2000 * HOUR)
        self.assertTrue(self.release(held, "orla").freed)
        self.assert_refused(self.ask("orla", "run-2"), "policy-expired")


class Contention(QuotaCase):
    def test_two_controllers_race_for_the_last_slot(self):
        for round_number in range(10):
            with self.subTest(round=round_number):
                self.provider = FakeMachineProvider()
                self.open(policy(lanes={"A": 1}))
                left, right = self.ask("orla", "run-1"), self.ask("rita", "run-2")
                results = self.race(lambda: self.one.request(left), lambda: self.two.request(right))
                self.assertEqual(sorted(d.outcome for d in results), ["granted", "waiting"])
                self.assertEqual((self.provider.launch_calls, self.provider.purchases), (1, 1))
                view = self.one.inspect()
                self.assertEqual((view.machine_hours_committed, view.storage_gib_committed), (8, 50))
                won = next(d.reservation for d in results if d.outcome == "granted")
                self.assertEqual(self.provider.describe(won.provider_token).host_id, won.host_id)

    def test_two_lanes_race_for_the_last_parent_slot(self):
        self.open(policy(release=1))
        results = self.race(lambda: self.one.request(self.ask("orla", "run-1", LANE_A)),
                            lambda: self.two.request(self.ask("omar", "run-2", LANE_B)))
        self.assertEqual(sorted(d.outcome for d in results), ["granted", "waiting"])
        self.assertEqual(self.provider.launch_calls, 1)

    def test_one_demand_from_many_callers_is_one_machine(self):
        self.authority.assign("run-1", LANE_A)
        calls = [lambda c=c, n=n: c.request(self.ask("orla", "run-1", op=f"op-{n}"))
                 for n in range(6) for c in (self.one, self.two)]
        results = self.race(*calls)
        self.assertEqual(sorted({d.outcome for d in results}), ["existing", "granted"])
        self.assertEqual(sum(d.outcome == "granted" for d in results), 1)
        self.assertEqual(len({d.reservation.provider_token for d in results}), 1)
        self.assertEqual((self.provider.launch_calls, self.provider.purchases), (1, 1))

    def test_lowering_a_ceiling_keeps_existing_work_and_stops_new_starts(self):
        held = [self.grant("orla", "run-1"), self.grant("orla", "run-2")]
        self.store.activate_policy(policy(version=2, lanes={"A": 1, "B": 2}))
        self.assertIn("A 2/1", self.usage())
        self.assertEqual(self.one.request(self.ask("orla", "run-1")).outcome, "existing")
        waiting = self.ask("orla", "run-3")
        self.release(held[0])
        self.assert_refused(waiting, "ceiling-reached", outcome="waiting", by=self.two)
        self.release(held[1])
        self.assertEqual(self.two.request(waiting).outcome, "granted")

    def test_an_older_policy_cannot_be_put_back(self):
        self.store.activate_policy(policy(version=3, lanes={"A": 1}))
        for stale in (policy(version=2), policy(version=3)):
            with self.assertRaises(QuotaError) as caught:
                self.store.activate_policy(stale)
            self.assertEqual(caught.exception.code, "stale-policy")


class Preview(QuotaCase):
    def test_preview_changes_nothing_whatever_the_answer(self):
        self.grant("rita", "run-1")
        self.provider.inject("lost_before_launch")
        self.one.request(self.ask("orla", "run-2", op="op-lost"))
        self.authority.assign("run-blocked", LANE_B, "blocked")
        before = self.fingerprint()
        for request, outcome in ((self.ask("omar", "run-b", LANE_B), "granted"),
                                 (self.ask("orla", "run-1"), "existing"),
                                 (self.ask("orla", "run-2", op="op-lost"), "existing"),
                                 (self.ask("orla", "run-3"), "waiting"),
                                 (self.ask("omar", "run-blocked", LANE_B), "refused"), (None, None)):
            with self.subTest(outcome=outcome):
                view = self.two.inspect(request)
                self.assertEqual(view.decision and view.decision.outcome, outcome)
                self.assertIn("Nothing was reserved, started or sent.", render_preview(view))
                self.assertEqual(self.fingerprint(), before)

    def test_a_refusal_tells_the_operator_what_to_do(self):
        first = self.grant("rita", "run-1", cleanup_owner="ines")
        self.one.hand_over(self.claim("rita"), first.reservation_id, "orla")
        self.one.mark_draining(self.claim("orla"), first.reservation_id)
        self.clock.advance(HOUR)
        self.grant("orla", "run-2")
        view = self.one.inspect(self.ask("orla", "run-3"))
        self.assertEqual((view.limiting_scope, view.limiting_reason, str(view.current_usage)),
                         ("lane:studio/A", "ceiling-reached", "A 2/2"))
        self.assertEqual({k: n for k, n in view.by_state.items() if n},
                         {"draining": 1, "active": 1, "pending_cleanup": 1})
        self.assertEqual(view.next_wake, START + 2 * HOUR)
        text = " ".join(render_preview(view).split())       # Wrapping is not the contract.
        for expected in ("WAITING FOR CAPACITY", "lane A: 2 of 2 machines are held [ceiling-reached]",
                         "Check pending cleanup with ines first.", "addressed REQUEST to Chairman",
                         "Chairman consults Release Lead", "run-3", "op-run-3/a1", "same operation ID",
                         "Nothing retries, upgrades or evicts automatically.",
                         "held by orla, requested by rita, cleanup by ines",
                         "draining, release not verified; ask ines", "16 of 400 machine-hours",
                         "100 of 4000 GiB"):
            self.assertIn(expected, text)

    def test_an_expired_lease_is_not_offered_for_use(self):
        held = self.grant("orla", "run-1", cleanup_owner="rita")
        self.clock.advance(2 * HOUR)
        self.grant("omar", "run-b", LANE_B)
        view = self.one.inspect(self.ask("orla", "run-1"))
        self.assertEqual(view.next_action, "Its lease ended at 2027-01-15 10:00Z. Do not start new work. "
                                           "Ask rita to settle it.")
        self.assertEqual([c.reservation_id for c in view.pending_cleanup], [held.reservation_id])
        text = render_preview(view)
        self.assertIn("active, lease EXPIRED 2027-01-15 10:00Z", text)
        self.assertIn("Next check  now: 1 lease expired; then 2027-01-15 12:00Z", text)
        self.assertNotIn("Use the existing machine", text)
        self.assertIn("A 1/2", view.usage_summary)

    def test_a_machine_the_provider_contradicts_is_flagged_and_stays_charged(self):
        for reported in ("terminated", "stopped", "missing"):
            with self.subTest(reported):
                self.provider = FakeMachineProvider()
                self.open(policy())
                held = self.grant("orla", "run-1", cleanup_owner="rita")
                if reported == "missing":
                    del self.provider._hosts[held.provider_token]
                else:
                    self.provider.set_state(held.provider_token, reported)
                before = self.fingerprint()
                view = self.one.inspect(self.ask("orla", "run-1"))
                self.assertEqual([(c.reservation_id, c.owner, c.reason) for c in view.pending_cleanup], [(
                    held.reservation_id, "rita", f"recorded active; provider reports {reported}. "
                                                 "Slot held until release is confirmed")])
                self.assertTrue(view.next_action.startswith(
                    "Do not start new work. Ask rita to confirm its release"), view.next_action)
                self.assertIn(f"provider reports {reported}", render_preview(view))
                self.assertIn(f"confirm the release with the provider: {held.reservation_id} (rita)",
                              self.one.inspect().next_action)
                self.assertIn("A 1/2", view.usage_summary)
                self.assertEqual(self.fingerprint(), before)

    def test_consistent_or_unreadable_records_are_not_contradicted(self):
        held = self.grant("orla", "run-1")
        self.assertEqual(self.one.inspect().pending_cleanup, ())
        del self.provider._hosts[held.provider_token]
        self.provider.inventory_complete = False        # Absence from a partial list proves nothing.
        self.assertEqual(self.one.inspect().pending_cleanup, ())

    def test_a_launch_in_progress_is_left_to_its_owner(self):
        held = self.grant("orla", "run-1")
        self.store.transact(lambda s: s.put(replace(held, state="booting", host_id=None, lease_expires_at=None,
                                                    launch_deadline=START + LAUNCH_WINDOW_SECONDS)))
        self.assertEqual(self.one.inspect(self.ask("orla", "run-1")).next_action,
                         "The launch is in progress. If it has not settled by 2027-01-15 08:05Z, retry.")

    def test_cleanup_elsewhere_is_not_offered_as_the_way_forward(self):
        self.open(policy(release=9, lanes={"A": 2, "B": 1}))
        draining = self.grant("orla", "run-1")
        self.one.mark_draining(self.claim("orla"), draining.reservation_id)
        self.grant("omar", "run-b1", LANE_B)
        view = self.one.inspect(self.ask("omar", "run-b2", LANE_B))
        self.assertEqual(len(view.pending_cleanup), 1)
        self.assertTrue(view.next_action.startswith("Wait for a verified release in lane B"), view.next_action)

    def test_machines_outside_the_quota_are_visible(self):
        self.provider.launch("someone-elses", "medium", 10)
        self.assertEqual(self.one.inspect().unmanaged_hosts, 1)

    def test_policy_and_reservations_survive_a_reopen_unchanged(self):
        held = self.grant("orla", "run-1", purpose="render the trailer")
        reopened = QuotaReservationStore(self.path).snapshot()
        self.assertEqual(reopened.reservations[held.reservation_id], held)
        self.assertEqual(reopened.policy.digest, policy().digest)


if __name__ == "__main__":
    unittest.main()
