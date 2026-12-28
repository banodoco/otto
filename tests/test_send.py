"""DT-3b: fake-provider and independent durable-store recovery witnesses."""
import json
import tempfile
import threading
import traceback
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from otto.send import (Confirmation, Credentials, Destination, NotSent,
                       Reconciliation, Redirect, SQLiteStore, SendError,
                       SendSpec, content_digest, safe_send)
from otto.transitions import Effect, Transition, run_transition


PAYLOAD = b'{"copy":"approved version","media":["sha256:example"],"format":"plain"}'
SECRET = "fake-webhook-secret-123"
HEADER = "Bearer fake-authorization-456"
SECRET_URL = f"https://provider.invalid/webhooks/42/{SECRET}"


class FakeTransport:
    def __init__(self):
        self.sends = []
        self.lookups = []
        self.results = {}
        self.behavior = "ok"
        self.lookup_behavior = "ok"
        self.before_send = lambda: None

    def send(self, spec, attempt_id, payload, credentials, *, follow_redirects):
        if follow_redirects or credentials.destination != spec.destination:
            raise AssertionError("unsafe transport options")
        self.sends.append((spec, attempt_id, payload))
        self.before_send()
        if self.behavior == "redirect":
            return Redirect(f"https://other.invalid/{SECRET}",
                            {"Authorization": HEADER, "Location": SECRET_URL})
        if self.behavior == "error":
            try:
                raise RuntimeError({"Authorization": HEADER, "Location": SECRET_URL})
            except RuntimeError as exc:
                raise TimeoutError(f"request {SECRET_URL}") from exc
        if self.behavior == "unknown":
            return None
        if self.behavior == "not-sent":
            return NotSent(spec.operation_id, spec.binding_digest, attempt_id,
                           "provider-declined-before-creation")
        result = Confirmation(spec.operation_id, spec.binding_digest, attempt_id,
                              "provider-42", "https://provider.invalid/posts/42")
        if self.behavior == "wrong-binding":
            return replace(result, binding_digest="0" * 64)
        if self.behavior == "unsafe-result":
            return replace(result, url=f"https://provider.invalid/posts/{SECRET}")
        self.results[spec.operation_id] = result
        if self.behavior == "lost-ack":
            raise TimeoutError("provider created the item; acknowledgement lost")
        return result

    def lookup(self, spec, attempt_id, credentials, *, known_id, reconciliation,
               follow_redirects):
        if follow_redirects or credentials.destination != spec.destination:
            raise AssertionError("unsafe lookup options")
        self.lookups.append((spec, attempt_id, known_id, reconciliation))
        if self.lookup_behavior == "redirect":
            return Redirect(f"https://other.invalid/{SECRET}", {"Authorization": HEADER})
        if self.lookup_behavior == "error":
            raise RuntimeError({"Authorization": HEADER, "Location": SECRET_URL})
        if self.lookup_behavior == "absent":
            return None
        result = self.results.get(spec.operation_id)
        if result is not None and known_id is not None and result.provider_id != known_id:
            return None
        return result


class SimulatedProcessDeath(BaseException):
    pass


class CrashBeforeConfirmationStore(SQLiteStore):
    def confirm(self, spec, attempt_id, result, evidence):
        raise SimulatedProcessDeath()


class SafeSendTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "shared.sqlite"
        self.store = SQLiteStore(self.path)
        self.transport = FakeTransport()
        self.destination = Destination("fake", "channel-1", "account-1", "poster-1")
        self.spec = SendSpec("workspace:post-1", "workspace", "piece:posts:1",
                             self.destination, content_digest(PAYLOAD), "approval:version-1",
                             "Europe/Berlin", "2026-12-11 in Europe/Berlin")
        self.events = []
        self.allowed = True
        self.lookup_allowed = True

    def authorize_send(self, spec, payload):
        self.events.append(("authorize-send", spec, payload))
        return self.allowed

    def authorize_lookup(self, spec, reconciliation):
        self.events.append(("authorize-lookup", spec, reconciliation))
        return self.lookup_allowed

    def credentials(self, destination):
        self.events.append(("credentials", destination))
        return Credentials(destination,
                           (("Authorization", HEADER), ("webhook", SECRET_URL)),
                           (SECRET,))

    def effect(self, *, spec=None, payload=PAYLOAD, store=None, **options):
        callbacks = {"authorize_send": self.authorize_send,
                     "authorize_lookup": self.authorize_lookup,
                     "credentials": self.credentials}
        callbacks.update(options)
        return safe_send(spec or self.spec, payload, store=store or self.store,
                         transport=self.transport, **callbacks)

    def state(self):
        return SQLiteStore(self.path).read(self.spec.operation_id)

    def assert_code(self, code, callback):
        with self.assertRaises(SendError) as caught:
            callback()
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def receipt(self, effect, *, dry_run=False, later=()):
        transition = Transition("launch", "Launch exact item",
                                effects=lambda workspace, args: (effect, *later))
        return run_transition(None, transition, dry_run=dry_run)

    def assert_no_secrets(self, text):
        for secret in (SECRET, SECRET_URL, HEADER):
            self.assertNotIn(secret, text)

    def test_preview_and_new_send_order(self):
        effect = self.effect()
        self.assertIsInstance(effect, Effect)
        self.assertTrue(effect.needed())
        self.assertIsNone(effect.confirmed_result())
        preview = self.receipt(effect, dry_run=True)
        self.assertTrue(preview.ok)
        self.assertEqual(preview.planned_posts, (effect.name,))
        self.assertEqual(self.events, [])
        self.assertFalse(self.path.exists())
        self.assertEqual(self.transport.sends, [])
        self.assertEqual(self.transport.lookups, [])

        def before_send():
            record = self.state()
            self.assertEqual(record.state, "attempted")
            self.assertEqual(record.spec, self.spec)
            self.assertEqual(record.attempt_id, self.transport.sends[-1][1])
            self.assertEqual([event[0] for event in self.events],
                             ["authorize-send", "credentials", "authorize-send"])

        self.transport.before_send = before_send
        receipt = self.receipt(effect)
        self.assertTrue(receipt.ok)
        self.assertEqual(receipt.posted, ("https://provider.invalid/posts/42",))
        self.assertEqual(self.state().state, "confirmed")
        self.assertEqual(effect.confirmed_result()["provider_id"], "provider-42")
        self.assertEqual(effect.confirmed_result()["content_digest"], content_digest(PAYLOAD))
        self.assertEqual(effect.confirmed_result()["target"], self.destination.target)
        self.assertEqual(self.transport.sends[0][2], PAYLOAD)
        self.assertEqual(self.events[1], ("credentials", self.destination))
        self.assert_no_secrets(receipt.render())
        self.assert_no_secrets(self.path.read_bytes().decode("latin-1"))

    def test_lost_acknowledgement_is_recovered_by_lookup_only(self):
        self.transport.behavior = "lost-ack"
        first = self.effect()
        self.assert_code("unknown", first.apply)
        self.assertEqual(self.state().state, "attempted")
        self.assertIsNone(first.confirmed_result())
        self.assertEqual(len(self.transport.sends), 1)
        self.allowed = False  # no new send authorization; recovery is read-only
        self.events.clear()
        restarted = self.effect(store=SQLiteStore(self.path))
        self.assertTrue(restarted.needed())
        self.assertEqual(self.events, [])
        self.assertIsNone(restarted.apply())
        self.assertEqual(len(self.transport.sends), 1)
        self.assertEqual(len(self.transport.lookups), 1)
        self.assertIsNone(self.transport.lookups[0][2])
        self.assertEqual([event[0] for event in self.events],
                         ["authorize-lookup", "credentials"])
        self.assertEqual(self.state().state, "confirmed")
        self.assertEqual(restarted.confirmed_result()["url"],
                         "https://provider.invalid/posts/42")

    def test_the_verified_lookup_never_consults_the_github_budget(self):
        """R finding 3: the direct verified send lookup stays unbudgeted.

        Poisoning the dashboard budget must not affect recovery by lookup: the
        lookup runs entirely through the effect transport, never gh.read/checks.
        """
        from otto import github_budget

        self.transport.behavior = "lost-ack"
        self.assert_code("unknown", self.effect().apply)
        self.allowed = False  # recovery is read-only; no new send authorization
        restarted = self.effect(store=SQLiteStore(self.path))
        with patch.object(github_budget, "for_credential",
                          side_effect=AssertionError("the send lookup must not budget")):
            self.assertIsNone(restarted.apply())
        self.assertEqual(len(self.transport.lookups), 1)
        self.assertEqual(self.state().state, "confirmed")
        self.assertEqual(restarted.confirmed_result()["url"],
                         "https://provider.invalid/posts/42")

    def test_restart_before_business_record_write_directly_recovers_id(self):
        first = self.effect()
        self.assertEqual(first.apply(), "https://provider.invalid/posts/42")
        provider_id = self.state().confirmation.provider_id
        # The business record has not been written yet. A fresh Effect and
        # store instance know nothing from the earlier Python object.
        business_record = {}
        restarted = self.effect(store=SQLiteStore(self.path))

        def record():
            business_record["url"] = restarted.confirmed_result()["url"]
            return "business record"

        record_effect = Effect("record URL", "change",
                               lambda: "url" not in business_record, record)
        receipt = self.receipt(restarted, later=(record_effect,))
        self.assertTrue(receipt.ok)
        self.assertEqual(receipt.posted, ())
        self.assertEqual(receipt.changed, ("business record",))
        self.assertEqual(business_record["url"], "https://provider.invalid/posts/42")
        self.assertEqual(self.transport.lookups[-1][2], provider_id)
        self.assertEqual(len(self.transport.sends), 1)

        again = self.effect(store=SQLiteStore(self.path))
        receipt = self.receipt(again, later=(record_effect,))
        self.assertTrue(receipt.ok)
        self.assertEqual(receipt.changed, ())
        self.assertEqual(len(self.transport.sends), 1)

    def test_crash_after_post_before_confirmation_store_write(self):
        first = self.effect(store=CrashBeforeConfirmationStore(self.path))
        with self.assertRaises(SimulatedProcessDeath):
            first.apply()
        self.assertEqual(self.state().state, "attempted")
        self.assertEqual(len(self.transport.sends), 1)
        restarted = self.effect(store=SQLiteStore(self.path))
        self.assertIsNone(restarted.apply())
        self.assertEqual(self.state().state, "confirmed")
        self.assertEqual(restarted.confirmed_result()["provider_id"], "provider-42")
        self.assertEqual(len(self.transport.sends), 1)

    def test_same_key_conflicting_content_target_poster_window_refuse(self):
        self.effect().apply()
        previous = self.state()
        self.events.clear()
        other_payload = b"changed copy or attachment"
        cases = [
            (replace(self.spec, content_digest=content_digest(other_payload)), other_payload),
            (replace(self.spec, destination=replace(self.destination, target="channel-2")), PAYLOAD),
            (replace(self.spec, destination=replace(self.destination, account="account-2")), PAYLOAD),
            (replace(self.spec, destination=replace(self.destination, poster="poster-2")), PAYLOAD),
            (replace(self.spec, approval_id="approval:version-2"), PAYLOAD),
            (replace(self.spec, governing_timezone="America/Los_Angeles"), PAYLOAD),
            (replace(self.spec, window="different interpretation"), PAYLOAD),
            (replace(self.spec, record="piece:posts:2"), PAYLOAD),
        ]
        for spec, payload in cases:
            with self.subTest(spec=spec):
                effect = self.effect(spec=spec, payload=payload, store=SQLiteStore(self.path))
                self.assert_code("operation-collision", effect.needed)
                self.assert_code("operation-collision", effect.apply)
                self.assertEqual(self.state(), previous)
        self.assertEqual(self.events, [])
        self.assertEqual(len(self.transport.sends), 1)
        self.assertEqual(self.transport.lookups, [])
        self.assert_code("invalid-spec", lambda: self.effect(payload=other_payload))

    def test_two_independent_callers_share_custody_and_attempt_fence(self):
        in_authorization = threading.Event()
        allow_authorization = threading.Event()
        in_send = threading.Event()
        allow_send = threading.Event()

        def authorize(spec, payload):
            in_authorization.set()
            if not allow_authorization.wait(5):
                raise AssertionError("authorization test timed out")
            return True

        def before_send():
            in_send.set()
            if not allow_send.wait(5):
                raise AssertionError("send test timed out")

        self.transport.before_send = before_send
        first = self.effect(store=SQLiteStore(self.path), authorize_send=authorize)
        second = self.effect(store=SQLiteStore(self.path))
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(first.apply)
            try:
                self.assertTrue(in_authorization.wait(5))
                self.assertEqual(self.state().state, "reserved")
                self.assert_code("custody", second.apply)
                self.assertEqual(self.transport.sends, [])
                self.assertEqual(self.transport.lookups, [])
                allow_authorization.set()

                self.assertTrue(in_send.wait(5))
                self.assertEqual(self.state().state, "attempted")
                # An independent caller may only look up this durable attempt.
                # A lookup miss during an in-flight call is not a no-send proof.
                self.assert_code("unknown", second.apply)
                self.assertEqual(len(self.transport.sends), 1)
                self.assertEqual(len(self.transport.lookups), 1)
                self.assertEqual(self.state().state, "attempted")
            finally:
                allow_authorization.set()
                allow_send.set()
            self.assertEqual(future.result(timeout=5), "https://provider.invalid/posts/42")
        self.assertIsNone(second.apply())
        self.assertEqual(second.confirmed_result()["provider_id"], "provider-42")
        self.assertEqual(len(self.transport.sends), 1)

    def test_unknown_never_resends_and_blocks_dependent_record(self):
        self.transport.behavior = "unknown"
        writes = []
        later = Effect("activate", "change", lambda: True,
                       lambda: writes.append("activated") or "activated")
        first = self.receipt(self.effect(), later=(later,))
        self.assertFalse(first.ok)
        self.assertIn("unknown", first.render())
        self.assertEqual(first.posted, ())
        self.assertEqual(writes, [])
        attempt = self.state().attempt_id
        # Even with fresh authorization and a now-working create endpoint,
        # lookup absence cannot authorize another attempt.
        self.transport.behavior = "ok"
        for reconcile in (False, True, False):
            with self.subTest(reconcile=reconcile):
                effect = self.effect(store=SQLiteStore(self.path), reconcile=reconcile)
                self.assert_code("unknown", effect.apply)
                self.assertIsNone(effect.confirmed_result())
                self.assertEqual(self.state().attempt_id, attempt)
                self.assertEqual(self.state().state, "attempted")
        self.assertEqual(len(self.transport.sends), 1)

    def test_explicit_reconciliation_requires_verified_provider_evidence(self):
        self.transport.behavior = "lost-ack"
        self.assert_code("unknown", self.effect().apply)
        hint = Reconciliation("owner", "provider-evidence:42", "provider-42")
        self.allowed = False
        self.lookup_allowed = False
        effect = self.effect(reconcile=True, reconciliation=hint)
        self.assert_code("authorization", effect.apply)
        self.assertEqual(self.transport.lookups, [])
        self.lookup_allowed = True
        self.transport.lookup_behavior = "absent"
        self.assert_code("unknown", effect.apply)
        self.assertEqual(self.state().state, "attempted")
        self.transport.lookup_behavior = "ok"
        self.assertIsNone(effect.apply())
        self.assertEqual(self.state().state, "confirmed")
        self.assertEqual(json.loads(self.state().evidence), {
            "kind": "explicit-reconciliation", "actor": "owner",
            "evidence": "provider-evidence:42", "provider_id": "provider-42",
        })
        self.assertEqual(self.transport.lookups[-1][2:], ("provider-42", hint))
        self.assertEqual(len(self.transport.sends), 1)

    def test_reconcile_unattempted_never_creates_store_or_sends(self):
        effect = self.effect(reconcile=True)
        self.assert_code("pending", effect.apply)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.events, [])
        self.assertEqual(self.transport.sends, [])
        self.assertEqual(self.transport.lookups, [])

    def test_send_time_recheck_withdrawal_and_wrong_credential_scope(self):
        self.allowed = False
        self.assert_code("authorization", self.effect().apply)
        self.assertEqual(self.state().state, "ready")
        self.assertEqual([event[0] for event in self.events], ["authorize-send"])
        self.allowed = True

        def load(destination):
            self.allowed = False  # e.g. consent withdrawn or governing midnight
            return self.credentials(destination)

        self.assert_code("authorization", self.effect(credentials=load).apply)
        self.assertEqual(self.state().state, "ready")
        self.assertEqual(self.transport.sends, [])

        self.allowed = True
        wrong = replace(self.destination, target="other")
        self.assert_code("credentials", self.effect(
            credentials=lambda destination: Credentials(wrong, (("token", SECRET),))
        ).apply)
        self.assertEqual(self.state().state, "ready")
        self.assertEqual(self.transport.sends, [])
        self.assertEqual(self.effect().apply(), "https://provider.invalid/posts/42")
        self.assertEqual(len(self.transport.sends), 1)

    def test_definitive_synchronous_not_sent_needs_fresh_authorization(self):
        self.transport.behavior = "not-sent"
        self.assert_code("not-sent", self.effect().apply)
        record = self.state()
        self.assertEqual(record.state, "ready")
        self.assertEqual(record.evidence, "provider-declined-before-creation")
        self.allowed = False
        self.assert_code("authorization", self.effect().apply)
        self.assertEqual(len(self.transport.sends), 1)
        self.allowed = True
        self.transport.behavior = "ok"
        self.effect().apply()
        self.assertEqual(len(self.transport.sends), 2)
        self.assertNotEqual(self.state().attempt_id, record.attempt_id)

    def test_nested_transport_errors_are_not_rendered_or_chained(self):
        self.transport.behavior = "error"
        first = self.effect()
        error = self.assert_code("unknown", first.apply)
        self.assert_no_secrets(str(error))
        self.assert_no_secrets(repr(error))
        self.assert_no_secrets("".join(traceback.format_exception(error)))
        self.assertIsNone(error.__context__)
        self.assertEqual(self.state().state, "attempted")
        self.transport.lookup_behavior = "error"
        receipt = self.receipt(self.effect(store=SQLiteStore(self.path)))
        self.assertFalse(receipt.ok)
        self.assert_no_secrets(receipt.render())
        self.assert_no_secrets(self.path.read_bytes().decode("latin-1"))
        self.assertEqual(len(self.transport.sends), 1)

    def test_redirect_is_refused_without_forwarding_or_leaking_secrets(self):
        self.transport.behavior = "redirect"
        receipt = self.receipt(self.effect())
        self.assertFalse(receipt.ok)
        self.assertIn("redirect refused", receipt.render())
        self.assert_no_secrets(receipt.render())
        self.assertEqual(self.state().state, "attempted")
        self.assertEqual(len(self.transport.sends), 1)
        self.assertEqual(self.transport.lookups, [])
        self.assertEqual([event[1] for event in self.events if event[0] == "credentials"],
                         [self.destination])
        self.transport.lookup_behavior = "redirect"
        receipt = self.receipt(self.effect(store=SQLiteStore(self.path), reconcile=True))
        self.assertFalse(receipt.ok)
        self.assertIn("redirect refused", receipt.render())
        self.assert_no_secrets(receipt.render())
        self.assertEqual(len(self.transport.sends), 1)
        self.assertEqual(len(self.transport.lookups), 1)
        self.assertEqual([event[1] for event in self.events if event[0] == "credentials"],
                         [self.destination, self.destination])
        self.assert_no_secrets(self.path.read_bytes().decode("latin-1"))

    def test_mismatched_confirmation_and_secret_result_remain_unknown(self):
        for behavior in ("wrong-binding", "unsafe-result"):
            with self.subTest(behavior=behavior):
                path = Path(self.temp.name) / (behavior + ".sqlite")
                self.transport.behavior = behavior
                effect = self.effect(store=SQLiteStore(path))
                receipt = self.receipt(effect)
                self.assertFalse(receipt.ok)
                self.assertIn("confirmation", receipt.render())
                self.assert_no_secrets(receipt.render())
                self.assertIsNone(effect.confirmed_result())
                self.assertEqual(SQLiteStore(path).read(self.spec.operation_id).state, "attempted")
                self.assert_no_secrets(path.read_bytes().decode("latin-1"))

    def test_pre_attempt_interrupt_releases_reservation(self):
        def interrupted(_destination):
            raise KeyboardInterrupt("worker terminated before send")

        with self.assertRaises(KeyboardInterrupt):
            self.effect(credentials=interrupted).apply()
        self.assertEqual(self.state().state, "ready")
        self.assertEqual(self.transport.sends, [])
        self.assertEqual(self.effect().apply(), "https://provider.invalid/posts/42")
        self.assertEqual(len(self.transport.sends), 1)

    def test_reset_reserved_clears_only_orphaned_pre_attempt_row(self):
        store = SQLiteStore(self.path)
        self.assertTrue(store.claim(self.spec, "crashed-attempt-1"))
        self.assertEqual(store.read(self.spec.operation_id).state, "reserved")

        # Retrying with updated payload/binding fails closed while reserved.
        updated_payload = b"updated release reason"
        updated_spec = replace(self.spec, content_digest=content_digest(updated_payload))
        self.assert_code("operation-collision",
                         self.effect(spec=updated_spec, payload=updated_payload).apply)

        # Wrong attempt_id, missing operation_id or invalid arguments refuse.
        self.assert_code("custody",
                         lambda: store.reset_reserved(self.spec.operation_id, "other-attempt",
                                                      evidence="verified-absent"))
        self.assert_code("custody",
                         lambda: store.reset_reserved("missing-op", "crashed-attempt-1",
                                                      evidence="verified-absent"))
        self.assert_code("invalid-spec",
                         lambda: store.reset_reserved(self.spec.operation_id, "crashed-attempt-1",
                                                      evidence=""))

        # Exact orphaned pre-attempt row clears and allows the updated retry.
        cleared = store.reset_reserved(self.spec.operation_id, "crashed-attempt-1",
                                       evidence="no-live-writer-board-absent")
        self.assertEqual(cleared.state, "reserved")
        self.assertEqual(cleared.attempt_id, "crashed-attempt-1")
        self.assertIsNone(store.read(self.spec.operation_id))

        self.assertEqual(self.effect(spec=updated_spec, payload=updated_payload).apply(),
                         "https://provider.invalid/posts/42")
        self.assertEqual(len(self.transport.sends), 1)

        # Ready, confirmed and attempted rows can NEVER be reset.
        ready_path = Path(self.temp.name) / "ready.sqlite"
        ready_store = SQLiteStore(ready_path)
        self.assertTrue(ready_store.claim(self.spec, "ready-attempt-1"))
        ready_store.release(self.spec, "ready-attempt-1")
        self.assertEqual(ready_store.read(self.spec.operation_id).state, "ready")
        self.assert_code("custody",
                         lambda: ready_store.reset_reserved(self.spec.operation_id,
                                                            "ready-attempt-1",
                                                            evidence="must-refuse"))
        confirmed = store.read(updated_spec.operation_id)
        self.assertEqual(confirmed.state, "confirmed")
        self.assert_code("custody",
                         lambda: store.reset_reserved(updated_spec.operation_id,
                                                      confirmed.attempt_id,
                                                      evidence="must-refuse"))

        attempted_path = Path(self.temp.name) / "attempted.sqlite"
        attempted_store = SQLiteStore(attempted_path)
        self.transport.behavior = "error"
        self.assert_code("unknown", self.effect(store=attempted_store).apply)
        attempted = attempted_store.read(self.spec.operation_id)
        self.assertEqual(attempted.state, "attempted")
        self.assert_code("custody",
                         lambda: attempted_store.reset_reserved(self.spec.operation_id,
                                                                attempted.attempt_id,
                                                                evidence="must-refuse"))

    def test_canonicalise_unconfirmed_bot_poster_is_one_way_and_scoped(self):
        missing = SQLiteStore(Path(self.temp.name) / "absent.sqlite")
        self.assertEqual(
            missing.canonicalise_unconfirmed_bot_poster(
                provider="github", target="/repos/o/r/issues/7/comments",
                bare_poster="app-slug", bot_poster="app-slug[bot]", dry_run=True,
            ),
            (),
        )
        self.assertFalse((Path(self.temp.name) / "absent.sqlite").exists())
        # Refuses downgrade or mismatched bare/bot poster or non-bool dry_run.
        self.assert_code(
            "invalid-spec",
            lambda: missing.canonicalise_unconfirmed_bot_poster(
                provider="github", target="/repos/o/r/issues/7/comments",
                bare_poster="app-slug[bot]", bot_poster="app-slug",
            ),
        )
        self.assert_code(
            "invalid-spec",
            lambda: missing.canonicalise_unconfirmed_bot_poster(
                provider="github", target="/repos/o/r/issues/7/comments",
                bare_poster="other-slug", bot_poster="app-slug[bot]",
            ),
        )


if __name__ == "__main__":
    unittest.main()
