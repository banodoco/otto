"""AWS adapter for immutable broker records and durable per-reader replay checks.

Clients are injected to keep credentials and deployment policy outside the
reader. The S3 bucket/prefix must be writable only by the broker and records
must be immutable; IAM and retention are deployment prerequisites, not properties
this adapter can establish. The DynamoDB table has a string partition key named
``receipt_reader`` and must be writable only by authorized readers.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import re

from .trusted_receipts import AttributionContext, TrustedReceipt
from ..core.trusted_receipts import ReceiptStoreUnavailableError

_FIELDS = frozenset({"principal", "role", "job_id", "generation", "operation",
                     "repository_id", "target", "github_object_id", "content_sha256",
                     "issued_at", "expires_at"})
_MAX_RECORD = 16384


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", value):
        raise ValueError("receipt timestamp must be UTC RFC3339")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate receipt field")
        result[key] = value
    return result


class AwsReceiptStore:
    def __init__(self, *, s3, dynamodb, bucket: str, prefix: str, table: str):
        if (not all(isinstance(s, str) and s and s == s.strip() for s in (bucket, prefix, table))
                or not prefix.endswith("/") or prefix.startswith("/") or ".." in prefix.split("/")):
            raise ValueError("receipt store needs an exact bucket, prefix and table")
        self.s3, self.dynamodb = s3, dynamodb
        self.bucket, self.prefix, self.table = bucket, prefix, table

    def load(self, receipt_id: str) -> TrustedReceipt | None:
        if (not isinstance(receipt_id, str) or not receipt_id.startswith(self.prefix)
                or any(part in ("", ".", "..") for part in receipt_id.split("/"))):
            raise ValueError("receipt ID is outside configured prefix")
        try:
            response = self.s3.get_object(Bucket=self.bucket, Key=receipt_id)
        except Exception as exc:
            if getattr(exc, "response", {}).get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                return None
            raise ReceiptStoreUnavailableError("Cannot load the broker receipt from the audit store") from exc
        try:
            raw = response["Body"].read(_MAX_RECORD + 1)
        except (KeyError, AttributeError) as exc:
            raise ValueError("invalid receipt object response") from exc
        except Exception as exc:
            raise ReceiptStoreUnavailableError("Cannot read the broker receipt from the audit store") from exc
        if not isinstance(raw, bytes) or len(raw) > _MAX_RECORD:
            raise ValueError("invalid receipt record size")
        envelope = json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
        if not isinstance(envelope, dict) or type(envelope.get("schema")) is not int or envelope["schema"] != 1:
            raise ValueError("invalid receipt envelope")
        data = envelope.get("receipt")
        if not isinstance(data, dict) or set(data) != _FIELDS:
            raise ValueError("invalid receipt record fields")
        context = AttributionContext(**{key: data[key] for key in (
            "principal", "role", "job_id", "generation", "operation", "repository_id",
            "target", "github_object_id")})
        return TrustedReceipt(receipt_id, context, data["content_sha256"],
                              _timestamp(data["issued_at"]), _timestamp(data["expires_at"]))

    def consume_once(self, receipt_id: str, reader_id: str) -> bool:
        # JSON array encoding makes the pair unambiguous even if identifiers contain delimiters.
        pair = json.dumps([receipt_id, reader_id], ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8")
        key = hashlib.sha256(pair).hexdigest()
        try:
            self.dynamodb.put_item(TableName=self.table,
                                   Item={"receipt_reader": {"S": key}},
                                   ConditionExpression="attribute_not_exists(receipt_reader)")
        except Exception as exc:
            if getattr(exc, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise
        return True
