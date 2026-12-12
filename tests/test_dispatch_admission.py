"""TD-2b focused fixtures, including real local stores and fake HB transport."""
from contextlib import redirect_stdout
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
import unittest

from otto import boards, cli
from otto.config import DeclarationSourceMap
from otto.declarations import Invocation, RuleRegistry, RuleEntry, ConfirmedResult
from otto.dispatch_admission import (
    AdmissionContext, ServedTick, OperationIds, PostBinding, checked_post_spec,
    evaluate_admission, commit_admission,
)
from otto.dispatch_capacity import (
    CapacityStore, CoordinatorBinding, CapacityRefusal, chatless_event_id, release_event_id,
    acceptance_event_id, PromotionTarget,
)
from otto.dispatch_config import parse_manifest
from otto.dispatch_ports import SlotFact, bind_capacity_store, bind_dispatch_rules
from otto.dispatch_state import read_dispatch
from otto.dispatch_types import AllocationCharge, CapacityProjection, ScopeGraph, utc
from otto.transitions import Effect
from otto.send import Credentials, Destination, SendSpec, Confirmation, NotSent, safe_send, content_digest
from test_dispatch_events import (
    CASES, FIXTURES, BOARD, RUN, SRC, TASK, EXTRA, World, actor_key, fixture_card,
    manifest_raw, normalize_e14, capacity_receipt, FakeProofs, NativeTransport,
)

POOL = "pool:p1"
OTHER_POOL = "pool:p2"
S = "task:alpha/A-2"
B = "task:alpha/B-1"
C = "task:alpha/C-1"
DISPATCHER = actor_key(FIXTURES["fixture_context"]["actors"]["dispatcher"])
HOLDER = FIXTURES["fixture_context"]["actors"]["holder"]
ORCH = FIXTURES["fixture_context"]["actors"]["orchestrator"]
WORKER2 = "actor:alpha/worker-2/session-worker-2/g1"
BASE = "b" * 40
INDEX_ORACLES = {row["step"]: row for row in json.loads(
    (Path(__file__).parent / "fixtures/task_dispatch/td-2b/admission.json").read_text()
)["custody_index"]}


def card(task=TASK, *, route="web", routes=None, repos=("fixture/one",), priority=0,
         row_order=0, holder=HOLDER, binding="worker-1/g1", active=True,
         location="connector", **extra):
    fields = {"admission": {"route": route, "routes": list(routes or (route,)), "work": "build",
                "repositories": list(repos), "bases": {repo: BASE for repo in repos},
                "holder": holder, "worker_binding": binding, "board": BOARD,
                "priority": priority, "row_order": row_order, "project_active": active}, **extra}
    return fixture_card(task, fields=fields, location=location)


def raw_manifest(*, cap=3, lane_cap=3, route_cap=3, starts=4, disjoint=False,
                 route_state="available", multi=False, pool_unlimited=False):
    raw = manifest_raw(pool=True)
    raw["cadence"] = {"source": SRC, "slot_table": "fixture.slots"}
    raw["routes"][0].update(limit=route_cap, state=route_state,
        capabilities=["write", "repository:fixture/one"] +
                     (["multi-repository", "repository:fixture/two"] if multi else []))
    if route_state == "held-until":
        raw["routes"][0]["until"] = "2026-12-10T12:00:00Z"
    raw["pools"][0].update(limit="unlimited" if pool_unlimited else cap,
                          lane_limits={"lane:alpha": lane_cap, "lane:beta": lane_cap},
                          new_starts_per_slot={"lane:alpha": starts, "lane:beta": starts})
    if disjoint:
        raw["routes"].append({**raw["routes"][0], "id": "ember", "account": "ember-account",
                              "fallback": "ember", "limit": 1})
        raw["pools"].append({**raw["pools"][0], "id": OTHER_POOL, "routes": ["ember"],
                             "store": "state/capacity-ember", "limit": 1})
    return raw


def verified_binding(root, manifest):
    guard = root / "state/custody"
    guard.mkdir(parents=True, exist_ok=True)
    stat = guard.stat()
    return CoordinatorBinding("workspace:fixture", "fixture-coordinator", 1, "fixture-owner",
            root, guard, (stat.st_dev, stat.st_ino), root / "state/safe.sqlite3",
            {pool: "fixture-store:" + pool for pool in manifest.pools},
            {route: "canonical:" + route for route in manifest.routes},
            {route.account: "canonical:" + route.account for route in manifest.routes.values()})


class FakeHBTransport:
    """Only transport is fake; the public safe-send journal is real."""
    def __init__(self, rig, body):
        self.rig, self.body = rig, body

    def send(self, spec, attempt_id, payload, credentials, *, follow_redirects):
        self.rig.sent.append(spec.operation_id)
        if self.rig.no_effect:
            return NotSent(spec.operation_id, spec.binding_digest, attempt_id, "fixture-not-sent")
        return None

    def lookup(self, spec, attempt_id, credentials, *, known_id, reconciliation, follow_redirects):
        matches = [c for c in self.rig.world.native if c["body"] == self.body]
        if len(matches) != 1:
            return None
        native = str(matches[0]["id"])
        return Confirmation(spec.operation_id, spec.binding_digest, attempt_id, native,
                            f"https://github.com/{spec.workspace}/issues/177#issuecomment-{native}")


class Rig:
    decorate_cards = None

    def __init__(self, test, cards=None, *, raw=None, revision=0,
                 now="2026-12-10T11:59:00Z", scheduled="2026-12-10T10:12:00Z",
                 served="2026-12-10T10:22:00Z", slot_id="fixture-slot-1"):
        tmp = TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.manifest = parse_manifest(raw or raw_manifest(), DeclarationSourceMap(SRC, {}))
        self.binding = verified_binding(self.root, self.manifest)
        self.store = CapacityStore(self.manifest, self.binding, extra_types=EXTRA)
        self.store.provision(revision=revision)
        cards = tuple(cards or (card(), card(S, row_order=1)))
        groups = {}
        for c in cards:
            groups.setdefault("project:" + c.task[5:].split("/")[0], []).append(c.task)
        graph = ScopeGraph("workspace:fixture", {"release:fixture": ["lane:alpha", "lane:beta"]},
                  {"lane:alpha": list(groups), "lane:beta": []}, groups,
                  {project: ["lane:alpha"] for project in groups})
        self.world = World(cards=cards, graph=graph, pool=True, now=now)
        # One fixture dispatcher can own the two explicit projects for the
        # concurrent last-slot test. Keep actor/authority scopes exact.
        if len(groups) > 1:
            self.world.actors = tuple(replace(a, scopes=tuple(groups)) for a in self.world.actors)
            self.world.authority.actors = {a.key: a for a in self.world.actors}
            self.world.binding = replace(self.world.binding, scope="lane:alpha",
                                         allowed_descendants=tuple(groups))
        self.world.manifest = self.manifest
        self.slot = SlotFact("dispatcher-alpha", 1, slot_id, utc(scheduled), None, "schedule-v1")
        self.tick = ServedTick("dispatcher-alpha", 1, slot_id, "schedule-v1", utc(scheduled),
                               utc(served), DISPATCHER, "lane:alpha", "fixture-tick-receipt")
        self.sent, self.no_effect = [], False

    def context(self):
        return AdmissionContext(self.manifest, self.slot, self.tick)

    def at(self, instant):
        self.world.identity = replace(self.world.identity, observed_at=utc(instant))
        self.world.observation = replace(self.world.observation, identity=self.world.identity)

    def set_events(self, events):
        self.world.native = self.world.native_comments(events)

    def snapshot(self):
        inv = Invocation("fixture", self.root, {})
        registry = bind_capacity_store(RuleRegistry(), self.store, name="fixture.capacity",
                                       context_for=lambda _: self.context())
        self.world.capacity = registry.readers["fixture.capacity"].func(inv)
        self.world.counts = {}
        ports = self.world.make_ports()
        if self.decorate_cards:
            ports = replace(ports, read_cards=self.decorate_cards(ports.read_cards))
        return read_dispatch(inv, ports)

    def plan(self, *, scope="lane:alpha", snapshot=None, context=None):
        return evaluate_admission(snapshot or self.snapshot(), context or self.context(), scope)

    def refresh(self):
        return self.snapshot(), self.context()

    def post_binding(self, snapshot, holder):
        ports = replace(self.world.make_ports(), prepare_board_post=self.prepare)
        sender = next(a for a in self.world.actors if a.key == DISPATCHER)
        receiver = next(a for a in self.world.actors if a.key == holder)
        return PostBinding(ports, self.world.binding, sender, receiver)

    def post_for(self, snapshot, choice):
        return self.post_binding(snapshot, choice.holder)

    def prepare(self, board, msg, sender):
        body = boards.format_message(msg, extra_types=EXTRA)
        marker = "message_id: " + msg.message_id
        request = json.dumps({"body": body}, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        repo, poster = board.repository.lower(), sender.provider_author.lower()
        spec = SendSpec(marker, repo, marker,
                        Destination("github", f"/repos/{repo}/issues/{board.root_issue}/comments", poster, poster),
                        content_digest(request), marker)
        return safe_send(spec, request, store=self.store.safe_send, transport=FakeHBTransport(self, body),
                         authorize_send=lambda actual, data: actual == spec and data == request,
                         authorize_lookup=lambda actual, _: actual == spec,
                         credentials=lambda destination: Credentials(destination))

    def commit(self, plan, op, *, task=None, ids=None):
        return commit_admission(plan, op, self.store, task=task, ids=ids,
                                refresh=self.refresh, post_for=self.post_for)

    def restart(self):
        self.store = CapacityStore(self.manifest, self.binding, extra_types=EXTRA)

    def seed(self, receipt):
        # Fixture history, not a proof of an earlier admission. Use the actual
        # durable ledger and guard. Seed starts belong to a prior slot.
        slot = json.dumps(["lane:alpha", "dispatcher-alpha/g1", "prior-slot", "schedule-v1"],
                          separators=(",", ":"))
        with self.store.guard(receipt.task) as guard:
            with self.store.pool_lock(guard, receipt.pool, receipt.task):
                rev = self.store.observe_capacity(None, receipt.pool, {}).revision
                self.store._persist(guard, receipt.pool, receipt, fingerprint="fixture-history",
                                   kind="start", slot=slot, revision=rev)

    def chatless(self, nonce, task=TASK):
        snapshot = self.snapshot()
        binding = self.post_binding(snapshot, actor_key(ORCH))
        event_id = chatless_event_id(snapshot.scope.workspace, task, nonce)
        payload = {"version": 1, "event_id": event_id, "kind": "reserved", "run": RUN,
                   "actor": DISPATCHER.ref, "subject": ORCH, "task": task, "attempt": event_id,
                   "causes": [], "data": {"holder": ORCH, "base": BASE, "repository": "fixture/one",
                       "route": "web", "binding": None, "operation_id": event_id,
                       "chatless_role": actor_key(ORCH).role_ref}}
        effect, spec, body = checked_post_spec(binding, "RESERVE", payload)
        return snapshot, binding, payload, effect, spec, body

    def register_chatless(self, guard, pack):
        _, binding, payload, _, spec, body = pack
        snap = self.snapshot()  # re-read authoritative state under the guard
        return guard.register_chatless(payload["task"], snap, (), payload, spec, body=body,
                                       board=binding.board, sender=binding.sender)


def admitted(plan):
    return [c.task for c in plan.admitted]


def charge_tuple(snapshot, pool=POOL):
    p = snapshot.allocations[pool]
    return (p.active, p.reserved, p.unknown, p.total_charge, p.free)


def with_charges(snapshot, charges, *, pool=POOL, used=None):
    """Supply a typed shared projection for pure ordering/limit fixtures."""
    projection = snapshot.allocations[pool]
    p = CapacityProjection(pool, projection.coverage, tuple(charges), projection.limit,
                           projection.used_starts if used is None else used)
    return replace(snapshot, allocations={**snapshot.allocations, pool: p})


def charge(i, lane="lane:alpha", route="web", component="active", pool=POOL):
    return AllocationCharge(f"alloc-{i}", f"task:historical/{i}", "attempt-" + str(i),
                            pool, lane, route, component)


def resume_rig(test, *, cap=3, starts=1):
    events = CASES["E01"]["input"]["events"][:4]
    rig = Rig(test, raw=raw_manifest(cap=cap, lane_cap=cap, route_cap=cap, starts=starts))
    trace = CASES["A08"]["input"]["cap_one_trace"]["durable_commit"]
    receipt = capacity_receipt(trace, outcome="unknown", attempt="reserve-a1")
    rig.seed(receipt)
    rig.set_events(events)
    return rig


class ContractFixtures(unittest.TestCase):
    def test_A01(self):
        rig = resume_rig(self)
        snapshot = rig.snapshot()
        self.assertEqual(snapshot.tasks[TASK].phase, "resume-waiting")
        self.assertEqual(snapshot.tasks[TASK].writer_charge, 0)
        self.assertEqual(snapshot.allocations[POOL].total_charge, 0)
        snapshot = with_charges(snapshot, [charge("alpha"), charge("beta", "lane:beta")])
        plan = rig.plan(snapshot=snapshot)
        self.assertEqual(admitted(plan), [TASK])
        self.assertEqual(plan.admitted[0].kind, "resume")
        self.assertIn("shared-cap", plan.refusals[S])
        self.assertEqual((plan.usage[POOL]["before"], plan.usage[POOL]["projected"],
                          plan.usage[POOL]["starts"]["lane:alpha"]), (2, 3, 0))

    def test_A02(self):
        rig = Rig(self, raw=raw_manifest(cap=1, lane_cap=3, route_cap=3, starts=1))
        plan = rig.plan()
        ids = OperationIds("alloc-a0", "ticket-a0", "reserve-a0")
        first = rig.commit(plan, "op-a0", ids=ids)
        self.assertFalse(first.replay)
        refused = rig.plan()
        self.assertTrue({"new-start-limit", "shared-cap"} <= set(refused.refusals[S]))
        rig.restart()
        self.assertTrue(rig.commit(plan, "op-a0", ids=ids).replay)
        rig.set_events([normalize_e14(e) for e in CASES["E14"]["input"]["common_events"][:2]])
        self.assertEqual(rig.snapshot().allocations[POOL].total_charge, 0)
        plan2 = rig.plan()
        self.assertIn("new-start-limit", plan2.refusals[S])
        self.assertEqual(sum(rig.snapshot().capacity[POOL].used_starts.values()), 1)
        self.assertEqual(len(rig.sent), 1)

    def test_A03(self):
        # Distinct project-scoped previews both see the final slot. A shared
        # pool lock, not the TaskRef guard alone, serializes their commits.
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                other = "task:beta/B-1"
                rig = Rig(self, cards=[card(), card(other)], raw=raw_manifest(cap=1), revision=7)
                p1, p2 = rig.plan(scope="project:alpha"), rig.plan(scope="project:beta")
                self.assertEqual(admitted(p1), [TASK])
                self.assertEqual(admitted(p2), [other])
                barrier = Barrier(2)
                pairs = [(p1, "race-a"), (p2, "race-b")]
                if reverse:
                    pairs.reverse()

                def attempt(pair):
                    barrier.wait(timeout=10)
                    try:
                        return rig.commit(*pair).receipt.operation_id
                    except CapacityRefusal as exc:
                        return exc.code

                with ThreadPoolExecutor(max_workers=2) as pool:
                    results = list(pool.map(attempt, pairs))
                self.assertEqual(sum(result in {"race-a", "race-b"} for result in results), 1)
                self.assertIn("stale-admission-plan", results)
                self.assertEqual(len(rig.sent), 1)
                self.assertEqual(rig.snapshot().capacity[POOL].revision, 8)
                self.assertEqual(rig.snapshot().allocations[POOL].total_charge, 1)
        for reverse in (False, True):
            rig = Rig(self, cards=[card(), card(S, route="ember")],
                      raw=raw_manifest(cap=1, disjoint=True, starts=1), revision=7)
            plan = rig.plan()
            self.assertEqual(set(admitted(plan)), {TASK, S})
            order = [(TASK, "disjoint-a"), (S, "disjoint-b")]
            if reverse:
                order.reverse()
            for task, op in order:
                rig.commit(plan, op, task=task)
            snap = rig.snapshot()
            for pool in (POOL, OTHER_POOL):
                self.assertEqual(snap.capacity[pool].revision, 8)
                self.assertEqual(snap.allocations[pool].total_charge, 1)
                self.assertEqual(sum(snap.capacity[pool].used_starts.values()), 1)
            self.assertEqual(len(rig.sent), 2)

    def test_stale_plan_source_and_operation_payload_refuse_before_post(self):
        rig = Rig(self, raw=raw_manifest(cap=1))
        old = rig.plan()
        original = rig.world.observation
        rig.world.observation = replace(original, identity=replace(original.identity, source_sha="c" * 40))
        with self.assertRaises(CapacityRefusal) as error:
            rig.commit(old, "stale-source")
        self.assertEqual(error.exception.code, "stale-admission-plan")
        self.assertEqual(rig.sent, [])
        rig.world.observation = original
        rig.commit(old, "same-operation")
        with self.assertRaises(CapacityRefusal) as error:
            rig.commit(old, "same-operation", ids=OperationIds("other-alloc", "other-ticket", "other-event"))
        self.assertEqual(error.exception.code, "operation-collision")
        self.assertEqual(len(rig.sent), 1)

    def test_A04(self):
        rig = Rig(self, raw=raw_manifest(route_state="held-until"))
        self.assertEqual(admitted(rig.plan()), [])
        self.assertIn("route-unavailable", rig.plan().refusals[TASK])
        rig.at("2026-12-10T12:00:00Z")
        self.assertIn(TASK, admitted(rig.plan()))
        self.assertTrue(all(c.route == "web" for c in rig.plan().admitted))

    def test_A05(self):
        rig = Rig(self, raw=raw_manifest(starts=1))
        plan = rig.plan()
        self.assertEqual(admitted(plan), [TASK])
        rig.commit(plan, "late-start")
        self.assertEqual(admitted(rig.plan()), [])
        self.assertIn("new-start-limit", rig.plan().refusals[S])
        stale = replace(rig.context(), slot=replace(rig.slot, slot_id="missed-previous-slot",
                                                    scheduled_for=utc("2026-12-10T09:42:00Z")))
        self.assertIn("slot-unverified", rig.plan(context=stale).refusals[S])
        self.assertEqual(sum(rig.snapshot().capacity[POOL].used_starts.values()), 1)
        self.assertEqual(len(rig.sent), 1)

    def test_A06(self):
        rig = Rig(self, cards=[card(location="owner-computer"),
              card(S, evidence_url="https://github.com/fixture/two/issues/1"),
              card(B, repos=("fixture/one", "fixture/two"))])
        plan = rig.plan()
        self.assertEqual(admitted(plan), [S])
        self.assertEqual(plan.admitted[0].repositories, ("fixture/one",))
        self.assertEqual(plan.refusals[TASK], ("execution-location",))
        self.assertEqual(plan.refusals[B], ("route-capability",))

    def test_A07(self):
        rig = Rig(self, cards=[card(), card(S, route="ember")], raw=raw_manifest(disjoint=True))
        rig.store.paths[POOL].rename(rig.root / "state/offline")
        snapshot = rig.snapshot()
        plan = rig.plan(snapshot=snapshot)
        self.assertIsNone(snapshot.allocations[POOL].free)
        self.assertIn("capacity-coverage-unknown", plan.refusals[TASK])
        self.assertEqual(admitted(plan), [S])
        rig.commit(plan, "independent")
        self.assertEqual(len(rig.sent), 1)
        self.assertEqual(rig.snapshot().allocations[OTHER_POOL].total_charge, 1)

    def test_A08(self):
        rig = Rig(self, raw=raw_manifest(cap=1, route_cap=1, lane_cap=1, starts=2), revision=7)
        plan = rig.plan()
        ids = OperationIds("alloc-a1", "ticket-a1", "reserve-a1")
        result = rig.commit(plan, "claim-a1", ids=ids)
        self.assertEqual(result.receipt.outcome, "unknown")
        self.assertEqual(rig.store.safe_send.read("message_id: reserve-a1").state, "attempted")
        self.assertEqual(len(rig.sent), 1)
        e02 = CASES["E02"]["input"]["events"]
        for step, events, revision, components in (
                ("unknown", [], 8, (0, 0, 1, 1, 0)),
                ("visible", e02[:1], 8, (0, 1, 0, 1, 0)),
                ("reopen", e02[:1], 9, (0, 1, 0, 1, 0)),
                ("lagging-frontier", [], 9, (0, 0, 1, 1, 0)),
                ("started", e02, 9, (1, 0, 0, 1, 0))):
            with self.subTest(step=step):
                rig.set_events(events)
                if step == "reopen":
                    snap = rig.snapshot()
                    with rig.store.guard(TASK) as guard:
                        receipt = rig.store.reconcile(guard, result.receipt, snap)
                    self.assertEqual(receipt.verified_event_link["event_id"], "reserve-a1")
                    rig.restart()
                snapshot = rig.snapshot()
                self.assertEqual(charge_tuple(snapshot), components)
                self.assertEqual(snapshot.capacity[POOL].revision, revision)
                self.assertEqual({c.allocation_id for c in snapshot.allocations[POOL].charges}, {"alloc-a1"})
                self.assertEqual(sum(snapshot.capacity[POOL].used_starts.values()), 1)
                self.assertEqual(snapshot.tasks[S].readiness, "READY")
                self.assertEqual(snapshot.tasks[TASK].attempt is not None, bool(events))
                before = rig.store.paths[POOL].read_bytes()
                other = rig.plan(snapshot=snapshot)
                self.assertIn("shared-cap", other.refusals[S])
                with self.assertRaises(CapacityRefusal):
                    rig.commit(other, "claim-other", task=S)
                self.assertEqual(rig.store.paths[POOL].read_bytes(), before)
                self.assertTrue(rig.commit(plan, "claim-a1", ids=ids).replay)
                self.assertEqual(len(rig.sent), 1)
        with self.assertRaises(CapacityRefusal):
            CapacityStore(rig.manifest, replace(rig.binding, custody_identity=(0, 0)))
        foreign = CapacityStore(rig.manifest, replace(rig.binding, store_ids={POOL: "other-store"}))
        self.assertFalse(foreign.observe_capacity(None, POOL, {}).verified)
        self.assertEqual(len(rig.sent), 1)

    def test_A09(self):
        row = CASES["E14"]["input"]
        variants = {v["id"]: v for v in row["variants"]}
        expected = {v["id"]: v for v in CASES["A09"]["expected"]["projections"]}
        common = [normalize_e14(e) for e in row["common_events"]]

        def history():
            rig = Rig(self, cards=[card(), card(B, holder=WORKER2, binding="worker-2/g1", row_order=1),
                                  card(C, row_order=2)],
                      raw=raw_manifest(cap=1, lane_cap=1, route_cap=1, starts=4),
                      now=row["as_of"], scheduled="2026-12-10T09:00:00Z",
                      served="2026-12-10T09:00:00Z")
            for target, op, ids, visible in (
                (TASK, "op-a0", OperationIds("alloc-a0", "ticket-a0", "reserve-a0"), 2),
                (TASK, "op-a1", OperationIds("alloc-a1", "ticket-a1", "reserve-a1"), 5),
                (B, "op-b1", OperationIds("alloc-b1", "ticket-b1", "reserve-b1"), 7)):
                rig.commit(rig.plan(), op, task=target, ids=ids)
                rig.set_events(common[:visible])
            self.assertEqual(sum(rig.snapshot().capacity[POOL].used_starts.values()), 3)
            return rig

        def check(rig, label):
            snap = rig.snapshot()
            want = expected[label]
            self.assertEqual(charge_tuple(snap), tuple(want[k] for k in
                             ("active", "reserved", "unknown", "total_charge", "free")))
            self.assertEqual({c.allocation_id for c in snap.allocations[POOL].charges}, set(want["charge_ids"]))
            self.assertEqual(sum(snap.capacity[POOL].used_starts.values()), want["used_starts"])
            if want["over_cap"]:
                self.assertGreater(snap.allocations[POOL].total_charge, snap.allocations[POOL].limit)
            return snap

        for label in ("baseline-full", "no-ticket", "stale-ticket", "wrong-attempt-ticket",
                      "uncommitted-ticket", "repeated-observation", "b-stopped-a-unresolved"):
            with self.subTest(label=label):
                rig = history()
                events = common + [normalize_e14(e) for e in variants[label]["append_events"]]
                rig.set_events(events)
                snapshot = check(rig, label)
                if label == "baseline-full":
                    self.assertEqual(snapshot.tasks[TASK].phase, "blocked")
                    self.assertEqual(snapshot.tasks[TASK].writer_charge, 0)
                else:
                    self.assertTrue(snapshot.tasks[TASK].possible_writer)
                    self.assertTrue(any(f.code == "allocation-unknown" for f in snapshot.findings))
                plan = rig.plan(snapshot=snapshot)
                self.assertEqual(admitted(plan), [])
                with self.assertRaises(CapacityRefusal):
                    rig.commit(plan, "unpermitted-resume", task=TASK)
                self.assertEqual(len(rig.sent), 3)
        rig = history()
        # A valid request alone does not grant capacity while B is active.
        resume = normalize_e14(variants["valid-slot-freed"]["append_events"][1])
        rig.set_events(common + [resume])
        self.assertIn("shared-cap", rig.plan().refusals[TASK])
        with self.assertRaises(CapacityRefusal):
            rig.commit(rig.plan(), "full-resume", task=TASK)
        rig.set_events(common + [normalize_e14(e) for e in variants["valid-slot-freed"]["append_events"]])
        check(rig, "valid-slot-freed")
        plan = rig.plan()
        self.assertEqual(admitted(plan), [TASK])
        ids = OperationIds("alloc-resume-a1", "ticket-resume-a1", "admit-a1")
        result = rig.commit(plan, "op-resume-a1", task=TASK, ids=ids)
        self.assertEqual(result.receipt.attempt, "reserve-a1")
        for label in ("valid-admitted", "valid-progress"):
            rig.set_events(common + [normalize_e14(e) for e in variants[label]["append_events"]])
            check(rig, label)
        self.assertTrue(rig.commit(plan, "op-resume-a1", task=TASK, ids=ids).replay)
        self.assertEqual(len(rig.sent), 4)


class CustodyIndexCases(unittest.TestCase):
    def test_unknown_chatless_retry_cross_route_and_exact_reconciliation(self):
        rig = Rig(self, cards=[card(routes=("web", "ember")), card(S, route="ember")],
                  raw=raw_manifest(cap=2, disjoint=True))
        pack = rig.chatless("first")
        with rig.store.guard(TASK) as guard:
            self.assertTrue(rig.register_chatless(guard, pack))
            with self.assertRaises(ValueError):
                pack[3].apply()
        rig.restart()
        self.assertEqual(rig.store.safe_send.read(pack[4].operation_id).state,
                         INDEX_ORACLES["attempted-without-event"]["safe_send_state"])
        snapshot = rig.snapshot()
        self.assertIsNone(snapshot.tasks[TASK].attempt)
        self.assertEqual(snapshot.allocations[POOL].total_charge, 0)
        with rig.store.guard(TASK) as guard:
            self.assertFalse(rig.register_chatless(guard, pack))
            self.assertEqual(guard.observe_chatless(TASK, snapshot)[0].resolved,
                             INDEX_ORACLES["attempted-without-event"]["resolved"])
            with self.assertRaises(CapacityRefusal):
                rig.register_chatless(guard, rig.chatless("different"))
        # Same task cannot be allocated in either route after the unknown
        # chatless POST. A different task can still use the disjoint pool.
        plan = rig.plan()
        with self.assertRaises(CapacityRefusal):
            rig.commit(plan, "worker-for-chatless", task=TASK)
        rig.commit(plan, "unrelated-worker", task=S)
        self.assertEqual(rig.sent.count(pack[4].operation_id), 1)
        self.assertEqual(rig.snapshot().allocations[POOL].total_charge, 0)
        # Provider now exposes the exact original checked body. Reconcile via
        # the real public safe-send effect, not a guessed/edited board receipt.
        body = pack[5]
        created = "2026-12-10T11:00:00Z"
        rig.world.native = [{"id": 1001, "body": body, "user": {"login": pack[1].sender.provider_author},
                             "created_at": created, "updated_at": created}]
        with rig.store.guard(TASK) as guard:
            snap = rig.snapshot()
            self.assertFalse(guard.observe_chatless(TASK, snap)[0].resolved)
            pack[3].apply()  # attempted state permits lookup only
            fresh = rig.snapshot()
            self.assertEqual(guard.observe_chatless(TASK, fresh)[0].resolved,
                             INDEX_ORACLES["confirmed-exact-event"]["resolved"])
            self.assertIsNotNone(fresh.tasks[TASK].holder)
            self.assertEqual(fresh.tasks[TASK].writer_charge, 0)
            self.assertEqual(fresh.allocations[POOL].total_charge, 0)
            with self.assertRaises(CapacityRefusal):
                guard.verify(TASK, fresh, (POOL, OTHER_POOL))
        self.assertEqual(rig.sent.count(pack[4].operation_id), 1)
        # Exact evidenced release ends the chatless custody, not the index
        # history. The same task can now be admitted on the worker route.
        event_id = pack[2]["event_id"]
        release = {"version": 1, "event_id": "release-chatless", "kind": "released",
                   "run": RUN, "task": TASK, "attempt": event_id, "actor": DISPATCHER.ref,
                   "subject": ORCH, "causes": [event_id],
                   "data": {"holder": ORCH, "reason": "confirmed role release",
                            "branches": [{"repository": "fixture/one", "branch": None, "head": None}],
                            "notes": [], "stop_receipt": "fixture-chatless-release"},
                   "observed_source": {"created_at": "2026-12-10T11:01:00Z"}}
        rig.world.proofs = FakeProofs(extra=[release])
        native = rig.world.native_comments([release])[0]
        native["id"] = 1002
        rig.world.native.append(native)
        snap = rig.snapshot()
        self.assertEqual(snap.tasks[TASK].phase, "released")
        self.assertEqual(snap.tasks[TASK].writer_charge, 0)
        self.assertIn(TASK, admitted(rig.plan(snapshot=snap)))
        rig.commit(rig.plan(snapshot=snap), "worker-after-confirmed-release", task=TASK)
        self.assertEqual(rig.sent.count(pack[4].operation_id), 1)

    def test_orphan_and_definite_no_effect(self):
        rig = Rig(self, raw=raw_manifest(cap=2))
        pack = rig.chatless("not-sent")
        rig.no_effect = True
        with rig.store.guard(TASK) as guard:
            self.assertTrue(rig.register_chatless(guard, pack))
            with self.assertRaises(ValueError):
                pack[3].apply()
            self.assertEqual(rig.store.safe_send.read(pack[4].operation_id).state,
                             INDEX_ORACLES["definite-no-effect"]["safe_send_state"])
            snap = rig.snapshot()
            self.assertTrue(guard.observe_chatless(TASK, snap)[0].resolved)
            guard.verify(TASK, snap, (POOL,))
            self.assertFalse(rig.register_chatless(guard, pack))
        rig.no_effect = False
        # A crash in the gap between link and safe-send receipt is unknown.
        orphan = rig.chatless("orphan")
        with rig.store.guard(TASK) as guard:
            self.assertTrue(rig.register_chatless(guard, orphan))
        rig.restart()
        with rig.store.guard(TASK) as guard:
            with self.assertRaises(CapacityRefusal) as error:
                guard.observe_chatless(TASK, rig.snapshot())
            self.assertEqual(error.exception.code, "custody-coverage-unknown")
        self.assertEqual(rig.snapshot().allocations[POOL].total_charge, 0)
        with self.assertRaises(CapacityRefusal):
            rig.commit(rig.plan(), "worker-after-orphan", task=TASK)
        self.assertEqual(len(rig.sent), 1)

    def test_index_rejects_foreign_or_missing_linkage(self):
        import sqlite3
        from contextlib import closing
        rig = Rig(self)
        pack = rig.chatless("first")
        with rig.store.guard(TASK) as guard:
            self.assertTrue(rig.register_chatless(guard, pack))
            with self.assertRaises(ValueError):
                pack[3].apply()
        # A foreign operation ID cannot be injected into another TaskRef's
        # index, even if it is a valid operation in the real safe-send store.
        with closing(sqlite3.connect(rig.store.index)) as db:
            with db:
                db.execute("UPDATE task_operations SET task=? WHERE operation_id=?", (S, pack[4].operation_id))
        with self.assertRaises(CapacityRefusal):
            with rig.store.guard(S):
                self.fail("foreign linkage passed the guard")
        self.assertEqual(len(rig.sent), 1)
        with self.assertRaises(CapacityRefusal):
            with rig.store.guard(TASK):
                self.fail("misplaced original TaskRef linkage passed the guard")
        # Replace (rather than merely remove) the old database: the
        # provisioned pool headers still anchor the old file identity.
        rig.store.index.rename(rig.store.index.with_suffix(".old"))
        with closing(sqlite3.connect(rig.store.index)) as db:
            with db:
                db.execute("CREATE TABLE task_operations (workspace TEXT, task TEXT, operation_id TEXT UNIQUE)")
        with self.assertRaises(CapacityRefusal):
            with rig.store.guard(TASK):
                self.fail("recreated empty index passed the guard")
        rig.store.index.unlink()
        with self.assertRaises(CapacityRefusal):
            with rig.store.guard(TASK):
                self.fail("missing index passed the guard")

    def test_worker_first_refuses_chatless_and_other_route(self):
        rig = Rig(self, cards=[card(routes=("web", "ember")), card(S, route="ember")],
                  raw=raw_manifest(disjoint=True))
        rig.commit(rig.plan(), "worker-first", task=TASK)
        # Rebinding the same card to its other authorized route cannot
        # hide its earlier pending allocation on a complete board.
        alternate = card(routes=("web", "ember"), route="ember")
        rig.world.cards = (alternate, *rig.world.cards[1:])
        rig.world.observation = replace(rig.world.observation, cards=rig.world.cards)
        self.assertIn("custody-conflict", rig.plan().refusals[TASK])
        with self.assertRaises(CapacityRefusal):
            rig.commit(rig.plan(), "other-route", task=TASK)
        pack = rig.chatless("competing")
        with rig.store.guard(TASK) as guard:
            with self.assertRaises(CapacityRefusal):
                rig.register_chatless(guard, pack)
        self.assertEqual(len(rig.sent), 1)
        self.assertEqual(rig.snapshot().allocations[POOL].total_charge, 1)

    def test_worker_definite_no_effect_releases_start_and_charge(self):
        rig = Rig(self, raw=raw_manifest(cap=1, starts=1))
        rig.no_effect = True
        plan = rig.plan()
        result = rig.commit(plan, "refused")
        self.assertEqual(result.receipt.outcome, "refused")
        snap = rig.snapshot()
        self.assertEqual(snap.allocations[POOL].total_charge, 0)
        self.assertEqual(sum(snap.capacity[POOL].used_starts.values()), 0)
        self.assertTrue(rig.commit(plan, "refused").replay)
        self.assertEqual(len(rig.sent), 1)


class HeldCustodyGuardCases(unittest.TestCase):
    """The public held-move boundary, with real reader, stores and HB effect."""

    def history(self, *, removed=False, disjoint=False, indexed=False):
        routes = ("web", "ember") if disjoint else ("web",)
        rig = Rig(self, cards=[card(routes=routes), card(S, row_order=1)],
                  raw=raw_manifest(disjoint=disjoint))
        if indexed:
            pack = rig.chatless("unknown-before-history")
            with rig.store.guard(TASK) as guard:
                self.assertTrue(rig.register_chatless(guard, pack))
                with self.assertRaises(ValueError):
                    pack[3].apply()
            self.assertEqual(rig.store.safe_send.read(pack[4].operation_id).state, "attempted")
        receipt = capacity_receipt(CASES["A08"]["input"]["cap_one_trace"]["durable_commit"],
                                   outcome="unknown", attempt="reserve-a1")
        rig.seed(receipt)
        events = deepcopy(CASES["E01"]["input"]["events"][:3])
        if removed:
            # Remove the actual card, not the retained task's project/lane.
            # E04's historical reservation and started event still reduce.
            events = deepcopy(CASES["E04"]["input"]["events"][:2])
            rig.world.cards = (rig.world.cards[1],)
            graph = replace(rig.world.graph, project_tasks={"project:alpha": (S,)})
            rig.world.graph = graph
            rig.world.observation = replace(rig.world.observation, cards=rig.world.cards, scope=graph)
        rig.set_events(events)
        return rig, receipt, events

    def request(self, rig, *, event=None, snapshot=None, operation=None):
        snapshot = snapshot or rig.snapshot()
        event = deepcopy(event or CASES["E04"]["input"]["events"][-1])
        event["event_id"] = operation or release_event_id(
            snapshot.scope.workspace, snapshot.identity.run, event["task"], event["attempt"])
        payload = {k: v for k, v in event.items() if k != "observed_source"}
        holder = actor_key(event["subject"])
        binding = rig.post_binding(snapshot, holder)
        effect, spec, body = checked_post_spec(binding, "RELEASE", payload, reply_to=event["causes"][0])
        return snapshot, event, effect, dict(holder=holder, attempt=event["attempt"],
                   payload=payload, spec=spec, body=body, board=binding.board, sender=binding.sender)

    def ports_for(self, rig, invocation, *, rules=None, wrong_observer=None):
        # The fixture uses the same registered capacity observer and real
        # HBPort/ConditionalBoardReader, recreated for each guarded read.
        registry = bind_capacity_store(RuleRegistry(), rig.store, name="fixture.capacity",
                                       context_for=lambda _: rig.context())
        observer = (wrong_observer if wrong_observer is not None
                    else registry.readers["fixture.capacity"].func(invocation))
        current = rig.world.make_ports()
        return replace(current, capacity_observer=observer,
                       rules=current.rules if rules is None else rules,
                       fresh_factory=lambda inv: self.ports_for(
                           rig, inv, rules=rules, wrong_observer=wrong_observer))

    def verify(self, guard, rig, request, *, transfer=False, snapshot=None, pools=(),
               ports=None, invocation=None, **changes):
        old, _, _, args = request
        method = guard.verify_transfer if transfer else guard.verify_release
        invocation = invocation if invocation is not None else Invocation("fixture", rig.root, {})
        if ports is None:
            ports = self.ports_for(rig, invocation)
        elif ports.fresh_factory is None:
            # Existing custom declared-move test supplies a modified rule
            # set. Keep its exact rules while obtaining a new reader.
            ports = self.ports_for(rig, invocation, rules=ports.rules)
        return method(TASK, snapshot or old, pools, **{**args, **changes},
                      invocation=invocation, ports=ports)

    def refuses(self, rig, request, code, **changes):
        before = {p: path.read_bytes() for p, path in rig.store.paths.items()}
        sent = list(rig.sent)
        with rig.store.guard(TASK) as guard:
            with self.assertRaises(CapacityRefusal) as error:
                self.verify(guard, rig, request, **changes)
        self.assertEqual(error.exception.code, code, str(error.exception))
        self.assertEqual(rig.sent, sent)
        self.assertEqual({p: path.read_bytes() for p, path in rig.store.paths.items()}, before)

    def visible_release(self, rig, request, *, transfer=False):
        snapshot, event, effect, args = request
        before = {p: path.read_bytes() for p, path in rig.store.paths.items()}
        with rig.store.guard(TASK) as guard:
            self.verify(guard, rig, request, transfer=transfer)
            # No manufactured unheld state, reservation, start or send.
            self.assertEqual(rig.snapshot().tasks[TASK], snapshot.tasks[TASK])
            self.assertEqual({p: path.read_bytes() for p, path in rig.store.paths.items()}, before)
            self.assertIsNone(rig.store.safe_send.read(args["spec"].operation_id))
            with self.assertRaises(CapacityRefusal):
                guard.verify(TASK, rig.snapshot(), ())
            with self.assertRaises(CapacityRefusal):
                guard.verify(TASK, rig.snapshot(), (), resume=True)
            with self.assertRaises(ValueError):
                effect.apply()
            self.assertEqual(rig.store.safe_send.read(args["spec"].operation_id).state, "attempted")
            self.assertEqual(rig.snapshot().tasks[TASK].attempt, args["attempt"])
            # An unknown release operation cannot be verified for another first POST.
            with self.assertRaises(CapacityRefusal) as error:
                self.verify(guard, rig, request, transfer=transfer)
            self.assertEqual(error.exception.code, "custody-conflict")
            created = event["observed_source"]["created_at"]
            rig.world.native.append({"id": max(c["id"] for c in rig.world.native) + 1,
                "body": args["body"], "user": {"login": args["sender"].provider_author},
                "created_at": created, "updated_at": created})
            effect.apply()  # lookup of the identical native body, never a new POST
            self.assertEqual(rig.store.safe_send.read(args["spec"].operation_id).state, "confirmed")
        released = rig.snapshot().tasks[TASK]
        self.assertEqual(released.phase, "released")
        self.assertIsNone(released.holder)
        self.assertIsNone(released.attempt)
        self.assertEqual(released.writer_charge, 0)
        if snapshot.tasks[TASK].notes:
            self.assertEqual(released.notes, snapshot.tasks[TASK].notes + tuple(event["data"]["notes"]))
        else:
            self.assertEqual(released.notes, tuple(event["data"]["notes"]))
        self.assertEqual(rig.sent.count(args["spec"].operation_id), 1)
        return released

    def test_stopped_held_release(self):
        rig, _, _ = self.history()
        request = self.request(rig)
        self.assertEqual(request[0].tasks[TASK].phase, "blocked")
        released = self.visible_release(rig, request)
        self.assertEqual(released.lifecycle, "open")
        self.assertEqual(released.next_mover, DISPATCHER)
        self.assertIn(TASK, admitted(rig.plan()))

    def test_removed_row_retained_reservation_release(self):
        rig, _, _ = self.history(removed=True)
        request = self.request(rig)
        self.assertEqual(request[0].tasks[TASK].lifecycle, "removed")
        self.assertIsNone(request[0].tasks[TASK].card)
        self.assertEqual(request[0].tasks[TASK].reservation.event_id, "reserve-a1")
        released = self.visible_release(rig, request)
        self.assertEqual(released.lifecycle, "removed")
        self.assertIsNone(released.card)
        self.assertNotIn(TASK, admitted(rig.plan()))

    def test_transfer_requires_visible_release_then_normal_other_route_claim(self):
        rig, _, _ = self.history(disjoint=True)
        release = deepcopy(CASES["E04"]["input"]["events"][-1])
        release["event_id"] = "release-for-transfer"
        release["data"]["reason"] = "authorized replacement of stopped holder"
        release["data"]["stop_receipt"] = "fixture-authorized-transfer"
        rig.world.proofs = FakeProofs(extra=[release])
        request = self.request(rig, event=release)
        self.visible_release(rig, request, transfer=True)
        alternate = card(route="ember", routes=("web", "ember"), holder=WORKER2,
                         binding="worker-2/g1")
        rig.world.cards = (alternate, *rig.world.cards[1:])
        rig.world.observation = replace(rig.world.observation, cards=rig.world.cards)
        plan = rig.plan()
        self.assertIn(TASK, admitted(plan))
        ids = OperationIds("allocation-new-holder", "ticket-new-holder", "reserve-new-holder")
        prepared = []
        original_prepare = rig.prepare
        def capture(board, msg, sender):
            prepared.append((boards.format_message(msg, extra_types=EXTRA), sender.provider_author))
            return original_prepare(board, msg, sender)
        rig.prepare = capture
        committed = rig.commit(plan, "transfer-successor", task=TASK, ids=ids)
        self.assertEqual(committed.receipt.pool, OTHER_POOL)
        self.assertEqual(committed.receipt.attempt, ids.event_id)
        # Observe the exact body actually prepared by admission, not a
        # fabricated successor state or a separately constructed comment.
        self.assertEqual(len(prepared), 1)
        body, poster = prepared[0]
        created = "2026-12-10T10:01:00Z"
        rig.world.native.append({"id": max(c["id"] for c in rig.world.native) + 1,
            "body": body, "user": {"login": poster}, "created_at": created,
            "updated_at": created})
        state = rig.snapshot().tasks[TASK]
        self.assertEqual(state.holder, actor_key(WORKER2))
        self.assertEqual(state.attempt, ids.event_id)
        self.assertEqual(state.phase, "unstarted")
        self.assertEqual(rig.snapshot().allocations[OTHER_POOL].total_charge, 1)
        self.assertEqual(rig.snapshot().allocations[POOL].total_charge, 0)

    def test_confirmed_chatless_release(self):
        rig = Rig(self)
        pack = rig.chatless("held-role")
        with rig.store.guard(TASK) as guard:
            self.assertTrue(rig.register_chatless(guard, pack))
            with self.assertRaises(ValueError):
                pack[3].apply()
            created = "2026-12-10T10:00:00Z"
            rig.world.native = [{"id": 1001, "body": pack[5],
                "user": {"login": pack[1].sender.provider_author}, "created_at": created,
                "updated_at": created}]
            pack[3].apply()
            self.assertTrue(guard.observe_chatless(TASK, rig.snapshot())[0].resolved)
        attempt = pack[2]["event_id"]
        release = {"version": 1, "event_id": "release-held-role", "kind": "released",
            "run": RUN, "task": TASK, "attempt": attempt, "actor": DISPATCHER.ref,
            "subject": ORCH, "causes": [attempt], "data": {"holder": ORCH,
                "reason": "role released", "branches": [{"repository": "fixture/one",
                    "branch": None, "head": None}], "notes": ["role note"],
                "stop_receipt": "fixture-held-role-stop"},
            "observed_source": {"created_at": "2026-12-10T10:01:00Z"}}
        rig.world.proofs = FakeProofs(extra=[release])
        request = self.request(rig, event=release)
        self.assertEqual(request[0].tasks[TASK].phase, "chatless")
        self.visible_release(rig, request)

    def test_wrong_expected_holder(self):
        rig, _, _ = self.history()
        self.refuses(rig, self.request(rig), "holder-mismatch", holder=actor_key(WORKER2))

    def test_wrong_expected_attempt(self):
        rig, _, _ = self.history()
        self.refuses(rig, self.request(rig), "stale-attempt", attempt="another-attempt")

    def test_wrong_payload_holder(self):
        rig, _, _ = self.history()
        release = deepcopy(CASES["E04"]["input"]["events"][-1])
        release["data"]["holder"] = WORKER2
        self.refuses(rig, self.request(rig, event=release), "holder-mismatch")

    def test_stop_receipt_not_verified(self):
        rig, _, _ = self.history()
        release = deepcopy(CASES["E04"]["input"]["events"][-1])
        release["data"]["stop_receipt"] = "not-registered"
        self.refuses(rig, self.request(rig, event=release), "evidence-unverified")
        self.refuses(rig, self.request(rig, event=release), "evidence-unverified", transfer=True)

    def test_stale_relevant_store_revision(self):
        rig, receipt, _ = self.history()
        request = self.request(rig)
        rig.seed(replace(receipt, task=S, operation_id="other-op", allocation_id="other-allocation",
                         attempt="other-attempt", expected_event_id="other-attempt"))
        self.refuses(rig, request, "stale-admission-plan")

    def test_stale_board_even_if_old_observation_and_snapshot_agree(self):
        rig, _, events = self.history()
        request = self.request(rig)
        other = deepcopy(rig.chatless("other-task", task=S)[2])
        other["observed_source"] = {"created_at": "2026-12-10T10:01:00Z"}
        rig.set_events(events + [other])
        current = rig.snapshot()
        self.assertEqual(current.tasks[TASK], request[0].tasks[TASK])
        self.assertNotEqual(current.coverage[BOARD].frontier, request[0].coverage[BOARD].frontier)
        self.refuses(rig, request, "stale-admission-plan")

    def test_fresh_read_refuses_observer_bound_to_preview_invocation(self):
        rig, _, _ = self.history()
        snapshot, _, _, args = self.request(rig)
        self.assertTrue(snapshot.capacity[POOL].verified)
        # Deliberately keep the preview's observer with a new invocation.
        # This is the original fixture defect; production must still refuse.
        invocation = Invocation("fixture", rig.root, {})
        ports = rig.world.make_ports()
        observed = ports.capacity_observer.observe_capacity(
            invocation, POOL, snapshot.capacity[POOL].board_frontiers)
        self.assertFalse(observed.verified)
        self.assertIsNone(observed.store_identity)
        self.assertIn("observer invocation mismatch", observed.errors)
        # Renew the HB reader but deliberately keep the wrong observer in
        # the factory's fresh result, so the second capacity check still
        # independently refuses the original invocation-mismatch case.
        ports = replace(ports, fresh_factory=lambda inv: self.ports_for(
            rig, inv, wrong_observer=ports.capacity_observer))
        before = {p: path.read_bytes() for p, path in rig.store.paths.items()}
        sent = list(rig.sent)
        with rig.store.guard(TASK) as guard:
            with self.assertRaises(CapacityRefusal) as error:
                guard.verify_release(TASK, snapshot, (), **args,
                                     invocation=invocation, ports=ports)
        self.assertEqual(error.exception.code, "custody-coverage-unknown")
        self.assertIn("unverified relevant pool " + POOL, str(error.exception))
        self.assertEqual(rig.sent, sent)
        self.assertEqual({p: path.read_bytes() for p, path in rig.store.paths.items()}, before)

    def test_unknown_pool_coverage(self):
        rig, _, _ = self.history(disjoint=True)
        request = self.request(rig)
        snap = request[0]
        changed = replace(snap.capacity[OTHER_POOL], coverage="partial")
        self.refuses(rig, request, "custody-coverage-unknown",
                     snapshot=replace(snap, capacity={**snap.capacity, OTHER_POOL: changed}))

    def test_missing_relevant_board_frontier(self):
        rig, _, _ = self.history()
        request = self.request(rig)
        snap = request[0]
        changed = replace(snap.capacity[POOL], board_frontiers={})
        self.refuses(rig, request, "custody-coverage-unknown",
                     snapshot=replace(snap, capacity={**snap.capacity, POOL: changed}))

    def test_unknown_board_coverage(self):
        rig, _, _ = self.history()
        request = self.request(rig)
        snap = request[0]
        changed = replace(snap.coverage[BOARD], complete=False)
        self.refuses(rig, request, "custody-coverage-unknown",
                     snapshot=replace(snap, coverage={**snap.coverage, BOARD: changed}))

    def test_unresolved_writer(self):
        rig, _, events = self.history()
        progress = {"version": 1, "event_id": "unadmitted-progress", "kind": "progress",
            "run": RUN, "task": TASK, "attempt": "reserve-a1", "actor": HOLDER,
            "subject": HOLDER, "causes": ["block-b1"], "data": {"evidence_refs": ["observed-writer"],
                "resumes": "block-b1", "binding": "worker-1/g1"},
            "observed_source": {"created_at": "2026-12-10T09:11:00Z"}}
        rig.world.proofs = FakeProofs(extra=[progress])
        rig.set_events(events + [progress])
        request = self.request(rig)
        self.assertTrue(request[0].tasks[TASK].possible_writer)
        self.refuses(rig, request, "custody-coverage-unknown")

    def test_unresolved_worker_intent_on_other_pool(self):
        rig, receipt, _ = self.history(disjoint=True)
        rig.seed(replace(receipt, pool=OTHER_POOL, route="ember", operation_id="unknown-other-op",
                         allocation_id="unknown-other-allocation", attempt="unknown-other-attempt",
                         expected_event_id="unknown-other-attempt"))
        request = self.request(rig)
        self.assertFalse(request[0].tasks[TASK].possible_writer)
        self.refuses(rig, request, "custody-conflict")

    def test_missing_current_worker_receipt_even_though_stopped(self):
        rig = Rig(self)
        rig.set_events(deepcopy(CASES["E01"]["input"]["events"][:3]))
        request = self.request(rig)
        self.assertEqual(request[0].tasks[TASK].phase, "blocked")
        self.assertEqual(request[0].tasks[TASK].writer_charge, 0)
        self.refuses(rig, request, "custody-coverage-unknown")

    def test_unresolved_indexed_safe_send_intent(self):
        rig, _, _ = self.history(indexed=True)
        request = self.request(rig)
        self.assertFalse(request[0].tasks[TASK].possible_writer)
        self.refuses(rig, request, "custody-conflict")

    def test_invalid_lifecycle_already_released(self):
        rig, _, events = self.history()
        rig.set_events(events + [deepcopy(CASES["E04"]["input"]["events"][-1])])
        request = self.request(rig)
        self.assertEqual(request[0].tasks[TASK].phase, "released")
        self.refuses(rig, request, "custody-conflict")

    def test_invalid_transfer_of_removed_row(self):
        rig, _, _ = self.history(removed=True)
        self.refuses(rig, self.request(rig), "custody-conflict", transfer=True)

    def test_declared_move_guard_refuses_release(self):
        rig, _, _ = self.history()
        request = self.request(rig)
        ports = rig.world.make_ports()
        ports = replace(ports, rules={**ports.rules,
            "dispatch.move-authorized": lambda old, new, event: event.kind != "released"})
        self.refuses(rig, request, "move-refused", ports=ports)

    def test_registered_factory_renews_already_used_preview_ports(self):
        from unittest.mock import patch
        rig, _, events = self.history()
        # Exercise the actual named rule registration, not a second reader.
        # The manifest is the fixture's parsed manifest; the transport is
        # disposable and uses the real ConditionalBoardReader/HBPort.
        workspace = SimpleNamespace(root=rig.root, config=SimpleNamespace(
            dispatch=SimpleNamespace(manifest=SRC), board_type_extensions=EXTRA))
        initial_ports = rig.world.make_ports()
        readers = {rig.manifest.bindings[name]: RuleEntry(getattr(initial_ports, "read_" + name))
                   for name in ("cards", "actors", "boards", "authority", "proofs")}
        readers["fixture.owner"] = RuleEntry(lambda invocation: None)
        registry = bind_capacity_store(RuleRegistry(readers=readers), rig.store,
                                       name="fixture.capacity")
        transports = []
        def hb_factory():
            transport = NativeTransport(rig.world.native, rig.world.root, rig.world.fail_page)
            transports.append(transport)
            return boards.ConditionalBoardReader(transport, scope="fixture")
        with patch("otto.dispatch_ports.load_manifest", return_value=rig.manifest):
            registered = bind_dispatch_rules(workspace, registry, hb_reader=hb_factory)
        invocation = Invocation("fixture", rig.root, {}, workspace=workspace)
        values = registered.readers["dispatch.snapshot"].func(invocation).values
        snapshot, ports = values["snapshot"], values["dispatch_ports"]
        self.assertTrue(snapshot.capacity[POOL].verified)
        self.assertEqual(len(transports), 1)
        self.assertTrue(transports[0].calls)
        request = self.request(rig, snapshot=snapshot)
        # A different task changes the same relevant board's frontier,
        # without changing the held task or any capacity store.
        other = deepcopy(rig.chatless("later-board-event", task=S)[2])
        other["observed_source"] = {"created_at": "2026-12-10T10:01:00Z"}
        rig.set_events(events + [other])
        # Show the supplied old ports really are stale and memoized.
        memoized = read_dispatch(invocation, ports)
        self.assertEqual(memoized.coverage[BOARD].frontier, snapshot.coverage[BOARD].frontier)
        self.assertEqual(len(transports), 1)
        before = {p: path.read_bytes() for p, path in rig.store.paths.items()}
        sent = list(rig.sent)
        for transfer in (False, True):
            with self.subTest(transfer=transfer):
                with rig.store.guard(TASK) as guard:
                    with self.assertRaises(CapacityRefusal) as error:
                        self.verify(guard, rig, request, transfer=transfer,
                                    invocation=invocation, ports=ports)
                self.assertEqual(error.exception.code, "stale-admission-plan", str(error.exception))
                self.assertTrue(transports[-1].calls)
        self.assertEqual(len(transports), 3)
        self.assertEqual(rig.sent, sent)
        self.assertEqual({p: path.read_bytes() for p, path in rig.store.paths.items()}, before)
        self.assertIsNone(rig.store.safe_send.read(request[3]["spec"].operation_id))
        # Unchanged current coverage using the same real registered seam
        # can verify; only a newly observed frontier is accepted.
        current = registered.readers["dispatch.snapshot"].func(invocation).values
        self.assertNotEqual(current["snapshot"].coverage[BOARD].frontier,
                            snapshot.coverage[BOARD].frontier)
        self.assertTrue(current["snapshot"].capacity[POOL].verified)
        with rig.store.guard(TASK) as guard:
            self.verify(guard, rig, self.request(rig, snapshot=current["snapshot"]),
                        invocation=invocation, ports=current["dispatch_ports"])

    def test_release_intent_survives_restart_and_later_attempt_is_distinct(self):
        rig, receipt, events = self.history()
        request = self.request(rig)
        old, event, effect, args = request
        marker = args["spec"].operation_id
        before = {p: path.read_bytes() for p, path in rig.store.paths.items()}
        alternate = self.request(rig, operation="another-release-id")
        self.refuses(rig, alternate, "custody-identity")
        self.refuses(rig, alternate, "custody-identity", transfer=True)
        with rig.store.guard(TASK) as guard:
            self.verify(guard, rig, request)
            # Even the gap before safe-send has created its receipt is
            # an exclusive indexed intent, not absence.
            with self.assertRaises(CapacityRefusal):
                guard.observe_releases(TASK, rig.snapshot())
            with self.assertRaises(ValueError):
                effect.apply()
        self.assertEqual(rig.store.safe_send.read(marker).state, "attempted")
        self.assertEqual(rig.sent, [marker])
        rig.restart()
        held = rig.snapshot()
        self.assertEqual(held.tasks[TASK].attempt, "reserve-a1")
        with rig.store.guard(TASK) as guard:
            intents = guard.observe_releases(TASK, held)
            self.assertEqual(len(intents), 1)
            self.assertEqual(intents[0].operation_id, marker)
            self.assertFalse(intents[0].resolved)
        # Different marker and either public entry point cannot start a
        # second effect; the same-marker retry also remains reconciliation.
        self.refuses(rig, alternate, "custody-conflict")
        self.refuses(rig, alternate, "custody-conflict", transfer=True)
        self.refuses(rig, request, "custody-conflict")
        # A genuine resume-waiting state is otherwise eligible for the
        # common resume guard; the outstanding release must fence it.
        resume = deepcopy(CASES["E01"]["input"]["events"][3])
        rig.set_events(events + [resume])
        waiting = rig.snapshot()
        self.assertEqual(waiting.tasks[TASK].phase, "resume-waiting")
        with rig.store.guard(TASK) as guard:
            with self.assertRaises(CapacityRefusal) as error:
                guard.verify(TASK, waiting, (), resume=True)
            self.assertEqual(error.exception.code, "custody-conflict")
            self.assertIn("prior release/transfer intent", str(error.exception))
        self.assertEqual(rig.sent, [marker])
        self.assertEqual({p: path.read_bytes() for p, path in rig.store.paths.items()}, before)
        # Keep the observed resume request in history; reconcile the
        # original release's exact native body through the existing HB store.
        created = event["observed_source"]["created_at"]
        rig.world.native.append({"id": max(c["id"] for c in rig.world.native) + 1,
            "body": args["body"], "user": {"login": args["sender"].provider_author},
            "created_at": created, "updated_at": created})
        with rig.store.guard(TASK) as guard:
            # Board-visible release with unconfirmed HB receipt must still
            # fence an otherwise eligible new claim.
            released = rig.snapshot()
            self.assertEqual(released.tasks[TASK].phase, "released")
            with self.assertRaises(CapacityRefusal) as error:
                guard.verify(TASK, released, ())
            self.assertEqual(error.exception.code, "custody-conflict")
            effect.apply()
            self.assertTrue(guard.observe_releases(TASK, rig.snapshot())[0].resolved)
            guard.verify(TASK, rig.snapshot(), ())
        self.assertEqual(rig.sent, [marker])
        self.assertEqual(rig.store.safe_send.read(marker).state, "confirmed")
        # The next legitimate attempt has exactly the same base/head
        # values but a distinct canonical attempt and release identity.
        prepared = []
        original_prepare = rig.prepare
        def capture(board, msg, sender):
            prepared.append((boards.format_message(msg, extra_types=EXTRA), sender.provider_author))
            return original_prepare(board, msg, sender)
        rig.prepare = capture
        ids = OperationIds("later-allocation", "later-ticket", "later-attempt")
        result = rig.commit(rig.plan(), "later-claim", task=TASK, ids=ids)
        self.assertEqual(result.receipt.attempt, ids.event_id)
        self.assertEqual(len(prepared), 1)
        body, poster = prepared[0]
        created = "2026-12-10T10:01:00Z"
        rig.world.native.append({"id": max(c["id"] for c in rig.world.native) + 1,
            "body": body, "user": {"login": poster}, "created_at": created, "updated_at": created})
        second = deepcopy(CASES["E04"]["input"]["events"][-1])
        second["attempt"] = ids.event_id
        second["causes"] = [ids.event_id]
        second["data"]["stop_receipt"] = "later-stop"
        second["observed_source"]["created_at"] = "2026-12-10T10:02:00Z"
        rig.world.proofs = FakeProofs(extra=[second])
        newer = self.request(rig, event=second)
        self.assertEqual(newer[0].tasks[TASK].attempt, ids.event_id)
        self.assertNotEqual(newer[3]["spec"].operation_id, marker)
        self.assertEqual(newer[1]["data"]["branches"], event["data"]["branches"])
        self.visible_release(rig, newer, transfer=True)
        self.assertEqual(rig.sent.count(marker), 1)
        self.assertEqual(len(rig.sent), 3)

    def test_release_definite_no_effect_retries_only_original_checked_operation(self):
        rig, _, _ = self.history()
        request = self.request(rig)
        _, event, effect, args = request
        marker = args["spec"].operation_id
        rig.no_effect = True
        with rig.store.guard(TASK) as guard:
            self.verify(guard, rig, request)
            with self.assertRaises(ValueError):
                effect.apply()
        self.assertEqual(rig.store.safe_send.read(marker).state, "ready")
        rig.restart()
        with rig.store.guard(TASK) as guard:
            self.assertTrue(guard.observe_releases(TASK, rig.snapshot())[0].resolved)
        changed = deepcopy(event)
        changed["data"]["reason"] = "different release bytes"
        self.refuses(rig, self.request(rig, event=changed), "custody-conflict", transfer=True)
        self.assertEqual(rig.sent, [marker])
        rig.no_effect = False
        with rig.store.guard(TASK) as guard:
            self.verify(guard, rig, request)
            with self.assertRaises(ValueError):
                effect.apply()
            self.assertFalse(guard.observe_releases(TASK, rig.snapshot())[0].resolved)
            created = event["observed_source"]["created_at"]
            rig.world.native.append({"id": max(c["id"] for c in rig.world.native) + 1,
                "body": args["body"], "user": {"login": args["sender"].provider_author},
                "created_at": created, "updated_at": created})
            effect.apply()
            self.assertTrue(guard.observe_releases(TASK, rig.snapshot())[0].resolved)
        self.assertEqual(rig.sent, [marker, marker])
        self.assertEqual(rig.snapshot().tasks[TASK].phase, "released")

    def test_managed_chatless_inverse_link_required_but_historical_event_allowed(self):
        import sqlite3
        from contextlib import closing
        rig = Rig(self)
        pack = rig.chatless("inverse-link")
        with rig.store.guard(TASK) as guard:
            self.assertTrue(rig.register_chatless(guard, pack))
            with self.assertRaises(ValueError):
                pack[3].apply()
            created = "2026-12-10T10:00:00Z"
            rig.world.native = [{"id": 1001, "body": pack[5],
                "user": {"login": pack[1].sender.provider_author}, "created_at": created,
                "updated_at": created}]
            pack[3].apply()
            self.assertTrue(guard.observe_chatless(TASK, rig.snapshot())[0].resolved)
        attempt = pack[2]["event_id"]
        release = {"version": 1, "event_id": "release-inverse-link", "kind": "released",
            "run": RUN, "task": TASK, "attempt": attempt, "actor": DISPATCHER.ref,
            "subject": ORCH, "causes": [attempt], "data": {"holder": ORCH,
                "reason": "role released", "branches": [{"repository": "fixture/one",
                    "branch": None, "head": None}], "notes": [],
                "stop_receipt": "fixture-inverse-link-stop"},
            "observed_source": {"created_at": "2026-12-10T10:01:00Z"}}
        rig.world.proofs = FakeProofs(extra=[release])
        request = self.request(rig, event=release)
        self.assertEqual(request[0].tasks[TASK].phase, "chatless")
        # Lose only the exact managed link, not the anchored database file
        # or its confirmed safe-send receipt.
        with closing(sqlite3.connect(rig.store.index)) as db:
            with db:
                db.execute("DELETE FROM task_operations WHERE operation_id=?", (pack[4].operation_id,))
        rig.restart()
        self.assertEqual(rig.store.safe_send.read(pack[4].operation_id).state, "confirmed")
        self.assertEqual(rig.snapshot().tasks[TASK].attempt, attempt)
        self.refuses(rig, request, "custody-coverage-unknown")
        self.refuses(rig, request, "custody-coverage-unknown", transfer=True)
        # Restore the original fixture linkage, not a fabricated receipt,
        # and the very same held attempt can be released normally.
        with closing(sqlite3.connect(rig.store.index)) as db:
            with db:
                db.execute("INSERT INTO task_operations VALUES (?, ?, ?)",
                           (rig.store.binding.workspace, TASK, pack[4].operation_id))
        self.visible_release(rig, request)
        # Historical external reservation deliberately has no managed
        # namespace and no journal row. It needs real board/proof evidence,
        # not a retroactively invented safe-send reservation.
        external = Rig(self)
        historical = deepcopy(pack[2])
        historical["event_id"] = historical["attempt"] = "historical-role-attempt"
        historical["data"]["operation_id"] = "historical-role-attempt"
        historical["observed_source"] = {"created_at": "2026-12-10T10:00:00Z"}
        external.set_events([historical])
        external_release = deepcopy(release)
        external_release["attempt"] = "historical-role-attempt"
        external_release["causes"] = ["historical-role-attempt"]
        external.world.proofs = FakeProofs(extra=[external_release])
        external_request = self.request(external, event=external_release)
        self.assertEqual(external_request[0].tasks[TASK].phase, "chatless")
        self.visible_release(external, external_request)
        self.assertIsNone(external.store.safe_send.read("message_id: historical-role-attempt"))

    def test_release_request_bytes_must_match_prepared_effect(self):
        rig, _, _ = self.history()
        request = self.request(rig)
        changed = deepcopy(request[3]["payload"])
        changed["data"]["reason"] = "different reason"
        self.refuses(rig, request, "custody-identity", payload=changed)


class FakePromotionVenue:
    """Trusted fixture ref effects/readbacks; no network or production ref."""

    def __init__(self, targets):
        self.targets = {t.repository: t for t in targets}
        self.heads = {t.repository: t.expected_head for t in targets}
        self.unknown = set()
        self.applied = []

    def readback(self, invocation, target, event_id):
        if self.targets.get(target.repository) != target or target.repository in self.unknown:
            return None
        current = self.heads[target.repository]
        if current == target.head:
            outcome = "confirmed"
        elif current == target.expected_head:
            outcome = "no-effect"  # fixture proves no pending writer
        else:
            return None
        return ConfirmedResult(target.operation_id(event_id), target.payload_digest(event_id),
                               target.target_identity, target.result_values(outcome),
                               "fixture-ref-readback:" + target.repository)

    def effect(self, target, event_id, *, lose=False):
        def needed():
            return self.heads[target.repository] != target.head
        def apply():
            if self.heads[target.repository] != target.expected_head:
                raise ValueError("fixture expected ref changed")
            self.applied.append(target.operation_id(event_id))
            if lose:
                self.unknown.add(target.repository)
                raise ValueError("fixture promotion outcome unknown")
            self.heads[target.repository] = target.head
            return target.target_identity
        return Effect("fixture forward ref " + target.repository, "change", needed, apply)


class AcceptanceGuardCases(unittest.TestCase):
    """Additive held acceptance/closure proof with real custody and HB stores."""

    ports_for = HeldCustodyGuardCases.ports_for

    def setup_acceptance(self, *, multi=False):
        repos = ("fixture/one", "fixture/two") if multi else ("fixture/one",)
        rig = Rig(self, cards=[card(repos=repos), card(S, row_order=1)],
                  raw=raw_manifest(multi=multi))
        events = deepcopy(CASES["E03"]["input"]["events"][:3])
        if multi:
            second = deepcopy(events[-1]["data"]["repositories"][0])
            second.update(repository="fixture/two", head="d" * 40, base="e" * 40, run="two-run")
            events[-1]["data"]["repositories"].append(second)
        receipt = capacity_receipt(CASES["A08"]["input"]["cap_one_trace"]["durable_commit"],
                                   outcome="unknown", attempt="reserve-a1")
        rig.seed(receipt)
        rig.world.proofs = FakeProofs(extra=events)
        rig.set_events(events)
        snapshot = rig.snapshot()
        self.assertEqual(snapshot.tasks[TASK].phase, "proof")
        self.assertEqual(snapshot.tasks[TASK].attempt, "reserve-a1")
        targets = [PromotionTarget("fixture/one", "project/alpha", BASE, "c" * 40)]
        if multi:
            targets.append(PromotionTarget("fixture/two", "project/alpha", "e" * 40, "f" * 40))
        venue = FakePromotionVenue(targets)
        event = deepcopy(CASES["E03"]["input"]["events"][-1])
        event["event_id"] = acceptance_event_id(snapshot.scope.workspace, RUN, TASK, event["attempt"])
        event["data"]["head"] = targets[0].head
        event["data"]["repositories"] = [{"repository": t.repository, "branch": t.branch, "head": t.head}
                                          for t in targets]
        request = self.request(rig, event, venue, tuple(targets), snapshot=snapshot)
        return rig, request, venue, receipt, events

    def request(self, rig, event, venue, targets, *, snapshot=None):
        snapshot = snapshot or rig.snapshot()
        event = deepcopy(event)
        payload = {k: v for k, v in event.items() if k != "observed_source"}
        binding = rig.post_binding(snapshot, actor_key(event["subject"]))
        effect, spec, body = checked_post_spec(binding, "MERGED", payload, reply_to="proof-p2")
        args = dict(holder=actor_key(event["subject"]), attempt=event["attempt"],
                    payload=payload, spec=spec, body=body, board=binding.board, sender=binding.sender,
                    promotions=targets, readback=venue.readback)
        return snapshot, event, effect, args

    def verify(self, guard, rig, request, *, snapshot=None, pools=(), ports=None,
               invocation=None, **changes):
        old, _, _, args = request
        invocation = invocation if invocation is not None else Invocation("fixture", rig.root, {})
        ports = ports if ports is not None else self.ports_for(rig, invocation)
        return guard.verify_acceptance(TASK, snapshot or old, pools, **{**args, **changes},
                                       invocation=invocation, ports=ports)

    def refuses(self, rig, request, code, **changes):
        before = {p: path.read_bytes() for p, path in rig.store.paths.items()}
        sent = list(rig.sent)
        with rig.store.guard(TASK) as guard:
            with self.assertRaises(CapacityRefusal) as error:
                self.verify(guard, rig, request, **changes)
        self.assertEqual(error.exception.code, code, str(error.exception))
        self.assertEqual(rig.sent, sent)
        self.assertEqual({p: path.read_bytes() for p, path in rig.store.paths.items()}, before)

    def observe(self, guard, rig, snapshot=None):
        inv = Invocation("fixture", rig.root, {})
        return guard.observe_acceptances(TASK, snapshot or rig.snapshot(), invocation=inv,
                                         ports=self.ports_for(rig, inv))

    def assert_held(self, rig):
        state = rig.snapshot().tasks[TASK]
        self.assertEqual(state.lifecycle, "open")
        self.assertEqual(state.phase, "proof")
        self.assertEqual(state.holder, actor_key(HOLDER))
        self.assertEqual(state.attempt, "reserve-a1")

    def assert_release_refused(self, rig):
        request = HeldCustodyGuardCases.request(self, rig)
        inv = Invocation("fixture", rig.root, {})
        with rig.store.guard(TASK) as guard:
            for method in (guard.verify_release, guard.verify_transfer):
                with self.assertRaises(CapacityRefusal) as error:
                    method(TASK, request[0], (), **request[3], invocation=inv,
                           ports=self.ports_for(rig, inv))
                self.assertEqual(error.exception.code, "custody-conflict")
                self.assertIn("prior acceptance/closure intent", str(error.exception))

    def apply_promotion(self, guard, rig, request, venue, repo, *, lose=False):
        intent = self.verify(guard, rig, request, promote=repo)
        target = venue.targets[repo]
        self.assertEqual(intent.promotion_to_apply, target)
        self.assertFalse(intent.closure_to_post)
        self.assertIn(repo, intent.record["started"])
        # The workspace owns all-effect preflight and the idempotent exact
        # expected-ref effect. The shared guard does not implement Git writes.
        effect = venue.effect(target, request[1]["event_id"], lose=lose)
        self.assertTrue(effect.needed())
        if lose:
            with self.assertRaises(ValueError):
                effect.apply()
        else:
            effect.apply()

    def visible_merged(self, rig, request):
        _, event, _, args = request
        created = event["observed_source"]["created_at"]
        rig.world.native.append({"id": max(c["id"] for c in rig.world.native) + 1,
            "body": args["body"], "user": {"login": args["sender"].provider_author},
            "created_at": created, "updated_at": created})

    def test_exact_held_proof_acceptance_registers_intent_without_ending_custody(self):
        rig, request, venue, _, _ = self.setup_acceptance()
        before = {p: path.read_bytes() for p, path in rig.store.paths.items()}
        with rig.store.guard(TASK) as guard:
            intent = self.verify(guard, rig, request)
            self.assertEqual(intent.operation_id, request[3]["spec"].operation_id)
            self.assertEqual(intent.record["holder"], actor_key(HOLDER).ref)
            self.assertEqual(intent.record["attempt"], "reserve-a1")
            self.assertEqual(intent.record["proof"]["event_id"], "proof-p2")
            self.assertFalse(intent.resolved)
            self.assertFalse(intent.closure_to_post)
            self.assertIsNone(intent.promotion_to_apply)
            self.assertFalse(intent.record["closing"])
            self.assertIsNone(intent.receipt)
            self.assertEqual(self.observe(guard, rig), (intent,))
        self.assert_held(rig)
        self.assertEqual(rig.sent, [])
        self.assertEqual(venue.applied, [])
        self.assertEqual({p: path.read_bytes() for p, path in rig.store.paths.items()}, before)
        self.assert_release_refused(rig)

    def test_acceptance_wrong_holder(self):
        rig, request, _, _, _ = self.setup_acceptance()
        self.refuses(rig, request, "holder-mismatch", holder=actor_key(WORKER2))

    def test_acceptance_wrong_attempt(self):
        rig, request, _, _, _ = self.setup_acceptance()
        self.refuses(rig, request, "stale-attempt", attempt="wrong-attempt")

    def test_acceptance_stale_store_revision(self):
        rig, request, _, receipt, _ = self.setup_acceptance()
        rig.seed(replace(receipt, task=S, operation_id="other-acceptance-op",
                         allocation_id="other-acceptance-allocation", attempt="other-attempt",
                         expected_event_id="other-attempt"))
        self.refuses(rig, request, "stale-admission-plan")

    def test_acceptance_unknown_pool_coverage(self):
        rig, request, _, _, _ = self.setup_acceptance()
        snap = request[0]
        changed = replace(snap.capacity[POOL], coverage="partial")
        self.refuses(rig, request, "custody-coverage-unknown",
                     snapshot=replace(snap, capacity={**snap.capacity, POOL: changed}))

    def test_acceptance_unknown_board_coverage(self):
        rig, request, _, _, _ = self.setup_acceptance()
        snap = request[0]
        changed = replace(snap.coverage[BOARD], complete=False)
        self.refuses(rig, request, "custody-coverage-unknown",
                     snapshot=replace(snap, coverage={**snap.coverage, BOARD: changed}))

    def test_acceptance_revalidates_previously_used_ports_under_guard(self):
        rig, request, _, _, events = self.setup_acceptance()
        inv = Invocation("fixture", rig.root, {})
        ports = self.ports_for(rig, inv)
        preview = read_dispatch(inv, ports)
        self.assertEqual(preview, request[0])
        other = deepcopy(rig.chatless("later-acceptance-board-event", task=S)[2])
        other["observed_source"] = {"created_at": "2026-12-10T09:30:00Z"}
        rig.set_events(events + [other])
        # These exact old ports really still see their old memoized board.
        self.assertEqual(read_dispatch(inv, ports).coverage[BOARD].frontier,
                         preview.coverage[BOARD].frontier)
        self.assertNotEqual(rig.snapshot().coverage[BOARD].frontier, preview.coverage[BOARD].frontier)
        self.refuses(rig, request, "stale-admission-plan", ports=ports, invocation=inv)

    def test_acceptance_unresolved_worker_receipt(self):
        rig, request, _, receipt, _ = self.setup_acceptance()
        rig.seed(replace(receipt, operation_id="unknown-accept-op", allocation_id="unknown-accept-allocation",
                         attempt="unknown-accept-attempt", expected_event_id="unknown-accept-attempt"))
        self.refuses(rig, request, "custody-conflict", snapshot=rig.snapshot())
        self.assert_held(rig)

    def test_acceptance_refuses_an_unverified_promotion_readback(self):
        rig, request, venue, _, _ = self.setup_acceptance()
        def wrong(inv, target, event_id):
            receipt = venue.readback(inv, target, event_id)
            return replace(receipt, payload_digest="different-payload")
        self.refuses(rig, request, "custody-coverage-unknown", readback=wrong)
        self.refuses(rig, request, "custody-conflict", readback=lambda *args: None)
        with rig.store.guard(TASK) as guard:
            self.assertEqual(self.observe(guard, rig), ())
        self.assert_held(rig)

    def test_acceptance_merging_post_unknown_survives_restart_and_reconciles_exactly_once(self):
        rig, request, venue, _, _ = self.setup_acceptance()
        _, event, effect, args = request
        marker = args["spec"].operation_id
        before = {p: path.read_bytes() for p, path in rig.store.paths.items()}
        with rig.store.guard(TASK) as guard:
            self.verify(guard, rig, request)
            self.apply_promotion(guard, rig, request, venue, "fixture/one")
            closure = self.verify(guard, rig, request, close=True)
            self.assertTrue(closure.closure_to_post)
            self.assertFalse(closure.resolved)
            self.assertEqual(set(closure.record["confirmed"]), {"fixture/one"})
            self.assertTrue(closure.record["closing"])
            self.assertIsNone(self.observe(guard, rig)[0].receipt)
            self.assert_held(rig)
            # Even the gap before the journal's first POST is exclusive.
            with self.assertRaises(CapacityRefusal) as error:
                self.verify(guard, rig, request, close=True)
            self.assertEqual(error.exception.code, "custody-conflict")
            with self.assertRaises(ValueError):
                effect.apply()
        self.assertEqual(rig.store.safe_send.read(marker).state, "attempted")
        self.assertEqual(rig.sent, [marker])
        rig.restart()
        self.assert_held(rig)
        with rig.store.guard(TASK) as guard:
            observed = self.observe(guard, rig)[0]
            self.assertFalse(observed.resolved)
            self.assertTrue(observed.record["closing"])
            self.assertEqual(observed.receipt.state, "attempted")
        self.refuses(rig, request, "custody-conflict", close=True)
        changed = deepcopy(event)
        changed["event_id"] = "unrelated-merged-marker"
        self.refuses(rig, self.request(rig, changed, venue, args["promotions"]), "custody-identity", close=True)
        self.assert_release_refused(rig)
        self.assertEqual(rig.sent, [marker])
        self.assertEqual(len(venue.applied), 1)
        self.assertEqual({p: path.read_bytes() for p, path in rig.store.paths.items()}, before)

        # Real shared reader observes the original exact event; even if its
        # terminal projection is visible, the guard's acceptance fence is
        # unresolved until HB confirms the original native receipt.
        old_held = rig.snapshot()
        self.visible_merged(rig, request)
        with rig.store.guard(TASK) as guard:
            with self.assertRaises(CapacityRefusal) as stale:
                self.observe(guard, rig, old_held)
            self.assertEqual(stale.exception.code, "stale-admission-plan")
            visible = rig.snapshot()
            self.assertEqual(visible.tasks[TASK].lifecycle, "done")
            self.assertFalse(self.observe(guard, rig, visible)[0].resolved)
            with self.assertRaises(CapacityRefusal):
                guard.verify(TASK, visible, ())
            effect.apply()  # exact readback, not a second first POST
            confirmed = self.observe(guard, rig)[0]
            self.assertTrue(confirmed.resolved)
            self.assertEqual(confirmed.receipt.state, "confirmed")
        self.assertEqual(rig.sent, [marker])
        self.assertEqual(rig.snapshot().tasks[TASK].lifecycle, "done")
        self.assertIsNone(rig.snapshot().tasks[TASK].holder)
        self.assertEqual({p: path.read_bytes() for p, path in rig.store.paths.items()}, before)

    def test_partial_multi_repo_promotion_keeps_custody_until_last_exact_result(self):
        rig, request, venue, _, events = self.setup_acceptance(multi=True)
        _, event, effect, args = request
        marker = args["spec"].operation_id
        targets = args["promotions"]
        before = {p: path.read_bytes() for p, path in rig.store.paths.items()}
        with rig.store.guard(TASK) as guard:
            initial = self.verify(guard, rig, request)
            self.assertEqual(len(initial.record["promotions"]), 2)
            self.apply_promotion(guard, rig, request, venue, "fixture/one")
            self.apply_promotion(guard, rig, request, venue, "fixture/two", lose=True)
        self.assertEqual(venue.heads["fixture/one"], targets[0].head)
        self.assertEqual(venue.heads["fixture/two"], targets[1].expected_head)
        self.assertEqual(rig.sent, [])
        rig.restart()
        self.assert_held(rig)
        with rig.store.guard(TASK) as guard:
            partial = self.observe(guard, rig)[0]
            self.assertEqual(set(partial.record["confirmed"]), {"fixture/one"})
            self.assertEqual(set(partial.record["started"]), {"fixture/one", "fixture/two"})
            self.assertFalse(partial.record["closing"])
            self.assertFalse(partial.resolved)
            self.assertIsNone(partial.receipt)
        self.refuses(rig, request, "custody-conflict", close=True)
        self.refuses(rig, request, "custody-conflict", promote="fixture/two")
        self.assert_release_refused(rig)
        # The fixture proves definitive no-effect for the second original
        # operation; it is now safe to retry that same expected-head effect.
        venue.unknown.remove("fixture/two")
        self.refuses(rig, request, "custody-conflict", close=True)
        changed = (targets[0], replace(targets[1], head="9" * 40))
        changed_event = deepcopy(event)
        changed_event["data"]["repositories"][1]["head"] = changed[1].head
        self.refuses(rig, self.request(rig, changed_event, venue, changed), "custody-conflict")
        with rig.store.guard(TASK) as guard:
            # Previously confirmed repo is a no-op, not another ref update.
            confirmed_first = self.verify(guard, rig, request, promote="fixture/one")
            self.assertIsNone(confirmed_first.promotion_to_apply)
            self.apply_promotion(guard, rig, request, venue, "fixture/two")
            ready = self.verify(guard, rig, request, close=True)
            self.assertEqual(set(ready.record["confirmed"]), {"fixture/one", "fixture/two"})
            self.assertTrue(ready.closure_to_post)
            self.assertFalse(ready.resolved)
            self.assert_held(rig)
            self.assertEqual(rig.sent, [])
            with self.assertRaises(ValueError):
                effect.apply()
            self.visible_merged(rig, request)
            effect.apply()
            self.assertTrue(self.observe(guard, rig)[0].resolved)
        self.assertEqual(venue.applied, [targets[0].operation_id(event["event_id"]),
                                       targets[1].operation_id(event["event_id"]),
                                       targets[1].operation_id(event["event_id"])])
        self.assertEqual(rig.sent, [marker])
        self.assertEqual(rig.snapshot().tasks[TASK].lifecycle, "done")
        self.assertEqual({p: path.read_bytes() for p, path in rig.store.paths.items()}, before)

    def test_acceptance_intent_blocks_resume_in_its_own_current_history(self):
        rig, request, venue, _, events = self.setup_acceptance()
        with rig.store.guard(TASK) as guard:
            self.verify(guard, rig, request)
            self.apply_promotion(guard, rig, request, venue, "fixture/one", lose=True)
        rig.restart()
        resume = deepcopy(CASES["E01"]["input"]["events"][3])
        resume["causes"] = ["proof-p2"]
        resume["data"]["stop_cause"] = "proof-p2"
        resume["observed_source"]["created_at"] = "2026-12-10T09:25:00Z"
        rig.set_events(events + [resume])
        waiting = rig.snapshot()
        self.assertEqual(waiting.tasks[TASK].phase, "resume-waiting")
        with rig.store.guard(TASK) as guard:
            with self.assertRaises(CapacityRefusal) as error:
                guard.verify(TASK, waiting, (), resume=True)
            self.assertEqual(error.exception.code, "custody-conflict")
            self.assertIn("prior acceptance/closure intent", str(error.exception))
        self.assertEqual(rig.sent, [])

    def test_acceptance_missing_durable_link_is_unknown_not_free_custody(self):
        import sqlite3
        from contextlib import closing
        rig, request, venue, _, _ = self.setup_acceptance()
        with rig.store.guard(TASK) as guard:
            self.verify(guard, rig, request)
            self.apply_promotion(guard, rig, request, venue, "fixture/one", lose=True)
        marker = request[3]["spec"].operation_id
        # The index inode remains valid; only the inverse link is lost.
        with closing(sqlite3.connect(rig.store.index)) as db:
            with db:
                db.execute("DELETE FROM task_operations WHERE operation_id=?", (marker,))
        rig.restart()
        self.assertIsNone(rig.store.safe_send.read(marker))
        self.refuses(rig, request, "custody-coverage-unknown")
        with rig.store.guard(TASK) as guard:
            with self.assertRaises(CapacityRefusal) as error:
                self.observe(guard, rig)
            self.assertEqual(error.exception.code, "custody-coverage-unknown")
        self.assert_held(rig)
        self.assertEqual(rig.sent, [])

    def test_acceptance_requires_registered_terminal_closure_evidence(self):
        rig, request, venue, _, events = self.setup_acceptance()
        _, event, _, args = request
        changed = deepcopy(event)
        changed["data"]["verified_closure_receipt"] = "unverified-closure"
        request = self.request(rig, changed, venue, args["promotions"])
        with rig.store.guard(TASK) as guard:
            self.verify(guard, rig, request)
            self.apply_promotion(guard, rig, request, venue, "fixture/one")
            with self.assertRaises(CapacityRefusal) as error:
                self.verify(guard, rig, request, close=True)
            self.assertEqual(error.exception.code, "closure-unverified")
            self.assertFalse(self.observe(guard, rig)[0].record["closing"])
        self.assert_held(rig)
        self.assertEqual(rig.sent, [])


class RecoveryHBTransport(FakeHBTransport):
    """External fixture provider: actual sent bytes survive loss of caller."""

    def send(self, spec, attempt_id, payload, credentials, *, follow_redirects):
        result = super().send(spec, attempt_id, payload, credentials,
                              follow_redirects=follow_redirects)
        if isinstance(result, NotSent):
            return result
        # The provider has accepted this actual request, but the response is
        # lost and the comment is not yet visible to the board reader.
        path = self.rig.root / "fixture-provider-pending.json"
        if path.exists():
            raise AssertionError("second first POST to fixture provider")
        body = json.loads(payload)["body"]
        if body != self.body or content_digest(payload) != spec.content_digest:
            raise AssertionError("provider received different request bytes")
        created = "2026-12-10T09:40:00Z"
        native = {"id": max(c["id"] for c in self.rig.world.native) + 1,
                  "body": body, "user": {"login": spec.destination.poster},
                  "created_at": created, "updated_at": created}
        path.write_text(json.dumps(native), encoding="utf-8")
        return None


class AcceptanceRequestRecoveryCases(unittest.TestCase):
    """Recover from the durable plan, not a pre-restart request closure."""

    setup_acceptance = AcceptanceGuardCases.setup_acceptance
    request = AcceptanceGuardCases.request
    ports_for = AcceptanceGuardCases.ports_for
    verify = AcceptanceGuardCases.verify
    apply_promotion = AcceptanceGuardCases.apply_promotion
    assert_held = AcceptanceGuardCases.assert_held
    assert_release_refused = AcceptanceGuardCases.assert_release_refused

    def prepare_post(self, rig, board, msg, sender):
        # The same public checked HB preparation shape as Rig.prepare.
        # The external fake provider independently retains the bytes that
        # were actually sent, not bytes reconstructed by the recovering caller.
        body = boards.format_message(msg, extra_types=EXTRA)
        marker = "message_id: " + msg.message_id
        request = json.dumps({"body": body}, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True).encode("ascii")
        repo, poster = board.repository.lower(), sender.provider_author.lower()
        spec = SendSpec(marker, repo, marker,
                        Destination("github", f"/repos/{repo}/issues/{board.root_issue}/comments",
                                    poster, poster), content_digest(request), marker)
        return safe_send(spec, request, store=rig.store.safe_send,
                         transport=RecoveryHBTransport(rig, body),
                         authorize_send=lambda actual, data: actual == spec and data == request,
                         authorize_lookup=lambda actual, _: actual == spec,
                         credentials=lambda destination: Credentials(destination))

    def recovery_ports(self, rig, invocation):
        ports = self.ports_for(rig, invocation)
        return replace(ports,
                       prepare_board_post=lambda board, message, sender:
                           self.prepare_post(rig, board, message, sender),
                       fresh_factory=lambda inv: self.recovery_ports(rig, inv))

    def stage(self, *, sent=False):
        """End the original caller's lifetime; return no request/effect/args.

        Keep only fake external provider/ref state and one-way hash oracles.
        The fresh caller must recover the request from the guard's store.
        """
        rig, default, venue, _, _ = self.setup_acceptance(multi=True)
        snapshot, event, _, default_args = default
        invocation = Invocation("fixture-original", rig.root, {})
        ports = self.recovery_ports(rig, invocation)
        sender = next(a for a in snapshot.actors if a.key == DISPATCHER)
        receiver = next(a for a in snapshot.actors if a.key == actor_key(ORCH))
        proof = snapshot.tasks[TASK].proof
        native = proof.evidence.native
        # Non-default valid envelope: another bound recipient, native
        # proof permalink as reply-to, and explicit typed causal references.
        payload = deepcopy(default_args["payload"])
        payload["causes"] = [{"repository": native.repository, "issue": native.issue,
                              "comment": native.comment}, "reserve-a1"]
        reply = f"https://github.com/{native.repository}/issues/{native.issue}#issuecomment-{native.comment}"
        effect, spec, body = checked_post_spec(
            PostBinding(ports, rig.world.binding, sender, receiver), "MERGED", payload,
            reply_to=reply)
        args = {**default_args, "payload": payload, "spec": spec, "body": body,
                "sender": sender}
        original = (snapshot, event, effect, args)
        oracle = {"body_digest": content_digest(body.encode("utf-8")),
                  "spec_digest": spec.binding_digest, "content_digest": spec.content_digest,
                  "operation_id": spec.operation_id}
        self.assertNotEqual(body, default_args["body"])
        with rig.store.guard(TASK) as guard:
            self.verify(guard, rig, original, ports=ports, invocation=invocation)
            self.apply_promotion(guard, rig, original, venue, "fixture/one")
            partial = self.verify(guard, rig, original)
            self.assertEqual(set(partial.record["confirmed"]), {"fixture/one"})
            self.assertIsNone(partial.receipt)
            self.assertFalse(partial.closure_to_post)
            if sent:
                self.apply_promotion(guard, rig, original, venue, "fixture/two")
                ready = self.verify(guard, rig, original, close=True)
                self.assertTrue(ready.closure_to_post)
                self.assertEqual(set(ready.record["confirmed"]), {"fixture/one", "fixture/two"})
                with self.assertRaises(ValueError):
                    effect.apply()
                self.assertEqual(rig.store.safe_send.read(spec.operation_id).state, "attempted")
            else:
                self.assertIsNone(rig.store.safe_send.read(spec.operation_id))
        self.assert_held(rig)
        # No request/body, payload, effect, port or invocation escapes this
        # frame. Even the old fixture's cached observer is discarded.
        rig.world.capacity = None
        rig.world.transport = None
        return rig, venue, oracle

    def new_caller(self, rig):
        rig.restart()
        invocation = Invocation("fixture-restarted", rig.root, {})
        ports = self.recovery_ports(rig, invocation)
        return invocation, ports, read_dispatch(invocation, ports)

    def recover(self, guard, invocation, ports, snapshot):
        # Attempt comes from the authoritative current reservation, not the
        # old caller or an oracle containing a reconstruction recipe.
        attempt = snapshot.tasks[TASK].reservation.attempt
        return guard.recover_acceptance(TASK, snapshot, attempt=attempt,
                                       invocation=invocation, ports=ports)

    def assert_exact(self, recovered, oracle):
        self.assertEqual(recovered.intent.operation_id, oracle["operation_id"])
        self.assertEqual(content_digest(recovered.body.encode("utf-8")), oracle["body_digest"])
        self.assertEqual(recovered.spec.binding_digest, oracle["spec_digest"])
        self.assertEqual(recovered.spec.content_digest, oracle["content_digest"])
        self.assertEqual(recovered.spec.operation_id, oracle["operation_id"])
        self.assertEqual(boards.format_message(recovered.message, extra_types=EXTRA), recovered.body)
        self.assertEqual(recovered.message.to_role, "orchestrator")
        self.assertEqual(recovered.message.to_session, actor_key(ORCH).session_ref)
        self.assertTrue(recovered.message.reply_to.endswith("#issuecomment-1003"))
        self.assertEqual(recovered.payload["causes"][0]["comment"], 1003)
        self.assertEqual(recovered.payload["causes"][1], "reserve-a1")
        self.assertEqual(recovered.sender.key, DISPATCHER)
        self.assertEqual(recovered.holder, actor_key(HOLDER))
        self.assertIsNone(recovered.intent.promotion_to_apply)
        self.assertFalse(recovered.intent.closure_to_post)

    def recovered_args(self, recovered, venue):
        # Build everything the verifier needs from the guarded request and
        # fresh trusted ref readback; the old request is not an input.
        return dict(holder=recovered.holder, attempt=recovered.payload["attempt"],
                    payload=recovered.payload, spec=recovered.spec, body=recovered.body,
                    board=recovered.board, sender=recovered.sender,
                    promotions=recovered.promotions, readback=venue.readback)

    def reveal_provider(self, rig):
        path = rig.root / "fixture-provider-pending.json"
        native = json.loads(path.read_text(encoding="utf-8"))
        rig.world.native.append(native)
        return native

    def test_partial_promotion_recovers_nondefault_exact_request_without_caller_memory(self):
        rig, venue, oracle = self.stage()
        self.assertEqual(rig.sent, [])
        self.assertEqual(len(venue.applied), 1)
        invocation, ports, snapshot = self.new_caller(rig)
        with rig.store.guard(TASK) as guard:
            recovered = self.recover(guard, invocation, ports, snapshot)
            self.assert_exact(recovered, oracle)
            self.assertEqual(set(recovered.intent.record["confirmed"]), {"fixture/one"})
            self.assertIsNone(recovered.intent.receipt)
            self.assertFalse(recovered.intent.resolved)
            args = self.recovered_args(recovered, venue)
            effect = ports.prepare_board_post(recovered.board, recovered.message, recovered.sender)
            self.assertTrue(effect.needed())
            # The recovered request is not a permission; the exact shared
            # guard must revalidate all readbacks before any next effect.
            first = guard.verify_acceptance(TASK, snapshot, (), **args, invocation=invocation,
                                            ports=ports, promote="fixture/one")
            self.assertIsNone(first.promotion_to_apply)
            self.assertEqual(len(venue.applied), 1)
            with self.assertRaises(CapacityRefusal) as error:
                guard.verify_acceptance(TASK, snapshot, (), **args, invocation=invocation,
                                        ports=ports, close=True)
            self.assertEqual(error.exception.code, "custody-conflict")
            self.assert_held(rig)
            self.assertEqual(rig.sent, [])
            second = guard.verify_acceptance(TASK, snapshot, (), **args, invocation=invocation,
                                             ports=ports, promote="fixture/two")
            self.assertEqual(second.promotion_to_apply.repository, "fixture/two")
            venue.effect(second.promotion_to_apply, recovered.payload["event_id"]).apply()
            ready = guard.verify_acceptance(TASK, snapshot, (), **args, invocation=invocation,
                                            ports=ports, close=True)
            self.assertTrue(ready.closure_to_post)
            self.assertEqual(set(ready.record["confirmed"]), {"fixture/one", "fixture/two"})
            self.assert_held(rig)
            with self.assertRaises(ValueError):
                effect.apply()
            self.assertEqual(rig.store.safe_send.read(recovered.spec.operation_id).spec, recovered.spec)
            native = self.reveal_provider(rig)
            self.assertEqual(native["body"], recovered.body)
            effect.apply()
            final = guard.observe_acceptances(TASK, rig.snapshot(), invocation=invocation, ports=ports)[0]
            self.assertTrue(final.resolved)
            self.assertEqual(final.receipt.confirmation.provider_id, str(native["id"]))
        self.assertEqual(len(venue.applied), 2)
        self.assertEqual(len(set(venue.applied)), 2)
        self.assertEqual(rig.sent, [oracle["operation_id"]])
        self.assertEqual(rig.snapshot().tasks[TASK].lifecycle, "done")

    def test_lost_post_recovered_request_reconciles_original_provider_bytes_after_restart(self):
        rig, venue, oracle = self.stage(sent=True)
        self.assertEqual(rig.sent, [oracle["operation_id"]])
        self.assertEqual(len(venue.applied), 2)
        invocation, ports, snapshot = self.new_caller(rig)
        with rig.store.guard(TASK) as guard:
            recovered = self.recover(guard, invocation, ports, snapshot)
            self.assert_exact(recovered, oracle)
            self.assertTrue(recovered.intent.record["closing"])
            self.assertFalse(recovered.intent.resolved)
            self.assertEqual(recovered.intent.receipt.state, "attempted")
            self.assertEqual(recovered.intent.receipt.spec, recovered.spec)
            args = self.recovered_args(recovered, venue)
            for effect_request in ({"close": True}, {"promote": "fixture/one"}):
                with self.assertRaises(CapacityRefusal) as error:
                    guard.verify_acceptance(TASK, snapshot, (), **args, invocation=invocation,
                                            ports=ports, **effect_request)
                self.assertEqual(error.exception.code, "custody-conflict")
            # Rebuild an entirely new checked effect; existing attempted
            # safe-send receipt permits lookup only, not a second first POST.
            effect = ports.prepare_board_post(recovered.board, recovered.message, recovered.sender)
            self.assertTrue(effect.needed())
            with self.assertRaises(ValueError):
                effect.apply()  # provider still has not exposed the comment
            self.assertFalse(guard.observe_acceptances(
                TASK, rig.snapshot(), invocation=invocation, ports=ports)[0].resolved)
            self.assert_held(rig)
            self.assertEqual(rig.sent, [oracle["operation_id"]])
            native = self.reveal_provider(rig)
            self.assertEqual(native["body"], recovered.body)
            visible = rig.snapshot()
            self.assertEqual(visible.tasks[TASK].lifecycle, "done")
            original = guard.recover_acceptance(
                TASK, visible, attempt=recovered.payload["attempt"], invocation=invocation, ports=ports)
            self.assert_exact(original, oracle)
            self.assertFalse(original.intent.resolved)
            self.assertEqual(original.spec, recovered.spec)
            # Even terminal observation is only recovery, not authority to
            # report success before the original HB confirmation.
            effect.apply()
            confirmation = effect.confirmed_result()
            self.assertEqual(confirmation["operation_id"], oracle["operation_id"])
            self.assertEqual(confirmation["content_digest"], oracle["content_digest"])
            self.assertEqual(confirmation["binding_digest"], oracle["spec_digest"])
            self.assertEqual(confirmation["provider_id"], str(native["id"]))
            final = guard.observe_acceptances(TASK, rig.snapshot(), invocation=invocation, ports=ports)[0]
            self.assertTrue(final.resolved)
            self.assertEqual(final.receipt.spec, recovered.spec)
            self.assertEqual(final.receipt.confirmation.url,
                             f"https://github.com/{recovered.spec.workspace}/issues/177#issuecomment-{native['id']}")
            self.assertEqual(final.receipt.confirmation.attempt_id, recovered.intent.receipt.attempt_id)
        self.assertEqual(rig.sent, [oracle["operation_id"]])
        self.assertEqual(len(venue.applied), 2)
        self.assertEqual(len(set(venue.applied)), 2)

    def test_recovery_refuses_missing_record_or_request_and_changed_body_or_spec(self):
        import sqlite3
        from contextlib import closing
        from hashlib import sha256
        for defect in ("missing-record", "missing-request", "changed-body", "changed-spec"):
            with self.subTest(defect=defect):
                rig, venue, oracle = self.stage()
                marker = oracle["operation_id"]
                with closing(sqlite3.connect(rig.store.index)) as db:
                    with db:
                        if defect == "missing-record":
                            db.execute("DELETE FROM task_acceptances WHERE operation_id=?", (marker,))
                        else:
                            raw = db.execute("SELECT record FROM task_acceptances WHERE operation_id=?",
                                             (marker,)).fetchone()[0]
                            record = json.loads(raw)
                            if defect == "missing-request":
                                del record["request"]
                            elif defect == "changed-body":
                                # A different valid recipient header still
                                # fails the original body/spec digest checks.
                                record["request"]["body"] = record["request"]["body"].replace(
                                    "to: orchestrator\n", "to: dispatcher\n", 1)
                            else:
                                record["request"]["spec"]["destination"]["target"] = (
                                    "/repos/fixture/workspace/issues/178/comments")
                            if defect.startswith("changed-"):
                                # Recompute the added request digest only:
                                # both pre-existing immutable digests must
                                # independently reject this modified request.
                                record["request_digest"] = sha256(json.dumps(record["request"],
                                    sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()
                            db.execute("UPDATE task_acceptances SET record=? WHERE operation_id=?",
                                       (json.dumps(record, sort_keys=True, separators=(",", ":"),
                                                   ensure_ascii=True), marker))
                invocation, ports, snapshot = self.new_caller(rig)
                before = {p: path.read_bytes() for p, path in rig.store.paths.items()}
                with rig.store.guard(TASK) as guard:
                    with self.assertRaises(CapacityRefusal) as error:
                        self.recover(guard, invocation, ports, snapshot)
                    self.assertEqual(error.exception.code, "custody-coverage-unknown", str(error.exception))
                self.assertEqual(rig.sent, [])
                self.assertEqual(len(venue.applied), 1)
                self.assertEqual({p: path.read_bytes() for p, path in rig.store.paths.items()}, before)
                self.assert_held(rig)

    def test_recovered_request_changed_to_another_checked_envelope_is_refused(self):
        rig, venue, oracle = self.stage()
        invocation, ports, snapshot = self.new_caller(rig)
        with rig.store.guard(TASK) as guard:
            recovered = self.recover(guard, invocation, ports, snapshot)
            self.assert_exact(recovered, oracle)
            recipient = next(a for a in snapshot.actors if a.key == actor_key(HOLDER))
            _, changed_spec, changed_body = checked_post_spec(
                PostBinding(ports, recovered.board, recovered.sender, recipient),
                recovered.message.message_type, recovered.payload,
                reply_to=recovered.message.reply_to)
            self.assertEqual(changed_spec.operation_id, recovered.spec.operation_id)
            self.assertNotEqual(changed_spec.binding_digest, recovered.spec.binding_digest)
            self.assertNotEqual(changed_body, recovered.body)
            args = {**self.recovered_args(recovered, venue), "body": changed_body, "spec": changed_spec}
            with self.assertRaises(CapacityRefusal) as error:
                guard.verify_acceptance(TASK, snapshot, (), **args, invocation=invocation,
                                        ports=ports, promote="fixture/two")
            self.assertEqual(error.exception.code, "custody-conflict", str(error.exception))
            self.assert_exact(self.recover(guard, invocation, ports, snapshot), oracle)
        self.assertEqual(rig.sent, [])
        self.assertEqual(len(venue.applied), 1)
        self.assert_held(rig)


class ImportedBehaviorTests(unittest.TestCase):
    def test_task_ready_lane_and_free_read_the_deployer_line_end_to_end(self):
        rig = Rig(self, raw=raw_manifest(starts=1))
        args = cli._parser().parse_args(["task", "ready", "lane:alpha", "--free", "--json"])
        self.assertTrue(args.free)
        calls = []
        output = StringIO()
        with redirect_stdout(output):
            status = cli._task_admission_dispatch(args, SimpleNamespace(root=rig.root),
                snapshot_provider=lambda inv: (calls.append(inv), rig.snapshot())[1],
                context_provider=lambda inv: (calls.append(inv), rig.context())[1])
        self.assertEqual(status, 0)
        self.assertEqual(calls[0], calls[1])
        self.assertEqual([x["task"] for x in json.loads(output.getvalue())["admitted"]], [TASK])
        self.assertEqual(rig.sent, [])

    def test_task_ready_free_account_count_skips_a_plan_another_lane_has_not_activated(self):
        rig = Rig(self, cards=[card(active=False), card(S)])
        self.assertEqual(admitted(rig.plan()), [S])
        self.assertEqual(rig.plan().refusals[TASK], ("project-not-active",))

    def test_task_ready_free_account_cap_reached_by_two_lanes_admits_nothing(self):
        rig = Rig(self, raw=raw_manifest(cap=2))
        snap = with_charges(rig.snapshot(), [charge("alpha"), charge("beta", "lane:beta")])
        self.assertEqual(admitted(rig.plan(snapshot=snap)), [])
        self.assertIn("shared-cap", rig.plan(snapshot=snap).refusals[TASK])

    def test_task_ready_free_account_cap_with_room_for_one_admits_the_resume_first(self):
        rig = resume_rig(self)
        snap = with_charges(rig.snapshot(), [charge("alpha"), charge("beta", "lane:beta")])
        self.assertEqual(admitted(rig.plan(snapshot=snap)), [TASK])
        self.assertEqual(rig.plan(snapshot=snap).admitted[0].kind, "resume")

    def test_task_ready_free_without_an_account_line_ignores_other_lanes(self):
        rig = Rig(self, raw=raw_manifest(pool_unlimited=True, lane_cap=1, route_cap="unlimited"))
        snap = with_charges(rig.snapshot(), [charge("beta", "lane:beta")])
        self.assertEqual(admitted(rig.plan(snapshot=snap)), [TASK])
        self.assertIn("lane-cap", rig.plan(snapshot=snap).refusals[S])

    def test_task_ready_free_ember_holders_count_only_against_ember_cap(self):
        rig = Rig(self, cards=[card(), card(S, route="ember")], raw=raw_manifest(disjoint=True))
        snap = with_charges(rig.snapshot(), [charge("ember", route="ember", pool=OTHER_POOL)],
                            pool=OTHER_POOL)
        self.assertEqual(admitted(rig.plan(snapshot=snap)), [TASK])
        self.assertIn("route-cap", rig.plan(snapshot=snap).refusals[S])

    def test_task_ready_lane_free_skips_a_two_repository_card_unless_the_line_lists_it(self):
        rig = Rig(self, cards=[card(repos=("fixture/one", "fixture/two")), card(S)])
        self.assertEqual(admitted(rig.plan()), [S])
        self.assertIn("route-capability", rig.plan().refusals[TASK])

    def test_task_ready_lane_free_admits_every_two_repository_card_when_the_line_says_so(self):
        rig = Rig(self, cards=[card(repos=("fixture/one", "fixture/two")),
              card(S, repos=("fixture/two", "fixture/one"))], raw=raw_manifest(multi=True))
        self.assertEqual(set(admitted(rig.plan())), {TASK, S})
        for choice in rig.plan().admitted:
            self.assertEqual(set(choice.bases), {"fixture/one", "fixture/two"})

    def test_task_ready_lane_free_admits_a_card_whose_only_other_repository_is_a_link(self):
        rig = Rig(self, cards=[card(evidence_url="https://github.com/fixture/two/issues/7")])
        self.assertEqual(admitted(rig.plan()), [TASK])
        self.assertEqual(rig.plan().admitted[0].repositories, ("fixture/one",))

    def test_task_ready_free_blocked_holders_are_not_open_and_replies_go_before_starts(self):
        rig = resume_rig(self, cap=1)
        snap = rig.snapshot()
        self.assertEqual(snap.tasks[TASK].writer_charge, 0)
        self.assertEqual(admitted(rig.plan(snapshot=snap)), [TASK])
        self.assertIn("shared-cap", rig.plan(snapshot=snap).refusals[S])

    def test_task_ready_free_five_open_with_cap_six_admits_one(self):
        rig = Rig(self, raw=raw_manifest(cap=6, lane_cap=6, route_cap=6))
        snap = with_charges(rig.snapshot(), [charge(i) for i in range(5)])
        self.assertEqual(admitted(rig.plan(snapshot=snap)), [TASK])
        self.assertIn("shared-cap", rig.plan(snapshot=snap).refusals[S])

    def test_task_ready_free_admits_resumes_before_starts_oldest_first(self):
        rig = Rig(self, cards=[card(), card(S, priority=-1),
                               card(B, holder=WORKER2, binding="worker-2/g1", priority=9)],
                  raw=raw_manifest(cap=3))
        first = deepcopy(CASES["E01"]["input"]["events"][:4])
        earlier = deepcopy(first)
        renamed = {e["event_id"]: e["event_id"] + "-b" for e in earlier}
        for e in earlier:
            e["task"], e["subject"], e["attempt"] = B, WORKER2, renamed[e["attempt"]]
            if e["actor"] == HOLDER:
                e["actor"] = WORKER2
            e["event_id"] = renamed[e["event_id"]]
            e["causes"] = [renamed[c] for c in e["causes"]]
            for key, value in list(e["data"].items()):
                if key == "holder":
                    e["data"][key] = WORKER2
                elif key == "binding":
                    e["data"][key] = "worker-2/g1"
                elif key in ("operation_id", "admission_ticket"):
                    e["data"][key] = value + "-b"
                elif key in ("stop_cause", "instruction_id"):
                    e["data"][key] = renamed[value]
            e["observed_source"]["created_at"] = e["observed_source"]["created_at"].replace("T09:", "T08:")
        trace = CASES["A08"]["input"]["cap_one_trace"]["durable_commit"]
        rig.seed(capacity_receipt(trace, outcome="unknown", attempt="reserve-a1"))
        rig.seed(capacity_receipt({**trace, "operation_id": trace["operation_id"] + "-b",
            "allocation_id": "alloc-b", "task": B, "worker_binding": "worker-2/g1",
            "admission_ticket": trace["admission_ticket"] + "-b",
            "expected_event_id": renamed["reserve-a1"]}, outcome="unknown", attempt=renamed["reserve-a1"]))
        rig.world.proofs = FakeProofs(extra=earlier)
        rig.set_events(earlier + first)
        plan = rig.plan()
        self.assertEqual(admitted(plan), [B, TASK, S])
        self.assertEqual([c.kind for c in plan.admitted], ["resume", "resume", "start"])
        self.assertEqual(plan.admitted[0].instruction.event_id, renamed["resume-r1"])
        with self.assertRaises(CapacityRefusal) as error:
            rig.commit(plan, "out-of-order-start", task=S)
        self.assertEqual(error.exception.code, "admission-order")

    def test_task_ready_free_counts_an_admitted_undelivered_resume_as_open(self):
        rig = resume_rig(self, cap=1)
        plan = rig.plan()
        result = rig.commit(plan, "resume-once", task=TASK)
        # No delivery/event has arrived; the durable unknown receipt still
        # consumes one slot, not zero.
        self.assertEqual(result.receipt.outcome, "unknown")
        self.assertEqual(rig.snapshot().allocations[POOL].total_charge, 1)
        self.assertIn("shared-cap", rig.plan().refusals[S])

    def test_task_ready_free_seventh_resume_stays_queued_until_a_slot_opens(self):
        rig = resume_rig(self, cap=6)
        snapshot = rig.snapshot()
        full = with_charges(snapshot, [charge(i, component="reserved") for i in range(6)])
        self.assertIn("shared-cap", rig.plan(snapshot=full).refusals[TASK])
        free = with_charges(snapshot, [charge(i, component="reserved") for i in range(5)])
        self.assertEqual(admitted(rig.plan(snapshot=free)), [TASK])

    def test_task_ready_free_limits_new_starts_per_tick(self):
        rig = Rig(self, raw=raw_manifest(starts=1))
        self.assertEqual(admitted(rig.plan()), [TASK])
        self.assertIn("new-start-limit", rig.plan().refusals[S])


if __name__ == "__main__":
    unittest.main()
