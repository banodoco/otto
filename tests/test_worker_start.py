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
from pathlib import Path
import json
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from otto.packs.delivery.dispatch_admission import OperationIds, card_admission
from otto.packs.delivery.dispatch_ports import resolve_actor
from otto.hosts import omp_controller, session_index
from otto.hosts.base import Binding, BindingStore, DeliveryStatus
from test_dispatch_admission import DISPATCHER, Rig, card
from test_dispatch_events import CASES, TASK
from otto.hosts.worker_start import (LaunchError, LaunchIntent, LaunchStore,
                                     activate_worker, intent_digest, plan_launch,
                                     verify_first_request)
from otto.worker_brief import BriefError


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


# --------------------------------------------------------------------------- #
# WS-2: otto/hosts/worker_start.py — launch one admitted local worker.
# --------------------------------------------------------------------------- #

_IDENTITY = {
    "workspace": "workspace:fixture", "issue": "fixture/workspace#177",
    "run": "fixture-run", "task": "task:alpha/A-1", "attempt_id": "reserve-a1",
    "generation": 1, "host_binding": "worker-1/g1", "role": "role:alpha/worker-1",
    "session_ref": "session-worker-1", "governing_owner": "role:alpha/owner",
    "repository": "fixture/one", "base": "b" * 40, "host": "host-a",
    "operation_id": "launch-reserve-a1",
}

_BRIEF = {
    "creator": "role:alpha/owner", "reply_to": "banodoco/otto#422",
    "outcome": "launch one admitted worker", "branch": "fleet/worker-1",
    "commit_policy": "commits only", "proof": ["tests.test_worker_start"],
    "role_ref": "worker", "role_revision": "abc123", "role_text": "You are the worker.",
    "lane_ref": "lane:fleet-operations", "lane_revision": "def456",
    "lane_text": "Do exactly this card.", "escalation": "Ask the orchestrator.",
    "stop_rules": "Stop on any mismatch.", "helper_policy": "No helpers.",
}


def _planned(identity=None, brief=None):
    """One authorized launch intent and its rendered brief."""
    return plan_launch({**_IDENTITY, **(identity or {})}, brief={**_BRIEF, **(brief or {})})


def _session_file(root, session_id, first_text, *, version):
    """A native session JSONL whose first user turn is ``first_text``.

    ``17.4.0`` writes a fixed-width title slot before the header and string
    message content; ``19.6.1`` records ``parentSession`` and list content.
    """
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{session_id}.jsonl"
    rows = []
    if version == "17.4.0":
        rows.append({"type": "title", "v": 1, "text": "fixture"})
        header = {"type": "session", "id": session_id, "cwd": str(root)}
        content = first_text
    else:
        header = {"type": "session", "id": session_id, "cwd": str(root), "parentSession": None}
        content = [{"type": "text", "text": first_text}]
    rows.append(header)
    rows.append({"id": "m1", "type": "message", "message": {"role": "user", "content": content}})
    rows.append({"id": "m2", "type": "message", "parentId": "m1",
                 "message": {"role": "assistant", "content": "ok"}})
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return path


def _session_file_with_first_content(root, session_id, first_content, later_text, *, version):
    """A native session whose first user turn is ``first_content`` and whose next
    user turn carries ``later_text``.

    Used to prove that an unreadable *first* request is refused rather than
    skipped: a session whose first request was not the brief must not be able to
    satisfy verification on a later turn.
    """
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{session_id}.jsonl"
    rows = []
    if version == "17.4.0":
        rows.append({"type": "title", "v": 1, "text": "fixture"})
    rows.append({"type": "session", "id": session_id, "cwd": str(root),
                 "parentSession": None})
    rows.append({"id": "m1", "type": "message",
                 "message": {"role": "user", "content": first_content}})
    rows.append({"id": "m2", "type": "message", "parentId": "m1",
                 "message": {"role": "assistant", "content": "ok"}})
    rows.append({"id": "m3", "type": "message", "parentId": "m2",
                 "message": {"role": "user",
                             "content": [{"type": "text", "text": later_text}]}})
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return path


class LaunchIntentGuard(unittest.TestCase):
    def test_replacement_must_advance_the_generation(self):
        with self.assertRaisesRegex(LaunchError, "advance the worker generation"):
            _planned({"generation": 1, "predecessor": "reserve-a0", "predecessor_generation": 1})

    def test_advanced_replacement_is_accepted(self):
        intent, _ = _planned({"generation": 2, "predecessor": "reserve-a1",
                              "predecessor_generation": 1})
        self.assertEqual((intent.predecessor, intent.generation), ("reserve-a1", 2))

    def test_fresh_start_has_no_predecessor(self):
        intent, _ = _planned()
        self.assertIsNone(intent.predecessor)
        binding = intent.binding()
        self.assertEqual((binding.actor, binding.session, binding.generation),
                         ("role:alpha/worker-1", "session-worker-1", 1))
        self.assertEqual((binding.native_id, binding.custody, binding.owned), ("", "", False))

    def test_base_must_be_a_full_object_name(self):
        with self.assertRaisesRegex(LaunchError, "40-character object name"):
            _planned({"base": "abc"})

    def test_missing_identity_refuses_before_launch(self):
        identity = {k: v for k, v in _IDENTITY.items() if k != "host"}
        with self.assertRaisesRegex(LaunchError, "missing launch identity: host"):
            plan_launch(identity, brief=_BRIEF)

    def test_missing_authority_refuses(self):
        with self.assertRaisesRegex(BriefError, "creator"):
            _planned(brief={"creator": ""})

    def test_repository_and_base_are_forced_onto_the_brief(self):
        intent, brief = _planned()
        self.assertIn(_IDENTITY["repository"], brief.text)
        self.assertIn(_IDENTITY["base"], brief.text)
        self.assertEqual(intent.brief_sha256, brief.sha256)


class LaunchIdempotency(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ws2-launch-")
        self.store = LaunchStore(Path(self.tmp.name) / "coord")
        self.intent, _ = _planned()

    def tearDown(self):
        self.tmp.cleanup()

    def test_duplicate_launch_reads_back_one_intent(self):
        first = self.store.record(self.intent)
        second = self.store.record(self.intent)
        self.assertEqual(first, second)
        self.assertEqual(self.store.read(self.intent.attempt_id), self.intent)
        self.assertEqual(intent_digest(first), intent_digest(self.intent))

    def test_conflicting_launch_request_is_refused(self):
        self.store.record(self.intent)
        other = LaunchIntent.from_dict({**self.intent.to_dict(), "operation_id": "launch-x"})
        with self.assertRaisesRegex(LaunchError, "conflicting launch request"):
            self.store.record(other)

    def test_lost_start_reply_replays_to_one_native_id(self):
        self.store.record(self.intent)
        native = "51dba892-a066-4bd0-9ef7-9194fcfe674f"
        self.assertEqual(self.store.claim_native(self.intent, native), native)
        # The reply was lost; the host retries with the same native id.
        self.assertEqual(self.store.claim_native(self.intent, native), native)
        self.assertEqual(self.store.native_id(self.intent.attempt_id), native)

    def test_a_mismatched_native_id_cannot_accept_the_attempt(self):
        self.store.record(self.intent)
        self.store.claim_native(self.intent, "session-a")
        with self.assertRaisesRegex(LaunchError, "mismatched native id"):
            self.store.claim_native(self.intent, "session-b")

    def test_reply_against_a_foreign_intent_is_refused(self):
        with self.assertRaisesRegex(LaunchError, "launch intent mismatch"):
            self.store.accept_reply(self.intent, native_id="session-a")

    def test_accept_reply_binds_the_recorded_intent(self):
        self.store.record(self.intent)
        receipt = self.store.accept_reply(self.intent, native_id="session-a",
                                          started_at="2026-12-21T21:00:00Z",
                                          resource_id="private-a")
        self.assertEqual((receipt["attempt_id"], receipt["native_id"],
                          receipt["resource_id"], receipt["started_at"]),
                         ("reserve-a1", "session-a", "private-a", "2026-12-21T21:00:00Z"))


    def test_a_conflicting_start_reply_is_refused(self):
        self.store.record(self.intent)
        self.store.accept_reply(self.intent, native_id="session-a",
                                started_at="2026-12-21T21:00:00Z", resource_id="private-a")
        # The same native id, a different observed start: the receipt is already
        # recorded, so the replay is refused rather than allowed to rewrite it.
        with self.assertRaisesRegex(LaunchError, "conflicting start reply"):
            self.store.accept_reply(self.intent, native_id="session-a",
                                    started_at="2026-12-21T21:00:01Z", resource_id="private-a")

    def test_a_replayed_reply_returns_the_recorded_receipt(self):
        self.store.record(self.intent)
        first = self.store.accept_reply(self.intent, native_id="session-a",
                                        started_at="2026-12-21T21:00:00Z",
                                        resource_id="private-a")
        second = self.store.accept_reply(self.intent, native_id="session-a",
                                         started_at="2026-12-21T21:00:00Z",
                                         resource_id="private-a")
        self.assertEqual(first, second)
        self.assertEqual(first["native_id"], self.store.native_id(self.intent.attempt_id))

    def test_an_attempt_id_cannot_escape_the_coordinator_root(self):
        for attempt_id in ("../escape", "nested/escape", "/etc/passwd", ".."):
            with self.subTest(attempt_id=attempt_id):
                escaping = LaunchIntent.from_dict(
                    {**self.intent.to_dict(), "attempt_id": attempt_id})
                with self.assertRaises(LaunchError):
                    self.store.record(escaping)
                with self.assertRaises(LaunchError):
                    self.store.read(attempt_id)
        self.assertFalse((self.store.root.parent / "escape.json").exists())

    def test_an_attempt_id_may_not_alias_the_native_record_namespace(self):
        # `a.native`'s intent file is `a.native.json`, exactly the native record
        # of `a`; such an attempt would be dropped from `_recorded` and could
        # never claim. The store reserves the spelling rather than alias two
        # attempts onto one file.
        aliasing = LaunchIntent.from_dict(
            {**self.intent.to_dict(), "attempt_id": "reserve-a1.native"})
        with self.assertRaisesRegex(LaunchError, "reserved"):
            self.store.record(aliasing)
        with self.assertRaisesRegex(LaunchError, "reserved"):
            self.store.read("reserve-a1.native")
        self.assertFalse((self.store.root / "reserve-a1.native.json").exists())


class LaunchCustody(unittest.TestCase):
    """The directory is the reservation's custody, not just its file store."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ws2-custody-")
        self.root = Path(self.tmp.name) / "coord"
        self.store = LaunchStore(self.root)
        self.first, _ = _planned()
        self.successor, _ = _planned({"attempt_id": "reserve-a2", "generation": 2,
                                      "predecessor": "reserve-a1",
                                      "predecessor_generation": 1,
                                      "operation_id": "launch-reserve-a2"})

    def tearDown(self):
        self.tmp.cleanup()

    def custody(self, store=None):
        return (store or self.store).current_custody(
            _IDENTITY["workspace"], _IDENTITY["issue"], _IDENTITY["task"])

    def test_two_attempts_cannot_hold_one_generation(self):
        other, _ = _planned({"attempt_id": "reserve-b1",
                             "operation_id": "launch-reserve-b1"})
        self.store.record(self.first)
        with self.assertRaisesRegex(LaunchError, "already holds generation 1"):
            self.store.record(other)

    def test_an_older_generation_cannot_be_recorded_after_a_takeover(self):
        # The successor is recorded first, so the predecessor's own generation
        # can never be recorded afterwards -- on any host, not just in a fixture.
        self.store.record(self.successor)
        with self.assertRaisesRegex(LaunchError, "superseded"):
            self.store.record(self.first)
        self.assertIsNone(self.store.read(self.first.attempt_id))

    def test_a_late_reply_from_a_superseded_attempt_is_refused(self):
        self.store.record(self.first)
        self.store.claim_native(self.first, _NATIVE)
        self.store.record(self.successor)
        self.assertEqual(self.custody().attempt_id, "reserve-a2")
        with self.assertRaisesRegex(LaunchError, "superseded"):
            self.store.accept_reply(self.first, native_id=_NATIVE)
        # The successor still activates; custody only ever moves forward.
        receipt = self.store.accept_reply(self.successor, native_id="d34743a1-ed4b-4786-87cf",
                                          started_at="2026-12-22T10:01:30Z",
                                          resource_id="private-b")
        self.assertEqual((receipt["attempt_id"], receipt["resource_id"]),
                         ("reserve-a2", "private-b"))

    def test_custody_is_durable_across_a_restart(self):
        self.store.record(self.first)
        self.store.record(self.successor)
        self.assertEqual(self.custody(LaunchStore(self.root)).generation, 2)

    def test_a_second_reservation_keeps_its_own_custody(self):
        other, _ = _planned({"attempt_id": "reserve-b1", "task": "task:beta/B-1",
                             "operation_id": "launch-reserve-b1"})
        self.store.record(self.first)
        self.store.record(other)
        self.assertEqual(self.custody().attempt_id, "reserve-a1")
        self.assertEqual(
            self.store.current_custody(_IDENTITY["workspace"], _IDENTITY["issue"],
                                       "task:beta/B-1").attempt_id,
            "reserve-b1")


class _RacingLaunchStore(LaunchStore):
    """A store whose first intent-path lookup pauses, widening the custody race.

    ``record`` reads the reservation's holder and then writes.  The pause lands
    between the two -- the exact window in which a second host can observe the
    same reservation still free and go on to write its own attempt.
    """

    def __init__(self, root, *, pause=0.4):
        super().__init__(root)
        self._pause = pause
        self._first = True
        self._guard = threading.Lock()

    def _intent_path(self, attempt_id):
        with self._guard:
            first = self._first
            self._first = False
        if first:
            time.sleep(self._pause)
        return super()._intent_path(attempt_id)


class CustodyConcurrency(unittest.TestCase):
    """One reservation admits one writer: the custody write is serialized."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ws2-custody-race-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "coord"

    def test_concurrent_same_generation_attempts_cannot_both_record(self):
        store = _RacingLaunchStore(self.root)
        left, _ = _planned({"attempt_id": "reserve-a1", "operation_id": "launch-reserve-a1"})
        right, _ = _planned({"attempt_id": "reserve-b1", "operation_id": "launch-reserve-b1"})
        winners, guard = [], threading.Lock()

        def record(intent):
            try:
                store.record(intent)
            except LaunchError:
                return
            with guard:
                winners.append(intent.attempt_id)

        threads = [threading.Thread(target=record, args=(intent,)) for intent in (left, right)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(winners), 1,
                         f"one reservation admitted {winners}; the write is not serialized")
        holder = store.current_custody(_IDENTITY["workspace"], _IDENTITY["issue"],
                                       _IDENTITY["task"])
        self.assertEqual(holder.attempt_id, winners[0])
        self.assertEqual(sorted(p.name for p in store.root.glob("*.json")),
                         [f"{winners[0]}.json"])


class WorkerActivation(unittest.TestCase):
    """The production activation path: reply, claimed session, first request."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ws2-activate-")
        self.root = Path(self.tmp.name)
        self.store = LaunchStore(self.root / "coord")
        self.intent, self.brief = _planned()
        self.store.record(self.intent)

    def tearDown(self):
        self.tmp.cleanup()

    def test_activation_proves_the_first_request_of_the_claimed_session(self):
        path = _session_file(self.root, _NATIVE, self.brief.text, version="19.6.1")
        receipt = activate_worker(self.store, self.intent, native_id=_NATIVE,
                                  session_path=path, session_id=_NATIVE,
                                  started_at="2026-12-22T10:00:00Z",
                                  resource_id="private-a")
        self.assertEqual(receipt["brief_digest"], self.intent.brief_sha256)
        self.assertEqual((receipt["native_id"], receipt["resource_id"], receipt["started_at"]),
                         (_NATIVE, "private-a", "2026-12-22T10:00:00Z"))

    def test_a_session_that_is_not_the_claimed_native_id_is_refused(self):
        path = _session_file(self.root, "other-session", self.brief.text, version="19.6.1")
        with self.assertRaisesRegex(LaunchError, "claimed native id"):
            activate_worker(self.store, self.intent, native_id=_NATIVE,
                            session_path=path, session_id="other-session")

    def test_an_unclaimed_attempt_cannot_verify_a_session(self):
        path = _session_file(self.root, _NATIVE, self.brief.text, version="17.4.0")
        with self.assertRaisesRegex(LaunchError, "no native session is claimed"):
            verify_first_request(self.intent, path, _NATIVE, store=self.store)

    def test_a_changed_brief_blocks_activation(self):
        path = _session_file(self.root, _NATIVE, self.brief.text + "\nEXTRA", version="19.6.1")
        with self.assertRaisesRegex(LaunchError, "does not carry the exact brief"):
            activate_worker(self.store, self.intent, native_id=_NATIVE,
                            session_path=path, session_id=_NATIVE)

    def test_activation_is_refused_after_the_reservation_moves_on(self):
        successor, _ = _planned({"attempt_id": "reserve-a2", "generation": 2,
                                 "predecessor": "reserve-a1",
                                 "predecessor_generation": 1,
                                 "operation_id": "launch-reserve-a2"})
        self.store.record(successor)
        path = _session_file(self.root, _NATIVE, self.brief.text, version="19.6.1")
        with self.assertRaisesRegex(LaunchError, "superseded"):
            activate_worker(self.store, self.intent, native_id=_NATIVE,
                            session_path=path, session_id=_NATIVE)


#: The observed OMP session UUID, distinct from the dispatch ``session_ref``.
_NATIVE = "51dba892-a066-4bd0-9ef7-9194fcfe674f"


class FirstRequestBinding(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ws2-request-")
        self.root = Path(self.tmp.name)
        self.intent, self.brief = _planned()

    def tearDown(self):
        self.tmp.cleanup()

    def test_brief_must_reach_the_first_request_on_both_omp_versions(self):
        for version in ("17.4.0", "19.6.1"):
            with self.subTest(version=version):
                path = _session_file(self.root, _NATIVE, self.brief.text, version=version)
                digest = verify_first_request(self.intent, path, _NATIVE,
                                              expected_text=self.brief.text)
                self.assertEqual(digest, self.intent.brief_sha256)

    def test_missing_brief_blocks_execution(self):
        path = _session_file(self.root, _NATIVE, "   ", version="17.4.0")
        with self.assertRaisesRegex(LaunchError, "no brief"):
            verify_first_request(self.intent, path, _NATIVE)

    def test_changed_brief_blocks_execution(self):
        path = _session_file(self.root, _NATIVE, self.brief.text + "\nEXTRA", version="19.6.1")
        with self.assertRaisesRegex(LaunchError, "does not carry the exact brief"):
            verify_first_request(self.intent, path, _NATIVE)
        with self.assertRaisesRegex(LaunchError, "brief changed"):
            verify_first_request(self.intent, path, _NATIVE, expected_text=self.brief.text)

    def test_an_unreadable_first_request_is_refused_not_skipped(self):
        # The first user turn carries non-text content, so it cannot be read as
        # the brief. The later turn does carry the brief; verification must fail
        # closed on the first turn rather than accept the later one.
        path = _session_file_with_first_content(
            self.root, _NATIVE, [{"type": "image", "source": {"data": "x"}}],
            self.brief.text, version="19.6.1")
        with self.assertRaisesRegex(LaunchError, "unreadable"):
            verify_first_request(self.intent, path, _NATIVE,
                                 expected_text=self.brief.text)
