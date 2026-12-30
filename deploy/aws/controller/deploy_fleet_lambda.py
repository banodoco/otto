#!/usr/bin/env python3
"""Deploy ``fleet_quota_index.py`` to the live fleet controller Lambda, safely and verifiably.

Standard library only; AWS is reached through the ``aws`` CLI the operator already uses.

Every run, applying or not:

1. reads the live function and downloads its code to ``--backup-dir`` under a timestamped
   name, next to a record of its ``CodeSha256``. Nothing is written to AWS before both exist;
2. builds a deterministic zip of the source as ``index.py`` and computes its ``CodeSha256``.

It writes to AWS only with ``--apply``. Then it refuses to replace code that is not the
code it expects (``--expect-live-sha256``, the recorded baseline by default), updates the
function, waits for the update, reads the configuration back and fails unless the live
``CodeSha256`` equals the zip it built. The backup is the way back::

    aws lambda update-function-code --function-name NAME --zip-file fileb://BACKUP.zip

The function's role must also allow what the new source does. See ``fleet-quota-iam.json``.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import io
import json
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Sequence

DEFAULT_FUNCTION = "omp-astrid-fleet-Controller-FIQhu78227C6"
DEFAULT_REGION = "us-east-1"
BASELINE_SHA256 = "uDBhFcEaR2evuF1SvPaUVkD7N8TmMeXyj8FjKiAqjgA="
"""``CodeSha256`` of the live code recorded in ``fleet-baseline/controller/function-config.sanitized.json``."""

DEFAULT_SOURCE = Path(__file__).resolve().with_name("fleet_quota_index.py")
EXPECTED_HANDLER = "index.handler"
EXPECTED_RUNTIME = "python3.13"
ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)


class DeployError(Exception):
    """The deployment was refused or did not verify."""


Runner = Callable[[Sequence[str]], str]
Downloader = Callable[[str], bytes]


def build_zip(source: bytes) -> bytes:
    """The same bytes for the same source: one ``index.py`` with a fixed time and mode."""

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        member = zipfile.ZipInfo("index.py", ZIP_TIMESTAMP)
        member.compress_type = zipfile.ZIP_DEFLATED
        member.external_attr = 0o644 << 16
        archive.writestr(member, source)
    return buffer.getvalue()


def code_sha256(data: bytes) -> str:
    """Lambda's own ``CodeSha256``: the base64 SHA-256 of the zip."""

    return base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")


def _aws(run: Runner, aws_bin: str, region: str, profile: str | None, *args: str) -> str:
    argv = [aws_bin, *args, "--region", region, "--output", "json"]
    if profile:
        argv += ["--profile", profile]
    return run(argv)


def _run(argv: Sequence[str]) -> str:
    done = subprocess.run(list(argv), capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise DeployError(f"{' '.join(argv[:3])} failed ({done.returncode}): {done.stderr.strip() or done.stdout.strip()}")
    return done.stdout


def _download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310 - a presigned URL the AWS CLI returned
        return response.read()


def deploy(*, function: str = DEFAULT_FUNCTION, region: str = DEFAULT_REGION, profile: str | None = None,
           source: Path = DEFAULT_SOURCE, backup_dir: Path, apply: bool = False,
           expect_live_sha256: str = BASELINE_SHA256, aws_bin: str = "aws", run: Runner = _run,
           download: Downloader = _download, now: Callable[[], datetime.datetime] | None = None) -> dict:
    """Back up the live code, build ours and, only with ``apply``, replace and verify. Returns a report."""

    def aws(*args: str) -> dict:
        return json.loads(_aws(run, aws_bin, region, profile, *args) or "{}")

    # ----- read-only: the live function and its backup -----------------------------------------
    live = aws("lambda", "get-function", "--function-name", function)
    config = live["Configuration"]
    live_sha = config["CodeSha256"]
    stamp = (now or (lambda: datetime.datetime.now(datetime.timezone.utc)))().strftime("%Y%m%dT%H%M%SZ")
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"{function}-{stamp}.zip"
    archived = download(live["Code"]["Location"])
    if code_sha256(archived) != live_sha:
        raise DeployError(f"the downloaded live code does not match its CodeSha256 {live_sha}; nothing was changed")
    backup.write_bytes(archived)
    record = {"function": function, "region": region, "backup": str(backup), "live_code_sha256": live_sha,
              "last_modified": config.get("LastModified"), "handler": config.get("Handler"),
              "runtime": config.get("Runtime"), "taken_at": stamp}
    backup.with_suffix(".json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    package = build_zip(Path(source).read_bytes())
    local_sha = code_sha256(package)
    report = {**record, "local_code_sha256": local_sha, "applied": False, "unchanged": live_sha == local_sha}
    if not apply or live_sha == local_sha:
        return report

    # ----- write: only on request, only over the code we expect, and only if it reads back --------
    if (config.get("Handler"), config.get("Runtime")) != (EXPECTED_HANDLER, EXPECTED_RUNTIME):
        raise DeployError(f"live function is {config.get('Runtime')} {config.get('Handler')}; "
                          f"this source is {EXPECTED_RUNTIME} {EXPECTED_HANDLER}. Nothing was changed")
    if live_sha != expect_live_sha256:
        raise DeployError(f"live code {live_sha} is not the expected {expect_live_sha256}; someone changed it. "
                          "Review the backup and pass --expect-live-sha256 to replace it deliberately")
    package_path = backup_dir / f"{function}-{stamp}-new.zip"
    package_path.write_bytes(package)
    aws("lambda", "update-function-code", "--function-name", function, "--zip-file", f"fileb://{package_path}")
    _aws(run, aws_bin, region, profile, "lambda", "wait", "function-updated", "--function-name", function)
    after = aws("lambda", "get-function-configuration", "--function-name", function)
    if after["CodeSha256"] != local_sha:
        raise DeployError(f"live code reads back {after['CodeSha256']}, not {local_sha}. Restore {backup}")
    return {**report, "applied": True, "verified_code_sha256": after["CodeSha256"], "package": str(package_path)}


def main(argv: Sequence[str] | None = None, **injected) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--function-name", default=DEFAULT_FUNCTION)
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument("--profile")
    parser.add_argument("--aws-bin", default="aws")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--backup-dir", type=Path, required=True)
    parser.add_argument("--expect-live-sha256", default=BASELINE_SHA256)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="update the function (default is a dry run)")
    mode.add_argument("--dry-run", action="store_true", help="back up and build only (the default)")
    args = parser.parse_args(argv)
    try:
        report = deploy(function=args.function_name, region=args.region, profile=args.profile, source=args.source,
                        backup_dir=args.backup_dir, apply=args.apply, expect_live_sha256=args.expect_live_sha256,
                        aws_bin=args.aws_bin, **injected)
    except (DeployError, OSError, KeyError, ValueError) as error:
        print(f"deploy refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
