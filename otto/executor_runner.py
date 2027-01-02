"""Run one already admitted, bounded CLI turn using an approved data-only pack.

No timers, inboxes, launch retries or vendor imports. The caller owns custody,
admission and settlement. A successful turn may still leave open obligations.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import signal
import stat
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .executor_manifest import (
    ApprovedExecutors, ExecutorManifest, ExecutorManifestError, ExecutorReceipt,
    REDUCER_REGISTRY, USAGE_KEYS, canonical_invocation_id, load_executor_manifest,
)
from .executor_process import run_process


@dataclass(frozen=True)
class Request:
    pack_id: str
    provider: str
    model: str
    effort: str
    root_session_id: str
    entry_id: str
    timestamp: str
    prompt: str = field(repr=False)
    timeout: float = 120


@dataclass(frozen=True)
class Result:
    receipt: ExecutorReceipt
    final: str | None = field(repr=False)
    cleanup_complete: bool
    adopted: int


def _pointer(row, path):
    for raw in path[1:].split("/"):
        key = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(row, dict):
            row = row.get(key)
        elif isinstance(row, list) and re.fullmatch(r"0|[1-9][0-9]{0,7}", key) and int(key) < len(row):
            row = row[int(key)]
        else:
            return None
    return row


def _matches(row, rules):
    # A provider's JSON false is distinct from 0, null or a missing key.
    for pointer, expected in rules.items():
        actual = _pointer(row, pointer)
        if type(actual) is not type(expected) or actual != expected:
            return False
    return True


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("ambiguous response")
    return result


def _read_output(pack, raw):
    text = raw.decode("utf-8")
    if pack.output_format == "text":
        return text.strip(), None, {}
    lines = text.splitlines() if pack.output_format == "jsonl" else [text]
    events = [json.loads(line, object_pairs_hook=_object) for line in lines if line.strip()]
    if not events or not all(isinstance(e, dict) for e in events):
        raise ValueError("missing or malformed executor events")
    if pack.complete_when and (not _matches(events[-1], pack.complete_when)
                               or any(_matches(e, pack.complete_when) for e in events[:-1])):
        raise ValueError("missing or ambiguous terminal event")

    def values(name):
        pointer = pack.pointers.get(name)
        if not pointer:
            return []
        rows = (e for e in events if name != "final" or _matches(e, pack.final_when))
        extracted = [_pointer(e, pointer) for e in rows]
        if name == "final" and pack.final_when and any(v is None for v in extracted):
            raise ValueError("final event did not contain its declared output")
        return [v for v in extracted if v is not None]

    def reduce(name, items):
        return REDUCER_REGISTRY[pack.reducers.get(name, "last")](items) if items else None

    answers = values("final")
    models = values("model")
    if any(not isinstance(v, str) or not v.strip() for v in answers + models) or len(set(models)) > 1:
        raise ValueError("invalid final message or conflicting model reports")
    usage = values("usage")
    if any(not isinstance(u, dict) for u in usage):
        raise ValueError("invalid usage")
    counts = {}
    for key in USAGE_KEYS:
        source = pack.usage_keys.get(key, key)
        numbers = [u[source] for u in usage if source in u]
        if numbers:
            if any(type(n) is not int or n < 0 for n in numbers):
                raise ValueError("invalid usage field")
            counts[key] = reduce("usage", numbers)
    return reduce("final", answers), reduce("model", models), counts


def classify_executor_output(pack: ExecutorManifest, process, requested_model: str):
    """Report a final only on a clean, evidenced completion. Never infer quota from prose."""
    code = process.returncode
    if not process.cleanup_complete or process.overflow or type(code) is not int:
        return "uncertain", None, None, {}
    if process.timed_out:
        return "interrupted", None, None, {}
    if code < 0:
        try:
            status = pack.signals.get(signal.Signals(-code).name, "uncertain")
        except ValueError:
            status = "uncertain"
    else:
        status = pack.exit_codes.get(code, "uncertain")
    if status != "success":
        return status, None, None, {}
    if code != 0 or not process.stdin_complete:
        return "uncertain", None, None, {}
    try:
        final, model, usage = _read_output(pack, process.stdout)
        if model is not None and model != requested_model:
            return "uncertain", None, None, {}
        if not isinstance(final, str) or not final.strip() or len(final.encode()) > 65536:
            return "uncertain", None, None, {}
    except (ValueError, RecursionError, TypeError, OverflowError):
        return "uncertain", None, None, {}
    return "success", final.strip(), model, usage


def _validate_binary(pack, path):
    if not path.is_absolute() or path.name != pack.binary or not os.access(path, os.X_OK):
        raise ExecutorManifestError("use an absolute, executable path matching the approved binary")
    if not stat.S_ISREG(path.stat().st_mode):
        raise ExecutorManifestError("executor must be a regular file")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != pack.artifact_sha256:
            raise ExecutorManifestError("installed executable differs from the approved artifact")


def run_executor(request: Request, *, manifest, approved: ApprovedExecutors, executable,
                 cwd, authorize: Callable[[], bool], host_env=None,
                 pre_dispatch: Callable[[], bool] | None = None) -> Result:
    """Cold, non-metered invocation. No implicit access to the caller's environment.

    Executables and their containing directories must be operator controlled.
    The host supplies only trusted settings, e.g. a private CLI config directory.
    """
    pack = load_executor_manifest(manifest, approved=approved)
    if not pack.enabled or pack.id != request.pack_id:
        raise ExecutorManifestError("executor is disabled or not the requested pack")
    if pack.metered or any(pack.capabilities.values()):
        raise ExecutorManifestError("a metered or delegated request needs a capable budget supervisor")
    if not (math.isfinite(request.timeout) and 0 < request.timeout <= 14400
            and math.isfinite(pack.grace_seconds) and pack.grace_seconds <= 30):
        raise ExecutorManifestError("invalid timeout or grace period")
    for value in (request.provider, request.model, request.effort):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./:@+-]{0,159}", value):
            raise ExecutorManifestError("invalid frozen route")
    if pack.models and request.provider not in pack.models:
        raise ExecutorManifestError("provider absent from executor mapping")
    if pack.effort and request.effort not in pack.effort:
        raise ExecutorManifestError("effort absent from executor mapping")
    invocation = canonical_invocation_id(pack_id=pack.id, root_session_id=request.root_session_id,
                                         entry_id=request.entry_id, timestamp=request.timestamp)
    prompt = request.prompt.encode()
    if not prompt.strip() or len(prompt) > 1024 * 1024:
        raise ExecutorManifestError("prompt size outside bounds")
    binary = Path(executable)
    env = {"PATH": os.defpath, "LANG": "C.UTF-8"}
    for key, value in (host_env or {}).items():
        if key not in {"PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "XDG_CONFIG_HOME"} and key not in pack.key_env:
            raise ExecutorManifestError("unexpected host environment key")
        env[key] = value
    if any(not env.get(k) for k in pack.key_env):
        raise ExecutorManifestError("required executor key absent")
    env.update(OTTO_INVOCATION_ID=invocation, OTTO_EXECUTOR_ID=pack.id,
               OTTO_EXECUTOR_DIGEST=pack.manifest_sha256)
    version = None
    with tempfile.TemporaryDirectory(prefix="otto-exec-") as private:
        path = Path(private) / "prompt"
        env.setdefault("HOME", private)
        fields = dict(provider=pack.models.get(request.provider, request.provider),
                      model=request.model, effort=pack.effort.get(request.effort, request.effort),
                      prompt_file=str(path))
        argv = [str(binary)] + [arg.format(**fields) for arg in pack.argv]
        if pack.prompt == "file":
            path.write_bytes(prompt)
            prompt = b""
        if pack.version_argv:
            if any("{" in arg for arg in pack.version_argv):
                raise ExecutorManifestError("version probe must be static")
            _validate_binary(pack, binary)
            if authorize() is not True:
                raise ExecutorManifestError("no current authority for this probe")
            probe = run_process([str(binary), *pack.version_argv], cwd=private,
                                env={k: v for k, v in env.items() if k not in pack.key_env},
                                stdin=b"", timeout=min(10, request.timeout),
                                grace_seconds=pack.grace_seconds, max_output=16384)
            if (probe.returncode != 0 or probe.timed_out or probe.overflow or not probe.cleanup_complete
                    or probe.stdout.strip() != pack.install_version.encode()):
                raise ExecutorManifestError("installed version could not be verified")
            version = pack.install_version
        _validate_binary(pack, binary)
        if authorize() is not True:
            raise ExecutorManifestError("lost authority before dispatch")
        if pre_dispatch is not None and pre_dispatch() is not True:
            raise ExecutorManifestError("pre-dispatch check failed")
        process = run_process(argv, cwd=cwd, env=env, stdin=prompt, timeout=request.timeout,
                              grace_seconds=pack.grace_seconds)
    status, final, model, usage = classify_executor_output(pack, process, request.model)
    if authorize() is not True:
        status, final = "uncertain", None
    # Retain no transcript or prompt in the receipt. Hash a redacted projection only.
    projection = json.dumps([status, model, usage, process.returncode,
                             len(process.stdout), len(process.stderr)], sort_keys=True).encode()
    receipt = ExecutorReceipt(
        invocation_id=invocation, pack_id=pack.id, pack_digest=pack.manifest_sha256,
        artifact_digest=pack.artifact_sha256, classification=status, cli_version=version,
        requested_model=request.model, observed_model=model, usage=usage, exit_code=process.returncode,
        transcript_sha256=hashlib.sha256(projection).hexdigest(),
        coverage="complete" if status == "success" and model and "total" in usage else "partial",
    )
    return Result(receipt, final, process.cleanup_complete, process.adopted)
