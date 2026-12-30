"""Thin ``otto-host`` command line.

Every subcommand invokes **only** the ``otto-host-ops`` broker Lambda and
prints its JSON reply. The CLI supplies nothing but ``{action, host_id?}`` —
it never carries a size, command or threshold — so the broker's fixed policy
is the single source of authority. Nothing is deployed or resized locally.

    otto-host status
    otto-host receipts [host_id]
    otto-host inventory
    otto-host expand <i-...>
    otto-host stop-orphan <i-...>
    otto-host host-repin <i-...>

Configuration comes from the environment:

    OTTO_HOST_OPS_FUNCTION   the broker Lambda name or ARN (required)
    OTTO_HOST_OPS_REGION     region (default: AWS_REGION, else us-east-1)
    OTTO_HOST_OPS_PROFILE    optional AWS profile

Exit codes: ``0`` on ``"ok": true``, ``2`` on a broker refusal, ``3`` on a
configuration or transport error.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

READ_ACTIONS = ("status", "receipts", "inventory")
HOST_ACTIONS = ("expand", "stop-orphan", "host-repin")


def build_parser():
    parser = argparse.ArgumentParser(prog="otto-host", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="action", required=True)
    for name in READ_ACTIONS:
        sub.add_parser(name)
    for name in HOST_ACTIONS:
        child = sub.add_parser(name)
        child.add_argument("host_id", help="EC2 instance id, e.g. i-0123456789abcdef0")
    return parser


def build_client():
    import boto3  # imported lazily so --help works without boto3

    profile = os.environ.get("OTTO_HOST_OPS_PROFILE")
    region = os.environ.get("OTTO_HOST_OPS_REGION") or os.environ.get("AWS_REGION") or "us-east-1"
    session = boto3.session.Session(profile_name=profile, region_name=region)
    return session.client("lambda")


def invoke(client, function, payload):
    response = client.invoke(FunctionName=function, Payload=json.dumps(payload).encode())
    body = response["Payload"].read()
    if isinstance(body, bytes):
        body = body.decode("utf-8")
    return json.loads(body or "{}")


def main(argv=None):
    args = build_parser().parse_args(argv)
    function = os.environ.get("OTTO_HOST_OPS_FUNCTION")
    if not function:
        print("OTTO_HOST_OPS_FUNCTION is not set", file=sys.stderr)
        return 3

    payload = {"action": args.action}
    if getattr(args, "host_id", None) is not None:
        payload["host_id"] = args.host_id

    try:
        result = invoke(build_client(), function, payload)
    except Exception as err:
        print("transport error: %s: %s" % (type(err).__name__, err), file=sys.stderr)
        return 3

    json.dump(result, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0 if result.get("ok") else 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
