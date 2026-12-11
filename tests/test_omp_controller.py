"""HB-3 controller transport and exact custody tests.

The subprocess fixture implements the pinned OMP 17.4 JSONL shapes. These
exercise real local IPC, child ownership, durable history and journal gates;
they are not a live OMP/model acceptance proof.
"""
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from otto.hosts import Binding, BindingStore, get_adapter
from otto.hosts.base import DeliveryStatus, LivenessStatus, RestartBudget
from otto.hosts import omp_controller as controller


# A bounded, disposable subprocess fixture, never a production OMP executable.
RPC_FIXTURE = r'''
import json, os, sys, time, uuid
from pathlib import Path
if sys.argv[1:] == ["--version"]:
    print("omp/17.4.0", flush=True)
    sys.exit(0)
assert sys.argv[1:4] == ["--mode", "rpc", "--resume"]
path = Path(sys.argv[4])
flag = path.with_suffix(".fixture")
log = path.with_suffix(".requests")
def mode():
    return flag.read_text().strip() if flag.exists() else "normal"
def rows():
    return [json.loads(x) for x in path.read_text().splitlines()]
def header():
    return next(x for x in rows() if x["type"] == "session")
def emit(v):
    print(json.dumps(v), flush=True)
def respond(q, data=None):
    emit(dict(type="response", id=q["id"], command=q["type"], success=True, data=data))
def append(role, text, parent):
    eid = uuid.uuid4().hex
    with path.open("a") as f:
        f.write(json.dumps(dict(type="message", id=eid, parentId=parent,
                     message=dict(role=role, content=[dict(type="text", text=text)]))) + "\n")
        f.flush()
        os.fsync(f.fileno())
    return eid
emit(dict(type="ready", protocolVersion=1, supportedProtocolVersions=[1, 2], maxFrameBytes=1048576))
for line in sys.stdin:
    q = json.loads(line)
    with log.open("a") as f:
        f.write(json.dumps(q) + "\n")
    m = mode()
    if m == "exit":
        sys.exit(7)
    if q["type"] == "get_state":
        messages = [x for x in rows() if x["type"] == "message"]
        respond(q, dict(sessionId=header()["id"] if m != "wrong-session" else str(uuid.uuid4()),
                   sessionFile=str(path) if m != "wrong-file" else str(path)+".other",
                   isStreaming=m == "busy", isCompacting=False, queuedMessageCount=0,
                   messageCount=len(messages)))
    elif q["type"] == "get_messages":
        respond(q, dict(messages=[x["message"] for x in rows() if x["type"] == "message"]))
    elif q["type"] == "prompt":
        if m == "exit-prompt":
            sys.exit(7)
        if m == "ambiguous":
            continue  # no native history or acknowledgement
        previous = [x["id"] for x in rows() if x["type"] == "message"]
        u = append("user", q["message"], previous[-1] if previous else None)
        append("assistant", "RUN-STATUS: WAITING", u)
        if m != "lost-ack":
            respond(q)
    else:
        emit(dict(type="response", id=q["id"], command=q["type"], success=False, error="unexpected"))
'''


class ControllerTransportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="otc-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve(strict=True)
        self.registry = self.root / "registry"
        self.registry.mkdir(mode=0o700)
        self.patch = patch.object(BindingStore, "_authority_dir", return_value=self.registry)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        for name, value in (("RPC_TIMEOUT", .75), ("DELIVERY_TIMEOUT", .25), ("STOP_TIMEOUT", 2)):
            p = patch.object(controller, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.exe = self.root / "omp-fixture"
        self.exe.write_text("#!" + sys.executable + "\n" + RPC_FIXTURE)
        self.exe.chmod(0o700)
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.store = BindingStore(self.state)
        self.errors = []
        self.servers = []
        self.addCleanup(self.shutdown_servers)
        self.adapter = self.serve(self.store)
        predecessor = subprocess.Popen([sys.executable, "-c", "pass"])
        self.dead_pid = predecessor.pid
        self.assertEqual(predecessor.wait(timeout=5), 0)

    def serve(self, store):
        def serve():
            try:
                controller.serve_controller(store, str(self.exe))
            except BaseException as exc:
                self.errors.append(exc)
        t = threading.Thread(target=serve, daemon=True)
        t.start()
        adapter = get_adapter("omp-controller", store=store)
        self.servers.append((t, adapter))
        end = time.monotonic() + 4
        while not (store.state_dir / "controller.sock").exists() and time.monotonic() < end:
            time.sleep(.01)
        self.assertTrue(t.is_alive(), self.errors)
        self.assertTrue((store.state_dir / "controller.sock").exists())
        return adapter

    def shutdown_servers(self):
        for t, adapter in reversed(self.servers):
            if t.is_alive():
                # Only test fixtures, no external process or live session.
                for record in adapter.store.transact(lambda d: list(d["bindings"].values()), save=False):
                    b = Binding.from_dict(record)
                    try:
                        adapter.stop(b)
                    except Exception:
                        pass
                try:
                    adapter.shutdown()
                except Exception:
                    pass
                t.join(3)
        self.assertFalse(self.errors, self.errors)
        self.assertFalse(any(t.is_alive() for t, _ in self.servers), "fixture supervisor did not cleanly exit")

    def binding(self, generation=1, bid="slot", actor="role"):
        session = str(uuid.uuid4())
        path = self.root / (session + ".jsonl")
        path.write_text(json.dumps({"type": "title", "v": 1, "title": "fixture", "pad": ""}) + "\n" +
                        json.dumps({"type": "session", "version": 3, "id": session, "cwd": str(self.root)}) + "\n")
        return Binding(bid, "omp-controller", run="disposable-run", actor=actor, session=session,
                       native_id=session, native_url=path.as_uri(), generation=generation, governing_owner="fixture-owner")

    def path(self, b):
        return controller._session_path(b)

    def mode(self, b, mode):
        self.path(b).with_suffix(".fixture").write_text(mode)

    def prompts(self, b):
        p = self.path(b).with_suffix(".requests")
        return [r for line in p.read_text().splitlines() if (r := json.loads(line))["type"] == "prompt"] if p.exists() else []

    def handoff(self, b, **overrides):
        return dict(predecessor_pid=self.dead_pid, confirmed_by=b.governing_owner,
                    retirement_evidence="fixture: exact predecessor stopped",
                    changes_evidence="fixture: accounted changes", confirmation_evidence="fixture: exclusive owner handoff") | overrides

    def start(self, b, **overrides):
        r = self.adapter.start(b, **self.handoff(b, **overrides))
        self.assertEqual(r.status, DeliveryStatus.ACCEPTED, r.reason)
        self.assertTrue(b.owned)
        return r

    def deliver(self, b, message_id="message", text="disposable test message"):
        return self.adapter.deliver(b, message_id, hashlib.sha256(text.encode()).hexdigest(), text)

    def process(self, b):
        return self.store.transact(lambda d: d.get("controller_processes", {}).get(controller._key(b)), save=False)

    def retire(self, b):
        return self.store.record_writer_retirement(b.binding_id, b.generation, b.governing_owner,
            b.governing_owner, b.session, retirement_evidence="fixture: exact process exited",
            changes_evidence="fixture: accounted", confirmation_evidence="fixture: owner")

    def absence(self, b):
        return self.store.record_schedule_absence(b.binding_id, b.generation, b.governing_owner,
            b.governing_owner, b.session, observed_at=time.time(), evidence="fixture: independently verified absence", absent=True)

    def test_exact_live_predecessor_refusal_and_wrong_target(self):
        b = self.binding()
        predecessor = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
        try:
            r = self.adapter.start(b, **self.handoff(b, predecessor_pid=predecessor.pid))
            self.assertEqual(r.status, DeliveryStatus.REFUSED, r.reason)
            self.assertIsNone(self.process(b))
            self.assertIsNone(self.store.get_binding(b.binding_id))
        finally:
            predecessor.terminate()
            predecessor.wait(timeout=5)
        r = self.adapter.start(b, **self.handoff(b, confirmed_by="wrong"))
        self.assertEqual(r.status, DeliveryStatus.REFUSED, r.reason)
        self.start(b)
        record = self.process(b)
        self.assertEqual(record["identity"]["session"], b.session)
        self.assertFalse(self.retire(b), "live controller cannot retire")
        for changes in ({"session": str(uuid.uuid4())}, {"generation": 2}, {"native_url": self.binding().native_url},
                        {"native_id": "wrong"}):
            wrong = Binding.from_dict(b.to_dict() | changes)
            self.assertEqual(self.deliver(wrong).status, DeliveryStatus.REFUSED)
            self.assertEqual(self.adapter.observe(wrong).status, LivenessStatus.BLOCKED)
            self.assertEqual(self.adapter.stop(wrong).status, DeliveryStatus.UNKNOWN)
        self.assertEqual(self.prompts(b), [])
        self.assertEqual(self.process(b), record)
        self.assertEqual(self.adapter.stop(b).status, DeliveryStatus.ACCEPTED)

    def test_correlated_wake_lost_ack_restart_and_generation(self):
        b = self.binding()
        self.start(b)
        self.mode(b, "lost-ack")
        r = self.deliver(b)
        self.assertEqual(r.status, DeliveryStatus.WOKEN, r.reason)
        receipt = json.loads(r.receipt)
        self.assertEqual((receipt["session"], receipt["generation"]), (b.session, 1))
        _, rows = controller._snapshot(b)
        native = {row["id"]: row for row in rows}
        self.assertEqual(native[receipt["assistant_entry"]]["parentId"], receipt["user_entry"])
        self.assertEqual(self.prompts(b)[0]["id"], receipt["attempt"])
        self.assertEqual(controller._message_text(native[receipt["user_entry"]]["message"]), self.prompts(b)[0]["message"])
        self.assertEqual(self.deliver(b).receipt, r.receipt)
        self.assertEqual(self.deliver(b, text="changed").status, DeliveryStatus.REFUSED)
        self.assertEqual(len(self.prompts(b)), 1)
        self.assertFalse(self.store.has_unresolved_delivery(b.binding_id, 1))
        self.assertEqual(self.adapter.observe(b).status, LivenessStatus.WAITING)
        self.assertTrue(self.adapter.capabilities(b)["wake"].supported)
        self.mode(b, "normal")
        self.assertEqual(self.adapter.stop(b).status, DeliveryStatus.ACCEPTED)
        self.assertTrue(self.retire(b))
        successor = self.binding(2)
        denied = self.adapter.start(successor, **self.handoff(successor))
        self.assertEqual(denied.status, DeliveryStatus.REFUSED, denied.reason)
        self.assertIsNone(self.process(successor))
        self.assertTrue(self.absence(b))
        self.assertTrue(self.store.schedule_accounted(b.binding_id, 1))
        self.start(successor)
        self.assertEqual(self.deliver(b).status, DeliveryStatus.REFUSED)
        r2 = self.deliver(successor)
        self.assertEqual(r2.status, DeliveryStatus.WOKEN, r2.reason)
        self.assertEqual(json.loads(r2.receipt)["generation"], 2)
        self.assertEqual(len(self.prompts(b)), 1)
        self.assertEqual(len(self.prompts(successor)), 1)
        self.assertEqual(self.adapter.stop(successor).status, DeliveryStatus.ACCEPTED)
        restarted = BindingStore(self.state)
        self.assertTrue(restarted.schedule_accounted(b.binding_id, 1))
        self.assertEqual(restarted.journal_find(b.binding_id, 1, "message")["receipt"], r.receipt)
        obs, rr = self.adapter.recover(successor, kind="waiting-resume")
        self.assertEqual(obs.status, LivenessStatus.BLOCKED)
        self.assertEqual(rr.status, DeliveryStatus.REFUSED)
        self.assertEqual(RestartBudget(restarted).consumed(b.binding_id), 0)

    def test_ambiguous_submission_is_not_resent_or_retired(self):
        b = self.binding()
        self.start(b)
        self.mode(b, "ambiguous")
        r = self.deliver(b)
        self.assertEqual(r.status, DeliveryStatus.UNKNOWN, r.reason)
        self.assertTrue(self.store.has_unresolved_delivery(b.binding_id, 1))
        self.assertEqual(self.adapter.observe(b).status, LivenessStatus.BLOCKED)
        self.assertEqual(self.deliver(b).status, DeliveryStatus.UNKNOWN)
        self.assertEqual(self.deliver(b, "new").status, DeliveryStatus.REFUSED)
        self.assertEqual(len(self.prompts(b)), 1)
        self.assertEqual(self.adapter.stop(b).status, DeliveryStatus.REFUSED)
        self.assertFalse(self.retire(b))
        self.assertEqual(self.adapter.recover(b)[0].status, LivenessStatus.BLOCKED)
        self.assertEqual(RestartBudget(self.store).consumed(b.binding_id), 0)
        # Fixture models a delayed durable native submission, not a caller receipt.
        entry = self.store.journal_find(b.binding_id, 1, "message")
        with self.path(b).open("a") as f:
            f.write(json.dumps({"type": "message", "id": "late-user", "parentId": None,
                "message": {"role": "user", "content": entry["payload"]}}) + "\n")
            f.write(json.dumps({"type": "message", "id": "late-reply", "parentId": "late-user",
                "message": {"role": "assistant", "content": "RUN-STATUS: WAITING"}}) + "\n")
        self.mode(b, "normal")
        fresh = get_adapter("omp-controller", store=BindingStore(self.state))
        self.assertEqual(fresh.reconcile(b, "message", entry["digest"]).status, DeliveryStatus.WOKEN)
        self.assertEqual(len(self.prompts(b)), 1)
        self.assertEqual(fresh.stop(b).status, DeliveryStatus.ACCEPTED)

    def test_restart_same_exact_session_and_budget(self):
        b = self.binding()
        self.start(b)
        self.assertEqual(self.deliver(b).status, DeliveryStatus.WOKEN)
        record = self.process(b)
        self.mode(b, "exit")
        self.assertEqual(self.adapter.observe(b).status, LivenessStatus.BLOCKED)
        # The owned fixture exits itself. Wait until the supervisor reaps it.
        self.mode(b, "normal")
        # poll via observe before recovery, never send a replacement prompt.
        end = time.monotonic() + 2
        while not controller._pid_gone(record["pid"]) and time.monotonic() < end:
            self.adapter.observe(b)
            time.sleep(.02)
        obs, r = self.adapter.recover(b, cap=1)
        self.assertEqual(r.status, DeliveryStatus.ACCEPTED, r.reason)
        self.assertEqual(obs.status, LivenessStatus.STARTING)
        after = self.process(b)
        self.assertEqual(after["identity"], record["identity"])
        self.assertNotEqual(after["pid"], record["pid"])
        self.assertEqual(RestartBudget(BindingStore(self.state)).consumed(b.binding_id), 1)
        self.assertEqual(len(self.prompts(b)), 1)
        self.assertEqual(self.adapter.stop(b).status, DeliveryStatus.ACCEPTED)

    def test_same_session_successor_and_supervisor_restart(self):
        b = self.binding()
        self.start(b)
        receipt = self.deliver(b)
        self.assertEqual(receipt.status, DeliveryStatus.WOKEN)
        with self.assertRaises(controller.ControllerError):
            self.adapter.shutdown()
        pid = self.process(b)["pid"]
        self.assertEqual(self.adapter.stop(b).status, DeliveryStatus.ACCEPTED)
        self.assertTrue(controller._pid_gone(pid))
        self.assertTrue(self.absence(b))
        self.assertTrue(self.retire(b))
        self.assertTrue(self.adapter.shutdown())
        self.servers[0][0].join(3)
        self.assertFalse(self.servers[0][0].is_alive())
        self.store = BindingStore(self.state)
        self.adapter = self.serve(self.store)
        successor = Binding.from_dict(b.to_dict() | {"generation": 2, "owned": False, "custody": ""})
        wrong = self.adapter.start(successor, **self.handoff(successor))
        self.assertEqual(wrong.status, DeliveryStatus.REFUSED, wrong.reason)
        self.assertIsNone(self.process(successor))
        self.start(successor, predecessor_pid=pid)
        self.assertEqual(self.process(successor)["predecessor"]["pid"], pid)
        self.assertEqual(self.deliver(b).status, DeliveryStatus.REFUSED)
        new = self.deliver(successor)
        self.assertEqual(new.status, DeliveryStatus.WOKEN)
        self.assertNotEqual(json.loads(new.receipt)["attempt"], json.loads(receipt.receipt)["attempt"])
        self.assertEqual(len(self.prompts(b)), 2)
        self.assertEqual(self.store.journal_find(b.binding_id, 1, "message")["receipt"], receipt.receipt)
        self.assertEqual(self.adapter.stop(successor).status, DeliveryStatus.ACCEPTED)

    def test_unresolved_child_exit_survives_supervisor_restart(self):
        b = self.binding()
        self.start(b)
        pid = self.process(b)["pid"]
        self.mode(b, "exit-prompt")
        r = self.deliver(b)
        self.assertEqual(r.status, DeliveryStatus.UNKNOWN, r.reason)
        self.assertTrue(self.store.has_unresolved_delivery(b.binding_id, 1))
        self.assertTrue(self.adapter.shutdown())
        self.servers[0][0].join(3)
        self.assertTrue(controller._pid_gone(pid))
        self.assertFalse(self.servers[0][0].is_alive())
        self.store = BindingStore(self.state)
        self.adapter = self.serve(self.store)
        self.assertEqual(self.adapter.observe(b).status, LivenessStatus.BLOCKED)
        self.assertEqual(self.deliver(b).status, DeliveryStatus.UNKNOWN)
        self.assertEqual(self.adapter.recover(b, cap=2)[0].status, LivenessStatus.BLOCKED)
        self.assertEqual(RestartBudget(self.store).consumed(b.binding_id), 0)
        self.assertFalse(self.retire(b))
        self.assertEqual(len(self.prompts(b)), 1)
        # The fixture has exited; unresolved journal remains. No signal,
        # synthetic retirement, replacement process or fabricated receipt.
        self.assertEqual(self.process(b)["pid"], pid)
        self.assertTrue(self.adapter.shutdown())
        self.servers[-1][0].join(3)

    def test_launch_requires_native_header_and_confirmed_rpc_identity(self):
        b = self.binding()
        original = self.path(b).read_text()
        self.path(b).write_text(original.replace(b.session, str(uuid.uuid4())))
        self.assertEqual(self.adapter.start(b, **self.handoff(b)).status, DeliveryStatus.REFUSED)
        self.assertIsNone(self.process(b))
        self.path(b).write_text(original)
        self.mode(b, "wrong-file")
        r = self.adapter.start(b, **self.handoff(b))
        self.assertEqual(r.status, DeliveryStatus.UNKNOWN, r.reason)
        record = self.process(b)
        self.assertEqual(record["phase"], "blocked")
        self.assertEqual(record["exit_code"], 0)
        self.assertTrue(controller._pid_gone(record["pid"]))
        self.assertEqual(self.adapter.observe(b).status, LivenessStatus.BLOCKED)
        self.assertFalse(self.retire(b))
        self.assertNotEqual(self.adapter.start(b, **self.handoff(b)).status, DeliveryStatus.ACCEPTED)
        self.assertEqual(self.process(b), record)
        self.assertEqual(len(self.prompts(b)), 0)

    def test_disconnected_client_cannot_replay_native_submission(self):
        b = self.binding()
        self.start(b)
        self.mode(b, "lost-ack")
        text = "disposable lost client response"
        digest = hashlib.sha256(text.encode()).hexdigest()
        req = {"op": "deliver", "binding": b.to_dict(), "args": {
            "message_id": "client-loss", "digest": digest, "text": text, "mode": "wake"}}
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.connect(str(self.state / "controller.sock"))
            conn.sendall(json.dumps(req).encode() + b"\n")
            # Close only after durable claim: the client never reads a receipt.
            end = time.monotonic() + 2
            while not self.store.journal_find(b.binding_id, 1, "client-loss") and time.monotonic() < end:
                time.sleep(.01)
            self.assertIsNotNone(self.store.journal_find(b.binding_id, 1, "client-loss"))
        fresh = get_adapter("omp-controller", store=BindingStore(self.state))
        result = fresh.reconcile(b, "client-loss", digest)
        self.assertEqual(result.status, DeliveryStatus.WOKEN, result.reason)
        self.assertEqual(fresh.deliver(b, "client-loss", digest, text).receipt, result.receipt)
        self.assertEqual(len(self.prompts(b)), 1)
        self.mode(b, "normal")
        self.assertEqual(fresh.stop(b).status, DeliveryStatus.ACCEPTED)

    def test_exact_scheduler_task_not_settled_by_stop_or_absence(self):
        from otto.hosts.schedule import plan_schedule
        b = self.binding()
        self.start(b)
        table = {"slots": [{"binding_id": b.binding_id, "generation": b.generation,
            "run": b.run, "role": b.actor, "session": b.session, "timezone": "UTC",
            "recurrence": "hourly", "due_minutes": [17, 47], "scope": "fixture",
            "check_in": "fixture check-in", "resource_policy": "sole writer"}]}
        plan = plan_schedule(b, table)
        observed = {**plan.identity(), **plan.semantic(), "native_id": "fixture-native-task",
                    "schedule_version": plan.schedule_version, "dialect": "cron5",
                    "native_expression": "17,47 * * * *", "observed_at": time.time(),
                    "evidence": "fixture independently verified exact scheduler task"}
        self.assertTrue(self.store.record_schedule_installation(plan, observed))
        result = self.adapter.schedule(b, table, installed={**observed, "observed_at": time.time() + .01})
        self.assertEqual(result["native_status"], "unsupported")
        self.assertEqual(result["installation"]["status"], "match")
        self.assertFalse(self.adapter.capabilities(b)["schedule"].supported)
        self.assertEqual(self.adapter.stop(b).status, DeliveryStatus.ACCEPTED)
        self.assertTrue(self.retire(b))
        self.assertTrue(self.absence(b))
        self.assertFalse(self.store.schedule_accounted(b.binding_id, 1))
        successor = self.binding(2)
        self.assertEqual(self.adapter.start(successor, **self.handoff(successor)).status, DeliveryStatus.REFUSED)
        self.assertIsNone(self.process(successor))
        self.assertTrue(self.store.record_schedule_release(b.binding_id, 1, b.governing_owner,
            b.governing_owner, b.session, previous=observed, observed_at=time.time() + .02,
            evidence="fixture independently verified exact disable", disabled=True))
        self.assertTrue(BindingStore(self.state).schedule_accounted(b.binding_id, 1))
        self.start(successor)
        self.assertEqual(self.adapter.stop(successor).status, DeliveryStatus.ACCEPTED)

    def test_cross_store_session_reservation_and_rpc_state_mismatch(self):
        b = self.binding()
        self.start(b)
        other = self.root / "other"
        other.mkdir(mode=0o700)
        store = BindingStore(other)
        adapter = self.serve(store)
        copy = Binding.from_dict(b.to_dict() | {"binding_id": "another", "owned": False, "custody": ""})
        r = adapter.start(copy, **self.handoff(copy))
        self.assertEqual(r.status, DeliveryStatus.REFUSED, r.reason)
        self.assertEqual(len(self.prompts(b)), 0)
        self.mode(b, "wrong-session")
        self.assertEqual(self.adapter.observe(b).status, LivenessStatus.BLOCKED)
        self.assertEqual(self.deliver(b).status, DeliveryStatus.REFUSED)
        self.mode(b, "wrong-file")
        self.assertEqual(self.adapter.observe(b).status, LivenessStatus.BLOCKED)
        self.assertEqual(self.deliver(b).status, DeliveryStatus.REFUSED)
        self.mode(b, "normal")
        self.assertEqual(self.adapter.stop(b).status, DeliveryStatus.ACCEPTED)


if __name__ == "__main__":
    unittest.main()
