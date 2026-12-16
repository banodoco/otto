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
from unittest.mock import Mock, patch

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
        # The fixture completes its own delayed prompt on a later RPC read.
        if m == "complete-late" and messages and messages[-1]["message"]["role"] == "user":
            append("assistant", "RUN-STATUS: WAITING", messages[-1]["id"])
            messages = [x for x in rows() if x["type"] == "message"]
        state = dict(sessionId=header()["id"] if m != "wrong-session" else str(uuid.uuid4()),
                     sessionFile=str(path) if m != "wrong-file" else str(path)+".other",
                     isStreaming=m == "busy", isCompacting=False, queuedMessageCount=0,
                     messageCount=len(messages))
        if m == "missing-count":
            state.pop("messageCount")
        if m == "bad-count":
            state["messageCount"] += 1
        respond(q, state)
    elif q["type"] == "get_messages":
        messages = [x["message"] for x in rows() if x["type"] == "message"]
        if m == "unstable-history":
            append("assistant", "RUN-STATUS: DONE", "unrelated-parent")
        if m == "mismatched-readback" and messages:
            messages[-1] = dict(role="assistant", content="RUN-STATUS: DONE")
        respond(q, dict(messages=messages))
    elif q["type"] == "prompt":
        if m == "exit-prompt":
            sys.exit(7)
        if m == "ambiguous":
            continue  # no native history or acknowledgement
        previous = [x["id"] for x in rows() if x["type"] == "message"]
        u = append("user", q["message"], previous[-1] if previous else None)
        if m != "accepted-only":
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
        # bind() publishes the path before chmod() and listen(). Wait for
        # this supervisor's real listener, including on a same-path restart.
        path = store.state_dir / "controller.sock"
        ready = threading.Event()
        listen = socket.socket.listen

        def listen_and_signal(server, *args, **kwargs):
            listen(server, *args, **kwargs)
            if threading.current_thread() is t and server.getsockname() == str(path):
                ready.set()

        def serve():
            try:
                controller.serve_controller(store, str(self.exe))
            except BaseException as exc:
                self.errors.append(exc)

        t = threading.Thread(target=serve, daemon=True)
        adapter = get_adapter("omp-controller", store=store)
        self.servers.append((t, adapter))
        with patch.object(socket.socket, "listen", listen_and_signal):
            t.start()
            self.assertTrue(ready.wait(4), self.errors or "fixture did not listen")
        self.assertTrue(t.is_alive(), self.errors)
        self.assertTrue(path.exists())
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

    def test_fresh_identity_requires_exact_owned_live_session(self):
        b = self.binding()
        self.start(b)
        nonce = str(uuid.uuid4())
        log = self.path(b).with_suffix(".requests")
        before = [json.loads(line) for line in log.read_text().splitlines()]
        identity = self.adapter.identity(b, nonce)
        self.adapter.identity(b, str(uuid.uuid4()))
        record = self.process(b)
        self.assertEqual(identity, {"nonce": nonce, "binding_id": b.binding_id, "run": b.run,
                                    "actor": b.actor, "generation": b.generation, "session": b.session,
                                    "pid": record["pid"], "launch_id": record["launch_id"], "live": True})
        requests = [json.loads(line) for line in self.path(b).with_suffix(".requests").read_text().splitlines()]
        self.assertEqual(len(requests), len(before) + 2)
        self.assertEqual([r["type"] for r in requests[-2:]], ["get_state", "get_state"])
        self.assertNotEqual(requests[-2]["id"], requests[-1]["id"])
        self.assertEqual(self.prompts(b), [])
        with self.assertRaises(controller.ControllerError):
            self.adapter.identity(Binding.from_dict(b.to_dict() | {"generation": b.generation + 1}), nonce)
        for changes in ({"actor": ""}, {"generation": True}):
            with self.assertRaises(controller.ControllerError):
                self.adapter.identity(Binding.from_dict(b.to_dict() | changes), nonce)
        with self.assertRaises(controller.ControllerError):
            self.adapter.identity(b, "not-a-uuid")
        with patch.object(self.adapter, "_call", return_value=identity | {"nonce": str(uuid.uuid4())}):
            with self.assertRaises(controller.ControllerError):
                self.adapter.identity(b, nonce)
        for changes in ({"extra": "private"}, {"live": 1}, {"pid": True}, {"launch_id": "bad"}):
            with patch.object(self.adapter, "_call", return_value=identity | changes):
                with self.assertRaises(controller.ControllerError):
                    self.adapter.identity(b, nonce)
        incomplete = b.to_dict()
        del incomplete["generation"]
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.connect(str(self.state / "controller.sock"))
            with conn.makefile("rwb") as stream:
                controller._wire_write(stream, {"op": "identity", "binding": incomplete, "args": {"nonce": nonce}})
                self.assertFalse(controller._wire_read(stream)["ok"])
        for mode in ("wrong-session", "wrong-file", "missing-count"):
            self.mode(b, mode)
            with self.assertRaises(controller.ControllerError):
                self.adapter.identity(b, str(uuid.uuid4()))
        self.mode(b, "normal")
        self.assertEqual(self.adapter.stop(b).status, DeliveryStatus.ACCEPTED)
        with self.assertRaises(controller.ControllerError):
            self.adapter.identity(b, str(uuid.uuid4()))

    def test_identity_refuses_child_exit_or_changed_launch_after_rpc(self):
        b = self.binding()
        child = Mock()
        child.child.pid = 12345
        child.child.poll.return_value = 0
        launch_id = uuid.uuid4().hex
        record = {"identity": controller._identity(b), "phase": "ready", "pid": child.child.pid,
                  "supervisor_pid": os.getpid(), "launch_id": launch_id, "receipt": launch_id}
        core = controller.ControllerHost(self.store)
        with patch.object(core, "_current", return_value=b), patch.object(core, "_process", return_value=(child, {})), \
             patch.object(core, "_record", return_value=record):
            with self.assertRaisesRegex(controller.ControllerError, "changed during identity read"):
                core.identity(b, str(uuid.uuid4()))
            child.child.poll.return_value = None
            record["receipt"] = uuid.uuid4().hex
            with self.assertRaisesRegex(controller.ControllerError, "changed during identity read"):
                core.identity(b, str(uuid.uuid4()))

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

    def test_receipt_persistence_failure_after_submission_is_unknown(self):
        # Both call paths, before and after the atomic store replacement. A
        # storage error must not be reported as affirmative non-submission.
        for path in ("deliver", "reconcile"):
            for after_write in (False, True):
                with self.subTest(path=path, after_write=after_write):
                    b = self.binding(bid="storage-" + path + str(after_write),
                                     actor="storage-" + path + str(after_write))
                    self.start(b)
                    text = "disposable persistence failure"
                    digest = hashlib.sha256(text.encode()).hexdigest()
                    if path == "reconcile":
                        self.mode(b, "ambiguous")
                        self.assertEqual(self.deliver(b, text=text).status, DeliveryStatus.UNKNOWN)
                        entry = self.store.journal_find(b.binding_id, 1, "message")
                        with self.path(b).open("a") as f:
                            f.write(json.dumps({"type": "message", "id": "accepted-user", "parentId": None,
                                "message": {"role": "user", "content": entry["payload"]}}) + "\n")
                            f.write(json.dumps({"type": "message", "id": "accepted-reply", "parentId": "accepted-user",
                                "message": {"role": "assistant", "content": "RUN-STATUS: WAITING"}}) + "\n")
                        self.mode(b, "normal")
                    original_save = BindingStore._save_locked
                    failed = []
                    def fail_settlement(store, data):
                        target = next((e for e in data["journal"].values()
                                       if e["binding_id"] == b.binding_id and e.get("state") == "woken"), None)
                        if target and not failed:
                            failed.append(target["attempt_id"])
                            if after_write:
                                original_save(store, data)
                            raise OSError("fixture: receipt persistence failed")
                        return original_save(store, data)
                    with patch.object(BindingStore, "_save_locked", fail_settlement):
                        result = (self.deliver(b, text=text) if path == "deliver"
                                  else self.adapter.reconcile(b, "message", digest))
                    self.assertEqual(len(failed), 1)
                    self.assertEqual(result.status, DeliveryStatus.UNKNOWN, result.reason)
                    self.assertEqual(result.receipt, "")
                    durable = BindingStore(self.state).journal_find(b.binding_id, 1, "message")
                    self.assertEqual(durable["attempt_id"], failed[0])
                    self.assertIn(durable["state"], ("pending", "unknown", "woken"))
                    self.assertEqual(durable["state"] == "woken", after_write)
                    self.assertEqual(len(self.prompts(b)), 1)
                    fresh = get_adapter("omp-controller", store=BindingStore(self.state))
                    # Visible replacement bytes aren't permission to claim a
                    # durable receipt while the storage failure persists.
                    if after_write:
                        failed.clear()
                        with patch.object(BindingStore, "_save_locked", fail_settlement):
                            still_unknown = fresh.reconcile(b, "message", digest)
                        self.assertEqual(still_unknown.status, DeliveryStatus.UNKNOWN)
                        self.assertEqual(still_unknown.receipt, "")
                        self.assertEqual(failed, [durable["attempt_id"]])
                    recovered = fresh.reconcile(b, "message", digest)
                    self.assertEqual(recovered.status, DeliveryStatus.WOKEN, recovered.reason)
                    self.assertEqual(json.loads(recovered.receipt)["attempt"], failed[0])
                    self.assertEqual(fresh.deliver(b, "message", digest, text).receipt, recovered.receipt)
                    if after_write:
                        self.assertEqual(recovered.receipt, durable["receipt"])
                    self.assertEqual(len(self.prompts(b)), 1)
                    self.assertFalse(self.store.has_unresolved_delivery(b.binding_id, 1))
                    self.assertEqual(fresh.stop(b).status, DeliveryStatus.ACCEPTED)

    def test_prepared_same_session_successor_checks_archived_stopped_predecessor(self):
        b = self.binding()
        self.start(b)
        self.assertEqual(self.deliver(b).status, DeliveryStatus.WOKEN)
        pid = self.process(b)["pid"]
        self.assertEqual(self.adapter.stop(b).status, DeliveryStatus.ACCEPTED)
        self.assertTrue(self.absence(b))
        self.assertTrue(self.retire(b))
        self.assertEqual(self.adapter.observe(b).status, LivenessStatus.STOPPED)
        self.assertTrue(self.adapter.shutdown())
        self.servers[0][0].join(3)
        self.store = BindingStore(self.state)
        self.adapter = self.serve(self.store)
        successor = Binding.from_dict(b.to_dict() | {"generation": 2, "owned": False, "custody": ""})
        self.assertTrue(self.store.put_binding(successor))
        self.assertTrue(self.store.first_custody_ready(successor))
        wrong = self.adapter.start(successor, **self.handoff(successor))
        self.assertEqual(wrong.status, DeliveryStatus.REFUSED, wrong.reason)
        self.assertIn("exact recorded stopped predecessor", wrong.reason)
        self.assertIsNone(self.process(successor))
        self.assertEqual(len(self.prompts(b)), 1)
        self.start(successor, predecessor_pid=pid)
        self.assertEqual(self.process(successor)["predecessor"]["pid"], pid)
        self.assertEqual(self.deliver(b).status, DeliveryStatus.REFUSED)
        before = self.store.heartbeat(b.binding_id)
        self.assertEqual(self.adapter.heartbeat(b, self.store).status, LivenessStatus.BLOCKED)
        self.assertEqual(self.store.heartbeat(b.binding_id), before)
        self.assertEqual(self.adapter.stop(successor).status, DeliveryStatus.ACCEPTED)
        # Independently prepared successor with the same UUID but a different
        # canonical file is not the recorded stopped native session either.
        other = self.binding(bid="uri-slot", actor="uri-role")
        self.start(other)
        other_pid = self.process(other)["pid"]
        self.assertEqual(self.adapter.stop(other).status, DeliveryStatus.ACCEPTED)
        self.assertTrue(self.absence(other))
        self.assertTrue(self.retire(other))
        alias = self.root / "different-session-file.jsonl"
        alias.write_text(self.path(other).read_text())
        bad = Binding.from_dict(other.to_dict() | {"generation": 2, "owned": False,
            "custody": "", "native_url": alias.as_uri()})
        self.assertTrue(self.store.put_binding(bad))
        denied = self.adapter.start(bad, **self.handoff(bad, predecessor_pid=other_pid))
        self.assertEqual(denied.status, DeliveryStatus.REFUSED, denied.reason)
        self.assertIn("exact recorded stopped predecessor", denied.reason)
        self.assertIsNone(self.process(bad))
        self.assertEqual(self.prompts(bad), [])

    def test_terminal_observation_requires_current_generation_and_stable_native_turn(self):
        b = self.binding()
        self.start(b)
        old = self.deliver(b)
        self.assertEqual(old.status, DeliveryStatus.WOKEN)
        self.assertEqual(self.adapter.observe(b).terminal_outcome, "WAITING")
        pid = self.process(b)["pid"]
        self.assertEqual(self.adapter.stop(b).status, DeliveryStatus.ACCEPTED)
        self.assertTrue(self.absence(b))
        self.assertTrue(self.retire(b))
        retired = self.adapter.observe(b)
        self.assertEqual(retired.status, LivenessStatus.STOPPED)
        self.assertEqual(retired.terminal_outcome, "")
        successor = Binding.from_dict(b.to_dict() | {"generation": 2, "owned": False, "custody": ""})
        self.start(successor, predecessor_pid=pid)
        idle = self.adapter.heartbeat(successor, self.store)
        self.assertEqual(idle.status, LivenessStatus.UNKNOWN, idle.reason)
        self.assertEqual(idle.terminal_outcome, "")
        self.assertIsNotNone(idle.controller_heartbeat_at)
        self.assertIsNone(idle.target_activity_at)
        before = self.store.heartbeat(b.binding_id)
        self.assertEqual(self.adapter.heartbeat(b, self.store).status, LivenessStatus.BLOCKED)
        self.assertEqual(self.store.heartbeat(b.binding_id), before)
        current = self.deliver(successor)
        self.assertEqual(current.status, DeliveryStatus.WOKEN)
        self.assertEqual(self.adapter.observe(successor).terminal_outcome, "WAITING")
        history = self.path(successor).read_text()
        for mode in ("missing-count", "bad-count", "mismatched-readback", "unstable-history"):
            with self.subTest(mode=mode):
                self.mode(successor, mode)
                obs = self.adapter.observe(successor)
                self.assertEqual(obs.status, LivenessStatus.UNKNOWN, obs.reason)
                self.assertEqual(obs.terminal_outcome, "")
                self.path(successor).write_text(history)
        self.mode(successor, "normal")
        self.assertEqual(self.adapter.observe(successor).terminal_outcome, "WAITING")
        # RPC text without its durable response identity cannot establish an outcome.
        no_id = [json.loads(line) for line in history.splitlines()]
        no_id[-1].pop("id")
        self.path(successor).write_text("".join(json.dumps(row) + "\n" for row in no_id))
        missing = self.adapter.observe(successor)
        self.assertEqual(missing.status, LivenessStatus.UNKNOWN)
        self.assertEqual(missing.terminal_outcome, "")
        self.path(successor).write_text(history)
        # A newer unrelated user/assistant turn isn't an Otto current claim.
        with self.path(successor).open("a") as f:
            f.write(json.dumps({"type": "message", "id": "other-user", "parentId": None,
                "message": {"role": "user", "content": "other turn"}}) + "\n")
            f.write(json.dumps({"type": "message", "id": "other-response", "parentId": "other-user",
                "message": {"role": "assistant", "content": "RUN-STATUS: DONE"}}) + "\n")
        self.assertEqual(self.adapter.observe(successor).status, LivenessStatus.UNKNOWN)
        self.assertEqual(self.adapter.observe(successor).terminal_outcome, "")
        self.assertEqual(len(self.prompts(b)), 2)
        self.assertEqual(self.adapter.stop(successor).status, DeliveryStatus.ACCEPTED)

    def test_late_correlated_wake_preserves_accepted_receipt(self):
        b = self.binding()
        self.start(b)
        self.mode(b, "accepted-only")
        accepted = self.deliver(b)
        self.assertEqual(accepted.status, DeliveryStatus.ACCEPTED, accepted.reason)
        original = self.store.journal_find(b.binding_id, 1, "message")
        self.assertIsNone(json.loads(accepted.receipt)["assistant_entry"])
        self.assertFalse(self.adapter.capabilities(b)["wake"].supported)
        self.assertEqual(self.adapter.observe(b).terminal_outcome, "")
        self.mode(b, "complete-late")
        fresh = get_adapter("omp-controller", store=BindingStore(self.state))
        later = fresh.reconcile(b, "message", accepted.digest)
        self.assertEqual(later.status, DeliveryStatus.ACCEPTED, later.reason)
        self.assertEqual(later.receipt, accepted.receipt)
        journal = BindingStore(self.state).journal_find(b.binding_id, 1, "message")
        wake = journal.pop("controller_wake_evidence")
        self.assertEqual(journal, original)
        correlated = json.loads(wake["receipt"])
        self.assertEqual(correlated["user_entry"], json.loads(accepted.receipt)["user_entry"])
        self.assertEqual(correlated["attempt"], original["attempt_id"])
        _, rows = controller._snapshot(b)
        native = {row["id"]: row for row in rows}
        self.assertEqual(native[correlated["assistant_entry"]]["parentId"], correlated["user_entry"])
        cap = fresh.capabilities(b)["wake"]
        self.assertTrue(cap.supported)
        self.assertEqual(cap.evidence, wake["receipt"])
        self.assertEqual(fresh.observe(b).terminal_outcome, "WAITING")
        self.assertEqual(self.deliver(b).receipt, accepted.receipt)
        self.assertEqual(BindingStore(self.state).journal_find(b.binding_id, 1, "message")["controller_wake_evidence"], wake)
        self.assertEqual(len(self.prompts(b)), 1)
        self.assertEqual(fresh.stop(b).status, DeliveryStatus.ACCEPTED)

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
