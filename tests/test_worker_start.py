"""WS-1 offline first launch contract with disposable dispatch and host stores.

The confirmed reservation owns the attempt. In otto/dispatch_admission.py
evaluate_admission resolves a scoped ActorKey and an opaque worker_binding.
The start preview has no attempt. commit_admission persists the RESERVE event
ID as CapacityReceipt.attempt before sending. Wait for exact reconciliation.
The admission operation, provider operation and native session are distinct.
An identical request reads back the same operation. An unchanged session
resume keeps the attempt. A replacement needs confirmed release or transfer,
fresh admission, a new generation and a link to the previous attempt.

If a launch record minted attempts independently, hosts A and B could each
mint one for the same reservation. A late success from A would still match
A's local record after B took over. Even a unique reservation cannot prevent
two hosts using it. Persist one immutable launch intent per attempt at the
shared coordinator before the effect. Compare the reply with that intent
and recheck current dispatch custody under the task guard before enabling
writes. A's old success is evidence for reconciliation of A alone. Unresolved
operations retain capacity and block replacement until readback establishes
safe handoff. A timeout is insufficient.

otto/hosts/base.py BindingStore prepares local assignments. Its lifecycle
lock and first_custody_ready cover that store. The dispatch session reference
here identifies the intended worker. It is not an observed OMP UUID.
otto/hosts/omp_controller.py ControllerHost.start resumes an existing session
with matching session/native_id, canonical JSONL URI, stopped PID and owner
handoff evidence. WS-2 needs a distinct fresh path and verified RPC session
and file readback before readiness. No fabricated history or retirement.

The helpers below model the proposed join only. SR-1 indexes the manifest
subset. AW-3 and RT-4 retain the private operation, resource and observed UTC
start through cleanup. Binding creation and dispatcher tick times cannot
substitute for provider start. Missing prices remain unknown.
"""
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
import json
import unittest
from unittest.mock import patch

from otto.dispatch_admission import OperationIds, card_admission
from otto.dispatch_ports import resolve_actor
from otto.hosts import omp_controller, session_index
from otto.hosts.base import Binding, BindingStore, DeliveryStatus
from test_dispatch_admission import DISPATCHER, Rig, card
from test_dispatch_events import CASES, TASK


@dataclass(frozen=True)
class _Intent:
    workspace: str
    issue: str
    run: str
    task: str
    attempt_id: str
    generation: int
    host_binding: str
    role: str
    session_ref: str
    governing_owner: str
    repository: str
    base: str
    host: str
    operation_id: str
    predecessor: str | None

    def binding(self):
        return Binding(self.host_binding, omp_controller.ADAPTER, run=self.run,
                       actor=self.role, session=self.session_ref, generation=self.generation,
                       governing_owner=self.governing_owner)


def _intent(snapshot, choice, worker, host, manifest):
    """Fixture for the dispatcher checking a requested worker before launch."""
    state = snapshot.tasks[choice.task]
    event = state.reservation
    if (choice.kind != "start" or state.phase != "unstarted" or state.possible_writer
            or event is None or state.lifecycle != "open" or state.card is None
            or state.readiness != "HELD" or state.card.dispatcher != event.actor
            or state.attempt != event.event_id
            or state.holder != choice.holder or worker != choice.holder
            or event.data["binding"] != choice.worker_binding):
        raise ValueError("not the current intended worker")
    facts = card_admission(state.card, manifest)
    if (not facts.project_active or facts.worker_binding != choice.worker_binding
            or facts.bases.get(event.data["repository"]) != event.data["base"]
            or resolve_actor(snapshot.actors, facts.holder,
                             snapshot.scope.project_of(choice.task)) != worker):
        raise ValueError("not the current intended worker")
    capacity = snapshot.capacity[choice.pool]
    if not capacity.verified or not any(
            r.outcome == "confirmed" and r.task == choice.task and r.attempt == state.attempt
            and r.worker_binding == choice.worker_binding
            and r.operation_id == event.data["operation_id"]
            and r.verified_event_link and r.verified_event_link["event_id"] == event.event_id
            for r in capacity.receipts):
        raise ValueError("unconfirmed admission")
    history = [e for e in snapshot.events
               if e.run == event.run and e.task == event.task and e.kind in ("reserved", "released")]
    if not history or history[-1].ref != event.ref:
        raise ValueError("incomplete custody history")
    predecessor = None
    if len(history) > 1:
        if (len(history) < 3 or history[-2].kind != "released"
                or history[-3].kind != "reserved"
                or history[-2].attempt != history[-3].event_id):
            raise ValueError("incomplete custody history")
        predecessor = history[-2].attempt
        prior = resolve_actor(snapshot.actors, history[-3].data["holder"],
                              snapshot.scope.project_of(choice.task))
        if prior is not None and worker.binding_generation <= prior.binding_generation:
            raise ValueError("replacement must advance the worker generation")
    board = event.evidence.native
    return _Intent(
        workspace=snapshot.scope.workspace, issue=f"{board.repository}#{board.issue}",
        run=event.run, task=event.task, attempt_id=state.attempt,
        generation=worker.binding_generation, host_binding=choice.worker_binding,
        role=worker.role_ref, session_ref=worker.session_ref, governing_owner=event.actor.ref,
        repository=event.data["repository"], base=event.data["base"],
        host=host, operation_id="launch-" + state.attempt, predecessor=predecessor,
    )


def _record_intent(rig, choice, worker, host):
    """One disposable coordinator file per fixture reservation, shared by both hosts."""
    with rig.store.guard(choice.task):
        intent = _intent(rig.snapshot(), choice, worker, host, rig.manifest)
        path = rig.root / (intent.attempt_id + ".json")
        if path.exists():
            if json.loads(path.read_text()) != asdict(intent):
                raise ValueError("conflicting launch request")
        else:
            with path.open("x") as stream:
                json.dump(asdict(intent), stream)
        return intent


def _reply(intent):
    """Simulated provider and native observations, including the original request."""
    return dict(intent=intent, resource_id="private-a", started_at="2026-12-10T09:00:45Z",
                native_id="51dba892-a066-4bd0-9ef7-9194fcfe674f")


def _accept_reply(rig, choice, reply):
    """Model the activation decision with a fresh coordinator read, without effects."""
    with rig.store.guard(choice.task):
        current = _intent(rig.snapshot(), choice, choice.holder, reply["intent"].host, rig.manifest)
        recorded = json.loads((rig.root / (current.attempt_id + ".json")).read_text())
        if recorded != asdict(current) or reply["intent"] != current:
            raise ValueError("launch intent mismatch")
        return {**recorded, "started_at": reply["started_at"],
                "resource_id": reply["resource_id"], "native_id": reply["native_id"]}


class IntendedWorker(unittest.TestCase):
    def test_dispatcher_cannot_be_its_own_worker(self):
        rig = Rig(self, cards=[card(holder=DISPATCHER.ref)])
        plan = rig.plan()
        self.assertFalse(plan.admitted)
        self.assertEqual(plan.refusals[TASK], ("worker-binding-unresolved",))

    def test_stale_card_after_actor_generation_advances(self):
        rig = Rig(self, cards=[card()])
        snapshot = rig.snapshot()
        worker = rig.plan(snapshot=snapshot).choice().holder
        actors = tuple(replace(a, key=replace(worker, binding_generation=2))
                       if a.key == worker else a for a in snapshot.actors)
        plan = rig.plan(snapshot=replace(snapshot, actors=actors))
        self.assertFalse(plan.admitted)
        self.assertEqual(plan.refusals[TASK], ("worker-binding-unresolved",))


class FirstLaunch(unittest.TestCase):
    def setUp(self):
        self.rig = Rig(self, cards=[card()], scheduled="2026-12-10T08:55:00Z",
                       served="2026-12-10T08:58:00Z", now="2026-12-10T08:59:59Z")
        self.events = CASES["E04"]["input"]["events"]
        self.plan = self.rig.plan()
        self.choice = self.plan.choice()
        self.worker = self.choice.holder
        self.ids = OperationIds("alloc-a1", "ticket-a1", "reserve-a1")
        self.pending = self.rig.commit(self.plan, "claim-a1", ids=self.ids).receipt
        self.rig.at("2026-12-10T09:00:01Z")
        self.rig.set_events(self.events[:1])

    def reconcile(self, pending):
        with self.rig.store.guard(TASK) as guard:
            confirmed = self.rig.store.reconcile(guard, pending, self.rig.snapshot())
        self.assertEqual(confirmed.outcome, "confirmed")
        return confirmed

    def first_intent(self):
        self.reconcile(self.pending)
        return _record_intent(self.rig, self.choice, self.worker, "host-a")

    def prepare_host(self, intent):
        path = self.rig.root / intent.host
        path.mkdir(mode=0o700)
        store = BindingStore(path)
        binding = intent.binding()
        self.assertTrue(store.put_binding(binding))
        with store.lifecycle_lock():
            self.assertTrue(store.first_custody_ready(binding))
        return store

    def test_late_reply_is_refused_when_custody_is_conflicted(self):
        old = self.first_intent()
        conflicting = deepcopy(self.events[0])
        conflicting.update(event_id="reserve-x", attempt="reserve-x")
        conflicting["data"].update(operation_id="claim-x", admission_ticket="ticket-x")
        conflicting["observed_source"]["created_at"] = "2026-12-10T09:00:01Z"
        self.rig.set_events([self.events[0], conflicting])
        snapshot = self.rig.snapshot()
        self.assertEqual(snapshot.tasks[TASK].readiness, "CHECK")
        self.assertTrue(any(f.blocking and f.code == "custody-conflict" for f in snapshot.findings))
        with self.assertRaisesRegex(ValueError, "current intended worker"):
            _accept_reply(self.rig, self.choice, _reply(old))

    def test_late_reply_is_refused_when_task_or_authority_disappears(self):
        old = self.first_intent()
        original = self.rig.world.observation
        for observation in (replace(original, cards=()),
                            replace(original, cards=(replace(original.cards[0], dispatcher=None),))):
            with self.subTest(cards=observation.cards):
                self.rig.world.observation = observation
                with self.assertRaisesRegex(ValueError, "current intended worker"):
                    _accept_reply(self.rig, self.choice, _reply(old))
        self.rig.world.observation = original

    def test_late_reply_is_refused_when_card_moves_to_new_generation(self):
        old = self.first_intent()
        world = self.rig.world
        previous = next(a for a in world.actors if a.key == self.worker)
        worker = replace(self.worker, session_ref="session-replacement", binding_generation=2)
        world.actors += (replace(previous, key=worker, header_session=worker.session_ref, aliases=()),)
        successor = card(holder=worker.ref, binding="worker-1/g2")
        world.observation = replace(world.observation, cards=(successor,))
        with self.assertRaisesRegex(ValueError, "current intended worker"):
            _accept_reply(self.rig, self.choice, _reply(old))

    def test_only_confirmed_reservation_supplies_attempt(self):
        self.assertEqual(self.choice.kind, "start")
        self.assertIsNone(self.choice.attempt)
        self.assertEqual(self.pending.outcome, "unknown")
        with self.assertRaisesRegex(ValueError, "unconfirmed admission"):
            _record_intent(self.rig, self.choice, self.worker, "host-a")
        intent = self.first_intent()
        self.rig.restart()
        replay = self.rig.commit(self.plan, "claim-a1", ids=self.ids)
        self.assertTrue(replay.replay)
        self.assertEqual(replay.receipt.attempt, self.ids.event_id)
        self.assertEqual(replay.receipt.attempt, intent.attempt_id)
        self.assertEqual(_record_intent(self.rig, self.choice, self.worker, "host-a"), intent)
        self.assertEqual(len(self.rig.sent), 1)

    def test_wrong_role_with_same_session_and_generation(self):
        self.reconcile(self.pending)
        wrong = replace(self.worker, role_ref="role:alpha/orchestrator")
        with self.assertRaisesRegex(ValueError, "current intended worker"):
            _record_intent(self.rig, self.choice, wrong, "host-a")
        self.assertFalse((self.rig.root / "reserve-a1.json").exists())

    def test_fresh_assignment_has_no_predecessor_and_cannot_use_resume(self):
        intent = self.first_intent()
        store = self.prepare_host(intent)
        binding = store.get_binding(intent.host_binding)
        self.assertEqual((binding.actor, binding.session, binding.generation),
                         ("role:alpha/worker-1", "session-worker-1", 1))
        self.assertEqual((binding.native_id, binding.native_url, binding.custody, binding.owned),
                         ("", "", "", False))
        controller = omp_controller.ControllerHost(store)
        with patch.object(controller, "_launch") as launch:
            result = controller.start(binding)
            launch.assert_not_called()
        self.assertEqual(result.status, DeliveryStatus.REFUSED)
        self.assertIn("stopped predecessor PID required", result.reason)
        self.assertEqual(store.get_binding(binding.binding_id), binding)

    def test_first_start_without_price_and_history_lookup(self):
        intent = self.first_intent()
        reply = _reply(intent)
        self.rig.at("2026-12-10T09:00:50Z")
        receipt = _accept_reply(self.rig, self.choice, reply)
        self.assertEqual(receipt, {
            "workspace": "workspace:fixture", "issue": "fixture/workspace#177",
            "run": "fixture-run", "task": "task:alpha/A-1", "attempt_id": "reserve-a1",
            "generation": 1, "host_binding": "worker-1/g1", "role": "role:alpha/worker-1",
            "session_ref": "session-worker-1", "governing_owner": self.events[0]["actor"],
            "repository": "fixture/one", "base": "b" * 40, "host": "host-a",
            "operation_id": "launch-reserve-a1", "predecessor": None, "resource_id": "private-a",
            "started_at": "2026-12-10T09:00:45Z", "native_id": reply["native_id"],
        })
        manifest = {k: receipt[k] for k in ("workspace", "issue", "run", "task", "attempt_id",
                                            "generation", "host_binding", "host", "predecessor")}
        manifest.update(manifest_version=1, sequence=1, session=receipt["native_id"])
        index = session_index.build_index([manifest])
        history = session_index.resolve_history(index, repo="fixture/workspace", issue=177,
                                                run="fixture-run", task=TASK)
        attempt, = history.attempts
        self.assertEqual((attempt.attempt_id, attempt.generation, attempt.session),
                         ("reserve-a1", 1, reply["native_id"]))
        self.assertIsNone(attempt.predecessor)

    def test_local_preparation_on_two_hosts_cannot_authorize_two_writers(self):
        recorded = self.first_intent()
        other = replace(recorded, host="host-b")
        self.prepare_host(recorded)
        self.prepare_host(other)
        self.rig.restart()
        with self.assertRaisesRegex(ValueError, "conflicting launch request"):
            _record_intent(self.rig, self.choice, self.worker, "host-b")
        with self.assertRaisesRegex(ValueError, "launch intent mismatch"):
            _accept_reply(self.rig, self.choice, _reply(other))
        with self.assertRaisesRegex(ValueError, "launch intent mismatch"):
            _accept_reply(self.rig, self.choice, _reply(replace(recorded, operation_id="other")))

    def test_late_launch_reply_after_confirmed_takeover(self):
        old = self.first_intent()
        late = _reply(old)
        host_a = self.prepare_host(old)
        # E04 includes observed start and confirmed stop/release. The original
        # launch reply was delayed even though independent readback succeeded.
        self.rig.at("2026-12-10T10:00:59Z")
        self.rig.set_events(self.events)
        world = self.rig.world
        previous = next(a for a in world.actors if a.key == self.worker)
        worker = replace(self.worker, session_ref="session-replacement", binding_generation=2)
        world.actors += (replace(previous, key=worker, header_session=worker.session_ref, aliases=()),)
        successor = card(holder=worker.ref, binding="worker-1/g2")
        world.observation = replace(world.observation, cards=(successor,))
        plan = self.rig.plan()
        ids = OperationIds("alloc-a2", "ticket-a2", "reserve-a2")
        pending = self.rig.commit(plan, "claim-a2", ids=ids).receipt
        event = deepcopy(self.events[0])
        event.update(event_id=ids.event_id, attempt=ids.event_id, subject=worker.ref)
        event["data"].update(holder=worker.ref, binding="worker-1/g2", operation_id="claim-a2",
                             admission_ticket=ids.admission_ticket)
        event["observed_source"]["created_at"] = "2026-12-10T10:01:00Z"
        self.rig.at("2026-12-10T10:01:01Z")
        self.rig.set_events([*self.events, event])
        self.reconcile(pending)
        self.rig.restart()
        choice = plan.choice()
        with self.assertRaisesRegex(ValueError, "current intended worker"):
            _record_intent(self.rig, choice, replace(worker, binding_generation=1), "host-b")
        new = _record_intent(self.rig, choice, worker, "host-b")
        self.prepare_host(new)
        self.assertEqual((new.attempt_id, new.generation), ("reserve-a2", 2))
        self.assertNotEqual(new.operation_id, old.operation_id)
        self.assertIsNone(old.predecessor)
        self.assertEqual(new.predecessor, old.attempt_id)
        # Host A still sees its own assignment and the reply matches its intent.
        self.assertEqual(host_a.get_binding(old.host_binding).generation, 1)
        self.rig.at("2026-12-10T10:02:00Z")
        with self.assertRaisesRegex(ValueError, "current intended worker"):
            _accept_reply(self.rig, self.choice, late)
        with self.assertRaisesRegex(ValueError, "launch intent mismatch"):
            _accept_reply(self.rig, choice, late)
        reply = dict(intent=new, resource_id="private-b", started_at="2026-12-10T10:01:30Z",
                     native_id="d34743a1-ed4b-4786-87cf-da8fc371c39d")
        receipt = _accept_reply(self.rig, choice, reply)
        self.assertEqual((receipt["attempt_id"], receipt["resource_id"]), ("reserve-a2", "private-b"))
        self.assertEqual(receipt["predecessor"], old.attempt_id)
        self.assertEqual(self.rig.snapshot().tasks[TASK].holder, worker)

    def test_replacement_cannot_reuse_the_predecessor_generation(self):
        old = self.first_intent()
        # E04 includes the observed start and confirmed stop/release for the
        # original g1 holder. A confirmed second reservation that still names
        # the predecessor's own g1 generation must be refused before any launch
        # intent is recorded; the g2 takeover above stays accepted.
        self.rig.at("2026-12-10T10:00:59Z")
        self.rig.set_events(self.events)
        plan = self.rig.plan()
        ids = OperationIds("alloc-a2", "ticket-a2", "reserve-a2")
        pending = self.rig.commit(plan, "claim-a2", ids=ids).receipt
        same = deepcopy(self.events[0])
        same.update(event_id=ids.event_id, attempt=ids.event_id)
        same["data"].update(operation_id="claim-a2", admission_ticket=ids.admission_ticket)
        same["observed_source"]["created_at"] = "2026-12-10T10:01:00Z"
        self.rig.at("2026-12-10T10:01:01Z")
        self.rig.set_events([*self.events, same])
        self.reconcile(pending)
        self.rig.restart()
        choice = plan.choice()
        self.assertEqual(choice.holder.binding_generation, self.worker.binding_generation)
        with self.assertRaisesRegex(ValueError, "advance the worker generation"):
            _record_intent(self.rig, choice, self.worker, "host-b")
        self.assertFalse((self.rig.root / (ids.event_id + ".json")).exists())
        self.assertIsNone(old.predecessor)
