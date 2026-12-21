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


def default_jobs_path(*, env: Mapping[str, str] | None = None) -> Path:
    """``$OTTO_AWS_JOBS_FILE``, else the operator's local store."""

    environ = os.environ if env is None else env
    named = environ.get(JOBS_ENV_VAR)
    if named:
        return Path(named)
    return Path.home() / ".local" / "state" / "otto-aws" / "jobs.json"


@dataclass(frozen=True)
class JobRecord:
    """The one fact resume safety needs about a launched job, and its context."""

    job_id: str
    model: str
    provider: str
    instance_id: str = ""
    workspace: str = ""
    started: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "job_id": self.job_id,
            "model": self.model,
            "provider": self.provider,
            "instance_id": self.instance_id,
            "workspace": self.workspace,
            "started": self.started,
        }

    @classmethod
    def from_dict(cls, row: Mapping[str, Any]) -> "JobRecord":
        return cls(
            job_id=str(row.get("job_id", "")),
            model=str(row.get("model", "")),
            provider=str(row.get("provider", "")),
            instance_id=str(row.get("instance_id", "")),
            workspace=str(row.get("workspace", "")),
            started=str(row.get("started", "")),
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
    "JOBS_ENV_VAR",
    "JobRecord",
    "JobStore",
    "VERSION",
    "default_jobs_path",
]
