"""Slice 4: observation adapters for the Otto controller.

``python -m deploy.aws.controller.observe`` has three sub-commands, each a thin
caller around machinery Otto already owns:

``publish``
    Reads one evaluation (JSON on stdin) from the controller service and writes
    ``status/status.json``, ``status/liveness.json`` and ``fleet-owners.json``
    under ``s3://$OTTO_CONTROLLER_BUCKET/workspace/otto-controller/``. It
    publishes **only a completed evaluation** (``"complete": true``), writes the
    heartbeat ``status.json`` last, and exits non-zero without advancing it if
    any earlier write failed — so a half-published pass reads as stale, never
    healthy. ``liveness.json`` is parsed back through
    :func:`otto.runtime.directory.parse_liveness_snapshot` before it is written.
``digest``
    The three-hourly Lead digest. Observations come from the pinned Otto reader
    (``otto --root <workspace> pulse --window 3h --for lead``) or, when
    ``--inputs`` names a collected observation file, from
    :func:`otto.runtime.lead_digest.build_lead_digest`. The text is handed to
    :mod:`deploy.aws.controller.notify` under one operation id per three-hour
    slot, so a re-run in the same slot cannot post twice. The receipt carries a
    ``delivery_receipt`` naming that operation, the digest's own hash and what
    the destination confirmed, and the command **fails closed**: an undelivered
    digest exits non-zero, so the controller never records the slot as complete
    while the operator's alert is still in the outbox.
``fleet``
    The half-hourly fleet check. It runs ``ec2_cli list`` — **list only**: this
    module has no stop, terminate, reap or idle-stop path — and projects the
    answer into the owners/lease document Otto's host-ops function reads.

Every command prints one redacted JSON receipt on stdout, including the
``delivery_receipt`` of a ``digest``, and exits ``0`` on success, ``1`` when it
could not complete.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from otto.core import tool_readiness as readiness

from . import notify

__all__ = ["ObserveRefused", "build_status", "build_liveness", "fleet_projection", "publish",
           "run_fleet", "run_digest", "main"]

BUCKET_ENV = "OTTO_CONTROLLER_BUCKET"
PREFIX_ENV = "OTTO_CONTROLLER_PREFIX"
DEFAULT_PREFIX = "workspace/otto-controller"
STATUS_VERSION = 1
_RELEASE_NAME = re.compile(r"[0-9a-zA-Z._-]{1,128}")
_BUNDLE_DIGEST = re.compile(r"[0-9a-f]{64}")
FLEET_PROJECTION_NAME = "fleet-projection.json"
FLEET_UPLOADED_NAME = "fleet-owners.uploaded"
#: ``fleet-owners.json`` is re-uploaded with a fresh ``updated`` stamp this often
#: while the fleet listing behind it is unchanged. The listing itself runs
#: half-hourly, and ``otto-host-ops`` refuses an owners document older than 30 min,
#: so without a refresh a stable fleet would age past that guard between listings.
FLEET_REFRESH_SECONDS = 300
#: A listing older than this is never re-stamped: if the half-hourly fleet check
#: stops succeeding, the owners document is allowed to go stale and host-ops
#: refuses to move hosts on it.
FLEET_MAX_LISTING_AGE_SECONDS = 3600
#: ``publish`` is bounded by the service at 25s: stay inside it.
PUBLISH_BUDGET_SECONDS = 22.0
PUT_TIMEOUT_SECONDS = 8.0
LIST_TIMEOUT_SECONDS = 60.0
PULSE_TIMEOUT_SECONDS = 120.0
DIGEST_SLOT_SECONDS = 3 * 3600
#: The digest's alert identity, and the schema of the receipt that records what
#: the one configured destination confirmed for it.
DIGEST_KIND = "lead-digest"
DIGEST_SOURCE = "otto-3h-lead-digest"
DIGEST_RECEIPT_SCHEMA = "otto.observe.delivery_receipt/1"
MAX_ERRORS = 20
#: A launch in one of these states is a role that is awake right now.
IN_FLIGHT = frozenset({"reserved", "dispatched", "running", "inflight"})
#: The launch states that count as "a dispatch actually happened".
DISPATCHED = frozenset({"dispatched", "completed", "ok", "failed", "timeout"})


class ObserveRefused(ValueError):
    """The evaluation or its destination cannot be published; nothing was advanced."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    text = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _dump(document: Any) -> bytes:
    return (json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


# --------------------------------------------------------------------------- #
# the three documents
# --------------------------------------------------------------------------- #
def _readiness_row(value: Any) -> dict | None:
    """One bounded, de-secreted tool-readiness record, or nothing to publish.

    The service's record is re-bounded here rather than trusted: this adapter is
    the last writer before the document leaves the host, and a readiness record
    that never existed is published as absent — which Pulse reads as *unknown* —
    rather than as a ready one.
    """
    if value is None:
        return None
    clean = readiness.sanitize(value)
    return {field: notify.redact(text)[:readiness.MAX_TEXT] if isinstance(text, str) else text
            for field, text in clean.items()}


def _schedule_row(row: Any, index: int) -> dict:
    if not isinstance(row, Mapping) or not isinstance(row.get("name"), str) or not row["name"]:
        raise ObserveRefused(f"schedules[{index}] has no name")
    if not isinstance(row.get("enabled"), bool):
        raise ObserveRefused(f"schedules[{index}].enabled must be a boolean")
    out: dict[str, Any] = {"name": row["name"], "enabled": row["enabled"]}
    for field in ("next_run_at", "last_run_at"):
        value = row.get(field)
        if value is not None and _parse_ts(value) is None:
            raise ObserveRefused(f"schedules[{index}].{field} is not a timestamp")
        out[field] = value
    out["last_status"] = None if row.get("last_status") is None else notify.redact(row["last_status"])[:64]
    for field in ("role", "host"):
        if row.get(field):
            out[field] = notify.redact(row[field])[:128]
    if (record := _readiness_row(row.get("tool_readiness"))) is not None:
        out["tool_readiness"] = record
    return out


def _launch_row(row: Any) -> dict:
    """One launch: its slot, job and status, and the run's own clock and exit code.

    ``at`` is the finish time and stays so for every existing reader. ``started_at``,
    ``finished_at`` and ``returncode`` are published only as the controller recorded
    them: a value that is absent, not a timestamp or not an integer is ``null``,
    never inferred from ``at`` or from the status.
    """
    if not isinstance(row, Mapping):
        raise ObserveRefused("launches must be objects")
    out = {field: (None if row.get(field) is None else notify.redact(row[field])[:128])
           for field in ("schedule_id", "canonical_utc_slot", "job_id", "status", "at")}
    for field in ("started_at", "finished_at"):
        moment = _parse_ts(row.get(field))
        out[field] = None if moment is None else _iso(moment)
    code = row.get("returncode")
    out["returncode"] = code if type(code) is int else None
    return out


def _latest(rows: Sequence[Mapping[str, Any]], states: frozenset[str] | None = None) -> str | None:
    stamps = [t for r in rows if states is None or str(r.get("status")) in states
              for t in [_parse_ts(r.get("at"))] if t is not None]
    return _iso(max(stamps)) if stamps else None


def build_status(payload: Mapping[str, Any], *, published_at: datetime | None = None) -> dict:
    """The heartbeat document, or :class:`ObserveRefused` for an unfinished evaluation."""
    if payload.get("complete") is not True:
        raise ObserveRefused("evaluation is not complete; refusing to advance the heartbeat")
    tick = _parse_ts(payload.get("tick_at"))
    if tick is None:
        raise ObserveRefused("tick_at is missing or not a timestamp")
    holder = payload.get("holder")
    if not isinstance(holder, str) or not holder:
        raise ObserveRefused("holder is missing")
    raw_rows = payload.get("schedules")
    if not isinstance(raw_rows, list) or not raw_rows:
        raise ObserveRefused("an evaluation with no schedules is not a healthy controller")
    rows = [_schedule_row(row, i) for i, row in enumerate(raw_rows)]
    launches = [_launch_row(r) for r in (payload.get("launches") or [])]
    held = payload.get("held_hosts") or []
    backlog = payload.get("backlog") or {}
    errors = payload.get("errors") or []
    if not isinstance(held, list) or not isinstance(backlog, Mapping) or not isinstance(errors, list):
        raise ObserveRefused("held_hosts, backlog and errors must be a list, an object and a list")
    tooling = readiness.summarize({row["name"]: row["tool_readiness"] for row in rows
                                   if row.get("tool_readiness") is not None}, end=tick)
    delivery = payload.get("delivery")
    if delivery is not None:
        if (not isinstance(delivery, Mapping) or delivery.get("status") not in ("ok", "degraded", "unconfigured")
                or any(type(delivery.get(k)) is not int or delivery[k] < 0
                       for k in ("pending", "oldest_pending_age_s"))):
            raise ObserveRefused("invalid delivery health")
        delivery = {k: delivery.get(k) for k in ("status", "pending", "oldest_pending_age_s",
                                                "degraded_since", "last_error")}
        delivery["last_error"] = notify.redact(delivery["last_error"])[:240] or None
    release = payload.get("release")
    if release is not None:
        if (not isinstance(release, Mapping) or not _RELEASE_NAME.fullmatch(str(release.get("name")))
                or not _BUNDLE_DIGEST.fullmatch(str(release.get("bundle_sha256")))):
            raise ObserveRefused("invalid release stamp")
        release = {"name": release["name"], "bundle_sha256": release["bundle_sha256"]}
    return {
        "version": STATUS_VERSION,
        "tick_at": _iso(tick),
        "published_at": _iso(published_at or _now()),
        "holder": holder,
        # The release the running controller loaded at startup (service.loaded_release),
        # never whatever /opt/otto/current points at when this subprocess starts.
        **({"release": release} if release is not None else {}),
        "schedules": rows,
        "launches": launches,
        "last_dispatch_at": _latest(launches, DISPATCHED),
        "last_receipt_at": _latest(launches),
        "backlog": json.loads(notify.redact(json.dumps(backlog, default=str))),
        "tooling": tooling,
        **({"delivery": delivery} if delivery is not None else {}),
        "held_hosts": sorted({notify.redact(h)[:128] for h in held}),
        "errors": [notify.redact(e)[:300] for e in errors[:MAX_ERRORS]],
    }


def build_liveness(status: Mapping[str, Any], payload: Mapping[str, Any]) -> dict:
    """``{version: 1, published_at, roles}``, proven parseable by the Otto directory.

    A launch the controller recorded is not, by itself, a role that woke: a role
    whose host reported unusable worker tooling reads ``unknown`` here rather
    than ``awake``, because the pin, executable or sender its launch needed was
    the thing that failed. So does a role whose tooling was *asked about* and never
    proven fresh: a stale, undated or unknown record is not a ready one. A role with
    no record at all was never asked, and keeps reading from its launches. The
    frozen snapshot schema carries no readiness field, so this is the one place
    liveness may reflect it.
    """
    from otto.runtime.directory import parse_liveness_snapshot  # noqa: PLC0415 - adapter side only

    cutoff = _parse_ts(status.get("published_at")) or _now()
    unready = {row.get("role") for row in status["schedules"]
               if row.get("role") and row.get("tool_readiness") is not None
               and readiness.classify(row["tool_readiness"], end=cutoff) != "ready"}
    asks = ((payload.get("backlog") or {}).get("open_asks_by_role") or {})
    seen: dict[str, datetime] = {}
    awake: set[str] = set()
    schedule_role = {r["name"]: r["role"] for r in status["schedules"] if r.get("role")}
    for row in status["schedules"]:
        role, stamp = row.get("role"), _parse_ts(row.get("last_run_at"))
        if role and stamp is not None:
            seen[role] = max(stamp, seen.get(role) or stamp)
    for launch in status["launches"]:
        role = schedule_role.get(launch.get("schedule_id") or "")
        if not role:
            continue
        stamp = _parse_ts(launch.get("at"))
        if stamp is not None:
            seen[role] = max(stamp, seen.get(role) or stamp)
        if launch.get("status") in IN_FLIGHT:
            awake.add(role)
    roles: dict[str, dict] = {}
    for role in sorted({*seen, *schedule_role.values()}):
        stamp = seen.get(role)
        count = asks.get(role, 0)
        roles[role] = {"state": "unknown" if role in unready
                       else "awake" if role in awake else ("asleep" if stamp else "unknown"),
                       "last_seen_at": _iso(stamp) if stamp else None,
                       "open_asks": count if type(count) is int and count >= 0 else 0}
    document = {"version": 1, "published_at": status["published_at"], "roles": roles}
    parse_liveness_snapshot(document)  # refuse to publish what Otto cannot read
    return document


def fleet_projection(listing: Mapping[str, Any], bindings: Mapping[str, Any] | None = None, *,
                     now: datetime | None = None) -> dict:
    """The owners/lease document host-ops reads, built from ``ec2_cli list`` alone.

    ``bindings`` is the operator-private ``{"hosts": {name_or_id: {chairman,
    protected, scheduled, canary}}}``; flags are never inferred, only copied.
    """
    instances = listing.get("instances") if isinstance(listing, Mapping) else None
    if not isinstance(instances, list):
        raise ObserveRefused("the fleet listing has no instances list")
    bound = (bindings or {}).get("hosts") if isinstance(bindings, Mapping) else None
    bound = bound if isinstance(bound, Mapping) else {}
    hosts: dict[str, dict] = {}
    unconfirmed: list[str] = []
    for item in instances:
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("name") or "")
        host_id = item.get("instance_id")
        if not host_id:
            unconfirmed.append(name)
            continue
        flags = bound.get(str(host_id)) or bound.get(name) or {}
        entry: dict[str, Any] = {"name": name, "state": item.get("state"),
                                 "instance_type": item.get("instance_type")}
        if item.get("owner"):
            entry["steward"] = str(item["owner"])
        if item.get("lease_until"):
            entry["lease_until"] = int(item["lease_until"])
        for flag in ("chairman", "protected", "scheduled", "canary"):
            if flags.get(flag) is True:
                entry[flag] = True
        hosts[str(host_id)] = entry
    return {"updated": int((now or _now()).timestamp()), "hosts": hosts, "unconfirmed": sorted(unconfirmed)}


# --------------------------------------------------------------------------- #
# publishing
# --------------------------------------------------------------------------- #
def _aws_put(bucket: str, key: str, body: bytes, timeout: float, *, aws_bin: str | None = None) -> None:
    aws = aws_bin or os.environ.get("OTTO_AWS_BIN") or shutil.which("aws") or "aws"
    with tempfile.NamedTemporaryFile("wb", suffix=".json") as handle:
        handle.write(body)
        handle.flush()
        argv = [aws, "s3api", "put-object", "--bucket", bucket, "--key", key, "--body", handle.name,
                "--content-type", "application/json",
                "--region", os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"]
        try:
            proc = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=timeout)
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise ObserveRefused(f"put {key} failed: {type(exc).__name__}") from exc
    if proc.returncode != 0:
        raise ObserveRefused(f"put {key} failed: {notify.redact((proc.stderr or '').strip())[:200]}")


def _object_key(name: str, env: Mapping[str, str]) -> str:
    return f"{(env.get(PREFIX_ENV) or DEFAULT_PREFIX).strip('/')}/{name}"


def _bucket(env: Mapping[str, str]) -> str:
    bucket = (env.get(BUCKET_ENV) or "").strip()
    if not bucket:
        raise ObserveRefused(f"{BUCKET_ENV} is not set")
    return bucket


def _read_projection(directory: Path) -> dict | None:
    try:
        document = json.loads((directory / FLEET_PROJECTION_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) and isinstance(document.get("hosts"), dict) else None


def _upload_marker(marker: Path) -> tuple[str, int]:
    """``(listing stamp, upload epoch)`` of the last successful upload, or ``("", 0)``."""
    try:
        stamp, _, uploaded = marker.read_text(encoding="utf-8").strip().partition(" ")
        return stamp, int(uploaded or 0)
    except (OSError, ValueError):
        return "", 0


def _upload_fleet(directory: Path, put: Callable[[str, bytes, float], None], env: Mapping[str, str],
                  timeout: float, now: datetime | None = None) -> str | None:
    """Upload the projection when it is new, and re-stamp it every ``FLEET_REFRESH_SECONDS``.

    Returns the listing's ``updated`` stamp. A repeat of the same listing is a
    refresh: it carries ``updated`` = now (and ``listed_at`` = the real listing
    time) so a stable fleet's owners document stays inside host-ops' freshness
    window, but only while the listing itself is younger than
    ``FLEET_MAX_LISTING_AGE_SECONDS``.
    """
    projection = _read_projection(directory)
    if projection is None:
        return None
    marker = directory / FLEET_UPLOADED_NAME
    listed = projection["updated"]
    stamp = str(listed)
    now_ts = int((now or _now()).timestamp())
    seen, uploaded_at = _upload_marker(marker)
    refresh = seen == stamp
    if refresh and (now_ts - uploaded_at < FLEET_REFRESH_SECONDS
                    or now_ts - int(listed) > FLEET_MAX_LISTING_AGE_SECONDS):
        return stamp
    put(_object_key("fleet-owners.json", env),
        _dump({"updated": now_ts if refresh else listed, "listed_at": listed,
               "hosts": projection["hosts"]}), timeout)
    marker.write_text(f"{stamp} {now_ts}", encoding="utf-8")
    return stamp


def publish(payload: Mapping[str, Any], *, directory: str | os.PathLike[str] | None = None,
            put: Callable[[str, bytes, float], None] | None = None,
            env: Mapping[str, str] | None = None, now: datetime | None = None) -> dict:
    """Publish a completed evaluation; the heartbeat is written last."""
    env = os.environ if env is None else env
    base = notify.resolve_state_dir(directory)
    status = build_status(payload, published_at=now)
    liveness = build_liveness(status, payload)
    if put is None:
        bucket = _bucket(env)
        put = lambda key, body, timeout: _aws_put(bucket, key, body, timeout)  # noqa: E731
    deadline = time.monotonic() + PUBLISH_BUDGET_SECONDS

    def timeout() -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 1:
            raise ObserveRefused("publish budget exhausted before the heartbeat was written")
        return min(PUT_TIMEOUT_SECONDS, remaining)

    written = []
    fleet_stamp = _upload_fleet(base, lambda k, b, _t: put(k, b, timeout()), env, PUT_TIMEOUT_SECONDS, now)
    if fleet_stamp is not None:
        written.append("fleet-owners.json")
    put(_object_key("status/liveness.json", env), _dump(liveness), timeout())
    written.append("status/liveness.json")
    put(_object_key("status/status.json", env), _dump(status), timeout())
    written.append("status/status.json")
    return {"published": written, "tick_at": status["tick_at"], "published_at": status["published_at"],
            "schedules": len(status["schedules"]), "roles": len(liveness["roles"]),
            "digest": hashlib.sha256(_dump(status)).hexdigest()[:16]}


# --------------------------------------------------------------------------- #
# fleet (list only)
# --------------------------------------------------------------------------- #
#: The only fleet verb this module can run. There is deliberately no other.
FLEET_ARGV = (sys.executable, "-m", "deploy.aws.driver.ec2_cli", "list")


def run_fleet(*, directory: str | os.PathLike[str] | None = None,
              runner: Callable[..., Any] | None = None,
              put: Callable[[str, bytes, float], None] | None = None,
              env: Mapping[str, str] | None = None, now: datetime | None = None) -> dict:
    env = os.environ if env is None else env
    base = notify.resolve_state_dir(directory)
    try:
        proc = (runner or subprocess.run)(list(FLEET_ARGV), capture_output=True, text=True, check=False,
                                          timeout=LIST_TIMEOUT_SECONDS)
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise ObserveRefused(f"fleet list failed: {type(exc).__name__}") from exc
    if proc.returncode != 0:
        raise ObserveRefused(f"fleet list failed: {notify.redact((proc.stderr or '').strip())[:200]}")
    try:
        listing = json.loads(proc.stdout or "")
    except ValueError as exc:
        raise ObserveRefused("fleet list returned unreadable JSON") from exc
    bindings = None
    bindings_path = env.get("OTTO_FLEET_BINDINGS")
    if bindings_path:
        try:
            bindings = json.loads(Path(bindings_path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ObserveRefused(f"fleet bindings unreadable: {type(exc).__name__}") from exc
    projection = fleet_projection(listing, bindings, now=now)
    base.mkdir(parents=True, exist_ok=True)
    tmp = base / (FLEET_PROJECTION_NAME + ".tmp")
    tmp.write_bytes(_dump(projection))
    os.replace(tmp, base / FLEET_PROJECTION_NAME)
    uploaded = False
    if put is not None or env.get(BUCKET_ENV):
        if put is None:
            bucket = _bucket(env)
            put = lambda key, body, timeout: _aws_put(bucket, key, body, timeout)  # noqa: E731
        _upload_fleet(base, put, env, PUT_TIMEOUT_SECONDS, now)
        uploaded = True
    return {"hosts": len(projection["hosts"]), "unconfirmed": projection["unconfirmed"],
            "updated": projection["updated"], "uploaded": uploaded,
            "held": sorted(h for h, e in projection["hosts"].items() if e.get("chairman") or e.get("protected"))}


# --------------------------------------------------------------------------- #
# the Lead digest
# --------------------------------------------------------------------------- #
def digest_operation_id(now: datetime, slot: str | None = None) -> str:
    """One id per three-hour slot, so a re-run in the same slot is the same alert."""
    if slot:
        return f"lead-digest:{slot}"
    floor = int(now.timestamp()) // DIGEST_SLOT_SECONDS * DIGEST_SLOT_SECONDS
    return "lead-digest:" + _iso(datetime.fromtimestamp(floor, tz=timezone.utc))


def _digest_from_inputs(path: str, now: datetime) -> str:
    from otto.runtime.brief import parse_board_header  # noqa: PLC0415 - adapter side only
    from otto.runtime.lead_digest import DigestInputs, build_lead_digest, format_lead_digest_markdown

    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ObserveRefused(f"digest inputs unreadable: {type(exc).__name__}") from exc
    known = ("workspaces", "board_comments", "pull_requests", "commits_by_repo", "dispatcher", "registry")
    inputs = DigestInputs(**{k: data[k] for k in known if k in data})
    report = build_lead_digest(inputs, hours=3.0, now=now, owner_handle=str(data.get("owner") or ""),
                               header_parser=parse_board_header)
    return format_lead_digest_markdown(report)


def _digest_from_pulse(workspace: str, runner: Callable[..., Any] | None) -> str:
    argv = [sys.executable, "-m", "otto", "--root", workspace, "pulse", "--window", "3h", "--for", "lead"]
    try:
        proc = (runner or subprocess.run)(argv, capture_output=True, text=True, check=False,
                                          timeout=PULSE_TIMEOUT_SECONDS, stdin=subprocess.DEVNULL)
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise ObserveRefused(f"pulse read failed: {type(exc).__name__}") from exc
    if proc.returncode != 0 or not (proc.stdout or "").strip():
        raise ObserveRefused(f"pulse read failed (exit {proc.returncode}): "
                             f"{notify.redact((proc.stderr or '').strip())[:200]}")
    return proc.stdout


def run_digest(*, workspace: str | None = None, inputs: str | None = None,
               directory: str | os.PathLike[str] | None = None, runner: Callable[..., Any] | None = None,
               now: datetime | None = None, deliver: bool = True, env: Mapping[str, str] | None = None) -> dict:
    """Digest one slot and report, in ``delivery_receipt``, exactly what was confirmed.

    ``queued`` means the alert is durably in the outbox and this run never
    claimed a delivery; ``delivered`` means the destination confirmed *this*
    operation id; ``undelivered`` means delivery was attempted and the
    operation is still outstanding, which the caller must never read as success.
    ``pending_count`` is the outbox's own count of alerts it still holds
    undelivered — the destination-side debt, this digest included.
    """
    env = os.environ if env is None else env
    moment = now or _now()
    if inputs:
        text = _digest_from_inputs(inputs, moment)
    else:
        if not workspace:
            raise ObserveRefused("a workspace (--workspace) or observation file (--inputs) is required")
        text = _digest_from_pulse(workspace, runner)
    operation_id = digest_operation_id(moment, env.get("OTTO_SLOT_OB") or None)
    notify.enqueue(operation_id, DIGEST_KIND, DIGEST_SOURCE,
                   title="Otto Lead digest (3h)", body=text, severity="info", state_dir=directory)
    result: dict[str, Any] = {"operation_id": operation_id, "enqueued": True, "bytes": len(text)}
    if deliver:
        report = notify.drain([], directory=directory)
        result["delivered"] = any(d["id"] == operation_id for d in report["delivered"])
        result["destination_health"] = report["health"]["state"]
        status = "delivered" if result["delivered"] else "undelivered"
        pending = int(report["health"]["undelivered"])
    else:
        status = "queued"
        pending = len(notify.Outbox(notify.resolve_state_dir(directory)).undelivered())
    result["delivery_receipt"] = {
        "schema": DIGEST_RECEIPT_SCHEMA,
        "operation_id": operation_id,
        "kind": DIGEST_KIND,
        "source": DIGEST_SOURCE,
        "digest_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "status": status,
        "delivered": bool(result.get("delivered", False)),
        "pending_count": pending,
        "destination_health": result.get("destination_health", "skipped"),
        "recorded_at": _iso(moment),
    }
    return result


# --------------------------------------------------------------------------- #
# command line
# --------------------------------------------------------------------------- #
def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m deploy.aws.controller.observe")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("publish", "fleet", "digest"):
        command = sub.add_parser(name)
        command.add_argument("--state-dir", default=None)
        if name == "digest":
            command.add_argument("--workspace", default=os.environ.get("OTTO_CONTROLLER_WORKSPACE"))
            command.add_argument("--inputs", default=os.environ.get("OTTO_DIGEST_INPUTS"))
    args = parser.parse_args(argv)
    try:
        if args.command == "publish":
            try:
                payload = json.loads(sys.stdin.read() or "")
            except ValueError as exc:
                raise ObserveRefused("stdin is not a JSON evaluation") from exc
            if not isinstance(payload, dict):
                raise ObserveRefused("stdin must be a JSON object")
            receipt = publish(payload, directory=args.state_dir)
        elif args.command == "fleet":
            receipt = run_fleet(directory=args.state_dir)
        else:
            receipt = run_digest(workspace=args.workspace, inputs=args.inputs, directory=args.state_dir)
    except (ObserveRefused, notify.NotifyRefused) as exc:
        print(json.dumps({"ok": False, "command": args.command, "error": notify.redact(str(exc))}))
        return 1
    undelivered = args.command == "digest" and receipt.get("delivered") is False
    payload = {"ok": not undelivered, "command": args.command, **receipt}
    if undelivered:
        # Fail closed. The runner records the slot from this exit code, so a
        # digest the destination never confirmed must not look complete.
        payload["error"] = (f"{receipt['operation_id']} was not delivered "
                            f"({receipt['delivery_receipt']['status']}); the outbox keeps it "
                            "for a later drain")
    print(json.dumps(payload, sort_keys=True))
    if undelivered:
        print(f"observe digest: {payload['error']}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
