"""Durable operation ledger for the AWS worker task driver (AW-3).

One row per operation identity, stored outside any supervised process, so that
intent survives a coordinator restart, a lost reply and a teardown:
"Use one durable operation identity per provider resource and generation.
Store intent before the effect. On a lost response read the provider first."
(``dev/releases/managed-workers/retirement.md``).

Rows are written atomically and never deleted. The retained row is the
retrospective record the checklist asks for: operation ID, private resource ID,
deployment tags, start and stop times and surviving resources.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Mapping, Tuple

from .errors import DriverError
from .model import OperationRecord

VERSION = 1


class OperationLedger:
    """A single-file, one-row-per-operation durable store."""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)

    # -- reads -------------------------------------------------------------
    def get(self, operation_id: str) -> OperationRecord | None:
        """Return the retained row for ``operation_id``, or ``None``."""

        row = self._load().get(str(operation_id))
        return OperationRecord.from_dict(row) if isinstance(row, Mapping) else None

    def rows(self) -> Tuple[OperationRecord, ...]:
        """Return every retained row, ordered by operation ID."""

        data = self._load()
        return tuple(OperationRecord.from_dict(data[key]) for key in sorted(data))

    # -- writes ------------------------------------------------------------
    def put(self, record: OperationRecord) -> OperationRecord:
        """Persist ``record``, replacing the previous row for its operation ID."""

        if not isinstance(record, OperationRecord):
            raise DriverError("ledger rows must be operation records")
        if not record.operation_id:
            raise DriverError("ledger rows require an operation ID")
        document = self._load_document()
        document["operations"][record.operation_id] = record.to_dict()
        self._write(document)
        return record

    # -- storage -----------------------------------------------------------
    def _load(self) -> dict[str, Any]:
        return self._load_document()["operations"]

    def _load_document(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": VERSION, "operations": {}}
        text = self.path.read_text(encoding="utf-8").strip()
        if not text:
            return {"version": VERSION, "operations": {}}
        document = json.loads(text)
        if not isinstance(document, Mapping) or document.get("version") != VERSION:
            raise DriverError(f"unsupported operation ledger at {self.path}")
        operations = document.get("operations")
        if not isinstance(operations, Mapping):
            raise DriverError(f"malformed operation ledger at {self.path}")
        return {"version": VERSION, "operations": dict(operations)}

    def _write(self, document: Mapping[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.path)
