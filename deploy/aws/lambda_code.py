#!/usr/bin/env python3
"""Build and deploy the code of Otto's AWS Lambdas, safely and verifiably.

Standard library only; AWS is reached through the ``aws`` CLI (v2) the caller
already has credentials for. ``.github/workflows/deploy-aws.yml`` runs ``build``
in a credential-free job and ``deploy`` in a separate job that assumes the OIDC
deploy role; an operator may run both by hand.

What it deploys
---------------
=====================  ==========================  ====================================
``--target``           Lambda function             Source (``deploy/aws/``)
=====================  ==========================  ====================================
``github-lead-broker`` ``otto-lead-github-broker`` ``github_lead_broker/index.mjs``
``host-ops``           ``otto-host-ops``           ``host-ops/handler.py``
=====================  ==========================  ====================================

It updates **code only** (``lambda:UpdateFunctionCode``). It never touches a
function's configuration, environment variables, role, Function URL or any
CloudFormation stack, so live parameters such as ``LeadRoleMapJson`` are
preserved exactly. A change to ``template.yaml`` (new resource, permission,
parameter or environment variable) is NOT deployed by this script: that is a
CloudFormation stack update and needs more than the deploy role may do.

``build --out DIST`` writes, for every target, a deterministic zip (fixed
timestamps, modes and ordering, so ``CodeSha256`` is the SHA-256 of what is in
git), ``manifest.json`` and a copy of this script. It makes no AWS call.

``deploy --dist DIST`` needs nothing but ``DIST``. For each target it:

1. re-hashes the zip against the manifest;
2. waits for any in-flight update of the function to finish;
3. reads the live function and refuses if its runtime or handler is not the
   one the template declares (a wrong function is never overwritten);
4. skips the upload when the live ``CodeSha256`` already equals the zip;
5. saves the live code to ``--backup-dir`` (checked against the live
   ``CodeSha256``) - the way back is
   ``aws lambda update-function-code --function-name F --zip-file fileb://BACKUP.zip``;
6. uploads the zip guarded by the ``RevisionId`` it read, so a function changed
   by anyone in between is refused rather than overwritten;
7. waits, reads the function back and fails unless the live ``CodeSha256``
   equals the zip, the update reports ``Successful`` and the environment
   variables are unchanged.

Environment values are compared, never printed.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

DEFAULT_REGION = "us-east-1"
ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
HERE = Path(__file__).resolve().parent
MANIFEST = "manifest.json"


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
Downloader = Callable[[str], bytes]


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


def build(out: Path, names: Sequence[str], log: Callable[[str], None] = print) -> dict:
    """Write each target's zip, the manifest and this script into ``out``."""

    out.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for name in names:
        target = TARGETS[name]
        zipped = build_zip(target.directory, target.files)
        (out / f"{name}.zip").write_bytes(zipped)
        manifest[name] = {
            "function": target.function,
            "runtime": target.runtime,
            "handler": target.handler,
            "zip": f"{name}.zip",
            "code_sha256": code_sha256(zipped),
        }
        log(f"[{name}] built {len(zipped)} bytes, CodeSha256 {manifest[name]['code_sha256']}")
    (out / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    shutil.copyfile(Path(__file__).resolve(), out / Path(__file__).name)
    return manifest


def _run(argv: Sequence[str]) -> str:
    done = subprocess.run(argv, capture_output=True, text=True)
    if done.returncode != 0:
        # The CLI's stderr names the failing API call and never carries the
        # configuration (only successful responses do), so it is safe to show.
        raise DeployError(f"`{' '.join(argv[:4])} ...` failed: {done.stderr.strip()}")
    return done.stdout


def _download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310  (HTTPS URL from Lambda)
        return response.read()


def _lambda(run: Runner, aws: str, region: str, *args: str) -> dict | str:
    out = run([aws, "lambda", *args, "--region", region, "--output", "json"])
    return json.loads(out) if out.strip().startswith(("{", "[")) else out


def _env(configuration: dict) -> dict:
    return (configuration.get("Environment") or {}).get("Variables") or {}


def deploy_target(
    name: str,
    entry: dict,
    dist: Path,
    backup_dir: Path,
    *,
    run: Runner = _run,
    download: Downloader = _download,
    aws: str = "aws",
    region: str = DEFAULT_REGION,
    log: Callable[[str], None] = print,
) -> str:
    """Deploy and verify one built target; return its CodeSha256."""

    function = entry["function"]
    if TARGETS[name].function != function:
        raise DeployError(f"[{name}] manifest names {function}, expected {TARGETS[name].function}")
    zipped = (dist / entry["zip"]).read_bytes()
    digest = code_sha256(zipped)
    if digest != entry["code_sha256"]:
        raise DeployError(f"[{name}] {entry['zip']} does not match its manifest digest")

    _lambda(run, aws, region, "wait", "function-updated-v2", "--function-name", function)
    live = _lambda(run, aws, region, "get-function", "--function-name", function)
    before = live["Configuration"]
    if (before.get("Runtime"), before.get("Handler")) != (entry["runtime"], entry["handler"]):
        raise DeployError(
            f"[{name}] refusing to overwrite {function}: live runtime/handler "
            f"{before.get('Runtime')}/{before.get('Handler')} is not "
            f"{entry['runtime']}/{entry['handler']}"
        )
    if before.get("CodeSha256") == digest:
        log(f"[{name}] {function} already runs this code; nothing to upload")
        return digest

    backup = download(live["Code"]["Location"])
    if code_sha256(backup) != before.get("CodeSha256"):
        raise DeployError(f"[{name}] downloaded backup does not match the live CodeSha256")
    backup_dir.mkdir(parents=True, exist_ok=True)
    (backup_dir / f"{function}-{before['CodeSha256'].replace('/', '_')}.zip").write_bytes(backup)

    log(f"[{name}] {function}: {before.get('CodeSha256')} -> {digest}")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "function.zip"
        path.write_bytes(zipped)
        # --query keeps the response (which includes the environment) out of the log.
        _lambda(run, aws, region, "update-function-code", "--function-name", function,
                "--zip-file", f"fileb://{path}", "--revision-id", before["RevisionId"],
                "--query", "CodeSha256", "--output", "text")
    _lambda(run, aws, region, "wait", "function-updated-v2", "--function-name", function)
    after = _lambda(run, aws, region, "get-function-configuration", "--function-name", function)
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
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("build", "deploy"):
        p = sub.add_parser(command)
        p.add_argument("--target", default="all", choices=["all", *TARGETS])
    sub.choices["build"].add_argument("--out", type=Path, required=True)
    deploy = sub.choices["deploy"]
    deploy.add_argument("--dist", type=Path, required=True)
    deploy.add_argument("--backup-dir", type=Path, required=True)
    deploy.add_argument("--region", default=DEFAULT_REGION)
    deploy.add_argument("--aws-bin", default="aws")
    args = parser.parse_args(argv)

    names = list(TARGETS) if args.target == "all" else [args.target]
    if args.command == "build":
        build(args.out, names)
        return 0

    manifest = json.loads((args.dist / MANIFEST).read_text(encoding="utf-8"))
    failures = []
    for name in names:
        try:
            if name not in manifest:
                raise DeployError(f"[{name}] not in {MANIFEST}")
            deploy_target(name, manifest[name], args.dist, args.backup_dir,
                          aws=args.aws_bin, region=args.region)
        except DeployError as error:
            print(f"[{name}] FAILED: {error}", file=sys.stderr)
            failures.append(name)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
