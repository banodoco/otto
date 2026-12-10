"""HB-3 behavioral tests: host adapter contract and OMP relay adapter."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto.hosts import Binding, BindingStore, RestartBudget, get_adapter
from otto.hosts.base import CapabilityName, DeliveryStatus, LivenessStatus
from otto.hosts.omp_relay import (OmpRelayAdapter, RelayBackend,
                                  RelayUnavailable, marker_for)


class FakeBackend(RelayBackend):
    def __init__(self):
        self.targets = {}   # id -> {"id","url","type"}
        self.pages = {}     # id -> visible text
        self.sent = []
        self.active = False
        self.down = False
        self._n = 0

    def _check(self):
        if self.down:
            raise RelayUnavailable("relay down")

    def version(self):
        self._check()
        return {"Browser": "Chrome/test", "webSocketDebuggerUrl": "ws://x/cdp"}

    def list_targets(self):
        self._check()
        return list(self.targets.values())

    def create_target(self, url):
        self._check()
        self._n += 1
        tid = f"T{self._n}"
        self.targets[tid] = {"id": tid, "url": url, "type": "page"}
        self.pages[tid] = ""
        return tid

    def close_target(self, target_id):
        self._check()
        self.targets.pop(target_id, None)
        return True

    def send_text(self, target_id, text):
        self._check()
        self.sent.append((target_id, text))
        self.pages[target_id] = self.pages.get(target_id, "") + "\n" + text
        self.active = getattr(self, "activate_on_send", True)

    def read_text(self, target_id):
        self._check()
        return self.pages.get(target_id, "")

    def activation_seen(self, target_id, marker):
        return self.active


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
            backend.down = True
            caps = adapter.capabilities(Binding("b1", "omp-relay"))
            self.assertFalse(any(c.supported for c in caps.values()))
            result = adapter.deliver(Binding("b1", "omp-relay"), "m1", "d1", "hi")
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
            self.assertIn(marker_for("m1", "d1"), backend.pages[b.native_id])
            backend.active = False
            backend.activate_on_send = False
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
            original_read = backend.read_text
            def blind(tid):
                raise RelayUnavailable("read lost")
            backend.read_text = blind
            result = adapter.deliver(b, "m1", "d1", "hello")
            self.assertEqual(result.status, DeliveryStatus.UNKNOWN)
            self.assertEqual(len(backend.sent), 1)
            backend.read_text = original_read
            rec = adapter.reconcile(b, "m1", "d1")
            self.assertEqual(rec.status, DeliveryStatus.ACCEPTED)
            self.assertEqual(len(backend.sent), 1)

    def test_changed_payload_same_id_is_new_delivery_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = self._started(adapter)
            a = adapter.deliver(b, "m1", "d1", "one")
            c = adapter.deliver(b, "m1", "d2", "two")
            self.assertNotEqual(a.receipt, c.receipt)
            self.assertEqual(len(backend.sent), 2)


class ObserveStopArtifactsTest(unittest.TestCase):
    def test_heartbeat_separate_from_target_activity(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, store = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
            adapter.start(b)
            obs = adapter.heartbeat(b, store)
            self.assertIsNotNone(obs.controller_heartbeat_at)
            self.assertEqual(obs.status, LivenessStatus.RUNNING)
            backend.targets.pop(b.native_id)
            gone = adapter.observe(b)
            self.assertEqual(gone.status, LivenessStatus.UNKNOWN)  # absent != stopped

    def test_terminal_run_status_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, backend, _ = make(tmp)
            b = Binding("b1", "omp-relay", native_url="https://example.com/?hb3")
            adapter.start(b)
            backend.pages[b.native_id] = "RUN-STATUS: BLOCKED waiting on review"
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
            self.assertEqual(again.consumed("b1"), 3)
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
        from contextlib import redirect_stderr, redirect_stdout
        from otto.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            for expected in (0, 0, 3):
                out = io.StringIO()
                with redirect_stdout(out):
                    code = main(["host", "restart", "--binding-id", "b1",
                                 "--state-dir", tmp, "--cap", "2", "--json"])
                self.assertEqual(code, expected, out.getvalue())
            self.assertIn('"blocked"', out.getvalue())
            with redirect_stderr(io.StringIO()):
                code = main(["host", "capabilities", "--adapter", "nope", "--json"])
            self.assertEqual(code, 1)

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


if __name__ == "__main__":
    unittest.main()
