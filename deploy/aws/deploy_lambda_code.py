#!/usr/bin/env python3
"""Deploy the code of Otto's AWS Lambdas from a checkout, safely and verifiably.

Standard library only; AWS is reached through the ``aws`` CLI (v2) the caller
already has credentials for. This is what ``.github/workflows/deploy-aws.yml``
runs after assuming the OIDC deploy role, and what an operator may run by hand.

What it deploys
---------------
=====================  =======================  ==============================
``--target``           Lambda function          Source (``deploy/aws/``)
=====================  =======================  ==============================
``github-lead-broker`` ``otto-lead-github-broker``  ``github_lead_broker/index.mjs``
``host-ops``           ``otto-host-ops``        ``host-ops/handler.py``
=====================  =======================  ==============================

It updates **code only** (``lambda:UpdateFunctionCode``). It never touches a
function's configuration, environment variables, role, Function URL or any
CloudFormation stack, so live parameters such as ``LeadRoleMapJson`` are
preserved exactly as they are. A change to ``template.yaml`` (new resource,
permission, parameter or environment variable) is NOT deployed by this script:
that is a CloudFormation stack update and needs more than the deploy role may
do.

Every run, applying or not, builds the same bytes for the same source (fixed
timestamps, modes and ordering), so the function's ``CodeSha256`` is the SHA-256
of what is in git. With ``--check`` nothing leaves the machine. Otherwise each
target:

1. waits for any in-flight update of the function to finish;
2. reads the live configuration and refuses if its runtime or handler is not
   the one the template declares (a wrong function is never overwritten);
3. skips the upload when the live ``CodeSha256`` already equals the new zip;
4. uploads the zip, waits for the update and reads the configuration back;
5. fails unless the live ``CodeSha256`` equals the zip, the update reports
   ``Successful`` and the environment variables are byte-for-byte unchanged.

Environment values are compared, never printed.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

DEFAULT_REGION = "us-east-1"
ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Target:
    function: str
    source: str
    files: tuple[str, ...]
    runtime: str
    handler: str

    @property
    def directory(self) -> Path:
        return HERE / self.source


TARGETS: dict[str, Target] = {
    "github-lead-broker": Target(
        function="otto-lead-github-broker",
        source="github_lead_broker",
        files=("index.mjs",),
        runtime="nodejs22.x",
        handler="index.handler",
    ),
    "host-ops": Target(
        function="otto-host-ops",
        source="host-ops",
        files=("handler.py",),
        runtime="python3.13",
        handler="handler.handler",
    ),
}


class DeployError(Exception):
    """The deployment was refused or did not verify."""


Runner = Callable[[Sequence[str]], str]


def build_zip(directory: Path, files: Sequence[str]) -> bytes:
    """The same bytes for the same source: fixed time, mode and member order."""

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(files):
            member = zipfile.ZipInfo(name, ZIP_TIMESTAMP)
            member.compress_type = zipfile.ZIP_DEFLATED
            member.external_attr = 0o644 << 16
            archive.writestr(member, (directory / name).read_bytes())
    return buffer.getvalue()


def code_sha256(data: bytes) -> str:
    """Lambda's own ``CodeSha256``: the base64 SHA-256 of the zip."""

    return base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")


def _run(argv: Sequence[str]) -> str:
    done = subprocess.run(argv, capture_output=True, text=True)
    if done.returncode != 0:
        # The CLI's stderr names the failing API call and never carries the
        # configuration (only successful responses do), so it is safe to show.
        raise DeployError(f"`{' '.join(argv[:4])} ...` failed: {done.stderr.strip()}")
    return done.stdout


def _lambda(run: Runner, aws: str, region: str, *args: str) -> str:
    return run([aws, "lambda", *args, "--region", region, "--output", "json"])


def _configuration(run: Runner, aws: str, region: str, function: str) -> dict:
    return json.loads(_lambda(run, aws, region, "get-function-configuration",
                              "--function-name", function))


def _env(configuration: dict) -> dict:
    return (configuration.get("Environment") or {}).get("Variables") or {}


def deploy_target(
    name: str,
    *,
    apply: bool,
    run: Runner = _run,
    aws: str = "aws",
    region: str = DEFAULT_REGION,
    log: Callable[[str], None] = print,
) -> str:
    """Build (and, with ``apply``, deploy and verify) one target; return its CodeSha256."""

    target = TARGETS[name]
    zipped = build_zip(target.directory, target.files)
    digest = code_sha256(zipped)
    log(f"[{name}] built {len(zipped)} bytes, CodeSha256 {digest}")
    if not apply:
        return digest

    function = target.function
    _lambda(run, aws, region, "wait", "function-updated", "--function-name", function)
    before = _configuration(run, aws, region, function)
    if (before.get("Runtime"), before.get("Handler")) != (target.runtime, target.handler):
        raise DeployError(
            f"[{name}] refusing to overwrite {function}: live runtime/handler "
            f"{before.get('Runtime')}/{before.get('Handler')} is not "
            f"{target.runtime}/{target.handler}"
        )
    if before.get("CodeSha256") == digest:
        log(f"[{name}] {function} already runs this code; nothing to upload")
        return digest

    log(f"[{name}] {function}: {before.get('CodeSha256')} -> {digest}")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "function.zip"
        path.write_bytes(zipped)
        # --query keeps the response (which includes the environment) out of the log.
        _lambda(run, aws, region, "update-function-code", "--function-name", function,
                "--zip-file", f"fileb://{path}", "--query", "CodeSha256", "--output", "text")
    _lambda(run, aws, region, "wait", "function-updated", "--function-name", function)
    after = _configuration(run, aws, region, function)
    if after.get("CodeSha256") != digest:
        raise DeployError(f"[{name}] live CodeSha256 {after.get('CodeSha256')} != uploaded {digest}")
    if after.get("LastUpdateStatus") != "Successful":
        raise DeployError(f"[{name}] update status is {after.get('LastUpdateStatus')}")
    if _env(after) != _env(before):
        raise DeployError(f"[{name}] environment variables changed during a code-only update")
    log(f"[{name}] {function} deployed and verified")
    return digest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--target", default="all", choices=["all", *TARGETS])
    parser.add_argument("--check", action="store_true",
                        help="build and hash the packages only; make no AWS call")
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument("--aws-bin", default="aws")
    args = parser.parse_args(argv)

    names = list(TARGETS) if args.target == "all" else [args.target]
    failures = []
    for name in names:
        try:
            deploy_target(name, apply=not args.check, aws=args.aws_bin, region=args.region)
        except DeployError as error:
            print(f"[{name}] FAILED: {error}", file=sys.stderr)
            failures.append(name)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
