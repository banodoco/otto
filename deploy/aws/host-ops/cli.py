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

``tick-prelude.sh`` prepends the Otto virtualenv's ``bin`` ahead of ``/usr/bin``
on ``PATH``, so the ``python3`` this script runs under may lack ``boto3`` while
``/usr/bin/python3`` carries the distro install. When that is the only reason the
import fails, the CLI re-execs ``/usr/bin/python3`` once (``_OTTO_HOST_REEXEC``
guards the loop) rather than growing a transport or credentials of its own.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

READ_ACTIONS = ("status", "receipts", "inventory")
HOST_ACTIONS = ("expand", "stop-orphan", "host-repin")

#: The distro interpreter, which carries the system ``boto3`` install
#: (``/usr/lib/python3/dist-packages/boto3``) a workspace virtualenv lacks.
SYSTEM_PYTHON = "/usr/bin/python3"
#: Set on the re-exec'd process's environment so it can never re-exec again.
REEXEC_MARKER = "_OTTO_HOST_REEXEC"
#: The syscall the fallback uses; a seam so its tests need not replace the process.
_execve = os.execve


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


def _missing_boto3(err):
    """True when ``err`` is the ``import boto3`` failure of a boto3-less venv."""
    return isinstance(err, ModuleNotFoundError) and (
        getattr(err, "name", None) == "boto3" or "boto3" in str(err))


def _maybe_reexec_system_python(argv, err):
    """Re-exec the distro interpreter once when a virtualenv hides ``boto3``.

    Returns ``False`` unless the process was replaced — ``os.execve`` never
    returns on success, and every ineligible case (already re-exec'd, a different
    failure, no distro interpreter, or the same interpreter) falls through to the
    caller's fail-closed ``transport error`` path.
    """
    if os.environ.get(REEXEC_MARKER) == "1" or not _missing_boto3(err):
        return False
    if not (os.path.isfile(SYSTEM_PYTHON) and os.access(SYSTEM_PYTHON, os.X_OK)):
        return False
    if os.path.realpath(sys.executable) == os.path.realpath(SYSTEM_PYTHON):
        return False
    env = dict(os.environ)
    env[REEXEC_MARKER] = "1"
    script = os.path.abspath(__file__)
    _execve(SYSTEM_PYTHON,
            [SYSTEM_PYTHON, script, *(argv if argv is not None else sys.argv[1:])],
            env)
    return False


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
        _maybe_reexec_system_python(argv, err)
        print("transport error: %s: %s" % (type(err).__name__, err), file=sys.stderr)
        return 3

    json.dump(result, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0 if result.get("ok") else 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
