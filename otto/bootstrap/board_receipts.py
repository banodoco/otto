"""Compose opt-in board receipt readers from a trusted host binding.

Only the host administrator configures OTTO_BOARD_RECEIPTS. The assignment
index belongs to the controller, separate from the broker audit bucket. No
GitHub content, role header or repository file may configure this binding.
"""
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache, wraps

from ..core.board_reader import default_board_reader, verify_board_payload
from ..core.board_receipts import (
    BoardReceiptExpectation, BoardReceiptPolicy, board_receipt_factory, receipt_policy_for_read,
)
from ..core.trusted_receipts import ReceiptStoreUnavailableError
from ..runtime.receipt_aws import AwsReceiptStore


def with_board_receipts(command):
    """Bind the host's lazy receipt reader for this command invocation."""
    @wraps(command)
    def run(*args, **kwargs):
        reset = board_receipt_factory.set(lru_cache(maxsize=1)(configured_reader))
        try:
            return command(*args, **kwargs)
        finally:
            board_receipt_factory.reset(reset)

    return run


def configured_comment_check(*, cwd=None, extra_types=None):
    """Bind receipt verification for readers of raw GitHub board comments."""
    policy = receipt_policy_for_read(None)
    if policy is None:
        return None
    reader = default_board_reader(cwd=cwd)

    def check(payload, board):
        repository, _, segment = board.partition("#")
        verify_board_payload(reader, policy, repository=repository, segment=int(segment),
                             payload=payload, extra_types=extra_types)

    return check


def configured_reader(*, env=None, clients=None, clock=time.time):
    env = os.environ if env is None else env
    if "OTTO_BOARD_RECEIPTS" not in env:
        return None
    try:
        config = json.loads(env["OTTO_BOARD_RECEIPTS"])
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid OTTO_BOARD_RECEIPTS binding") from exc
    if (not isinstance(config, dict)
            or set(config) != {"reader_id", "bucket", "index_table", "region"}
            or any(not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9._-]{1,128}", value)
                   for value in config.values())):
        raise ValueError("Bind the board receipt reader ID, audit bucket, index table and region")
    if clients is None:
        try:
            import boto3
            from botocore.config import Config
        except ImportError as exc:
            raise ValueError("Install boto3 on this receipt-verifying controller") from exc
        connection = Config(connect_timeout=2, read_timeout=3,
                            retries={"total_max_attempts": 2, "mode": "standard"})
        clients = {key: boto3.client(key, region_name=config["region"], config=connection)
                   for key in ("s3", "dynamodb")}
    db = clients["dynamodb"]
    table = config["index_table"]
    # This store is only used for independent reads. Board journals commit
    # attribution and delivery together. The reader role has no write grants.
    store = AwsReceiptStore(s3=clients["s3"], dynamodb=db, bucket=config["bucket"],
                            prefix="v1/merge/", table=table)
    scope = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()

    def resolve(location):
        key = f"board/{location.repository_id}/{location.issue}/{location.comment_id}"
        try:
            response = db.get_item(TableName=table, Key={"pk": {"S": key}}, ConsistentRead=True)
        except Exception as exc:
            raise ReceiptStoreUnavailableError("Cannot read the current board assignment") from exc
        if not isinstance(response, dict):
            raise ValueError("receipt refused: invalid response from the trusted board assignment index")
        item = response.get("Item")
        if not item:
            return None
        try:
            expected = json.loads(item["record"]["S"])
            if (item["pk"]["S"] != key or type(expected["expires_at"]) is not int
                    or expected["expires_at"] <= int(clock() * 1000)
                    or expected["role"] not in ("lead", "chairman")
                    or not re.fullmatch(r"arn:aws:sts::[0-9]{12}:assumed-role/[\w+=,.@-]+/[\w+=,.@-]+",
                                        expected["principal"])
                    or not re.fullmatch(r"v1/merge/" + expected["role"] + r"/[0-9a-f]{64}/result\.json",
                                        expected["receipt_id"])):
                raise ValueError
            return BoardReceiptExpectation(**{name: expected[name] for name in
                                           ("receipt_id", "principal", "role", "job_id", "generation")})
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("receipt refused: expired or invalid trusted board assignment") from exc

    return BoardReceiptPolicy(store, scope, resolve, timedelta(minutes=5),
                              lambda: datetime.fromtimestamp(clock(), timezone.utc))
