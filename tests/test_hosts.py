"""HB-3 behavioral tests: host adapter contract and OMP relay adapter."""

import base64
import hashlib
import json
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
import uuid
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto.hosts import Binding, BindingStore, RestartBudget, get_adapter
from otto.hosts.base import (CapabilityName, DeliveryResult, DeliveryStatus,
                             LivenessStatus)
from otto.hosts.omp_relay import (OmpRelayAdapter, RelayBackend,
                                  RelayUnavailable, _WebSocket,
                                  correlated_activation, marker_for)


# No test reads or writes the controller account's actual custody registry.
def setUpModule():
    global _registry_dir, _registry_patch
    _registry_dir = tempfile.TemporaryDirectory()
    _registry_patch = patch.object(BindingStore, "_authority_dir",
                                   return_value=Path(_registry_dir.name))
    _registry_patch.start()


def tearDownModule():
    _registry_patch.stop()
    _registry_dir.cleanup()


def confirm_absence(store, binding, *, at=None):
    return store.record_schedule_absence(binding.binding_id, binding.generation,
        binding.governing_owner, binding.governing_owner, binding.session,
        observed_at=time.time() if at is None else at,
        evidence="fixture: independently verified empty scheduler inventory", absent=True)


def confirm_retirement(store, binding):
    return store.record_writer_retirement(binding.binding_id, binding.generation,
        binding.governing_owner, binding.governing_owner, binding.session,
        retirement_evidence="fixture: writer actually stopped",
        changes_evidence="fixture: local changes accounted for",
        confirmation_evidence="fixture: governing owner receipt")


class _StampedList(list):
    """History list that stamps every entry with stable native evidence
    (id + native ``at`` time) at append/seed time, mimicking a target
    whose submitted messages carry stable native ids/timestamps.
    Entries seeded before a delivery therefore carry pre-boundary
    timestamps, entries appended by a send carry post-boundary ones."""

    def __init__(self, backend, iterable=()):
        self._backend = backend
        super().__init__()
        for entry in iterable:
            self.append(entry)

    def _stamp(self, entry, before):
        if isinstance(entry, dict):
            self._backend._stamp_entry(entry)
            if entry.get("role") == "assistant" and "parent_id" not in entry:
                user = next((e for e in reversed(before) if isinstance(e, dict)
                             and e.get("role") == "user"), None)
                entry["parent_id"] = user.get("id", "") if user else ""

    def append(self, entry):
        self._stamp(entry, self)
        super().append(entry)

    def extend(self, entries):
        for entry in entries:
            self.append(entry)

    def insert(self, index, entry):
        self._stamp(entry, self[:index])
        super().insert(index, entry)

    def __setitem__(self, index, entry):
        if isinstance(index, slice):
            stamped = []
            before = self[:index.start or 0]
            for e in entry:
                self._stamp(e, before + stamped)
                stamped.append(e)
            super().__setitem__(index, stamped)
        else:
            self._stamp(entry, self[:index])
            super().__setitem__(index, entry)


class _HistoryDict(dict):
    def __init__(self, backend):
        super().__init__()
        self._backend = backend

    def __setitem__(self, key, value):
        if isinstance(value, _StampedList) \
                and getattr(value, "_backend", None) is self._backend:
            super().__setitem__(key, value)
        else:
            super().__setitem__(
                key, _StampedList(self._backend, value or []))

    def setdefault(self, key, default=None):
        if key not in self:
            self[key] = default if default is not None else []
        return super().__getitem__(key)


class FakeBackend(RelayBackend):
    """Deterministic relay fake.

    ``history`` holds submitted user/assistant entries (the only evidence
    of acceptance); ``composer`` holds unsubmitted draft text;
    ``pages`` is the whole visible page text used by observe. ``active``
    is merely "a stop button is visible" (pre-existing activity), never
    correlated activation evidence.
    """

    def __init__(self):
        self.relay_instance = uuid.uuid4().hex
        self.endpoint = "fixture:" + uuid.uuid4().hex
        self.targets = {}   # id -> {"id","url","type"}
        self.pages = {}     # id -> visible text
        self.history = _HistoryDict(self)  # id -> submitted entries
        self._entry_n = 0
        self.composer = {}  # id -> unsubmitted draft text
        self.sent = []
        self.active = False
        self.down = False
        self.reads = 0
        self.list_calls = 0
        self.create_calls = 0
        self.close_calls = []
        self.submit_on_send = True
        self.respond_on_send = True
        self._n = 0

    def _stamp_entry(self, entry):
        if not isinstance(entry, dict):
            return
        if not entry.get("id"):
            self._entry_n += 1
            entry["id"] = f"m{self._entry_n}"
        if "at" not in entry and "timestamp" not in entry \
                and "ts" not in entry:
            entry["at"] = time.time()

    def _check(self):
        if self.down:
            raise RelayUnavailable("relay down")

    def relay_endpoint(self):
        return self.endpoint

    def version(self):
        self._check()
        return {"Browser": "Chrome/test", "RelayInstanceId": self.relay_instance,
                "webSocketDebuggerUrl": "ws://fixture/" + self.relay_instance}

    def list_targets(self):
        self._check()
        self.list_calls += 1
        return list(self.targets.values())

    def create_target(self, url):
        self._check()
        delay = getattr(self, "create_delay", 0)
        if delay:
            time.sleep(delay)
        self.create_calls += 1
        self._n += 1
        tid = f"T{self._n}"
        self.targets[tid] = {"id": tid, "url": url, "type": "page"}
        self.pages[tid] = ""
        self.history[tid] = []
        self.composer[tid] = ""
        return tid

    def close_target(self, target_id):
        self._check()
        self.close_calls.append(target_id)
        self.targets.pop(target_id, None)
        return True

    def send_text(self, target_id, text):
        self._check()
        delay = getattr(self, "send_delay", 0)
        if delay:
            time.sleep(delay)
        self.sent.append((target_id, text))
        if not self.submit_on_send:
            # Text sits in the composer, never submitted.
            self.composer[target_id] = text
            self.pages[target_id] = self.pages.get(target_id, "") + "\n" + text
            return
        self.history.setdefault(target_id, []).append(
            {"role": "user", "text": text})
        self.pages[target_id] = self.pages.get(target_id, "") + "\n" + text
        self.composer[target_id] = ""
        respond = getattr(self, "respond_on_send", True)
        if respond:
            reply = "assistant: noted"
            self.history[target_id].append({"role": "assistant", "text": reply})
            self.pages[target_id] += "\n" + reply
        self.active = getattr(self, "activate_on_send", respond)

    def read_text(self, target_id):
        self._check()
        self.reads += 1
        return self.pages.get(target_id, "")

    def history_entries(self, target_id):
        self._check()
        self.reads += 1
        # This fixture represents raw submitted Markdown rather than a
        # flattened rendered DOM. CDP never claims this provenance for innerText.
        return [{"status_source": "raw-markdown", **e}
                for e in self.history.get(target_id, [])]

    def activation_seen(self, target_id, marker):
        return self.active

    def activation_for(self, target_id, marker):
        return correlated_activation(self.history.get(target_id, []), marker)


def make(tmp, backend=None):
    store = BindingStore(Path(tmp))
    backend = backend or FakeBackend()
    return OmpRelayAdapter(backend=backend, store=store), backend, store


class CapabilitiesTest(unittest.TestCase):
    def test_only_evidenced_capabilities_advertised(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/x?hb3")
            adapter.start(b)
            pre = adapter.capabilities(b)
            self.assertFalse(pre["wake"].supported)
            self.assertFalse(pre["resume"].supported)
            self.assertEqual(adapter.deliver(b, "wake", "dw", "wake").status, DeliveryStatus.WOKEN)
            self.assertEqual(adapter.deliver(b, "resume", "dr", "resume", mode="resume").status,
                             DeliveryStatus.RESUMED)
            caps = adapter.capabilities(b)
            self.assertTrue(caps["start"].supported)
            self.assertTrue(caps["wake"].supported)
            self.assertTrue(caps["resume"].supported)
            self.assertFalse(caps["stop"].supported)  # tab close does not prove writer stop
            self.assertTrue(caps["observe"].supported)
            for name in ("queue", "interrupt", "schedule", "artifacts"):
                self.assertFalse(caps[name].supported, name)
            self.assertTrue(caps["start"].evidence)

    def test_unknown_when_relay_down_and_never_healthy(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
            self.assertEqual(adapter.start(b).status,
                             DeliveryStatus.ACCEPTED)
            backend.down = True
            caps = adapter.capabilities(Binding("b1", "omp-relay"))
            self.assertFalse(any(c.supported for c in caps.values()))
            result = adapter.deliver(b, "m1", "d1", "hi")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)

    def test_stop_not_advertised_for_adopted_tab(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            backend.targets["T9"] = {"id": "T9", "url": "https://chatgpt.com/c/abc",
                                     "type": "page"}
            b = Binding("b1", "omp-relay", native_id="T9",
                        native_url="https://chatgpt.com/c/abc")
            self.assertFalse(adapter.capabilities(b)["stop"].supported)
            self.assertEqual(adapter.stop(b).status, DeliveryStatus.REFUSED)


class StartCustodyTest(unittest.TestCase):
    def test_start_creates_and_records_owned_tab(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3-new")
            result = adapter.start(b)
            self.assertEqual(result.status, DeliveryStatus.ACCEPTED)
            self.assertTrue(b.owned)
            self.assertEqual(store.get_binding("b1").native_id, b.native_id)

    def test_start_adopts_only_exact_url_and_never_guesses(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            backend.targets["T1"] = {"id": "T1", "url": "https://chatgpt.com/c/abc",
                                     "type": "page"}
            b = Binding("b1", "omp-relay", native_id="T1",
                        native_url="https://chatgpt.com/c/abc")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            self.assertFalse(b.owned)
            # recorded target vanished, URL absent -> refuse, do not create/guess
            b2 = Binding("b2", "omp-relay", native_id="GONE",
                         native_url="https://chatgpt.com/c/gone")
            self.assertEqual(adapter.start(b2).status, DeliveryStatus.REFUSED)

    def test_wrong_recipient_tab_is_refused_and_not_sent(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            backend.targets["T1"] = {"id": "T1", "url": "https://chatgpt.com/c/other",
                                     "type": "page"}
            b = Binding("b1", "omp-relay", native_id="T1",
                        native_url="https://chatgpt.com/c/abc")
            result = adapter.deliver(b, "m1", "d1", "secret")
            self.assertEqual(result.status, DeliveryStatus.REFUSED)
            self.assertEqual(backend.sent, [])


class DeliveryTest(unittest.TestCase):
    def _started(self, adapter, **kw):
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3", **kw)
        adapter.start(b)
        return b

    def test_wake_accepted_and_woken_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.WOKEN)
            self.assertIn(marker_for("m1", "d1", "b1", 1), backend.pages[b.native_id])
            backend.active = False
            backend.respond_on_send = False
            result2 = adapter.deliver(b, "m2", "d2", "again")
            self.assertEqual(result2.status, DeliveryStatus.ACCEPTED)

    def test_resume_mode_in_same_native_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            result = adapter.deliver(b, "m1", "d1", "continue", mode="resume")
            self.assertEqual(result.status, DeliveryStatus.RESUMED)
            self.assertFalse(result.interrupted)

    def test_queue_mode_unsupported_not_simulated(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            result = adapter.deliver(b, "m1", "d1", "hi", mode="queue")
            self.assertEqual(result.status, DeliveryStatus.UNSUPPORTED)
            self.assertEqual(backend.sent, [])

    def test_journal_dedupes_and_reconcile_never_resends(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            first = adapter.deliver(b, "m1", "d1", "hello")
            sent_after_first = len(backend.sent)
            second = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(second.status, first.status)
            self.assertEqual(second.receipt, first.receipt)
            self.assertEqual(len(backend.sent), sent_after_first)
            rec = adapter.reconcile(b, "m1", "d1")
            self.assertEqual(rec.receipt, first.receipt)
            self.assertEqual(len(backend.sent), sent_after_first)

    def test_lost_acknowledgement_is_unknown_not_resent(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            original_read = backend.history_entries
            calls = {"n": 0}

            def blind_after_pre_read(tid):
                # First read is the pre-submission boundary snapshot;
                # the acknowledgement read after send is lost.
                calls["n"] += 1
                if calls["n"] == 1:
                    return original_read(tid)
                raise RelayUnavailable("read lost")

            backend.history_entries = blind_after_pre_read
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(len(backend.sent), 1)
            backend.history_entries = original_read
            # A retry of deliver on the unknown entry reconciles; it must
            # never send_text a second time.
            retry = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(retry.status, DeliveryStatus.ACCEPTED)
            self.assertEqual(len(backend.sent), 1)
            rec = adapter.reconcile(b, "m1", "d1")
            self.assertEqual(rec.status, DeliveryStatus.ACCEPTED)
            self.assertEqual(len(backend.sent), 1)

    def test_changed_payload_same_id_is_conflict_not_new_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            a = adapter.deliver(b, "m1", "d1", "one")
            self.assertEqual(len(backend.sent), 1)
            c = adapter.deliver(b, "m1", "d2", "two")
            self.assertEqual(c.status, DeliveryStatus.REFUSED)
            self.assertEqual(c.receipt, "")
            self.assertEqual(len(backend.sent), 1)
            entry = store.journal_find("b1", 1, "m1")
            self.assertEqual(entry["digest"], "d1")
            self.assertEqual(entry["receipt"], a.receipt)
            self.assertEqual(len(entry["conflicts"]), 1)
            self.assertEqual(entry["conflicts"][0]["digest"], "d2")
            # Reconcile of the changed payload likewise refuses, no receipt.
            rec = adapter.reconcile(b, "m1", "d2")
            self.assertEqual(rec.status, DeliveryStatus.REFUSED)
            self.assertEqual(len(backend.sent), 1)


class CorrectionCustodyTest(unittest.TestCase):
    def test_two_bindings_same_landing_url_create_distinct_tabs(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            landing = "https://chatgpt.com/"
            b1 = Binding("b1", "omp-relay", native_url=landing)
            b2 = Binding("b2", "omp-relay", native_url=landing)
            r1 = adapter.start(b1)
            r2 = adapter.start(b2)
            self.assertEqual(r1.status, DeliveryStatus.ACCEPTED)
            self.assertEqual(r2.status, DeliveryStatus.ACCEPTED)
            self.assertNotEqual(b1.native_id, b2.native_id)
            self.assertEqual(r1.receipt, f"created:{b1.native_id}")
            self.assertEqual(r2.receipt, f"created:{b2.native_id}")
            self.assertEqual(len(backend.targets), 2)

    def test_explicit_adoption_refuses_tab_owned_by_other_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b1 = Binding("b1", "omp-relay", native_url="https://chatgpt.com/")
            adapter.start(b1)
            b2 = Binding("b2", "omp-relay", native_url="https://chatgpt.com/",
                         custody="adopted")
            result = adapter.start(b2)
            self.assertEqual(result.status, DeliveryStatus.REFUSED)
            self.assertEqual(b2.native_id, "")
            self.assertEqual(len(backend.targets), 1)

    def test_explicit_adoption_ambiguous_url_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            for tid in ("TA", "TB"):
                backend.targets[tid] = {"id": tid, "url": "https://chatgpt.com/c/x",
                                        "type": "page"}
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/c/x",
                        custody="adopted")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.REFUSED)
            self.assertEqual(b.native_id, "")

    def test_explicit_adoption_unique_unowned_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            backend.targets["T9"] = {"id": "T9", "url": "https://chatgpt.com/c/x",
                                     "type": "page"}
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/c/x",
                        custody="adopted")
            result = adapter.start(b)
            self.assertEqual(result.status, DeliveryStatus.ACCEPTED)
            self.assertEqual(b.native_id, "T9")
            self.assertFalse(b.owned)
            self.assertEqual(store.get_binding("b1").native_id, "T9")

    def test_cross_binding_native_id_adoption_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b1 = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
            adapter.start(b1)
            b2 = Binding("b2", "omp-relay", native_id=b1.native_id,
                         native_url="https://example.com/?hb3", custody="adopted")
            self.assertEqual(adapter.start(b2).status, DeliveryStatus.REFUSED)

    def test_root_tab_cross_host_navigation_never_refreshed(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/")
            adapter.start(b)
            backend.targets[b.native_id]["url"] = "https://evil.example/c/stolen"
            result = adapter.deliver(b, "m1", "d1", "secret")
            self.assertEqual(result.status, DeliveryStatus.REFUSED)
            self.assertEqual(backend.sent, [])
            self.assertEqual(b.native_url, "https://chatgpt.com/")

    def test_root_tab_same_host_conversation_established_exactly(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/")
            adapter.start(b)
            original_send = backend.send_text
            def first_send(tid, text):
                original_send(tid, text)
                backend.targets[tid]["url"] = "https://chatgpt.com/c/abc"
            backend.send_text = first_send
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.WOKEN)
            self.assertEqual(store.get_binding("b1").native_url,
                             "https://chatgpt.com/c/abc")
            # From now on the conversation URL is exact custody.
            backend.targets[b.native_id]["url"] = "https://chatgpt.com/c/other"
            again = adapter.deliver(b, "m2", "d2", "secret")
            self.assertEqual(again.status, DeliveryStatus.REFUSED)
            self.assertEqual(len(backend.sent), 1)


class CrashRecoveryTest(unittest.TestCase):
    def test_crash_after_submit_pending_reconciles_without_resend(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
            adapter.start(b)
            # Exercise the real submission boundary: deliver() claims the
            # journal identity, the backend accepts the send, then the
            # controller dies before any result can be journaled. The
            # pending claim (with the exact payload) must survive.
            real_send = backend.send_text

            def crashing_send(tid, text):
                real_send(tid, text)
                raise RuntimeError("controller crashed after submit")

            backend.send_text = crashing_send
            with self.assertRaises(RuntimeError):
                adapter.deliver(b, "m1", "d1", "hello")
            backend.send_text = real_send
            self.assertEqual(len(backend.sent), 1)
            entry = store.journal_find("b1", 1, "m1")
            self.assertEqual(entry["state"], "pending")
            self.assertIn("[otto-delivery b1 g1 m1 d1]", entry["payload"])
            fresh = BindingStore(Path(tmp))
            adapter2 = OmpRelayAdapter(backend=backend, store=fresh)
            result = adapter2.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.ACCEPTED)
            self.assertEqual(len(backend.sent), 1)
            entry = fresh.journal_find("b1", 1, "m1")
            self.assertEqual(entry["state"], "accepted")
            self.assertEqual(entry["receipt"], result.receipt)

    def test_crash_after_submit_without_marker_pauses_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
            adapter.start(b)
            marker = marker_for("m1", "d1", "b1", 1)
            store.journal_pending("b1", "m1", "d1", marker, generation=1,
                                  payload=f"{marker}\nhello")
            fresh = BindingStore(Path(tmp))
            adapter2 = OmpRelayAdapter(backend=backend, store=fresh)
            result = adapter2.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(backend.sent, [])
            # Still paused on a second attempt: never an automatic resend.
            again = adapter2.deliver(b, "m1", "d1", "hello")
            self.assertEqual(again.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(backend.sent, [])


class JournalStoreTest(unittest.TestCase):
    def test_generation_is_part_of_delivery_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3",
                        session="writer-g1", governing_owner="owner-1")
            adapter.start(b)
            first = adapter.deliver(b, "m1", "d1", "one")
            self.assertEqual(len(backend.sent), 1)
            # Advancing an ACTIVE binding's generation without confirmed
            # retirement/transfer is refused and leaves the record intact.
            b.generation = 2
            self.assertFalse(store.put_binding(b))
            self.assertEqual(store.get_binding("b1").generation, 1)
            # A caller-supplied watermark merely CLAIMING confirmed
            # transfer is not proof and still cannot advance the
            # generation: only transfer evidence recorded in the store
            # by the governing owner, with old-writer retirement, can.
            b.watermark = {**(b.watermark or {}),
                           "custody_transfer": {"state": "confirmed",
                                                 "from_generation": 1}}
            self.assertFalse(store.put_binding(b))
            self.assertEqual(store.get_binding("b1").generation, 1)
            self.assertTrue(confirm_absence(store, store.get_binding("b1")))
            self.assertTrue(store.record_custody_transfer(
                "b1", 1, 2, governing_owner="owner-1",
                confirmed_by="owner-1", old_writer="writer-g1",
                old_writer_evidence="g1 writer retired, drain confirmed",
                new_writer="writer-g2", changes_evidence="g1 changes accounted for",
                confirmation_evidence="owner transfer receipt fixture"))
            # The old writer is retired before activating its successor.
            self.assertEqual(store.get_binding("b1").custody, "retired")
            self.assertFalse(store.put_binding(b))  # wrong successor writer
            b.session = "writer-g2"
            b.watermark = dict(store.get_binding("b1").watermark or {})
            self.assertTrue(store.put_binding(b))
            second = adapter.deliver(b, "m1", "d1", "one")
            self.assertEqual(len(backend.sent), 2)
            self.assertNotEqual(first.receipt, second.receipt)
            self.assertIsNotNone(store.journal_find("b1", 1, "m1"))
            self.assertIsNotNone(store.journal_find("b1", 2, "m1"))

    def test_stale_snapshot_writer_cannot_erase_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            store_a = BindingStore(Path(tmp))
            store_b = BindingStore(Path(tmp))  # snapshot taken before A writes
            key = store_a.journal_pending("b1", "m1", "d1", marker_for("m1", "d1"),
                                          generation=1)
            store_a.journal_result(key, DeliveryResult(
                DeliveryStatus.WOKEN, binding_id="b1", message_id="m1",
                digest="d1", receipt="r-receipt"))
            # B writes from its stale snapshot (heartbeat path).
            store_b.record_heartbeat("b1", 123.0)
            store_b.put_binding(Binding("b2", "omp-relay",
                                        native_url="https://example.com/?x"))
            fresh = BindingStore(Path(tmp))
            entry = fresh.journal_find("b1", 1, "m1")
            self.assertIsNotNone(entry)
            self.assertEqual(entry["receipt"], "r-receipt")
            self.assertEqual(entry["state"], "woken")
            self.assertEqual(fresh.heartbeat("b1")["controller"], 123.0)
            self.assertIsNotNone(fresh.get_binding("b2"))

    def test_concurrent_store_writers_preserve_each_other(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            def worker(n):
                store = BindingStore(Path(tmp))
                store.record_heartbeat(f"b{n}", float(n))
                store.journal_pending(f"b{n}", "m1", "d1",
                                      marker_for("m1", "d1"), generation=1)
            threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            fresh = BindingStore(Path(tmp))
            for n in range(8):
                self.assertEqual(fresh.heartbeat(f"b{n}")["controller"], float(n))
                self.assertIsNotNone(fresh.journal_find(f"b{n}", 1, "m1"))


class WakeEvidenceTest(unittest.TestCase):
    def _started(self, adapter, **kw):
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3", **kw)
        adapter.start(b)
        return b

    def test_composer_only_text_is_unknown_not_woken(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            # Reviewer scenario: page already active (stop button), the new
            # text never leaves the composer.
            backend.active = True
            backend.submit_on_send = False
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertIn(marker_for("m1", "d1", "b1", 1), backend.composer[b.native_id])
            self.assertEqual(backend.history[b.native_id], [])

    def test_stop_button_alone_is_not_correlated_activation(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            backend.active = True  # stop button from a previous turn
            backend.respond_on_send = False
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.ACCEPTED)

    def test_resume_without_correlated_turn_is_accepted_not_resumed(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            backend.respond_on_send = False
            result = adapter.deliver(b, "m1", "d1", "continue", mode="resume")
            self.assertEqual(result.status, DeliveryStatus.ACCEPTED)


class UniformCustodyTest(unittest.TestCase):
    def _navigated(self, tmp):
        adapter, backend, store = make(tmp)
        b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/c/abc")
        adapter.start(b)
        backend.targets[b.native_id]["url"] = "https://chatgpt.com/c/other"
        backend.pages[b.native_id] = "RUN-STATUS: BLOCKED foreign tab"
        return adapter, backend, store, b

    def test_navigated_tab_never_observed_stopped_or_reconciled(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _, b = self._navigated(tmp)
            reads = backend.reads
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
            self.assertEqual(obs.terminal_outcome, "")
            self.assertEqual(backend.reads, reads)
            stop = adapter.stop(b)
            self.assertEqual(stop.status, DeliveryStatus.REFUSED)
            self.assertEqual(backend.close_calls, [])
            self.assertIn(b.native_id, backend.targets)
            rec = adapter.reconcile(b, "m1", "d1")
            self.assertEqual(rec.status, DeliveryStatus.REFUSED)
            self.assertEqual(backend.reads, reads)
            sent = adapter.deliver(b, "m1", "d1", "secret")
            self.assertEqual(sent.status, DeliveryStatus.REFUSED)
            self.assertEqual(backend.sent, [])

    def test_retired_binding_refused_everywhere(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3",
                        session="writer", governing_owner="owner")
            adapter.start(b)
            self.assertEqual(adapter.stop(b).status, DeliveryStatus.UNKNOWN)
            self.assertTrue(confirm_retirement(store, b))
            self.assertEqual(store.get_binding("b1").custody, "retired")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.REFUSED)
            self.assertEqual(adapter.deliver(b, "m1", "d1", "x").status,
                             DeliveryStatus.REFUSED)
            self.assertEqual(adapter.stop(b).status, DeliveryStatus.REFUSED)
            self.assertEqual(adapter.observe(b).status, LivenessStatus.STOPPED)
            caps = adapter.capabilities(b)
            self.assertFalse(caps["wake"].supported)
            self.assertFalse(caps["start"].supported)


class RestartGateTest(unittest.TestCase):
    def _started(self, adapter):
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
        adapter.start(b)
        return b

    def test_exhaustion_blocks_automatic_recovery_before_host_ops(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            # The last diagnostic exhausts the bounded recovery cap now,
            # not at the next invocation; no native restart was performed.
            obs, result = adapter.recover(b, kind="crash", cap=1)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertEqual(RestartBudget(store).consumed("b1"), 1)
            lists = backend.list_calls
            creates = backend.create_calls
            obs, result = adapter.recover(b, kind="crash", cap=1)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertEqual(result.status, DeliveryStatus.REFUSED)
            self.assertIn("manual receiver", obs.next_mover)
            self.assertEqual(backend.list_calls, lists)
            self.assertEqual(backend.create_calls, creates)

    def test_cap_replacement_cannot_reset_exhausted_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            adapter.recover(b, kind="crash", cap=1)
            blocked = RestartBudget(store, cap=99).record("b1", "crash")
            self.assertEqual(blocked.status, LivenessStatus.BLOCKED)
            self.assertEqual(RestartBudget(store, cap=99).stored_cap("b1"), 1)
            obs, result = adapter.recover(b, kind="crash", cap=99)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertEqual(result.status, DeliveryStatus.REFUSED)

    def test_deliberate_resume_after_exhaustion_is_not_gated_or_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            adapter.recover(b, kind="crash", cap=1)
            consumed_before = RestartBudget(store).consumed("b1")
            # Deliberate resumes are not gated/counted, but readable
            # history still does not prove recovery of a recorded tab.
            obs, result = adapter.recover(b, kind="deliberate-resume", cap=1)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
            self.assertEqual(RestartBudget(store).consumed("b1"), consumed_before)
            obs, result = adapter.recover(b, kind="waiting-resume", cap=1)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(RestartBudget(store).consumed("b1"), consumed_before)


class ObservationTruthTest(unittest.TestCase):
    def _started(self, adapter):
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
        adapter.start(b)
        return b

    def test_unreadable_history_stays_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            def blind(tid):
                raise RelayUnavailable("page gone")
            backend.history_entries = blind
            backend.read_text = blind
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
            self.assertIsNone(obs.target_activity_at)

    def test_last_run_status_is_current_turn_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            backend.history[b.native_id] = [
                {"role": "user", "text": "first question"},
                {"role": "assistant", "text": "earlier turn\nRUN-STATUS: DONE"},
                {"role": "user", "text": "second question"},
                {"role": "assistant", "text": "RUN-STATUS: BLOCKED: current turn"},
            ]
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertEqual(obs.terminal_outcome, "BLOCKED")
            backend.history[b.native_id][3] = {
                "role": "assistant", "text": "current\nRUN-STATUS: DONE"}
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.DONE)
            self.assertEqual(obs.terminal_outcome, "DONE")

    def test_repeated_presence_never_refreshes_target_activity(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            for _ in range(3):
                obs = adapter.observe(b)
                self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
                self.assertIsNone(obs.target_activity_at)
            self.assertIsNone(store.heartbeat("b1").get("target_activity"))


class ExclusiveDeliveryTest(unittest.TestCase):
    def _started(self, adapter):
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
        adapter.start(b)
        return b

    def test_concurrent_same_identity_sends_exactly_once(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            backend.send_delay = 0.2
            barrier = threading.Barrier(2)
            results = {}

            def worker(n):
                other = Binding("b1", "omp-relay",
                                native_url="https://example.com/?hb3")
                barrier.wait()
                results[n] = adapter.deliver(other, "m1", "d1", "hello")

            threads = [threading.Thread(target=worker, args=(n,))
                       for n in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(len(backend.sent), 1)
            self.assertEqual(results[0].status, DeliveryStatus.WOKEN)
            self.assertEqual(results[1].status, DeliveryStatus.WOKEN)
            self.assertEqual(results[0].receipt, results[1].receipt)

    def test_concurrent_conflicting_digests_conflict_before_send(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            backend.send_delay = 0.2
            barrier = threading.Barrier(2)
            results = {}

            def worker(n):
                other = Binding("b1", "omp-relay",
                                native_url="https://example.com/?hb3")
                barrier.wait()
                results[n] = adapter.deliver(
                    other, "m1", f"d{n}", f"text-{n}")

            threads = [threading.Thread(target=worker, args=(n,))
                       for n in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            statuses = sorted(r.status.value for r in results.values())
            self.assertEqual(len(backend.sent), 1)
            self.assertEqual(statuses, ["refused", "woken"])
            winner = 0 if results[0].status == DeliveryStatus.WOKEN else 1
            entry = store.journal_find("b1", 1, "m1")
            self.assertEqual(entry["digest"], f"d{winner}")
            self.assertEqual(len(entry["conflicts"]), 1)
            self.assertEqual(entry["conflicts"][0]["digest"], f"d{1 - winner}")

    def test_settled_receipt_cannot_be_overwritten_by_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            first = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(first.status, DeliveryStatus.WOKEN)
            key = store.journal_key("b1", 1, "m1", "d1")
            store.journal_result(key, DeliveryResult(
                DeliveryStatus.UNKNOWN, binding_id="b1", message_id="m1",
                digest="d1", reason="late lost observation"))
            entry = store.journal_find("b1", 1, "m1")
            self.assertEqual(entry["state"], "woken")
            self.assertEqual(entry["receipt"], first.receipt)
            again = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(again.receipt, first.receipt)
            self.assertEqual(len(backend.sent), 1)


class ConcurrentCustodyTest(unittest.TestCase):
    def test_concurrent_starts_same_binding_create_one_tab(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            backend.create_delay = 0.2
            barrier = threading.Barrier(2)
            results = {}
            bindings = {}

            def worker(n):
                b = Binding("b1", "omp-relay",
                            native_url="https://example.com/?hb3")
                bindings[n] = b
                barrier.wait()
                results[n] = adapter.start(b)

            threads = [threading.Thread(target=worker, args=(n,))
                       for n in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(backend.create_calls, 1)
            self.assertEqual(len(backend.targets), 1)
            self.assertEqual(results[0].status, DeliveryStatus.ACCEPTED)
            self.assertEqual(results[1].status, DeliveryStatus.ACCEPTED)
            self.assertEqual(bindings[0].native_id, bindings[1].native_id)

    def test_uncertain_creation_ack_never_creates_second_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
            real_create = backend.create_target

            def lost_ack(url):
                real_create(url)  # the tab exists...
                raise RelayUnavailable("creation ack lost")

            backend.create_target = lost_ack
            first = adapter.start(b)
            self.assertEqual(first.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(backend.create_calls, 1)
            self.assertEqual(len(backend.targets), 1)
            persisted = store.get_binding("b1")
            self.assertEqual(
                persisted.watermark["creation_intent"]["state"], "pending")
            backend.create_target = real_create
            retry = adapter.start(Binding(
                "b1", "omp-relay", native_url="https://example.com/?hb3"))
            self.assertEqual(retry.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(backend.create_calls, 1)
            self.assertEqual(len(backend.targets), 1)

    def test_stale_put_cannot_replace_retired_or_newer_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, _, store = make(tmp)
            current = Binding("b1", "omp-relay", native_url="https://example.com/?hb3",
                              generation=2, session="writer", governing_owner="owner")
            self.assertEqual(adapter.start(current).status, DeliveryStatus.ACCEPTED)
            self.assertEqual(adapter.stop(current).status, DeliveryStatus.UNKNOWN)
            self.assertTrue(confirm_retirement(store, current))
            stale = Binding("b1", "omp-relay", native_id="T1",
                            native_url="https://example.com/?hb3",
                            generation=1, custody="created")
            self.assertFalse(store.put_binding(stale))
            active = Binding("b1", "omp-relay", native_id="T1",
                             native_url="https://example.com/?hb3",
                             generation=2, custody="created")
            self.assertFalse(store.put_binding(active))
            stored = store.get_binding("b1")
            self.assertEqual(stored.generation, 2)
            self.assertEqual(stored.custody, "retired")


class NativeAcceptanceTest(unittest.TestCase):
    def _started(self, adapter):
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
        adapter.start(b)
        return b

    def test_historical_marker_under_new_generation_not_acceptance(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3",
                        session="writer-g1", governing_owner="owner-1")
            adapter.start(b)
            first = adapter.deliver(b, "m1", "d1", "one")
            self.assertEqual(first.status, DeliveryStatus.WOKEN)
            b.generation = 2
            self.assertFalse(store.put_binding(b))  # unsafe advance refused
            b.watermark = {**(b.watermark or {}),
                           "custody_transfer": {"state": "confirmed",
                                                 "from_generation": 1}}
            self.assertFalse(store.put_binding(b))  # watermark claim != proof
            self.assertTrue(confirm_absence(store, store.get_binding("b1")))
            self.assertTrue(store.record_custody_transfer(
                "b1", 1, 2, governing_owner="owner-1",
                confirmed_by="owner-1", old_writer="writer-g1",
                old_writer_evidence="g1 writer retired", new_writer="writer-g2",
                changes_evidence="g1 changes accounted for",
                confirmation_evidence="owner transfer receipt fixture"))
            b.session = "writer-g2"
            b.watermark = dict(store.get_binding("b1").watermark or {})
            self.assertTrue(store.put_binding(b))
            rec = adapter.reconcile(b, "m1", "d1")
            self.assertEqual(rec.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(rec.receipt, "")
            self.assertEqual(len(backend.sent), 1)
            # Generation-less legacy journal entries likewise never match.
            self.assertIsNone(store.journal_get("b1", "m1", "d1", generation=9))

    def test_tampered_payload_is_not_acceptance(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)

            def tampering_send(tid, text):
                backend.sent.append((tid, text))
                marker = text.split("\n", 1)[0]
                backend.history[tid].append(
                    {"role": "user", "text": f"{marker}\nOTHER TEXT"})
                backend.history[tid].append(
                    {"role": "assistant", "text": "noted"})

            backend.send_text = tampering_send
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(result.receipt, "")

    def test_assistant_role_marker_is_not_acceptance(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            marker = marker_for("m1", "d1", "b1", 1)
            backend.history[b.native_id] = [
                {"role": "assistant", "text": f"{marker}\nhello"}]
            rec = adapter.reconcile(b, "m1", "d1")
            self.assertEqual(rec.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(rec.receipt, "")

    def test_intervening_user_turn_breaks_correlation(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)

            def intervening_send(tid, text):
                backend.sent.append((tid, text))
                backend.history[tid] = [
                    {"role": "user", "text": text},
                    {"role": "user", "text": "unrelated question"},
                    {"role": "assistant", "text": "answer to unrelated"}]

            backend.send_text = intervening_send
            result = adapter.deliver(b, "m1", "d1", "hello")
            # Accepted as submitted, but the later assistant turn answers
            # the intervening question, so no wake claim.
            self.assertEqual(result.status, DeliveryStatus.ACCEPTED)


class RecoveryProofTest(unittest.TestCase):
    def _started(self, adapter):
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
        adapter.start(b)
        return b

    def test_zero_cap_persisted_and_larger_cap_cannot_replace_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            lists = backend.list_calls
            obs, result = adapter.recover(b, kind="crash", cap=0)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertEqual(result.status, DeliveryStatus.REFUSED)
            self.assertEqual(backend.list_calls, lists)
            budget = RestartBudget(store, cap=99)
            self.assertEqual(budget.stored_cap("b1"), 0)
            obs, result = adapter.recover(b, kind="crash", cap=99)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertEqual(result.status, DeliveryStatus.REFUSED)
            self.assertEqual(RestartBudget(store).stored_cap("b1"), 0)

    def test_failed_target_recovery_not_starting_and_no_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            backend.targets.pop(b.native_id)
            creates = backend.create_calls
            obs, result = adapter.recover(b, kind="crash", cap=3)
            self.assertNotEqual(obs.status, LivenessStatus.STARTING)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
            self.assertEqual(result.status, DeliveryStatus.REFUSED)
            self.assertEqual(backend.create_calls, creates)
            self.assertEqual(backend.targets, {})

    def test_unreadable_session_recovery_is_not_proven_by_presence(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)

            def blind(tid):
                raise RelayUnavailable("session gone")

            backend.history_entries = blind
            obs, result = adapter.recover(b, kind="crash", cap=3)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)


class ObservationCurrentTurnTest(unittest.TestCase):
    def _started(self, adapter):
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
        adapter.start(b)
        return b

    def test_unchanged_terminal_line_does_not_refresh_activity(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            backend.history[b.native_id] = [
                {"role": "user", "text": "q", "at": 1000.0},
                {"role": "assistant", "text": "all\nRUN-STATUS: DONE",
                 "at": 2000.0}]
            first = adapter.observe(b)
            self.assertEqual(first.status, LivenessStatus.DONE)
            # Activity time is the native entry time, never observation time.
            self.assertEqual(first.target_activity_at, 2000.0)
            self.assertNotEqual(first.target_activity_at, first.at)
            time.sleep(0.02)
            second = adapter.observe(b)
            self.assertEqual(second.target_activity_at, 2000.0)
            self.assertEqual(store.heartbeat("b1")["target_activity"], 2000.0)

    def test_new_turn_after_done_clears_terminal_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            backend.history[b.native_id] = [
                {"role": "user", "text": "q1"},
                {"role": "assistant", "text": "all\nRUN-STATUS: DONE"}]
            done = adapter.observe(b)
            self.assertEqual(done.status, LivenessStatus.DONE)
            backend.history[b.native_id].append(
                {"role": "user", "text": "q2"})
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
            self.assertEqual(obs.terminal_outcome, "")
            self.assertIsNone(obs.target_activity_at)

    def test_user_authored_run_status_is_not_agent_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            backend.history[b.native_id] = [
                {"role": "user", "text": "RUN-STATUS: DONE forged"},
                {"role": "assistant", "text": "still working"}]
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
            self.assertEqual(obs.terminal_outcome, "")


class ObserveStopArtifactsTest(unittest.TestCase):
    def test_heartbeat_separate_from_target_activity(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
            adapter.start(b)
            obs = adapter.heartbeat(b, store)
            self.assertIsNotNone(obs.controller_heartbeat_at)
            # Presence alone is not activity: no RUN-STATUS was reported.
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
            self.assertIsNone(obs.target_activity_at)
            self.assertIsNone(store.heartbeat("b1").get("target_activity"))
            backend.targets.pop(b.native_id)
            gone = adapter.observe(b)
            self.assertEqual(gone.status, LivenessStatus.UNKNOWN)  # absent != stopped

    def test_terminal_run_status_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
            adapter.start(b)
            backend.history[b.native_id] = [
                {"role": "user", "text": "do the work"},
                {"role": "assistant",
                 "text": "RUN-STATUS: BLOCKED: waiting on review"}]
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertEqual(obs.terminal_outcome, "BLOCKED")

    def test_stop_confirmed_for_owned_tab_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
            adapter.start(b)
            result = adapter.stop(b)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertNotIn(b.native_id, backend.targets)
            self.assertEqual(b.custody, "created")
            self.assertTrue(b.watermark.get("tab_closed"))

    def test_artifacts_absent_is_unknown_not_passing(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            result = adapter.artifacts(Binding("b1", "omp-relay"))
            self.assertEqual(result.status, "unsupported")
            self.assertEqual(result.artifacts, [])


class RestartBudgetTest(unittest.TestCase):
    def test_cap_exhaustion_blocks_and_survives_supervisor_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = BindingStore(Path(tmp))
            budget = RestartBudget(store, cap=2)
            budget.record("b1", "crash")
            budget.record("b1", "crash")
            blocked = budget.record("b1", "crash")
            self.assertEqual(blocked.status, LivenessStatus.BLOCKED)
            self.assertIn("manual receiver", blocked.next_mover)
            # a fresh supervisor over the same store does not reset the cap
            again = RestartBudget(BindingStore(Path(tmp)), cap=2)
            self.assertEqual(again.consumed("b1"), 2)
            self.assertTrue(again.exhausted("b1"))
            self.assertEqual(again.record("b1", "crash").status, LivenessStatus.BLOCKED)

    def test_waiting_resume_does_not_consume_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            budget = RestartBudget(BindingStore(Path(tmp)), cap=1)
            obs = budget.record("b1", "waiting-resume")
            self.assertEqual(obs.status, LivenessStatus.WAITING)
            self.assertEqual(budget.consumed("b1"), 0)


class RegistryTest(unittest.TestCase):
    def test_unknown_adapter_is_an_error_not_healthy(self):
        with self.assertRaises(ValueError):
            get_adapter("no-such-host")


class HostCliTest(unittest.TestCase):
    def test_restart_cap_blocks_via_cli_and_unknown_adapter_refused(self):
        import io
        import json as jsonlib
        from contextlib import redirect_stderr, redirect_stdout
        from otto.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            # The final diagnostic reports BLOCKED immediately; further
            # calls are blocked before any host operation.
            BindingStore(Path(tmp)).put_binding(Binding(
                "b1", "omp-relay", native_url="https://example.com/?hb3"))
            payload = None
            for attempt in (1, 2, 3):
                out = io.StringIO()
                with redirect_stdout(out):
                    code = main(["host", "restart", "--binding-id", "b1",
                                 "--state-dir", tmp, "--cap", "2",
                                 "--base-url", "http://127.0.0.1:9", "--json"])
                self.assertEqual(code, 3, out.getvalue())
                payload = jsonlib.loads(out.getvalue())
                self.assertEqual(payload["status"], "unknown" if attempt == 1 else "blocked")
            self.assertEqual(payload["status"], "blocked")
            self.assertEqual(payload["recovery"]["status"], "refused")
            self.assertIn("restart cap exhausted", payload["recovery"]["reason"])
            # Cap replacement cannot reset the exhausted budget.
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["host", "restart", "--binding-id", "b1",
                             "--state-dir", tmp, "--cap", "99",
                             "--base-url", "http://127.0.0.1:9", "--json"])
            self.assertEqual(code, 3, out.getvalue())
            self.assertEqual(jsonlib.loads(out.getvalue())["status"], "blocked")
            with redirect_stderr(io.StringIO()):
                code = main(["host", "capabilities", "--adapter", "nope", "--json"])
            self.assertEqual(code, 1)

    def test_heartbeat_unknown_exits_3_via_cli(self):
        import io
        import json as jsonlib
        from contextlib import redirect_stdout
        from otto.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            BindingStore(Path(tmp)).put_binding(Binding(
                "b1", "omp-relay", native_url="https://example.com/?hb3"))
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["host", "heartbeat", "--binding-id", "b1",
                             "--state-dir", tmp,
                             "--base-url", "http://127.0.0.1:9", "--json"])
            self.assertEqual(code, 3, out.getvalue())
            self.assertEqual(jsonlib.loads(out.getvalue())["status"], "unknown")

    def test_start_rebinding_existing_binding_refused_via_cli(self):
        import io
        import json as jsonlib
        from contextlib import redirect_stdout
        from otto.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            BindingStore(Path(tmp)).put_binding(Binding(
                "b1", "omp-relay", native_id="T1",
                native_url="https://chatgpt.com/c/abc", custody="adopted"))
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["host", "start", "--binding-id", "b1",
                             "--state-dir", tmp,
                             "--url", "https://chatgpt.com/c/other", "--json"])
            self.assertEqual(code, 1, out.getvalue())
            payload = jsonlib.loads(out.getvalue())
            self.assertEqual(payload["status"], "refused")
            self.assertIn("refusing to rebind", payload["reason"])

    def test_tampered_cli_digest_refused_before_delivery(self):
        import io
        import json as jsonlib
        from contextlib import redirect_stdout
        from otto.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            BindingStore(Path(tmp)).put_binding(Binding(
                "b1", "omp-relay", native_url="https://example.com/?hb3"))
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["host", "deliver", "--binding-id", "b1",
                             "--message-id", "m1", "--digest", "deadbeef",
                             "--text", "hello", "--state-dir", tmp,
                             "--base-url", "http://127.0.0.1:9", "--json"])
            self.assertEqual(code, 1, out.getvalue())
            payload = jsonlib.loads(out.getvalue())
            self.assertEqual(payload["status"], "refused")
            self.assertIn("digest does not match", payload["reason"])

    def test_capabilities_unreachable_relay_reports_nothing_supported(self):
        import io
        import json as jsonlib
        from contextlib import redirect_stdout
        from otto.cli import main
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["host", "capabilities", "--base-url",
                         "http://127.0.0.1:9", "--json"])
        self.assertEqual(code, 0)
        caps = jsonlib.loads(out.getvalue())["capabilities"]
        self.assertFalse(any(c["supported"] for c in caps.values()))
        self.assertFalse(caps["artifacts"]["supported"])


    def test_cli_successor_requires_explicit_generation_and_writer(self):
        import io
        from contextlib import redirect_stdout
        from unittest.mock import patch
        from otto.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/c/owned",
                        session="old", governing_owner="owner")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            successor = Binding.from_dict(b.to_dict())
            self.assertTrue(confirm_absence(store, b))
            self.assertTrue(store.record_custody_transfer("b1", 1, 2, "owner", "owner", "old",
                "retirement", new_writer="new", changes_evidence="changes", confirmation_evidence="receipt"))
            successor.generation, successor.session = 2, "new"
            self.assertTrue(store.put_binding(successor))
            common = ["--binding-id", "b1", "--state-dir", tmp, "--json"]
            with patch("otto.hosts.get_adapter", return_value=adapter):
                for identity in ([], ["--generation", "2"],
                                 ["--generation", "2", "--session", "old"]):
                    for cmd, extra in (("deliver", ["--message-id", "m", "--text", "body"]),
                                       ("stop", []), ("start", ["--url", b.native_url])):
                        out = io.StringIO()
                        with redirect_stdout(out):
                            code = main(["host", cmd, *common, *identity, *extra])
                        self.assertEqual(code, 1, out.getvalue())
                        self.assertEqual(json.loads(out.getvalue())["status"], "refused")
                self.assertEqual(backend.sent, [])
                self.assertEqual(backend.close_calls, [])
                out = io.StringIO()
                with redirect_stdout(out):
                    code = main(["host", "deliver", *common, "--generation", "2", "--session", "new",
                                 "--message-id", "m", "--text", "body"])
                self.assertEqual(code, 0, out.getvalue())
                self.assertEqual(json.loads(out.getvalue())["status"], "woken")
                self.assertEqual(len(backend.sent), 1)


class WebSocketEofTest(unittest.TestCase):
    def _ws(self, pending, recv):
        class FakeSocket:
            def settimeout(self, _value):
                pass

            def sendall(self, _data):
                pass

        FakeSocket.recv = staticmethod(recv)
        ws = object.__new__(_WebSocket)
        ws.sock = FakeSocket()
        ws._pending = pending
        return ws

    def test_eof_mid_frame_raises_promptly_within_deadline(self):
        calls = []

        def eof_recv(_n):
            calls.append(1)
            return b""

        ws = self._ws(b"\x81\x05he", eof_recv)
        started = time.time()
        with self.assertRaises(RelayUnavailable) as caught:
            ws._recv_msg(time.monotonic() + 5)
        self.assertLess(time.time() - started, 2)
        self.assertIn("EOF", str(caught.exception))
        self.assertEqual(len(calls), 1)

    def test_eof_at_frame_header_raises(self):
        ws = self._ws(b"", lambda _n: b"")
        with self.assertRaises(RelayUnavailable) as caught:
            ws._recv_msg(time.monotonic() + 5)
        self.assertIn("EOF", str(caught.exception))

    def test_trickling_socket_is_bounded_by_deadline(self):
        state = {"first": True}

        def trickle(_n):
            time.sleep(0.05)
            if state["first"]:
                state["first"] = False
                return b"\x81\x7f"      # 127-length marker: 8 bytes follow
            return b"\x00"              # ...arriving too slowly forever

        ws = self._ws(b"", trickle)
        started = time.time()
        with self.assertRaises(RelayUnavailable) as caught:
            ws._recv_msg(time.monotonic() + 0.3)
        self.assertLess(time.time() - started, 2)
        self.assertIn("timed out", str(caught.exception))


class PublicSubmissionBoundaryTest(unittest.TestCase):
    """Round-4 regressions exercised through the public adapter API."""

    def _started(self, adapter):
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
        adapter.start(b)
        return b

    def test_missing_store_refuses_submission_and_sends_nothing(self):
        backend = FakeBackend()
        adapter = OmpRelayAdapter(backend=backend, store=None)
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
        # Storeless start/stop are native mutations without durable
        # custody: they refuse before any host call, creating nothing.
        self.assertEqual(adapter.start(b).status, DeliveryStatus.REFUSED)
        self.assertEqual(backend.create_calls, 0)
        self.assertEqual(adapter.stop(b).status, DeliveryStatus.REFUSED)
        self.assertEqual(backend.close_calls, [])
        result = adapter.deliver(b, "m1", "d1", "hello")
        self.assertEqual(result.status, DeliveryStatus.REFUSED)
        self.assertEqual(result.receipt, "")
        self.assertEqual(backend.sent, [])
        # Reconcile without a store/journal cannot manufacture a receipt.
        rec = adapter.reconcile(b, "m1", "d1")
        self.assertNotEqual(rec.status, DeliveryStatus.ACCEPTED)
        self.assertEqual(rec.receipt, "")

    def test_same_digest_changed_text_conflicts_never_reuses_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            first = adapter.deliver(b, "m1", "d1", "one")
            self.assertEqual(first.status, DeliveryStatus.WOKEN)
            # Same identity + same caller-supplied digest, changed text:
            # the persisted exact payload must conflict, not reuse.
            again = adapter.deliver(b, "m1", "d1", "two")
            self.assertEqual(again.status, DeliveryStatus.REFUSED)
            self.assertEqual(again.receipt, "")
            self.assertEqual(len(backend.sent), 1)

    def test_extended_and_marker_only_payloads_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)

            def extended_send(tid, text):
                backend.sent.append((tid, text))
                backend.history[tid].append(
                    {"role": "user", "text": text + " extra"})
                backend.history[tid].append(
                    {"role": "assistant", "text": "noted"})

            backend.send_text = extended_send
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(result.receipt, "")
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)

            def marker_only_send(tid, text):
                backend.sent.append((tid, text))
                marker = text.split("\n", 1)[0]
                backend.history[tid].append(
                    {"role": "user", "text": marker})
                backend.history[tid].append(
                    {"role": "assistant", "text": "noted"})

            backend.send_text = marker_only_send
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(result.receipt, "")

    def test_historical_same_generation_history_cannot_wake(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            payload = f"{marker_for('m1', 'd1', 'b1', 1)}\nhello"
            backend.history[b.native_id] = [
                {"role": "user", "text": payload},
                {"role": "assistant", "text": "historical answer"}]
            backend.submit_on_send = False  # current send stays in composer
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(result.receipt, "")
            self.assertIn(payload, backend.composer[b.native_id])

    def test_reconcile_without_journal_cannot_manufacture_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            payload = f"{marker_for('m1', 'd1', 'b1', 1)}\nhello"
            backend.history[b.native_id] = [
                {"role": "user", "text": payload},
                {"role": "assistant", "text": "answer"}]
            rec = adapter.reconcile(b, "m1", "d1")
            self.assertEqual(rec.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(rec.receipt, "")
            self.assertIsNone(store.journal_find("b1", 1, "m1"))

    def test_conflicting_caller_url_refused_not_substituted(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            outsider = Binding("b1", "omp-relay",
                               native_url="https://example.com/other")
            result = adapter.deliver(outsider, "m1", "d1", "secret")
            self.assertEqual(result.status, DeliveryStatus.REFUSED)
            self.assertEqual(backend.sent, [])


class PublicCustodyGuardTest(unittest.TestCase):
    def test_concurrent_conflicting_starts_create_one_tab(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            backend.create_delay = 0.2
            barrier = threading.Barrier(2)
            results = {}

            def worker(n):
                url = f"https://example.com/?hb3-{n}"
                b = Binding("b1", "omp-relay", native_url=url)
                barrier.wait()
                results[n] = adapter.start(b)

            threads = [threading.Thread(target=worker, args=(n,))
                       for n in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            statuses = sorted(r.status.value for r in results.values())
            self.assertEqual(statuses, ["accepted", "refused"])
            self.assertEqual(backend.create_calls, 1)
            self.assertEqual(len(backend.targets), 1)

    def test_uncertain_create_then_adopt_cannot_bypass(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay",
                        native_url="https://example.com/?hb3")
            real_create = backend.create_target

            def lost_ack(url):
                real_create(url)
                raise RelayUnavailable("creation ack lost")

            backend.create_target = lost_ack
            self.assertEqual(adapter.start(b).status, DeliveryStatus.UNKNOWN)
            backend.create_target = real_create
            adopter = Binding("b1", "omp-relay",
                              native_url="https://example.com/?hb3",
                              custody="adopted")
            result = adapter.start(adopter)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(adopter.native_id, "")
            self.assertEqual(len(backend.targets), 1)

    def test_create_returning_preexisting_owned_target_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            owner = Binding("b0", "omp-relay",
                            native_url="https://example.com/?hb3")
            self.assertEqual(adapter.start(owner).status,
                             DeliveryStatus.ACCEPTED)
            owned_id = owner.native_id
            backend.create_target = lambda url: owned_id
            b = Binding("b1", "omp-relay",
                        native_url="https://example.com/?hb3")
            result = adapter.start(b)
            self.assertEqual(result.status, DeliveryStatus.REFUSED)
            self.assertEqual(b.native_id, "")
            self.assertEqual(store.get_binding("b1").native_id, "")
            self.assertEqual(store.get_binding("b0").native_id, owned_id)


class PublicRecoveryTruthTest(unittest.TestCase):
    def _started(self, adapter):
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
        adapter.start(b)
        return b

    def test_readable_idle_empty_and_failed_targets_are_not_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)  # empty history, idle tab
            obs, result = adapter.recover(b, kind="crash", cap=3)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
            self.assertNotEqual(obs.status, LivenessStatus.STARTING)
            # Failed/evaluation-failure histories are equally unproven.
            backend.history[b.native_id] = [
                {"role": "user", "text": "q"},
                {"role": "assistant", "text": "RUN-STATUS: BLOCKED: failed"}]
            obs, result = adapter.recover(b, kind="crash", cap=3)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
            backend.history_entries = lambda tid: None
            obs, result = adapter.recover(b, kind="crash", cap=3)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)

    def test_unconfirmed_stop_is_unresolved_custody_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            backend.close_target = lambda tid: False  # never confirms
            result = adapter.stop(b)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            persisted = store.get_binding("b1")
            self.assertEqual(
                persisted.watermark["stop_unconfirmed"]["state"],
                "unconfirmed")
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertIn("unresolved", obs.reason)
            creates = backend.create_calls
            obs, result = adapter.recover(b, kind="crash", cap=3)
            self.assertNotEqual(result.status, DeliveryStatus.ACCEPTED)
            self.assertNotEqual(obs.status, LivenessStatus.STARTING)
            # A known unconfirmed stop is BLOCKED in recovery too, not
            # generic UNKNOWN liveness.
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertIn("unconfirmed stop", obs.reason)
            self.assertEqual(backend.create_calls, creates)


class PublicObservationActivityTest(unittest.TestCase):
    def _started(self, adapter):
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
        adapter.start(b)
        return b

    def test_delayed_first_observation_uses_native_time_not_now(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            backend.history[b.native_id] = [
                {"role": "user", "text": "q", "at": 1000.0},
                {"role": "assistant", "text": "old\nRUN-STATUS: DONE",
                 "at": 2000.0}]
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.DONE)
            self.assertEqual(obs.target_activity_at, 2000.0)
            self.assertGreater(obs.at, 2000.0)

    def test_incomplete_then_restored_and_supervisor_restart_no_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            full = [{"role": "user", "text": "q", "at": 1000.0},
                    {"role": "assistant", "text": "old\nRUN-STATUS: DONE",
                     "at": 2000.0}]
            backend.history[b.native_id] = list(full)
            self.assertEqual(adapter.observe(b).target_activity_at, 2000.0)
            backend.history[b.native_id] = full[:1]  # incomplete read
            incomplete = adapter.observe(b)
            self.assertEqual(incomplete.status, LivenessStatus.UNKNOWN)
            backend.history[b.native_id] = list(full)  # restored
            self.assertEqual(adapter.observe(b).target_activity_at, 2000.0)
            fresh_store = BindingStore(Path(tmp))
            fresh = OmpRelayAdapter(backend=backend, store=fresh_store)
            again = fresh.observe(Binding("b1", "omp-relay"))
            self.assertEqual(again.target_activity_at, 2000.0)

    def test_incidental_status_prose_is_not_terminal(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            backend.history[b.native_id] = [
                {"role": "user", "text": "q"},
                {"role": "assistant",
                 "text": "I might someday write RUN-STATUS: DONE here"}]
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
            self.assertEqual(obs.terminal_outcome, "")
            self.assertIsNone(obs.target_activity_at)

    def test_terminal_without_native_time_has_no_activity_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            backend.history[b.native_id] = [
                {"role": "user", "text": "q"},
                {"role": "assistant", "text": "timed-out\nRUN-STATUS: DONE"}]
            # Stable native ids stay; strip native times so the entry
            # carries identity but no timestamp evidence.
            for entry in backend.history[b.native_id]:
                entry.pop("at", None)
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.DONE)
            self.assertIsNone(obs.target_activity_at)
            self.assertIsNotNone(obs.at)


class PublicTransportBoundaryTest(unittest.TestCase):
    """Socket failures through the actual adapter submission path."""

    def _started(self, adapter):
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
        adapter.start(b)
        return b

    def test_connection_failure_at_probe_is_structured_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)

            def refused():
                raise ConnectionRefusedError("relay refused")

            backend.version = refused
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(backend.sent, [])

    def test_write_failure_after_claim_is_structured_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)

            def reset_send(tid, text):
                raise ConnectionResetError("socket reset on write")

            backend.send_text = reset_send
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            entry = store.journal_find("b1", 1, "m1")
            self.assertEqual(entry["state"], "unknown")

    def test_eof_after_submit_reconciles_without_resend(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            original_read = backend.history_entries
            calls = {"n": 0}

            def eof_after_submit(tid):
                calls["n"] += 1
                if calls["n"] == 1:
                    return original_read(tid)  # pre-submission boundary
                raise ConnectionResetError("EOF after submit")

            backend.history_entries = eof_after_submit
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(len(backend.sent), 1)
            backend.history_entries = original_read
            retry = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(retry.status, DeliveryStatus.ACCEPTED)
            self.assertEqual(len(backend.sent), 1)

    def _ws_with_pending(self, pending):
        class FakeSocket:
            def settimeout(self, _value):
                pass

            def sendall(self, _data):
                pass

            @staticmethod
            def recv(_n):
                return b""

        ws = object.__new__(_WebSocket)
        ws.sock = FakeSocket()
        ws._pending = pending
        return ws

    def _adapter_with_ws_history(self, tmp, pending, patch_limits=None):
        from otto.hosts import omp_relay as relay_mod
        adapter, backend, _ = make(tmp)
        b = self._started(adapter)
        real_read = backend.history_entries
        calls = {"n": 0}

        def ws_history(tid):
            calls["n"] += 1
            if calls["n"] == 1:
                return real_read(tid)
            return self._ws_with_pending(pending)._recv_msg(
                time.monotonic() + 5)

        backend.history_entries = ws_history
        return adapter, backend, b, relay_mod, patch_limits

    def test_oversize_frame_through_adapter_is_unknown(self):
        import struct as _struct
        header = b"\x81\x7f" + _struct.pack("!Q", 2_000_000) + b"ab"
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, b, _, _ = self._adapter_with_ws_history(
                tmp, header)
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(len(backend.sent), 1)

    def test_fragmented_cumulative_limit_through_adapter_is_unknown(self):
        from unittest import mock
        import struct as _struct

        def frame(fin_opcode, payload):
            return (bytes([fin_opcode]) + b"\x7e"
                    + _struct.pack("!H", len(payload)) + payload)

        pending = (frame(0x01, b"a" * 800) + frame(0x00, b"b" * 800)
                   + frame(0x80, b"c" * 800))
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, b, relay_mod, _ = \
                self._adapter_with_ws_history(tmp, pending)
            with mock.patch.object(relay_mod, "MAX_WS_FRAME_BYTES", 1024), \
                    mock.patch.object(relay_mod, "MAX_WS_MESSAGE_BYTES", 2048):
                result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(len(backend.sent), 1)

    def test_socket_connect_and_sendall_failures_are_relay_unavailable(self):
        from unittest import mock
        from otto.hosts import omp_relay as relay_mod
        with mock.patch.object(
                relay_mod.socket, "create_connection",
                side_effect=ConnectionRefusedError("no relay")):
            with self.assertRaises(RelayUnavailable):
                _WebSocket("ws://127.0.0.1:9/cdp")

        class BrokenSend:
            def sendall(self, _data):
                raise BrokenPipeError("write broke")

            def recv(self, _n):
                return b""

            def settimeout(self, _v):
                pass

        with mock.patch.object(relay_mod.socket, "create_connection",
                               return_value=BrokenSend()):
            with self.assertRaises(RelayUnavailable):
                _WebSocket("ws://127.0.0.1:9/cdp")
        # Frame writes normalize the same way.
        ws = self._ws_with_pending(b"")

        class BrokenFrameSend:
            def sendall(self, _data):
                raise ConnectionResetError("reset")

        ws.sock = BrokenFrameSend()
        with self.assertRaises(RelayUnavailable):
            ws._send_frame(b"hello")

    def test_handshake_applies_remaining_deadline_and_bounds(self):
        from unittest import mock
        from otto.hosts import omp_relay as relay_mod
        timeouts = []

        class Trickle:
            def sendall(self, _data):
                pass

            def settimeout(self, value):
                timeouts.append(value)

            def recv(self, _n):
                time.sleep(0.05)
                return b"x"

        with mock.patch.object(relay_mod.socket, "create_connection",
                               return_value=Trickle()):
            started = time.time()
            with self.assertRaises(RelayUnavailable) as caught:
                _WebSocket("ws://127.0.0.1:9/cdp", timeout=0.3)
            self.assertLess(time.time() - started, 2)
        self.assertIn("timed out", str(caught.exception))
        self.assertTrue(timeouts)
        self.assertTrue(all(0 < t <= 0.3 for t in timeouts))


class Round5RegressionTest(unittest.TestCase):
    """Round-5 blockers exercised through public adapter/store/CLI paths."""

    def _started(self, adapter):
        b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
        self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
        return b

    # 1. Durable boundary precedes any reconcilable claim.
    def test_crash_after_claim_before_send_stays_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            payload = f"{marker_for('m1', 'd1', 'b1', 1)}\nhello"
            backend.history[b.native_id] = [
                {"id": "hist1", "role": "user", "text": payload, "at": 1000.0},
                {"id": "hist2", "role": "assistant", "text": "answer",
                 "at": 1001.0}]

            def dying_send(tid, text):
                raise RuntimeError("controller died before send effect")

            backend.send_text = dying_send
            with self.assertRaises(RuntimeError):
                adapter.deliver(b, "m1", "d1", "hello")
            backend.send_text = FakeBackend.send_text.__get__(backend)
            entry = store.journal_find("b1", 1, "m1")
            self.assertEqual(entry["state"], "pending")
            self.assertEqual(entry["pre_ids"], ["hist1", "hist2"])
            self.assertIsNotNone(entry["boundary_at"])
            # The exact historical USER must never settle this attempt.
            rec = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(rec.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(rec.receipt, "")
            self.assertEqual(backend.sent, [])

    def test_legacy_pending_without_boundary_never_settles(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            payload = f"{marker_for('m1', 'd1', 'b1', 1)}\nhello"
            backend.history[b.native_id] = [
                {"id": "hist1", "role": "user", "text": payload, "at": 1000.0},
                {"id": "hist2", "role": "assistant", "text": "answer",
                 "at": 1001.0}]
            store.journal_pending("b1", "m1", "d1",
                                  marker_for("m1", "d1", "b1", 1),
                                  generation=1, payload=payload)
            rec = adapter.reconcile(b, "m1", "d1")
            self.assertEqual(rec.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(rec.receipt, "")
            self.assertEqual(backend.sent, [])

    def test_initial_probe_failure_cannot_settle_acceptance(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            payload = f"{marker_for('m1', 'd1', 'b1', 1)}\nhello"
            backend.history[b.native_id] = [
                {"id": "hist1", "role": "user", "text": payload, "at": 1000.0},
                {"id": "hist2", "role": "assistant", "text": "answer",
                 "at": 1001.0}]
            backend.down = True
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertIsNone(store.journal_find("b1", 1, "m1"))
            backend.down = False
            rec = adapter.reconcile(b, "m1", "d1")
            self.assertEqual(rec.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(rec.receipt, "")
            self.assertEqual(backend.sent, [])

    # 2. Stable native identity/timestamps gate acceptance.
    def test_incomplete_preread_restored_history_cannot_wake(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            payload = f"{marker_for('m1', 'd1', 'b1', 1)}\nhello"
            backend.history[b.native_id] = [
                {"id": "hist1", "role": "user", "text": payload, "at": 1000.0},
                {"id": "hist2", "role": "assistant", "text": "old answer",
                 "at": 1001.0}]
            real_history = backend.history_entries
            calls = {"n": 0}

            def incomplete_first(tid):
                calls["n"] += 1
                if calls["n"] == 1:
                    return []  # incomplete pre-read: boundary knows nothing
                return real_history(tid)

            backend.history_entries = incomplete_first
            backend.submit_on_send = False  # stays in composer
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertNotEqual(result.status, DeliveryStatus.WOKEN)
            self.assertEqual(result.receipt, "")
            self.assertIn(payload, backend.composer[b.native_id])

    def test_acceptance_without_stable_native_ids_stays_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)

            def unstamped_send(tid, text):
                backend.sent.append((tid, text))
                list.append(backend.history[tid],
                            {"role": "user", "text": text})
                list.append(backend.history[tid],
                            {"role": "assistant", "text": "noted"})

            backend.send_text = unstamped_send
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(result.receipt, "")

    # 3. Custody guards precede every native-id route.
    def test_pending_creation_guard_precedes_native_id_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay",
                        native_url="https://example.com/?hb3")
            real_create = backend.create_target

            def lost_ack(url):
                real_create(url)
                raise RelayUnavailable("creation ack lost")

            backend.create_target = lost_ack
            self.assertEqual(adapter.start(b).status, DeliveryStatus.UNKNOWN)
            backend.create_target = real_create
            created_id = next(iter(backend.targets))
            # Caller now supplies the created tab's native id: the
            # unresolved-creation guard must fire BEFORE verification.
            claimant = Binding("b1", "omp-relay", native_id=created_id,
                               native_url="https://example.com/?hb3",
                               custody="created", owned=True)
            self.assertEqual(adapter.start(claimant).status,
                             DeliveryStatus.UNKNOWN)
            result = adapter.deliver(claimant, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(backend.sent, [])

    def test_unregistered_binding_cannot_deliver(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            backend.targets["T9"] = {"id": "T9",
                                     "url": "https://chatgpt.com/c/abc",
                                     "type": "page"}
            backend.history["T9"] = []
            b = Binding("b9", "omp-relay", native_id="T9",
                        native_url="https://chatgpt.com/c/abc",
                        custody="adopted")
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.REFUSED)
            self.assertEqual(backend.sent, [])

    # 4. CLI identity conflicts refuse, never substitute.
    def test_cli_start_conflicting_identity_refused(self):
        import io
        import json as jsonlib
        from contextlib import redirect_stdout
        from otto.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            BindingStore(Path(tmp)).put_binding(Binding(
                "b1", "omp-relay", run="r1", actor="a1", session="s1",
                native_url="https://example.com/?hb3"))
            for extra in (["--run", "r2"], ["--actor", "a2"],
                          ["--session", "s2"]):
                out = io.StringIO()
                with redirect_stdout(out):
                    code = main(["host", "start", "--binding-id", "b1",
                                 "--state-dir", tmp,
                                 "--url", "https://example.com/?hb3",
                                 *extra, "--json"])
                self.assertEqual(code, 1, out.getvalue())
                payload = jsonlib.loads(out.getvalue())
                self.assertEqual(payload["status"], "refused")
                self.assertIn("conflicts with the recorded", payload["reason"])

    # 5. Stop intent precedes the native close.
    def test_controller_death_during_close_leaves_blocked_intent(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self._started(adapter)
            captured = {}

            def dying_close(tid):
                backend.targets.pop(tid, None)  # native effect happened
                persisted = store.get_binding("b1")
                captured["intent"] = (
                    persisted.watermark or {}).get("stop_unconfirmed")
                raise RuntimeError("controller died after close effect")

            backend.close_target = dying_close
            with self.assertRaises(RuntimeError):
                adapter.stop(b)
            # Intent was durable BEFORE the close effect.
            self.assertEqual(captured["intent"]["state"], "unconfirmed")
            fresh = OmpRelayAdapter(backend=backend,
                                    store=BindingStore(Path(tmp)))
            obs = fresh.observe(b)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            recovery, result = fresh.recover(b, kind="crash", cap=3)
            self.assertEqual(recovery.status, LivenessStatus.BLOCKED)
            self.assertNotEqual(result.status, DeliveryStatus.ACCEPTED)

    # 6. Immutable activity evidence; no resurrection of earlier DONE.
    def test_activity_evidence_immutable_for_unchanged_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = BindingStore(Path(tmp))
            first = store.record_activity_evidence(
                "b1", "fp-1", "id:turn1", 1000.0)
            again = store.record_activity_evidence(
                "b1", "fp-1", "id:turnOTHER", 2000.0)
            self.assertEqual(first, 1000.0)
            self.assertEqual(again, 1000.0)
            state = store.activity_state("b1")
            self.assertEqual(state["turn_id"], "id:turn1")
            self.assertEqual(state["target_activity"], 1000.0)

    def test_incomplete_history_cannot_resurrect_earlier_done(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            backend.history[b.native_id] = [
                {"id": "u1", "role": "user", "text": "q1", "at": 1000.0},
                {"id": "a1", "role": "assistant",
                 "text": "first\nRUN-STATUS: DONE", "at": 2000.0}]
            self.assertEqual(adapter.observe(b).status, LivenessStatus.DONE)
            turn1 = list(backend.history[b.native_id])
            backend.history[b.native_id].append(
                {"id": "u2", "role": "user", "text": "q2", "at": 3000.0})
            newer = adapter.observe(b)
            self.assertEqual(newer.status, LivenessStatus.UNKNOWN)
            # Incomplete read omits the newer turn entirely.
            backend.history[b.native_id] = list(turn1)
            stale = adapter.observe(b)
            self.assertEqual(stale.status, LivenessStatus.UNKNOWN)
            self.assertEqual(stale.terminal_outcome, "")
            # Restored current turn with its own DONE classifies again.
            restored = turn1 + [
                {"id": "u2", "role": "user", "text": "q2", "at": 3000.0},
                {"id": "a2", "role": "assistant",
                 "text": "second\nRUN-STATUS: DONE", "at": 4000.0}]
            backend.history[b.native_id] = restored
            done2 = adapter.observe(b)
            self.assertEqual(done2.status, LivenessStatus.DONE)
            self.assertEqual(done2.target_activity_at, 4000.0)

    def test_observe_without_stable_native_ids_stays_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            backend.history[b.native_id] = [
                {"role": "user", "text": "q"},
                {"role": "assistant", "text": "x\nRUN-STATUS: DONE"}]
            for entry in backend.history[b.native_id]:
                entry.pop("id", None)
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
            self.assertEqual(obs.terminal_outcome, "")


class _FakeRelayServer:
    """Minimal real HTTP-discovery + websocket-CDP relay for tests.

    Exercises ``CdpRelayBackend -> OmpRelayAdapter`` over real sockets:
    HTTP /json/version + /json/list, websocket handshake with a correct
    Sec-WebSocket-Accept, Target.* and Runtime.evaluate/Input.* calls.
    Modes corrupt one transport aspect: missing ws URL in version,
    oversize /json/list, bad handshake, non-object CDP frames, or a
    stray continuation frame.
    """

    def __init__(self, mode="ok"):
        import http.server
        import threading
        self.mode = mode
        self.instance_id = uuid.uuid4().hex
        self.targets = {}       # id -> {"id","url","type"}
        self.history = []       # submitted entries for the created tab
        self.inserted = []
        self.submitted_event = threading.Event()
        self._n = 0
        self._closed = False
        # Websocket listener first so its port can go in /json/version.
        self._ws_sock = socket.create_server(("127.0.0.1", 0))
        self.ws_port = self._ws_sock.getsockname()[1]
        self.ws_url = f"ws://127.0.0.1:{self.ws_port}/devtools/browser"
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, payload):
                body = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if outer.mode in ("trickle_headers", "trickle_body"):
                    if outer.mode == "trickle_headers":
                        chunks = [b"H"] + [b"T"] * 50
                    else:
                        chunks = [b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n"] + [b"x"] * 50
                    for chunk in chunks:
                        self.wfile.write(chunk)
                        self.wfile.flush()
                        time.sleep(0.06)
                    return
                if self.path == "/json/version":
                    if outer.mode == "missing_ws_url":
                        self._send({"Browser": "Chrome/test"})
                    else:
                        self._send({"Browser": "Chrome/test", "RelayInstanceId": outer.instance_id,
                                    "webSocketDebuggerUrl": outer.ws_url})
                elif self.path == "/json/list":
                    if outer.mode == "oversize_list":
                        self._send([{"id": "x", "type": "page",
                                     "url": "https://example.com/" + "a" * 2_000_000}])
                    else:
                        self._send(list(outer.targets.values()))
                else:
                    self.send_error(404)

        class _HTTPServer(http.server.ThreadingHTTPServer):
            def handle_error(self, request, client_address):
                pass  # oversize-mode clients abort mid-response by design

        self._http = _HTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self._http.server_address[1]}"
        self._threads = [
            threading.Thread(target=self._http.serve_forever, daemon=True),
            threading.Thread(target=self._ws_loop, daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    def close(self):
        self._closed = True
        try:
            self._http.shutdown()
            self._http.server_close()
        except OSError:
            pass
        try:
            self._ws_sock.close()
        except OSError:
            pass

    # -- websocket server side ----------------------------------------
    def _ws_loop(self):
        self._ws_sock.settimeout(0.2)
        while not self._closed:
            try:
                conn, _ = self._ws_sock.accept()
            except (socket.timeout, OSError):
                continue
            threading.Thread(target=self._ws_conn, args=(conn,),
                             daemon=True).start()

    @staticmethod
    def _send_frame(conn, payload: bytes, opcode=1):
        n = len(payload)
        if n < 126:
            hdr = struct.pack("!BB", 0x80 | opcode, n)
        elif n < 65536:
            hdr = struct.pack("!BBH", 0x80 | opcode, 126, n)
        else:
            hdr = struct.pack("!BBQ", 0x80 | opcode, 127, n)
        conn.sendall(hdr + payload)

    @staticmethod
    def _read_exact(conn, buf, n):
        while len(buf) < n:
            chunk = conn.recv(65536)
            if not chunk:
                raise ConnectionError("client closed")
            buf += chunk
        return buf[:n], buf[n:]

    def _ws_conn(self, conn):
        try:
            conn.settimeout(10)
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = conn.recv(4096)
                if not chunk:
                    return
                buf += chunk
            head, buf = buf.split(b"\r\n\r\n", 1)
            key = ""
            for line in head.decode("iso-8859-1", "replace").splitlines():
                if line.lower().startswith("sec-websocket-key:"):
                    key = line.split(":", 1)[1].strip()
            if self.mode == "bad_handshake":
                conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\n\r\n")
                return
            if self.mode == "trickle_handshake":
                for byte in b"HTTP/1.1 101 Switching Protocols\r\n":
                    conn.sendall(bytes([byte]))
                    time.sleep(0.06)
                return
            accept = base64.b64encode(hashlib.sha1(
                (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
            ).digest()).decode()
            conn.sendall((
                "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())
            pending_text = ""
            while True:
                header, buf = self._read_exact(conn, buf, 2)
                b0, b1 = header[0], header[1]
                opcode, ln = b0 & 0x0F, b1 & 0x7F
                if ln == 126:
                    raw, buf = self._read_exact(conn, buf, 2)
                    ln = struct.unpack("!H", raw)[0]
                elif ln == 127:
                    raw, buf = self._read_exact(conn, buf, 8)
                    ln = struct.unpack("!Q", raw)[0]
                mask = b""
                if b1 & 0x80:
                    mask, buf = self._read_exact(conn, buf, 4)
                payload, buf = self._read_exact(conn, buf, ln)
                if mask:
                    payload = bytes(c ^ mask[i % 4]
                                    for i, c in enumerate(payload))
                if opcode in (8, 9, 10):
                    continue
                try:
                    msg = json.loads(payload)
                except ValueError:
                    continue
                result, raw_override = self._handle(msg)
                if (msg.get("method") == "Input.dispatchKeyEvent"
                        and msg.get("params", {}).get("type") == "keyDown"):
                    if self.mode == "eof_after_submit":
                        return  # native effect happened, reply was lost
                    if self.mode == "oversize_after_submit":
                        conn.sendall(b"\x81\x7f" + struct.pack("!Q", 2_000_000))
                        return
                    if self.mode == "fragment_after_submit":
                        for opcode in (0x01, 0x00, 0x80):
                            conn.sendall(bytes([opcode, 126]) + struct.pack("!H", 3000) + b"x" * 3000)
                        return
                if msg.get("method") == "Input.insertText":
                    pending_text = (msg.get("params") or {}).get("text", "")
                    self.inserted.append(pending_text)
                if raw_override is not None:
                    conn.sendall(raw_override)
                    continue
                if self.mode == "nonobject_cdp" \
                        and msg.get("method") == "Runtime.evaluate":
                    self._send_frame(conn, b'["not", "an", "object"]')
                    continue
                if self.mode == "stray_continuation" \
                        and msg.get("method") == "Runtime.evaluate":
                    self._send_frame(conn, b"{}", opcode=0)
                    continue
                reply = {"id": msg.get("id"), "result": result or {}}
                self._send_frame(conn, json.dumps(reply).encode())
        except (ConnectionError, OSError):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _handle(self, msg):
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "Target.createTarget":
            self._n += 1
            tid = f"T{self._n}"
            self.targets[tid] = {"id": tid, "url": params.get("url", ""),
                                 "type": "page"}
            return {"targetId": tid}, None
        if method == "Target.closeTarget":
            self.targets.pop(params.get("targetId"), None)
            return {"success": True}, None
        if method == "Target.attachToTarget":
            return {"sessionId": "S1"}, None
        if method == "Runtime.evaluate":
            expr = params.get("expression", "")
            if "data-message-author-role" in expr:
                self.history_expression = expr
                if self.mode == "evaluation_exception":
                    return {"result": {"value": []}, "exceptionDetails": {"text": "evaluation failed"}}, None
                value = [dict(e) for e in self.history]
            elif "#prompt-textarea" in expr:
                value = not (self.mode == "composer_changed" and "=== " in expr and self.inserted)
            elif "document.body" in expr:
                value = "\n".join(e["text"] for e in self.history)
            else:
                value = False
            return {"result": {"value": value}}, None
        if method == "Input.insertText":
            return {}, None
        if method == "Input.dispatchKeyEvent":
            if params.get("type") == "keyDown" and self.inserted:
                text = self.inserted[-1]
                now = time.time()
                self._n += 1
                self.history.append(
                    {"role": "user", "text": text,
                     "id": f"m{self._n}-u", "timestamp": now})
                self.history.append(
                    {"role": "assistant", "text": "via cdp\nRUN-STATUS: DONE",
                     "rendered_html": "<p>via cdp<br>RUN-STATUS: DONE</p>",
                     "rendered_final_text": "via cdp\nRUN-STATUS: DONE",
                     "id": f"m{self._n}-a", "parent_id": f"m{self._n}-u",
                     "timestamp": now + 0.01})
                self.submitted_event.set()
            return {}, None
        return {}, None


class RealCdpPathTest(unittest.TestCase):
    """Full CdpRelayBackend -> OmpRelayAdapter paths over real sockets."""

    def _adapter(self, tmp, server):
        from otto.hosts.omp_relay import CdpRelayBackend
        store = BindingStore(Path(tmp))
        backend = CdpRelayBackend(server.base_url)
        return OmpRelayAdapter(backend=backend, store=store), store

    def test_real_cdp_submission_verification_and_observe(self):
        server = _FakeRelayServer()
        self.addCleanup(server.close)
        with tempfile.TemporaryDirectory() as tmp:
            adapter, _ = self._adapter(tmp, server)
            b = Binding("b1", "omp-relay",
                        native_url="https://example.com/?hb3")
            started = adapter.start(b)
            self.assertEqual(started.status, DeliveryStatus.ACCEPTED, started.reason)
            self.assertEqual(b.native_id, "T1")
            result = adapter.deliver(b, "m1", "d1", "hello via cdp")
            self.assertEqual(result.status, DeliveryStatus.WOKEN, result.reason)
            self.assertTrue(result.receipt)
            self.assertEqual(len(server.inserted), 1)
            self.assertIn("hello via cdp", server.inserted[0])
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.DONE, obs.reason)
            assistant_ts = server.history[-1]["timestamp"]
            self.assertEqual(obs.target_activity_at, assistant_ts)

    def test_real_cdp_rendered_examples_cannot_establish_terminal_status(self):
        """Use actual CDP transport and normalized rendered-browser history.

        Every example's flattened innerText is indistinguishable from a
        declaration. The native DOM fragment, not invented Markdown fences,
        determines whether the final line is an unquoted plain paragraph.
        """
        server = _FakeRelayServer()
        self.addCleanup(server.close)
        with tempfile.TemporaryDirectory() as tmp:
            adapter, store = self._adapter(tmp, server)
            b = Binding("b1", "omp-relay", native_url="https://example.com/c/test")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            examples = [
                ("<p>Example:</p><blockquote><p>RUN-STATUS: DONE</p></blockquote>", None),
                ("<p>Example:</p><pre><code>RUN-STATUS: DONE</code></pre>", None),
                ("<p>Example:</p><ul><li><p>RUN-STATUS: DONE</p></li></ul>", None),
                ("<p>Example:</p><p><code>RUN-STATUS: DONE</code></p>", "RUN-STATUS: DONE"),
                ("<p>Example:</p><div><p>RUN-STATUS: DONE</p></div>", None),
                (None, None),  # renderer missing/ambiguous; plain text is insufficient
                ("<p>Example:</p><p>RUN-STATUS: DONE</p>", None),  # no visible final-block evidence
                # Even a contradictory final-block summary cannot turn nested
                # rendered markup into a top-level paragraph.
                ("<blockquote><p>RUN-STATUS: DONE</p></blockquote>", "RUN-STATUS: DONE"),
            ]
            for i, (html, final_text) in enumerate(examples):
                with self.subTest(html=html):
                    now = time.time()
                    server.history.extend([
                        {"role": "user", "text": "Explain the expected format",
                         "id": f"u{i}", "timestamp": now},
                        {"role": "assistant", "text": "Example:\n\nRUN-STATUS: DONE",
                         "id": f"a{i}", "parent_id": f"u{i}", "timestamp": now + .01,
                         "rendered_html": html, "rendered_final_text": final_text}])
                    entries = adapter.backend.history_entries_checked(b.native_id, b.native_url)
                    self.assertEqual(entries[-1]["status_source"], "rendered-dom")
                    self.assertEqual(entries[-1]["rendered_html"], html)
                    self.assertEqual(entries[-1]["rendered_final_text"], final_text)
                    obs = adapter.observe(b)
                    self.assertEqual(obs.status, LivenessStatus.UNKNOWN, obs.reason)
                    self.assertEqual(obs.terminal_outcome, "")
                    self.assertIsNone(obs.target_activity_at)
            # Positive plain paragraph after a rendered example; the later
            # independently declared status, not the example, is evidence.
            now = time.time()
            server.history.extend([
                {"role": "user", "text": "Finish", "id": "u-final", "timestamp": now},
                {"role": "assistant", "id": "a-final", "parent_id": "u-final", "timestamp": now + .01,
                 "text": "Example:\nRUN-STATUS: DONE\n\nRUN-STATUS: BLOCKED: owner ruling needed",
                 "rendered_html": "<p>Example:</p><blockquote><p>RUN-STATUS: DONE</p></blockquote>"
                                  "<p>RUN-STATUS: BLOCKED: owner ruling needed</p>",
                 "rendered_final_text": "RUN-STATUS: BLOCKED: owner ruling needed"}])
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED, obs.reason)
            self.assertEqual(obs.terminal_outcome, "BLOCKED")
            self.assertEqual(obs.target_activity_at, now + .01)
            self.assertIn("root.innerHTML", server.history_expression)
            self.assertIn("rendered_final_text", server.history_expression)
            self.assertEqual(server.inserted, [])

    def test_real_cdp_missing_ws_url_is_structured_unknown(self):
        server = _FakeRelayServer(mode="missing_ws_url")
        self.addCleanup(server.close)
        with tempfile.TemporaryDirectory() as tmp:
            adapter, _ = self._adapter(tmp, server)
            b = Binding("b1", "omp-relay",
                        native_url="https://example.com/?hb3")
            # HTTP discovery works, so start cannot create (no ws URL):
            # structured UNKNOWN, never KeyError.
            result = adapter.start(b)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(b.native_id, "")

    def test_real_cdp_nonobject_and_fragmentation_failures_are_unknown(self):
        for mode in ("nonobject_cdp", "stray_continuation"):
            with self.subTest(mode=mode):
                server = _FakeRelayServer(mode=mode)
                self.addCleanup(server.close)
                with tempfile.TemporaryDirectory() as tmp:
                    adapter, _ = self._adapter(tmp, server)
                    b = Binding("b1", "omp-relay",
                                native_url="https://example.com/?hb3")
                    self.assertEqual(adapter.start(b).status,
                                     DeliveryStatus.ACCEPTED)
                    result = adapter.deliver(b, "m1", "d1", "hello")
                    self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
                    self.assertEqual(result.receipt, "")
                    self.assertEqual(server.inserted, [])

    def test_real_cdp_oversize_discovery_and_bad_handshake_are_unknown(self):
        for mode in ("oversize_list", "bad_handshake"):
            with self.subTest(mode=mode):
                server = _FakeRelayServer(mode=mode)
                self.addCleanup(server.close)
                with tempfile.TemporaryDirectory() as tmp:
                    adapter, _ = self._adapter(tmp, server)
                    b = Binding("b1", "omp-relay",
                                native_url="https://example.com/?hb3")
                    result = adapter.start(b)
                    self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
                    self.assertEqual(result.receipt, "")

class CumulativeInvariantTest(unittest.TestCase):
    """Handoff regressions through the public host/store boundary."""

    def started(self, adapter, **kw):
        b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/c/owned", **kw)
        self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
        return b

    def test_prepared_or_forged_binding_is_not_verified_custody(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            backend.targets["foreign"] = {"id": "foreign", "url": "https://chatgpt.com/c/foreign", "type": "page"}
            forged = Binding("b1", "omp-relay", native_id="foreign", native_url="https://chatgpt.com/c/foreign",
                             owned=True, custody="created")
            self.assertFalse(store.put_binding(forged))
            self.assertEqual(adapter.start(forged).status, DeliveryStatus.REFUSED)
            prepared = Binding("b1", "omp-relay", native_url=forged.native_url)
            self.assertTrue(store.put_binding(prepared))
            claimed = Binding("b1", "omp-relay", native_id="foreign", native_url=forged.native_url)
            self.assertEqual(adapter.deliver(claimed, "m", "d", "body").status, DeliveryStatus.REFUSED)
            self.assertEqual(adapter.stop(forged).status, DeliveryStatus.REFUSED)
            self.assertEqual(backend.sent, [])
            self.assertEqual(backend.close_calls, [])
            self.assertEqual(adapter.start(claimed).status, DeliveryStatus.ACCEPTED)
            self.assertFalse(store.get_binding("b1").owned)
            self.assertEqual(adapter.stop(claimed).status, DeliveryStatus.REFUSED)

    def test_failed_intent_write_never_creates_tab(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/")
            with patch.object(store, "_transition_binding", return_value=False):
                self.assertEqual(adapter.start(b).status, DeliveryStatus.UNKNOWN)
            self.assertEqual(backend.create_calls, 0)

    def test_stop_intent_cannot_be_erased_or_retried_by_stale_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self.started(adapter)
            stale_store = BindingStore(Path(tmp))
            stale = stale_store.get_binding("b1")
            def close_unconfirmed(tid):
                backend.close_calls.append(tid)
                return False
            backend.close_target = close_unconfirmed
            self.assertEqual(adapter.stop(b).status, DeliveryStatus.UNKNOWN)
            self.assertFalse(stale_store.put_binding(stale))
            stale_store.save()
            self.assertEqual(adapter.stop(stale).status, DeliveryStatus.UNKNOWN)
            self.assertEqual(backend.close_calls, [b.native_id])
            self.assertEqual(adapter.observe(stale).status, LivenessStatus.BLOCKED)
            obs, _ = adapter.recover(stale, cap=3)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertEqual(RestartBudget(store).consumed("b1"), 0)
            replacement = Binding("b1", "omp-relay", generation=2, native_url=b.native_url)
            self.assertFalse(store.put_binding(replacement))

    def test_created_landing_cannot_adopt_an_arbitrary_same_host_conversation(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            backend.targets[b.native_id]["url"] = "https://chatgpt.com/c/unrelated"
            self.assertEqual(adapter.deliver(b, "m", "d", "body").status, DeliveryStatus.REFUSED)
            self.assertEqual(adapter.observe(b).status, LivenessStatus.UNKNOWN)
            self.assertEqual(adapter.stop(b).status, DeliveryStatus.REFUSED)
            self.assertEqual(adapter.start(b).status, DeliveryStatus.REFUSED)
            self.assertEqual(store.get_binding("b1").native_url, "https://chatgpt.com/")
            self.assertEqual(backend.sent, [])
            self.assertEqual(backend.close_calls, [])

    def test_conversation_custody_exclusive_across_distinct_tab_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self.started(adapter)
            backend.targets["alias"] = {"id": "alias", "url": b.native_url + "?source=other", "type": "page"}
            other = Binding("b2", "omp-relay", native_id="alias", native_url=b.native_url + "?source=other", custody="adopted")
            self.assertEqual(adapter.start(other).status, DeliveryStatus.REFUSED)
            self.assertFalse(store.put_binding(other))
            self.assertEqual(adapter.start(Binding("b3", "omp-relay", native_url=b.native_url)).status,
                             DeliveryStatus.REFUSED)
            self.assertEqual(backend.create_calls, 1)

    def test_lost_creation_ack_blocks_cross_binding_adoption(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            create = backend.create_target
            def lost(url):
                create(url)
                raise RelayUnavailable("lost create ack")
            backend.create_target = lost
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.UNKNOWN)
            tid = next(iter(backend.targets))
            backend.targets[tid]["url"] = "https://chatgpt.com/c/moved"
            other = Binding("b2", "omp-relay", native_id=tid, native_url="https://chatgpt.com/c/moved", custody="adopted")
            self.assertEqual(adapter.start(other).status, DeliveryStatus.REFUSED)
            self.assertFalse(store.put_binding(other))
            self.assertEqual(adapter.start(Binding("b3", "omp-relay", native_url="https://chatgpt.com/")).status,
                             DeliveryStatus.UNKNOWN)
            self.assertEqual(backend.create_calls, 1)

    def test_transfer_requires_recorded_owner_and_writer_and_reserves_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self.started(adapter, governing_owner="owner", session="old")
            evidence = dict(new_writer="new", old_writer_evidence="retirement fixture",
                            changes_evidence="changes accounted for fixture",
                            confirmation_evidence="governing receipt fixture")
            self.assertFalse(store.record_custody_transfer("b1", 1, 2, "stranger", "stranger", "old", **evidence))
            self.assertFalse(store.record_custody_transfer("b1", 1, 2, "owner", "owner", "stranger", **evidence))
            self.assertFalse(store.record_custody_transfer("b1", 1, 2, "owner", "owner", "old",
                                                          **{**evidence, "confirmation_evidence": ""}))
            forged = store.get_binding("b1")
            forged.watermark["custody_transfer_confirmation"] = {"state": "confirmed", "from_generation": 1,
                                                                  "to_generation": 2}
            self.assertFalse(store.put_binding(forged))
            successor = Binding.from_dict(b.to_dict())
            self.assertTrue(confirm_absence(store, b))
            self.assertTrue(store.record_custody_transfer("b1", 1, 2, "owner", "owner", "old", **evidence))
            self.assertEqual(store.get_binding("b1").custody, "retired")
            self.assertEqual(adapter.deliver(b, "m", "d", "body").status, DeliveryStatus.REFUSED)
            self.assertEqual(adapter.observe(b).status, LivenessStatus.UNKNOWN)  # retired is not native stopped
            other = Binding("b2", "omp-relay", native_id=b.native_id, native_url=b.native_url, custody="adopted")
            self.assertEqual(adapter.start(other).status, DeliveryStatus.REFUSED)
            successor.generation, successor.session = 2, "new"
            self.assertTrue(store.put_binding(successor))
            self.assertEqual(adapter.deliver(successor, "m", "d", "body").status, DeliveryStatus.WOKEN)
            self.assertEqual(adapter.stop(b).status, DeliveryStatus.REFUSED)

    def test_transfer_and_replacement_refuse_unresolved_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self.started(adapter, governing_owner="owner", session="old")
            backend.submit_on_send = False
            self.assertEqual(adapter.deliver(b, "m", "d", "body").status, DeliveryStatus.UNKNOWN)
            self.assertFalse(store.record_custody_transfer("b1", 1, 2, "owner", "owner", "old", "retirement",
                new_writer="new", changes_evidence="changes", confirmation_evidence="owner receipt"))
            self.assertEqual(store.get_binding("b1").custody, "created")
            # Even a confirmed tab closure does not settle a pending delivery.
            self.assertEqual(adapter.stop(b).status, DeliveryStatus.UNKNOWN)
            self.assertFalse(confirm_retirement(store, b))
            self.assertFalse(store.put_binding(Binding("b1", "omp-relay", generation=2, native_url=b.native_url)))
            self.assertEqual(store.journal_find("b1", 1, "m")["state"], "unknown")

    def test_restored_future_dated_history_cannot_prove_fresh_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self.started(adapter)
            historic = f"{marker_for('m', 'd', 'b1', 1)}\nbody"
            backend.history[b.native_id] = [
                {"role": "user", "id": "old-u", "text": historic, "at": time.time() + 100},
                {"role": "assistant", "id": "old-a", "text": "old response", "at": time.time() + 101}]
            real_read = backend.history_entries
            calls = 0
            def incomplete(tid):
                nonlocal calls
                calls += 1
                return [] if calls == 1 else real_read(tid)
            backend.history_entries = incomplete
            backend.submit_on_send = False
            result = adapter.deliver(b, "m", "d", "body")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertNotEqual(store.journal_find("b1", 1, "m")["payload"], historic)
            self.assertEqual(adapter.reconcile(b, "m", "d").status, DeliveryStatus.UNKNOWN)
            self.assertEqual(len(backend.sent), 1)
            self.assertEqual(adapter.deliver(b, "next", "d2", "later").status, DeliveryStatus.UNKNOWN)
            self.assertEqual(len(backend.sent), 1)

    def test_missing_native_time_can_accept_but_not_invent_wake(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self.started(adapter)
            def send(tid, text):
                backend.sent.append((tid, text))
                list.append(backend.history[tid], {"role": "user", "id": "u", "text": text})
                # Native relation explicitly names a different (omitted) user turn.
                list.append(backend.history[tid], {"role": "assistant", "id": "a", "text": "RUN-STATUS: DONE",
                                                   "parent_id": "omitted-other-user"})
            backend.send_text = send
            result = adapter.deliver(b, "m", "d", "body", mode="resume")
            self.assertEqual(result.status, DeliveryStatus.ACCEPTED)
            self.assertTrue(result.receipt)
            self.assertFalse(adapter.capabilities(b)["resume"].supported)
            self.assertEqual(adapter.observe(b).status, LivenessStatus.UNKNOWN)
            self.assertIsNone(adapter.observe(b).target_activity_at)

    def test_whitespace_or_duplicate_exact_payload_is_not_acceptance(self):
        for variant in ("space", "duplicate"):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as tmp:
                adapter, backend, _ = make(tmp)
                b = self.started(adapter)
                def send(tid, text):
                    backend.sent.append((tid, text))
                    backend.history[tid].append({"role": "user", "text": text + (" " if variant == "space" else "")})
                    if variant == "duplicate":
                        backend.history[tid].append({"role": "user", "text": text})
                backend.send_text = send
                self.assertEqual(adapter.deliver(b, "m", "d", "body").status, DeliveryStatus.UNKNOWN)
                self.assertEqual(adapter.reconcile(b, "m", "d").receipt, "")
                self.assertEqual(len(backend.sent), 1)

    def test_activity_frontier_advances_on_acceptance_before_observation(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self.started(adapter)
            backend.history[b.native_id] = [{"role": "user", "id": "old-u", "text": "old", "at": 1000},
                                            {"role": "assistant", "id": "old-a", "text": "old\nRUN-STATUS: DONE", "at": 2000}]
            self.assertEqual(adapter.observe(b).status, LivenessStatus.DONE)
            old = list(backend.history[b.native_id])
            backend.respond_on_send = False
            self.assertEqual(adapter.deliver(b, "m", "d", "body").status, DeliveryStatus.ACCEPTED)
            current = list(backend.history[b.native_id])
            backend.history[b.native_id] = old
            # Even a changed old fingerprint must not resurrect its native turn.
            backend.history[b.native_id][-1]["text"] = "RUN-STATUS: BLOCKED: old"
            fresh = OmpRelayAdapter(backend=backend, store=BindingStore(Path(tmp)))
            self.assertEqual(fresh.observe(b).status, LivenessStatus.UNKNOWN)
            backend.history[b.native_id] = current
            backend.history[b.native_id].append({"role": "assistant", "text": "new\nRUN-STATUS: DONE"})
            self.assertEqual(fresh.observe(b).status, LivenessStatus.DONE)
            self.assertNotEqual(store.activity_state("b1")["current_turn"], "id:old-u")

    def test_same_native_message_never_refreshes_time_even_if_status_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self.started(adapter)
            backend.history[b.native_id] = [{"role": "user", "id": "u", "text": "q", "at": 1000},
                                            {"role": "assistant", "id": "a", "text": "RUN-STATUS: RUNNING", "at": 2000}]
            self.assertEqual(adapter.observe(b).target_activity_at, 2000)
            backend.history[b.native_id][-1].update(text="RUN-STATUS: DONE", at=9999)
            done = adapter.heartbeat(b, store)
            self.assertEqual(done.status, LivenessStatus.DONE)
            self.assertEqual(done.target_activity_at, 2000)
            store.record_heartbeat("b1", time.time(), target_activity_at=99999)
            self.assertEqual(store.heartbeat("b1")["target_activity"], 2000)
            backend.history[b.native_id][-1].update(text="RUN-STATUS: RUNNING")
            self.assertEqual(adapter.observe(b).status, LivenessStatus.UNKNOWN)

    def test_prepared_binding_recovery_never_creates_or_claims_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/")
            self.assertTrue(store.put_binding(b))
            obs, result = adapter.recover(b, cap=1)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(backend.create_calls, 0)
            obs, _ = adapter.recover(b, cap=99)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertEqual(RestartBudget(store).consumed("b1"), 1)

    def test_receipt_write_failure_keeps_attempt_reconcilable_not_successful(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self.started(adapter)
            with patch.object(store, "journal_result", side_effect=OSError("disk write failed")):
                result = adapter.deliver(b, "m", "d", "body")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(result.receipt, "")
            self.assertEqual(store.journal_find("b1", 1, "m")["state"], "pending")
            self.assertEqual(adapter.reconcile(b, "m", "d").status, DeliveryStatus.ACCEPTED)
            self.assertEqual(len(backend.sent), 1)

    def test_status_example_inside_code_fence_is_not_agent_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self.started(adapter)
            backend.history[b.native_id] = [
                {"role": "user", "text": "show status syntax"},
                {"role": "assistant", "text": "Example:\n```\nRUN-STATUS: DONE\n```"}]
            self.assertEqual(adapter.observe(b).status, LivenessStatus.UNKNOWN)


    def test_store_legacy_boundary_cannot_be_added_after_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = self.started(adapter)
            marker = marker_for("m", "d", "b1", 1)
            payload = marker + "\nbody"
            key = store.journal_pending("b1", "m", "d", marker, payload=payload)
            store.journal_attach_boundary(key, 0, [], boundary_at=time.time() - 10)
            backend.history[b.native_id].append({"role": "user", "text": payload})
            self.assertEqual(adapter.reconcile(b, "m", "d").status, DeliveryStatus.UNKNOWN)
            store.journal_forget(key)
            self.assertIsNotNone(store.journal_find("b1", 1, "m"))
            self.assertEqual(adapter.deliver(b, "m", "d", "body").status, DeliveryStatus.UNKNOWN)
            self.assertEqual(backend.sent, [])


class CumulativeRealTransportTest(unittest.TestCase):
    _adapter = RealCdpPathTest._adapter
    # These are additional full backend-to-adapter paths on local disposable
    # sockets, rather than substitutes for CdpRelayBackend methods.
    def test_eof_after_submission_reconciles_exact_attempt(self):
        server = _FakeRelayServer()
        self.addCleanup(server.close)
        with tempfile.TemporaryDirectory() as tmp:
            adapter, store = self._adapter(tmp, server)
            b = Binding("b1", "omp-relay", native_url="https://example.com/c/test")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            server.mode = "eof_after_submit"
            result = adapter.deliver(b, "m", "d", "body")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(len(server.inserted), 1)
            self.assertEqual(store.journal_find("b1", 1, "m")["state"], "unknown")
            server.mode = "ok"
            rec = adapter.reconcile(b, "m", "d")
            self.assertEqual(rec.status, DeliveryStatus.ACCEPTED)
            self.assertEqual(len(server.inserted), 1)

    def test_http_trickle_deadline_includes_headers_and_body(self):
        from unittest.mock import patch
        from otto.hosts import omp_relay
        for mode in ("trickle_headers", "trickle_body"):
            with self.subTest(mode=mode):
                server = _FakeRelayServer(mode=mode)
                self.addCleanup(server.close)
                with tempfile.TemporaryDirectory() as tmp, patch.object(omp_relay, "HTTP_DEADLINE_SECONDS", 0.25):
                    adapter, _ = self._adapter(tmp, server)
                    b = Binding("b1", "omp-relay", native_url="https://example.com/c/test")
                    began = time.monotonic()
                    result = adapter.start(b)
                    self.assertLess(time.monotonic() - began, 1.5)
                    self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
                    self.assertEqual(server.targets, {})

    def test_real_websocket_write_failure_after_effect_reconciles(self):
        from unittest.mock import patch
        server = _FakeRelayServer()
        self.addCleanup(server.close)
        with tempfile.TemporaryDirectory() as tmp:
            adapter, store = self._adapter(tmp, server)
            b = Binding("b1", "omp-relay", native_url="https://example.com/c/test")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            connect = socket.create_connection

            class LostWriteReply:
                def __init__(self, sock):
                    self.sock = sock
                    self.writes = 0

                def __getattr__(self, name):
                    return getattr(self.sock, name)

                def sendall(self, data):
                    self.writes += 1
                    self.sock.sendall(data)
                    # Upgrade, attach, composer probe, insert, composer
                    # recheck, Enter. Fail the write acknowledgement only
                    # after bytes for the native submission have been sent.
                    if self.writes == 6:
                        raise BrokenPipeError("write outcome lost")

            def wrapped_connect(address, *args, **kwargs):
                sock = connect(address, *args, **kwargs)
                return LostWriteReply(sock) if address[1] == server.ws_port else sock

            with patch.object(socket, "create_connection", side_effect=wrapped_connect):
                result = adapter.deliver(b, "m", "d", "body")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertTrue(server.submitted_event.wait(2))
            self.assertEqual(store.journal_find("b1", 1, "m")["state"], "unknown")
            self.assertEqual(adapter.reconcile(b, "m", "d").status, DeliveryStatus.ACCEPTED)
            self.assertEqual(len(server.inserted), 1)

    def test_real_websocket_oversize_and_fragmented_replies_after_submission(self):
        from unittest.mock import patch
        from otto.hosts import omp_relay
        for mode in ("oversize_after_submit", "fragment_after_submit"):
            with self.subTest(mode=mode):
                server = _FakeRelayServer()
                self.addCleanup(server.close)
                with tempfile.TemporaryDirectory() as tmp:
                    adapter, _ = self._adapter(tmp, server)
                    b = Binding("b1", "omp-relay", native_url="https://example.com/c/test")
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    server.mode = mode
                    with patch.object(omp_relay, "MAX_WS_FRAME_BYTES", 4096), \
                            patch.object(omp_relay, "MAX_WS_MESSAGE_BYTES", 8192):
                        result = adapter.deliver(b, "m", "d", "body")
                    self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
                    self.assertTrue(server.submitted_event.is_set())
                    server.mode = "ok"
                    self.assertEqual(adapter.reconcile(b, "m", "d").status, DeliveryStatus.ACCEPTED)
                    self.assertEqual(len(server.inserted), 1)

    def test_real_websocket_handshake_deadline(self):
        from unittest.mock import patch
        from otto.hosts import omp_relay
        server = _FakeRelayServer(mode="trickle_handshake")
        self.addCleanup(server.close)
        with tempfile.TemporaryDirectory() as tmp, patch.object(omp_relay, "WS_HANDSHAKE_SECONDS", 0.25):
            adapter, _ = self._adapter(tmp, server)
            b = Binding("b1", "omp-relay", native_url="https://example.com/c/test")
            began = time.monotonic()
            result = adapter.start(b)
            self.assertLess(time.monotonic() - began, 1.5)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(server.targets, {})


    def test_failed_evaluation_or_composer_check_never_submits(self):
        for mode in ("evaluation_exception", "composer_changed"):
            with self.subTest(mode=mode):
                server = _FakeRelayServer()
                self.addCleanup(server.close)
                with tempfile.TemporaryDirectory() as tmp:
                    adapter, _ = self._adapter(tmp, server)
                    b = Binding("b1", "omp-relay", native_url="https://example.com/c/test")
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    server.mode = mode
                    result = adapter.deliver(b, "m", "d", "body")
                    self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
                    self.assertEqual(server.history, [])
                    self.assertEqual(len(server.inserted), 0 if mode == "evaluation_exception" else 1)



class FinalReviewRegressionTest(unittest.TestCase):
    """The five cumulative review findings on the exact manager-applied head."""

    def test_tab_closure_is_not_writer_retirement_or_successor_authority(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", run="run", actor="worker", session="old",
                        governing_owner="owner", native_url="https://chatgpt.com/c/work")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            # Native browser closure leaves the hosted writer running.
            hosted_writer_active = True
            stopped = adapter.stop(b)
            self.assertEqual(stopped.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(stopped.receipt, "")
            self.assertTrue(hosted_writer_active)
            persisted = store.get_binding("b1")
            self.assertEqual(persisted.custody, "created")
            self.assertEqual(persisted.watermark["tab_closed"]["target_id"], b.native_id)
            self.assertIsNone(store.writer_retirement("b1", 1))
            self.assertNotIn(b.native_id, backend.targets)
            fresh = OmpRelayAdapter(backend=backend, store=BindingStore(Path(tmp)))
            self.assertEqual(fresh.observe(b).status, LivenessStatus.BLOCKED)
            self.assertEqual(fresh.recover(b, cap=3)[0].status, LivenessStatus.BLOCKED)
            self.assertEqual(fresh.stop(b).status, DeliveryStatus.UNKNOWN)
            self.assertEqual(backend.close_calls, [b.native_id])
            self.assertEqual(fresh.start(b).status, DeliveryStatus.UNKNOWN)
            self.assertEqual(fresh.deliver(b, "m", "d", "body").status, DeliveryStatus.UNKNOWN)
            self.assertEqual(fresh.reconcile(b, "m", "d").status, DeliveryStatus.UNKNOWN)
            replacement = Binding("b1", "omp-relay", run="run", actor="worker", session="new",
                                  generation=2, governing_owner="owner", native_url="https://chatgpt.com/")
            self.assertFalse(store.put_binding(replacement))
            self.assertEqual(fresh.start(replacement).status, DeliveryStatus.REFUSED)
            alias = Binding("other", "omp-relay", run="run", actor="worker", session="new",
                            governing_owner="owner", native_url="https://chatgpt.com/")
            self.assertFalse(store.put_binding(alias))
            self.assertNotEqual(fresh.start(alias).status, DeliveryStatus.ACCEPTED)
            self.assertEqual(backend.create_calls, 1)
            # A different tab for the same conversation cannot adopt the
            # still-reserved writer either.
            backend.targets["alias"] = {"id": "alias", "url": b.native_url, "type": "page"}
            other = Binding("other2", "omp-relay", native_id="alias", native_url=b.native_url,
                            custody="adopted")
            self.assertEqual(fresh.start(other).status, DeliveryStatus.REFUSED)
            self.assertFalse(store.record_custody_transfer("b1", 1, 2, "owner", "owner", "old",
                "retirement", new_writer="new", changes_evidence="changes", confirmation_evidence="receipt"))
            self.assertFalse(store.record_writer_retirement("b1", 1, "stranger", "stranger", "old",
                retirement_evidence="claim", changes_evidence="claim", confirmation_evidence="claim"))
            self.assertFalse(store.record_writer_retirement("b1", 1, "owner", "owner", "old",
                retirement_evidence="claim", changes_evidence="", confirmation_evidence="claim"))
            hosted_writer_active = False  # independently verified by the governing owner
            self.assertFalse(hosted_writer_active)
            self.assertTrue(confirm_absence(store, b))
            self.assertTrue(confirm_retirement(store, b))
            self.assertEqual(fresh.observe(b).status, LivenessStatus.STOPPED)
            self.assertTrue(store.put_binding(replacement))
            self.assertEqual(fresh.start(replacement).status, DeliveryStatus.ACCEPTED)
            self.assertEqual(backend.create_calls, 2)
            self.assertEqual(fresh.deliver(b, "old", "d", "stale").status, DeliveryStatus.REFUSED)

    def test_legacy_tab_stop_flag_cannot_authorize_successor(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = BindingStore(Path(tmp))
            old = Binding("b1", "omp-relay", native_id="T1", native_url="https://chatgpt.com/c/work",
                          custody="retired", owned=True, watermark={"stop_confirmed": {"target_id": "T1"}})
            # Reproduce an old persisted record, not a permitted public transition.
            store.transact(lambda d: d["bindings"].update(b1=old.to_dict()))
            self.assertFalse(store.put_binding(Binding("b1", "omp-relay", generation=2,
                                                       native_url="https://chatgpt.com/")))
            self.assertEqual(store.native_owner("different", "T2", old.native_url), "b1")

    def test_independent_controller_directories_cannot_share_native_relay(self):
        server = _FakeRelayServer()
        self.addCleanup(server.close)
        with tempfile.TemporaryDirectory() as tmp:
            dirs = [Path(tmp) / "one", Path(tmp) / "two"]
            adapters = [RealCdpPathTest._adapter(self, d, server)[0] for d in dirs]
            # Separate controller/backend instances and state paths. Race the
            # initial namespace claim, not just two objects sharing a store.
            barrier = threading.Barrier(2)
            outcomes = [None, None]
            def launch(i):
                b = Binding(f"b{i}", "omp-relay", native_url="https://chatgpt.com/")
                barrier.wait(timeout=5)
                outcomes[i] = adapters[i].start(b)
            threads = [threading.Thread(target=launch, args=(i,)) for i in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10)
                self.assertFalse(t.is_alive())
            self.assertTrue(all(outcomes))
            winners = [i for i, r in enumerate(outcomes) if r.status == DeliveryStatus.ACCEPTED]
            self.assertEqual(len(winners), 1)
            self.assertEqual(len(server.targets), 1)
            winner = winners[0]
            old = adapters[winner].store.get_binding(f"b{winner}")
            self.assertTrue(old.relay_authority["controller_id"])
            self.assertEqual(old.relay_authority["store_path"], str(adapters[winner].store.path.resolve()))
            self.assertEqual(old.relay_authority["relay"]["instance"], "relay:" + server.instance_id)
            rival = adapters[1 - winner]
            claimant = Binding("rival", "omp-relay", native_id=old.native_id,
                               native_url=old.native_url, custody="adopted")
            self.assertNotEqual(rival.start(claimant).status, DeliveryStatus.ACCEPTED)
            self.assertEqual(len(server.targets), 1)
            self.assertEqual(rival.deliver(claimant, "m", "d", "body").status, DeliveryStatus.REFUSED)
            self.assertEqual(server.inserted, [])
            # Another controller with the authoritative path is allowed.
            fresh, _ = RealCdpPathTest._adapter(self, dirs[winner], server)
            self.assertEqual(fresh.start(old).status, DeliveryStatus.ACCEPTED)

    def test_namespace_claim_is_serialized_across_separate_processes(self):
        import subprocess
        server = _FakeRelayServer()
        self.addCleanup(server.close)
        # Each subprocess has an independent interpreter, adapter, store and
        # lifecycle-lock registry. Only the controller-wide durable registry
        # is shared; its flock must prevent two starts against one relay.
        code = ("import json,sys; from pathlib import Path; "
                "from otto.hosts import Binding,BindingStore; "
                "from otto.hosts.omp_relay import OmpRelayAdapter,CdpRelayBackend; "
                "BindingStore._authority_dir=staticmethod(lambda:Path(sys.argv[1])); "
                "store=BindingStore(Path(sys.argv[2])); "
                "adapter=OmpRelayAdapter(CdpRelayBackend(sys.argv[3]),store); "
                "b=Binding(sys.argv[4],'omp-relay',native_url='https://chatgpt.com/'); "
                "print(json.dumps(adapter.start(b).to_dict()))")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            procs = [subprocess.Popen([sys.executable, "-c", code, str(root / "registry"),
                        str(root / str(i)), server.base_url, f"b{i}"],
                        cwd=Path(__file__).resolve().parent.parent,
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(2)]
            results = []
            try:
                for proc in procs:
                    stdout, stderr = proc.communicate(timeout=20)
                    self.assertEqual(proc.returncode, 0, stderr)
                    results.append(json.loads(stdout)["status"])
            finally:
                for proc in procs:
                    if proc.poll() is None:
                        proc.kill()
                        proc.communicate()
            self.assertEqual(results.count("accepted"), 1)
            self.assertEqual(len(server.targets), 1)

    def test_reconfigured_relay_cannot_reuse_matching_native_id_and_url(self):
        first, second = _FakeRelayServer(), _FakeRelayServer()
        self.addCleanup(first.close)
        self.addCleanup(second.close)
        with tempfile.TemporaryDirectory() as tmp:
            adapter, store = RealCdpPathTest._adapter(self, tmp, first)
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/c/work")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            first_receipt = adapter.deliver(b, "m", "d", "hello")
            self.assertEqual(first_receipt.status, DeliveryStatus.WOKEN)
            second.targets[b.native_id] = dict(first.targets[b.native_id])
            second.history = [dict(e) for e in first.history]
            wrong, _ = RealCdpPathTest._adapter(self, tmp, second)
            self.assertEqual(wrong.start(b).status, DeliveryStatus.REFUSED)
            self.assertEqual(wrong.deliver(b, "new", "d2", "foreign").status, DeliveryStatus.REFUSED)
            self.assertEqual(wrong.reconcile(b, "m", "d").status, DeliveryStatus.REFUSED)
            self.assertEqual(wrong.stop(b).status, DeliveryStatus.REFUSED)
            self.assertEqual(wrong.observe(b).status, LivenessStatus.UNKNOWN)
            self.assertEqual(second.inserted, [])
            self.assertIn(b.native_id, second.targets)
            # The same endpoint reporting a new native instance must also
            # refuse, even with perfectly matching native tab data.
            old_authority = store.get_binding("b1").relay_authority
            first.instance_id = uuid.uuid4().hex
            switched, _ = RealCdpPathTest._adapter(self, tmp, first)
            self.assertNotEqual(switched.deliver(b, "new", "d2", "foreign").status, DeliveryStatus.WOKEN)
            self.assertEqual(switched.reconcile(b, "m", "d").status, DeliveryStatus.REFUSED)
            self.assertEqual(switched.observe(b).status, LivenessStatus.UNKNOWN)
            self.assertEqual(switched.stop(b).status, DeliveryStatus.UNKNOWN)
            self.assertEqual(len(first.inserted), 1)
            self.assertIn(b.native_id, first.targets)
            self.assertEqual(store.get_binding("b1").relay_authority, old_authority)
            self.assertEqual(store.journal_find("b1", 1, "m")["receipt"], first_receipt.receipt)

    def test_copied_state_or_missing_authority_registry_fails_closed(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(Path(tmp) / "original")
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/c/work")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            copy_dir = Path(tmp) / "copy"
            shutil.copytree(store.state_dir, copy_dir)
            copied = OmpRelayAdapter(backend=backend, store=BindingStore(copy_dir))
            self.assertEqual(copied.deliver(b, "m", "d", "body").status, DeliveryStatus.REFUSED)
            self.assertEqual(copied.stop(b).status, DeliveryStatus.REFUSED)
            # Loss of the controller registry is not authorization to repin
            # an already verified binding. Use an isolated empty registry.
            with tempfile.TemporaryDirectory() as empty, patch.object(BindingStore, "_authority_dir",
                                                                    return_value=Path(empty)):
                self.assertEqual(adapter.start(b).status, DeliveryStatus.REFUSED)
                self.assertEqual(adapter.deliver(b, "m", "d", "body").status, DeliveryStatus.REFUSED)
            self.assertEqual(backend.sent, [])
            self.assertEqual(backend.close_calls, [])

    def test_generic_relay_endpoint_requires_actual_instance_evidence(self):
        from otto.hosts.omp_relay import CdpRelayBackend
        backend = CdpRelayBackend("http://localhost:9224")
        version = {"Browser": "Chrome/test", "webSocketDebuggerUrl": "ws://127.0.0.1:9224/devtools/browser"}
        with patch.object(backend, "_listener_identity", side_effect=RelayUnavailable("not observed")):
            with self.assertRaises(RelayUnavailable):
                backend.relay_identity(version)
        with patch.object(backend, "_listener_identity", return_value="listener:123:fixture-start"):
            identity = backend.relay_identity(version)
            self.assertEqual(identity["instance"], "listener:123:fixture-start")
            self.assertEqual(identity["endpoint"], "http://loopback:9224")
        # Remote instances have no common local controller custody authority.
        with self.assertRaises(RelayUnavailable):
            CdpRelayBackend("http://192.0.2.1:9224").relay_endpoint()

    def test_status_must_be_the_declared_final_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/c/work")
            adapter.start(b)
            examples = ["RUN-STATUS: DONE is not appropriate yet.\n\nI still need to finish the remaining tests.",
                        "RUN-STATUS: DONE is not appropriate yet.", "RUN-STATUS: DONE\nMore work remains.",
                        "RUN-STATUS: BLOCKED without declared reason separator", "RUN-STATUS: WAITING for you",
                        "```\nRUN-STATUS: DONE", "<!--\nRUN-STATUS: DONE", "    RUN-STATUS: DONE"]
            for text in examples:
                with self.subTest(text=text):
                    backend.history[b.native_id].extend([{"role": "user", "text": "question"},
                                                         {"role": "assistant", "text": text}])
                    obs = adapter.observe(b)
                    self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
                    self.assertEqual(obs.terminal_outcome, "")
            for text, status in [("Tests passed.\nRUN-STATUS: DONE\n\n", LivenessStatus.DONE),
                                 ("RUN-STATUS: BLOCKED: owner ruling needed", LivenessStatus.BLOCKED),
                                 ("RUN-STATUS: WAITING", LivenessStatus.WAITING),
                                 ("RUN-STATUS: RUNNING", LivenessStatus.RUNNING)]:
                backend.history[b.native_id].extend([{"role": "user", "text": "question"},
                                                     {"role": "assistant", "text": text}])
                self.assertEqual(adapter.observe(b).status, status)

    def test_final_status_after_html_comment_endings(self):
        """Both accepted comment endings restore final-line parsing."""
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/c/work")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            for ending in ("-->", "--!>"):
                prefixes = (
                    "<!-- note " + ending,
                    "<!--\nRUN-STATUS: DONE\n" + ending,
                    "<!--\n```\n" + ending,  # fence marker inside a comment
                    "~~~markdown\n<!-- example\n~~~\n<!-- note " + ending,
                    "<!-- note " + ending + "\n```\nRUN-STATUS: DONE\n```",
                )
                for prefix in prefixes:
                    for declaration, status in (
                            ("RUN-STATUS: DONE", LivenessStatus.DONE),
                            ("RUN-STATUS: WAITING", LivenessStatus.WAITING),
                            ("RUN-STATUS: RUNNING", LivenessStatus.RUNNING),
                            ("RUN-STATUS: BLOCKED: owner ruling needed", LivenessStatus.BLOCKED)):
                        with self.subTest(ending=ending, prefix=prefix, declaration=declaration):
                            text = prefix + "\n" + declaration
                            backend.history[b.native_id].extend([
                                {"role": "user", "text": "question"},
                                {"role": "assistant", "text": text}])
                            obs = adapter.observe(b)
                            self.assertEqual(obs.status, status, obs.reason)
                            self.assertEqual(obs.terminal_outcome, status.name)

    def test_html_comment_endings_do_not_expose_status_examples(self):
        """Closing a comment does not close a fence or waive final-line grammar."""
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/c/work")
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            for ending in ("-->", "--!>"):
                examples = (
                    "<!-- note " + ending + "\n<!--\nRUN-STATUS: DONE",
                    "<!-- note " + ending + "\n```\nRUN-STATUS: DONE",
                    "~~~markdown\n<!-- note " + ending + "\nRUN-STATUS: DONE",
                    "<!--\n~~~\n" + ending + "\n~~~\nRUN-STATUS: DONE",
                    "<!--\nRUN-STATUS: DONE\n" + ending,
                    "RUN-STATUS: DONE\n<!-- note " + ending,
                    "<!-- note " + ending + "\nRUN-STATUS: DONE is an example",
                    "<!-- note " + ending + "\nRUN-STATUS: BLOCKED",
                )
                for text in examples:
                    with self.subTest(ending=ending, text=text):
                        backend.history[b.native_id].extend([
                            {"role": "user", "text": "question"},
                            {"role": "assistant", "text": text}])
                        obs = adapter.observe(b)
                        self.assertEqual(obs.status, LivenessStatus.UNKNOWN, obs.reason)
                        self.assertEqual(obs.terminal_outcome, "")

    def test_latest_response_supersedes_earlier_status_even_on_partial_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/c/work")
            adapter.start(b)
            backend.history[b.native_id] = [{"role": "user", "id": "u", "text": "q", "at": 1000},
                {"role": "assistant", "id": "a1", "text": "RUN-STATUS: DONE", "at": 2000}]
            self.assertEqual(adapter.observe(b).status, LivenessStatus.DONE)
            earlier = list(backend.history[b.native_id])
            backend.history[b.native_id].append({"role": "assistant", "id": "a2", "text": "Correction: more work needed.", "at": 3000})
            self.assertEqual(adapter.observe(b).status, LivenessStatus.UNKNOWN)
            newer = list(backend.history[b.native_id])
            backend.history[b.native_id] = earlier
            fresh = OmpRelayAdapter(backend=backend, store=BindingStore(Path(tmp)))
            self.assertEqual(fresh.observe(b).status, LivenessStatus.UNKNOWN)
            backend.history[b.native_id] = newer
            backend.history[b.native_id][-1]["text"] = "Correction.\nRUN-STATUS: BLOCKED: review needed"
            self.assertEqual(fresh.observe(b).status, LivenessStatus.BLOCKED)

    def test_final_failed_diagnostic_reports_exhaustion_and_no_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://chatgpt.com/c/work")
            adapter.start(b)
            backend.targets.pop(b.native_id)
            self.assertEqual(adapter.recover(b, cap=2)[0].status, LivenessStatus.UNKNOWN)
            obs, result = adapter.recover(b, cap=2)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertIn("manual receiver", obs.next_mover)
            self.assertNotEqual(result.status, DeliveryStatus.ACCEPTED)
            state = store.transact(lambda d: d["restart"]["b1"], save=False)
            self.assertEqual(state["consumed"], 2)
            self.assertEqual(state["diagnostic_probes"], 2)
            self.assertEqual(state.get("native_attempts", 0), 0)
            self.assertTrue(all(e["effect"] == "diagnostic" for e in state["events"]))
            lists = backend.list_calls
            fresh = OmpRelayAdapter(backend=backend, store=BindingStore(Path(tmp)))
            self.assertEqual(fresh.recover(b, cap=99)[0].status, LivenessStatus.BLOCKED)
            self.assertEqual(backend.list_calls, lists)
            self.assertEqual(backend.create_calls, 1)
            self.assertEqual(backend.sent, [])


class DeclaredScheduleTest(unittest.TestCase):
    def fixture(self):
        b = Binding("lane", "omp-relay", run="release", actor="boards-hosts-orchestrator",
                    session="writer", governing_owner="owner", native_url="https://chatgpt.com/c/lane")
        row = {"role": b.actor, "run": b.run, "binding_id": b.binding_id, "generation": b.generation,
               "session": b.session, "timezone": "Europe/Berlin", "recurrence": "hourly",
               "due_minutes": [17, 47], "scope": "boards-and-hosts lane",
               "check_in": "Read the lane brief and serve its due queue", "resource_policy": "One writer per tab"}
        return b, {"slots": [row]}

    @staticmethod
    def readback(plan, **overrides):
        return {**plan.identity(), **plan.semantic(), "schedule_version": plan.schedule_version,
                "native_id": "native-task-1", "evidence": "fixture: scheduler readback", "observed_at": time.time(),
                "dialect": "cron5", "native_expression": plan.to_dict()["representations"]["cron5"], **overrides}

    def test_one_declared_row_generates_cadence_prompt_digest_and_dialects(self):
        from otto.hosts.schedule import plan_schedule
        b, table = self.fixture()
        plan = plan_schedule(b, table)
        data = plan.to_dict()
        self.assertIn(":17, :47", data["launch_prompt"])
        self.assertIn("Europe/Berlin", data["launch_prompt"])
        self.assertIn(table["slots"][0]["check_in"], data["launch_prompt"])
        self.assertIn("even if late", data["launch_prompt"])
        self.assertEqual(data["representations"], {"cron5": "17,47 * * * *", "cron6": "0 17,47 * * * *",
                                                "rrule": "FREQ=HOURLY;BYMINUTE=17,47;BYSECOND=0"})
        self.assertEqual(len(plan.schedule_version), 64)
        table["slots"][0]["due_minutes"] = [47, 17]
        self.assertEqual(plan_schedule(b, table).schedule_version, plan.schedule_version)
        table["slots"][0]["due_minutes"] = [20, 50]
        newer = plan_schedule(b, table)
        self.assertNotEqual(newer.schedule_version, plan.schedule_version)
        self.assertIn(":20, :50", newer.to_dict()["launch_prompt"])
        self.assertEqual(newer.to_dict()["representations"]["cron5"], "20,50 * * * *")
        self.assertNotIn(":17", newer.to_dict()["launch_prompt"])
        table["slots"][0]["check_in"] = "Read the revised pointer"
        self.assertNotEqual(plan_schedule(b, table).schedule_version, newer.schedule_version)

    def test_schedule_drift_compares_native_expression_not_just_claimed_digest(self):
        from otto.hosts.schedule import plan_schedule, diagnose_schedule
        b, table = self.fixture()
        plan = plan_schedule(b, table)
        self.assertEqual(diagnose_schedule(plan, self.readback(plan))["status"], "match")
        drift = diagnose_schedule(plan, self.readback(plan, native_expression="17 * * * *"))
        self.assertEqual(drift["status"], "drift")
        self.assertIn("native_expression", drift["mismatches"])
        self.assertIn("not host lateness", drift["reason"])
        self.assertEqual(diagnose_schedule(plan, self.readback(plan, dialect="cron6", native_expression="0 47,17 * * * *"))["status"], "match")
        self.assertEqual(diagnose_schedule(plan, self.readback(plan, dialect="rrule", native_expression="FREQ=HOURLY;BYMINUTE=17,47;BYSECOND=0"))["status"], "match")
        self.assertEqual(diagnose_schedule(plan, self.readback(plan, dialect="unknown"))["status"], "unknown")
        self.assertEqual(diagnose_schedule(plan, self.readback(plan, evidence=""))["status"], "unknown")
        table["slots"][0]["due_minutes"] = [20, 50]
        drift = diagnose_schedule(plan_schedule(b, table), self.readback(plan))
        self.assertEqual(drift["status"], "drift")
        self.assertIn("schedule_version", drift["mismatches"])

    def test_no_guessed_slot_binding_or_invalid_recurrence(self):
        from otto.hosts.schedule import plan_schedule
        b, table = self.fixture()
        row = table["slots"][0]
        for overrides in ({"session": "other"}, {"role": "other"}, {"run": "other"}, {"generation": 2},
                          {"timezone": "bad/timezone"}, {"due_minutes": [17, 17]}, {"due_minutes": [True]},
                          {"due_minutes": [60]}, {"recurrence": "daily"}, {"check_in": "two\nlines"}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                plan_schedule(b, {"slots": [{**row, **overrides}]})
        with self.assertRaises(ValueError):
            plan_schedule(b, {"slots": [row, dict(row)]})

    def test_installation_receipt_is_durable_but_not_current_native_proof(self):
        from otto.hosts.schedule import plan_schedule
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            plan = plan_schedule(b, table)
            before = adapter.schedule(b, table)
            self.assertEqual(before["native_status"], "unsupported")
            self.assertEqual(before["installation"]["status"], "unknown")
            observed = self.readback(plan)
            self.assertFalse(store.record_schedule_installation(plan, {**observed, "session": "other"}))
            self.assertTrue(store.record_schedule_installation(plan, observed))
            fresh_store = BindingStore(Path(tmp))
            self.assertEqual(fresh_store.schedule_installation(b.binding_id, 1), observed)
            fresh = OmpRelayAdapter(backend=backend, store=fresh_store)
            self.assertEqual(fresh.schedule(b, table)["installation"]["status"], "unknown")
            table["slots"][0]["due_minutes"] = [20, 50]
            self.assertEqual(fresh.schedule(b, table)["installation"]["status"], "drift")
            self.assertEqual(backend.create_calls, 1)
            self.assertEqual(backend.sent, [])
            self.assertFalse(fresh.capabilities(b)["schedule"].supported)

    def test_first_drifted_installation_requires_release_or_rebind_before_handover(self):
        from otto.hosts.schedule import plan_schedule
        for disposition in ("release", "rebind", "release_after_tab_close"):
            with self.subTest(disposition=disposition), tempfile.TemporaryDirectory() as tmp:
                adapter, backend, store = make(tmp)
                b, table = self.fixture()
                self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                plan = plan_schedule(b, table)
                # The actual task fires at :17, not the declared :17/:47.
                drift = self.readback(plan, due_minutes=[17], native_expression="17 * * * *")
                self.assertEqual(adapter.schedule(b, table, installed=drift)["installation"]["status"], "drift")
                self.assertIsNone(store.schedule_installation(b.binding_id, 1))  # diagnosis is read-only
                if disposition == "release_after_tab_close":
                    self.assertEqual(adapter.stop(b).status, DeliveryStatus.UNKNOWN)
                self.assertTrue(store.record_schedule_installation(plan, drift))
                fresh = BindingStore(Path(tmp))
                self.assertEqual(fresh.schedule_installation(b.binding_id, 1), drift)
                fresh_adapter = OmpRelayAdapter(backend=backend, store=fresh)
                if disposition != "release_after_tab_close":
                    self.assertEqual(fresh_adapter.schedule(b, table)["installation"]["status"], "drift")
                transfer = dict(old_writer_evidence="fixture: writer retired",
                                changes_evidence="fixture: changes accounted for",
                                confirmation_evidence="fixture: owner confirmation", new_writer="next")
                self.assertFalse(fresh.schedule_accounted(b.binding_id, b.generation))
                self.assertFalse(fresh.schedule_accounted(b.binding_id, 1))
                successor = Binding.from_dict(b.to_dict()) if disposition == "rebind" else Binding(
                    b.binding_id, b.adapter_id, run=b.run, actor=b.actor,
                    governing_owner=b.governing_owner, native_url="https://chatgpt.com/")
                successor.generation, successor.session = 2, "next"
                self.assertFalse(fresh.put_binding(successor))
                self.assertEqual(fresh_adapter.start(successor).status, DeliveryStatus.REFUSED)
                # Only a receipt against the actual drifted installation can settle it.
                if disposition == "rebind":
                    next_table = {"slots": [{**table["slots"][0], "generation": 2, "session": "next"}]}
                    next_plan = plan_schedule(successor, next_table)
                    rebound = self.readback(next_plan, observed_at=drift["observed_at"] + 1)
                    self.assertTrue(fresh.record_schedule_rebind(b.binding_id, 1, "owner", "owner", b.session,
                        previous=drift, successor_plan=next_plan, observed=rebound,
                        evidence="fixture: actual task rebound"))
                    self.assertTrue(fresh.record_custody_transfer(b.binding_id, 1, 2, "owner", "owner",
                                                                  b.session, **transfer))
                    self.assertTrue(fresh.put_binding(successor))
                    self.assertEqual(fresh.schedule_installation(b.binding_id, 2), rebound)
                else:
                    release = dict(previous=drift, observed_at=drift["observed_at"] + 1,
                                   evidence="fixture: drifted task confirmed disabled", disabled=True)
                    self.assertFalse(fresh.record_schedule_release(b.binding_id, 1, "owner", "owner", b.session,
                        **{**release, "previous": {**drift, "native_expression": "17,47 * * * *"}}))
                    self.assertTrue(fresh.record_schedule_release(b.binding_id, 1, "owner", "owner", b.session,
                                                                  **release))
                    self.assertTrue(confirm_retirement(fresh, b))
                    self.assertTrue(fresh.put_binding(successor))
                    self.assertEqual(fresh_adapter.start(successor).status, DeliveryStatus.ACCEPTED)
                self.assertEqual(fresh.schedule_installation(b.binding_id, 1), drift)
                self.assertEqual(fresh.schedule_frontier(b.binding_id, 1)[1]["previous"], drift)
                self.assertEqual(backend.sent, [])

    def test_unqualified_semantics_do_not_erase_exact_installation_existence(self):
        from otto.hosts.schedule import plan_schedule
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            plan = plan_schedule(b, table)
            observed = self.readback(plan)
            # Neither a wrong binding nor missing identity/evidence/time may
            # be admitted merely because its semantic settings appear plausible.
            for overrides in ({"role": "wrong"}, {"run": "wrong"}, {"binding_id": "wrong"},
                              {"generation": True}, {"session": "wrong"}, {"native_id": ""},
                              {"evidence": ""}, {"observed_at": float("inf")},
                              {"observed_at": b.created_at - 1}):
                with self.subTest(overrides=overrides):
                    self.assertFalse(store.record_schedule_installation(plan, {**observed, **overrides}))
            self.assertIsNone(store.schedule_installation(b.binding_id, 1))
            self.assertTrue(store.record_schedule_installation(plan, observed))
            # The scheduler can verify ownership and existence even when it
            # cannot supply interpretable recurrence/settings.
            unknown = {**plan.identity(), "native_id": observed["native_id"],
                       "evidence": "fixture: exact task verified; settings unavailable",
                       "observed_at": observed["observed_at"] + 1}
            self.assertTrue(store.record_schedule_installation(plan, unknown))
            fresh = BindingStore(Path(tmp))
            self.assertEqual(fresh.schedule_installation(b.binding_id, 1), unknown)
            fresh_adapter = OmpRelayAdapter(backend=backend, store=fresh)
            self.assertEqual(fresh_adapter.schedule(b, table)["installation"]["status"], "unknown")
            diagnosis = fresh_adapter.schedule(b, table, installed=observed)["installation"]
            self.assertEqual(diagnosis["status"], "unknown")
            self.assertEqual(diagnosis["historical_status"], "match")
            self.assertEqual(diagnosis["frontier_at"], unknown["observed_at"])
            self.assertFalse(fresh.schedule_accounted(b.binding_id, b.generation))
            self.assertFalse(fresh.record_schedule_installation(plan, observed))
            # An independently verified newer but unqualified dialect is
            # also an installation observation, not an absent task.
            unsupported = self.readback(plan, dialect="unknown", observed_at=unknown["observed_at"] + 1)
            self.assertTrue(fresh.record_schedule_installation(plan, unsupported))
            self.assertEqual(fresh.schedule_installation(b.binding_id, 1), unsupported)
            self.assertFalse(fresh.schedule_accounted(b.binding_id, b.generation))
            self.assertTrue(fresh.record_schedule_release(b.binding_id, 1, "owner", "owner", b.session,
                previous=unsupported, observed_at=unsupported["observed_at"] + 1,
                evidence="fixture: task disabled", disabled=True))
            self.assertTrue(confirm_retirement(fresh, b))

    def test_schedule_release_required_before_writer_retirement_and_replacement(self):
        from otto.hosts.schedule import plan_schedule
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            plan = plan_schedule(b, table)
            initial = self.readback(plan)
            self.assertTrue(store.record_schedule_installation(plan, initial))
            # A newer readback of the same installed task supersedes A.
            current = self.readback(plan, observed_at=initial["observed_at"] + 1)
            self.assertTrue(store.record_schedule_installation(plan, current))
            # Closing the browser tab doesn't retire the writer or its schedule.
            self.assertEqual(adapter.stop(b).status, DeliveryStatus.UNKNOWN)
            self.assertFalse(store.schedule_accounted(b.binding_id, b.generation))
            successor = Binding(b.binding_id, b.adapter_id, run=b.run, actor=b.actor,
                                session="next-writer", generation=2, governing_owner=b.governing_owner,
                                native_url="https://chatgpt.com/")
            self.assertFalse(store.put_binding(successor))
            self.assertEqual(adapter.start(successor).status, DeliveryStatus.REFUSED)
            release = dict(previous=current, observed_at=current["observed_at"] + 1,
                           evidence="fixture: scheduler confirmed disabled", disabled=True)
            for invalid in ({"previous": initial}, {"observed_at": current["observed_at"]},
                            {"disabled": False}, {"evidence": ""}):
                self.assertFalse(store.record_schedule_release(b.binding_id, 1, "owner", "owner", b.session,
                                                              **{**release, **invalid}))
            self.assertFalse(store.record_schedule_release(b.binding_id, 1, "stranger", "stranger", b.session,
                                                          **release))
            self.assertFalse(store.record_schedule_release(b.binding_id, 1, "owner", "owner", "other",
                                                          **release))
            self.assertTrue(store.record_schedule_release(b.binding_id, 1, "owner", "owner", b.session,
                                                         **release))
            # Schedule disposition is not itself writer retirement.
            self.assertFalse(store.put_binding(successor))
            fresh = BindingStore(Path(tmp))
            old, disposition = fresh.schedule_frontier(b.binding_id, 1)
            self.assertEqual(old, current)
            self.assertEqual(disposition["state"], "released")
            self.assertEqual(disposition["previous"], current)
            self.assertTrue(confirm_retirement(fresh, b))
            self.assertTrue(fresh.put_binding(successor))
            successor_adapter = OmpRelayAdapter(backend=backend, store=fresh)
            self.assertEqual(successor_adapter.start(successor).status, DeliveryStatus.ACCEPTED)
            table["slots"][0].update(generation=2, session=successor.session)
            next_plan = plan_schedule(successor, table)
            # Reuse of a previously disabled ID requires evidence beyond the
            # durable release boundary, even with new binding fields.
            stale = self.readback(next_plan, observed_at=release["observed_at"])
            # A stale explicit readback is not current authority. The separate
            # import-order test exercises trusted evidence retention.
            self.assertEqual(successor_adapter.schedule(successor, table, installed=stale)
                             ["installation"]["status"], "unknown")
            # A different native task may now be installed, but only after
            # the previous task's positive disable receipt and retirement.
            self.assertEqual(successor_adapter.schedule(successor, table, installed=self.readback(
                next_plan, observed_at=release["observed_at"] + 1))["installation"]["status"], "match")
            next_readback = self.readback(next_plan, native_id="native-task-2",
                                          observed_at=release["observed_at"] + 1)
            self.assertTrue(fresh.record_schedule_installation(next_plan, next_readback))
            self.assertEqual(fresh.schedule_installation(b.binding_id, 2), next_readback)
            self.assertEqual(backend.create_calls, 2)
            self.assertEqual(backend.sent, [])

    def test_schedule_rebind_is_exact_successor_receipt_and_reserves_same_native_task(self):
        from otto.hosts.schedule import plan_schedule
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            plan = plan_schedule(b, table)
            old = self.readback(plan)
            self.assertTrue(store.record_schedule_installation(plan, old))
            transfer = dict(old_writer_evidence="fixture: retired writer", changes_evidence="fixture: accounted changes",
                            confirmation_evidence="fixture: governing owner receipt", new_writer="next-writer")
            self.assertFalse(store.schedule_accounted(b.binding_id, 1))
            self.assertFalse(store.schedule_accounted(b.binding_id, b.generation))
            successor = Binding.from_dict(b.to_dict())
            successor.generation, successor.session = 2, "next-writer"
            successor_table = {"slots": [{**table["slots"][0], "generation": 2, "session": successor.session,
                                          "due_minutes": [20, 50]}]}
            new_plan = plan_schedule(successor, successor_table)
            rebound = self.readback(new_plan, observed_at=old["observed_at"] + 1)
            evidence = dict(previous=old, successor_plan=new_plan, observed=rebound,
                            evidence="fixture: independently verified scheduler reassignment")
            for invalid in ({"observed": {**rebound, "native_id": "different-task"}},
                            {"observed": {**rebound, "observed_at": old["observed_at"]}},
                            {"observed": {**rebound, "session": "another-writer"}},
                            {"evidence": ""}):
                self.assertFalse(store.record_schedule_rebind(b.binding_id, 1, "owner", "owner", b.session,
                                                             **{**evidence, **invalid}))
            self.assertFalse(store.put_binding(successor))
            self.assertTrue(store.record_schedule_rebind(b.binding_id, 1, "owner", "owner", b.session,
                                                        **evidence))
            fresh = BindingStore(Path(tmp))
            self.assertEqual(fresh.schedule_installation(b.binding_id, 1), old)
            self.assertEqual(fresh.schedule_installation(b.binding_id, 2), rebound)
            self.assertEqual(fresh.schedule_frontier(b.binding_id, 1)[1]["successor"], new_plan.identity())
            self.assertEqual(adapter.schedule(b, table, installed=old)["installation"]["status"], "unknown")
            # A delayed readback newer than the exact anchor remains historical
            # in the diagnostic projection, but invalidates settlement even
            # when its native settings match. Require fresh exact settlement
            # before the original wrong-writer and successor gates can pass.
            intervening = self.readback(plan, observed_at=rebound["observed_at"] - .5)
            self.assertFalse(fresh.record_schedule_installation(plan, intervening))
            self.assertFalse(fresh.schedule_accounted(b.binding_id, 1))
            self.assertFalse(fresh.put_binding(successor))
            rebound = self.readback(new_plan, observed_at=rebound["observed_at"] + 1)
            self.assertTrue(fresh.record_schedule_rebind(b.binding_id, 1, "owner", "owner", b.session,
                **{**evidence, "previous": intervening, "observed": rebound}))
            self.assertFalse(fresh.record_custody_transfer(b.binding_id, 1, 2, "owner", "owner", b.session,
                                                         **{**transfer, "new_writer": "wrong"}))
            self.assertTrue(fresh.record_custody_transfer(b.binding_id, 1, 2, "owner", "owner", b.session, **transfer))
            wrong = Binding.from_dict(successor.to_dict())
            wrong.session = "wrong"
            self.assertFalse(fresh.put_binding(wrong))
            self.assertTrue(fresh.put_binding(successor))
            successor_adapter = OmpRelayAdapter(backend=backend, store=fresh)
            self.assertEqual(successor_adapter.schedule(successor, successor_table)["installation"]["status"], "unknown")
            self.assertTrue(fresh.record_schedule_installation(new_plan, rebound))
            newer = self.readback(new_plan, observed_at=rebound["observed_at"] + 1)
            self.assertTrue(fresh.record_schedule_installation(new_plan, newer))
            duplicate = {**newer, "native_id": "duplicate-task"}
            # Refuse a second authorized installation, but retain independent
            # evidence of the additional task as an accounting conflict.
            self.assertTrue(fresh.record_schedule_installation(new_plan, duplicate))
            self.assertEqual(fresh.schedule_task_conflicts(b.binding_id, 2)["duplicate-task"],
                             {"observation": duplicate, "releases": []})
            self.assertEqual(successor_adapter.schedule(successor, successor_table, installed=self.readback(
                new_plan, observed_at=newer["observed_at"] + 1))["installation"]["status"], "unknown")
            self.assertFalse(fresh.schedule_accounted(successor.binding_id, successor.generation))
            self.assertEqual(fresh.schedule_installation(b.binding_id, 2), newer)
            self.assertEqual(fresh.schedule_installation(b.binding_id, 1), old)
            self.assertEqual(backend.create_calls, 1)
            self.assertEqual(backend.sent, [])

    def _schedule_disposition_reversion(self, *, first, settle, retired_first):
        from otto.hosts.schedule import plan_schedule
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            plan = plan_schedule(b, table)
            t1 = self.readback(plan)
            self.assertTrue(store.record_schedule_installation(plan, t1))
            if first == "released":
                successor = Binding(b.binding_id, b.adapter_id, run=b.run, actor=b.actor,
                                    session="next-writer", generation=2, governing_owner=b.governing_owner,
                                    native_url="https://chatgpt.com/")
            else:
                successor = Binding.from_dict(b.to_dict())
                successor.generation, successor.session = 2, "next-writer"
            successor_table = {"slots": [{**table["slots"][0], "generation": 2,
                                          "session": successor.session}]}
            successor_plan = plan_schedule(successor, successor_table)
            transfer = dict(old_writer_evidence="fixture: actual writer retired",
                            changes_evidence="fixture: changes accounted for",
                            confirmation_evidence="fixture: governing owner receipt",
                            new_writer=successor.session)
            identity = (b.binding_id, 1, "owner", "owner", b.session)
            t2 = t1["observed_at"] + 1

            def disposition(controller, kind, previous, at):
                if kind == "released":
                    return controller.record_schedule_release(*identity, previous=previous,
                        observed_at=at, evidence="fixture: native task independently disabled", disabled=True)
                return controller.record_schedule_rebind(*identity, previous=previous,
                    successor_plan=successor_plan, observed=self.readback(successor_plan, observed_at=at),
                    evidence="fixture: exact native task independently rebound")

            def retire(controller):
                if first == "released":
                    return confirm_retirement(controller, b)
                return controller.record_custody_transfer(b.binding_id, 1, 2, "owner", "owner",
                                                         b.session, **transfer)

            self.assertTrue(disposition(store, first, t1, t2))
            original = store.schedule_frontier(b.binding_id, 1)[1]
            self.assertEqual(original["state"], first)
            self.assertTrue(disposition(store, first, t1, t2))  # idempotent receipt
            if retired_first:
                self.assertTrue(retire(store))
            # Independently observe the SAME task active again under the old
            # assignment, with drift. Reject invalid/stale observations, but
            # retain the genuinely newer exact-binding evidence even after a
            # writer-retirement receipt if no successor has yet activated.
            t3 = self.readback(plan, observed_at=t2 + 1, native_expression="17 * * * *")
            for invalid in ({**t3, "observed_at": t2}, {**t3, "observed_at": t1["observed_at"]},
                            {**t3, "native_id": "unrelated-task", "run": "other-run"},
                            {**t3, "session": "other"},
                            {**t3, "evidence": ""}):
                self.assertFalse(store.record_schedule_installation(plan, invalid))
            self.assertTrue(store.record_schedule_installation(plan, t3))
            fresh = BindingStore(Path(tmp))
            self.assertEqual(fresh.schedule_frontier(b.binding_id, 1), (t3, original))
            self.assertTrue(fresh.record_schedule_installation(plan, t3))
            self.assertFalse(fresh.record_schedule_installation(plan, {**t3, "native_expression": "47 * * * *"}))
            # Contradictory observations can themselves be superseded, but
            # replaying an older disposition cannot clear the new frontier.
            t4 = self.readback(plan, observed_at=t2 + 2)
            self.assertTrue(fresh.record_schedule_installation(plan, t4))
            self.assertFalse(fresh.record_schedule_installation(plan, t3))
            self.assertEqual(fresh.schedule_frontier(b.binding_id, 1), (t4, original))
            self.assertFalse(disposition(fresh, first, t1, t2))
            # A stale release cannot settle the later frontier. A stale rebind
            # also carries independent successor evidence, exercised in H8.
            self.assertFalse(disposition(fresh, "released", t3, t4["observed_at"] + .5))
            self.assertFalse(disposition(fresh, settle, t4, t4["observed_at"]))
            self.assertFalse(fresh.schedule_accounted(b.binding_id, b.generation))
            self.assertFalse(fresh.schedule_accounted(b.binding_id, 1))
            self.assertFalse(fresh.put_binding(successor))
            fresh_adapter = OmpRelayAdapter(backend=backend, store=fresh)
            self.assertNotEqual(fresh_adapter.start(successor).status, DeliveryStatus.ACCEPTED)
            alias = Binding("alias", b.adapter_id, run=b.run, actor=b.actor,
                            session=successor.session, governing_owner=b.governing_owner,
                            native_url="https://chatgpt.com/")
            self.assertFalse(fresh.put_binding(alias))
            self.assertNotEqual(fresh_adapter.start(alias).status, DeliveryStatus.ACCEPTED)
            if not retired_first:
                diagnostic = fresh_adapter.schedule(b, table, installed=t1)["installation"]
                self.assertEqual(diagnostic["status"], "unknown")
                self.assertEqual(diagnostic["frontier_at"], t4["observed_at"])
                self.assertTrue(any(word in diagnostic["reason"] for word in ("contradicts", "equal-time")))
                self.assertEqual(fresh.schedule_frontier(b.binding_id, 1), (t4, original))
            # A fresh independently verified settlement is required. The old
            # disposition remains in the audit history, including any old
            # provisional successor readback. A rebind may be corrected by
            # another rebind or a verified release of the reverted task.
            t5 = t4["observed_at"] + 1
            self.assertTrue(disposition(fresh, settle, t4, t5))
            again = BindingStore(Path(tmp))
            self.assertEqual(again.schedule_disposition_history(b.binding_id, 1), [original])
            current, receipt = again.schedule_frontier(b.binding_id, 1)
            self.assertEqual(current, t4)
            self.assertEqual(receipt["state"], settle)
            self.assertEqual(receipt["previous"], t4)
            self.assertTrue(disposition(again, settle, t4, t5))
            self.assertEqual(again.schedule_disposition_history(b.binding_id, 1), [original])
            self.assertFalse(again.record_schedule_installation(plan, t4))
            if settle == "released":
                if first == "rebound":
                    carried = original["successor_readback"]
                    self.assertEqual(again.schedule_installation(b.binding_id, 2), carried)
                    self.assertFalse(again.put_binding(successor))
                    self.assertTrue(again.record_schedule_release(b.binding_id, 2, "owner", "owner",
                        successor.session, previous=carried, observed_at=t5, disabled=True,
                        evidence="fixture: independently verified carried task disabled"))
                else:
                    self.assertIsNone(again.schedule_installation(b.binding_id, 2))
            else:
                self.assertEqual(again.schedule_installation(b.binding_id, 2), receipt["successor_readback"])
            if not retired_first:
                self.assertTrue(retire(again))
            self.assertTrue(again.put_binding(successor))
            successor_adapter = OmpRelayAdapter(backend=backend, store=again)
            self.assertEqual(successor_adapter.start(successor).status, DeliveryStatus.ACCEPTED)
            stale = self.readback(successor_plan, observed_at=t2 + 0.5)
            self.assertEqual(successor_adapter.schedule(successor, successor_table, installed=stale)
                             ["installation"]["status"], "unknown")
            new = self.readback(successor_plan, observed_at=t5 + 1)
            self.assertTrue(again.record_schedule_installation(successor_plan, new))
            self.assertEqual(again.schedule_installation(b.binding_id, 2), new)
            self.assertEqual(again.schedule_disposition_history(b.binding_id, 1), [original])
            self.assertEqual(backend.sent, [])

    def test_newer_active_readback_invalidates_release_until_fresh_settlement(self):
        for retired_first in (False, True):
            for settle in ("released", "rebound"):
                with self.subTest(retired_first=retired_first, settle=settle):
                    self._schedule_disposition_reversion(first="released", settle=settle,
                                                         retired_first=retired_first)

    def test_newer_old_assignment_readback_invalidates_rebind_until_fresh_settlement(self):
        for retired_first in (False, True):
            for settle in ("released", "rebound"):
                with self.subTest(retired_first=retired_first, settle=settle):
                    self._schedule_disposition_reversion(first="rebound", settle=settle,
                                                         retired_first=retired_first)

    def test_first_discovered_installation_after_retirement_blocks_successor(self):
        from otto.hosts.schedule import plan_schedule
        for retirement in ("writer", "transfer"):
            for settlement in ("release", "rebind"):
                with self.subTest(retirement=retirement, settlement=settlement), \
                        tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    if retirement == "transfer":
                        successor = Binding.from_dict(b.to_dict())
                        successor.generation, successor.session = 2, "next"
                        self.assertTrue(store.record_custody_transfer(b.binding_id, 1, 2,
                            "owner", "owner", b.session, "fixture: writer actually retired",
                            new_writer=successor.session, changes_evidence="fixture: changes accounted for",
                            confirmation_evidence="fixture: governing owner receipt"))
                    else:
                        successor = Binding(b.binding_id, b.adapter_id, run=b.run, actor=b.actor,
                            session="next", generation=2, governing_owner=b.governing_owner,
                            native_url="https://chatgpt.com/")
                        self.assertTrue(confirm_retirement(store, b))
                    self.assertEqual(store.schedule_frontier(b.binding_id, 1), (None, None))
                    self.assertFalse(store.schedule_accounted(b.binding_id, 1))
                    absent_at = time.time()
                    self.assertTrue(confirm_absence(store, b, at=absent_at))
                    self.assertTrue(store.schedule_accounted(b.binding_id, 1))
                    retired = store.get_binding(b.binding_id).to_dict()
                    self.assertEqual(retired["custody"], "retired")
                    # No schedule was known at retirement. Discover the exact
                    # old writer's still-installed task via the public trusted
                    # controller boundary, after restarting the controller.
                    fresh = BindingStore(Path(tmp))
                    observed = self.readback(plan, observed_at=absent_at + 1,
                                             due_minutes=[17], native_expression="17 * * * *")
                    for invalid in ({**observed, "session": "other"}, {**observed, "evidence": ""},
                                    {**observed, "observed_at": b.created_at - 1}):
                        self.assertFalse(fresh.record_schedule_installation(plan, invalid))
                    self.assertEqual(fresh.schedule_frontier(b.binding_id, 1), (None, None))
                    self.assertTrue(fresh.record_schedule_installation(plan, observed))
                    again = BindingStore(Path(tmp))
                    self.assertEqual(again.schedule_frontier(b.binding_id, 1), (observed, None))
                    self.assertEqual(again.get_binding(b.binding_id).to_dict(), retired)
                    self.assertTrue(again.record_schedule_installation(plan, observed))
                    self.assertFalse(again.record_schedule_installation(plan, {**observed,
                        "observed_at": observed["observed_at"] - 0.1}))
                    self.assertFalse(again.record_schedule_installation(plan, {**observed,
                        "native_expression": "47 * * * *"}))
                    fresh_adapter = OmpRelayAdapter(backend=backend, store=again)
                    old_writer = Binding.from_dict(retired)
                    self.assertEqual(fresh_adapter.start(old_writer).status, DeliveryStatus.REFUSED)
                    self.assertFalse(again.put_binding(successor))
                    self.assertEqual(fresh_adapter.start(successor).status, DeliveryStatus.REFUSED)
                    alias = Binding("alias", b.adapter_id, run=b.run, actor=b.actor,
                        session=successor.session, governing_owner=b.governing_owner,
                        native_url="https://chatgpt.com/")
                    self.assertFalse(again.put_binding(alias))
                    self.assertNotEqual(fresh_adapter.start(alias).status, DeliveryStatus.ACCEPTED)
                    self.assertEqual(backend.create_calls, 1)
                    self.assertEqual(again.get_binding(b.binding_id).to_dict(), retired)
                    # Only positive settlement against the retained observation
                    # permits replacement; retirement remains untouched.
                    next_table = {"slots": [{**table["slots"][0], "generation": 2,
                                             "session": successor.session}]}
                    next_plan = plan_schedule(successor, next_table)
                    at = observed["observed_at"] + 1
                    identity = (b.binding_id, 1, "owner", "owner", b.session)
                    self.assertFalse(again.record_schedule_release(*identity, previous=observed,
                        observed_at=at, evidence="fixture: no confirmed disable", disabled=False))
                    if settlement == "release":
                        self.assertTrue(again.record_schedule_release(*identity, previous=observed,
                            observed_at=at, evidence="fixture: task independently disabled", disabled=True))
                    else:
                        rebound = self.readback(next_plan, observed_at=at)
                        self.assertTrue(again.record_schedule_rebind(*identity, previous=observed,
                            successor_plan=next_plan, observed=rebound,
                            evidence="fixture: exact task independently rebound"))
                    settled = BindingStore(Path(tmp))
                    self.assertEqual(settled.get_binding(b.binding_id).to_dict(), retired)
                    self.assertEqual(settled.schedule_frontier(b.binding_id, 1)[1]["previous"], observed)
                    self.assertTrue(settled.put_binding(successor))
                    successor_adapter = OmpRelayAdapter(backend=backend, store=settled)
                    self.assertEqual(successor_adapter.start(successor).status, DeliveryStatus.ACCEPTED)
                    late = self.readback(plan, observed_at=at + 1)
                    self.assertTrue(settled.record_schedule_installation(plan, late))
                    self.assertEqual(settled.schedule_installation(b.binding_id, 1), late)
                    self.assertFalse(settled.schedule_accounted(b.binding_id, 1))
                    self.assertEqual(settled.get_binding(b.binding_id).generation, 2)
                    self.assertEqual(settled.schedule_installation(b.binding_id, 2),
                                     rebound if settlement == "rebind" else None)
                    self.assertEqual(backend.sent, [])

    def test_different_native_task_after_disposition_requires_its_own_release(self):
        from otto.hosts.schedule import plan_schedule
        for handover in ("released", "rebound"):
            for retired_first in (True, False):
                with self.subTest(handover=handover, retired_first=retired_first), \
                        tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    s1 = self.readback(plan)
                    self.assertTrue(store.record_schedule_installation(plan, s1))
                    t2 = s1["observed_at"] + 1
                    identity = (b.binding_id, 1, "owner", "owner", b.session)
                    if handover == "rebound":
                        successor = Binding.from_dict(b.to_dict())
                        successor.generation, successor.session = 2, "next"
                    else:
                        successor = Binding(b.binding_id, b.adapter_id, run=b.run, actor=b.actor,
                            session="next", generation=2, governing_owner=b.governing_owner,
                            native_url="https://chatgpt.com/")
                    next_table = {"slots": [{**table["slots"][0], "generation": 2, "session": "next"}]}
                    next_plan = plan_schedule(successor, next_table)
                    rebound = self.readback(next_plan, observed_at=t2)
                    release_s1 = dict(previous=s1, observed_at=t2, disabled=True,
                                      evidence="fixture: S1 independently disabled")
                    if handover == "released":
                        self.assertTrue(store.record_schedule_release(*identity, **release_s1))
                    else:
                        self.assertTrue(store.record_schedule_rebind(*identity, previous=s1,
                            successor_plan=next_plan, observed=rebound,
                            evidence="fixture: S1 independently rebound"))
                    primary = store.schedule_frontier(b.binding_id, 1)
                    self.assertEqual(primary[1]["state"], handover)
                    transfer = dict(old_writer_evidence="fixture: writer actually retired",
                        changes_evidence="fixture: changes accounted for", new_writer="next",
                        confirmation_evidence="fixture: governing owner receipt")

                    def retire(controller):
                        if handover == "released":
                            return confirm_retirement(controller, b)
                        return controller.record_custody_transfer(b.binding_id, 1, 2, "owner", "owner",
                                                                 b.session, **transfer)

                    if retired_first:
                        self.assertTrue(retire(store))
                    old_binding = store.get_binding(b.binding_id).to_dict()
                    fresh = BindingStore(Path(tmp))
                    # S2 is independently verified to belong to the exact old
                    # assignment. S1's receipt proves nothing about S2, even
                    # when the old writer has already retired.
                    s2 = self.readback(plan, native_id="native-task-2", observed_at=t2 + 1,
                        due_minutes=[17], native_expression="17 * * * *")
                    for invalid in ({**s2, "session": "other"}, {**s2, "evidence": ""},
                                    {**s2, "observed_at": b.created_at - 1}):
                        self.assertFalse(fresh.record_schedule_installation(plan, invalid))
                    self.assertTrue(fresh.record_schedule_installation(plan, s2))
                    # Another independently discovered ID is distinct even if
                    # its observation precedes the unrelated S1 release.
                    s3 = self.readback(plan, native_id="native-task-3", observed_at=t2 - .5)
                    self.assertTrue(fresh.record_schedule_installation(plan, s3))
                    again = BindingStore(Path(tmp))
                    self.assertEqual(again.schedule_frontier(b.binding_id, 1), primary)
                    self.assertEqual(again.get_binding(b.binding_id).to_dict(), old_binding)
                    self.assertEqual(again.schedule_task_conflicts(b.binding_id, 1), {
                        s2["native_id"]: {"observation": s2, "releases": []},
                        s3["native_id"]: {"observation": s3, "releases": []}})
                    self.assertTrue(again.record_schedule_installation(plan, s2))
                    self.assertFalse(again.record_schedule_installation(plan, {**s2, "native_expression": "47 * * * *"}))
                    self.assertFalse(again.schedule_accounted(b.binding_id, 1))
                    self.assertFalse(again.put_binding(successor))
                    fresh_adapter = OmpRelayAdapter(backend=backend, store=again)
                    self.assertEqual(fresh_adapter.start(successor).status, DeliveryStatus.REFUSED)
                    alias = Binding("alias", b.adapter_id, run=b.run, actor=b.actor, session="next",
                                    governing_owner=b.governing_owner, native_url="https://chatgpt.com/")
                    self.assertFalse(again.put_binding(alias))
                    self.assertNotEqual(fresh_adapter.start(alias).status, DeliveryStatus.ACCEPTED)
                    if retired_first:
                        self.assertEqual(fresh_adapter.start(Binding.from_dict(old_binding)).status,
                                         DeliveryStatus.REFUSED)
                    # S1's receipt cannot settle S2, nor may an extra task be
                    # nominated as an additional rebound successor schedule.
                    extra = self.readback(next_plan, native_id=s2["native_id"], observed_at=t2 + 2)
                    self.assertFalse(again.record_schedule_rebind(*identity, previous=s2,
                        successor_plan=next_plan, observed=extra, evidence="fixture: attempted extra rebind"))
                    newer = {**s2, "observed_at": t2 + 2}
                    self.assertTrue(again.record_schedule_installation(plan, newer))
                    release = dict(previous=newer, observed_at=t2 + 3, disabled=True,
                                   evidence="fixture: exact S2 independently disabled")
                    for invalid in ({"previous": s2}, {"disabled": False}, {"evidence": ""},
                                    {"observed_at": newer["observed_at"]}):
                        self.assertFalse(again.record_schedule_release(*identity, **{**release, **invalid}))
                    self.assertFalse(again.record_schedule_release(b.binding_id, 1, "stranger", "stranger",
                                                                    b.session, **release))
                    self.assertTrue(again.record_schedule_release(*identity, **release))
                    self.assertTrue(again.record_schedule_release(*identity, **release))
                    self.assertFalse(again.record_schedule_installation(plan, newer))
                    self.assertFalse(again.put_binding(successor))  # S3 is still unaccounted
                    self.assertTrue(again.record_schedule_release(*identity, previous=s3,
                        observed_at=t2 + 4, disabled=True, evidence="fixture: S3 independently disabled"))
                    # A further reappearance of S2 invalidates ONLY its own
                    # release. Preserve the earlier positive receipts.
                    reverted = {**newer, "observed_at": t2 + 5}
                    self.assertTrue(again.record_schedule_installation(plan, reverted))
                    again = BindingStore(Path(tmp))
                    self.assertFalse(again.put_binding(successor))
                    self.assertFalse(again.record_schedule_release(*identity, **release))
                    self.assertTrue(again.record_schedule_release(*identity, previous=reverted,
                        observed_at=t2 + 6, disabled=True, evidence="fixture: reverted S2 independently disabled"))
                    final = BindingStore(Path(tmp))
                    self.assertEqual(final.schedule_frontier(b.binding_id, 1), primary)
                    history = final.schedule_task_conflicts(b.binding_id, 1)[s2["native_id"]]
                    self.assertEqual(history["observation"], reverted)
                    self.assertEqual([r["previous"] for r in history["releases"]], [newer, reverted])
                    self.assertEqual(final.get_binding(b.binding_id).to_dict(), old_binding)
                    if not retired_first:
                        self.assertTrue(retire(final))
                    if final.schedule_task_conflicts(b.binding_id, 2):
                        self.assertEqual(final.schedule_task_conflicts(b.binding_id, 2)[extra["native_id"]]
                                         ["observation"], extra)
                        self.assertFalse(final.put_binding(successor))
                        self.assertTrue(final.record_schedule_release(b.binding_id, 2, "owner", "owner",
                            successor.session, previous=extra, observed_at=t2 + 7, disabled=True,
                            evidence="fixture: additional provisional task independently disabled"))
                    self.assertTrue(final.put_binding(successor))
                    successor_adapter = OmpRelayAdapter(backend=backend, store=final)
                    self.assertEqual(successor_adapter.start(successor).status, DeliveryStatus.ACCEPTED)
                    self.assertEqual(final.schedule_frontier(b.binding_id, 1), primary)
                    self.assertEqual(final.schedule_installation(b.binding_id, 2),
                                     rebound if handover == "rebound" else None)
                    self.assertTrue(final.record_schedule_installation(plan, {**reverted, "observed_at": t2 + 7}))
                    self.assertFalse(final.schedule_accounted(b.binding_id, 1))
                    self.assertEqual(backend.sent, [])

    def test_first_discovered_foreign_reserved_task_blocks_handover(self):
        from otto.hosts.schedule import plan_schedule
        for retirement in ("writer", "transfer"):
            for retired_first in (True, False):
                for release_foreign_first in (True, False):
                    with self.subTest(retirement=retirement, retired_first=retired_first,
                                      release_foreign_first=release_foreign_first), \
                            tempfile.TemporaryDirectory() as tmp:
                        adapter, backend, store = make(tmp)
                        a, table = self.fixture()
                        b = Binding("foreign", a.adapter_id, run=a.run, actor="other-role",
                                    session="other-writer", governing_owner="other-owner",
                                    native_url="https://chatgpt.com/c/foreign")
                        b_table = {"slots": [{**table["slots"][0], "binding_id": b.binding_id,
                                              "role": b.actor, "session": b.session}]}
                        self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                        self.assertEqual(adapter.start(a).status, DeliveryStatus.ACCEPTED)
                        b_plan, a_plan = plan_schedule(b, b_table), plan_schedule(a, table)
                        original = self.readback(b_plan)
                        self.assertTrue(store.record_schedule_installation(b_plan, original))
                        b_frontier = store.schedule_frontier(b.binding_id, 1)
                        self.assertEqual(store.schedule_frontier(a.binding_id, 1), (None, None))
                        if retirement == "transfer":
                            successor = Binding.from_dict(a.to_dict())
                            successor.generation, successor.session = 2, "next"
                        else:
                            successor = Binding(a.binding_id, a.adapter_id, run=a.run, actor=a.actor,
                                session="next", generation=2, governing_owner=a.governing_owner,
                                native_url="https://chatgpt.com/")
                        next_table = {"slots": [{**table["slots"][0], "generation": 2, "session": "next"}]}
                        next_plan = plan_schedule(successor, next_table)
                        transfer = dict(old_writer_evidence="fixture: writer actually retired",
                            changes_evidence="fixture: changes accounted for", new_writer="next",
                            confirmation_evidence="fixture: governing owner receipt")

                        def retire(controller):
                            if retirement == "writer":
                                return confirm_retirement(controller, a)
                            return controller.record_custody_transfer(a.binding_id, 1, 2,
                                a.governing_owner, a.governing_owner, a.session, **transfer)

                        if retired_first:
                            self.assertTrue(retire(store))
                        old_binding = store.get_binding(a.binding_id).to_dict()
                        fresh = BindingStore(Path(tmp))
                        # External scheduler reassigns B's reserved native task
                        # to A. This is exact evidence of a conflicting task,
                        # not an authorization to install or adopt it for A.
                        at = original["observed_at"] + 1
                        discovered = self.readback(a_plan, native_id=original["native_id"], observed_at=at)
                        for invalid in ({**discovered, "session": b.session}, {**discovered, "evidence": ""},
                                        {**discovered, "observed_at": a.created_at - 1}):
                            self.assertFalse(fresh.record_schedule_installation(a_plan, invalid))
                        self.assertEqual(fresh.schedule_task_conflicts(a.binding_id, 1), {})
                        self.assertTrue(fresh.record_schedule_installation(a_plan, discovered))
                        again = BindingStore(Path(tmp))
                        self.assertEqual(again.schedule_frontier(b.binding_id, 1), b_frontier)
                        self.assertEqual(again.schedule_frontier(a.binding_id, 1), (None, None))
                        self.assertEqual(again.schedule_task_conflicts(a.binding_id, 1), {
                            original["native_id"]: {"observation": discovered, "releases": []}})
                        self.assertEqual(again.get_binding(a.binding_id).to_dict(), old_binding)
                        self.assertTrue(again.record_schedule_installation(a_plan, discovered))
                        self.assertFalse(again.record_schedule_installation(a_plan, {
                            **discovered, "native_expression": "47 * * * *"}))
                        self.assertFalse(again.schedule_accounted(a.binding_id, 1))
                        self.assertFalse(again.put_binding(successor))
                        fresh_adapter = OmpRelayAdapter(backend=backend, store=again)
                        self.assertEqual(fresh_adapter.start(successor).status, DeliveryStatus.REFUSED)
                        alias = Binding("alias", a.adapter_id, run=a.run, actor=a.actor, session="next",
                                        governing_owner=a.governing_owner, native_url="https://chatgpt.com/")
                        self.assertFalse(again.put_binding(alias))
                        self.assertNotEqual(fresh_adapter.start(alias).status, DeliveryStatus.ACCEPTED)
                        if retired_first:
                            self.assertEqual(fresh_adapter.start(Binding.from_dict(old_binding)).status,
                                             DeliveryStatus.REFUSED)
                        else:
                            self.assertEqual(fresh_adapter.schedule(a, table, installed=discovered)
                                             ["installation"]["status"], "unknown")
                        self.assertEqual(fresh_adapter.schedule(b, b_table, installed=self.readback(
                            b_plan, observed_at=at + .5))["installation"]["status"], "unknown")
                        self.assertFalse(again.schedule_accounted(b.binding_id, b.generation))
                        identity = (a.binding_id, 1, a.governing_owner, a.governing_owner, a.session)
                        failed_carry = self.readback(next_plan, observed_at=at + 1)
                        self.assertFalse(again.record_schedule_rebind(*identity, previous=discovered,
                            successor_plan=next_plan, observed=failed_carry,
                            evidence="fixture: cannot rebind a foreign reservation"))
                        if release_foreign_first:
                            # B's own positive release does not settle A's
                            # independent evidence or turn it into a primary.
                            self.assertTrue(again.record_schedule_release(b.binding_id, 1,
                                b.governing_owner, b.governing_owner, b.session, previous=original,
                                observed_at=at + 1, disabled=True, evidence="fixture: B task disabled"))
                            b_frontier = again.schedule_frontier(b.binding_id, 1)
                        self.assertFalse(again.put_binding(successor))
                        newer = {**discovered, "observed_at": at + 2}
                        self.assertTrue(again.record_schedule_installation(a_plan, newer))
                        self.assertEqual(again.schedule_frontier(a.binding_id, 1), (None, None))
                        self.assertEqual(again.schedule_task_conflicts(a.binding_id, 1)[original["native_id"]]
                                         ["observation"], newer)
                        release = dict(previous=newer, observed_at=at + 3, disabled=True,
                                       evidence="fixture: A task independently disabled")
                        for invalid in ({"previous": discovered}, {"disabled": False}, {"evidence": ""},
                                        {"observed_at": newer["observed_at"]}):
                            self.assertFalse(again.record_schedule_release(*identity, **{**release, **invalid}))
                        self.assertTrue(again.record_schedule_release(*identity, **release))
                        self.assertTrue(again.record_schedule_release(*identity, **release))
                        self.assertFalse(again.record_schedule_installation(a_plan, newer))
                        if not retired_first:
                            # Read-only diagnosis must not treat a settled
                            # conflict's old observation as a primary match.
                            self.assertEqual(fresh_adapter.schedule(a, table, installed=newer)
                                             ["installation"]["status"], "unknown")
                        # A newer reappearance must reopen A's conflict rather
                        # than promote the ID after B's reservation is released.
                        reappeared = {**newer, "observed_at": at + 4}
                        self.assertTrue(again.record_schedule_installation(a_plan, reappeared))
                        final = BindingStore(Path(tmp))
                        self.assertEqual(final.schedule_frontier(a.binding_id, 1), (None, None))
                        self.assertFalse(final.put_binding(successor))
                        self.assertFalse(final.record_schedule_release(*identity, **release))
                        self.assertTrue(final.record_schedule_release(*identity, previous=reappeared,
                            observed_at=at + 5, disabled=True, evidence="fixture: reappeared A task disabled"))
                        self.assertEqual(final.schedule_frontier(b.binding_id, 1), b_frontier)
                        self.assertEqual(final.schedule_task_conflicts(b.binding_id, 1), {})
                        self.assertEqual(final.get_binding(a.binding_id).to_dict(), old_binding)
                        if not retired_first:
                            self.assertTrue(retire(final))
                        if final.schedule_task_conflicts(a.binding_id, 2):
                            self.assertEqual(final.schedule_task_conflicts(a.binding_id, 2)[failed_carry["native_id"]]
                                             ["observation"], failed_carry)
                            self.assertFalse(final.put_binding(successor))
                            self.assertTrue(final.record_schedule_release(a.binding_id, 2, a.governing_owner,
                                a.governing_owner, successor.session, previous=failed_carry, observed_at=at + 6,
                                disabled=True, evidence="fixture: unauthorized provisional task disabled"))
                        self.assertTrue(final.put_binding(successor))
                        successor_adapter = OmpRelayAdapter(backend=backend, store=final)
                        self.assertEqual(successor_adapter.start(successor).status, DeliveryStatus.ACCEPTED)
                        self.assertEqual(final.schedule_frontier(a.binding_id, 2), (None, None))
                        history = final.schedule_task_conflicts(a.binding_id, 1)[original["native_id"]]
                        self.assertEqual([r["previous"] for r in history["releases"]], [newer, reappeared])
                        if not release_foreign_first:
                            # Settlement for A does not release B's native ID.
                            self.assertFalse(final.schedule_accounted(b.binding_id, b.generation))
                            self.assertEqual(successor_adapter.schedule(successor, next_table, installed=self.readback(
                                next_plan, observed_at=at + 6))["installation"]["status"], "unknown")
                        self.assertEqual(final.schedule_frontier(b.binding_id, 1), b_frontier)
                        self.assertEqual(backend.sent, [])

    def test_conflict_only_foreign_reservation_is_accountable_but_stale_release_is_not(self):
        from otto.hosts.schedule import plan_schedule
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            b_plan = plan_schedule(b, table)
            original = self.readback(b_plan)
            self.assertTrue(store.record_schedule_installation(b_plan, original))
            at = original["observed_at"]

            def assignment(name):
                binding = Binding(name, b.adapter_id, run=b.run, actor=name, session=name + "-writer",
                                  governing_owner="owner", native_url="https://chatgpt.com/c/" + name)
                self.assertEqual(adapter.start(binding).status, DeliveryStatus.ACCEPTED)
                row = {**table["slots"][0], "binding_id": name, "role": name, "session": binding.session}
                return binding, plan_schedule(binding, {"slots": [row]})

            def disable(controller, binding, observed, time_at):
                return controller.record_schedule_release(binding.binding_id, 1, "owner", "owner",
                    binding.session, previous=observed, observed_at=time_at, disabled=True,
                    evidence="fixture: independent exact-task disable")

            a, a_plan = assignment("receiver")
            a_observed = self.readback(a_plan, observed_at=at + 1)
            self.assertTrue(store.record_schedule_installation(a_plan, a_observed))
            self.assertTrue(disable(store, b, original, at + 2))
            b_frontier = store.schedule_frontier(b.binding_id, 1)
            c, c_plan = assignment("third")
            # The only unresolved foreign reservation now belongs to A's
            # conflict ledger; no primary installation owns it outright.
            c_observed = self.readback(c_plan, observed_at=at + 3)
            self.assertTrue(store.record_schedule_installation(c_plan, c_observed))
            fresh = BindingStore(Path(tmp))
            for binding, observed in ((a, a_observed), (c, c_observed)):
                self.assertEqual(fresh.schedule_frontier(binding.binding_id, 1), (None, None))
                self.assertEqual(fresh.schedule_task_conflicts(binding.binding_id, 1), {
                    original["native_id"]: {"observation": observed, "releases": []}})
                self.assertFalse(fresh.schedule_accounted(binding.binding_id, binding.generation))
            self.assertTrue(disable(fresh, a, a_observed, at + 4))
            self.assertFalse(fresh.schedule_accounted(c.binding_id, c.generation))
            self.assertTrue(disable(fresh, c, c_observed, at + 5))
            self.assertTrue(confirm_retirement(fresh, a))
            self.assertTrue(confirm_retirement(fresh, c))
            # No unresolved reservation remains. A stale historical readback
            # still cannot be admitted as either installation or conflict.
            d, d_plan = assignment("later")
            stale = self.readback(d_plan, observed_at=at + 5)
            self.assertTrue(fresh.record_schedule_installation(d_plan, stale))
            self.assertEqual(fresh.schedule_frontier(d.binding_id, 1), (None, None))
            self.assertEqual(fresh.schedule_task_conflicts(d.binding_id, 1)[stale["native_id"]]["observation"], stale)
            self.assertFalse(fresh.schedule_accounted(d.binding_id, 1))
            self.assertEqual(fresh.schedule_frontier(b.binding_id, 1), b_frontier)
            self.assertEqual(backend.sent, [])

    def test_primary_observation_survives_foreign_conflict_and_delayed_release(self):
        from otto.hosts.schedule import plan_schedule
        for retirement in ("writer", "transfer"):
            with self.subTest(retirement=retirement), tempfile.TemporaryDirectory() as tmp:
                adapter, backend, store = make(tmp)
                b, table = self.fixture()
                a = Binding("receiver", b.adapter_id, run=b.run, actor="receiver-role",
                            session="receiver-writer", governing_owner="receiver-owner",
                            native_url="https://chatgpt.com/c/receiver")
                a_table = {"slots": [{**table["slots"][0], "binding_id": a.binding_id,
                                     "role": a.actor, "session": a.session}]}
                self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                self.assertEqual(adapter.start(a).status, DeliveryStatus.ACCEPTED)
                b_plan, a_plan = plan_schedule(b, table), plan_schedule(a, a_table)
                t1 = self.readback(b_plan)
                at = t1["observed_at"]
                self.assertTrue(store.record_schedule_installation(b_plan, t1))
                t2 = self.readback(a_plan, native_id=t1["native_id"], observed_at=at + 1)
                self.assertTrue(store.record_schedule_installation(a_plan, t2))
                conflict = store.schedule_task_conflicts(a.binding_id, 1)
                self.assertEqual(conflict, {t1["native_id"]: {"observation": t2, "releases": []}})
                self.assertEqual(store.schedule_frontier(a.binding_id, 1), (None, None))
                identity = (b.binding_id, 1, b.governing_owner, b.governing_owner, b.session)
                # S1 was disabled at T3 (receipt import delayed), then
                # independently observed active for its original assignment at T4.
                delayed = dict(previous=t1, observed_at=at + 2, disabled=True,
                               evidence="fixture: independently verified T3 disable")
                t4 = self.readback(b_plan, observed_at=at + 3,
                                   native_id=t1["native_id"], native_expression="17 * * * *")
                before = store.get_binding(b.binding_id).to_dict()
                fresh = BindingStore(Path(tmp))
                for invalid in ({**t4, "session": a.session}, {**t4, "evidence": ""},
                                {**t4, "observed_at": at, "native_expression": "47 * * * *"}):
                    self.assertFalse(fresh.record_schedule_installation(b_plan, invalid))
                self.assertEqual(fresh.schedule_frontier(b.binding_id, 1), (t1, None))
                self.assertTrue(fresh.record_schedule_installation(b_plan, t4))
                again = BindingStore(Path(tmp))
                self.assertEqual(again.schedule_frontier(b.binding_id, 1), (t4, None))
                self.assertEqual(again.schedule_task_conflicts(a.binding_id, 1), conflict)
                self.assertEqual(again.schedule_frontier(a.binding_id, 1), (None, None))
                self.assertEqual(again.schedule_task_conflicts(b.binding_id, 1), {})
                self.assertEqual(again.get_binding(b.binding_id).to_dict(), before)
                self.assertTrue(again.record_schedule_installation(b_plan, t4))
                self.assertFalse(again.record_schedule_installation(b_plan, t1))
                self.assertFalse(again.record_schedule_installation(b_plan, {
                    **t4, "native_expression": "47 * * * *"}))
                self.assertFalse(again.record_schedule_release(*identity, **delayed))
                self.assertEqual(again.schedule_evidence_history(b.binding_id, 1)["settlements"][-1]
                                 ["previous"], t1)
                self.assertFalse(again.record_schedule_release(*identity, **{**delayed, "previous": t4}))
                self.assertEqual(again.schedule_frontier(b.binding_id, 1), (t4, None))
                if retirement == "transfer":
                    successor = Binding.from_dict(before)
                    successor.generation, successor.session = 2, "next"
                else:
                    successor = Binding(b.binding_id, b.adapter_id, run=b.run, actor=b.actor,
                                        session="next", generation=2, governing_owner=b.governing_owner,
                                        native_url="https://chatgpt.com/")
                next_table = {"slots": [{**table["slots"][0], "generation": 2, "session": "next"}]}
                next_plan = plan_schedule(successor, next_table)
                transfer = dict(old_writer_evidence="fixture: writer actually retired",
                                changes_evidence="fixture: changes accounted for", new_writer="next",
                                confirmation_evidence="fixture: governing owner receipt")

                def retire(controller):
                    if retirement == "writer":
                        return confirm_retirement(controller, b)
                    return controller.record_custody_transfer(b.binding_id, 1, 2,
                        b.governing_owner, b.governing_owner, b.session, **transfer)

                self.assertFalse(again.schedule_accounted(b.binding_id, 1))
                self.assertFalse(again.put_binding(successor))
                fresh_adapter = OmpRelayAdapter(backend=backend, store=again)
                self.assertEqual(fresh_adapter.start(successor).status, DeliveryStatus.REFUSED)
                # Retaining evidence must not authorize either assignment to
                # claim a current match or reserve a competing successor schedule.
                self.assertEqual(fresh_adapter.schedule(b, table, installed=self.readback(
                    b_plan, observed_at=at + 4))["installation"]["status"], "unknown")
                self.assertEqual(fresh_adapter.schedule(a, a_table, installed=self.readback(
                    a_plan, observed_at=at + 4))["installation"]["status"], "unknown")
                denied_readback = self.readback(next_plan, observed_at=at + 4)
                self.assertFalse(again.record_schedule_rebind(*identity, previous=t4,
                    successor_plan=next_plan, observed=denied_readback,
                    evidence="fixture: cannot rebind while foreign reservation is unresolved"))
                self.assertFalse(again.schedule_accounted(a.binding_id, a.generation))
                # Positive disable evidence later than T4 settles B only.
                self.assertTrue(again.record_schedule_release(*identity, previous=t4,
                    observed_at=at + 5, disabled=True, evidence="fixture: independently verified T5 disable"))
                final = BindingStore(Path(tmp))
                self.assertEqual(final.schedule_frontier(b.binding_id, 1)[0], t4)
                self.assertEqual(final.schedule_frontier(b.binding_id, 1)[1]["previous"], t4)
                self.assertEqual(final.schedule_task_conflicts(a.binding_id, 1), conflict)
                self.assertFalse(final.schedule_accounted(a.binding_id, a.generation))
                self.assertTrue(retire(final))
                self.assertEqual(final.schedule_task_conflicts(b.binding_id, 2)[denied_readback["native_id"]]
                                 ["observation"], denied_readback)
                self.assertFalse(final.put_binding(successor))
                self.assertTrue(self._handover_disable(final, successor, denied_readback, at + 6))
                self.assertTrue(final.put_binding(successor))
                successor_adapter = OmpRelayAdapter(backend=backend, store=final)
                self.assertEqual(successor_adapter.start(successor).status, DeliveryStatus.ACCEPTED)
                self.assertEqual(final.schedule_frontier(b.binding_id, 2), (None, None))
                self.assertEqual(final.schedule_task_conflicts(a.binding_id, 1), conflict)
                self.assertEqual(successor_adapter.schedule(successor, next_table, installed=self.readback(
                    next_plan, observed_at=at + 6))["installation"]["status"], "unknown")
                self.assertEqual(backend.sent, [])

    # Whole-handover matrix. All observations and settlements use public
    # trusted-controller boundaries; no fixture edits the persistent ledger.
    def _handover_successor(self, b, table, generation, session, *, transfer=False):
        from otto.hosts.schedule import plan_schedule
        if transfer:
            successor = Binding.from_dict(b.to_dict())
            successor.generation, successor.session = generation, session
        else:
            successor = Binding(b.binding_id, b.adapter_id, run=b.run, actor=b.actor,
                session=session, governing_owner=b.governing_owner, generation=generation,
                native_url="https://chatgpt.com/")
        next_table = {"slots": [{**table["slots"][0], "generation": generation, "session": session}]}
        return successor, next_table, plan_schedule(successor, next_table)

    def _handover_retire(self, store, b, successor, transfer):
        if transfer:
            return store.record_custody_transfer(b.binding_id, b.generation, successor.generation,
                b.governing_owner, b.governing_owner, b.session, "fixture: verified writer retirement",
                new_writer=successor.session, changes_evidence="fixture: accounted changes",
                confirmation_evidence="fixture: governing owner confirmation")
        return confirm_retirement(store, b)

    def _handover_disable(self, store, b, observed, at):
        return store.record_schedule_release(b.binding_id, b.generation, b.governing_owner,
            b.governing_owner, b.session, previous=observed, observed_at=at, disabled=True,
            evidence="fixture: exact task independently verified disabled")

    def _handover_rebind(self, store, b, previous, next_plan, observed):
        return store.record_schedule_rebind(b.binding_id, b.generation, b.governing_owner,
            b.governing_owner, b.session, previous=previous, successor_plan=next_plan,
            observed=observed, evidence="fixture: exact task independently verified rebound")

    def _handover_foreign(self, adapter, b, table, name):
        from otto.hosts.schedule import plan_schedule
        other = Binding(name, b.adapter_id, run=b.run, actor=name, session=name + "-writer",
                        governing_owner=name + "-owner", native_url="https://chatgpt.com/c/" + name)
        other_table = {"slots": [{**table["slots"][0], "binding_id": other.binding_id,
                                  "role": other.actor, "session": other.session}]}
        self.assertEqual(adapter.start(other).status, DeliveryStatus.ACCEPTED)
        return other, other_table, plan_schedule(other, other_table)

    def _handover_blocked(self, tmp, backend, binding, successor):
        fresh = BindingStore(Path(tmp))
        fresh_adapter = OmpRelayAdapter(backend=backend, store=fresh)
        self.assertFalse(fresh.put_binding(successor))
        self.assertNotEqual(fresh_adapter.start(successor).status, DeliveryStatus.ACCEPTED)
        alias = Binding("alias-" + binding.binding_id, binding.adapter_id, run=binding.run,
                        actor=binding.actor, session=successor.session,
                        governing_owner=binding.governing_owner, native_url="https://chatgpt.com/")
        self.assertFalse(fresh.put_binding(alias))
        self.assertNotEqual(fresh_adapter.start(alias).status, DeliveryStatus.ACCEPTED)
        return fresh, fresh_adapter

    def test_h1_unknown_coverage_is_not_absence(self):
        for transfer in (False, True):
            with self.subTest(transfer=transfer), tempfile.TemporaryDirectory() as tmp:
                adapter, backend, store = make(tmp)
                b, table = self.fixture()
                self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                successor, _, _ = self._handover_successor(b, table, 2, "next", transfer=transfer)
                self.assertFalse(store.schedule_accounted(b.binding_id, 1))
                self.assertEqual(store.schedule_coverage(b.binding_id, 1), "unknown")
                self.assertTrue(self._handover_retire(store, b, successor, transfer))
                retired = store.get_binding(b.binding_id).to_dict()
                self.assertEqual(retired["custody"], "retired")
                fresh, fresh_adapter = self._handover_blocked(tmp, backend, b, successor)
                self.assertEqual(fresh_adapter.start(b).status, DeliveryStatus.REFUSED)
                self.assertFalse(fresh.record_schedule_absence(b.binding_id, 1, "owner", "owner", b.session,
                    observed_at=time.time(), evidence="", absent=True))
                self.assertFalse(fresh.record_schedule_absence(b.binding_id, 1, "owner", "other", b.session,
                    observed_at=time.time(), evidence="fixture: not owner", absent=True))
                self.assertTrue(confirm_absence(fresh, b))
                again = BindingStore(Path(tmp))
                self.assertEqual(again.get_binding(b.binding_id).to_dict(), retired)
                self.assertEqual(again.schedule_frontier(b.binding_id, 1), (None, None))
                receipt = again.schedule_evidence_history(b.binding_id, 1)["absences"][0]
                self.assertEqual(receipt["state"], "absent")
                self.assertEqual(receipt["relay_authority"], b.relay_authority)
                self.assertTrue(again.schedule_accounted(b.binding_id, 1))
                self.assertEqual(again.schedule_coverage(b.binding_id, 1), "verified-absent")
                self.assertTrue(again.put_binding(successor))
                self.assertEqual(OmpRelayAdapter(backend=backend, store=again).start(successor).status,
                                 DeliveryStatus.ACCEPTED)

    def test_h6_foreign_evidence_import_order_does_not_change_accounting(self):
        from otto.hosts.schedule import plan_schedule
        for release_first in (False, True):
            for transfer in (False, True):
                with self.subTest(release_first=release_first, transfer=transfer), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    a, a_table, a_plan = self._handover_foreign(adapter, b, table, "receiver")
                    b_plan = plan_schedule(b, table)
                    t1 = self.readback(b_plan)
                    at = t1["observed_at"]
                    t2 = self.readback(a_plan, observed_at=at + 1)
                    self.assertTrue(store.record_schedule_installation(b_plan, t1))
                    if release_first:
                        self.assertTrue(self._handover_disable(store, b, t1, at + 2))
                    self.assertTrue(store.record_schedule_installation(a_plan, t2))
                    if not release_first:
                        self.assertTrue(self._handover_disable(store, b, t1, at + 2))
                    original = store.schedule_frontier(b.binding_id, 1)
                    successor, _, _ = self._handover_successor(a, a_table, 2, "next", transfer=transfer)
                    self.assertTrue(self._handover_retire(store, a, successor, transfer))
                    fresh, _ = self._handover_blocked(tmp, backend, a, successor)
                    self.assertEqual(fresh.schedule_frontier(a.binding_id, 1), (None, None))
                    self.assertEqual(fresh.schedule_task_conflicts(a.binding_id, 1), {
                        t2["native_id"]: {"observation": t2, "releases": []}})
                    self.assertEqual(fresh.schedule_frontier(b.binding_id, 1), original)
                    self.assertTrue(fresh.record_schedule_installation(a_plan, t2))
                    self.assertEqual(len(fresh.schedule_evidence_history(a.binding_id, 1)["observations"]), 1)
                    self.assertTrue(self._handover_disable(fresh, a, t2, at + 3))
                    again = BindingStore(Path(tmp))
                    self.assertTrue(again.put_binding(successor))
                    self.assertEqual(again.schedule_frontier(b.binding_id, 1), original)
                    self.assertEqual(OmpRelayAdapter(backend=backend, store=again).start(successor).status,
                                     DeliveryStatus.ACCEPTED)

    def test_h7_provisional_rebind_revalidated_against_intervening_foreign_evidence(self):
        from otto.hosts.schedule import plan_schedule
        for transfer in (False, True):
            for alternative in (False, True):
                with self.subTest(transfer=transfer, alternative=alternative), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    a, _, a_plan = self._handover_foreign(adapter, b, table, "receiver")
                    b_plan = plan_schedule(b, table)
                    successor, next_table, next_plan = self._handover_successor(b, table, 2, "next", transfer=transfer)
                    t1 = self.readback(b_plan)
                    at = t1["observed_at"]
                    t2 = self.readback(next_plan, observed_at=at + 1)
                    self.assertTrue(store.record_schedule_installation(b_plan, t1))
                    self.assertTrue(self._handover_rebind(store, b, t1, next_plan, t2))
                    original = store.schedule_frontier(b.binding_id, 1)[1]
                    self.assertTrue(self._handover_retire(store, b, successor, transfer))
                    t3 = self.readback(a_plan, observed_at=at + 2)
                    self.assertTrue(store.record_schedule_installation(a_plan, t3))
                    fresh, fresh_adapter = self._handover_blocked(tmp, backend, b, successor)
                    self.assertEqual(fresh.schedule_installation(b.binding_id, 2), t2)
                    self.assertEqual(fresh.schedule_frontier(a.binding_id, 1), (None, None))
                    # No unrelated role/assignment is blocked by this task.
                    c, c_table, _ = self._handover_foreign(fresh_adapter, b, table, "unrelated")
                    c_next, _, _ = self._handover_successor(c, c_table, 2, "unrelated-next")
                    self.assertTrue(confirm_absence(fresh, c))
                    self.assertTrue(confirm_retirement(fresh, c))
                    self.assertTrue(fresh.put_binding(c_next))
                    self.assertEqual(fresh_adapter.start(c_next).status, DeliveryStatus.ACCEPTED)
                    self.assertTrue(self._handover_disable(fresh, a, t3, at + 3))
                    again, _ = self._handover_blocked(tmp, backend, b, successor)
                    self.assertEqual(again.schedule_frontier(b.binding_id, 1)[1], original)
                    # Even a conformant successor observation before the
                    # foreign disable is not sufficient for activation.
                    interim = self.readback(next_plan, observed_at=at + 2.5)
                    self.assertTrue(again.record_schedule_installation(next_plan, interim))
                    again, _ = self._handover_blocked(tmp, backend, b, successor)
                    if alternative:
                        self.assertTrue(self._handover_disable(again, successor, interim, at + 4))
                    else:
                        fresh_readback = self.readback(next_plan, observed_at=at + 4)
                        self.assertTrue(again.record_schedule_installation(next_plan, fresh_readback))
                    final = BindingStore(Path(tmp))
                    self.assertEqual(final.get_binding(b.binding_id).custody, "retired")
                    self.assertEqual(final.schedule_frontier(b.binding_id, 1)[1], original)
                    self.assertTrue(final.put_binding(successor))
                    self.assertEqual(OmpRelayAdapter(backend=backend, store=final).start(successor).status,
                                     DeliveryStatus.ACCEPTED)
                    self.assertEqual(backend.sent, [])

    def test_h8_provisional_drift_and_additional_task_have_independent_frontiers(self):
        from otto.hosts.schedule import plan_schedule
        for transfer in (False, True):
            for changed_declaration in (False, True):
                with self.subTest(transfer=transfer, changed_declaration=changed_declaration), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    successor, next_table, next_plan = self._handover_successor(b, table, 2, "next", transfer=transfer)
                    t1 = self.readback(plan)
                    at = t1["observed_at"]
                    t2 = self.readback(next_plan, observed_at=at + 1)
                    self.assertTrue(store.record_schedule_installation(plan, t1))
                    self.assertTrue(self._handover_rebind(store, b, t1, next_plan, t2))
                    original = store.schedule_frontier(b.binding_id, 1)[1]
                    self.assertTrue(self._handover_retire(store, b, successor, transfer))
                    if changed_declaration:
                        next_table["slots"][0]["due_minutes"] = [20, 50]
                        revised_plan = plan_schedule(successor, next_table)
                        t3 = self.readback(revised_plan, observed_at=at + 2)
                    else:
                        revised_plan = next_plan
                        t3 = self.readback(next_plan, observed_at=at + 2, native_expression="17 * * * *")
                    self.assertTrue(store.record_schedule_installation(revised_plan, t3))
                    t4 = self.readback(revised_plan, observed_at=at + 3, native_id="extra-task")
                    self.assertTrue(store.record_schedule_installation(revised_plan, t4))
                    fresh, _ = self._handover_blocked(tmp, backend, b, successor)
                    self.assertEqual(fresh.schedule_installation(b.binding_id, 2), t3)
                    self.assertEqual(fresh.schedule_task_conflicts(b.binding_id, 2)[t4["native_id"]]["observation"], t4)
                    self.assertTrue(self._handover_disable(fresh, successor, t4, at + 4))
                    again, _ = self._handover_blocked(tmp, backend, b, successor)
                    recovered = self.readback(revised_plan, observed_at=at + 5)
                    self.assertTrue(again.record_schedule_installation(revised_plan, recovered))
                    if changed_declaration:
                        # A changed slot declaration requires a fresh exact
                        # owner-confirmed rebind; the old digest is not authority.
                        again, _ = self._handover_blocked(tmp, backend, b, successor)
                        self.assertTrue(self._handover_rebind(again, b, t1, revised_plan, recovered))
                        self.assertEqual(again.schedule_disposition_history(b.binding_id, 1), [original])
                    final = BindingStore(Path(tmp))
                    self.assertEqual(final.get_binding(b.binding_id).custody, "retired")
                    self.assertTrue(final.put_binding(successor))
                    self.assertEqual(final.schedule_installation(b.binding_id, 2), recovered)
                    self.assertEqual(OmpRelayAdapter(backend=backend, store=final).start(successor).status,
                                     DeliveryStatus.ACCEPTED)

    def test_h8_transfer_nominee_first_task_is_conflict_evidence_not_writer_authority(self):
        from otto.hosts.schedule import plan_schedule
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            successor, _, next_plan = self._handover_successor(b, table, 2, "next", transfer=True)
            self.assertTrue(confirm_absence(store, b))
            self.assertTrue(self._handover_retire(store, b, successor, True))
            observed = self.readback(next_plan)
            self.assertTrue(store.record_schedule_installation(next_plan, observed))
            fresh, _ = self._handover_blocked(tmp, backend, b, successor)
            self.assertEqual(fresh.schedule_frontier(b.binding_id, 2), (None, None))
            self.assertEqual(fresh.schedule_task_conflicts(b.binding_id, 2)[observed["native_id"]]["observation"], observed)
            self.assertTrue(self._handover_disable(fresh, successor, observed, observed["observed_at"] + 1))
            self.assertTrue(BindingStore(Path(tmp)).put_binding(successor))

    def test_h8_denied_stale_rebind_retains_verified_nominee_task(self):
        from otto.hosts.schedule import plan_schedule
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            plan = plan_schedule(b, table)
            successor, _, next_plan = self._handover_successor(b, table, 2, "next")
            t1 = self.readback(plan)
            at = t1["observed_at"]
            self.assertTrue(store.record_schedule_installation(plan, t1))
            t2 = self.readback(plan, observed_at=at + 1)
            self.assertTrue(store.record_schedule_installation(plan, t2))
            # This receipt cannot settle old T1, but its independently
            # verified readback establishes a separate nominated task.
            t3 = self.readback(next_plan, observed_at=at + 2)
            self.assertFalse(self._handover_rebind(store, b, t1, next_plan, t3))
            fresh = BindingStore(Path(tmp))
            self.assertEqual(fresh.schedule_frontier(b.binding_id, 1), (t2, None))
            self.assertEqual(fresh.schedule_frontier(b.binding_id, 2), (None, None))
            self.assertEqual(fresh.schedule_task_conflicts(b.binding_id, 2)[t3["native_id"]]["observation"], t3)
            self.assertTrue(confirm_retirement(fresh, b))
            self.assertTrue(self._handover_disable(fresh, b, t2, at + 3))
            again, _ = self._handover_blocked(tmp, backend, b, successor)
            self.assertTrue(self._handover_disable(again, successor, t3, at + 4))
            self.assertTrue(BindingStore(Path(tmp)).put_binding(successor))

    def test_h9_equal_time_contradictions_are_durable_until_later_settlement(self):
        from otto.hosts.schedule import plan_schedule
        for kind in ("primary-release", "primary-rebind", "conflict-release"):
            for transfer in (False, True):
                with self.subTest(kind=kind, transfer=transfer), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    successor, _, next_plan = self._handover_successor(b, table, 2, "next", transfer=transfer)
                    t1 = self.readback(plan)
                    at = t1["observed_at"]
                    if kind == "conflict-release":
                        a, _, a_plan = self._handover_foreign(adapter, b, table, "owner-of-task")
                        at = time.time()
                        t1 = self.readback(plan, observed_at=at + .1)
                        at = t1["observed_at"]
                        self.assertTrue(store.record_schedule_installation(a_plan, self.readback(a_plan, observed_at=at)))
                    self.assertTrue(store.record_schedule_installation(plan, t1))
                    t2 = at + 1
                    if kind == "primary-rebind":
                        self.assertTrue(self._handover_rebind(store, b, t1, next_plan,
                            self.readback(next_plan, observed_at=t2)))
                    else:
                        self.assertTrue(self._handover_disable(store, b, t1, t2))
                    self.assertTrue(self._handover_retire(store, b, successor, transfer))
                    frontier = store.schedule_frontier(b.binding_id, 1)
                    conflicts = store.schedule_task_conflicts(b.binding_id, 1)
                    ambiguous = self.readback(plan, observed_at=t2, native_expression="17 * * * *")
                    # False means no authoritative frontier advancement;
                    # the independently verified contradiction must survive.
                    self.assertFalse(store.record_schedule_installation(plan, ambiguous))
                    fresh, _ = self._handover_blocked(tmp, backend, b, successor)
                    self.assertEqual(fresh.schedule_frontier(b.binding_id, 1), frontier)
                    self.assertEqual(fresh.schedule_task_conflicts(b.binding_id, 1), conflicts)
                    self.assertEqual(fresh.schedule_evidence_history(b.binding_id, 1)["temporal_conflicts"],
                                     {t1["native_id"]: [ambiguous]})
                    self.assertFalse(fresh.record_schedule_installation(plan, ambiguous))
                    self.assertFalse(fresh.record_schedule_installation(plan, t1))
                    self.assertFalse(fresh.schedule_accounted(b.binding_id, 1))
                    self.assertFalse(self._handover_disable(fresh, b, t1, t2))
                    if kind == "primary-rebind":
                        self.assertTrue(self._handover_rebind(fresh, b, t1, next_plan,
                            self.readback(next_plan, observed_at=t2 + 1)))
                    else:
                        self.assertTrue(self._handover_disable(fresh, b, t1, t2 + 1))
                    final = BindingStore(Path(tmp))
                    temporal = final.schedule_evidence_history(b.binding_id, 1)["temporal_conflicts"][t1["native_id"]]
                    self.assertIn(ambiguous, temporal)
                    if kind == "primary-rebind":
                        # The attempted same-time disable is itself verified
                        # contradictory settlement evidence, not just a failed
                        # request. Both receipts remain in history.
                        self.assertEqual({e["settlement"]["state"] for e in temporal if "settlement" in e},
                                         {"released", "rebound"})
                    else:
                        self.assertEqual(temporal, [ambiguous])
                    self.assertTrue(final.schedule_accounted(b.binding_id, 1))
                    self.assertTrue(final.put_binding(successor))

    def test_h10_historical_primary_and_conflict_only_obligations_carry_to_later_handover(self):
        from otto.hosts.schedule import plan_schedule
        for conflict_only in (False, True):
            for transfer in (False, True):
                with self.subTest(conflict_only=conflict_only, transfer=transfer), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    t1 = self.readback(plan)
                    at = t1["observed_at"]
                    if conflict_only:
                        foreign, _, fp = self._handover_foreign(adapter, b, table, "foreign")
                        at = time.time()
                        t1 = self.readback(plan, observed_at=at + .1)
                        at = t1["observed_at"]
                        self.assertTrue(store.record_schedule_installation(fp, self.readback(fp, observed_at=at)))
                        self.assertTrue(store.record_schedule_installation(fp, self.readback(fp,
                            native_id="historical-extra", observed_at=at + .5)))
                    self.assertTrue(store.record_schedule_installation(plan, t1))
                    self.assertTrue(self._handover_disable(store, b, t1, at + 1))
                    successor, next_table, next_plan = self._handover_successor(b, table, 2, "next", transfer=transfer)
                    self.assertTrue(self._handover_retire(store, b, successor, transfer))
                    self.assertTrue(store.put_binding(successor))
                    self.assertEqual(adapter.start(successor).status, DeliveryStatus.ACCEPTED)
                    self.assertTrue(confirm_absence(store, successor))
                    # The predecessor remains an accountable historical
                    # assignment, including conflict-only rows and new IDs.
                    t3 = self.readback(plan, observed_at=at + 2)
                    t4 = self.readback(plan, observed_at=at + 3, native_id="historical-extra")
                    self.assertTrue(store.record_schedule_installation(plan, t3))
                    self.assertTrue(store.record_schedule_installation(plan, t4))
                    fresh = BindingStore(Path(tmp))
                    fresh_adapter = OmpRelayAdapter(backend=backend, store=fresh)
                    self.assertEqual(fresh.get_binding(b.binding_id).generation, 2)
                    self.assertEqual(fresh_adapter.start(b).status, DeliveryStatus.REFUSED)
                    self.assertEqual(fresh_adapter.schedule(successor, next_table)["installation"]["status"], "unknown")
                    self.assertIn("earlier generation", fresh_adapter.schedule(successor, next_table)
                                  ["installation"]["reason"])
                    third, _, _ = self._handover_successor(successor, next_table, 3, "third", transfer=transfer)
                    self.assertTrue(self._handover_retire(fresh, successor, third, transfer))
                    again, _ = self._handover_blocked(tmp, backend, successor, third)
                    self.assertTrue(self._handover_disable(again, b, t3, at + 4))
                    again, _ = self._handover_blocked(tmp, backend, successor, third)
                    self.assertTrue(self._handover_disable(again, b, t4, at + 5))
                    final = BindingStore(Path(tmp))
                    self.assertTrue(final.put_binding(third))
                    self.assertEqual(final.get_binding(b.binding_id).generation, 3)
                    self.assertEqual(OmpRelayAdapter(backend=backend, store=final).start(third).status,
                                     DeliveryStatus.ACCEPTED)

    def test_h10_historical_assignment_remains_accountable_after_alternative_binding_activation(self):
        from otto.hosts.schedule import plan_schedule
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            plan = plan_schedule(b, table)
            self.assertTrue(confirm_absence(store, b))
            self.assertTrue(confirm_retirement(store, b))
            replacement = Binding("replacement", b.adapter_id, run=b.run, actor=b.actor,
                session="replacement-writer", governing_owner=b.governing_owner,
                native_url="https://chatgpt.com/")
            replacement_table = {"slots": [{**table["slots"][0], "binding_id": replacement.binding_id,
                                             "session": replacement.session}]}
            self.assertEqual(adapter.start(replacement).status, DeliveryStatus.ACCEPTED)
            self.assertTrue(confirm_absence(store, replacement))
            historical = self.readback(plan)
            self.assertTrue(store.record_schedule_installation(plan, historical))
            fresh = BindingStore(Path(tmp))
            fresh_adapter = OmpRelayAdapter(backend=backend, store=fresh)
            self.assertEqual(fresh.get_binding(replacement.binding_id).custody, "created")
            self.assertEqual(fresh.get_binding(b.binding_id).custody, "retired")
            self.assertIn("related predecessor", fresh_adapter.schedule(replacement, replacement_table)
                          ["installation"]["reason"])
            next_binding, _, _ = self._handover_successor(replacement, replacement_table, 2, "next")
            self.assertTrue(confirm_retirement(fresh, replacement))
            again, _ = self._handover_blocked(tmp, backend, replacement, next_binding)
            self.assertTrue(self._handover_disable(again, b, historical, historical["observed_at"] + 1))
            final = BindingStore(Path(tmp))
            self.assertTrue(final.put_binding(next_binding))
            self.assertEqual(OmpRelayAdapter(backend=backend, store=final).start(next_binding).status,
                             DeliveryStatus.ACCEPTED)

    def test_h11_scheduler_evidence_during_uncertain_browser_custody(self):
        from otto.hosts.schedule import plan_schedule
        for uncertainty in ("creation", "stop"):
            with self.subTest(uncertainty=uncertainty), tempfile.TemporaryDirectory() as tmp:
                adapter, backend, store = make(tmp)
                b, table = self.fixture()
                if uncertainty == "creation":
                    real_create = backend.create_target
                    def lost(url):
                        real_create(url)
                        raise RelayUnavailable("fixture: lost create acknowledgement")
                    backend.create_target = lost
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.UNKNOWN)
                else:
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    backend.close_target = lambda target: False
                    self.assertEqual(adapter.stop(b).status, DeliveryStatus.UNKNOWN)
                original = store.get_binding(b.binding_id).to_dict()
                plan = plan_schedule(b, table)
                observed = self.readback(plan)
                self.assertTrue(store.record_schedule_installation(plan, observed))
                fresh = BindingStore(Path(tmp))
                self.assertEqual(fresh.schedule_installation(b.binding_id, 1), observed)
                self.assertEqual(fresh.get_binding(b.binding_id).to_dict(), original)
                self.assertTrue(self._handover_disable(fresh, b, observed, observed["observed_at"] + 1))
                again = BindingStore(Path(tmp))
                self.assertTrue(again.schedule_accounted(b.binding_id, 1))
                self.assertEqual(again.get_binding(b.binding_id).to_dict(), original)
                successor, _, _ = self._handover_successor(b, table, 2, "next")
                self.assertFalse(confirm_retirement(again, b))
                self._handover_blocked(tmp, backend, b, successor)
                self.assertEqual(backend.sent, [])

    def test_equal_time_settlement_receipts_block_carry_in_both_import_orders(self):
        from otto.hosts.schedule import plan_schedule
        for release_first in (True, False):
            for transfer in (True, False):
                for final_rebind in (True, False):
                    with self.subTest(release_first=release_first, transfer=transfer,
                                      final_rebind=final_rebind), tempfile.TemporaryDirectory() as tmp:
                        adapter, backend, store = make(tmp)
                        b, table = self.fixture()
                        self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                        plan = plan_schedule(b, table)
                        successor, _, next_plan = self._handover_successor(b, table, 2, "next", transfer=transfer)
                        t1 = self.readback(plan)
                        at = t1["observed_at"]
                        t2 = self.readback(next_plan, observed_at=at + 1)
                        self.assertTrue(store.record_schedule_installation(plan, t1))

                        def release(controller):
                            return self._handover_disable(controller, b, t1, at + 1)

                        def rebind(controller):
                            return self._handover_rebind(controller, b, t1, next_plan, t2)

                        first, second = (release, rebind) if release_first else (rebind, release)
                        self.assertTrue(first(store))
                        original = store.schedule_frontier(b.binding_id, 1)[1]
                        fresh = BindingStore(Path(tmp))
                        self.assertFalse(second(fresh))
                        again = BindingStore(Path(tmp))
                        self.assertEqual(again.schedule_frontier(b.binding_id, 1), (t1, original))
                        self.assertEqual(again.schedule_installation(b.binding_id, 2), t2)
                        history = again.schedule_evidence_history(b.binding_id, 1)
                        self.assertEqual({r["state"] for r in history["settlements"]}, {"released", "rebound"})
                        self.assertEqual({r["settlement"]["state"] for r in
                            history["temporal_conflicts"][t1["native_id"]]}, {"released", "rebound"})
                        self.assertFalse(again.schedule_accounted(b.binding_id, 1))
                        self.assertFalse(first(again))
                        self.assertFalse(second(again))
                        self.assertEqual(again.schedule_evidence_history(b.binding_id, 1), history)
                        self.assertTrue(self._handover_retire(again, b, successor, transfer))
                        blocked, _ = self._handover_blocked(tmp, backend, b, successor)
                        self.assertEqual(blocked.get_binding(b.binding_id).custody, "retired")
                        if final_rebind:
                            t3 = self.readback(next_plan, observed_at=at + 2)
                            self.assertTrue(self._handover_rebind(blocked, b, t1, next_plan, t3))
                        else:
                            self.assertTrue(self._handover_disable(blocked, b, t1, at + 2))
                            self.assertFalse(blocked.put_binding(successor))
                            self.assertTrue(self._handover_disable(blocked, successor, t2, at + 3))
                        final = BindingStore(Path(tmp))
                        self.assertEqual(final.schedule_disposition_history(b.binding_id, 1), [original])
                        self.assertEqual(final.schedule_evidence_history(b.binding_id, 1)["temporal_conflicts"],
                                         history["temporal_conflicts"])
                        self.assertTrue(final.schedule_accounted(b.binding_id, 1))
                        self.assertTrue(final.put_binding(successor))
                        self.assertEqual(OmpRelayAdapter(backend=backend, store=final).start(successor).status,
                                         DeliveryStatus.ACCEPTED)
                        self.assertEqual(backend.sent, [])

    def test_scheduler_inception_survives_provisional_prepared_active_and_archived_boundaries(self):
        from otto.hosts.schedule import plan_schedule
        for transfer in (True, False):
            for phase in ("provisional", "registered", "active", "archived"):
                with self.subTest(transfer=transfer, phase=phase), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    t0 = self.readback(plan)
                    at = t0["observed_at"]
                    nominated, next_table, next_plan = self._handover_successor(b, table, 2, "next", transfer=transfer)
                    t1 = self.readback(next_plan, observed_at=at + 1)
                    self.assertTrue(store.record_schedule_installation(plan, t0))
                    self.assertTrue(self._handover_rebind(store, b, t0, next_plan, t1))
                    inception = store.schedule_assignment_inception(b.binding_id, 2)
                    self.assertEqual(inception, t1["observed_at"])
                    # Independent readback predates browser object construction,
                    # but follows the durable exact scheduler nomination.
                    t2 = self.readback(next_plan, native_id="delayed-extra", observed_at=at + 2)
                    successor = Binding.from_dict(nominated.to_dict())
                    successor.created_at = at + 3
                    if transfer:
                        # Make the actual owner retirement witness later than
                        # T1; otherwise the wall clock in this synthetic future
                        # timeline would independently qualify the T0.5 fact.
                        self.assertTrue(store.record_custody_transfer(b.binding_id, 1, 2,
                            b.governing_owner, b.governing_owner, b.session, "fixture: writer retired",
                            old_writer_evidence_at=at + 3, new_writer=successor.session,
                            changes_evidence="fixture: accounted changes", confirmation_evidence="fixture: owner"))
                    else:
                        self.assertTrue(self._handover_retire(store, b, successor, transfer))
                    fresh = BindingStore(Path(tmp))
                    self.assertFalse(fresh.record_schedule_installation(next_plan, {**t2, "observed_at": at + .5}))
                    self.assertFalse(fresh.record_schedule_installation(next_plan, {**t2, "session": "unrelated"}))
                    if phase != "provisional":
                        self.assertTrue(fresh.put_binding(successor))
                    if phase in ("active", "archived"):
                        self.assertEqual(OmpRelayAdapter(backend=backend, store=fresh).start(successor).status,
                                         DeliveryStatus.ACCEPTED)
                    if phase == "archived":
                        self.assertTrue(self._handover_disable(fresh, successor, t1, at + 4))
                        third, third_table, _ = self._handover_successor(successor, next_table, 3, "third", transfer=transfer)
                        if transfer:
                            # This fixture uses explicit observation times; the
                            # retirement witness must also follow construction.
                            self.assertTrue(fresh.record_custody_transfer(successor.binding_id, 2, 3,
                                successor.governing_owner, successor.governing_owner, successor.session,
                                "fixture: verified writer retirement", old_writer_evidence_at=at + 4.5,
                                new_writer=third.session, changes_evidence="fixture: accounted changes",
                                confirmation_evidence="fixture: owner confirmation"))
                        else:
                            self.assertTrue(self._handover_retire(fresh, successor, third, transfer))
                        self.assertTrue(fresh.put_binding(third))
                        self.assertEqual(OmpRelayAdapter(backend=backend, store=fresh).start(third).status,
                                         DeliveryStatus.ACCEPTED)
                    restarted = BindingStore(Path(tmp))
                    self.assertEqual(restarted.schedule_assignment_inception(b.binding_id, 2), inception)
                    self.assertTrue(confirm_absence(restarted, successor, at=at + 2.5))
                    self.assertTrue(restarted.record_schedule_installation(next_plan, t2))
                    again = BindingStore(Path(tmp))
                    self.assertEqual(again.schedule_installation(b.binding_id, 2), t1)
                    self.assertEqual(again.schedule_task_conflicts(b.binding_id, 2)[t2["native_id"]]["observation"], t2)
                    self.assertTrue(again.record_schedule_installation(next_plan, t2))
                    self.assertFalse(again.record_schedule_installation(next_plan, {**t2, "observed_at": at + 1.5}))
                    self.assertFalse(again.schedule_accounted(b.binding_id, 2))
                    fresh_adapter = OmpRelayAdapter(backend=backend, store=again)
                    if phase == "provisional":
                        self.assertFalse(again.put_binding(successor))
                        self.assertEqual(fresh_adapter.start(successor).status, DeliveryStatus.REFUSED)
                    elif phase == "registered" and not transfer:
                        before = backend.create_calls
                        self.assertEqual(fresh_adapter.start(successor).status, DeliveryStatus.REFUSED)
                        self.assertEqual(backend.create_calls, before)
                    else:
                        # Established successor custody is not retroactively revoked.
                        current = third if phase == "archived" else successor
                        self.assertEqual(again.get_binding(b.binding_id).generation, current.generation)
                        self.assertIn(again.get_binding(b.binding_id).custody, ("created", "adopted"))
                        self.assertEqual(fresh_adapter.start(current).status, DeliveryStatus.ACCEPTED)
                    self.assertEqual(fresh_adapter.start(b).status, DeliveryStatus.REFUSED)
                    self.assertTrue(self._handover_disable(again, successor, t2, at + 5))
                    final = BindingStore(Path(tmp))
                    if phase == "provisional":
                        self.assertTrue(final.put_binding(successor))
                    if phase != "archived":
                        self.assertEqual(OmpRelayAdapter(backend=backend, store=final).start(successor).status,
                                         DeliveryStatus.ACCEPTED)
                    self.assertEqual(final.schedule_assignment_inception(b.binding_id, 2), inception)
                    self.assertEqual(backend.sent, [])

    def test_prepared_successor_accepts_exact_scheduler_evidence_before_browser_custody(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            self.assertTrue(confirm_absence(store, b))
            self.assertTrue(confirm_retirement(store, b))
            successor, _, next_plan = self._handover_successor(b, table, 2, "next")
            self.assertTrue(store.put_binding(successor))
            fresh = BindingStore(Path(tmp))
            prepared = fresh.get_binding(b.binding_id).to_dict()
            self.assertFalse(prepared["relay_authority"])
            inception = fresh.schedule_assignment_inception(b.binding_id, 2)
            self.assertIsNotNone(inception)
            observed = self.readback(next_plan, observed_at=inception + 1, native_expression="17 * * * *")
            for invalid in ({**observed, "session": b.session}, {**observed, "observed_at": inception - 1},
                            {**observed, "relay_authority": {"foreign": True}}):
                self.assertFalse(fresh.record_schedule_installation(next_plan, invalid))
            self.assertTrue(fresh.record_schedule_installation(next_plan, observed))
            again = BindingStore(Path(tmp))
            self.assertEqual(again.get_binding(b.binding_id).to_dict(), prepared)
            self.assertFalse(again.schedule_accounted(b.binding_id, 2))
            self.assertEqual(again.schedule_task_conflicts(b.binding_id, 2)[observed["native_id"]]["observation"], observed)
            self.assertTrue(confirm_absence(again, successor, at=inception + 2))
            self.assertFalse(again.schedule_accounted(b.binding_id, 2))
            fresh_adapter = OmpRelayAdapter(backend=backend, store=again)
            self.assertEqual(fresh_adapter.start(successor).status, DeliveryStatus.REFUSED)
            self.assertEqual(backend.create_calls, 1)
            self.assertTrue(self._handover_disable(again, successor, observed, inception + 3))
            final = BindingStore(Path(tmp))
            self.assertEqual(final.get_binding(b.binding_id).to_dict(), prepared)
            self.assertEqual(OmpRelayAdapter(backend=backend, store=final).start(successor).status,
                             DeliveryStatus.ACCEPTED)
            self.assertEqual(final.schedule_assignment_inception(b.binding_id, 2), inception)
            self.assertEqual(backend.sent, [])

    def test_first_drifted_rebind_retains_nominee_without_authority(self):
        from otto.hosts.schedule import plan_schedule
        for semantics in ("drift", "unqualified"):
            for transfer in (True, False):
                with self.subTest(semantics=semantics, transfer=transfer), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    t1 = self.readback(plan)
                    at = t1["observed_at"]
                    self.assertTrue(store.record_schedule_installation(plan, t1))
                    self.assertTrue(self._handover_disable(store, b, t1, at + 1))
                    successor, _, next_plan = self._handover_successor(b, table, 2, "next", transfer=transfer)
                    observed = self.readback(next_plan, observed_at=at + 2,
                        **({"native_expression": "17 * * * *"} if semantics == "drift" else {"dialect": "unknown"}))
                    self.assertFalse(self._handover_rebind(store, b, t1, next_plan, observed))
                    fresh = BindingStore(Path(tmp))
                    self.assertEqual(fresh.schedule_assignment_inception(b.binding_id, 2), observed["observed_at"])
                    self.assertEqual(fresh.schedule_frontier(b.binding_id, 2), (None, None))
                    self.assertEqual(fresh.schedule_task_conflicts(b.binding_id, 2)[observed["native_id"]]["observation"], observed)
                    self.assertFalse(fresh.schedule_accounted(b.binding_id, 2))
                    self.assertEqual(fresh.schedule_evidence_history(b.binding_id, 1)["settlements"][-1]
                                     ["successor_readback"], observed)
                    self.assertTrue(self._handover_retire(fresh, b, successor, transfer))
                    again, _ = self._handover_blocked(tmp, backend, b, successor)
                    self.assertEqual(again.get_binding(b.binding_id).custody, "retired")
                    self.assertTrue(self._handover_disable(again, b, t1, at + 3))
                    self.assertFalse(again.put_binding(successor))
                    self.assertTrue(self._handover_disable(again, successor, observed, at + 4))
                    final = BindingStore(Path(tmp))
                    self.assertTrue(final.put_binding(successor))
                    self.assertEqual(OmpRelayAdapter(backend=backend, store=final).start(successor).status,
                                     DeliveryStatus.ACCEPTED)
                    self.assertEqual(backend.sent, [])

    def test_first_native_custody_rechecks_predecessor_after_registration(self):
        from otto.hosts.schedule import plan_schedule
        for alias in (False, True):
            for adopt in (False, True):
                with self.subTest(alias=alias, adopt=adopt), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    self.assertTrue(confirm_absence(store, b))
                    self.assertTrue(confirm_retirement(store, b))
                    successor, _, _ = self._handover_successor(b, table, 2, "next")
                    if alias:
                        successor.binding_id, successor.generation = "replacement", 1
                    if adopt:
                        successor.native_url, successor.native_id, successor.custody = (
                            "https://chatgpt.com/c/explicit-successor", "existing-next", "adopted")
                        backend.targets[successor.native_id] = {"id": successor.native_id, "type": "page",
                                                               "url": successor.native_url}
                        backend.history[successor.native_id] = []
                    self.assertTrue(store.put_binding(successor))
                    prepared = store.get_binding(successor.binding_id).to_dict()
                    historical = self.readback(plan)
                    fresh = BindingStore(Path(tmp))
                    self.assertTrue(fresh.record_schedule_installation(plan, historical))
                    again = BindingStore(Path(tmp))
                    fresh_adapter = OmpRelayAdapter(backend=backend, store=again)
                    count = backend.create_calls
                    self.assertEqual(fresh_adapter.start(successor).status, DeliveryStatus.REFUSED)
                    self.assertEqual(backend.create_calls, count)
                    self.assertEqual(again.get_binding(successor.binding_id).to_dict(), prepared)
                    self.assertEqual(fresh_adapter.start(b).status, DeliveryStatus.REFUSED)
                    alternate = Binding("second-alias", b.adapter_id, run=b.run, actor=b.actor, session="other",
                        governing_owner=b.governing_owner, native_url="https://chatgpt.com/")
                    self.assertFalse(again.put_binding(alternate))
                    self.assertNotEqual(fresh_adapter.start(alternate).status, DeliveryStatus.ACCEPTED)
                    self.assertTrue(self._handover_disable(again, b, historical, historical["observed_at"] + 1))
                    final = BindingStore(Path(tmp))
                    self.assertEqual(OmpRelayAdapter(backend=backend, store=final).start(successor).status,
                                     DeliveryStatus.ACCEPTED)
                    self.assertEqual(backend.create_calls, count if adopt else count + 1)
                    self.assertEqual(backend.sent, [])

    def test_pending_task_evidence_qualifies_only_after_earlier_inception(self):
        from otto.hosts.schedule import plan_schedule
        for pending_first in (True, False):
            with self.subTest(pending_first=pending_first), tempfile.TemporaryDirectory() as tmp:
                adapter, backend, store = make(tmp)
                b, table = self.fixture()
                self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                plan = plan_schedule(b, table)
                successor, _, next_plan = self._handover_successor(b, table, 2, "next", transfer=True)
                t0 = self.readback(plan)
                at = t0["observed_at"]
                t1 = self.readback(next_plan, observed_at=at + 1)
                t2 = self.readback(next_plan, native_id="pending-task", observed_at=at + 2)
                self.assertTrue(store.record_schedule_installation(plan, t0))
                self.assertTrue(store.record_custody_transfer(b.binding_id, 1, 2, "owner", "owner", b.session,
                    "fixture: writer retired", old_writer_evidence_at=at + 3, new_writer=successor.session,
                    changes_evidence="fixture: accounted changes", confirmation_evidence="fixture: owner receipt"))
                store = BindingStore(Path(tmp))
                if pending_first:
                    self.assertFalse(store.record_schedule_installation(next_plan, t2))
                    store = BindingStore(Path(tmp))
                    self.assertIn(t2, [e["observation"] for e in
                        store.schedule_evidence_history(b.binding_id, 2)["observations"]])
                    self.assertFalse(store.schedule_accounted(b.binding_id, 2))
                    # Observation-only case: do not submit a settlement here.
                    # The next regression proves pending receipt reconsideration.
                    self.assertEqual(store.schedule_evidence_history(b.binding_id, 2)["settlements"], [])
                    self.assertFalse(store.put_binding(successor))
                self._handover_rebind(store, b, t0, next_plan, t1)
                store = BindingStore(Path(tmp))
                if not pending_first:
                    self.assertTrue(store.record_schedule_installation(next_plan, t2))
                self.assertEqual(store.schedule_assignment_inception(b.binding_id, 2), at + 1)
                self.assertFalse(store.put_binding(successor))
                self.assertFalse(store.schedule_accounted(b.binding_id, 2))
                self.assertEqual(store.schedule_task_conflicts(b.binding_id, 2)[t2["native_id"]]["observation"], t2)
                history = store.schedule_evidence_history(b.binding_id, 2)
                store.record_schedule_installation(next_plan, t2)
                self.assertEqual(store.schedule_evidence_history(b.binding_id, 2), history)
                self.assertTrue(self._handover_disable(store, successor, t2, at + 4))
                store = BindingStore(Path(tmp))
                self.assertTrue(store.put_binding(successor))
                self.assertEqual(OmpRelayAdapter(backend=backend, store=store).start(successor).status,
                                 DeliveryStatus.ACCEPTED)

    def test_pending_exact_disable_receipt_is_reused_after_earlier_inception(self):
        from otto.hosts.schedule import plan_schedule
        for pending_first in (True, False):
            for disable_offset in (2.5, 3.5):
                with self.subTest(pending_first=pending_first, disable_offset=disable_offset), \
                        tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    successor, _, next_plan = self._handover_successor(b, table, 2, "next", transfer=True)
                    t0 = self.readback(plan)
                    at = t0["observed_at"]
                    t1 = self.readback(next_plan, observed_at=at + 1)
                    t2 = self.readback(next_plan, native_id="pending-task", observed_at=at + 2)
                    disable_at = at + disable_offset
                    self.assertTrue(store.record_schedule_installation(plan, t0))
                    self.assertTrue(store.record_custody_transfer(b.binding_id, 1, 2, "owner", "owner", b.session,
                        "fixture: writer retired", old_writer_evidence_at=at + 3, new_writer=successor.session,
                        changes_evidence="fixture: accounted changes", confirmation_evidence="fixture: owner receipt"))
                    store = BindingStore(Path(tmp))
                    self.assertEqual(store.schedule_assignment_inception(b.binding_id, 2), at + 3)
                    if not pending_first:
                        self.assertTrue(self._handover_rebind(store, b, t0, next_plan, t1))
                        store = BindingStore(Path(tmp))
                    self.assertEqual(store.record_schedule_installation(next_plan, t2), not pending_first)
                    store = BindingStore(Path(tmp))
                    receipt_args = dict(previous=t2, observed_at=disable_at, disabled=True,
                        evidence="fixture: original exact independently verified disable")
                    # No unverified anchor or unauthorized confirmation can enter history.
                    self.assertFalse(store.record_schedule_release(b.binding_id, 2, "owner", "stranger",
                        successor.session, **receipt_args))
                    self.assertFalse(store.record_schedule_release(b.binding_id, 2, "owner", "owner",
                        successor.session, **{**receipt_args, "previous": {**t2, "evidence": "unseen"}}))
                    self.assertEqual(store.schedule_evidence_history(b.binding_id, 2)["settlements"], [])
                    self.assertEqual(store.record_schedule_release(b.binding_id, 2, "owner", "owner",
                        successor.session, **receipt_args), not pending_first)
                    store = BindingStore(Path(tmp))
                    original = store.schedule_evidence_history(b.binding_id, 2)["settlements"]
                    self.assertEqual(original, [{"state": "released", **receipt_args, "governing_owner": "owner",
                        "confirmed_by": "owner", "writer": successor.session,
                        "relay_authority": b.relay_authority}])
                    if pending_first:
                        # A receipt is pending if its anchor is pre-inception, even when
                        # its own observed_at is after the provisional transfer boundary.
                        self.assertEqual(store.schedule_assignment_inception(b.binding_id, 2), at + 3)
                        self.assertEqual(store.schedule_frontier(b.binding_id, 2), (None, None))
                        self.assertFalse(store.schedule_accounted(b.binding_id, 2))
                        self.assertFalse(store.put_binding(successor))
                        self.assertEqual(OmpRelayAdapter(backend=backend, store=store).start(successor).status,
                                         DeliveryStatus.REFUSED)
                        self.assertTrue(self._handover_rebind(store, b, t0, next_plan, t1))
                    store = BindingStore(Path(tmp))
                    self.assertEqual(store.schedule_assignment_inception(b.binding_id, 2), at + 1)
                    # The original receipt alone settles B; no second disable is imported.
                    self.assertEqual(store.schedule_evidence_history(b.binding_id, 2)["settlements"], original)
                    self.assertTrue(store.schedule_accounted(b.binding_id, 1))
                    self.assertTrue(store.put_binding(successor))
                    store = BindingStore(Path(tmp))
                    self.assertEqual(OmpRelayAdapter(backend=backend, store=store).start(successor).status,
                                     DeliveryStatus.ACCEPTED)
                    self.assertEqual(store.schedule_installation(b.binding_id, 2), t1)
                    self.assertEqual(store.schedule_evidence_history(b.binding_id, 2)["settlements"], original)
                    self.assertEqual(backend.sent, [])

    def test_pending_exact_rebind_receipt_is_reused_without_writer_nomination(self):
        from otto.hosts.schedule import plan_schedule
        for pending_first in (True, False):
            for rebind_offset in (2.5, 3.5):
                with self.subTest(pending_first=pending_first, rebind_offset=rebind_offset), \
                        tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    successor, next_table, next_plan = self._handover_successor(b, table, 2, "next", transfer=True)
                    third, _, third_plan = self._handover_successor(successor, next_table, 3, "third")
                    t0 = self.readback(plan)
                    at = t0["observed_at"]
                    t1 = self.readback(next_plan, observed_at=at + 1)
                    t2 = self.readback(next_plan, native_id="pending-task", observed_at=at + 2)
                    rebound = self.readback(third_plan, native_id=t2["native_id"], observed_at=at + rebind_offset)
                    self.assertTrue(store.record_schedule_installation(plan, t0))
                    self.assertTrue(store.record_custody_transfer(b.binding_id, 1, 2, "owner", "owner", b.session,
                        "fixture: writer retired", old_writer_evidence_at=at + 3, new_writer=successor.session,
                        changes_evidence="fixture: accounted changes", confirmation_evidence="fixture: owner receipt"))
                    store = BindingStore(Path(tmp))
                    if not pending_first:
                        self.assertTrue(self._handover_rebind(store, b, t0, next_plan, t1))
                    self.assertEqual(store.record_schedule_installation(next_plan, t2), not pending_first)
                    # The generation-two writer is not yet established. Its exact
                    # scheduler receipt is evidence, not permission to skip custody.
                    self.assertFalse(self._handover_rebind(store, successor, t2, third_plan, rebound))
                    store = BindingStore(Path(tmp))
                    original = store.schedule_evidence_history(b.binding_id, 2)["settlements"]
                    self.assertEqual(len(original), 1)
                    self.assertEqual(original[0]["previous"], t2)
                    self.assertEqual(original[0]["successor_readback"], rebound)
                    self.assertEqual(original[0]["observed_at"], rebound["observed_at"])
                    self.assertIn(rebound, [e["observation"] for e in
                        store.schedule_evidence_history(b.binding_id, 3, third.session)["observations"]])
                    self.assertFalse(store.schedule_accounted(b.binding_id, 2))
                    self.assertFalse(store.put_binding(successor))
                    self.assertFalse(store.put_binding(third))
                    if pending_first:
                        self.assertEqual(store.schedule_assignment_inception(b.binding_id, 2), at + 3)
                        self.assertFalse(self._handover_rebind(store, b, t0, next_plan, t1))
                    store = BindingStore(Path(tmp))
                    self.assertEqual(store.schedule_assignment_inception(b.binding_id, 2), at + 1)
                    self.assertEqual(store.schedule_evidence_history(b.binding_id, 2)["settlements"], original)
                    self.assertFalse(store.schedule_accounted(b.binding_id, 2))
                    # Settle the distinct incoming task A, not the pending B.
                    self.assertTrue(self._handover_disable(store, successor, t1, at + 4))
                    store = BindingStore(Path(tmp))
                    self.assertEqual(store.schedule_evidence_history(b.binding_id, 2)["settlements"][0], original[0])
                    self.assertTrue(store.schedule_accounted(b.binding_id, 2))
                    # Positive scheduler accounting does not nominate or admit a writer.
                    self.assertFalse(store.put_binding(successor))
                    self.assertFalse(store.put_binding(third))
                    self.assertEqual(backend.sent, [])

    def test_exact_stale_anchor_never_accounts_on_replay(self):
        from otto.hosts.schedule import plan_schedule
        for rebind in (False, True):
            for receipt_first in (False, True):
                with self.subTest(rebind=rebind, receipt_first=receipt_first), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    successor, _, next_plan = self._handover_successor(b, table, 2, "next")
                    t1 = self.readback(plan)
                    at = t1["observed_at"]
                    t2 = {**t1, "observed_at": at + 1}
                    t3 = self.readback(next_plan, observed_at=at + 2)
                    self.assertTrue(store.record_schedule_installation(plan, t1))
                    def settle(controller):
                        return (self._handover_rebind(controller, b, t1, next_plan, t3) if rebind
                                else self._handover_disable(controller, b, t1, at + 2))
                    if receipt_first:
                        self.assertTrue(settle(store))
                    store.record_schedule_installation(plan, t2)
                    if not receipt_first:
                        self.assertFalse(settle(store))
                    store = BindingStore(Path(tmp))
                    self.assertFalse(store.schedule_accounted(b.binding_id, 1))
                    self.assertFalse(settle(store))
                    self.assertEqual(len(store.schedule_evidence_history(b.binding_id, 1)["settlements"]), 1)
                    self.assertTrue(confirm_retirement(store, b))
                    self.assertFalse(store.put_binding(successor))
                    self.assertTrue(self._handover_disable(store, b, t2, at + 3))
                    if rebind:
                        self.assertFalse(store.put_binding(successor))
                        self.assertTrue(self._handover_disable(store, successor, t3, at + 4))
                    store = BindingStore(Path(tmp))
                    self.assertTrue(store.schedule_accounted(b.binding_id, 1))
                    self.assertTrue(store.put_binding(successor))

    def test_carry_authority_is_derived_not_first_primary(self):
        from otto.hosts.schedule import plan_schedule
        for reverse in (False, True):
            for second_carry, later_first in ((False, False), (True, False), (True, True)):
                with self.subTest(reverse=reverse, second_carry=second_carry, later_first=later_first), \
                        tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    successor, _, next_plan = self._handover_successor(b, table, 2, "next")
                    a = self.readback(plan, native_id="task-a")
                    at = a["observed_at"]
                    other = self.readback(plan, native_id="task-b", observed_at=at + 2)
                    carried_a = self.readback(next_plan, native_id="task-a", observed_at=at + 1)
                    carried_b = self.readback(next_plan, native_id="task-b", observed_at=at + 4)
                    for observed in ([other, a] if reverse else [a, other]):
                        self.assertTrue(store.record_schedule_installation(plan, observed))
                        store = BindingStore(Path(tmp))
                    if second_carry:
                        if later_first:
                            self.assertFalse(self._handover_rebind(store, b, other, next_plan, carried_b))
                            store = BindingStore(Path(tmp))
                        self._handover_rebind(store, b, a, next_plan, carried_a)
                        if not later_first:
                            self.assertFalse(self._handover_rebind(store, b, other, next_plan, carried_b))
                        store = BindingStore(Path(tmp))
                        self.assertFalse(store.schedule_accounted(b.binding_id, 1))
                        self.assertTrue(confirm_retirement(store, b))
                        self.assertFalse(store.put_binding(successor))
                        self.assertFalse(self._handover_rebind(store, b, other, next_plan, carried_b))
                        self.assertTrue(self._handover_disable(store, b, other, at + 5))
                        self.assertFalse(store.put_binding(successor))
                        self.assertTrue(self._handover_disable(store, successor, carried_b, at + 6))
                        expected = carried_a
                        # The later B readback/disable is for a different native task.
                    else:
                        self.assertTrue(self._handover_disable(store, b, a, at + 3))
                        self.assertTrue(self._handover_rebind(store, b, other, next_plan, carried_b))
                        expected = carried_b
                        self.assertTrue(confirm_retirement(store, b))
                    store = BindingStore(Path(tmp))
                    self.assertTrue(store.schedule_accounted(b.binding_id, 1))
                    self.assertTrue(store.put_binding(successor))
                    self.assertEqual(store.schedule_installation(b.binding_id, 2), expected)
                    self.assertEqual(OmpRelayAdapter(backend=backend, store=store).start(successor).status,
                                     DeliveryStatus.ACCEPTED)

    def test_replay_delayed_rebind_establishes_earliest_exact_inception(self):
        from otto.hosts.schedule import plan_schedule
        for delayed in (False, True):
            with self.subTest(delayed=delayed), tempfile.TemporaryDirectory() as tmp:
                adapter, backend, store = make(tmp)
                b, table = self.fixture()
                self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                plan = plan_schedule(b, table)
                successor, _, next_plan = self._handover_successor(b, table, 2, "next", transfer=True)
                t0 = self.readback(plan)
                at = t0["observed_at"]
                t1 = self.readback(next_plan, observed_at=at + 1)
                self.assertTrue(store.record_schedule_installation(plan, t0))
                if not delayed:
                    self.assertTrue(self._handover_rebind(store, b, t0, next_plan, t1))
                self.assertTrue(store.record_custody_transfer(b.binding_id, 1, 2, "owner", "owner", b.session,
                    "fixture: writer retired", old_writer_evidence_at=at + 3, new_writer=successor.session,
                    changes_evidence="fixture: accounted changes", confirmation_evidence="fixture: owner receipt"))
                fresh = BindingStore(Path(tmp))
                if delayed:
                    self.assertTrue(self._handover_rebind(fresh, b, t0, next_plan, t1))
                self.assertEqual(fresh.schedule_assignment_inception(b.binding_id, 2), at + 1)
                self.assertTrue(fresh.put_binding(successor))
                self.assertEqual(OmpRelayAdapter(backend=backend, store=fresh).start(successor).status,
                                 DeliveryStatus.ACCEPTED)
                again = BindingStore(Path(tmp))
                extra = self.readback(next_plan, native_id="delayed-exact-task", observed_at=at + 2)
                self.assertFalse(again.record_schedule_installation(next_plan, {**extra, "observed_at": at + .5}))
                self.assertTrue(again.record_schedule_installation(next_plan, extra))
                self.assertEqual(again.schedule_task_conflicts(b.binding_id, 2)[extra["native_id"]]["observation"], extra)
                self.assertFalse(again.schedule_accounted(b.binding_id, 2))
                self.assertEqual(again.schedule_assignment_inception(b.binding_id, 2), at + 1)
                self.assertEqual(again.schedule_installation(b.binding_id, 2), t1)
                self.assertEqual(OmpRelayAdapter(backend=backend, store=again).start(b).status, DeliveryStatus.REFUSED)

    def test_replay_later_durable_release_resolves_earlier_settlement_tie_in_either_order(self):
        from otto.hosts.schedule import plan_schedule
        for later_first in (False, True):
            with self.subTest(later_first=later_first), tempfile.TemporaryDirectory() as tmp:
                adapter, backend, store = make(tmp)
                b, table = self.fixture()
                self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                plan = plan_schedule(b, table)
                successor, _, next_plan = self._handover_successor(b, table, 2, "next")
                t1 = self.readback(plan)
                at = t1["observed_at"]
                t2 = self.readback(next_plan, observed_at=at + 1)
                self.assertTrue(store.record_schedule_installation(plan, t1))
                self.assertTrue(self._handover_disable(store, b, t1, at + 1))
                if later_first:
                    self._handover_disable(store, b, t1, at + 2)
                fresh = BindingStore(Path(tmp))
                self.assertFalse(self._handover_rebind(fresh, b, t1, next_plan, t2))
                if not later_first:
                    self.assertFalse(fresh.schedule_accounted(b.binding_id, 1))
                    self.assertTrue(self._handover_disable(fresh, b, t1, at + 2))
                again = BindingStore(Path(tmp))
                self.assertTrue(again.schedule_accounted(b.binding_id, 1))
                self.assertTrue(confirm_retirement(again, b))
                self.assertFalse(again.put_binding(successor))  # successor task is an independent obligation
                snapshot = again.schedule_evidence_history(b.binding_id, 1)
                self._handover_disable(again, b, t1, at + 2)
                self.assertEqual(again.schedule_evidence_history(b.binding_id, 1), snapshot)
                self.assertTrue(again.schedule_accounted(b.binding_id, 1))
                self.assertTrue(self._handover_disable(again, successor, t2, at + 3))
                final = BindingStore(Path(tmp))
                self.assertTrue(final.put_binding(successor))
                self.assertEqual(OmpRelayAdapter(backend=backend, store=final).start(successor).status,
                                 DeliveryStatus.ACCEPTED)

    def test_replay_competing_successor_assignments_are_independent_in_both_orders(self):
        from otto.hosts.schedule import plan_schedule
        for reverse in (False, True):
            with self.subTest(reverse=reverse), tempfile.TemporaryDirectory() as tmp:
                adapter, backend, store = make(tmp)
                b, table = self.fixture()
                self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                plan = plan_schedule(b, table)
                a, _, a_plan = self._handover_successor(b, table, 2, "choice-a", transfer=True)
                c, _, c_plan = self._handover_successor(b, table, 2, "choice-c", transfer=True)
                t1 = self.readback(plan)
                at = t1["observed_at"]
                a_read = self.readback(a_plan, observed_at=at + 1)
                c_read = self.readback(c_plan, observed_at=at + 1)
                self.assertTrue(store.record_schedule_installation(plan, t1))
                receipts = [(a_plan, a_read), (c_plan, c_read)]
                if reverse:
                    receipts.reverse()
                self.assertTrue(self._handover_rebind(store, b, t1, *receipts[0]))
                self.assertFalse(self._handover_rebind(store, b, t1, *receipts[1]))
                fresh = BindingStore(Path(tmp))
                self.assertFalse(fresh.schedule_accounted(b.binding_id, 1))
                self.assertTrue(self._handover_disable(fresh, b, t1, at + 2))
                self.assertTrue(self._handover_retire(fresh, b, a, True))
                self.assertTrue(self._handover_disable(fresh, a, a_read, at + 3))
                again, _ = self._handover_blocked(tmp, backend, b, a)
                self.assertFalse(again.put_binding(c))
                # Settling the nominated writer's task does not settle the
                # independently verified assignment to the competing writer.
                self.assertTrue(self._handover_disable(again, c, c_read, at + 4))
                final = BindingStore(Path(tmp))
                self.assertFalse(final.put_binding(c))
                self.assertTrue(final.put_binding(a))
                self.assertEqual(OmpRelayAdapter(backend=backend, store=final).start(a).status,
                                 DeliveryStatus.ACCEPTED)
                self.assertEqual(final.get_binding(b.binding_id).session, a.session)
                self.assertEqual(backend.sent, [])

    def test_replay_ordered_competing_rebinds_require_exact_later_nominee(self):
        from otto.hosts.schedule import plan_schedule
        for reverse in (False, True):
            with self.subTest(reverse=reverse), tempfile.TemporaryDirectory() as tmp:
                adapter, backend, store = make(tmp)
                b, table = self.fixture()
                self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                plan = plan_schedule(b, table)
                a, _, a_plan = self._handover_successor(b, table, 2, "earlier-choice", transfer=True)
                c, _, c_plan = self._handover_successor(b, table, 2, "later-choice", transfer=True)
                initial = self.readback(plan)
                at = initial["observed_at"]
                early = self.readback(a_plan, observed_at=at + 1)
                late = self.readback(c_plan, observed_at=at + 2)
                self.assertTrue(store.record_schedule_installation(plan, initial))
                facts = [(a_plan, early), (c_plan, late)]
                if reverse:
                    facts.reverse()
                for successor_plan, observation in facts:
                    self._handover_rebind(store, b, initial, successor_plan, observation)
                    store = BindingStore(Path(tmp))
                self.assertTrue(store.schedule_accounted(b.binding_id, 1))
                self.assertFalse(self._handover_retire(store, b, a, True))
                self.assertTrue(self._handover_retire(store, b, c, True))
                self.assertFalse(store.put_binding(c))
                before = store.schedule_evidence_history(b.binding_id, 1)
                for successor_plan, observation in reversed(facts):
                    self._handover_rebind(store, b, initial, successor_plan, observation)
                self.assertEqual(store.schedule_evidence_history(b.binding_id, 1), before)
                self.assertFalse(store.put_binding(c))
                self.assertTrue(self._handover_disable(store, a, early, at + 3))
                self.assertFalse(store.put_binding(c))  # later disable of a does not prove c still installed
                refreshed = {**late, "observed_at": at + 4}
                self.assertTrue(store.record_schedule_installation(c_plan, refreshed))
                final = BindingStore(Path(tmp))
                self.assertFalse(final.put_binding(a))
                self.assertTrue(final.put_binding(c))
                self.assertEqual(OmpRelayAdapter(backend=backend, store=final).start(c).status,
                                 DeliveryStatus.ACCEPTED)
                self.assertEqual(final.schedule_installation(b.binding_id, 2), refreshed)
                self.assertEqual(final.get_binding(b.binding_id).session, c.session)
                self.assertEqual(backend.sent, [])

    def test_replay_established_alternative_id_custody_survives_historical_evidence(self):
        from otto.hosts.schedule import plan_schedule
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            self.assertTrue(confirm_absence(store, b))
            self.assertTrue(confirm_retirement(store, b))
            replacement = Binding("replacement", b.adapter_id, run=b.run, actor=b.actor,
                session="replacement-writer", governing_owner=b.governing_owner,
                native_url="https://chatgpt.com/")
            self.assertEqual(adapter.start(replacement).status, DeliveryStatus.ACCEPTED)
            self.assertTrue(confirm_absence(store, replacement))
            historical = self.readback(plan_schedule(b, table))
            self.assertTrue(store.record_schedule_installation(plan_schedule(b, table), historical))
            fresh = BindingStore(Path(tmp))
            resumed = OmpRelayAdapter(backend=backend, store=fresh)
            self.assertEqual(resumed.start(replacement).status, DeliveryStatus.ACCEPTED)
            original_send = backend.send_text
            def first_send(tid, text):
                original_send(tid, text)
                backend.targets[tid]["url"] = "https://chatgpt.com/c/replacement-established"
            backend.send_text = first_send
            self.assertEqual(resumed.deliver(replacement, "m", "d", "fixture").status, DeliveryStatus.WOKEN)
            self.assertEqual(fresh.get_binding(replacement.binding_id).native_url,
                             "https://chatgpt.com/c/replacement-established")
            again = BindingStore(Path(tmp))
            next_adapter = OmpRelayAdapter(backend=backend, store=again)
            self.assertEqual(next_adapter.start(replacement).status, DeliveryStatus.ACCEPTED)
            self.assertEqual(next_adapter.stop(replacement).status, DeliveryStatus.UNKNOWN)
            self.assertIn(replacement.native_id, backend.close_calls)
            self.assertTrue(again.get_binding(replacement.binding_id).watermark["tab_closed"])
            self.assertTrue(confirm_retirement(again, replacement))
            alias = Binding("another", b.adapter_id, run=b.run, actor=b.actor, session="third",
                            governing_owner=b.governing_owner, native_url="https://chatgpt.com/")
            self.assertFalse(again.put_binding(alias))
            self.assertNotEqual(next_adapter.start(alias).status, DeliveryStatus.ACCEPTED)
            self.assertEqual(again.get_binding(b.binding_id).custody, "retired")

    def test_legacy_retirement_does_not_bypass_schedule_accounting(self):
        from otto.hosts.schedule import plan_schedule
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            plan = plan_schedule(b, table)
            old = self.readback(plan)
            # Reproduce the old unsafe ordering through the public controller
            # boundary: writer retirement precedes task discovery.
            self.assertTrue(confirm_retirement(store, b))
            self.assertTrue(store.record_schedule_installation(plan, old))
            replacement = Binding(b.binding_id, b.adapter_id, run=b.run, actor=b.actor,
                                  session="next", generation=2, governing_owner="owner",
                                  native_url="https://chatgpt.com/")
            alias = Binding("other", b.adapter_id, run=b.run, actor=b.actor, session="next",
                            governing_owner="owner", native_url="https://chatgpt.com/")
            self.assertFalse(store.put_binding(replacement))
            self.assertFalse(store.put_binding(alias))
            self.assertNotEqual(adapter.start(alias).status, DeliveryStatus.ACCEPTED)
            table["slots"][0].update(generation=2, session="next")
            next_plan = plan_schedule(replacement, table)
            rebound = self.readback(next_plan, observed_at=old["observed_at"] + 1)
            self.assertTrue(store.record_schedule_rebind(b.binding_id, 1, "owner", "owner", b.session,
                previous=old, successor_plan=next_plan, observed=rebound, evidence="fixture: scheduler rebound"))
            self.assertFalse(store.put_binding(alias))  # exact nominated successor only
            self.assertTrue(store.put_binding(replacement))
            self.assertEqual(adapter.start(replacement).status, DeliveryStatus.ACCEPTED)
            self.assertEqual(store.schedule_installation(b.binding_id, 2), rebound)
            self.assertTrue(store.record_schedule_installation(next_plan, self.readback(
                next_plan, observed_at=rebound["observed_at"] + 1)))
            self.assertEqual(backend.create_calls, 2)

    def _replay_matrix_snapshot(self, store, binding_id, generation, initial=None):
        """Authority-bearing state only: audit projections may differ by arrival."""
        def read(d):
            rows = BindingStore._generation_assignments_in(d, binding_id, generation)
            result = []
            for key in sorted(rows):
                row = BindingStore._schedule_assignment_in(d, key)
                tasks = sorted(BindingStore._assignment_task_ids_in(d, key))
                task_states = []
                for native in tasks:
                    replay = BindingStore._task_replay_in(d, key, native)
                    receipt = replay["receipt"]
                    if receipt and receipt["state"] == "rebound" and not BindingStore._carry_qualified_in(
                            d, key, native, receipt):
                        receipt = None
                    # The controller namespace differs between independent
                    # fixtures, but the exact native evidence is fixed.
                    effect = None if receipt is None else (
                        receipt["state"], receipt["previous"], receipt["observed_at"],
                        receipt.get("successor"), receipt.get("successor_readback"))
                    task_states.append((native, effect, replay["ambiguous"],
                        sorted(replay["anchors"], key=lambda o: json.dumps(o, sort_keys=True))))
                carry = BindingStore._schedule_disposition_in(d, key)
                inception = row["created_at"]
                if initial is not None:
                    # Each fixture registers its initial writer at a different
                    # wall-clock time. Check that exact original boundary, then
                    # compare the scheduler facts across the independent stores.
                    self.assertEqual(inception, initial)
                    inception = "unchanged-initial-boundary"
                result.append((key, inception, task_states,
                    carry.get("successor_readback") if carry and carry["state"] == "rebound" else None,
                    BindingStore._schedule_accounted_in(d, key=key)))
            return result
        return (store.transact(read, save=False), store.schedule_accounted(binding_id, generation),
                store.schedule_coverage(binding_id, generation), store.schedule_accounting_issue(binding_id, generation))

    def _replay_matrix_import(self, tmp, store, actions):
        for action in actions:
            action(store)
            store = BindingStore(Path(tmp))
        return store

    def _replay_matrix_transfer(self, store, old, successor, at):
        return store.record_custody_transfer(old.binding_id, old.generation, successor.generation,
            old.governing_owner, old.governing_owner, old.session, "fixture: writer retired",
            old_writer_evidence_at=at, new_writer=successor.session,
            changes_evidence="fixture: accounted changes", confirmation_evidence="fixture: owner")

    def _replay_matrix_public(self, tmp, backend, store, binding, table, observed, expected):
        """The real CLI and read-only adapter must agree, without native effects."""
        import io
        from contextlib import redirect_stdout
        from otto.cli import main
        adapter = OmpRelayAdapter(backend=backend, store=store)
        slot_file, readback_file = Path(tmp) / "matrix-slots.json", Path(tmp) / "matrix-readback.json"
        slot_file.write_text(json.dumps(table))
        readback_file.write_text(json.dumps(observed))
        common = ["host", "schedule", "--binding-id", binding.binding_id, "--session", binding.session,
                  "--generation", str(binding.generation), "--state-dir", tmp, "--slot-table", str(slot_file),
                  "--readback", str(readback_file), "--json"]
        before = store.path.read_bytes()
        effects = (backend.create_calls, list(backend.sent), list(backend.close_calls))
        result = adapter.schedule(binding, table, installed=observed)
        self.assertEqual(result["installation"]["status"], expected, result)
        out = io.StringIO()
        with patch("otto.hosts.get_adapter", return_value=adapter), redirect_stdout(out):
            self.assertEqual(main(common), {"match": 0, "drift": 1, "unknown": 3}[expected], out.getvalue())
        self.assertEqual(json.loads(out.getvalue()), result)
        self.assertEqual(store.path.read_bytes(), before)
        self.assertEqual((backend.create_calls, backend.sent, backend.close_calls), effects)
        return result["installation"]

    def test_replay_matrix_m01_m02_m09_later_rebind_nomination_and_absence(self):
        from itertools import permutations
        from otto.hosts.schedule import plan_schedule
        at = time.time() + 60
        for include_absence in (False, True):
            expected = None
            events = "NRB" + ("V" if include_absence else "")
            for order in permutations(events):
                # Before either exact assignment basis, B/V cannot be authenticated.
                if order[0] not in "NR":
                    continue
                with self.subTest(order=order), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    successor, _, next_plan = self._handover_successor(b, table, 2, "next", transfer=True)
                    a = self.readback(plan, observed_at=at)
                    rebound = self.readback(next_plan, observed_at=at + 4)
                    extra = self.readback(next_plan, native_id="extra", observed_at=at + 3.5)
                    too_early = {**extra, "native_id": "pre-all-bases", "observed_at": at + 2}
                    self.assertTrue(store.record_schedule_installation(plan, a))
                    actions = {"N": lambda st: self._replay_matrix_transfer(st, b, successor, at + 3),
                        "R": lambda st: self._handover_rebind(st, b, a, next_plan, rebound),
                        "B": lambda st: st.record_schedule_installation(next_plan, extra),
                        "V": lambda st: confirm_absence(st, successor, at=at + 3.25)}
                    store = self._replay_matrix_import(tmp, store, [actions[e] for e in order])
                    self.assertFalse(store.record_schedule_installation(next_plan, too_early))
                    store = BindingStore(Path(tmp))
                    self.assertEqual(store.schedule_assignment_inception(b.binding_id, 2),
                                     at + (3.25 if include_absence else 3.5))
                    snapshot = self._replay_matrix_snapshot(store, b.binding_id, 2)
                    tasks = snapshot[0][0][2]
                    self.assertEqual({t[0] for t in tasks}, {extra["native_id"], rebound["native_id"]})
                    self.assertFalse(store.schedule_accounted(b.binding_id, 2))
                    self.assertFalse(store.put_binding(successor))
                    self.assertEqual(OmpRelayAdapter(backend=backend, store=store).start(successor).status,
                                     DeliveryStatus.REFUSED)
                    self.assertEqual(backend.create_calls, 1)
                    if include_absence:
                        self.assertEqual(len(store.schedule_evidence_history(b.binding_id, 2)["absences"]), 1)
                    if expected is None:
                        expected = snapshot
                    else:
                        self.assertEqual(snapshot, expected)
                    store = self._replay_matrix_import(tmp, store, [actions[e] for e in order])
                    self.assertEqual(self._replay_matrix_snapshot(store, b.binding_id, 2), snapshot)
                    self.assertFalse(store.put_binding(successor))
                    self.assertTrue(self._handover_disable(store, successor, extra, at + 5))
                    store = BindingStore(Path(tmp))
                    self.assertTrue(store.put_binding(successor))
                    self.assertEqual(OmpRelayAdapter(backend=backend, store=store).start(successor).status,
                                     DeliveryStatus.ACCEPTED)
                    self.assertEqual(store.schedule_installation(b.binding_id, 2), rebound)
                    self.assertEqual(backend.create_calls, 1)
                    self.assertEqual(backend.sent, [])

    def test_replay_matrix_m06_m08_m10_original_pending_absence_and_disable(self):
        from otto.hosts.schedule import plan_schedule
        at = time.time() + 60
        expected = None
        for pending_first in (True, False):
            with self.subTest(pending_first=pending_first), tempfile.TemporaryDirectory() as tmp:
                adapter, backend, store = make(tmp)
                b, table = self.fixture()
                self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                plan = plan_schedule(b, table)
                successor, next_table, next_plan = self._handover_successor(b, table, 2, "next", transfer=True)
                a = self.readback(plan, observed_at=at)
                rebound = self.readback(next_plan, observed_at=at + 1)
                extra = self.readback(next_plan, native_id="extra", observed_at=at + 2.1)
                self.assertTrue(store.record_schedule_installation(plan, a))
                self.assertTrue(self._replay_matrix_transfer(store, b, successor, at + 3))
                actions = [lambda st: confirm_absence(st, successor, at=at + 2),
                    lambda st: st.record_schedule_installation(next_plan, extra),
                    lambda st: self._handover_disable(st, successor, extra, at + 2.4)]
                rebind = lambda st: self._handover_rebind(st, b, a, next_plan, rebound)
                if pending_first:
                    store = self._replay_matrix_import(tmp, store, actions)
                    history = store.schedule_evidence_history(b.binding_id, 2)
                    self.assertEqual(len(history["absences"]), 1)
                    self.assertEqual(len(history["settlements"]), 1)
                    self.assertEqual(store.schedule_coverage(b.binding_id, 2), "unknown")
                    self.assertFalse(store.schedule_accounted(b.binding_id, 2))
                    self.assertFalse(store.put_binding(successor))
                    store = self._replay_matrix_import(tmp, store, [rebind])
                    self.assertEqual(store.schedule_evidence_history(b.binding_id, 2)["absences"], history["absences"])
                    self.assertEqual(store.schedule_evidence_history(b.binding_id, 2)["settlements"], history["settlements"])
                else:
                    store = self._replay_matrix_import(tmp, store, [rebind, *actions])
                self.assertEqual(store.schedule_assignment_inception(b.binding_id, 2), at + 1)
                self.assertFalse(store.schedule_accounted(b.binding_id, 2))  # absence cannot settle A
                snapshot = self._replay_matrix_snapshot(store, b.binding_id, 2)
                if expected is None:
                    expected = snapshot
                else:
                    self.assertEqual(snapshot, expected)
                history = store.schedule_evidence_history(b.binding_id, 2)
                store = self._replay_matrix_import(tmp, store, [rebind, *actions])
                self.assertEqual(self._replay_matrix_snapshot(store, b.binding_id, 2), snapshot)
                self.assertEqual(store.schedule_evidence_history(b.binding_id, 2)["absences"], history["absences"])
                self.assertEqual(store.schedule_evidence_history(b.binding_id, 2)["settlements"], history["settlements"])
                self.assertTrue(store.put_binding(successor))
                store = BindingStore(Path(tmp))
                self.assertEqual(OmpRelayAdapter(backend=backend, store=store).start(successor).status,
                                 DeliveryStatus.ACCEPTED)
                self._replay_matrix_public(tmp, backend, store, successor, next_table,
                    {**rebound, "observed_at": at + 1.5}, "unknown")
                self._replay_matrix_public(tmp, backend, store, successor, next_table,
                    {**rebound, "observed_at": at + 2.5}, "match")

    def test_replay_matrix_m03_m05_earliest_of_multiple_witnesses(self):
        from otto.hosts.schedule import plan_schedule
        at = time.time() + 60
        expected = None
        for reverse in (True, False):
            for observations_first in (True, False):
                with self.subTest(reverse=reverse, observations_first=observations_first), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    second, _, next_plan = self._handover_successor(b, table, 2, "next", transfer=True)
                    a = self.readback(plan, observed_at=at)
                    t1, t4 = (self.readback(next_plan, observed_at=at + n) for n in (1, 4))
                    extra = self.readback(next_plan, native_id="extra", observed_at=at + 2)
                    early = {**extra, "native_id": "pre-all-bases", "observed_at": at + .5}
                    self.assertTrue(store.record_schedule_installation(plan, a))
                    self.assertTrue(self._replay_matrix_transfer(store, b, second, at + 3))
                    witnesses = [lambda st: self._handover_rebind(st, b, a, next_plan, t1),
                                 lambda st: self._handover_rebind(st, b, a, next_plan, t4)]
                    if reverse:
                        witnesses.reverse()
                    observations = [lambda st: st.record_schedule_installation(next_plan, extra),
                                    lambda st: st.record_schedule_installation(next_plan, early)]
                    actions = observations + witnesses if observations_first else witnesses + observations
                    store = self._replay_matrix_import(tmp, store, actions)
                    self.assertEqual(store.schedule_assignment_inception(b.binding_id, 2), at + 1)
                    self.assertFalse(store.record_schedule_installation(next_plan, early))
                    snapshot = self._replay_matrix_snapshot(store, b.binding_id, 2)
                    self.assertEqual({t[0] for t in snapshot[0][0][2]}, {extra["native_id"], t4["native_id"]})
                    self.assertFalse(store.put_binding(second))
                    if expected is None:
                        expected = snapshot
                    else:
                        self.assertEqual(snapshot, expected)
                    store = self._replay_matrix_import(tmp, store, actions)
                    self.assertEqual(self._replay_matrix_snapshot(store, b.binding_id, 2), snapshot)
                    self.assertTrue(self._handover_disable(store, second, extra, at + 5))
                    store = BindingStore(Path(tmp))
                    self.assertTrue(store.put_binding(second))
                    self.assertEqual(store.schedule_installation(b.binding_id, 2), t4)
                    self.assertEqual(backend.create_calls, 1)

    def test_replay_matrix_m03_m04_m05_m20_m21_lifecycle_and_earlier_witness(self):
        from otto.hosts.schedule import plan_schedule
        at = time.time() + 60
        for phase in ("provisional", "prepared", "active", "archived"):
            expected = None
            for pending_first in (True, False):
                with self.subTest(phase=phase, pending_first=pending_first), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    successor, next_table, next_plan = self._handover_successor(b, table, 2, "next")
                    a = self.readback(plan, observed_at=at)
                    t1, t4 = (self.readback(next_plan, observed_at=at + n) for n in (1, 4))
                    extra = self.readback(next_plan, native_id="extra", observed_at=at + 2)
                    early = {**extra, "native_id": "pre-all-bases", "observed_at": at + .5}
                    self.assertTrue(store.record_schedule_installation(plan, a))
                    self.assertTrue(self._handover_rebind(store, b, a, next_plan, t4))
                    self.assertTrue(confirm_retirement(store, b))
                    store = BindingStore(Path(tmp))
                    if phase != "provisional":
                        self.assertTrue(store.put_binding(successor))
                    if phase in ("active", "archived"):
                        self.assertEqual(OmpRelayAdapter(backend=backend, store=store).start(successor).status,
                                         DeliveryStatus.ACCEPTED)
                    current = successor
                    if phase == "archived":
                        self.assertTrue(self._handover_disable(store, successor, t4, at + 5))
                        self.assertTrue(confirm_retirement(store, successor))
                        current, _, _ = self._handover_successor(successor, next_table, 3, "third")
                        self.assertTrue(store.put_binding(current))
                        self.assertEqual(OmpRelayAdapter(backend=backend, store=store).start(current).status,
                                         DeliveryStatus.ACCEPTED)
                    observations = [lambda st: st.record_schedule_installation(next_plan, extra),
                                    lambda st: st.record_schedule_installation(next_plan, early)]
                    witness = lambda st: self._handover_rebind(st, b, a, next_plan, t1)
                    actions = observations + [witness] if pending_first else [witness, *observations]
                    store = self._replay_matrix_import(tmp, store, actions)
                    self.assertFalse(store.record_schedule_installation(next_plan, early))
                    store = BindingStore(Path(tmp))
                    self.assertEqual(store.schedule_assignment_inception(b.binding_id, 2), at + 1)
                    snapshot = self._replay_matrix_snapshot(store, b.binding_id, 2)
                    self.assertEqual({t[0] for t in snapshot[0][0][2]}, {extra["native_id"], t4["native_id"]})
                    self.assertFalse(store.schedule_accounted(b.binding_id, 2))
                    if expected is None:
                        expected = snapshot
                    else:
                        self.assertEqual(snapshot, expected)
                    store = self._replay_matrix_import(tmp, store, actions + [lambda st: self._handover_rebind(st, b, a, next_plan, t4)])
                    self.assertEqual(self._replay_matrix_snapshot(store, b.binding_id, 2), snapshot)
                    adapter = OmpRelayAdapter(backend=backend, store=store)
                    count = backend.create_calls
                    if phase in ("provisional", "prepared"):
                        if phase == "provisional":
                            self.assertFalse(store.put_binding(successor))
                        else:
                            self.assertFalse(store.first_custody_ready(store.get_binding(b.binding_id)))
                        self.assertEqual(adapter.start(successor).status, DeliveryStatus.REFUSED)
                    else:
                        self.assertEqual(adapter.start(current).status, DeliveryStatus.ACCEPTED)
                    self.assertEqual(backend.create_calls, count)
                    if phase == "archived":
                        # Established generation three can operate, but its
                        # next handover must account for the newly qualified
                        # archived generation-two obligation.
                        self.assertTrue(confirm_absence(store, current, at=at + 5.5))
                        self.assertTrue(confirm_retirement(store, current))
                        fourth, _, _ = self._handover_successor(current, next_table, 4, "fourth")
                        self.assertFalse(store.put_binding(fourth))
                    self.assertTrue(self._handover_disable(store, successor, extra, at + 6))
                    store = BindingStore(Path(tmp))
                    if phase == "archived":
                        self.assertTrue(store.put_binding(fourth))
                    if phase == "provisional":
                        self.assertTrue(store.put_binding(successor))
                    if phase != "archived":
                        self.assertEqual(OmpRelayAdapter(backend=backend, store=store).start(successor).status,
                                         DeliveryStatus.ACCEPTED)
                    self.assertEqual(store.schedule_assignment_inception(b.binding_id, 2), at + 1)
                    self.assertEqual(backend.sent, [])

    def test_replay_matrix_m11_m12_m13_m22_temporal_public_diagnosis(self):
        from otto.hosts.schedule import plan_schedule
        at = time.time() + 60
        for rebind in (False, True):
            for drift in (False, True):
                expected = None
                for reverse in (False, True):
                    with self.subTest(rebind=rebind, drift=drift, reverse=reverse), tempfile.TemporaryDirectory() as tmp:
                        adapter, backend, store = make(tmp)
                        b, table = self.fixture()
                        self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                        initial = store.schedule_assignment_inception(b.binding_id, 1)
                        plan = plan_schedule(b, table)
                        successor, _, next_plan = self._handover_successor(b, table, 2, "next")
                        t1 = self.readback(plan, observed_at=at)
                        t4 = self.readback(plan, observed_at=at + 4,
                            **({"native_expression": "17 * * * *"} if drift else {}))
                        rebound = self.readback(next_plan, observed_at=at + 3)
                        self.assertTrue(store.record_schedule_installation(plan, t1))
                        actions = [lambda st: (self._handover_rebind(st, b, t1, next_plan, rebound) if rebind else
                                               self._handover_disable(st, b, t1, at + 3)),
                                   lambda st: st.record_schedule_installation(plan, t4)]
                        store = self._replay_matrix_import(tmp, store, actions[::-1] if reverse else actions)
                        self.assertFalse(store.schedule_accounted(b.binding_id, 1))
                        observed = self.readback(plan, observed_at=at + 5)
                        snapshot = self._replay_matrix_snapshot(store, b.binding_id, 1, initial)
                        diagnosis = self._replay_matrix_public(tmp, backend, store, b, table, observed, "unknown")
                        if expected is None:
                            expected = snapshot, diagnosis
                        else:
                            self.assertEqual((snapshot, diagnosis), expected)
                        store = self._replay_matrix_import(tmp, store, actions)
                        self.assertEqual(self._replay_matrix_snapshot(store, b.binding_id, 1, initial), snapshot)
                        self.assertEqual(self._replay_matrix_public(tmp, backend, store, b, table, observed, "unknown"), diagnosis)
                        self.assertTrue(self._handover_disable(store, b, t4, at + 6))
                        store = BindingStore(Path(tmp))
                        self.assertTrue(store.schedule_accounted(b.binding_id, 1))
                        settled = self._replay_matrix_snapshot(store, b.binding_id, 1, initial)
                        store = self._replay_matrix_import(tmp, store, actions + [lambda st: self._handover_disable(st, b, t4, at + 6)])
                        self.assertEqual(self._replay_matrix_snapshot(store, b.binding_id, 1, initial), settled)
                        self.assertTrue(confirm_retirement(store, b))
                        if rebind:
                            self.assertFalse(store.put_binding(successor))
                            self.assertTrue(self._handover_disable(store, successor, rebound, at + 7))
                        self.assertTrue(BindingStore(Path(tmp)).put_binding(successor))
                        self.assertEqual(backend.create_calls, 1)

    def test_replay_matrix_m14_m16_task_specific_public_eligibility(self):
        from otto.hosts.schedule import plan_schedule
        at = time.time() + 60
        for carry in (False, True):
            expected = None
            for reverse in (False, True):
                with self.subTest(carry=carry, reverse=reverse), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    initial = store.schedule_assignment_inception(b.binding_id, 1)
                    plan = plan_schedule(b, table)
                    successor, _, next_plan = self._handover_successor(b, table, 2, "next")
                    a = self.readback(plan, native_id="task-a", observed_at=at)
                    other = self.readback(plan, native_id="task-b", observed_at=at + 1)
                    rebound = self.readback(next_plan, native_id="task-a", observed_at=at + 3)
                    actions = [lambda st: st.record_schedule_installation(plan, a),
                               lambda st: st.record_schedule_installation(plan, other)]
                    store = self._replay_matrix_import(tmp, store, actions[::-1] if reverse else actions)
                    self.assertTrue(self._handover_disable(store, b, other, at + 2))
                    if carry:
                        self.assertTrue(self._handover_rebind(store, b, a, next_plan, rebound))
                    store = BindingStore(Path(tmp))
                    self.assertIsNone(store.schedule_accounting_issue(b.binding_id, 1))
                    self.assertEqual(store.schedule_accounted(b.binding_id, 1), carry)
                    projected = store.schedule_frontier(b.binding_id, 1)
                    observed = {**a, "observed_at": at + 4}
                    diagnosis = self._replay_matrix_public(tmp, backend, store, b, table, observed, "unknown" if carry else "match")
                    self.assertEqual(store.schedule_frontier(b.binding_id, 1), projected)
                    if not carry:
                        self._replay_matrix_public(tmp, backend, store, b, table,
                            {**observed, "native_expression": "17 * * * *"}, "drift")
                    snapshot = self._replay_matrix_snapshot(store, b.binding_id, 1, initial)
                    if expected is None:
                        expected = snapshot, diagnosis
                    else:
                        self.assertEqual((snapshot, diagnosis), expected)
                    store = self._replay_matrix_import(tmp, store, actions + [lambda st: self._handover_disable(st, b, other, at + 2)])
                    if carry:
                        store = self._replay_matrix_import(tmp, store, [lambda st: self._handover_rebind(st, b, a, next_plan, rebound)])
                    self.assertEqual(self._replay_matrix_snapshot(store, b.binding_id, 1, initial), snapshot)
                    self.assertTrue(confirm_retirement(store, b))
                    self.assertEqual(store.put_binding(successor), carry)
                    if not carry:
                        self.assertTrue(self._handover_disable(store, b, a, at + 5))
                        self.assertTrue(store.put_binding(successor))
                    self.assertEqual(backend.create_calls, 1)

    def test_replay_matrix_m15_foreign_reservation_public_eligibility(self):
        from otto.hosts.schedule import plan_schedule
        at = time.time() + 60
        expected = None
        for reverse in (False, True):
            with self.subTest(reverse=reverse), tempfile.TemporaryDirectory() as tmp:
                adapter, backend, store = make(tmp)
                b, table = self.fixture()
                self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                initial = store.schedule_assignment_inception(b.binding_id, 1)
                foreign, foreign_table, foreign_plan = self._handover_foreign(adapter, b, table, "foreign")
                plan = plan_schedule(b, table)
                remote = self.readback(foreign_plan, observed_at=at)
                local = self.readback(plan, observed_at=at + 1)
                actions = [lambda st: st.record_schedule_installation(foreign_plan, remote),
                           lambda st: st.record_schedule_installation(plan, local)]
                store = self._replay_matrix_import(tmp, store, actions[::-1] if reverse else actions)
                fresh = {**local, "observed_at": at + 3}
                self._replay_matrix_public(tmp, backend, store, b, table, fresh, "unknown")
                release = lambda st: self._handover_disable(st, foreign, remote, at + 2)
                self.assertTrue(release(store))
                store = BindingStore(Path(tmp))
                snapshot = self._replay_matrix_snapshot(store, b.binding_id, 1, initial)
                projected = store.schedule_frontier(b.binding_id, 1)
                diagnosis = self._replay_matrix_public(tmp, backend, store, b, table, fresh, "match")
                if expected is None:
                    expected = snapshot, diagnosis
                else:
                    self.assertEqual((snapshot, diagnosis), expected)
                store = self._replay_matrix_import(tmp, store, actions + [release])
                self.assertEqual(self._replay_matrix_snapshot(store, b.binding_id, 1, initial), snapshot)
                self.assertEqual(store.schedule_frontier(b.binding_id, 1), projected)
                self.assertFalse(store.schedule_accounted(b.binding_id, 1))
                self.assertTrue(store.schedule_accounted(foreign.binding_id, 1))
                self.assertEqual(self._replay_matrix_public(tmp, backend, store, b, table, fresh, "match"), diagnosis)
                self.assertEqual(backend.create_calls, 2)

    def test_replay_matrix_m13_later_settlement_resolves_earlier_contradiction(self):
        from otto.hosts.schedule import plan_schedule
        at = time.time() + 60
        expected = None
        for later_first in (True, False):
            for reverse in (True, False):
                with self.subTest(later_first=later_first, reverse=reverse), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    initial = store.schedule_assignment_inception(b.binding_id, 1)
                    plan = plan_schedule(b, table)
                    successor, _, next_plan = self._handover_successor(b, table, 2, "next")
                    a = self.readback(plan, observed_at=at)
                    rebound = self.readback(next_plan, observed_at=at + 2)
                    self.assertTrue(store.record_schedule_installation(plan, a))
                    earlier = [lambda st: self._handover_disable(st, b, a, at + 2),
                               lambda st: self._handover_rebind(st, b, a, next_plan, rebound)]
                    if reverse:
                        earlier.reverse()
                    later = lambda st: self._handover_disable(st, b, a, at + 4)
                    store = self._replay_matrix_import(tmp, store, [later, *earlier] if later_first else earlier)
                    if not later_first:
                        self.assertFalse(store.schedule_accounted(b.binding_id, 1))
                        self.assertTrue(later(store))
                        store = BindingStore(Path(tmp))
                    self.assertTrue(store.schedule_accounted(b.binding_id, 1))
                    self.assertIsNone(store.schedule_accounting_issue(b.binding_id, 1))
                    snapshot = self._replay_matrix_snapshot(store, b.binding_id, 1, initial)
                    diagnosis = self._replay_matrix_public(tmp, backend, store, b, table,
                        {**a, "observed_at": at + 5}, "unknown")
                    if expected is None:
                        expected = snapshot, diagnosis
                    else:
                        self.assertEqual((snapshot, diagnosis), expected)
                    store = self._replay_matrix_import(tmp, store, [*earlier, later])
                    self.assertEqual(self._replay_matrix_snapshot(store, b.binding_id, 1, initial), snapshot)
                    self.assertEqual(len(store.schedule_evidence_history(b.binding_id, 1)["settlements"]), 3)
                    self.assertTrue(confirm_retirement(store, b))
                    self.assertFalse(store.put_binding(successor))
                    self.assertTrue(self._handover_disable(store, successor, rebound, at + 6))
                    self.assertTrue(BindingStore(Path(tmp)).put_binding(successor))
                    self.assertEqual(backend.create_calls, 1)

    def test_replay_matrix_m17_fixed_nomination_pending_settlement_and_competition(self):
        from otto.hosts.schedule import plan_schedule
        at = time.time() + 60
        expected = None
        for pending_first in (True, False):
            for reverse in (True, False):
                with self.subTest(pending_first=pending_first, reverse=reverse), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    initial = store.schedule_assignment_inception(b.binding_id, 1)
                    plan = plan_schedule(b, table)
                    successor, _, next_plan = self._handover_successor(b, table, 2, "next", transfer=True)
                    wrong, _, wrong_plan = self._handover_successor(b, table, 2, "wrong", transfer=True)
                    a = self.readback(plan, observed_at=at)
                    nominated = self.readback(next_plan, observed_at=at + 1)
                    competing = self.readback(wrong_plan, observed_at=at + 1)
                    extra = self.readback(next_plan, native_id="extra", observed_at=at + 2)
                    later = self.readback(next_plan, observed_at=at + 4)
                    self.assertTrue(store.record_schedule_installation(plan, a))
                    self.assertTrue(self._replay_matrix_transfer(store, b, successor, at + 3))
                    owner_receipt = store.transact(lambda d: d["custody_transfers"], save=False)
                    pending = [lambda st: st.record_schedule_installation(next_plan, extra),
                               lambda st: self._handover_disable(st, successor, extra, at + 2.5)]
                    conflict = [lambda st: self._handover_rebind(st, b, a, next_plan, nominated),
                                lambda st: self._handover_rebind(st, b, a, wrong_plan, competing)]
                    if reverse:
                        conflict.reverse()
                    actions = [*pending, *conflict] if pending_first else [*conflict, *pending]
                    store = self._replay_matrix_import(tmp, store, actions)
                    self.assertFalse(store.schedule_accounted(b.binding_id, 1))
                    self.assertEqual(store.schedule_assignment_inception(b.binding_id, 2), at + 1)
                    self.assertFalse(store.put_binding(successor))
                    self.assertFalse(store.put_binding(wrong))
                    self.assertFalse(self._replay_matrix_transfer(store, b, wrong, at + 3))
                    self.assertFalse(self._replay_matrix_transfer(store, b, successor, at + 3))
                    self.assertEqual(store.transact(lambda d: d["custody_transfers"], save=False), owner_receipt)
                    before = (self._replay_matrix_snapshot(store, b.binding_id, 1, initial),
                              self._replay_matrix_snapshot(store, b.binding_id, 2))
                    if expected is None:
                        expected = before
                    else:
                        self.assertEqual(before, expected)
                    history = store.schedule_evidence_history(b.binding_id, 2)["settlements"]
                    self.assertEqual(len(history), 1)
                    self.assertEqual(history[0]["previous"], extra)
                    store = self._replay_matrix_import(tmp, store, actions)
                    self.assertEqual((self._replay_matrix_snapshot(store, b.binding_id, 1, initial),
                                      self._replay_matrix_snapshot(store, b.binding_id, 2)), before)
                    self.assertEqual(store.schedule_evidence_history(b.binding_id, 2)["settlements"], history)
                    self._handover_rebind(store, b, a, next_plan, later)
                    store = BindingStore(Path(tmp))
                    self.assertTrue(store.schedule_accounted(b.binding_id, 1))
                    self.assertFalse(store.put_binding(successor))  # competing assignment is independent
                    self.assertTrue(self._handover_disable(store, wrong, competing, at + 3.5))
                    store = BindingStore(Path(tmp))
                    self.assertFalse(store.put_binding(wrong))
                    self.assertTrue(store.put_binding(successor))
                    self.assertEqual(store.schedule_installation(b.binding_id, 2), later)
                    self.assertEqual(OmpRelayAdapter(backend=backend, store=store).start(successor).status,
                                     DeliveryStatus.ACCEPTED)
                    self.assertEqual(store.schedule_evidence_history(b.binding_id, 2)["settlements"], history)
                    self.assertEqual(backend.create_calls, 1)

    def test_replay_matrix_m07_m18_pending_rebind_and_temporal_exclusive_carry(self):
        from otto.hosts.schedule import plan_schedule
        at = time.time() + 60
        expected = None
        for pending_first in (True, False):
            for later_first in (True, False):
                with self.subTest(pending_first=pending_first, later_first=later_first), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    second, next_table, next_plan = self._handover_successor(b, table, 2, "next", transfer=True)
                    third, _, third_plan = self._handover_successor(second, next_table, 3, "third")
                    a = self.readback(plan, native_id="task-a", observed_at=at)
                    incoming = self.readback(next_plan, native_id="task-a", observed_at=at + 1)
                    extra = self.readback(next_plan, native_id="task-b", observed_at=at + 2)
                    carry_a = self.readback(third_plan, native_id="task-a", observed_at=at + 3.5)
                    carry_b = self.readback(third_plan, native_id="task-b", observed_at=at + 4)
                    self.assertTrue(store.record_schedule_installation(plan, a))
                    self.assertTrue(self._replay_matrix_transfer(store, b, second, at + 3))
                    arrive = lambda st: self._handover_rebind(st, b, a, next_plan, incoming)
                    observe_b = lambda st: st.record_schedule_installation(next_plan, extra)
                    receipt_a = lambda st: self._handover_rebind(st, second, incoming, third_plan, carry_a)
                    receipt_b = lambda st: self._handover_rebind(st, second, extra, third_plan, carry_b)
                    if pending_first and later_first:
                        actions = [observe_b, receipt_b, arrive, receipt_a]
                    elif pending_first:
                        actions = [observe_b, arrive, receipt_a, receipt_b]
                    elif later_first:
                        actions = [arrive, observe_b, receipt_b, receipt_a]
                    else:
                        actions = [arrive, observe_b, receipt_a, receipt_b]
                    store = self._replay_matrix_import(tmp, store, actions)
                    self.assertEqual(store.schedule_assignment_inception(b.binding_id, 2), at + 1)
                    self.assertFalse(store.schedule_accounted(b.binding_id, 2))
                    self.assertFalse(store.put_binding(second))
                    self.assertFalse(store.put_binding(third))
                    history = store.schedule_evidence_history(b.binding_id, 2)["settlements"]
                    self.assertEqual({r["previous"]["native_id"] for r in history}, {"task-a", "task-b"})
                    snapshot = (self._replay_matrix_snapshot(store, b.binding_id, 2),
                                self._replay_matrix_snapshot(store, b.binding_id, 3))
                    self.assertEqual(snapshot[0][0][0][3], carry_a)
                    if expected is None:
                        expected = snapshot
                    else:
                        self.assertEqual(snapshot, expected)
                    store = self._replay_matrix_import(tmp, store, actions)
                    self.assertEqual((self._replay_matrix_snapshot(store, b.binding_id, 2),
                                      self._replay_matrix_snapshot(store, b.binding_id, 3)), snapshot)
                    self.assertEqual(store.schedule_evidence_history(b.binding_id, 2)["settlements"], history)
                    self.assertTrue(self._handover_disable(store, second, extra, at + 5))
                    store = BindingStore(Path(tmp))
                    self.assertTrue(store.schedule_accounted(b.binding_id, 2))
                    self.assertFalse(store.schedule_accounted(b.binding_id, 3))
                    # No established generation-two writer: replay cannot skip
                    # custody or let either scheduler receipt nominate a writer.
                    self.assertFalse(store.put_binding(second))
                    self.assertFalse(store.put_binding(third))
                    self.assertEqual(backend.create_calls, 1)

    def test_replay_matrix_m19_stale_anchor_remains_refused_after_delayed_inception(self):
        from otto.hosts.schedule import plan_schedule
        at = time.time() + 60
        expected = None
        for pending_first in (True, False):
            for reverse in (True, False):
                with self.subTest(pending_first=pending_first, reverse=reverse), tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    b, table = self.fixture()
                    self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                    plan = plan_schedule(b, table)
                    second, _, next_plan = self._handover_successor(b, table, 2, "next", transfer=True)
                    a = self.readback(plan, observed_at=at)
                    incoming = self.readback(next_plan, observed_at=at + 1)
                    extra = self.readback(next_plan, native_id="extra", observed_at=at + 2)
                    newer = {**extra, "observed_at": at + 2.2}
                    self.assertTrue(store.record_schedule_installation(plan, a))
                    self.assertTrue(self._replay_matrix_transfer(store, b, second, at + 3))
                    arrive = lambda st: self._handover_rebind(st, b, a, next_plan, incoming)
                    observe = lambda st: st.record_schedule_installation(next_plan, extra)
                    update = lambda st: st.record_schedule_installation(next_plan, newer)
                    stale = lambda st: self._handover_disable(st, second, extra, at + 2.5)
                    middle = [stale, update] if reverse else [update, stale]
                    actions = [observe, *middle, arrive] if pending_first else [arrive, observe, *middle]
                    store = self._replay_matrix_import(tmp, store, actions)
                    self.assertEqual(len(store.schedule_evidence_history(b.binding_id, 2)["settlements"]), 1)
                    self.assertFalse(stale(store))
                    self.assertFalse(store.put_binding(second))
                    snapshot = self._replay_matrix_snapshot(store, b.binding_id, 2)
                    if expected is None:
                        expected = snapshot
                    else:
                        self.assertEqual(snapshot, expected)
                    store = self._replay_matrix_import(tmp, store, actions)
                    self.assertEqual(self._replay_matrix_snapshot(store, b.binding_id, 2), snapshot)
                    self.assertFalse(store.put_binding(second))
                    self.assertTrue(self._handover_disable(store, second, newer, at + 4))
                    self.assertTrue(BindingStore(Path(tmp)).put_binding(second))
                    self.assertEqual(backend.create_calls, 1)

    def test_replay_delayed_inception_with_divergent_disposition_caches(self):
        from otto.hosts.schedule import plan_schedule
        at = time.time() + 60
        expected = None
        for pending_first in (True, False):
            for receipt_first in (True, False):
                with self.subTest(pending_first=pending_first, receipt_first=receipt_first), \
                        tempfile.TemporaryDirectory() as tmp:
                    adapter, backend, store = make(tmp)
                    first, table = self.fixture()
                    self.assertEqual(adapter.start(first).status, DeliveryStatus.ACCEPTED)
                    first_plan = plan_schedule(first, table)
                    second, next_table, next_plan = self._handover_successor(first, table, 2, "next")
                    third, _, _ = self._handover_successor(second, next_table, 3, "third")
                    a = self.readback(first_plan, observed_at=at)
                    early = self.readback(next_plan, observed_at=at + 1)
                    extra = self.readback(next_plan, native_id="early-extra", observed_at=at + 2)
                    late = self.readback(next_plan, observed_at=at + 4)
                    newer = {**late, "observed_at": at + 6}
                    self.assertTrue(store.record_schedule_installation(first_plan, a))
                    self.assertTrue(self._handover_rebind(store, first, a, next_plan, late))
                    self.assertTrue(confirm_retirement(store, first))
                    self.assertTrue(store.put_binding(second))
                    store = BindingStore(Path(tmp))
                    self.assertEqual(OmpRelayAdapter(backend=backend, store=store).start(second).status,
                                     DeliveryStatus.ACCEPTED)
                    self.assertEqual(store.schedule_assignment_inception(first.binding_id, 2), at + 4)

                    # Create unequal diagnostic receipt caches through public
                    # imports alone, with identical durable temporal evidence.
                    release = lambda st: self._handover_disable(st, second, late, at + 5)
                    active = lambda st: st.record_schedule_installation(next_plan, newer)
                    if receipt_first:
                        self.assertTrue(release(store))
                        store = BindingStore(Path(tmp))
                        self.assertTrue(active(store))
                    else:
                        self.assertTrue(active(store))
                        store = BindingStore(Path(tmp))
                        self.assertFalse(release(store))
                    store = BindingStore(Path(tmp))
                    cached = store.schedule_frontier(first.binding_id, 2)[1]
                    if receipt_first:
                        self.assertEqual((cached["state"], cached["previous"], cached["observed_at"]),
                                         ("released", late, at + 5))
                    else:
                        self.assertIsNone(cached)

                    witness = lambda st: self._handover_rebind(st, first, a, next_plan, early)
                    observe = lambda st: st.record_schedule_installation(next_plan, extra)
                    disable = lambda st: self._handover_disable(st, second, extra, at + 2.5)
                    if not pending_first:
                        witness(store)
                        store = BindingStore(Path(tmp))
                    self.assertEqual(observe(store), not pending_first)
                    store = BindingStore(Path(tmp))
                    self.assertEqual(disable(store), not pending_first)
                    store = BindingStore(Path(tmp))
                    original, = [r for r in store.schedule_evidence_history(first.binding_id, 2)["settlements"]
                                 if r["previous"] == extra]
                    key = store._schedule_key(first.binding_id, 2, second.session)
                    if pending_first:
                        self.assertEqual(store.schedule_assignment_inception(first.binding_id, 2), at + 4)
                        self.assertEqual(store.transact(lambda d: store._assignment_task_ids_in(d, key),
                                                        save=False), {late["native_id"]})
                        self.assertIsNone(store.transact(lambda d: store._task_disposition_in(
                            d, key, extra["native_id"]), save=False))
                        witness(store)
                    store = BindingStore(Path(tmp))
                    self.assertEqual(store.schedule_assignment_inception(first.binding_id, 2), at + 1)
                    # No replacement receipt: earlier inception qualifies the
                    # original disable, but not the superseded release of A.
                    self.assertEqual(store.transact(lambda d: store._assignment_task_ids_in(d, key),
                                                    save=False), {late["native_id"], extra["native_id"]})
                    self.assertEqual(store.transact(lambda d: store._task_disposition_in(
                        d, key, extra["native_id"]), save=False), original)
                    self.assertIsNone(store.transact(lambda d: store._task_disposition_in(
                        d, key, late["native_id"]), save=False))
                    self.assertEqual(store.schedule_frontier(first.binding_id, 2)[1], cached)
                    self.assertFalse(store.schedule_accounted(first.binding_id, 2))
                    self.assertEqual(store.schedule_coverage(first.binding_id, 2), "observed-unaccounted")
                    self.assertTrue(store.schedule_accounted(first.binding_id, 1))

                    fresh_a = {**newer, "observed_at": at + 7}
                    fresh_b = {**extra, "observed_at": at + 7}
                    snapshot = self._replay_matrix_snapshot(store, first.binding_id, 2)
                    diagnosis_a = self._replay_matrix_public(tmp, backend, store, second, next_table,
                                                              fresh_a, "unknown")
                    diagnosis_b = self._replay_matrix_public(tmp, backend, store, second, next_table,
                                                              fresh_b, "unknown")
                    self.assertEqual(diagnosis_a["source"], "contradictory recorded readback")
                    self.assertEqual(diagnosis_a["frontier_at"], newer["observed_at"])
                    self.assertEqual(diagnosis_b["source"], "schedule handover receipt")
                    self.assertEqual(diagnosis_b["frontier_at"], original["observed_at"])
                    # Unchanged re-import cannot resurrect A's old release or
                    # change B's qualified original receipt and public result.
                    store = self._replay_matrix_import(tmp, store, [witness, observe, disable, release, active])
                    self.assertEqual(self._replay_matrix_snapshot(store, first.binding_id, 2), snapshot)
                    self.assertEqual(store.schedule_frontier(first.binding_id, 2)[1], cached)
                    self.assertEqual(store.transact(lambda d: store._task_disposition_in(
                        d, key, extra["native_id"]), save=False), original)
                    self.assertEqual(self._replay_matrix_public(tmp, backend, store, second, next_table,
                                                               fresh_a, "unknown"), diagnosis_a)
                    self.assertEqual(self._replay_matrix_public(tmp, backend, store, second, next_table,
                                                               fresh_b, "unknown"), diagnosis_b)
                    self.assertTrue(confirm_retirement(store, second))
                    store = BindingStore(Path(tmp))
                    self.assertFalse(store.put_binding(third))
                    self.assertEqual(OmpRelayAdapter(backend=backend, store=store).start(third).status,
                                     DeliveryStatus.REFUSED)
                    # Actual fresh positive settlement of A (not B) is still
                    # required for admission, in every import/cache ordering.
                    self.assertTrue(self._handover_disable(store, second, newer, at + 8))
                    store = BindingStore(Path(tmp))
                    self.assertTrue(store.schedule_accounted(first.binding_id, 2))
                    settled = self._replay_matrix_snapshot(store, first.binding_id, 2)
                    self.assertTrue(store.put_binding(third))
                    self.assertTrue(store.first_custody_ready(store.get_binding(first.binding_id)))
                    outcome = (snapshot, diagnosis_a, diagnosis_b, settled)
                    if expected is None:
                        expected = outcome
                    else:
                        self.assertEqual(outcome, expected)
                    self.assertEqual(backend.create_calls, 2)
                    self.assertEqual(backend.sent, [])
                    self.assertEqual(backend.close_calls, [])

    def test_stop_then_wait_preserves_eligible_scheduler_accounting_after_restart(self):
        from otto.hosts.schedule import plan_schedule
        for settled in (False, True):
            with self.subTest(settled=settled), tempfile.TemporaryDirectory() as tmp:
                adapter, backend, store = make(tmp)
                b, table = self.fixture()
                self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
                stale = store.get_binding(b.binding_id)
                target = stale.native_id
                plan = plan_schedule(b, table)
                observed = self.readback(plan)
                self.assertTrue(store.record_schedule_installation(plan, observed))
                if settled:
                    self.assertTrue(self._handover_disable(store, b, observed, observed["observed_at"] + 1))
                self.assertEqual(store.schedule_accounted(b.binding_id, 1), settled)
                self.assertEqual(store.schedule_coverage(b.binding_id, 1),
                                 "accounted" if settled else "observed-unaccounted")
                snapshot = self._replay_matrix_snapshot(store, b.binding_id, 1)
                self.assertEqual({task[0] for task in snapshot[0][0][2]}, {observed["native_id"]})
                history = store.schedule_evidence_history(b.binding_id, 1)
                budget_before = RestartBudget(store, cap=2).ensure(b.binding_id)
                self.assertEqual(budget_before["consumed"], 0)

                stopped = adapter.stop(b)
                self.assertEqual(stopped.status, DeliveryStatus.UNKNOWN)
                self.assertEqual(stopped.target, target)
                self.assertIn("native tab closure confirmed", stopped.reason)
                closed = store.get_binding(b.binding_id)
                self.assertEqual(closed.custody, "created")
                self.assertEqual(closed.watermark["tab_closed"]["target_id"], target)
                self.assertNotIn(target, backend.targets)
                effects = (backend.create_calls, list(backend.sent), list(backend.close_calls),
                           backend.list_calls, backend.reads)
                self.assertEqual(effects[:3], (1, [], [target]))
                self.assertEqual(self._replay_matrix_snapshot(store, b.binding_id, 1), snapshot)
                self.assertEqual(store.schedule_evidence_history(b.binding_id, 1), history)
                for kind in ("waiting-resume", "waiting-resume", "crash"):
                    # First refusal occurs immediately after stop; subsequent
                    # refusals use a fresh controller over the durable store.
                    obs, result = adapter.recover(stale, kind=kind, cap=2)
                    self.assertEqual(obs.status, LivenessStatus.BLOCKED)
                    self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
                    self.assertIn("native tab closure confirmed", result.reason)
                    self.assertEqual(result.target, target)
                    self.assertEqual(store.get_binding(b.binding_id).to_dict(), closed.to_dict())
                    self.assertEqual(self._replay_matrix_snapshot(store, b.binding_id, 1), snapshot)
                    self.assertEqual(store.schedule_evidence_history(b.binding_id, 1), history)
                    self.assertEqual(store.schedule_accounted(b.binding_id, 1), settled)
                    self.assertEqual(RestartBudget(store, cap=2).ensure(b.binding_id), budget_before)
                    self.assertEqual((backend.create_calls, backend.sent, backend.close_calls,
                                      backend.list_calls, backend.reads), effects)
                    self.assertEqual(backend.targets, {})
                    store = BindingStore(Path(tmp))
                    adapter = OmpRelayAdapter(backend=backend, store=store)
                self.assertEqual(RestartBudget(store).consumed(b.binding_id), 0)
                self.assertEqual(self._replay_matrix_snapshot(store, b.binding_id, 1), snapshot)
                self.assertEqual(store.schedule_evidence_history(b.binding_id, 1), history)
                successor, _, _ = self._handover_successor(b, table, 2, "next")
                self.assertFalse(store.put_binding(successor))  # stop never retired the writer
                self.assertEqual(adapter.start(successor).status, DeliveryStatus.REFUSED)
                self.assertEqual(backend.create_calls, 1)
                self.assertEqual(backend.targets, {})
                self.assertEqual(backend.close_calls, [target])
                self.assertEqual(backend.sent, [])

    def test_cli_explicit_stale_or_contradictory_scheduler_readback_cannot_match(self):
        import io
        from contextlib import redirect_stdout
        from otto.cli import main
        from otto.hosts.schedule import plan_schedule
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            plan_a = plan_schedule(b, table)
            readback_a = self.readback(plan_a)
            self.assertTrue(store.record_schedule_installation(plan_a, readback_a))
            table["slots"][0]["due_minutes"] = [20, 50]
            plan_b = plan_schedule(b, table)
            readback_b = self.readback(plan_b, observed_at=readback_a["observed_at"] + 1)
            self.assertTrue(store.record_schedule_installation(plan_b, readback_b))
            table["slots"][0]["due_minutes"] = [17, 47]  # declaration reverted; installed task remains B
            self.assertFalse(store.record_schedule_installation(plan_a, readback_a))
            slot_file, readback_file = Path(tmp) / "slots.json", Path(tmp) / "readback.json"
            slot_file.write_text(json.dumps(table))
            common = ["host", "schedule", "--binding-id", b.binding_id, "--session", b.session,
                      "--state-dir", tmp, "--slot-table", str(slot_file), "--readback", str(readback_file), "--json"]
            fresh = OmpRelayAdapter(backend=backend, store=BindingStore(Path(tmp)))
            with patch("otto.hosts.get_adapter", return_value=fresh):
                for explicit in (readback_a, {**readback_a, "observed_at": readback_b["observed_at"]},
                                 {**readback_a, "observed_at": readback_b["observed_at"] + 1,
                                  "native_id": "different-task"}):
                    readback_file.write_text(json.dumps(explicit))
                    out = io.StringIO()
                    with redirect_stdout(out):
                        self.assertEqual(main(common), 3, out.getvalue())
                    result = json.loads(out.getvalue())["installation"]
                    self.assertEqual(result["status"], "unknown")
                    self.assertEqual(result["historical_status"], "match")
                    self.assertEqual(result["recorded_status"], "drift")
                    self.assertEqual(result["frontier_at"], readback_b["observed_at"])
                # Explicit replay of the current recorded receipt is historical
                # too, even if the declaration once again matches it.
                table["slots"][0]["due_minutes"] = [20, 50]
                slot_file.write_text(json.dumps(table))
                readback_file.write_text(json.dumps(readback_b))
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(main(common), 3, out.getvalue())
                self.assertEqual(json.loads(out.getvalue())["installation"]["historical_status"], "match")
                # A genuinely newer trusted observation of that same task can
                # match; diagnosis remains read-only and does not install it.
                newer = {**readback_b, "observed_at": readback_b["observed_at"] + 1}
                readback_file.write_text(json.dumps(newer))
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(main(common), 0, out.getvalue())
                self.assertEqual(json.loads(out.getvalue())["installation"]["status"], "match")
            self.assertEqual(store.schedule_installation(b.binding_id, 1), readback_b)
            self.assertEqual(backend.sent, [])

    def test_cli_drifted_readback_advances_frontier_past_earlier_matching_receipts(self):
        import io
        from contextlib import redirect_stdout
        from otto.cli import main
        from otto.hosts.schedule import plan_schedule
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            self.assertEqual(adapter.start(b).status, DeliveryStatus.ACCEPTED)
            plan = plan_schedule(b, table)
            t1 = self.readback(plan)
            t2 = self.readback(plan, observed_at=t1["observed_at"] + 1)
            t3 = self.readback(plan, observed_at=t2["observed_at"] + 1,
                               due_minutes=[17], native_expression="17 * * * *")
            self.assertTrue(store.record_schedule_installation(plan, t1))
            self.assertTrue(store.record_schedule_installation(plan, t2))
            self.assertTrue(store.record_schedule_installation(plan, t3))
            self.assertFalse(store.record_schedule_installation(plan, t2))
            fresh_store = BindingStore(Path(tmp))
            fresh = OmpRelayAdapter(backend=backend, store=fresh_store)
            self.assertEqual(fresh_store.schedule_installation(b.binding_id, 1), t3)
            self.assertEqual(fresh.schedule(b, table)["installation"]["status"], "drift")
            slot_file, readback_file = Path(tmp) / "slots.json", Path(tmp) / "readback.json"
            slot_file.write_text(json.dumps(table))
            common = ["host", "schedule", "--binding-id", b.binding_id, "--session", b.session,
                      "--state-dir", tmp, "--slot-table", str(slot_file), "--readback", str(readback_file), "--json"]
            with patch("otto.hosts.get_adapter", return_value=fresh):
                for stale in (t1, t2, {**t2, "observed_at": t3["observed_at"]}):
                    self.assertEqual(fresh.schedule(b, table, installed=stale)["installation"]["status"], "unknown")
                    readback_file.write_text(json.dumps(stale))
                    out = io.StringIO()
                    with redirect_stdout(out):
                        self.assertEqual(main(common), 3, out.getvalue())
                    diagnosis = json.loads(out.getvalue())["installation"]
                    self.assertEqual(diagnosis["status"], "unknown")
                    self.assertEqual(diagnosis["historical_status"], "match")
                    self.assertEqual(diagnosis["recorded_status"], "drift")
                    self.assertEqual(diagnosis["frontier_at"], t3["observed_at"])
                # A newer conformant observation can diagnose a match, but
                # diagnosis alone cannot modify the durable frontier.
                t4 = self.readback(plan, observed_at=t3["observed_at"] + 1)
                readback_file.write_text(json.dumps(t4))
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(main(common), 0, out.getvalue())
                self.assertEqual(json.loads(out.getvalue())["installation"]["status"], "match")
            self.assertEqual(fresh_store.schedule_installation(b.binding_id, 1), t3)
            self.assertTrue(fresh_store.record_schedule_installation(plan, t4))
            self.assertEqual(fresh_store.schedule_installation(b.binding_id, 1), t4)
            self.assertEqual(backend.sent, [])

    def test_cli_schedule_generates_plan_without_native_install(self):
        import io
        from contextlib import redirect_stdout
        from otto.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b, table = self.fixture()
            adapter.start(b)
            slot_file = Path(tmp) / "slots.json"
            slot_file.write_text(json.dumps(table))
            common = ["host", "schedule", "--binding-id", b.binding_id, "--session", b.session,
                      "--state-dir", tmp, "--slot-table", str(slot_file), "--json"]
            with patch("otto.hosts.get_adapter", return_value=adapter):
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(main(common), 0)
                result = json.loads(out.getvalue())
                self.assertEqual(result["native_status"], "unsupported")
                self.assertIn(":17, :47", result["plan"]["launch_prompt"])
                from otto.hosts.schedule import plan_schedule
                readback = Path(tmp) / "readback.json"
                readback.write_text(json.dumps(self.readback(plan_schedule(b, table), native_expression="17 * * * *")))
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(main([*common, "--readback", str(readback)]), 1)
                self.assertEqual(json.loads(out.getvalue())["installation"]["status"], "drift")
            self.assertEqual(backend.sent, [])


if __name__ == "__main__":
    unittest.main()
