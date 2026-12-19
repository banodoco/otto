"""``otto.runtime.schedules`` — derive the fleet wake slot table from the lane briefs.

Core, workspace-neutral and read-only. The cadence authority is already landed and
already exactly one: :func:`otto.hosts.schedule.plan_schedule` selects exactly one
declared row for an exact ``(role, run, binding_id, generation, session)`` binding
from a caller-supplied ``{"slots": [...]}`` table and refuses any inferred cadence,
timezone or fallback row. The gap this module closes is the table's *provenance*:
every deployment hand-maintains it, so a lane whose brief flips to ``state =
"running"`` is silently unscheduled and a retired lane keeps waking.

The projection is a pure function of the brief bytes. A lane brief is Markdown; it
declares its wake by carrying one fenced block whose info string is
``otto-schedule``::

    ```otto-schedule
    state = "running"                 # any other value: this lane schedules nothing
    role = "orchestrator"
    run = "otto-organisations-2026-12"
    binding_id = "lane:live-improvement-loop/orchestrator"
    generation = 1
    session = "i-0a04cbb936d0732fe"
    timezone = "Europe/London"
    due_minutes = [0, 30]
    scope = "lane:live-improvement-loop"
    resource_policy = "offline-only"
    check_in = "3h"                   # optional; else the caller's declared default
    ```

Four invariants hold, and every one fails closed rather than guessing:

(a) a lane is scheduled **iff** its brief declares exactly ``state = "running"`` —
    a missing block, any other state or a non-string state schedules nothing;
(b) ``schedule = "none"`` is the only opt-out and is honoured verbatim, so a
    running lane may stand itself down in one declared word;
(c) a declaration with no ``check_in`` resolves the caller's ``[orchestration]
    check_in`` default, and never zero or an invented cadence;
(d) the derivation is a pure function of the brief bytes, so two reads of one tree
    produce one table.

A declaration that cannot be read into exactly one valid HB-3 row — unparseable
TOML, a missing or malformed field, a duplicate ``(binding_id, generation)`` — is
*unreadable or ambiguous*, and makes the whole projection empty: no slot is ever
manufactured from a guess. The module authors no schedule, installs nothing, reads
no host and calls no model. Standard library only (Python 3.11+).
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Sequence
from pathlib import Path

SCHEMA_VERSION = "schedules/1"

#: The brief declares its wake in exactly one fenced block with this info string.
BLOCK_INFO = "otto-schedule"

#: The one state whose lane is scheduled; anything else schedules nothing.
RUNNING = "running"

#: The one declared opt-out word, honoured verbatim whatever ``state`` says.
OPT_OUT = "none"

#: HB-3's row fields that the projection requires the brief to declare.
REQUIRED_FIELDS = ("role", "run", "binding_id", "generation", "session",
                   "timezone", "due_minutes", "scope", "resource_policy")

_BLOCK = re.compile(r"^```" + re.escape(BLOCK_INFO) + r"[ \t]*\r?\n(.*?)^```[ \t]*$",
                    re.DOTALL | re.MULTILINE)


def empty_table() -> dict:
    """An empty, well-formed projection — what every unreadable input yields."""
    return {"version": 1, "slots": []}


def _block(text: str) -> str | None:
    """The single ``otto-schedule`` block, or ``None`` when the brief declares none.

    More than one block is an ambiguous declaration, not a first-wins guess.
    """
    blocks = _BLOCK.findall(text or "")
    if not blocks:
        return None
    if len(blocks) != 1:
        raise ValueError("a brief declares at most one otto-schedule block")
    return blocks[0]


def _minutes(value: object) -> list[int]:
    if (not isinstance(value, list) or not value
            or any(type(n) is not int or not 0 <= n < 60 for n in value)
            or len(set(value)) != len(value)):
        raise ValueError("due_minutes must be distinct integers in 0..59")
    return sorted(value)


def _text(data: dict, name: str) -> str:
    value = data.get(name)
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{name} must be a nonempty exact string")
    return value


def _row(source: str, data: dict, default_check_in: str) -> dict:
    """One HB-3 slot row from one parsed declaration, or raise (never guess)."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    timezone = _text(data, "timezone")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown declared timezone {timezone!r}") from exc
    generation = data.get("generation")
    if type(generation) is not int or generation < 1:
        raise ValueError("generation must be an integer >= 1")
    check_in = data.get("check_in", default_check_in)
    if not isinstance(check_in, str) or not check_in.strip() or len(check_in.splitlines()) != 1:
        raise ValueError("check_in must be one nonempty declared line")
    return {
        "source": source,
        **{name: _text(data, name) for name in
           ("role", "run", "binding_id", "session", "scope", "resource_policy")},
        "generation": generation,
        "timezone": timezone,
        "recurrence": "hourly",
        "due_minutes": _minutes(data.get("due_minutes")),
        "check_in": check_in.strip(),
    }


def derive_slots(briefs: Iterable[tuple[str, str]], *, default_check_in: str) -> dict:
    """Derive HB-3's slot table from ``(source, text)`` lane-brief pairs.

    ``default_check_in`` is the workspace's declared ``[orchestration] check_in``
    (for example ``"3h"``); it is used only for a running lane that declares no
    ``check_in`` of its own. The result is ``{"version": 1, "slots": [...]}`` in
    HB-3's existing input shape, deterministically ordered by
    ``(run, role, binding_id, generation, session)``.
    """
    rows: list[dict] = []
    seen: set[tuple[object, object]] = set()
    for source, text in briefs:
        try:
            block = _block(text)
        except ValueError:
            return empty_table()
        if block is None:
            continue
        try:
            data = tomllib.loads(block)
        except Exception:  # noqa: BLE001 — an unreadable declaration is not a guess
            return empty_table()
        if not isinstance(data, dict):
            return empty_table()
        if data.get("schedule") == OPT_OUT:
            continue
        if data.get("state") != RUNNING:
            continue
        try:
            row = _row(str(source), data, default_check_in)
        except ValueError:
            return empty_table()
        key = (row["binding_id"], row["generation"])
        if key in seen:
            # One binding/generation cannot be resolved by silently taking both.
            return empty_table()
        seen.add(key)
        rows.append(row)
    rows.sort(key=lambda row: (row["run"], row["role"], row["binding_id"],
                               row["generation"], row["session"]))
    return {"version": 1, "slots": rows}


def read_briefs(paths: Sequence[Path | str]) -> list[tuple[str, str]]:
    """Read ``(source, text)`` pairs from brief paths; unreadable text is ``None``."""
    pairs: list[tuple[str, str | None]] = []
    for path in paths:
        try:
            pairs.append((str(path), Path(path).read_text(encoding="utf-8")))
        except OSError:
            pairs.append((str(path), None))
    return pairs


def derive_from_paths(paths: Sequence[Path | str], *, default_check_in: str) -> dict:
    """``derive_slots`` over brief paths; a brief that cannot be read is unreadable."""
    briefs = read_briefs(paths)
    if any(text is None for _, text in briefs):
        return empty_table()
    return derive_slots([(source, text) for source, text in briefs],
                        default_check_in=default_check_in)
