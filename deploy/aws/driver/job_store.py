"""Local job metadata for the EC2 fleet launcher: resume safety (``#609``).

The fleet function is the authority on a job's identity, but it does not record
which *client family* ran a job, and the two families ``omp-job`` can drive —
an Oh My Pi client and a Codex client — write ``session.jsonl`` in different
formats. A ``--resume-job`` copies the prior job's session file verbatim, so
resuming one family's session under the other is the cross-provider crash this
store exists to refuse before any request leaves the machine.

One row per job id, stored on the operator's own disk, written atomically and
never deleted — the same shape as :class:`deploy.aws.driver.ledger.OperationLedger`.
The store is best-effort local state: it can only speak for jobs this operator
launched, so an unknown job is a warning, never a hard failure.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Tuple

VERSION = 1

#: The environment variable naming the store, for operators with a shared home.
JOBS_ENV_VAR = "OTTO_AWS_JOBS_FILE"

#: Terminal supervisor outcomes persisted in the local job store (``#646``).
TERMINAL_OUTCOMES = frozenset({
    "Success",
    "Failed",
    "Cancelled",
    "TimedOut",
    "Undeliverable",
    "Terminated",
    "Aborted",
    "ParentDisposed",
})

#: Live (non-terminal) provider statuses that keep single-writer custody active.
ACTIVE_PROVIDER_STATES = frozenset({"Pending", "Delayed", "InProgress", "Cancelling"})


def default_jobs_path(*, env: Mapping[str, str] | None = None) -> Path:
    """``$OTTO_AWS_JOBS_FILE``, else the operator's local store."""

    environ = os.environ if env is None else env
    named = environ.get(JOBS_ENV_VAR)
    if named:
        return Path(named)
    return Path.home() / ".local" / "state" / "otto-aws" / "jobs.json"


@dataclass(frozen=True)
class JobRecord:
    """Durable supervisor record for one launched job: resume safety + recovery (``#609``, ``#646``)."""

    job_id: str
    model: str
    provider: str
    instance_id: str = ""
    workspace: str = ""
    started: str = ""
    command_id: str = ""
    task_id: str = ""
    writer_id: str = ""
    deadline_epoch: int | None = None
    remaining_budget_s: float | None = None
    first_tool_output_at: str = ""
    actual_model: str = ""
    checkpoint_ref: str = ""
    checkpoint_at: str = ""
    log_ref: str = ""
    terminal_status: str = ""
    terminal_reason: str = ""
    terminal_at: str = ""
    upload_failed: bool = False

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "job_id": self.job_id,
            "model": self.model,
            "provider": self.provider,
            "instance_id": self.instance_id,
            "workspace": self.workspace,
            "started": self.started,
        }
        for key, value in (
            ("command_id", self.command_id),
            ("task_id", self.task_id),
            ("writer_id", self.writer_id),
            ("deadline_epoch", self.deadline_epoch),
            ("remaining_budget_s", self.remaining_budget_s),
            ("first_tool_output_at", self.first_tool_output_at),
            ("actual_model", self.actual_model),
            ("checkpoint_ref", self.checkpoint_ref),
            ("checkpoint_at", self.checkpoint_at),
            ("log_ref", self.log_ref),
            ("terminal_status", self.terminal_status),
            ("terminal_reason", self.terminal_reason),
            ("terminal_at", self.terminal_at),
        ):
            if value not in ("", None):
                out[key] = value
        if self.upload_failed:
            out["upload_failed"] = True
        return out

    @classmethod
    def from_dict(cls, row: Mapping[str, Any]) -> "JobRecord":
        raw_deadline = row.get("deadline_epoch")
        raw_budget = row.get("remaining_budget_s")
        return cls(
            job_id=str(row.get("job_id", "")),
            model=str(row.get("model", "")),
            provider=str(row.get("provider", "")),
            instance_id=str(row.get("instance_id", "")),
            workspace=str(row.get("workspace", "")),
            started=str(row.get("started", "")),
            command_id=str(row.get("command_id", "")),
            task_id=str(row.get("task_id", "")),
            writer_id=str(row.get("writer_id", "")),
            deadline_epoch=int(raw_deadline) if raw_deadline is not None else None,
            remaining_budget_s=float(raw_budget) if raw_budget is not None else None,
            first_tool_output_at=str(row.get("first_tool_output_at", "")),
            actual_model=str(row.get("actual_model", "")),
            checkpoint_ref=str(row.get("checkpoint_ref", "")),
            checkpoint_at=str(row.get("checkpoint_at", "")),
            log_ref=str(row.get("log_ref", "")),
            terminal_status=str(row.get("terminal_status", "")),
            terminal_reason=str(row.get("terminal_reason", "")),
            terminal_at=str(row.get("terminal_at", "")),
            upload_failed=bool(row.get("upload_failed", False)),
        )


class JobStore:
    """A single-file, one-row-per-job durable store."""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)

    # -- reads -------------------------------------------------------------
    def get(self, job_id: str) -> JobRecord | None:
        """Return the retained row for ``job_id``, or ``None``."""

        row = self._load().get(str(job_id))
        return JobRecord.from_dict(row) if isinstance(row, Mapping) else None

    def rows(self) -> Tuple[JobRecord, ...]:
        """Return every retained row, ordered by job id."""

        data = self._load()
        return tuple(JobRecord.from_dict(data[key]) for key in sorted(data))

    def for_task(self, task_id: str) -> Tuple[JobRecord, ...]:
        """Return every retained row bound to ``task_id``, oldest first."""

        target = str(task_id or "").strip()
        if not target:
            return ()
        matched = [row for row in self.rows() if row.task_id == target]
        matched.sort(key=lambda r: (r.started, r.job_id))
        return tuple(matched)

    # -- writes ------------------------------------------------------------
    def record(self, record: JobRecord) -> JobRecord:
        """Persist ``record``, replacing the previous row for its job id."""

        if not isinstance(record, JobRecord):
            raise ValueError("job rows must be job records")
        if not record.job_id:
            raise ValueError("job rows require a job id")
        document = self._load_document()
        document["jobs"][record.job_id] = record.to_dict()
        self._write(document)
        return record

    def _require(self, job_id: str) -> JobRecord:
        existing = self.get(job_id)
        if existing is None:
            raise ValueError(f"unknown job id {job_id!r}")
        return existing

    def record_first_output(
        self,
        job_id: str,
        *,
        at: str,
        actual_model: str = "",
        log_ref: str = "",
        remaining_budget_s: float | None = None,
    ) -> JobRecord:
        """Record first real tool output and verify the responding model (``#646``)."""

        current = self._require(job_id)
        if not isinstance(at, str) or not at.strip():
            raise ValueError("first tool output requires a non-empty timestamp")
        model_seen = str(actual_model or "").strip()
        if model_seen and current.model and model_seen != current.model:
            raise ValueError(
                f"model mismatch for job {job_id}: requested {current.model!r}, "
                f"session responded as {model_seen!r}"
            )
        updated = JobRecord(
            **{
                **current.__dict__,
                "first_tool_output_at": current.first_tool_output_at or at.strip(),
                "actual_model": model_seen or current.actual_model,
                "log_ref": str(log_ref).strip() or current.log_ref,
                "remaining_budget_s": (
                    float(remaining_budget_s)
                    if remaining_budget_s is not None
                    else current.remaining_budget_s
                ),
            }
        )
        return self.record(updated)

    def record_checkpoint(
        self,
        job_id: str,
        *,
        checkpoint_ref: str,
        at: str,
        remaining_budget_s: float | None = None,
        log_ref: str = "",
    ) -> JobRecord:
        """Persist a durable pre-proof checkpoint outside the transient session (``#646``)."""

        current = self._require(job_id)
        ref = str(checkpoint_ref or "").strip()
        if not ref:
            raise ValueError("checkpoint_ref must be a non-empty string")
        if not isinstance(at, str) or not at.strip():
            raise ValueError("checkpoint requires a non-empty timestamp")
        updated = JobRecord(
            **{
                **current.__dict__,
                "checkpoint_ref": ref,
                "checkpoint_at": at.strip(),
                "log_ref": str(log_ref).strip() or current.log_ref,
                "remaining_budget_s": (
                    float(remaining_budget_s)
                    if remaining_budget_s is not None
                    else current.remaining_budget_s
                ),
            }
        )
        return self.record(updated)

    def record_terminal(
        self,
        job_id: str,
        *,
        status: str,
        reason: str = "",
        at: str = "",
        upload_failed: bool = False,
        log_ref: str = "",
        remaining_budget_s: float | None = None,
    ) -> JobRecord:
        """Capture a terminal outcome in the supervisor even if worker upload failed (``#646``)."""

        current = self._require(job_id)
        word = str(status or "").strip()
        if word not in TERMINAL_OUTCOMES:
            raise ValueError(f"unsupported terminal status {status!r}")
        if current.terminal_status:
            if current.terminal_status == word:
                return current
            raise ValueError(
                f"job {job_id} already recorded terminal status {current.terminal_status!r}"
            )
        updated = JobRecord(
            **{
                **current.__dict__,
                "terminal_status": word,
                "terminal_reason": str(reason or "").strip(),
                "terminal_at": str(at or "").strip(),
                "upload_failed": bool(upload_failed),
                "log_ref": str(log_ref).strip() or current.log_ref,
                "remaining_budget_s": (
                    float(remaining_budget_s)
                    if remaining_budget_s is not None
                    else current.remaining_budget_s
                ),
            }
        )
        return self.record(updated)

    def reconcile_for_wake(
        self,
        task_id: str,
        *,
        poll_result: Mapping[str, Any] | None = None,
        now_epoch: float | None = None,
        next_writer_id: str = "",
        at: str = "",
    ) -> dict[str, Any]:
        """Reconcile prior attempts for ``task_id`` before a fresh wake launches (``#646``).

        Guarantees at most one active writer per task:
        - Live active job → ``action="wait"``, ``allow_launch=False``.
        - Start-only receipt with no live poll or terminal proof → ``action="unresolved"``,
          ``allow_launch=False`` (never silently relaunches).
        - Terminal ``Success`` → ``action="completed"``, ``allow_launch=False``.
        - Terminal timeout/abort/failure/parent-disposal or elapsed outer supervisor
          deadline → captures terminal state in the store (preserving any durable
          ``checkpoint_ref``) and returns ``action="recover"``, ``allow_launch=True``
          for one writer.
        """

        history = self.for_task(task_id)
        if not history:
            return {
                "task_id": task_id,
                "action": "launch",
                "allow_launch": True,
                "writer_id": next_writer_id,
                "checkpoint_ref": "",
            }
        latest = history[-1]
        if not latest.terminal_status:
            polled_status = str((poll_result or {}).get("status") or "").strip()
            if polled_status in TERMINAL_OUTCOMES:
                polled_reason = str((poll_result or {}).get("reason") or polled_status)
                has_outputs = bool((poll_result or {}).get("outputs") or (poll_result or {}).get("stdout"))
                upload_failed = bool((poll_result or {}).get("upload_failed", polled_status != "Success" and not has_outputs))
                latest = self.record_terminal(
                    latest.job_id,
                    status=polled_status,
                    reason=polled_reason,
                    at=at,
                    upload_failed=upload_failed,
                    log_ref=str((poll_result or {}).get("log_ref") or ""),
                )
            elif (
                now_epoch is not None
                and latest.deadline_epoch is not None
                and float(now_epoch) >= float(latest.deadline_epoch)
            ):
                latest = self.record_terminal(
                    latest.job_id,
                    status="TimedOut",
                    reason="supervisor outer deadline elapsed without terminal worker upload",
                    at=at,
                    upload_failed=True,
                )
            elif polled_status in ACTIVE_PROVIDER_STATES:
                return {
                    "task_id": task_id,
                    "action": "wait",
                    "allow_launch": False,
                    "job_id": latest.job_id,
                    "status": polled_status,
                    "writer_id": latest.writer_id,
                    "checkpoint_ref": latest.checkpoint_ref,
                    "first_tool_output_at": latest.first_tool_output_at,
                }
            else:
                return {
                    "task_id": task_id,
                    "action": "unresolved",
                    "allow_launch": False,
                    "job_id": latest.job_id,
                    "reason": "start-only receipt has no terminal outcome or live poll; inspect before relaunch",
                    "writer_id": latest.writer_id,
                    "checkpoint_ref": latest.checkpoint_ref,
                    "first_tool_output_at": latest.first_tool_output_at,
                }
        if latest.terminal_status == "Success":
            return {
                "task_id": task_id,
                "action": "completed",
                "allow_launch": False,
                "job_id": latest.job_id,
                "terminal_status": "Success",
                "writer_id": latest.writer_id,
                "checkpoint_ref": latest.checkpoint_ref,
            }
        return {
            "task_id": task_id,
            "action": "recover",
            "allow_launch": True,
            "prior_job_id": latest.job_id,
            "terminal_status": latest.terminal_status,
            "terminal_reason": latest.terminal_reason,
            "upload_failed": latest.upload_failed,
            "checkpoint_ref": latest.checkpoint_ref,
            "first_tool_output_at": latest.first_tool_output_at,
            "log_ref": latest.log_ref,
            "writer_id": next_writer_id,
        }

    # -- storage -----------------------------------------------------------
    def _load(self) -> dict[str, Any]:
        return self._load_document()["jobs"]

    def _load_document(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": VERSION, "jobs": {}}
        text = self.path.read_text(encoding="utf-8").strip()
        if not text:
            return {"version": VERSION, "jobs": {}}
        document = json.loads(text)
        if not isinstance(document, Mapping) or document.get("version") != VERSION:
            raise ValueError(f"unsupported job store at {self.path}")
        jobs = document.get("jobs")
        if not isinstance(jobs, Mapping):
            raise ValueError(f"malformed job store at {self.path}")
        return {"version": VERSION, "jobs": dict(jobs)}

    def _write(self, document: Mapping[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.path)


__all__ = [
    "ACTIVE_PROVIDER_STATES",
    "JOBS_ENV_VAR",
    "JobRecord",
    "JobStore",
    "TERMINAL_OUTCOMES",
    "VERSION",
    "default_jobs_path",
]
