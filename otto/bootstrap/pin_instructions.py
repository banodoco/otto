"""Reviewed instructions carried with a workspace pin. Reads are offline and never acknowledge."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import stat
import tempfile
import tomllib

RELATIVE = Path(".otto/pin-instructions.json")
MAX_BYTES = 1200


def validate(text: str) -> str:
    """Bound the entire notice, including the part added by the workspace operator."""
    if (not isinstance(text, str) or len(text.encode()) > MAX_BYTES
            or any(not c.isprintable() and c != "\n" for c in text)
            or "<!-- otto-pin-bump" in text or any(line.lstrip().startswith(("::", "##[")) for line in text.splitlines())):
        raise ValueError(f"pin instructions must be plain text up to {MAX_BYTES} bytes")
    return text.strip()


def read(root: Path) -> dict | None:
    file = root / RELATIVE
    try:
        if not stat.S_ISREG(file.lstat().st_mode) or file.parent.is_symlink():
            raise ValueError("refusing a linked or non-regular pin instruction path")
        with file.open("rb") as stream:
            raw = stream.read(8193)
    except FileNotFoundError:
        return None
    if len(raw) > 8192:
        raise ValueError("oversized pin instruction record")
    try:
        record = json.loads(raw)
    except RecursionError as exc:
        raise ValueError("invalid pin instruction record") from exc
    pin = tomllib.loads((root / "otto.toml").read_text(encoding="utf-8")).get("otto", {})
    if (not isinstance(record, dict) or set(record) != {"commit", "instructions"}
            or not isinstance(record["commit"], str) or not re.fullmatch("[0-9a-f]{40}", record["commit"])
            or not isinstance(pin, dict) or record["commit"] != pin.get("commit")):
        raise ValueError("pin instructions do not match otto.toml")
    text = validate(record.get("instructions"))
    if not text:
        raise ValueError("empty pin instructions")
    # Keep an acknowledgement across ordinary pin bumps that repeat the same guidance.
    return dict(commit=record["commit"], id=hashlib.sha256(text.encode()).hexdigest()[:16], instructions=text)


def _receipt(root: Path, role: str, session: str | None) -> Path:
    state = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    key = json.dumps([str(root.resolve()), role, session or ""]).encode()
    return Path(state) / "otto" / "pin-instructions" / hashlib.sha256(key).hexdigest()


def pending(root: Path, role: str, session: str | None = None) -> dict | None:
    record = read(root)
    if record:
        try:
            if _receipt(root, role, session).read_text(encoding="utf-8").strip() == record["id"]:
                return None
        except (OSError, UnicodeError):
            pass  # A missing receipt never suppresses a notice.
    return record


def acknowledge(root: Path, role: str, session: str | None, notice_id: str) -> None:
    record = read(root)
    if not role.strip() or not record or record["id"] != notice_id:
        raise ValueError("acknowledgement requires a role and the current instruction ID")
    path = _receipt(root, role, session)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    receipt = tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False)
    try:
        with receipt:
            receipt.write(record["id"] + "\n")
        os.replace(receipt.name, path)
    finally:
        Path(receipt.name).unlink(missing_ok=True)


def render(record: dict) -> str:
    return (f"Otto {record['commit'][:12]} · instructions {record['id']}\n"
            f"{record['instructions']}\n"
            "Existing approvals, holds and spending limits still apply.")


def reminder(root: Path, role: str, session: str | None = None) -> str:
    """Keep normal reads available if a local notice is stale or malformed."""
    try:
        record = pending(root, role, session)
    except (OSError, ValueError):
        return "Otto pin instructions unavailable. Check the local notice against otto.toml."
    if not record:
        return ""
    command = ["otto"]
    if root.resolve() != Path.cwd().resolve():
        command.extend(["--root", str(root.resolve())])
    command.extend(["pin-instructions", "--for", role])
    if session:
        command.extend(["--actor-session", session])
    command.extend(["--ack", record["id"]])
    return render(record) + "\nAfter reading, acknowledge locally with " + shlex.join(command)


def remind(root: Path, role: str, session: str | None = None, *, err) -> None:
    """Write the pending pin-instructions reminder through ``err``, when there is one.

    ``otto pulse`` and ``otto wake-role`` both show it before their own work; the
    CLI passes its one emitter here (P3-R1.2b moved the callers into the
    composition root, which may not import the ``cli`` stratum).
    """
    reminder_text = reminder(root, role, session)
    if reminder_text:
        err(reminder_text)
