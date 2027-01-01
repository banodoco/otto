from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor

import unittest

from otto.runtime.role_spec import (ControllerHandshakeEvidence, HandshakeChallenge,
                                    verify_principal_handshake)
from otto.runtime.trusted_receipts import (AttributionContext, TrustedReceipt,
                                           verify_trusted_receipt)


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
BODY = b"binding_id=b generation=2 spec_digest=abc nonce=n"
CONTEXT = AttributionContext("arn:chair", "chairman", "job", 2, "post_board_comment",
                             123, "issues/1", "5")
RECEIPT = TrustedReceipt("r", CONTEXT, hashlib.sha256(BODY).hexdigest(), NOW,
                         NOW + timedelta(minutes=5))


class Store:
    def __init__(self, record=RECEIPT):
        self.record = record
        self.used = set()
        self.lock = threading.Lock()

    def load(self, receipt_id):
        return self.record

    def consume_once(self, receipt_id, reader_id):
        with self.lock:
            key = (receipt_id, reader_id)
            if key in self.used:
                return False
            self.used.add(key)
            return True


def verify(store, **kw):
    args = dict(reader_id="board", expected=CONTEXT, content=BODY, now=NOW,
                max_age=timedelta(minutes=5))
    args.update(kw)
    return verify_trusted_receipt(store, "r", **args)


class ReceiptTests(unittest.TestCase):
    def test_exact_receipt_and_independent_readers(self):
        store = Store()
        self.assertEqual(verify(store), RECEIPT)
        with self.assertRaisesRegex(ValueError, "replay"):
            verify(store)
        self.assertEqual(verify(store, reader_id="issue-channel"), RECEIPT)

    def test_atomic_replay_concurrency(self):
        store = Store()
        def attempt(_):
            try:
                verify(store)
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(attempt, range(16))), 1)

    def test_missing_forged_and_stale_records_refused(self):
        records = [None, replace(RECEIPT, receipt_id="other"),
            replace(RECEIPT, content_sha256="0" * 64),
            replace(RECEIPT, issued_at=NOW + timedelta(seconds=1)),
            replace(RECEIPT, expires_at=NOW - timedelta(seconds=1)),
            replace(RECEIPT, issued_at=NOW - timedelta(minutes=6)),
            replace(RECEIPT, issued_at=NOW.replace(tzinfo=None)),
            replace(RECEIPT, context=replace(CONTEXT, role="lead")),
            replace(RECEIPT, context=replace(CONTEXT, principal="arn:lead"))]
        for record in records:
            with self.subTest(record=record):
                store = Store(record)
                with self.assertRaises(ValueError):
                    verify(store)
                self.assertFalse(store.used)

    def test_cross_role_both_directions_and_altered_content(self):
        lead = replace(CONTEXT, principal="arn:lead", role="lead")
        with self.assertRaises(ValueError):
            verify(Store(), expected=lead)
        with self.assertRaises(ValueError):
            verify(Store(replace(RECEIPT, context=lead)))
        with self.assertRaises(ValueError):
            verify(Store(), content=BODY + b" altered")

    def test_principal_handshake_requires_exact_job_and_receipt(self):
        challenge = HandshakeChallenge("b", 2, "abc", "i", "n", NOW + timedelta(minutes=5))
        evidence = ControllerHandshakeEvidence("job", "i", 0, "shared-bot", BODY.decode(), NOW)
        args = dict(store=Store(), receipt_id="r", reader_id="handshake", expected=CONTEXT,
                    now=NOW, max_age=timedelta(minutes=5))
        verify_principal_handshake(challenge, evidence, "shared-bot", **args)
        args["store"] = Store()
        with self.assertRaisesRegex(ValueError, "job or generation"):
            verify_principal_handshake(challenge, replace(evidence, job_id="other"), "shared-bot", **args)
        with self.assertRaisesRegex(ValueError, "mismatched"):
            verify_principal_handshake(challenge, replace(evidence, posted_comment_body=BODY.decode() + " extra"),
                                       "shared-bot", **args)


class AwsStoreTests(unittest.TestCase):
    def setUp(self):
        import io
        import json
        from otto.runtime.receipt_aws import AwsReceiptStore
        self.io, self.json = io, json
        self.key = "v1/author/chair/result.json"
        self.envelope = {"schema": 1, "receipt": {
            "principal": CONTEXT.principal, "role": CONTEXT.role, "job_id": CONTEXT.job_id,
            "generation": CONTEXT.generation, "operation": CONTEXT.operation,
            "repository_id": CONTEXT.repository_id, "target": CONTEXT.target,
            "github_object_id": CONTEXT.github_object_id, "content_sha256": RECEIPT.content_sha256,
            "issued_at": "2026-01-01T00:00:00Z", "expires_at": "2026-01-01T00:05:00Z"}}
        self.used = set()
        parent = self
        class Conditional(Exception):
            response = {"Error": {"Code": "ConditionalCheckFailedException"}}
        class S3:
            def get_object(self, **kw):
                return {"Body": parent.io.BytesIO(parent.json.dumps(parent.envelope).encode())}
        class Dynamo:
            def put_item(self, **kw):
                assert kw["ConditionExpression"] == "attribute_not_exists(receipt_reader)"
                key = kw["Item"]["receipt_reader"]["S"]
                if key in parent.used:
                    raise Conditional()
                parent.used.add(key)
        self.store = AwsReceiptStore(s3=S3(), dynamodb=Dynamo(), bucket="b", prefix="v1/", table="t")

    def test_nested_broker_record_and_durable_condition(self):
        result = verify_trusted_receipt(self.store, self.key, reader_id="board", expected=CONTEXT,
                                        content=BODY, now=NOW, max_age=timedelta(minutes=5))
        self.assertEqual(result.context, CONTEXT)
        with self.assertRaisesRegex(ValueError, "replay"):
            verify_trusted_receipt(self.store, self.key, reader_id="board", expected=CONTEXT,
                                   content=BODY, now=NOW, max_age=timedelta(minutes=5))
        self.assertTrue(self.store.consume_once(self.key, "other-reader"))

    def test_rejects_bad_scope_and_pending_receipt(self):
        with self.assertRaises(ValueError):
            self.store.load("v1/../other")
        del self.envelope["receipt"]
        with self.assertRaises(ValueError):
            self.store.load(self.key)
