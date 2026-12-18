"""Plan and dispatch calibration shards on Otto's EC2 fleet.

This module is deliberately split in two halves:

* :func:`plan_shards` and :func:`build_bootstrap_prompt` are **pure and
  offline**. They compute worst-case shards, deterministic job identities and a
  compact bootstrap prompt, using nothing but the standard library.
* :func:`dispatch_ec2` runs those shards. With ``dry_run=True`` (the default)
  it only writes the plan to disk and never touches AWS. With
  ``dry_run=False`` it uses an injected transport, or lazily imports Otto's
  in-repo fleet transport.

Nothing here imports ``deploy.aws.driver`` at module scope: the transport lives
outside the installable wheel, so a module-level import would break every
``import otto.calibration`` in an installed distribution. The import happens
inside :func:`_fleet_transport`, only when a live dispatch is asked for, and it
fails with an actionable :class:`RuntimeError` rather than an
:class:`ImportError` traceback.

Every constant that mirrors the fleet function is repeated here so the planner
can run before (and without) the transport: :data:`PROMPT_LIMIT_BYTES`,
:data:`MIN_MINUTES`, :data:`MAX_MINUTES`, :data:`ALLOWED_WORKSPACES`.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

# --- fleet contract (mirrors deploy/aws/driver/ec2_fleet_transport.py) ------

#: The largest prompt, in UTF-8 bytes, the fleet function accepts.
PROMPT_LIMIT_BYTES = 3000

#: The bounded runtime window, in minutes, a submitted job may request.
MIN_MINUTES = 10
MAX_MINUTES = 120

#: Workspaces the fleet function will run a job in.
ALLOWED_WORKSPACES = ("home", "astrid")

#: Tool modes the fleet function accepts.
ALLOWED_TOOL_MODES = ("on", "off")

#: Instance types the fleet function accepts.
INSTANCE_TYPES = ("t3.small", "t3.medium", "t3.large", "t3.xlarge", "t3.2xlarge")

#: Minutes held back from every job window for artifact upload and shutdown.
DEFAULT_RESERVE_MINUTES = 20

#: Check/pytest overhead charged to every ``(task, arm, trial)`` unit on top of
#: the live budget, so a shard's worst case spans the model turn *and* grading.
DEFAULT_CHECK_OVERHEAD_MINUTES = 10

#: Default per-job window; leaves 90 minutes of work after the reserve.
DEFAULT_MAX_JOB_MINUTES = 110

#: Default overall budget for a campaign plan.
DEFAULT_BUDGET_MINUTES = 45

#: Name prefix that marks an instance as an Otto calibration worker.
CALIBRATION_HOST_PREFIX = "otto-cal"

#: The model every dispatched shard runs as its worker. A judge model is never
#: silently reused as the worker: they are different jobs with different models.
DEFAULT_WORKER_MODEL = "modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216"

_JOB_ID_LEN = 32


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _job_id(*parts: Any) -> str:
    """Deterministic 32-hex job identity for one shard.

    ``uuid4().hex`` is also 32 lowercase hex characters, so a deterministic
    digest keeps retries idempotent while satisfying the fleet's pattern.
    """

    material = json.dumps(list(parts), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:_JOB_ID_LEN]


def _as_tuple(values: Iterable[str], field: str) -> tuple[str, ...]:
    if isinstance(values, (str, bytes)):
        raise ValueError(f"{field} must be a sequence of identifiers, not a string")
    out = tuple(str(value) for value in values)
    if not out:
        raise ValueError(f"{field} must not be empty")
    if len(set(out)) != len(out):
        raise ValueError(f"{field} contains duplicates: {sorted({v for v in out if out.count(v) > 1})}")
    return out


# --- planning ---------------------------------------------------------------


def plan_shards(
    task_ids: Sequence[str],
    arms: Sequence[str],
    *,
    budget_minutes: int = DEFAULT_BUDGET_MINUTES,
    check_overhead_minutes: int = DEFAULT_CHECK_OVERHEAD_MINUTES,
    max_job_minutes: int = DEFAULT_MAX_JOB_MINUTES,
    reserve_minutes: int = DEFAULT_RESERVE_MINUTES,
    repeat: int = 1,
    campaign_id: str = "cal",
) -> list[dict]:
    """Pack every ``(task, arm, trial)`` unit into worst-case fleet shards.

    One unit costs ``budget_minutes + check_overhead_minutes``: the live model
    turn plus the offline grading that follows it. A shard's worst case,
    including the reserve, must fit inside ``max_job_minutes`` -- and therefore
    inside the fleet's ``MIN_MINUTES``-``MAX_MINUTES`` window -- or the plan is
    refused outright rather than silently overrunning the job.
    """

    tasks = _as_tuple(task_ids, "task_ids")
    arm_ids = _as_tuple(arms, "arms")
    if not isinstance(repeat, int) or isinstance(repeat, bool) or repeat < 1:
        raise ValueError(f"repeat must be a positive integer, got {repeat!r}")
    if budget_minutes is not None and budget_minutes < 0:
        raise ValueError(f"budget_minutes must not be negative, got {budget_minutes!r}")
    if check_overhead_minutes is not None and check_overhead_minutes < 0:
        raise ValueError(
            f"check_overhead_minutes must not be negative, got {check_overhead_minutes!r}")

    cap = min(int(max_job_minutes), MAX_MINUTES)
    reserve = max(int(reserve_minutes), 0)
    budget = max(int(budget_minutes or 0), 0)
    overhead = max(int(check_overhead_minutes or 0), 0)
    unit_minutes = budget + overhead
    if cap < MIN_MINUTES:
        raise ValueError(
            f"max_job_minutes must be at least {MIN_MINUTES} minutes, got {max_job_minutes}"
        )
    if unit_minutes + reserve > cap:
        raise ValueError(
            f"one unit costs {unit_minutes} minutes ({budget} budget + {overhead} checks) and a "
            f"{reserve}-minute reserve must also fit max_job_minutes={cap}; raise "
            f"--max-job-minutes or lower --budget-minutes"
        )

    payload_cap = cap - reserve
    units_per_shard = max(1, payload_cap // max(1, unit_minutes))

    units: list[tuple[str, str, int]] = []
    for task_id in tasks:
        for trial in range(repeat):
            for arm in arm_ids:
                units.append((task_id, arm, trial))

    shards: list[dict] = []
    for index in range(0, len(units), units_per_shard):
        chunk = units[index:index + units_per_shard]
        est_minutes = len(chunk) * unit_minutes
        job_minutes = min(cap, max(MIN_MINUTES, est_minutes + reserve))
        shard_id = f"{campaign_id}-{index // units_per_shard:03d}"
        shards.append({
            "shard_id": shard_id,
            "job_id": _job_id(campaign_id, shard_id, chunk),
            "campaign_id": campaign_id,
            "tasks": sorted({unit[0] for unit in chunk}),
            "arms": sorted({unit[1] for unit in chunk}),
            "units": [
                {"task": task_id, "arm": arm, "trial": trial} for task_id, arm, trial in chunk
            ],
            "unit_count": len(chunk),
            "est_minutes": est_minutes,
            "job_minutes": job_minutes,
            "reserve_minutes": reserve,
            "repeat": repeat,
            "budget_minutes": budget,
            "check_overhead_minutes": overhead,
            "unit_minutes": unit_minutes,
        })
    # The plan names itself: every shard carries the digest of the digest-free
    # plan, so a dispatch record can be checked against the plan it claims.
    digest = canonical_plan_sha256(shards)
    for shard in shards:
        shard["plan_sha256"] = digest
    return shards


def plan_summary(plan: Sequence[Mapping[str, Any]]) -> dict:
    """Return the offline totals for a shard plan."""

    shards = list(plan)
    return {
        "shards": len(shards),
        "units": sum(int(shard.get("unit_count") or 0) for shard in shards),
        "est_minutes": sum(int(shard.get("est_minutes") or 0) for shard in shards),
        "job_minutes": sum(int(shard.get("job_minutes") or 0) for shard in shards),
        "max_job_minutes": max((int(shard.get("job_minutes") or 0) for shard in shards), default=0),
    }


def canonical_plan_sha256(plan: Sequence[Mapping[str, Any]]) -> str:
    """Digest a shard plan, so a dispatch record names the exact plan used.

    ``plan_sha256`` is stripped before digesting, so the digest a plan carries
    is the digest of the same plan with that field removed: embedding it never
    changes the value it names.
    """

    material = json.dumps(
        [{key: value for key, value in dict(shard).items() if key != "plan_sha256"}
         for shard in plan],
        sort_keys=True, separators=(",", ":"), default=str)
    return _sha256_text(material)


# --- bootstrap prompt ------------------------------------------------------


def build_bootstrap_prompt(
    shard: Mapping[str, Any],
    *,
    campaign_id: str,
    corpus_ref: str,
    mode: str,
    repo_ref: str = ".",
    judge_model: str | None = None,
) -> str:
    """Build the compact bootstrap prompt for one shard.

    The ``otto calibrate run`` line uses exactly the flags ``cli.py`` defines --
    no invented ``--job`` -- and ships the shard's precise ``(task, arm, trial)``
    units on ``--units`` instead of flattening them into a ``tasks x arms x
    repeat`` expansion the worker would have to reproduce by hand. The result is
    guaranteed to fit the fleet's ``PROMPT_LIMIT_BYTES``; a shard whose prompt
    would not fit raises :class:`ValueError` instead of being truncated.
    """

    shard_id = str(shard.get("shard_id") or campaign_id)
    units = " ".join(
        f"{unit.get('task')}:{unit.get('arm')}:{int(unit.get('trial') or 0)}"
        for unit in shard.get("units") or ())
    budget_minutes = int(shard.get("budget_minutes") or DEFAULT_BUDGET_MINUTES)
    lines = [
        f"Otto calibration shard {shard_id} (job {shard.get('job_id')}, campaign {campaign_id}).",
        f"Window {shard.get('job_minutes')} min, of which {shard.get('reserve_minutes')} is held "
        "back for artifact upload.",
        "",
        "Run the shard exactly like this, then upload $OMP_OUT:",
        f"otto calibrate run --corpus {corpus_ref} --repo {repo_ref} "
        f"--out $OMP_OUT/{shard_id} --mode {mode} "
        f"--budget {budget_minutes * 60} --units {units} --live",
        "",
        "The run writes results.json, the per-trial patches and the blind packets under "
        "$OMP_OUT; checkpoint after every trial and upload as soon as the shard finishes -- "
        "never wait for the full job window.",
    ]
    if judge_model:
        lines.append(
            f"A later judge pass uses the model {judge_model}; it is not part of this shard run.")
    prompt = "\n".join(lines)
    encoded = prompt.encode("utf-8")
    if len(encoded) > PROMPT_LIMIT_BYTES:
        raise ValueError(
            f"bootstrap prompt is {len(encoded)} bytes; the fleet limit is {PROMPT_LIMIT_BYTES}"
        )
    return prompt


# --- dispatch --------------------------------------------------------------


def _fleet_transport() -> tuple[Any, Any]:
    """Import Otto's in-repo fleet transport, lazily and with a clear error."""

    try:
        from deploy.aws.driver.ec2_fleet_transport import (  # noqa: PLC0415 - optional dependency
            Ec2FleetConfig,
            Ec2FleetTransport,
        )
    except Exception as exc:  # ImportError, but also a broken partial install
        raise RuntimeError(
            "live EC2 dispatch needs Otto's in-repo fleet transport "
            "(deploy/aws/driver/ec2_fleet_transport.py), which is not part of the installed "
            "banodoco-otto wheel. Run from an Otto checkout, or pass transport= explicitly; "
            "use dry_run=True (the default) to plan offline."
        ) from exc
    return Ec2FleetConfig, Ec2FleetTransport


def _validate_dispatch_options(workspace: str, tools: str, size: str) -> None:
    if workspace not in ALLOWED_WORKSPACES:
        raise ValueError(f"workspace must be one of {ALLOWED_WORKSPACES}, got {workspace!r}")
    if tools not in ALLOWED_TOOL_MODES:
        raise ValueError(f"tools must be one of {ALLOWED_TOOL_MODES}, got {tools!r}")
    if size not in INSTANCE_TYPES:
        raise ValueError(f"size must be one of {INSTANCE_TYPES}, got {size!r}")


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, sort_keys=True, default=str)
    path.write_text(text + "\n", encoding="utf-8")


def _checkpoint_dir(state_dir: Path | None, campaign_id: str) -> Path:
    base = state_dir if state_dir is not None else Path.cwd() / ".otto-calibration" / "ec2"
    return Path(base) / str(campaign_id)


def _checkpoint_drift(
    previous: Mapping[str, Any],
    *,
    job_id: str,
    plan_sha256: str,
    prompt_sha256: str,
) -> str | None:
    """Describe how a stored checkpoint disagrees with this dispatch, if it does.

    Reusing a checkpoint whose job, plan or prompt has changed would silently
    rejoin two different dispatches, so drift is refused rather than repaired.
    """

    if str(previous.get("job_id") or "") != job_id:
        return "job_id changed"
    if str(previous.get("plan_sha256") or "") != plan_sha256:
        return "plan_sha256 drifted"
    stored_prompt = str(previous.get("prompt_sha256") or "")
    if stored_prompt and stored_prompt != prompt_sha256:
        return "prompt_sha256 drifted"
    return None


def _read_checkpoint(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _is_calibration_host(host: Mapping[str, Any], name: str, *, explicit: bool) -> bool:
    """True only for the named host, or a host explicitly tagged for calibration.

    An unrelated running instance must never be adopted just because it happens
    to be up: with an explicit ``--host-name`` only that name matches, and
    without one only a host whose name or tags declare it a calibration worker.
    """

    host_name = str(host.get("name") or "")
    if explicit:
        return host_name == name
    if host_name == name or host_name.startswith(CALIBRATION_HOST_PREFIX):
        return True
    tags = host.get("tags")
    if isinstance(tags, Mapping):
        lowered = {str(key).lower(): str(value).lower() for key, value in tags.items()}
        return lowered.get("purpose") == "calibration" or lowered.get("role") == "calibration"
    return False


def _pick_host(transport: Any, *, size: str, name: str, explicit: bool = False) -> dict:
    """Return ``{"instance_id": ...}`` for a host that can take this job.

    Only the named host, or (when no name was given) a host that declares itself
    a calibration worker, is eligible; anything else is launched fresh under
    ``name``, which is idempotent, so an uncertain reply still reconciles to one
    host rather than creating a second.
    """

    hosts = transport.list_hosts() or {}
    entries = hosts.get("hosts") if isinstance(hosts, Mapping) else None
    for host in entries or ():
        if not isinstance(host, Mapping):
            continue
        if not _is_calibration_host(host, name, explicit=explicit):
            continue
        state = str(host.get("state") or host.get("status") or "")
        if state not in ("", "running", "active", "ready", "idle"):
            continue
        instance_id = host.get("instance_id")
        if instance_id:
            return {"instance_id": str(instance_id)}
    launched = transport.launch_host(name, size) or {}
    instance_id = launched.get("instance_id") or launched.get("id")
    if not instance_id:
        raise RuntimeError(f"launch of host {name!r} returned no instance id: {launched!r}")
    return {"instance_id": str(instance_id)}


#: Reply states that are real evidence a job is alive on the fleet.
_LIVE_JOB_STATES = ("queued", "submitted", "accepted", "running", "active", "complete",
                    "completed", "done", "failed")


def _has_receipt(reply: Mapping[str, Any], field: str) -> bool:
    """True only when ``reply`` carries real evidence, never an empty container.

    An empty ``messages()`` or ``outputs()`` reply proves nothing: it is what a
    fleet returns for a job it has never heard of, so treating it as evidence
    would silently mark an unsubmitted, uncollected shard as settled.
    """

    listed = reply.get(field)
    if isinstance(listed, (list, tuple, set, dict)) and len(listed) > 0:
        return True
    state = str(reply.get("status") or reply.get("state") or "").lower()
    return state in _LIVE_JOB_STATES


def _reconcile_job(transport: Any, job_id: str) -> dict | None:
    """Ask the fleet whether ``job_id`` already exists, after an uncertain error.

    Only a reply that names this job *and* carries a real receipt (a non-empty
    message list or an explicit job state) counts as reconciled.
    """

    reader = getattr(transport, "messages", None)
    if reader is None:
        return None
    try:
        reply = reader(job_id) or {}
    except Exception:
        return None
    if not isinstance(reply, Mapping):
        return None
    if str(reply.get("job_id") or "") != job_id:
        return None
    if not _has_receipt(reply, "messages"):
        return None
    return dict(reply)


def dispatch_ec2(
    plan: Sequence[Mapping[str, Any]],
    *,
    dry_run: bool = True,
    workspace: str = "home",
    tools: str = "on",
    size: str = "t3.xlarge",
    transport: Any = None,
    state_dir: Path | None = None,
    corpus_ref: str | None = None,
    repo_ref: str = ".",
    mode: str = "dispatch",
    judge_model: str | None = None,
    worker_model: str = DEFAULT_WORKER_MODEL,
    host_name: str | None = None,
) -> dict:
    """Write the shard plan, then (only when asked) launch it on the fleet.

    ``dry_run=True`` is the default and is purely local: it validates the
    options, writes ``plan.json`` plus one ``<shard>.json`` per shard and never
    imports the AWS transport or reads a credential.
    """

    _validate_dispatch_options(workspace, tools, size)
    shards = [dict(shard) for shard in plan]
    if not shards:
        raise ValueError("plan is empty: nothing to dispatch")
    campaign_id = str(shards[0].get("campaign_id") or "cal")
    plan_sha256 = canonical_plan_sha256(shards)
    directory = _checkpoint_dir(state_dir, campaign_id)
    directory.mkdir(parents=True, exist_ok=True)
    corpus_ref = corpus_ref or "."

    briefs: dict[str, str] = {}
    for shard in shards:
        prompt = build_bootstrap_prompt(
            shard,
            campaign_id=campaign_id,
            corpus_ref=corpus_ref,
            mode=mode,
            repo_ref=repo_ref,
            judge_model=judge_model,
        )
        shard["prompt_bytes"] = len(prompt.encode("utf-8"))
        shard["prompt_sha256"] = _sha256_text(prompt)
        briefs[str(shard["shard_id"])] = prompt

    plan_record = {
        "campaign_id": campaign_id,
        "plan_sha256": plan_sha256,
        "dry_run": bool(dry_run),
        "workspace": workspace,
        "tools": tools,
        "size": size,
        "mode": mode,
        "created_at": _utc_now(),
        "summary": plan_summary(shards),
        "shards": shards,
    }
    _write_json(directory / "plan.json", plan_record)

    if dry_run:
        return {
            "dry_run": True,
            "ok": True,
            "campaign_id": campaign_id,
            "plan_sha256": plan_sha256,
            "state_dir": str(directory),
            "plan_path": str(directory / "plan.json"),
            "summary": plan_record["summary"],
            "shards": [
                {
                    "shard_id": shard["shard_id"],
                    "job_id": shard["job_id"],
                    "status": "planned",
                    "job_minutes": shard["job_minutes"],
                    "prompt_bytes": shard["prompt_bytes"],
                    "prompt_sha256": shard["prompt_sha256"],
                }
                for shard in shards
            ],
        }

    if transport is None:
        config_cls, transport_cls = _fleet_transport()
        transport = transport_cls(config_cls.from_env())
    name = host_name or f"{CALIBRATION_HOST_PREFIX}-{campaign_id}"

    results: list[dict] = []
    for shard in shards:
        shard_id = str(shard["shard_id"])
        job_id = str(shard["job_id"])
        checkpoint = directory / f"{shard_id}.json"
        record = {
            "shard_id": shard_id,
            "job_id": job_id,
            "campaign_id": campaign_id,
            "plan_sha256": plan_sha256,
            "job_minutes": shard["job_minutes"],
            "prompt_sha256": _sha256_text(briefs[shard_id]),
            "workspace": workspace,
            "tools": tools,
            "status": "planned",
            "instance_id": None,
            "command_id": None,
            "detail": None,
        }
        previous = _read_checkpoint(checkpoint)
        if previous is not None:
            drift = _checkpoint_drift(
                previous, job_id=job_id, plan_sha256=plan_sha256,
                prompt_sha256=record["prompt_sha256"])
            if drift:
                raise ValueError(
                    f"checkpoint {checkpoint} belongs to a different dispatch "
                    f"({drift}); refusing to reuse it")
            if str(previous.get("status")) in ("submitted", "reconciled"):
                # A retry is idempotent on the job id, so an already-submitted
                record.update({
                    "status": "reconciled",
                    "instance_id": previous.get("instance_id"),
                    "command_id": previous.get("command_id"),
                    "detail": "already submitted by an earlier dispatch",
                })
                _write_json(checkpoint, record)
                results.append(record)
                continue

        # Durable checkpoint *before* launch: an interrupted dispatch leaves a
        # record that a reconcile pass can act on.
        _write_json(checkpoint, record)
        try:
            host = _pick_host(transport, size=size, name=name, explicit=host_name is not None)
            record["instance_id"] = host["instance_id"]
            _write_json(checkpoint, record)
            reply = transport.submit_job(
                instance_id=host["instance_id"],
                prompt=briefs[shard_id],
                model=worker_model,
                minutes=int(shard["job_minutes"]),
                workspace=workspace,
                tools=tools,
                job_id=job_id,
            ) or {}
            record["status"] = "submitted"
            record["command_id"] = reply.get("command_id") or reply.get("id")
            _write_json(checkpoint, record)
        except Exception as exc:  # uncertain reply: reconcile, never guess
            recovered = _reconcile_job(transport, job_id)
            if recovered is not None:
                record["status"] = "reconciled"
                record.update({
                    "command_id": recovered.get("command_id"),
                    "detail": f"reconciled after {type(exc).__name__}: {exc}",
                })
            else:
                # Never report an uncollected shard as a model failure.
                record["status"] = "incomplete"
                record["detail"] = f"{type(exc).__name__}: {exc}"
            _write_json(checkpoint, record)
        results.append(record)

    counts: dict[str, int] = {}
    for record in results:
        counts[record["status"]] = counts.get(record["status"], 0) + 1
    summary = {
        "dry_run": False,
        "campaign_id": campaign_id,
        "plan_sha256": plan_sha256,
        "state_dir": str(directory),
        "plan_path": str(directory / "plan.json"),
        "counts": counts,
        "shards": results,
        # A live dispatch is only "ok" once every shard's artifacts have been
        # collected; a submitted-but-uncollected shard is not a finished shard.
        "ok": bool(results) and all(record["status"] == "collected" for record in results),
    }
    _write_json(directory / "dispatch.json", summary)
    return summary


#: Fleet job states that mean a job finished successfully.
_JOB_SUCCESS_STATES = ("completed", "complete", "done", "success", "succeeded")

#: Fleet job states that mean a job finished without a usable result.
_JOB_FAILURE_STATES = ("failed", "cancelled", "canceled", "timedout", "timed_out",
                       "undeliverable", "terminated", "error")


def _job_state(value: Any) -> str:
    """Normalise a fleet status token to a reconcile state.

    The result is one of ``completed``/``failed``/``running``/``queued``/
    ``incomplete``. Anything unrecognised is ``incomplete``: a state the fleet
    did not clearly report is never read as a success.
    """

    token = str(value or "").strip().lower().replace(" ", "").replace("-", "_")
    if token in _JOB_SUCCESS_STATES:
        return "completed"
    if token in _JOB_FAILURE_STATES:
        return "failed"
    if token in ("queued", "pending", "submitted", "accepted"):
        return "queued"
    if token in ("running", "active", "in_progress"):
        return "running"
    return "incomplete"


def reconcile_shard(transport: Any, record: Mapping[str, Any]) -> dict:
    """Ask the fleet for one shard's live state; never invents a terminal state.

    A finished job reports ``completed``/``failed``; one still in flight reports
    ``running``/``queued``; anything the fleet cannot confirm is ``incomplete``,
    never silently promoted to a success. The state lands on ``job_state`` so it
    is distinct from the collection ``status`` written by :func:`collect_shard`.
    """

    shard = dict(record)
    job_id = str(shard.get("job_id") or "")
    if not job_id:
        shard["job_state"] = "incomplete"
        return shard
    reply: Any = None
    reader = getattr(transport, "poll_result", None)
    if reader is not None:
        try:
            reply = reader(job_id, shard.get("instance_id"), shard.get("command_id"))
        except Exception as exc:
            shard["job_state"] = "incomplete"
            shard["detail"] = f"{type(exc).__name__}: {exc}"
            return shard
    if not isinstance(reply, Mapping) or not (reply.get("status") or reply.get("state")):
        # A message stream still proves the job is known, but only an explicit
        # state decides whether it finished, so fall back to it before giving up.
        reader = getattr(transport, "messages", None)
        if reader is not None:
            try:
                stream = reader(job_id) or {}
            except Exception as exc:
                stream = {}
                shard.setdefault("detail", f"{type(exc).__name__}: {exc}")
            if isinstance(stream, Mapping) and (stream.get("status") or stream.get("state")):
                reply = stream
    if not isinstance(reply, Mapping):
        reply = {}
    shard["job_state"] = _job_state(reply.get("status") or reply.get("state"))
    return shard


def collect_shard(transport: Any, record: Mapping[str, Any]) -> dict:
    """Read one shard's artifacts, but only after the fleet confirms success.

    A shard is ``collected`` only when its job reached a terminal *success*
    (``completed``/``succeeded``) and ``outputs()`` returned at least one file.
    A failed job is ``failed``; a job still queued/running, or a success that
    produced no files, is ``incomplete``. Nothing else is ever ``collected``.
    """

    shard = reconcile_shard(transport, record)
    state = str(shard.get("job_state") or "incomplete")
    job_id = shard.get("job_id")
    if state == "failed":
        shard["status"] = "failed"
        shard["ok"] = False
        shard.setdefault("detail", "the fleet reported the job failed")
        return shard
    if state != "completed":
        shard["status"] = "incomplete"
        shard["ok"] = False
        shard["detail"] = f"job is {state}; no artifacts collected"
        return shard
    try:
        reply = transport.outputs(job_id) or {}
    except Exception as exc:
        shard["status"] = "incomplete"
        shard["ok"] = False
        shard["detail"] = f"{type(exc).__name__}: {exc}"
        return shard
    shard["outputs"] = dict(reply) if isinstance(reply, Mapping) else {"value": reply}
    if isinstance(reply, Mapping) and _has_receipt(reply, "files"):
        shard["status"] = "collected"
        shard["ok"] = True
    else:
        shard["status"] = "incomplete"
        shard["ok"] = False
        shard["detail"] = "the fleet reported no artifacts for this shard"
    return shard


def collect_campaign(transport: Any, state_dir: Path, campaign_id: str) -> dict:
    """Collect every shard in the frozen plan, never just the ones with checkpoints.

    ``plan.json`` is the source of truth: a planned shard whose checkpoint is
    missing is reported ``incomplete`` (never skipped), and ``ok`` is True only
    when every planned shard collected.
    """

    directory = _checkpoint_dir(state_dir, campaign_id)
    plan = _read_checkpoint(directory / "plan.json") or {}
    planned = plan.get("shards") if isinstance(plan, Mapping) else None
    collected: list[dict] = []
    for shard in planned or ():
        shard_id = str(shard.get("shard_id"))
        record = _read_checkpoint(directory / f"{shard_id}.json")
        if record is None:
            collected.append({
                "shard_id": shard_id,
                "job_id": shard.get("job_id"),
                "campaign_id": campaign_id,
                "job_state": "incomplete",
                "status": "incomplete",
                "ok": False,
                "detail": "no checkpoint: the shard was planned but never dispatched",
            })
            continue
        collected.append(collect_shard(transport, record))
    ok = bool(collected) and all(item.get("status") == "collected" for item in collected)
    return {"campaign_id": campaign_id, "state_dir": str(directory),
            "shards": collected, "ok": ok}


def stage_workspace_upload(source: Path, dest: Path) -> Path:
    """Copy ``source`` beside ``dest`` for upload, refusing symlinked trees."""

    source = Path(source)
    dest = Path(dest)
    if not source.is_dir():
        raise ValueError(f"not a directory: {source}")
    for path in source.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"refusing to upload a symlinked tree: {path}")
    shutil.copytree(source, dest, dirs_exist_ok=True, symlinks=False)
    return dest


def clean_state(state_dir: Path, campaign_id: str) -> None:
    """Remove one campaign's local checkpoints."""

    directory = _checkpoint_dir(Path(state_dir), campaign_id)
    if directory.is_dir():
        shutil.rmtree(directory)


__all__ = [
    "ALLOWED_TOOL_MODES",
    "ALLOWED_WORKSPACES",
    "CALIBRATION_HOST_PREFIX",
    "DEFAULT_BUDGET_MINUTES",
    "DEFAULT_CHECK_OVERHEAD_MINUTES",
    "DEFAULT_MAX_JOB_MINUTES",
    "DEFAULT_RESERVE_MINUTES",
    "DEFAULT_WORKER_MODEL",
    "INSTANCE_TYPES",
    "MAX_MINUTES",
    "MIN_MINUTES",
    "PROMPT_LIMIT_BYTES",
    "build_bootstrap_prompt",
    "canonical_plan_sha256",
    "clean_state",
    "collect_campaign",
    "collect_shard",
    "dispatch_ec2",
    "plan_shards",
    "plan_summary",
    "reconcile_shard",
    "stage_workspace_upload",
]
