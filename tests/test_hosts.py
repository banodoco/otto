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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto.hosts import Binding, BindingStore, RestartBudget, get_adapter
from otto.hosts.base import (CapabilityName, DeliveryResult, DeliveryStatus,
                             LivenessStatus)
from otto.hosts.omp_relay import (OmpRelayAdapter, RelayBackend,
                                  RelayUnavailable, _WebSocket,
                                  correlated_activation, marker_for)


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

    def version(self):
        self._check()
        return {"Browser": "Chrome/test", "webSocketDebuggerUrl": "ws://x/cdp"}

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
        return [dict(e) for e in self.history.get(target_id, [])]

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
            self.assertTrue(caps["stop"].supported)   # adapter-created tab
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
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
            adapter.start(b)
            self.assertEqual(adapter.stop(b).status, DeliveryStatus.ACCEPTED)
            self.assertEqual(b.custody, "retired")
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
            # Readable history is not recovery: with no evidenced
            # restart/resume for a recorded target the attempt is
            # UNKNOWN (never ACCEPTED/STARTING) but still consumes cap.
            obs, result = adapter.recover(b, kind="crash", cap=1)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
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
                {"role": "assistant", "text": "RUN-STATUS: DONE earlier turn"},
                {"role": "user", "text": "second question"},
                {"role": "assistant", "text": "RUN-STATUS: BLOCKED current turn"},
            ]
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertEqual(obs.terminal_outcome, "BLOCKED")
            backend.history[b.native_id][3] = {
                "role": "assistant", "text": "RUN-STATUS: DONE current"}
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
                              generation=2)
            self.assertEqual(adapter.start(current).status, DeliveryStatus.ACCEPTED)
            self.assertEqual(adapter.stop(current).status, DeliveryStatus.ACCEPTED)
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
                {"role": "assistant", "text": "RUN-STATUS: DONE all",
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
                {"role": "assistant", "text": "RUN-STATUS: DONE all"}]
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
                 "text": "RUN-STATUS: BLOCKED waiting on review"}]
            obs = adapter.observe(b)
            self.assertEqual(obs.status, LivenessStatus.BLOCKED)
            self.assertEqual(obs.terminal_outcome, "BLOCKED")

    def test_stop_confirmed_for_owned_tab_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
            adapter.start(b)
            result = adapter.stop(b)
            self.assertEqual(result.status, DeliveryStatus.ACCEPTED)
            self.assertNotIn(b.native_id, backend.targets)
            self.assertEqual(b.custody, "retired")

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
            # Seed the recorded binding the recovery path acts on. The relay
            # is unreachable, so unblocked attempts report UNKNOWN (exit 3)
            # from the recovery attempt, while the third attempt must be
            # the cap itself: BLOCKED before any host operation.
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
                if attempt < 3:
                    self.assertNotEqual(payload["status"], "blocked")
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
                {"role": "assistant", "text": "RUN-STATUS: BLOCKED failed"}]
            obs, result = adapter.recover(b, kind="crash", cap=3)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
            backend.history_entries = lambda tid: None
            obs, result = adapter.recover(b, kind="crash", cap=3)
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)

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
                {"role": "assistant", "text": "RUN-STATUS: DONE old",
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
                    {"role": "assistant", "text": "RUN-STATUS: DONE old",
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
                {"role": "assistant", "text": "RUN-STATUS: DONE timed-out"}]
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
                 "text": "RUN-STATUS: DONE first", "at": 2000.0}]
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
                 "text": "RUN-STATUS: DONE second", "at": 4000.0}]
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
                {"role": "assistant", "text": "RUN-STATUS: DONE x"}]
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
                        self._send({"Browser": "Chrome/test",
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
                    {"role": "assistant", "text": "RUN-STATUS: DONE via cdp",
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
            # Even a confirmed native stop does not settle a pending delivery.
            self.assertEqual(adapter.stop(b).status, DeliveryStatus.ACCEPTED)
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
                                            {"role": "assistant", "id": "old-a", "text": "RUN-STATUS: DONE old", "at": 2000}]
            self.assertEqual(adapter.observe(b).status, LivenessStatus.DONE)
            old = list(backend.history[b.native_id])
            backend.respond_on_send = False
            self.assertEqual(adapter.deliver(b, "m", "d", "body").status, DeliveryStatus.ACCEPTED)
            current = list(backend.history[b.native_id])
            backend.history[b.native_id] = old
            # Even a changed old fingerprint must not resurrect its native turn.
            backend.history[b.native_id][-1]["text"] = "RUN-STATUS: BLOCKED old"
            fresh = OmpRelayAdapter(backend=backend, store=BindingStore(Path(tmp)))
            self.assertEqual(fresh.observe(b).status, LivenessStatus.UNKNOWN)
            backend.history[b.native_id] = current
            backend.history[b.native_id].append({"role": "assistant", "text": "RUN-STATUS: DONE new"})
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
            self.assertEqual(obs.status, LivenessStatus.UNKNOWN)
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



if __name__ == "__main__":
    unittest.main()
