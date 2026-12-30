"""MQ-8 focused proof: delegated use of one lane's allowance, strictly offline.

Real parts: the launch coordinator, the appointment store, ``claim_role`` and the
custody store (MQ-4); the MQ-3 SQLite Fleet writer under its protected
configuration; the MQ-2 resolver over a parsed permission ledger; the MQ-5
recovery coordinator, its host-mutation gate and the checkpoint store; the MQ-6
redacted publisher against an in-memory ``FixtureHub``.

Fixtures: one counting provider, a delivery transport, a board publisher, a
controlled clock and an in-memory Hub. Every number is a fixture and none is an
approved limit; ``production_enabled`` is false everywhere, so no writer here can
reach a live provider and no Hub here is a real one. Nothing in this file touches
AWS, EC2 or GitHub.

The operator view and the Chairman consultation (``otto/engine/quota_authority``)
are read from an :class:`~otto.core.machine_quotas.QuotaController`, the one
producer of the :class:`InspectionView` they render; the lane and release ceilings
there are the numbers the Fleet configuration carries.
"""

import hashlib
import sys
import tempfile
import threading
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto import permissions as perms
from otto.bootstrap.quota_launch import (
    HolderClaim,
    LaunchAppointmentAuthority,
    LaunchState,
    QuotaLaunchCoordinator,
    StartRequest,
    mint_appointment,
    wake_status,
)
from otto.core import machine_quotas as mq
from otto.core.machine_quotas import ControlledClock, CostBounds, DemandKey, MachineAsk, ProjectAssignment, ScopePath
from otto.engine import quota_authority as qa
from otto.hosts.fleet_quota_writer import (
    AuthorityQuery,
    FaultInjectingCountingProvider,
    FleetQuotaStore,
    FleetQuotaWriter,
    FleetRequest,
    ProtectedFleetConfig,
    WriterIdentity,
)
from otto.hosts.quota_recovery import (
    Disposition,
    HostMutationGuard,
    QuotaRecoveryCoordinator,
    RecoveryBook,
)
from otto.hosts.quota_register import (
    AudiencePolicy,
    FixtureHub,
    MachineAllocationsPublisher,
    RegisterDestination,
    build_summary,
    read_fleet,
)
from otto.hosts.worker_checkpoint import Assignment, CheckpointStore
from otto.hosts.worker_drain import DrainCoordinator, DrainStore
from otto.hosts.worker_limits import LimitRequest
from otto.hosts.worker_recovery import RecoveryLedger
from otto.hosts.worker_retirement import RetirementStore
from otto.runtime.launch import AppointmentStore, claim_role
from otto.worker_brief import render_brief

HOUR = 3600
START = 1_800_000_000.0
COMMIT = "a1b2c3d4" * 5
COST = CostBounds(host_class="medium", hourly_rate_usd=0.05, storage_gib_month_usd=0.08,
                  max_machine_hours=400, max_storage_gib=4000, max_lease_seconds=2 * HOUR,
                  max_total_lifetime_seconds=8 * HOUR)
ASK = MachineAsk(host_class="medium", lease_seconds=2 * HOUR, lifetime_seconds=8 * HOUR, storage_gib=50)
LANE_A = ScopePath("acme", "studio", "r1", "A")
LANE_B = ScopePath("acme", "studio", "r1", "B")
RELEASE_R1 = ScopePath("acme", "studio", "r1")
WRITER = WriterIdentity("fleet-quota-writer", 1)
REPO, ISSUE, AUDIENCE, BOT = "banodoco/otto-hub", 7, "org-members", "otto-register-bot"

#: The shipped ladder's role names. A workspace that names none of them is the whole
#: point of the alternate-vocabulary proof.
SHIPPED_ROLES = perms.DEFAULT_ROLES

#: An organisation that renames its whole ladder. ``RoleVocabulary`` may only rename
#: the shipped ranks, never re-rank them, so these five names sit at the five shipped
#: ranks and the ``ask_*`` decisions still address rank 2 and rank 3.
CUSTOM_VOCABULARY = perms.RoleVocabulary(
    roles=("artisan", "coordinator", "director", "steward", "principal"),
    ask_level={perms.ASK_LEAD: "director", perms.ASK_CHAIRMAN: "steward"})

#: The workspace's own ``(role, level) -> meaning`` map, keyed by level exactly as the
#: shipped one is. Every title is the workspace's own.
CUSTOM_ROLE_MAP = qa.RoleMap.of({
    ("steward", "portfolio"): qa.MappedRole("steward", "Guild Steward"),
    ("steward", "workspace"): qa.MappedRole("steward", "Studio Steward"),
    ("director", "release"): qa.MappedRole("director", "Release Director"),
    ("coordinator", "lane"): qa.MappedRole("coordinator", "Lane Coordinator"),
    ("artisan", "lane"): qa.MappedRole("artisan", "Artisan", provisions=False)})


def _rules(*roles):
    return perms.PACKAGED_PERMISSIONS_TOML + "".join(
        f'\n[[rules]]\nid = "{role}-allocate"\nactor = "{role}"\naction = "fleet.lifecycle"\n'
        'decision = "go"\nnotify = "daily_flag"\n' for role in roles)


ENROLLED = _rules("chairman", "lead", "orchestrator")
LEAD_ONLY = _rules("chairman", "lead")


def trusted(text=ENROLLED):
    return qa.TrustedLedger(perms.parse_source(text), commit=COMMIT, source="enrolled",
                            path=".otto/permissions.toml")


def custom_ledger_text():
    """The packaged policy rendered as this workspace's own ladder, plus its own explicit rules."""

    return perms.render_ledger(perms.packaged_permissions(vocabulary=CUSTOM_VOCABULARY)) + "".join(
        f'\n[[rules]]\nid = "{role}-allocate"\nactor = "{role}"\naction = "fleet.lifecycle"\n'
        'decision = "go"\nnotify = "daily_flag"\n' for role in ("steward", "director", "coordinator"))


def custom_trusted():
    return qa.TrustedLedger(perms.parse_source(custom_ledger_text(), vocabulary=CUSTOM_VOCABULARY),
                            commit=COMMIT, source="enrolled", path=".otto/permissions.toml")


def draft(*, policy_version=1, allowances=None, **ceilings):
    table = {"portfolio:acme": 40, "workspace:studio": 8, "release:studio/r1": 8, "release:studio/r2": 8,
             "lane:studio/A": 4, "lane:studio/B": 4, **ceilings}
    return ProtectedFleetConfig(policy_version=policy_version, expires_at=START + 1000 * HOUR, ceilings=table,
                                cost_bounds=COST, allowed_host_classes=("medium",),
                                role_allowances=dict(allowances or {}))


def verify(config):
    return ProtectedFleetConfig.verify(config.to_bytes(), hashlib.sha256(config.to_bytes()).hexdigest(),
                                       now=START)


def at(seconds=START):
    return datetime.fromtimestamp(seconds, timezone.utc)


def stamp(seconds=START):
    return at(seconds).isoformat()


def make_brief(name="p1", *, role_ref="roles/orchestrator", escalation="Ask the Lead.", padding=0):
    return render_brief(
        creator="rita", reply_to="issue-174", outcome=f"Deliver {name}", repository="banodoco/otto",
        base_sha="a" * 40, branch=f"work/{name}", commit_policy="one commit, no push",
        proof=["the focused tests pass"], role_ref=role_ref, role_revision="rev1",
        role_text="Work the lane.\n" + "Follow the plan exactly. " * (padding // 25), lane_ref="lanes/A",
        lane_revision="rev1", lane_text="Keep the lane green.", escalation=escalation,
        stop_rules="Stop at a failing check.", helper_policy="No helpers.")


def work_for(task, holder="orla"):
    return Assignment(attempt_id="w-" + task.rsplit("/", 1)[-1], run="run-1", task=task, workspace="studio",
                      repo="banodoco/otto", issue=1239, generation=1, holder=holder)


class Transport:
    """Delivers nowhere; idempotent on the delivery key, and can be told to fail or lose a reply."""

    def __init__(self):
        self.payloads, self.failures, self.lose_reply = [], 0, 0
        self.accepted, self.keys = {}, []

    def deliver(self, payload, *, delivery_key):
        self.keys.append(delivery_key)
        if self.failures:
            self.failures -= 1
            raise ConnectionError("injected: host unreachable")
        if delivery_key in self.accepted:
            return self.accepted[delivery_key]
        self.payloads.append(payload)
        self.accepted[delivery_key] = f"delivery-{len(self.payloads)}"
        if self.lose_reply:
            self.lose_reply -= 1
            raise ConnectionError("injected: accepted, reply lost")
        return self.accepted[delivery_key]

    def lookup_delivery(self, delivery_key):
        return self.accepted.get(delivery_key)


class Publisher:
    """A board that dedupes by intent, so a replayed intent is never a second comment."""

    def __init__(self):
        self.calls, self.posts = 0, {}

    def publish_receipt(self, intent_id, text):
        self.calls += 1
        self.posts.setdefault(intent_id, text)
        return f"comment-{list(self.posts).index(intent_id) + 1}"


class Work:
    """Who claimed which machine's work."""

    def __init__(self):
        self.claims = {}

    def claimed_work(self, allocation_id):
        return self.claims.get(allocation_id)


class Pilot(unittest.TestCase):
    """One state directory, one Fleet store, two isolated sessions and one guarded recovery boundary."""

    maxDiff = None

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state_dir, self.workspace_root = self.root / "state", str(self.root / "workspace")
        self.clock, self.provider = ControlledClock(START), FaultInjectingCountingProvider()
        self.transport, self.publisher = Transport(), Publisher()
        self.book, self.work = RecoveryBook(self.root / "book.db"), Work()
        self.checkpoints = CheckpointStore(self.root / "checkpoints")
        self.drains = DrainCoordinator(DrainStore(self.root / "drain.json"), clock=self.clock)
        self.retirements = RetirementStore(self.root / "retirement")
        self.recoveries = RecoveryLedger(self.root / "recoveries")
        self.open(draft())
        self.control = LaunchState(self.state_dir, "studio")

    # ----- the stores ----------------------------------------------------------------------

    def open(self, config):
        """Provision a fresh Fleet store under one verified fixture configuration."""

        self.config = verify(config)
        self.assertFalse(self.config.production_enabled, "the pilot never enables production")
        self.store = FleetQuotaStore.provision(
            self.root / f"fleet-{len(list(self.root.glob('fleet-*.db')))}.db", self.config, WRITER, START)

    def reconfigure(self, config):
        """The deliberate, protected policy change: a newer configuration on the same writer."""

        self.config = verify(config)
        self.store.activate(self.config, WRITER, START)

    def session(self, *, state_dir=None, ledger=None, role_map=None, pin=COMMIT, slots=True):
        """One isolated session over the shared stores: its own authority, writer, recovery and coordinator."""

        state = LaunchState(state_dir or self.state_dir, "studio")
        authority = LaunchAppointmentAuthority(
            state=state, portfolio="acme", trusted=ledger or trusted(), pinned_commit=pin, clock=self.clock,
            role_map=role_map, allowed_slots=self.config.allowed_slots if slots else None)
        guard = HostMutationGuard(self.provider, self.book, clock=self.clock)
        fleet = FleetQuotaWriter(config=self.config, store=FleetQuotaStore(self.store.path), provider=guard,
                                 authority=authority, writer=WRITER, clock=self.clock,
                                 checkpoint=self.provider.checkpoint)
        recovery = QuotaRecoveryCoordinator(
            writer=fleet, store=FleetQuotaStore(self.store.path), guard=guard, authority=authority,
            checkpoints=self.checkpoints, drains=self.drains, retirements=self.retirements,
            recoveries=self.recoveries, work=self.work, clock=self.clock)
        coordinator = QuotaLaunchCoordinator(
            state=state, authority=authority, fleet=fleet, store=FleetQuotaStore(self.store.path),
            transport=self.transport, publisher=self.publisher, clock=self.clock,
            workspace_root=self.workspace_root, recovery=recovery)
        return SimpleNamespace(state=state, authority=authority, fleet=fleet, coordinator=coordinator,
                               recovery=recovery, guard=guard)

    # ----- appointments and assignments -------------------------------------------------------

    def appoint(self, role, target, claimant, *, release=None, lane=None, issued_by=None, brief=None,
                control=None, state_dir=None):
        """Mint and really redeem one appointment; return the claim its holder presents."""

        control = control or self.control
        directory = state_dir or self.state_dir
        appointment = mint_appointment(control, workspace_root=self.workspace_root, role=role, target=target,
                                       at=START, release=release, lane=lane, claimant=claimant,
                                       brief_sha256=(brief or make_brief()).sha256)
        control.ledger.declare(appointment.appointment_id, issued_by=issued_by, cross_release=())
        payload = claim_role(appointment_id=appointment.appointment_id, claimant=claimant,
                             state_dir=directory, now=stamp())
        self.assertTrue(payload["ok"], payload)
        return HolderClaim.from_payload(payload)

    def assign(self, run, scope=LANE_A, state="runnable", reason=None, ledger=None, direct=False):
        (ledger or self.control.ledger).assign(ProjectAssignment(
            workspace="studio", project_run=run, project_slug=run, scope=scope, state=state,
            blocked_reason=reason, assigned_lane=scope.lane, direct_lead_allowed=direct))

    def request(self, run, scope=LANE_A, *, brief=None, **changes):
        settings = dict(demand=DemandKey("studio", run), scope=scope, operation_id=f"op-{run}", attempt_id="a1",
                        ask=ASK, brief=brief or make_brief(run), lane_claimant="orla")
        return StartRequest(**{**settings, **changes})

    def started(self, who, claim, run, scope=LANE_A, **changes):
        self.assign(run, scope, ledger=who.state.ledger)
        result = who.coordinator.start(claim, self.request(run, scope, **changes))
        self.assertEqual((result.status, result.code), ("started", None), result.detail)
        return result

    def checkpoint_work(self, allocation, run, holder="orla"):
        """Claim and checkpoint one machine's work, so a close of it has verified drain evidence."""

        assignment = work_for(f"MQ-8/{run}", holder=holder)
        self.work.claims[allocation.allocation_id] = assignment
        refs = [self.checkpoints.upload(assignment, 0, b"unpushed patch"),
                self.checkpoints.upload(assignment, 1, b"evidence", kind="evidence")]
        self.checkpoints.commit(assignment, refs, base_revision="abc123", next_step="finish MQ-8",
                                uploaded_at="2026-12-30T00:00:00Z")
        return assignment

    # ----- observation --------------------------------------------------------------------------

    def effects(self):
        """Every durable and external effect, so 'nothing happened' is one comparison."""

        def read(path):
            return path.read_bytes() if path.exists() else b""

        allocations = self.store.allocations()
        histories = {a.allocation_id: self.store.history(a.allocation_id) for a in allocations}
        return (read(self.state_dir / "appointments.json"), read(self.state_dir / "custody" / "hosts.json"),
                read(self.state_dir / "quota-launch" / "hosts.json"), allocations, histories,
                (self.provider.provision_calls, self.provider.purchases, self.provider.charges),
                len(self.transport.payloads), self.publisher.calls)

    def assertNothingHappened(self, before, result, status, code):
        self.assertEqual((result.status, result.code), (status, code), result.detail)
        self.assertEqual(self.effects(), before)

    def lane_appointments(self, role="orchestrator"):
        return [a for a in AppointmentStore(self.state_dir).all() if a.role == role]

    def held(self, key):
        return sum(1 for allocation in self.store.allocations() if key in allocation.charged_keys)

    # ----- the register -------------------------------------------------------------------------

    def destination(self, **changes):
        settings = dict(repository=REPO, issue=ISSUE, hub_owner="hub-owner", approved_audience=AUDIENCE,
                        authorized_writer=BOT, recovery_contact="fleet-operator", stale_after_seconds=900)
        return RegisterDestination(**{**settings, **changes})

    def audience(self, **changes):
        aliases = {"rita": "Lead", "orla": "Orchestrator", **changes.pop("role_aliases", {})}
        return AudiencePolicy(role_aliases=aliases, **changes)

    def register(self, *, audience=None, destination=None, hub=None):
        destination = destination or self.destination()
        audience = audience or self.audience()
        audience.verify(destination, observed_visibility=AUDIENCE, verified_by="hub-owner")
        hub = hub or FixtureHub(writer=BOT, repository=REPO, issue=ISSUE, visibility=AUDIENCE)
        return MachineAllocationsPublisher(
            store=FleetQuotaStore(self.store.path), ceilings=self.config.ceilings, destination=destination,
            audience=audience, hub=hub, clock=self.clock), hub

    def boardless(self, hub):
        return MachineAllocationsPublisher(store=FleetQuotaStore(self.store.path), ceilings=self.config.ceilings,
                                           destination=None, hub=hub, clock=self.clock)

    def comment_for(self, hub, allocation_id, audience=None):
        audience = audience or self.audience()
        marker = f"message_id: alloc-reg-{audience.opaque('allocation', allocation_id)}"
        found = [c for c in hub.comments_of(REPO, ISSUE) if c.author == BOT and marker in c.body.splitlines()]
        self.assertEqual(len(found), 1, f"{len(found)} comments for {allocation_id}")
        return found[0]

    @staticmethod
    def hub_body(hub):
        return hub.read_issue(REPO, ISSUE).body

    def summary(self, audience=None, *, destination=None):
        return build_summary(read_fleet(FleetQuotaStore(self.store.path), self.config.ceilings, self.clock()),
                             destination=destination or self.destination(),
                             audience=audience or self.audience(), last_sync_at=START)

    def assertNoShippedRoleNames(self, names, *, where):
        """No shipped role *name* is used as a role or a title in ``names``."""

        for label, value in names:
            self.assertNotIn(value, SHIPPED_ROLES, f"{where}: {label} is the shipped role {value!r}")

    def workspace_role_names(self, ledger, role_map, config, appointments=()):
        names = [(f"vocabulary {role}", role) for role in ledger.vocabulary.roles]
        for (role, level), mapped in role_map.entries.items():
            names += [(f"role map key {role}@{level}", role),
                      (f"role map title {role}@{level}", mapped.title),
                      (f"role map ledger role {role}@{level}", mapped.ledger_role)]
        names += [(f"policy allowance {key}", key.split("@", 1)[0]) for key in config.role_allowances]
        names += [(f"ledger rule actor {rule.id}", rule.actor) for rule in ledger.rules if rule.actor != perms.ANY]
        names += [(f"appointment role {a.appointment_id}", a.role) for a in appointments]
        return names


# --------------------------------------------------------------------------- #
# 1. The orchestrator reuses the Lead's verified allocation
# --------------------------------------------------------------------------- #

class OrchestratorReusesTheLeadsAllocation(Pilot):
    def setUp(self):
        super().setUp()
        self.lead, self.ops = self.session(), self.session()
        self.ines = self.appoint("lead", "studio", "ines")
        self.rita = self.appoint("lead", "r1", "rita", release="r1", issued_by="ines")

    def test_one_allocation_bought_once_and_handed_to_the_lane_holder(self):
        first = self.started(self.lead, self.rita, "p1")
        allocation = first.allocation
        self.assertEqual((first.outcome, allocation.state), ("granted", "active"))
        self.assertEqual((self.provider.provision_calls, self.provider.purchases, self.provider.charges), (1, 1, 1))
        self.assertEqual(first.holder["actor"], "rita")            # the Lead holds until the lane is claimed
        self.assertEqual(len(self.lane_appointments()), 1)

        # The Lead's own retry is the same machine, never a second one.
        retry = self.lead.coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((retry.status, retry.allocation.allocation_id, retry.allocation.provider_token),
                         ("reused", allocation.allocation_id, allocation.provider_token))

        # The orchestrator redeems the lane appointment and asks again, from an isolated session.
        claimed = self.ops.coordinator.claim(first.appointment_id, "orla")
        self.assertTrue(claimed.redeemed, claimed.detail)
        self.assertEqual((claimed.claim.epoch, claimed.allocations), (1, (allocation.allocation_id,)))
        orla = claimed.claim
        reused = self.ops.coordinator.start(orla, self.request("p1", operation_id="op-orla"))
        self.assertEqual((reused.status, reused.outcome), ("reused", "existing"))
        self.assertEqual((reused.allocation.allocation_id, reused.allocation.provider_token),
                         (allocation.allocation_id, allocation.provider_token))
        # The reservation stays the Lead's; only custody moved, and the machine is the same one.
        self.assertEqual((reused.allocation.requester, reused.holder["actor"]), ("rita", "orla"))

        # The Lead's delayed retry after the handover neither buys nor takes the machine back.
        again = self.lead.coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((again.allocation.allocation_id, again.holder["actor"]),
                         (allocation.allocation_id, "orla"))
        self.assertEqual((self.provider.provision_calls, self.provider.purchases, self.provider.charges), (1, 1, 1))
        self.assertEqual((len(self.store.allocations()), len(self.transport.payloads)), (1, 1))
        self.assertEqual(len(self.lane_appointments()), 1)
        self.assertEqual(self.held("lane:studio/A"), 1)

    def test_a_lost_board_reply_is_recovered_without_a_second_machine(self):
        self.publisher.calls = 0
        first = self.started(self.lead, self.rita, "p1")
        claimed = self.ops.coordinator.claim(first.appointment_id, "orla")
        landed = (self.provider.provision_calls, self.provider.purchases, len(self.transport.payloads))
        self.assertEqual((claimed.redeemed, landed), (True, (1, 1, 1)))
        # A second session re-reads the one allocation and republishes nothing new.
        again = self.session().coordinator.start(claimed.claim, self.request("p1", operation_id="op-orla"))
        self.assertEqual((again.status, again.allocation.allocation_id),
                         ("reused", first.allocation.allocation_id))
        self.assertEqual((self.provider.provision_calls, self.provider.purchases, len(self.transport.payloads)),
                         landed)

    def test_the_register_moves_the_one_comment_from_Lead_to_Orchestrator(self):
        publisher, hub = self.register()
        first = self.started(self.lead, self.rita, "p1")
        self.assertTrue(publisher.sync().ok)
        started = self.comment_for(hub, first.allocation.allocation_id)
        self.assertIn("| Current holder | Lead |", started.body)

        claimed = self.ops.coordinator.claim(first.appointment_id, "orla")
        self.assertEqual(claimed.handovers, {first.allocation.allocation_id: "recorded"})
        self.assertTrue(publisher.sync().ok)
        handed = self.comment_for(hub, first.allocation.allocation_id)
        self.assertEqual(handed.comment_id, started.comment_id)          # the same comment, edited
        self.assertIn("| Current holder | Orchestrator |", handed.body)
        self.assertNotIn("| Current holder | Lead |", handed.body)
        self.assertEqual((self.provider.provision_calls, self.provider.purchases), (1, 1))
        self.assertEqual(len(hub.comments_of(REPO, ISSUE)), 1)


# --------------------------------------------------------------------------- #
# 2. No allocation left: only an approved Lead start may create the first one
# --------------------------------------------------------------------------- #

class AnApprovedLeadStartComesFirst(Pilot):
    """MQ-7 may have left no live allocation. Nobody below the Lead in the ladder can invent one."""

    def setUp(self):
        super().setUp()
        self.lead = self.session()
        self.limited = self.session(ledger=trusted(LEAD_ONLY))
        self.holder_session = self.session()
        self.ines = self.appoint("lead", "studio", "ines")
        self.rita = self.appoint("lead", "r1", "rita", release="r1", issued_by="ines")
        appointed = self.lead.coordinator.appoint_lane(self.rita, LANE_A, claimant="orla")
        self.assertIsNotNone(appointed.appointment, appointed.detail)
        self.lane_appointment = appointed.appointment
        self.orla = self.limited.coordinator.claim(self.lane_appointment.appointment_id, "orla").claim
        self.wanda = self.appoint("worker", "A", "wanda", release="r1", lane="A", issued_by="rita")

    def test_nothing_is_bought_until_an_approved_lead_starts_the_project(self):
        self.assign("p1", ledger=self.control.ledger)
        before = self.effects()
        for label, who, claim, code in (
                ("the lane holder, whose role the ledger never named", self.limited, self.orla,
                 "wildcard-only-refused"),
                ("a worker", self.limited, self.wanda, "not-eligible"),
                ("somebody else's appointment", self.lead,
                 HolderClaim("eve", self.lane_appointment.appointment_id, 1), "actor-mismatch"),
                ("no appointment at all", self.lead, None, "missing-authority")):
            with self.subTest(label):
                self.assertNothingHappened(before, who.coordinator.start(claim, self.request("p1")),
                                           "refused", code)
        self.assertEqual(self.store.allocations(), ())
        self.assertEqual((self.provider.provision_calls, self.provider.purchases), (0, 0))

        # The approved Lead start creates the one allocation. Only then may the lane reuse it.
        first = self.started(self.lead, self.rita, "p1")
        self.assertEqual((self.provider.provision_calls, self.provider.purchases, self.provider.charges), (1, 1, 1))
        reused = self.holder_session.coordinator.start(self.orla, self.request("p1", operation_id="op-orla"))
        self.assertEqual((reused.status, reused.allocation.allocation_id, reused.holder["actor"]),
                         ("reused", first.allocation.allocation_id, "orla"))
        self.assertEqual((self.provider.provision_calls, len(self.store.allocations())), (1, 1))

    def test_a_wildcard_or_stale_caller_is_refused_before_anything_is_read_or_written(self):
        packaged = self.session(ledger=qa.TrustedLedger(perms.packaged_permissions(), None, "packaged"))
        self.assign("p2", ledger=self.control.ledger)
        before = self.effects()
        self.assertNothingHappened(before, packaged.coordinator.start(self.rita, self.request("p2")),
                                   "refused", "wildcard-only-refused")
        stale = self.session(pin="b" * 40)
        self.assertNothingHappened(before, stale.coordinator.start(self.rita, self.request("p2")),
                                   "refused", "stale-policy")
        self.assertEqual(self.store.allocations(), ())

    def test_a_run_the_workspace_never_approved_cannot_borrow_the_lane(self):
        """``ghost`` has no assignment at all; ``p1`` is assigned to lane A and may not be charged elsewhere."""

        self.assign("p1")
        before = self.effects()
        self.assertNothingHappened(before, self.holder_session.coordinator.start(
            self.orla, self.request("ghost")), "refused", "unapproved-run")
        self.assertNothingHappened(before, self.holder_session.coordinator.start(self.orla, self.request(
            "p1", scope=LANE_B)), "refused", "fabricated-scope")
        self.assertNothingHappened(before, self.holder_session.coordinator.start(self.orla, self.request(
            "p1", scope=RELEASE_R1)), "refused", "fabricated-scope")
        self.assertEqual(self.store.allocations(), ())


# --------------------------------------------------------------------------- #
# 3. The cap: the lane's own allowance is the limit, and the operator is told why
# --------------------------------------------------------------------------- #

def quota_policy(version=1, *, lane_a=2, hours=400, **ceilings):
    """The operator-view stack's policy: the lane ceiling the Fleet configuration carries."""

    table = {"portfolio:acme": 40, "workspace:studio": 8, "release:studio/r1": 8,
             "lane:studio/A": lane_a, "lane:studio/B": 4, **ceilings}
    return mq.QuotaPolicy(
        version=version, enabled=True, expires_at=START + 1000 * HOUR, ceilings=table,
        cost=replace(COST, max_machine_hours=hours),
        roles=(mq.RoleRule("chairman", "portfolio", 40), mq.RoleRule("lead", "workspace", 24),
               mq.RoleRule("lead", "release", 16), mq.RoleRule("orchestrator", "lane", 12),
               mq.RoleRule("worker", "lane", 0)),
        approver="Chairman", consult="Release Lead")


class ViewAuthority:
    """The appointments and assignments the operator view resolves against, in memory."""

    def __init__(self):
        self.assignments, self.bindings = {}, {}

    def assignment(self, demand):
        return self.assignments.get((demand.workspace, demand.project_run))

    def binding(self, actor_id):
        return self.bindings.get(actor_id)

    def assign(self, run, scope):
        self.assignments[(scope.workspace, run)] = ProjectAssignment(
            workspace=scope.workspace, project_run=run, project_slug=run, scope=scope, state="runnable",
            assigned_lane=scope.lane, direct_lead_allowed=scope.lane is None)

    def appoint(self, actor, *grants):
        self.bindings[actor] = mq.ActorRoleBinding(
            actor, tuple(mq.RoleGrant(role, scope, 1, sponsor) for role, scope, sponsor in grants), "s1", 1)


class OperatorView:
    """The read-only operator view and the Chairman rehearsal, over the MQ-1 controller.

    ``InspectionView`` has one producer, ``QuotaController.inspect``; the lane and
    release ceilings set here are the numbers the Fleet configuration carries, so the
    text an operator reads is the text this pilot's limits would produce.
    """

    def operators(self, *, lane_a=2):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.view_provider = mq.FakeMachineProvider()
        self.view_authority = ViewAuthority()
        self.view_authority.appoint("cleo", ("chairman", ScopePath("acme", None), None))
        self.view_authority.appoint("ines", ("lead", ScopePath("acme", "studio"), "cleo"))
        self.view_authority.appoint("rita", ("lead", RELEASE_R1, "ines"))
        self.view_authority.appoint("orla", ("orchestrator", LANE_A, "rita"))
        self.view_authority.appoint("wanda", ("worker", LANE_A, "rita"))
        self.view_path = Path(directory.name) / "quota.json"
        self.view_store = mq.QuotaReservationStore.provision(self.view_path, quota_policy(lane_a=lane_a))
        self.controller = mq.QuotaController(mq.QuotaReservationStore(self.view_path), self.view_provider,
                                            self.view_authority, self.clock)

    def view_request(self, actor, run, scope=LANE_A, **changes):
        self.view_authority.assign(run, scope)
        binding = self.view_authority.bindings[actor]
        grant = next(g for g in binding.roles if g.scope.key in scope.keys().values())
        claim = mq.ActorClaim(actor, grant.role, binding.session_id, binding.generation, grant.holder_epoch)
        return mq.QuotaRequest(demand=DemandKey(scope.workspace, run), scope=scope, claim=claim,
                               operation_id=f"op-{run}", attempt_id="a1", ask=ASK, **changes)

    def view_resolver(self, ledger=None):
        return qa.QuotaAuthorityResolver(self.view_authority, ledger or trusted(), qa.RoleMap.for_vocabulary(),
                                         pinned_commit=COMMIT, clock=at)

    def view_digest(self):
        return hashlib.sha256(self.view_path.read_bytes()).hexdigest()


class RefusalAtTheCap(Pilot, OperatorView):
    def setUp(self):
        super().setUp()
        self.open(draft(**{"lane:studio/A": 2}))
        self.lead, self.ops = self.session(), self.session()
        self.ines = self.appoint("lead", "studio", "ines")
        self.rita = self.appoint("lead", "r1", "rita", release="r1", issued_by="ines")
        self.operators(lane_a=2)

    def orla(self, result):
        claimed = self.ops.coordinator.claim(result.appointment_id, "orla")
        self.assertTrue(claimed.redeemed, claimed.detail)
        return claimed.claim

    def test_the_third_machine_in_the_lane_is_refused_and_changes_nothing(self):
        first = self.started(self.lead, self.rita, "p1")
        orla = self.orla(first)
        second = self.started(self.ops, orla, "p2")
        self.assertNotEqual(first.allocation.allocation_id, second.allocation.allocation_id)
        self.assertEqual((self.provider.purchases, self.provider.charges, self.held("lane:studio/A")), (2, 2, 2))

        self.assign("p3")
        before = self.effects()
        refused = self.ops.coordinator.start(orla, self.request("p3"))
        self.assertNothingHappened(before, refused, "waiting", "ceiling-reached")
        self.assertEqual((self.provider.purchases, self.provider.charges), (2, 2))
        self.assertEqual((self.held("lane:studio/A"), self.held("release:studio/r1")), (2, 2))
        self.assertIn("2 of 2 machines are held", refused.detail)

    def test_the_operator_view_says_no_room_and_the_request_is_not_queued(self):
        self.view_authority.appoint("rhea", ("lead", ScopePath("acme", "studio", "r2"), "ines"))
        for run, when in (("run-1", 0), ("run-2", 3 * HOUR)):
            self.clock.advance(when)
            decision = self.controller.request(self.view_request("orla", run))
            self.assertEqual((decision.outcome, decision.code), ("granted", None), decision.detail)
        self.assertEqual((self.view_provider.purchases, self.view_provider.launch_calls), (2, 2))
        self.assertEqual([level.used for level in self.controller.inspect(
            self.view_request("orla", "run-1")).levels if level.scope.startswith("lane:")], [2, 0])

        request = self.view_request("orla", "run-3")
        decision = qa.inspect_for_operator(self.controller, self.view_resolver(), request)
        self.assertEqual((decision.outcome, decision.heading), ("no-room", "NO ROOM: this request is not queued"))
        self.assertEqual(decision.code, "ceiling-reached")
        self.assertIn("Nothing was reserved, started or sent. This request is not queued.", decision.text)
        self.assertIn("Limit hit   A 2/2", decision.text)
        self.assertIn("Nothing retries, upgrades or evicts automatically.", decision.text)
        self.assertIn("Wait for a verified release in lane A", decision.text)
        self.assertTrue(decision.steps and all(step.startswith(f"{number}. ")
                                              for number, step in enumerate(decision.steps, start=1)),
                        decision.steps)

        # Nothing was queued: the operator's read changed no reservation, no machine and no record.
        self.assertEqual(self.controller.request(request).code, "ceiling-reached")
        self.assertEqual(self.controller.inspect(request).current_usage.used, 2)
        self.assertEqual((self.view_provider.purchases, self.view_provider.launch_calls), (2, 2))

    def test_the_operator_view_reads_the_same_lane_ceiling_the_pilot_runs_under(self):
        self.assertEqual(self.config.ceilings["lane:studio/A"], 2)
        usage = self.controller.inspect(self.view_request("orla", "run-1")).levels
        lane = next(level for level in usage if level.scope == "lane:studio/A")
        self.assertEqual((lane.limit, lane.used, str(lane)), (2, 0, "A 0/2"))
        self.assertEqual((self.provider.provision_calls, self.view_provider.launch_calls), (0, 0))


# --------------------------------------------------------------------------- #
# 4. A verified release, and exactly one replacement for the freed slot
# --------------------------------------------------------------------------- #

class VerifiedReleaseAndOneReplacement(Pilot):
    def setUp(self):
        super().setUp()
        self.open(draft(**{"lane:studio/A": 1}))
        self.lead, self.ops = self.session(), self.session()
        self.ines = self.appoint("lead", "studio", "ines")
        self.rita = self.appoint("lead", "r1", "rita", release="r1", issued_by="ines")

    def orla(self, result):
        claimed = self.ops.coordinator.claim(result.appointment_id, "orla")
        self.assertTrue(claimed.redeemed, claimed.detail)
        return claimed.claim

    def race(self, *calls):
        barrier, results = threading.Barrier(len(calls)), [None] * len(calls)

        def run(index, call):
            barrier.wait()
            try:
                results[index] = call()
            except BaseException as error:            # noqa: BLE001 - reported, never swallowed
                results[index] = error

        threads = [threading.Thread(target=run, args=item) for item in enumerate(calls)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return results

    def test_only_a_verified_release_admits_exactly_one_of_two_racing_replacements(self):
        first = self.started(self.lead, self.rita, "p1")
        allocation = first.allocation
        self.checkpoint_work(allocation, "p1")
        orla = self.orla(first)
        self.assertEqual(self.held("lane:studio/A"), 1)

        # A stop holds the slot: nothing is freed and no replacement fits.
        stopped = self.ops.coordinator.close_project(orla, DemandKey("studio", "p1"),
                                                     disposition=Disposition.STOP)
        self.assertEqual((stopped.status, stopped.code, stopped.allocation.state),
                         ("pending", "stopped", "stopped_assigned"), stopped.detail)
        self.assign("p2")
        self.assertEqual(self.ops.coordinator.start(orla, self.request("p2")).code, "ceiling-reached")
        self.assertEqual((self.provider.purchases, self.provider.stop_calls, self.provider.release_calls), (1, 1, 0))
        self.assertTrue(self.ops.recovery.confirm_verified_release(allocation.allocation_id).freed is False)

        # The verified release frees the one slot, through the recovery coordinator, exactly once.
        self.clock.advance(60)
        settled = self.store.allocation(allocation.allocation_id)
        self.assertFalse(self.ops.recovery.confirm_verified_release(settled.allocation_id).freed)
        self.assertEqual(self.held("lane:studio/A"), 1)
        self.assertFalse(self.provider.release_calls)
        closed = self.ops.coordinator.close_project(orla, DemandKey("studio", "p1"))
        self.assertEqual((closed.status, closed.allocation.state, closed.allocation.disposition),
                         ("closed", "released", "terminated"), closed.detail)
        self.assertEqual((self.held("lane:studio/A"), self.provider.release_calls), (0, 1))
        self.assertEqual([e.event for e in self.store.history(allocation.allocation_id)].count("release"), 1)

        # Two replacements race for the one freed slot, against the one lane allowance.
        self.assign("p2")
        self.assign("p3")
        results = self.race(lambda: self.ops.coordinator.start(orla, self.request("p2", operation_id="op-p2")),
                            lambda: self.ops.coordinator.start(orla, self.request("p3", operation_id="op-p3")))
        for result in results:
            self.assertNotIsInstance(result, BaseException, results)
        self.assertEqual(sorted(result.status for result in results), ["started", "waiting"], results)
        refused = next(result for result in results if result.status == "waiting")
        self.assertEqual(refused.code, "ceiling-reached")
        self.assertEqual((self.provider.purchases, self.provider.charges), (2, 2))
        self.assertEqual((len(self.store.allocations()), self.held("lane:studio/A")), (2, 1))

    def test_the_register_shows_one_distinct_total_and_links_the_replacement_to_its_predecessor(self):
        publisher, hub = self.register()
        first = self.started(self.lead, self.rita, "p1")
        predecessor = first.allocation
        self.checkpoint_work(predecessor, "p1")
        orla = self.orla(first)
        self.assertTrue(publisher.sync().ok)
        retired = self.comment_for(hub, predecessor.allocation_id)
        self.assertIn("**1 machine(s)** hold a slot", self.hub_body(hub))

        closed = self.ops.coordinator.close_project(orla, DemandKey("studio", "p1"))
        self.assertEqual((closed.status, closed.allocation.state), ("closed", "released"), closed.detail)
        self.assertTrue(publisher.sync().ok)
        final = self.comment_for(hub, predecessor.allocation_id)
        self.assertIn("| Status | released (terminated) |", final.body)

        # The one replacement of the same run gets its own comment, linked to its predecessor's.
        self.assign("p1")
        replacement = self.ops.coordinator.start(
            orla, self.request("p1", operation_id="op-p1-again", attempt_id="a2", generation=2))
        self.assertEqual(replacement.status, "started", replacement.detail)
        self.assertNotEqual(replacement.allocation.allocation_id, predecessor.allocation_id)
        self.assertTrue(publisher.sync().ok)
        fresh = self.comment_for(hub, replacement.allocation.allocation_id)
        self.assertNotEqual(fresh.comment_id, retired.comment_id)
        self.assertIn(f"| Replaces | [alloc-reg-{self.audience().opaque('allocation', predecessor.allocation_id)}]"
                      f"({retired.url}) |", fresh.body)
        self.assertEqual(self.comment_for(hub, predecessor.allocation_id), final,
                         "the final comment of the predecessor stands untouched")

        # Summary totals: one distinct fleet total printed once, never the sum of overlapping rows.
        # One live machine is charged to the lane, the release, the workspace and the portfolio: four
        # rows, one machine, and the comment says one.
        summary = self.summary()
        self.assertEqual(summary.distinct_total, 1)
        self.assertEqual(sum(row.held for row in summary.rows), 4)
        self.assertEqual(self.hub_body(hub).count("machine(s)** hold a slot"), 1)
        self.assertIn(f"**{summary.distinct_total} machine(s)** hold a slot", self.hub_body(hub))
        self.assertEqual((self.provider.purchases, self.provider.charges), (2, 2))


# --------------------------------------------------------------------------- #
# 5. Manual referral: explain, ask once, decide deliberately, retry explicitly
# --------------------------------------------------------------------------- #

class ManualReferralWithinAuthority(Pilot, OperatorView):
    """A board message is evidence of a decision. It is never a grant."""

    def setUp(self):
        super().setUp()
        self.operators(lane_a=2)
        self.open(draft(**{"lane:studio/A": 2}))
        self.lead = self.session()
        self.ines = self.appoint("lead", "studio", "ines")
        self.rita = self.appoint("lead", "r1", "rita", release="r1", issued_by="ines")

    def fill_the_operator_lane(self):
        for run, when in (("run-1", 0), ("run-2", 3 * HOUR)):
            self.clock.advance(when)
            decision = self.controller.request(self.view_request("orla", run))
            self.assertEqual((decision.outcome, decision.code), ("granted", None), decision.detail)
        return self.view_request("orla", "run-3")

    def rehearse(self, view, **changes):
        return qa.rehearse_chairman_consultation(**{
            "view": view, "chairman": "cleo", "chairman_role": "chairman", "consulted": "rita",
            "consulted_title": "Release Lead",
            "lead_reply": "Lane A is the release's critical path; two machines are idle in lane B.",
            "lead_role": "lead",
            "ruling": "assign-spare-capacity", "rationale": "Lane A is blocking r1 and the release has room.",
            **changes})

    def test_the_four_steps_and_the_board_message_alone_grant_nothing(self):
        request = self.fill_the_operator_lane()
        view = self.controller.inspect(request)
        before = (self.view_digest(), self.view_provider.purchases)
        rehearsal = self.rehearse(view)
        self.assertEqual(rehearsal.steps, ("1. Explain the refusal", "2. Ask once", "3. Choose deliberately",
                                           "4. Retry explicitly"))
        self.assertEqual(rehearsal.explanation.outcome, "no-room")
        self.assertIn("NO ROOM: this request is not queued", rehearsal.explanation.text)
        self.assertEqual(rehearsal.explanation.limiting_usage, "A 2/2")

        ask = rehearsal.escalation
        self.assertEqual((ask.message.message_type, ask.message.from_role, ask.message.to_role),
                         ("REQUEST", "orchestrator", "chairman"))
        self.assertIn("This request grants nothing", ask.message.body)
        record = rehearsal.consultation
        self.assertEqual((record.consult_message.message_type, record.consult_message.to_role),
                         ("REQUEST", "lead"))
        self.assertEqual((record.reply_message.message_type, record.ruling_message.message_type),
                         ("STATUS", "DECISION"))
        self.assertEqual(record.ruling_message.to_role, "orchestrator")
        self.assertEqual((record.ruling, record.scope), ("assign-spare-capacity", "lane:studio/A"))
        self.assertEqual(record.grants, (), "a recorded ruling is not a grant")

        # Writing the whole exchange down changes nothing: the retry is refused for the same reason.
        self.assertEqual((self.view_digest(), self.view_provider.purchases), before)
        self.assertEqual(rehearsal.retry_operation, request.identity)
        again = self.controller.request(rehearsal.retry_request)
        self.assertEqual((again.outcome, again.code), ("waiting", "ceiling-reached"))
        self.assertEqual((self.view_digest(), self.view_provider.purchases), before)

        # The authorised operator changes the policy deliberately. Only now does the same operation fit.
        self.view_store.activate_policy(quota_policy(version=2, lane_a=3))
        retried = self.controller.request(rehearsal.retry_request)
        self.assertEqual((retried.outcome, retried.code), ("granted", None))
        self.assertEqual(retried.reservation.operation_id, "op-run-3")
        self.assertEqual(self.view_provider.purchases, 3)
        self.assertEqual(self.controller.request(rehearsal.retry_request).reservation.reservation_id,
                         retried.reservation.reservation_id)
        self.assertEqual(self.view_provider.purchases, 3, "the ruling cannot mint a second machine")

    def test_a_ruling_beyond_the_lane_names_the_owner_and_still_changes_nothing(self):
        request = self.fill_the_operator_lane()
        rehearsal = self.rehearse(self.controller.inspect(request), ruling="refer-to-owner",
                                  rationale="A higher hard ceiling is the owner's to set.")
        self.assertEqual(rehearsal.consultation.ruling, "refer-to-owner")
        self.assertEqual(self.controller.request(rehearsal.retry_request).outcome, "waiting")
        self.assertEqual(self.view_provider.purchases, 2)

    def test_the_same_referral_in_the_pilot_lane_moves_only_the_protected_configuration(self):
        first = self.started(self.lead, self.rita, "p1")
        self.assign("p2")
        self.started(self.lead, self.rita, "p2")
        self.assign("p3")
        before = self.effects()
        refused = self.lead.coordinator.start(self.rita, self.request("p3"))
        self.assertNothingHappened(before, refused, "waiting", "ceiling-reached")
        self.assertEqual((self.provider.purchases, self.held("lane:studio/A")), (2, 2))

        # The owner's protected control is the only thing that changes a limit. The same operation
        # ID then fits, and the two machines already bought are neither moved nor bought again.
        self.reconfigure(draft(policy_version=2, **{"lane:studio/A": 3}))
        retried = self.session().coordinator.start(self.rita, self.request("p3"))
        self.assertEqual((retried.status, retried.allocation.state), ("started", "active"), retried.detail)
        self.assertEqual((self.provider.purchases, self.provider.charges), (3, 3))
        self.assertEqual((self.held("lane:studio/A"), len(self.transport.payloads)), (3, 3))
        self.assertEqual(self.store.allocation(first.allocation.allocation_id).state, "active")


# --------------------------------------------------------------------------- #
# 6. Another workspace's role vocabulary
# --------------------------------------------------------------------------- #

class AlternateRoleVocabulary(Pilot):
    """A workspace that renames its whole ladder is enforced exactly as the shipped one is.

    ``RoleVocabulary`` may only rename the shipped ranks and ``RoleMap`` is keyed by level,
    so a Studio Steward at workspace level, a Release Director at release level and a Lane
    Coordinator at lane level carry the burden the shipped Lead and Orchestrator carry.
    Nothing this workspace configures -- vocabulary, role map, policy role, appointment or
    published comment -- names a shipped role, and run side by side the two ladders reach
    the same verdict, the same handover and the same release.

    One boundary is recorded rather than hidden: the launcher mints its own lane
    appointment under a fixed lane role name, so a workspace that renames the orchestrator
    rank can start and hold work but cannot reuse the launcher's lane appointment under
    the renamed map (``test_a_renamed_ladder_still_cannot_reuse_the_launchers_own_lane_appointment``).
    """

    def setUp(self):
        super().setUp()
        self.open(draft(**{"lane:studio/A": 1}))
        self.steward = self.appoint("steward", "studio", "sable")
        self.director = self.appoint("director", "r1", "dora", release="r1", issued_by="sable")
        self.coordinator = self.appoint("coordinator", "A", "cora", release="r1", lane="A", issued_by="dora")
        self.artisan = self.appoint("artisan", "A", "asha", release="r1", lane="A", issued_by="dora")

    def custom_session(self):
        return self.session(ledger=custom_trusted(), role_map=CUSTOM_ROLE_MAP)

    def fleet_request(self, run, claim, *, role, level, scope=LANE_A, operation=None, ledger=None):
        self.assign(run, scope, ledger=ledger)
        return FleetRequest(demand=DemandKey("studio", run), scope=scope,
                            identity=LimitRequest(operation or f"op-{run}", "a1", 1), ask=ASK,
                            requester=claim.actor, holder=claim.actor, cleanup_owner=claim.actor,
                            authority_token=claim.token, requester_role=role, requester_level=level)

    def test_the_renamed_ladder_grants_bounds_and_refuses_exactly_as_the_shipped_one(self):
        session = self.custom_session()
        granted = session.fleet.reserve_and_launch(
            self.fleet_request("p1", self.coordinator, role="coordinator", level="lane"))
        self.assertEqual((granted.outcome, granted.code), ("granted", None), granted.detail)
        self.assertEqual((self.provider.provision_calls, self.provider.purchases), (1, 1))
        self.assertEqual(granted.allocation.requester, "cora")

        # The lane's one allowance is spent: the next run in it waits and nothing is bought. Both
        # requests below are built first, so the only thing the comparison can see is Fleet's answer.
        waiting_request = self.fleet_request("p2", self.coordinator, role="coordinator", level="lane")
        artisan_request = self.fleet_request("p3", self.artisan, role="artisan", level="lane")
        before = self.effects()
        waiting = session.fleet.reserve_and_launch(waiting_request)
        self.assertEqual((waiting.outcome, waiting.code, waiting.allocation), ("waiting", "ceiling-reached", None))
        self.assertEqual(self.effects(), before)

        # An Artisan appointment may hold a machine but never provision one.
        artisan = session.fleet.reserve_and_launch(artisan_request)
        self.assertEqual((artisan.outcome, artisan.code), ("refused", "not-authorised"))
        self.assertEqual(self.effects(), before)

        # The resolver judges the workspace's own chain -- the Lane Coordinator, appointed by the
        # Release Director, who was appointed by the Studio Steward -- under the workspace's own
        # names, and reaches the verdict the shipped ladder reaches: this holder may hold this lane.
        chain = session.authority.check(AuthorityQuery(
            "reserve", "cora", self.coordinator.token, DemandKey("studio", "p2"), LANE_A,
            role="coordinator", role_level="lane"))
        self.assertEqual((chain.allowed, chain.code, chain.appointment.role), (True, None, "coordinator"))
        self.assertEqual(self.effects(), before)

    def test_the_renamed_ladder_hands_a_machine_over_and_releases_it_once(self):
        session = self.custom_session()
        allocation = session.fleet.reserve_and_launch(
            self.fleet_request("p1", self.coordinator, role="coordinator", level="lane")).allocation
        events = [event.event for event in self.store.history(allocation.allocation_id)]
        self.assertEqual(events, ["reserve", "launch_attempt", "launch_confirmed"])

        # The Lane Coordinator succeeds the one who held the lane: a second appointment at the same
        # lane slot, redeemed by its successor. The machine is handed over, never bought again.
        # The launcher adopts and authorises the machine it buys; this test drives the writer and the
        # recovery coordinator directly, so it records the same ownership and disposal authority itself.
        session.recovery.adopt(allocation)
        disposal = session.guard.authorize_disposal(
            allocation.provider_host_id, authorized_by="dora", evidence_kind="no-work",
            evidence_ref="the run never started work")
        successor = self.appoint("coordinator", "A", "cleo", release="r1", lane="A", issued_by="dora")
        handed = session.fleet.record_handover(
            allocation.allocation_id, new_holder="cleo", actor="cleo", authority_token=successor.token,
            appointment_id=successor.appointment_id, holder_epoch=successor.epoch)
        self.assertEqual((handed.holder, handed.allocation_id), ("cleo", allocation.allocation_id))
        self.assertEqual(self.store.allocation(allocation.allocation_id).holder, "cleo")
        self.assertEqual((self.provider.provision_calls, self.provider.purchases), (1, 1))
        history = self.store.history(allocation.allocation_id)
        handovers = [event for event in history if event.event == "handover"]
        self.assertEqual([(event.detail["old_holder"], event.detail["new_holder"]) for event in handovers],
                         [("cora", "cleo")])

        # The release is judged for the new holder's own appointment, and frees the slot once.
        session.fleet.release_host(allocation.allocation_id, actor="cleo", authority_token=successor.token)
        self.assertEqual(disposal.host_id, allocation.provider_host_id)
        released = session.recovery.confirm_verified_release(allocation.allocation_id)
        self.assertTrue(released.freed, released.detail)
        self.assertEqual((released.allocation.state, self.provider.release_calls), ("released", 1))
        self.assertEqual(self.held("lane:studio/A"), 0)
        self.assertFalse(session.recovery.confirm_verified_release(allocation.allocation_id).freed)

    def test_the_packaged_policy_alone_grants_nobody_even_under_a_renamed_ladder(self):
        packaged = perms.packaged_permissions(vocabulary=CUSTOM_VOCABULARY)
        for role in CUSTOM_VOCABULARY.roles:
            with self.subTest(role):
                self.assertFalse(qa.allocation_eligibility(packaged, role, at=at()).eligible)
        enrolled = custom_trusted().ledger
        for role in ("steward", "director", "coordinator"):
            self.assertTrue(qa.allocation_eligibility(enrolled, role, at=at()).eligible, role)
        refused = qa.allocation_eligibility(enrolled, "artisan", at=at())
        self.assertEqual((refused.eligible, refused.code), (False, "wildcard-only-refused"))

    def test_a_run_the_workspace_never_approved_is_refused_under_its_own_names(self):
        session = self.custom_session()
        before = self.effects()
        unapproved = session.fleet.reserve_and_launch(FleetRequest(
            demand=DemandKey("studio", "p9"), scope=LANE_A, identity=LimitRequest("op-p9", "a1", 1), ask=ASK,
            requester="cora", holder="cora", cleanup_owner="cora", authority_token=self.coordinator.token,
            requester_role="coordinator", requester_level="lane"))
        self.assertEqual((unapproved.outcome, unapproved.code), ("refused", "not-authorised"))
        self.assertEqual(self.effects(), before)
        verdict = session.authority.check(AuthorityQuery(
            "reserve", "cora", self.coordinator.token, DemandKey("studio", "p9"), LANE_A,
            role="coordinator", role_level="lane"))
        self.assertEqual((verdict.allowed, verdict.code), (False, "unapproved-run"))
        self.assertNotRegex(verdict.detail, r"\b(worker|orchestrator|lead|chairman)\b")

    def test_nothing_this_workspace_configures_names_a_shipped_role(self):
        """Every role name the workspace sets -- vocabulary, map, policy, appointments and comment."""

        aliases = {"cora": "Lane Coordinator", "sable": "Studio Steward"}
        session = self.custom_session()
        allocation = session.fleet.reserve_and_launch(
            self.fleet_request("p1", self.coordinator, role="coordinator", level="lane")).allocation
        publisher, hub = self.register(audience=self.audience(role_aliases=aliases))
        self.assertTrue(publisher.sync().ok)
        comment = self.comment_for(hub, allocation.allocation_id, self.audience(role_aliases=aliases))
        ledger = custom_trusted().ledger
        allowances = verify(draft(allowances={"coordinator@lane": 1, "director@release": 0}))

        self.assertEqual(sorted({a.role for a in AppointmentStore(self.state_dir).all()}),
                         ["artisan", "coordinator", "director", "steward"])
        self.assertEqual((CUSTOM_VOCABULARY.owner, CUSTOM_VOCABULARY.rank_of("director"),
                          CUSTOM_VOCABULARY.rank_of("steward")), ("principal", 2, 3))
        self.assertEqual(dict(CUSTOM_VOCABULARY.ask_level),
                         {perms.ASK_LEAD: "director", perms.ASK_CHAIRMAN: "steward"})
        self.assertEqual((self.config.production_enabled, self.provider.fixture), (False, True))
        self.assertEqual(allowances.role_allowances, {"coordinator@lane": 1, "director@release": 0})

        self.assertNoShippedRoleNames(
            self.workspace_role_names(ledger, CUSTOM_ROLE_MAP, allowances,
                                      AppointmentStore(self.state_dir).all()),
            where="the renamed workspace")
        self.assertNotRegex(comment.body, r"\b(worker|orchestrator|lead|chairman)\b", comment.body)
        self.assertIn("| Current holder | Lane Coordinator |", comment.body)

    def test_a_renamed_ladder_still_cannot_reuse_the_launchers_own_lane_appointment(self):
        """The one boundary MQ-8 records for a renamed ladder, and it is refused, not ignored.

        ``QuotaLaunchCoordinator`` mints its lane appointment under a fixed lane role
        name of its own (``slot_key(workspace, "orchestrator", lane)``). A workspace that
        renames the orchestrator rank therefore hands its lane holder an appointment its
        own ``RoleMap`` has no entry for, and the launcher refuses that holder's start
        rather than let it act under a role the workspace never mapped. The renamed
        ladder's own appointments -- a Studio Steward and a Release Director -- start and
        hold work normally; every other delegated path (the Fleet writer, the resolver,
        the recovery coordinator and the publisher) is exercised under the rename above.
        """

        session = self.custom_session()
        self.assign("p1")
        launched = session.coordinator.start(self.steward, self.request("p1"))
        self.assertEqual(launched.status, "started", launched.detail)
        appointment = AppointmentStore(self.state_dir).get(launched.appointment_id)
        self.assertEqual(appointment.role, "orchestrator")
        self.assertIsNone(CUSTOM_ROLE_MAP.get(appointment.role, "lane"))

        holder = self.custom_session()
        redeemed = holder.coordinator.claim(appointment.appointment_id, "orla")
        self.assertTrue(redeemed.redeemed, redeemed.detail)
        self.assign("p2")
        before = self.effects()
        refused = holder.coordinator.start(redeemed.claim,
                                          self.request("p2", operation_id="op-p2"))
        self.assertEqual((refused.status, refused.code), ("refused", "unknown-actor"), refused.detail)
        self.assertIn("has no allocation role mapping", refused.detail)
        self.assertEqual(self.effects(), before)
        self.assertEqual((self.provider.purchases, len(self.store.allocations())), (1, 1))

    def test_the_shipped_ladder_decides_the_same_scenario_identically(self):
        """Run side by side: the renamed ladder and the shipped one reach the same conclusions."""

        def scenario(session, ledger, holder_role, holder_claim, other_role, other_claim):
            self.assign("p2", ledger=ledger)
            return (session.fleet.reserve_and_launch(self.fleet_request(
                        "p1", holder_claim, role=holder_role, level="lane", ledger=ledger)).outcome,
                    session.authority.check(AuthorityQuery(
                        "reserve", other_claim.actor, other_claim.token, DemandKey("studio", "p2"), LANE_A,
                        role=other_role, role_level="lane")).code)

        theirs = scenario(self.custom_session(), self.control.ledger, "coordinator", self.coordinator,
                          "artisan", self.artisan)
        self.assertEqual(theirs, ("granted", "not-eligible"))

        # The same scenario under the shipped ladder, over its own store and its own state directory.
        self.open(draft())
        second = self.root / "shipped"
        control = LaunchState(second, "studio")
        shipped = self.session(state_dir=second)
        self.appoint("lead", "studio", "ines", control=control, state_dir=second)
        self.appoint("lead", "r1", "rita", release="r1", issued_by="ines", control=control, state_dir=second)
        orla = self.appoint("orchestrator", "A", "orla", release="r1", lane="A", issued_by="rita",
                            control=control, state_dir=second)
        wanda = self.appoint("worker", "A", "wanda", release="r1", lane="A", issued_by="rita",
                             control=control, state_dir=second)
        self.assertEqual(theirs, scenario(shipped, control.ledger, "orchestrator", orla, "worker", wanda))


# --------------------------------------------------------------------------- #
# 7. Local-only and boardless
# --------------------------------------------------------------------------- #

class LocalOnlyAndBoardless(Pilot):
    def setUp(self):
        super().setUp()
        self.lead, self.ops = self.session(), self.session()
        self.ines = self.appoint("lead", "studio", "ines")
        self.rita = self.appoint("lead", "r1", "rita", release="r1", issued_by="ines")

    def scenario(self, *, boardless, label):
        """The same operations with the register on, off, and with Fleet unused for one run."""

        # A fresh store, provider and transport per run, so the two runs are compared, not accumulated.
        self.provider, self.transport = FaultInjectingCountingProvider(), Transport()
        self.open(draft())
        state_dir = self.root / label
        control = LaunchState(state_dir, "studio")
        who = self.session(state_dir=state_dir)
        self.appoint("lead", "studio", "ines", control=control, state_dir=state_dir)
        rita = self.appoint("lead", "r1", "rita", release="r1", issued_by="ines", control=control,
                            state_dir=state_dir)
        publisher, hub = self.register()
        if boardless:
            publisher = self.boardless(hub)

        decisions = []
        self.assign("p1", ledger=control.ledger)
        decisions.append(who.coordinator.start(rita, self.request("p1", mode="local")))
        # A local project keeps its one launch record: the retry reuses it, and Fleet mode is a conflict.
        decisions.append(who.coordinator.start(rita, self.request("p1", mode="local")))
        decisions.append(who.coordinator.start(rita, self.request("p1")))
        decisions.append(who.coordinator.close_project(rita, DemandKey("studio", "p1")))
        decisions.append(self.started(who, rita, "p2"))
        decisions.append(who.coordinator.start(rita, self.request("ghost")))   # no assignment at all
        self.assertTrue(publisher.sync().ok)

        allocations = self.store.allocations()
        history = {a.allocation_id: self.store.history(a.allocation_id) for a in allocations}
        return SimpleNamespace(decisions=decisions, allocations=allocations, history=history,
                               effects=(self.provider.provision_calls, self.provider.purchases,
                                        self.provider.charges),
                               payloads=len(self.transport.payloads), hub_calls=len(hub.calls))

    def test_local_only_makes_no_provider_call_and_boardless_makes_no_hub_call(self):
        run = self.scenario(boardless=True, label="boardless")
        self.assertEqual([result.status for result in run.decisions],
                         ["started", "reused", "refused", "closed", "started", "refused"])
        self.assertEqual([result.code for result in run.decisions],
                         [None, None, "mode-conflict", None, None, "unapproved-run"])
        self.assertEqual((run.decisions[0].mode, run.decisions[0].allocation), ("local", None))
        self.assertEqual(run.hub_calls, 0, "a boardless workspace makes zero Hub calls")
        self.assertEqual(run.effects, (1, 1, 1), "only the Fleet run bought a machine")
        self.assertEqual((len(run.allocations), run.payloads), (1, 2))

    def test_the_register_changes_no_decision_and_keeps_complete_fleet_history(self):
        boardless = self.scenario(boardless=True, label="boardless-2")
        journaled = self.scenario(boardless=False, label="journaled")
        self.assertEqual([r.status for r in boardless.decisions], [r.status for r in journaled.decisions])
        self.assertEqual([r.code for r in boardless.decisions], [r.code for r in journaled.decisions])
        self.assertEqual(boardless.effects, journaled.effects)
        self.assertGreater(journaled.hub_calls, 0, "the journaled run really reached the Hub")
        self.assertEqual(len(boardless.allocations), len(journaled.allocations))
        self.assertEqual(sorted(boardless.history), sorted(journaled.history))
        [allocation] = boardless.allocations
        self.assertEqual([event.event for event in boardless.history[allocation.allocation_id]],
                         ["reserve", "launch_attempt", "launch_confirmed"])
        self.assertEqual([event.event for event in journaled.history[allocation.allocation_id]],
                         ["reserve", "launch_attempt", "launch_confirmed"])

    def test_a_local_start_is_the_same_authority_judgement_recorded_in_the_launch_ledger(self):
        local = self.started(self.lead, self.rita, "p1", mode="local")
        self.assertEqual((self.store.allocations(), self.provider.provision_calls), ((), 0))
        record = self.control.ledger.launch("studio/p1/primary")
        self.assertEqual((record["mode"], record["allocation_id"], record["delivery"]["state"]),
                         ("local", None, "delivered"))
        self.assertEqual(local.appointment_id, record["lane_appointment_id"])
        self.assertEqual(len(self.transport.payloads), 1)

        # Without the appointment it holds, nothing at all is written.
        before = self.effects()
        self.assertNothingHappened(before, self.ops.coordinator.start(
            HolderClaim("cora", local.appointment_id, 1), self.request("p1", mode="local")),
            "refused", "unclaimed-appointment")
        status = wake_status(LaunchState(self.state_dir, "studio"), None, DemandKey("studio", "p1"), now=START)
        self.assertEqual((status.mode, status.allocation_id, status.delivered, status.lane_appointment_state),
                         ("local", None, True, "pending"))

    def test_a_boardless_publisher_reports_nothing_pending_and_asks_nothing_of_the_hub(self):
        self.started(self.lead, self.rita, "p1")
        hub = FixtureHub(writer=BOT, repository=REPO, issue=ISSUE, visibility=AUDIENCE)
        publisher = self.boardless(hub)
        report = publisher.sync()
        self.assertTrue(report.ok and report.boardless)
        self.assertFalse(publisher.stale())
        self.assertEqual(publisher.pending(), ())
        self.assertEqual(hub.calls, [])
        self.assertEqual((self.provider.provision_calls, self.provider.purchases), (1, 1))

    def test_no_configuration_in_this_file_can_reach_a_live_provider(self):
        for label, config in (("the pilot's", self.config),
                              ("a raised ceiling", verify(draft(policy_version=2)))):
            self.assertFalse(config.production_enabled, label)
        self.assertEqual((self.provider.fixture, self.config.provider_contract_version),
                         (True, self.provider.contract_version))

        class Live:
            """A provider that does not declare itself a fixture: it must never be accepted."""

            fixture = False
            contract_version = self.provider.contract_version

            @staticmethod
            def provision(*arguments):            # pragma: no cover - must never be reached
                raise AssertionError("a live provider was reached")

        with self.assertRaises(mq.QuotaError) as caught:
            FleetQuotaWriter(config=self.config, store=FleetQuotaStore(self.store.path), provider=Live(),
                             authority=self.lead.authority, writer=WRITER, clock=self.clock)
        self.assertEqual(caught.exception.code, "production-disabled")


if __name__ == "__main__":
    unittest.main()
