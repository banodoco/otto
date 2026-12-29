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
from datetime import timedelta

from ..core.trusted_receipts import ReceiptUnavailableError
from ..packs.boards.receipt_reader import BoardReceiptExpectation, BoardReceiptPolicy
from ..runtime.receipt_aws import AwsReceiptStore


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
        except ImportError as exc:
            raise ValueError("Install boto3 on this receipt-verifying controller") from exc
        clients = {key: boto3.client(key, region_name=config["region"]) for key in ("s3", "dynamodb")}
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
            item = db.get_item(TableName=table, Key={"pk": {"S": key}}, ConsistentRead=True).get("Item")
            if not item:
                return None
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
        except Exception as exc:
            raise ReceiptUnavailableError("Refresh the trusted board assignment before delivery") from exc

    return BoardReceiptPolicy(store, scope, resolve, timedelta(minutes=5))
