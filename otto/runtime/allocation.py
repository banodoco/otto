"""``otto.runtime.allocation`` — billing rails and model allocation as data.

``model-routing.yaml`` says which model a route binds to. This module adds the
*commercial* half of the same decision, in a second workspace-owned sidecar
(``model-allocation.yaml``) plus one small local state file:

* ``rails`` — an approved way to reach a model: ``model``, ``transport``,
  ``executor``, ``billing`` and an optional ``effort``/``use_for``. A rail's
  ``model`` may name an alias from ``model-routing.yaml``, expanded on load.
* ``preferences`` — per route, an ordered list of rail names to try before the
  canonical binding ``model-routing.yaml`` already declares. The canonical
  binding is always the implicit final fallback and is never repeated here.
* state — owner overrides, credit windows and per-billing cooldowns, written
  atomically under a lock file, with UTC timestamps and an injectable ``now``.

The declared schema is::

    name: optional label for this allocation document

    rails:
      rail-name:
        model: alias-or-provider/exact-model-id   # required, non-empty
        transport: cli                            # "native" (default) or "cli"
        executor: agent-cli                       # default "omp"
        billing: subscription-name                # default: executor, else provider
        effort: high                              # optional; inherits the route's
        use_for: One line of intent               # default: ""

    preferences:
      route-name: rail-name,another-rail-name     # ordered; every name must exist

Nothing here names a vendor, a model id, an executor binary or an operator
path: a rail's executor is whatever the workspace declared, and the capability
probe asks ``shutil.which`` about exactly those declared names. The selection
ladder is strict. An explicit ``model=`` pin and an active owner override are
**hard**: they raise :class:`AllocationUnavailableError` rather than quietly
substituting something else. A credit window and a configured preference are
**soft**: an unusable candidate is recorded in ``skipped`` with its reason and
the next candidate is tried. The canonical binding of ``model-routing.yaml``
is the last resort and fails closed. Two active credit windows that both name
one route are a conflict, reported rather than resolved by JSON key order.

Core owns the mechanism; the workspace owns the policy. Standard library only
(Python 3.11+); no YAML package is imported, and the sidecar is read with
:func:`otto.runtime.routing.parse_routing_yaml`.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from otto.runtime.routing import (
    TRANSPORTS,
    find_routing_file,
    model_id_of,
    parse_routing_yaml,
    provider_of,
    resolve_route,
    resolve_routing,
    select_route_name,
)

__all__ = [
    "DEFAULT_FILENAME",
    "ENV_VAR",
    "STATE_ENV_VAR",
    "TOP_LEVEL_KEYS",
    "RAIL_FIELDS",
    "DEFAULT_EXECUTOR",
    "DEFAULT_TRANSPORT",
    "DEFAULT_COOLDOWN_HOURS",
    "STATE_VERSION",
    "ENVELOPE_VERSION",
    "OUTCOME_VERSION",
    "UNKNOWN_MODEL",
    "is_unknown_identity",
    "STATE_KINDS",
    "TIME_FORMAT",
    "AllocationError",
    "AllocationStateError",
    "AllocationUnavailableError",
    "TargetCapabilities",
    "detect_capabilities",
    "models_match",
    "parse_duration",
    "utcnow",
    "format_time",
    "parse_time",
    "default_state_path",
    "load_state",
    "set_override",
    "set_window",
    "pause_billing",
    "resume_billing",
    "clear_state",
    "normalize_allocation",
    "find_allocation_file",
    "load_allocation",
    "scope_key",
    "select_route",
    "decision_digest",
    "record_outcome",
    "collect_outcome",
    "status_report",
    "format_status_table",
    "main",
]

#: The sidecar every consumer looks for beside the routing file.
DEFAULT_FILENAME = "model-allocation.yaml"

#: The environment variable that names an explicit allocation file.
ENV_VAR = "OTTO_MODEL_ALLOCATION"

#: The environment variable that names an explicit state file.
STATE_ENV_VAR = "OTTO_ROUTING_STATE"

#: The keys an allocation document may carry at the top level.
TOP_LEVEL_KEYS = ("name", "rails", "preferences")

#: The fields a rail entry may carry; ``model`` is required.
RAIL_FIELDS = ("model", "transport", "executor", "billing", "effort", "use_for")

#: The transport and executor a rail gets when it declares neither.
DEFAULT_TRANSPORT = "native"
DEFAULT_EXECUTOR = "omp"

#: The default cooldown a billed rail takes after a quota refusal or a
#: model mismatch.
DEFAULT_COOLDOWN_HOURS = 6.0

#: The schema version written to, and required of, the local state file.
STATE_VERSION = 1

#: The integer version the frozen admission envelope carries (MA-C §2, Rule
#: P3). The envelope PR #568 shipped without the key is version 1 by
#: convention; a reader refuses a version it does not know rather than guessing.
ENVELOPE_VERSION = 1

#: The schema version of one outcome record (MA-C §6, Rule O1).
OUTCOME_VERSION = 1

#: The contract's sentinel for a run that reported no model (MA-C provenance
#: split): ``observed_model`` is recorded as this literal when an executor names
#: none. An identity of ``"unknown"`` names no concrete model, so — exactly like
#: a missing observation — it is the unknown identity Rule O1 never pauses on
#: and never a substitution against the requested model (case N12).
UNKNOWN_MODEL = "unknown"

#: The kinds :func:`clear_state` understands.
STATE_KINDS = ("override", "window", "cooldown")

#: The exact timestamp format every state value is written in.
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

#: The duration units :func:`parse_duration` accepts, in seconds.
_DURATION_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}

#: One duration: a number, an optional unit letter, no sign and no space inside.
_DURATION = re.compile(r"^(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>[smhdwSMHDW]?)$")

#: The characters no name or value in either file may carry.
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")

#: A trailing date stamp a provider appends to an already-versioned model id.
_DATE_SUFFIX = re.compile(r"[-_.](?:\d{6,}|\d{4}[-_]\d{2}[-_]\d{2})$")


# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #
class AllocationError(ValueError):
    """An allocation document, target or request cannot be honoured."""


class AllocationStateError(AllocationError):
    """The local state file is malformed; nothing is silently discarded."""


class AllocationUnavailableError(AllocationError):
    """A hard pin — an explicit model or an owner override — is unusable."""


# --------------------------------------------------------------------------- #
# Time
# --------------------------------------------------------------------------- #
def utcnow() -> datetime:
    """The current instant, timezone-aware and in UTC."""
    return datetime.now(timezone.utc)


def _utc(moment: datetime) -> datetime:
    """``moment`` in UTC, to whole seconds; a naive value reads as UTC."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).replace(microsecond=0)


def format_time(moment: datetime) -> str:
    """One timestamp in the single format every state value uses."""
    return _utc(moment).strftime(TIME_FORMAT)


def parse_time(text) -> datetime:
    """One ISO-8601 timestamp as a timezone-aware UTC :class:`datetime`."""
    if isinstance(text, datetime):
        return _utc(text)
    if not isinstance(text, str) or not text.strip():
        raise AllocationError(f"expected an ISO-8601 UTC timestamp, got {text!r}")
    try:
        return _utc(datetime.fromisoformat(text.strip().replace("Z", "+00:00")))
    except ValueError as exc:
        raise AllocationError(f"invalid timestamp {text!r}: {exc}") from exc


def parse_duration(text) -> timedelta:
    """``30m``, ``2h``, ``1d``, ``90s`` or a bare number of seconds."""
    if isinstance(text, timedelta):
        return text
    if not isinstance(text, str):
        raise AllocationError(f"expected a duration such as '30m', got {text!r}")
    match = _DURATION.match(text.strip())
    if match is None:
        raise AllocationError(
            f"invalid duration {text!r}: use a number and an optional unit "
            f"({', '.join(sorted(_DURATION_UNITS))})")
    unit = (match.group("unit") or "s").lower()
    return timedelta(seconds=float(match.group("value")) * _DURATION_UNITS[unit])


def _expiry(*, now: datetime, duration=None, until=None) -> str | None:
    """The deadline for a ``duration``/``until`` pair, or ``None`` for never."""
    if duration is not None and until is not None:
        raise AllocationError("pass either duration= or until=, not both")
    if duration is not None:
        return format_time(now + parse_duration(duration))
    if until is not None:
        return format_time(parse_time(until))
    return None


def _required_expiry(*, now: datetime, duration=None, until=None, where: str) -> str:
    """As :func:`_expiry`, but with no "never" answer."""
    deadline = _expiry(now=now, duration=duration, until=until)
    if deadline is None:
        raise AllocationError(f"{where} needs duration= or until=")
    return deadline


def _expired(entry: Mapping, *, field: str, now: datetime) -> bool:
    """True when ``entry`` carries a ``field`` deadline that ``now`` has reached."""
    deadline = entry.get(field)
    if not deadline:
        return False
    return now >= parse_time(deadline)


def _active(entry, *, field: str, now: datetime) -> dict | None:
    """``entry`` when it is present and unexpired, else ``None``."""
    if entry is None or _expired(entry, field=field, now=now):
        return None
    return entry


# --------------------------------------------------------------------------- #
# Names and values
# --------------------------------------------------------------------------- #
def _text(value, *, where: str, allow_empty: bool = False) -> str:
    """One non-empty, control-character-free string."""
    if value is None or value == "":
        if allow_empty:
            return ""
        raise AllocationError(f"{where} must be a non-empty string")
    if not isinstance(value, str):
        raise AllocationError(f"{where} must be a string")
    text = value.strip()
    if not text:
        if allow_empty:
            return ""
        raise AllocationError(f"{where} must be a non-empty string")
    found = _CONTROL.search(text)
    if found is not None:
        raise AllocationError(
            f"{where} must not contain the control character {found.group()!r}")
    return text


def _mapping(value, *, where: str) -> Mapping:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise AllocationError(f"{where} must be a mapping of keys to values")
    return value


# --------------------------------------------------------------------------- #
# The allocation sidecar
# --------------------------------------------------------------------------- #
def _rail_entry(where: str, entry, *, aliases: Mapping) -> dict:
    """Validate and normalize one ``rails.<name>`` entry.

    ``billing`` defaults to the executor's own name when the rail leaves the
    native executor behind, and otherwise to the model's provider — the same
    key a cooldown is filed under either way.
    """
    if not isinstance(entry, Mapping):
        raise AllocationError(f"{where} must be a mapping of fields")
    unknown = sorted(set(entry) - set(RAIL_FIELDS))
    if unknown:
        raise AllocationError(
            f"{where}: unknown field(s) {', '.join(unknown)}; "
            f"expected {', '.join(RAIL_FIELDS)}")
    model = _text(entry.get("model"), where=f"{where}.model")
    if model in aliases:
        model = _text(aliases[model], where=f"aliases.{model}")
    transport = entry.get("transport", DEFAULT_TRANSPORT)
    if transport not in TRANSPORTS:
        raise AllocationError(
            f"{where}.transport must be one of {', '.join(TRANSPORTS)}")
    executor = _text(entry.get("executor", DEFAULT_EXECUTOR), where=f"{where}.executor")
    billing = entry.get("billing")
    if billing is None:
        billing = executor if executor != DEFAULT_EXECUTOR else provider_of(model)
    effort = entry.get("effort")
    if effort is not None:
        effort = _text(effort, where=f"{where}.effort")
    use_for = entry.get("use_for", "")
    if not isinstance(use_for, str):
        raise AllocationError(f"{where}.use_for must be a string")
    return {
        "model": model,
        "transport": transport,
        "executor": executor,
        "billing": _text(billing, where=f"{where}.billing"),
        "effort": effort,
        "use_for": use_for.strip(),
    }


def normalize_allocation(data, *, path=None, sha256: str | None = None,
                         routing=None) -> dict:
    """Validate a parsed allocation document and normalize every rail.

    Returns ``{name, path, sha256, rails, preferences}``, with every rail's
    ``model`` already expanded through ``routing``'s aliases and every
    preference list turned into a tuple of rail names. Every name a preference
    list mentions must be a rail in the same document, and a rail named twice
    in one list is refused rather than deduplicated. When ``routing`` is
    supplied, every route a preference list keys on must be a route that
    document defines: a misspelled route is a refusal here, not a rail that
    silently never fires.
    """
    if not isinstance(data, Mapping):
        raise AllocationError("allocation configuration must be a mapping")
    unknown = sorted(set(data) - set(TOP_LEVEL_KEYS))
    if unknown:
        raise AllocationError(
            f"unknown top-level key(s) {', '.join(unknown)}; "
            f"expected {', '.join(TOP_LEVEL_KEYS)}")

    name = data.get("name")
    if name is not None:
        name = _text(name, where="name")
    elif path is not None:
        name = Path(path).stem

    table = parse_routing_yaml(routing) if isinstance(routing, str) else routing
    aliases = (table or {}).get("aliases") or {}
    raw_rails = _mapping(data.get("rails"), where="rails")
    if not raw_rails:
        raise AllocationError("allocation configuration defines no rails")
    rails = {_text(str(rail), where="rail name"): _rail_entry(f"rails.{rail}", entry,
                                                              aliases=aliases)
             for rail, entry in raw_rails.items()}

    preferences = {}
    for route, value in _mapping(data.get("preferences"), where="preferences").items():
        route = _text(str(route), where="preferences route name")
        names = [part.strip() for part in str(value).split(",")]
        if not names or any(not part for part in names):
            raise AllocationError(
                f"preferences.{route} must be a comma-separated list of rail names")
        missing = sorted({part for part in names if part not in rails})
        if missing:
            raise AllocationError(
                f"preferences.{route} names unknown rail(s) {', '.join(missing)}; "
                f"available rails: {', '.join(sorted(rails))}")
        if len(set(names)) != len(names):
            raise AllocationError(f"preferences.{route} names a rail twice: {value!r}")
        preferences[route] = tuple(names)

    routes = _routes_of(table)
    if routes is not None:
        unknown = sorted(route for route in preferences if route not in routes)
        if unknown:
            raise AllocationError(
                f"preferences names unknown route(s) {', '.join(unknown)}; "
                f"available routes: {', '.join(sorted(routes))}")

    return {
        "name": name,
        "path": str(path) if path is not None else None,
        "sha256": sha256,
        "rails": rails,
        "preferences": preferences,
    }


def _is_normalized_allocation(value) -> bool:
    """True when ``value`` is already a normalized allocation document."""
    if not isinstance(value, Mapping) or not {"rails", "preferences"} <= set(value):
        return False
    if {"path", "sha256"} - set(value):
        return False
    rails = value["rails"]
    return isinstance(rails, Mapping) and all(
        isinstance(rail, Mapping) and {"transport", "executor", "billing"} <= set(rail)
        for rail in rails.values())


def _allocation_table(value, *, path=None, routing=None, routing_path=None,
                      workspace=None, env=None) -> dict | None:
    """Normalize an in-memory allocation value, or load the sidecar."""
    if value is None:
        return load_allocation(path=path, routing=routing, routing_path=routing_path,
                               workspace=workspace, env=env)
    if isinstance(value, str):
        return normalize_allocation(parse_routing_yaml(value), routing=routing)
    if isinstance(value, Mapping):
        if _is_normalized_allocation(value):
            return value
        return normalize_allocation(value, routing=routing)
    raise AllocationError("allocation must be a mapping, YAML text or None")


def _routes_of(routing) -> Mapping | None:
    """The route table a supplied ``routing`` names, or ``None`` when it cannot.

    ``routing`` may be an already-normalized document, a raw mapping or YAML
    text — the same three shapes every other entry point accepts — so a caller
    that passes any of them gets the same cross-check. A value that names no
    routes at all yields ``None``, which reads as "nothing to check against".
    """
    if routing is None:
        return None
    if isinstance(routing, str):
        routing = parse_routing_yaml(routing)
    if isinstance(routing, Mapping):
        return routing.get("routes")
    return None


def _routing_path_of(routing, routing_path) -> str | None:
    """The routing file a sidecar should sit beside, if one is known."""
    if routing_path is not None:
        return str(routing_path)
    if isinstance(routing, Mapping) and routing.get("path"):
        return str(routing["path"])
    return None


def find_allocation_file(*, path=None, routing_path=None, workspace=None,
                         env=None) -> Path | None:
    """The first allocation sidecar that exists, in precedence order.

    Explicit ``path`` → ``OTTO_MODEL_ALLOCATION`` → ``model-allocation.yaml``
    beside the routing file → ``<workspace>/model-allocation.yaml``. A
    ``path`` or environment variable that names a file which is not there is a
    refusal: ``None`` is returned and no lower-precedence source stands in for
    it. The sidecar is optional everywhere; a workspace without one is normal.
    """
    environ = os.environ if env is None else env
    if path is not None:
        explicit = Path(path)
        return explicit if explicit.is_file() else None
    from_env = environ.get(ENV_VAR)
    if from_env:
        named = Path(from_env)
        return named if named.is_file() else None
    if routing_path is not None:
        beside = Path(routing_path).parent / DEFAULT_FILENAME
        return beside if beside.is_file() else None
    if workspace is not None:
        candidate = Path(workspace) / DEFAULT_FILENAME
        if candidate.is_file():
            return candidate
    found = find_routing_file(workspace=workspace, env=env)
    if found is not None:
        beside = found.parent / DEFAULT_FILENAME
        if beside.is_file():
            return beside
    return None


def load_allocation(path=None, *, routing=None, routing_path=None, workspace=None,
                    env=None) -> dict | None:
    """Load and normalize the allocation sidecar, or ``None`` when absent.

    ``routing`` supplies the alias table a rail's ``model`` may name. The
    sidecar is optional: no file, or a named file that is not there, gives
    ``None`` rather than an error.
    """
    found = find_allocation_file(path=path, routing_path=_routing_path_of(routing, routing_path),
                                 workspace=workspace, env=env)
    if found is None:
        return None
    raw = found.read_bytes()
    return normalize_allocation(parse_routing_yaml(raw.decode("utf-8")), path=found,
                                sha256=hashlib.sha256(raw).hexdigest(), routing=routing)


def scope_key(routing=None, *, path=None, workspace=None) -> str:
    """The state scope one routing document owns: its path, else ``default``."""
    if isinstance(routing, Mapping) and routing.get("path"):
        return str(routing["path"])
    if path is not None:
        return str(path)
    if workspace is not None:
        candidate = Path(workspace) / "model-routing.yaml"
        return str(candidate)
    return "default"


# --------------------------------------------------------------------------- #
# Local state
# --------------------------------------------------------------------------- #
def default_state_path(*, env=None) -> Path:
    """``$OTTO_ROUTING_STATE``, else the operator's local state file."""
    environ = os.environ if env is None else env
    named = environ.get(STATE_ENV_VAR)
    if named:
        return Path(named)
    return Path.home() / ".local" / "state" / "otto-routing" / "state.json"


def _empty_state() -> dict:
    """The state of a workspace that has never set one."""
    return {"version": STATE_VERSION, "scopes": {}, "cooldowns": {}}


def _state_mapping(value, *, where: str) -> Mapping:
    if not isinstance(value, Mapping):
        raise AllocationStateError(f"{where} must be a JSON object")
    return value


def _state_fields(entry, *, where: str, allowed: tuple[str, ...]) -> Mapping:
    mapping = _state_mapping(entry, where=where)
    unknown = sorted(set(mapping) - set(allowed))
    if unknown:
        raise AllocationStateError(
            f"{where}: unknown key(s) {', '.join(unknown)}; expected {', '.join(allowed)}")
    return mapping


def _state_text(value, *, where: str, allow_empty: bool = False) -> str:
    try:
        return _text(value, where=where, allow_empty=allow_empty)
    except AllocationError as exc:
        raise AllocationStateError(str(exc)) from exc


def _state_time(value, *, where: str, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value.strip():
        raise AllocationStateError(f"{where} must be an ISO-8601 UTC timestamp")
    try:
        return format_time(parse_time(value))
    except AllocationError as exc:
        raise AllocationStateError(str(exc)) from exc


def _override_entry(entry, *, where: str) -> dict:
    """Validate and normalize one stored override (workspace- or project-wide)."""
    entry = _state_fields(entry, where=where,
                          allowed=("target", "expires_at", "reason", "source", "set_at"))
    return {
        "target": _state_text(entry.get("target"), where=f"{where}.target"),
        "expires_at": _state_time(entry.get("expires_at"), where=f"{where}.expires_at",
                                  optional=True),
        "reason": _state_text(entry.get("reason", ""), where=f"{where}.reason",
                              allow_empty=True),
        "source": _state_text(entry.get("source", "owner"), where=f"{where}.source"),
        "set_at": _state_time(entry.get("set_at"), where=f"{where}.set_at"),
    }


#: The outcome actions that pause a rail; the others are pure reports (MA-C Rule O1).
_COOLING_ACTIONS = ("cooldown", "cooldown_mismatch")

#: Every action a folded outcome may carry (MA-C Rule O1).
_OUTCOME_ACTIONS = ("cooldown", "cooldown_mismatch", "ok", "unknown")

#: The stored fields of one folded fleet-job outcome (MA-C Rule O2). The
#: outcome record's own keys plus ``recorded_at``; no other key is accepted, so
#: a hand-edited ledger cannot smuggle a field the reader would act on.
_COLLECTED_FIELDS = ("version", "action", "billing", "reason", "until",
                     "observed", "requested", "source", "recorded_at")


def _collected_entry(entry, *, where: str) -> dict:
    """Validate and normalize one collected fleet-job record (Rule O2)."""
    entry = _state_fields(entry, where=where, allowed=_COLLECTED_FIELDS)
    version = entry.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version != OUTCOME_VERSION:
        raise AllocationStateError(f"{where}.version must be {OUTCOME_VERSION}")
    action = _state_text(entry.get("action"), where=f"{where}.action")
    if action not in _OUTCOME_ACTIONS:
        raise AllocationStateError(
            f"{where}.action must be one of {', '.join(_OUTCOME_ACTIONS)}, not {action!r}")
    record = {
        "version": version,
        "action": action,
        "billing": _state_text(entry.get("billing"), where=f"{where}.billing"),
        "recorded_at": _state_time(entry.get("recorded_at"), where=f"{where}.recorded_at"),
        "source": _state_text(entry.get("source", ""), where=f"{where}.source",
                              allow_empty=True),
    }
    for key in ("reason", "observed", "requested"):
        if key in entry:
            record[key] = _state_text(entry[key], where=f"{where}.{key}", allow_empty=True)
    if "until" in entry:
        record["until"] = _state_time(entry["until"], where=f"{where}.until")
    return record


def _normalize_state(data, *, where: str = "state") -> dict:
    """Validate one state document, or raise :class:`AllocationStateError`.

    Every field is checked here rather than at read time, so a hand-edited
    file that carries a bad timestamp, an unknown key or a window with no
    routes is reported instead of half-honoured. A legacy ``scopes.*.
    project_overrides`` block is refused outright: project/lane/owner pins now
    live in the routing file's centralized ``overrides:`` table, and silently
    ignoring a state pin would drop an owner's override.
    """
    if not isinstance(data, Mapping):
        raise AllocationStateError(f"{where}: state must be a JSON object")
    _state_fields(data, where=where, allowed=("version", "scopes", "cooldowns", "collected"))
    version = data.get("version", STATE_VERSION)
    if version != STATE_VERSION:
        raise AllocationStateError(
            f"{where}: state version {version!r} is not {STATE_VERSION}")

    scopes = {}
    for key, scope in _state_mapping(data.get("scopes", {}), where=f"{where}.scopes").items():
        spot = f"{where}.scopes.{key}"
        scope = _state_fields(scope, where=spot,
                              allowed=("overrides", "windows", "project_overrides"))
        legacy = _state_mapping(scope.get("project_overrides", {}),
                                where=f"{spot}.project_overrides")
        if legacy:
            raise AllocationStateError(
                f"{spot}.project_overrides carries {len(legacy)} legacy project pin(s); "
                "project, lane and owner pins now live in the routing file's "
                "centralized `overrides:` table — move each entry to "
                "model-routing.yaml and delete this block")
        overrides = {
            str(route): _override_entry(entry, where=f"{spot}.overrides.{route}")
            for route, entry in _state_mapping(scope.get("overrides", {}),
                                               where=f"{spot}.overrides").items()
        }
        windows = {}
        for name, entry in _state_mapping(scope.get("windows", {}),
                                          where=f"{spot}.windows").items():
            here = f"{spot}.windows.{name}"
            entry = _state_fields(entry, where=here,
                                  allowed=("routes", "until", "reason", "set_at"))
            routes = _state_mapping(entry.get("routes"), where=f"{here}.routes")
            if not routes:
                raise AllocationStateError(f"{here}.routes must name at least one route")
            windows[str(name)] = {
                "routes": {str(route): _state_text(target, where=f"{here}.routes.{route}")
                           for route, target in routes.items()},
                "until": _state_time(entry.get("until"), where=f"{here}.until"),
                "reason": _state_text(entry.get("reason", ""), where=f"{here}.reason",
                                      allow_empty=True),
                "set_at": _state_time(entry.get("set_at"), where=f"{here}.set_at"),
            }
        scopes[str(key)] = {"overrides": overrides, "windows": windows}

    cooldowns = {}
    for billing, entry in _state_mapping(data.get("cooldowns", {}),
                                         where=f"{where}.cooldowns").items():
        here = f"{where}.cooldowns.{billing}"
        entry = _state_fields(entry, where=here, allowed=("until", "reason", "set_at"))
        cooldowns[str(billing)] = {
            "until": _state_time(entry.get("until"), where=f"{here}.until"),
            "reason": _state_text(entry.get("reason", ""), where=f"{here}.reason",
                                  allow_empty=True),
            "set_at": _state_time(entry.get("set_at"), where=f"{here}.set_at"),
        }

    collected = {}
    for job, entry in _state_mapping(data.get("collected", {}),
                                     where=f"{where}.collected").items():
        collected[str(job)] = _collected_entry(entry, where=f"{where}.collected.{job}")

    state = {"version": STATE_VERSION, "scopes": scopes, "cooldowns": cooldowns}
    # Additive (MA-C legacy rule): a workspace that has folded in no fleet job
    # keeps exactly the shape it had before MA-5, so the pinned empty-state
    # reader is unchanged. ``collected`` appears only once a job ID is recorded.
    if collected:
        state["collected"] = collected
    return state


def _state_file(state_path=None, env=None) -> Path:
    return Path(state_path) if state_path is not None else default_state_path(env=env)


def _read_state(path: Path) -> dict:
    """The state at ``path``; a missing file is the clean empty state."""
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return _empty_state()
    except OSError as exc:
        raise AllocationStateError(f"cannot read {path}: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise AllocationStateError(f"{path}: invalid JSON: {exc}") from exc
    return _normalize_state(data, where=str(path))


def _write_state(path: Path, state: dict) -> None:
    """Write ``state`` through a same-directory temporary file and rename.

    Any I/O failure — an unwritable or read-only parent, a full disk — is
    wrapped as :class:`AllocationStateError` (MA-C Rule O5), so a failed write
    surfaces as a distinct error and never passes as an applied cooldown.
    """
    temporary: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                             prefix=path.name + ".", suffix=".tmp",
                                             delete=False)
        temporary = Path(handle.name)
        with handle:
            json.dump(state, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException as exc:
        if temporary is not None:
            with contextlib.suppress(OSError):
                temporary.unlink()
        if isinstance(exc, OSError):
            raise AllocationStateError(f"cannot write {path}: {exc}") from exc
        raise


def _update(*, state_path=None, env=None, mutate: Callable[[dict], object]):
    """Read-modify-write the state file under an exclusive lock.

    A failed lock, read or write surfaces as :class:`AllocationStateError`
    (Rule O5), never as a raw ``OSError`` and never as an applied cooldown.
    """
    path = _state_file(state_path, env)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = path.with_name(path.name + ".lock")
        with open(lock, "a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                state = _read_state(path)
                result = mutate(state)
                _write_state(path, state)
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError as exc:
        raise AllocationStateError(f"cannot update {path}: {exc}") from exc
    return result


def load_state(*, state_path=None, env=None) -> dict:
    """The workspace's local allocation state.

    A missing file is the clean empty state; a malformed or invalid one raises
    :class:`AllocationStateError`, because falling back to empty state would
    silently drop an owner's override.
    """
    return _read_state(_state_file(state_path, env))


def _scope_name(scope) -> str:
    if scope is None:
        return "default"
    return _text(str(scope), where="scope")


def _scope_of(state: dict, scope) -> dict:
    """The scope bucket for ``scope``, created empty on first use."""
    key = _scope_name(scope)
    found = state["scopes"].get(key)
    if found is None:
        found = {"overrides": {}, "windows": {}}
        state["scopes"][key] = found
    return found


def set_override(route, target, *, duration=None, until=None, reason="", scope=None,
                 state_path=None, env=None, now=None) -> dict:
    """Pin ``route`` to ``target`` (a rail name, alias or model id).

    Without ``duration`` or ``until`` the override is permanent until cleared.
    The pin is workspace-scoped only: a project, lane or owner pin belongs in
    the routing file's centralized ``overrides:`` table, not here.
    """
    moment = utcnow() if now is None else _utc(now)
    name = _text(str(route), where="route")
    entry = {
        "target": _text(str(target), where="override target"),
        "expires_at": _expiry(now=moment, duration=duration, until=until),
        "reason": _text(reason, where="reason", allow_empty=True),
        "source": "owner",
        "set_at": format_time(moment),
    }

    def mutate(state: dict) -> dict:
        _scope_of(state, scope)["overrides"][name] = entry
        return dict(entry)

    return _update(state_path=state_path, env=env, mutate=mutate)


def set_window(name, routes, *, until, reason="", scope=None, state_path=None,
               env=None, now=None) -> dict:
    """Declare a credit window that prefers ``target`` for each named route.

    ``routes`` maps route name → rail name, alias or model id. ``until`` is
    required: a window with no end would be an override in disguise.
    """
    moment = utcnow() if now is None else _utc(now)
    window = _text(str(name), where="window name")
    if not isinstance(routes, Mapping) or not routes:
        raise AllocationError("a credit window needs routes as {route: target}")
    pinned = {_text(str(route), where="window route"): _text(str(target), where=f"routes.{route}")
              for route, target in routes.items()}
    entry = {
        "routes": pinned,
        "until": format_time(parse_time(until)),
        "reason": _text(reason, where="reason", allow_empty=True),
        "set_at": format_time(moment),
    }

    def mutate(state: dict) -> dict:
        _scope_of(state, scope)["windows"][window] = entry
        return dict(entry)

    return _update(state_path=state_path, env=env, mutate=mutate)


def pause_billing(billing, *, duration=None, until=None, reason="", state_path=None,
                  env=None, now=None) -> dict:
    """Stop choosing ``billing`` until ``duration``/``until`` has passed."""
    moment = utcnow() if now is None else _utc(now)
    name = _text(str(billing), where="billing")
    entry = {
        "until": _required_expiry(now=moment, duration=duration, until=until,
                                  where=f"pause_billing({name!r})"),
        "reason": _text(reason, where="reason", allow_empty=True),
        "set_at": format_time(moment),
    }

    def mutate(state: dict) -> dict:
        state["cooldowns"][name] = entry
        return dict(entry)

    return _update(state_path=state_path, env=env, mutate=mutate)


def resume_billing(billing, *, state_path=None, env=None) -> bool:
    """Clear one billing cooldown; ``True`` when one was there to clear."""
    name = _text(str(billing), where="billing")

    def mutate(state: dict) -> bool:
        return state["cooldowns"].pop(name, None) is not None

    return _update(state_path=state_path, env=env, mutate=mutate)


def clear_state(kind: str, key: str, *, scope=None, state_path=None, env=None) -> bool:
    """Remove one workspace override, window or cooldown; ``True`` when it was there."""
    if kind not in STATE_KINDS:
        raise AllocationError(
            f"unknown state kind {kind!r}; expected {', '.join(STATE_KINDS)}")
    name = _text(str(key), where="key")

    def mutate(state: dict) -> bool:
        if kind == "cooldown":
            return state["cooldowns"].pop(name, None) is not None
        bucket = _scope_of(state, scope)
        return bucket["overrides" if kind == "override" else "windows"].pop(name, None) is not None

    return _update(state_path=state_path, env=env, mutate=mutate)


# --------------------------------------------------------------------------- #
# Capabilities
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class TargetCapabilities:
    """What one target can actually run: executor names and transports."""

    target: str = "local"
    executors: frozenset[str] = frozenset({DEFAULT_EXECUTOR})
    supported_transports: frozenset[str] = frozenset(TRANSPORTS)

    def supports(self, *, executor: str, transport: str) -> str | None:
        """``None`` when this target runs that executor/transport, else why not."""
        if transport not in self.supported_transports:
            return f"transport {transport!r} is not supported on {self.target!r}"
        if executor not in self.executors:
            return f"executor {executor!r} is not available on {self.target!r}"
        return None


def detect_capabilities(target: str = "local", *, executors_to_probe=(),
                        which=None, supported_executors=None) -> TargetCapabilities:
    """Probe what ``target`` offers, using only the names a caller supplies.

    ``"local"`` always has the native executor and whatever CLI executors the
    caller asks about and ``which`` finds — the names come from the workspace's
    own rails, so no executor binary is named here. ``supported_executors``,
    when given, is the set of executors the caller can actually *deliver* to
    (its own adapter registry): an installed CLI with no adapter is reported as
    unavailable rather than offered, so a frozen decision can never name a
    rail nothing can run. Every other target is a managed worker: the native
    executor and the native transport only. ``which`` defaults to
    :func:`shutil.which`, resolved as the probe runs.
    """
    name = str(target)
    which = shutil.which if which is None else which
    if name != "local":
        return TargetCapabilities(name, frozenset({DEFAULT_EXECUTOR}), frozenset({"native"}))
    allowed = None if supported_executors is None \
        else frozenset(str(item) for item in supported_executors) | {DEFAULT_EXECUTOR}
    executors = {DEFAULT_EXECUTOR}
    executors.update(probe for probe in executors_to_probe
                     if probe and probe != DEFAULT_EXECUTOR and which(probe)
                     and (allowed is None or probe in allowed))
    return TargetCapabilities(name, frozenset(executors), frozenset(TRANSPORTS))


def _probe_executors(allocation) -> frozenset[str]:
    """The CLI executors the workspace's rails name, for a capability probe."""
    if not allocation:
        return frozenset()
    return frozenset(rail.get("executor") for rail in allocation["rails"].values()
                     if rail.get("transport") == "cli" and rail.get("executor"))


# --------------------------------------------------------------------------- #
# Selection
# --------------------------------------------------------------------------- #
def _resolve_target(name: str, *, routing: Mapping, allocation, strict: bool) -> dict:
    """One target string as ``{model, transport, executor, billing, effort}``.

    A rail wins over an alias, which wins over a route name; with
    ``strict=True`` an unknown name is an error rather than a bare model id.
    """
    rails = (allocation or {}).get("rails") or {}
    aliases = (routing or {}).get("aliases") or {}
    routes = (routing or {}).get("routes") or {}
    if name in rails:
        rail = rails[name]
        model = rail["model"]
        if model in aliases:
            model = aliases[model]
        return _target(name, "rail", model, transport=rail["transport"],
                       executor=rail["executor"], billing=rail["billing"],
                       effort=rail.get("effort"))
    if name in aliases:
        return _target(name, "alias", aliases[name])
    if name in routes:
        entry = routes[name]
        return _target(name, "route", entry["model"],
                       transport=entry.get("transport", DEFAULT_TRANSPORT))
    if strict:
        known = sorted(set(rails) | set(aliases) | set(routes))
        raise AllocationError(
            f"unknown target {name!r}; known rails, aliases and routes: {', '.join(known)}")
    return _target(name, "model", name)


def _target(name: str, kind: str, model: str, *, transport: str = DEFAULT_TRANSPORT,
            executor: str = DEFAULT_EXECUTOR, billing: str | None = None,
            effort: str | None = None) -> dict:
    """One resolved target, with its provider and model id derived."""
    return {
        "name": name,
        "kind": kind,
        "model": model,
        "provider": provider_of(model),
        "model_id": model_id_of(model),
        "transport": transport,
        "executor": executor,
        "billing": billing if billing is not None else provider_of(model),
        "effort": effort,
    }


def _unusable(target: Mapping, *, capabilities: TargetCapabilities, cooldowns: Mapping,
              now: datetime) -> str | None:
    """Why ``target`` cannot be chosen right now, or ``None`` when it can."""
    reason = capabilities.supports(executor=target["executor"], transport=target["transport"])
    if reason:
        return reason
    cooldown = cooldowns.get(target["billing"])
    if cooldown is not None and not _expired(cooldown, field="until", now=now):
        return f"billing {target['billing']!r} is paused until {cooldown['until']}"
    return None


def _skip(target: Mapping, reason: str, *, rail: str | None = None) -> dict:
    """One recorded reason a soft candidate was passed over."""
    return {"rail": rail or target["name"], "billing": target["billing"],
            "executor": target["executor"], "reason": reason}


def _freeze_overrides(logical_name: Mapping, canonical_name: Mapping) -> list[dict]:
    """The matched centralized-override name(s), selector and expiry to freeze.

    The shared resolver is consulted once for the ``canonical`` binding a
    decision renders and once for the ``logical`` route allocation selects rails
    for; both may match, so their entries are merged by name. Only the name,
    selector, value and ``expires_at`` are frozen: a permit is checked against
    these, never re-selected from the table.
    """
    frozen: dict[str, dict] = {}
    for result in (logical_name, canonical_name):
        for entry in result.get("overrides") or ():
            frozen[entry["name"]] = {
                "name": entry["name"],
                "selector": entry["selector"],
                "value": entry["value"],
                "route": entry["route"],
                "expires_at": entry["expires_at"],
            }
    return [frozen[name] for name in sorted(frozen)]


def _envelope(canonical: Mapping, target: Mapping, *, route: str, source: str, chosen: str,
              routing: Mapping, allocation, capabilities: TargetCapabilities,
              skipped: list[dict], reason: str = "", expires_at: str | None = None,
              overrides: list[dict] | None = None) -> dict:
    """The decision a caller sees: the route's own policy plus the chosen reach.

    ``binding`` carries exactly the ten keys :func:`otto.runtime.routing.resolve_route`
    returns: the canonical binding's role and policy flags, with the model,
    provider, model id, transport and effort of the chosen candidate.
    """
    binding = {
        **canonical,
        "model": target["model"],
        "provider": target["provider"],
        "model_id": target["model_id"],
        "transport": target["transport"],
        "effort": target["effort"] or canonical["effort"],
    }
    return {
        "binding": binding,
        "selection": {
            "version": ENVELOPE_VERSION,
            "route": route,
            "source": source,
            "chosen": chosen,
            "executor": target["executor"],
            "billing": target["billing"],
            "target": capabilities.target,
            "skipped": [dict(item) for item in skipped],
            "reason": reason,
            "overrides": [dict(item) for item in (overrides or ())],
            "expires_at": expires_at,
            "routing_sha256": routing.get("sha256"),
            "allocation_sha256": allocation.get("sha256") if allocation else None,
        },
    }


def decision_digest(binding, selection) -> str:
    """The canonical digest over one frozen decision (MA-C Rule P4).

    ``routing_sha256``/``allocation_sha256`` hash the *source documents*, so
    they cannot detect a tampered *decision*: only a digest over the frozen
    ``binding`` and ``selection`` can. This is the one canonicaliser the permit
    minter and the permit verifier share, so both compute identical bytes.
    ``sort_keys``/``separators`` fix key order and whitespace, ``ensure_ascii``
    is pinned ``False`` (the repo mixes both, and non-ASCII ``reason``/
    ``use_for`` text would otherwise yield different digests), and the encoding
    is UTF-8.
    """
    payload = json.dumps({"binding": binding, "selection": selection},
                         sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def select_route(route=None, *, role=None, model=None, routing=None, routing_path=None,
                 allocation=None, allocation_path=None, workspace=None, env=None,
                 state_path=None, capabilities=None, supported_executors=None,
                 target="local", project=None, projects=(), lane=None, owner=None,
                 now=None) -> dict:
    """Choose the rail a route should run on, and say why.

    The ladder is: an explicit ``model=`` pin, an active workspace override, an
    active credit window, the configured ``preferences`` rails in order, and
    finally the canonical binding ``model-routing.yaml`` declares. The first two
    are hard — an unusable pin or override raises rather than quietly
    substituting — while a window or preference is skipped, with its reason
    recorded, and the next candidate is tried. ``supported_executors``, when
    supplied, is the executors this host can actually deliver to; a rail naming
    anything else is treated as unavailable. Policy the routing file declares
    (``role``, ``delegate_to``, ``read_only``, ``independent``, ``use_for``)
    always survives onto the returned binding.

    The centralized ``overrides:`` table is consulted through the shared
    :func:`otto.runtime.routing.select_route_name` resolver, once for the
    ``canonical`` binding and once for the ``logical`` route allocation selects
    rails for — preserving allocation's own separate rail-selection semantics
    while both honour the same pin table. ``projects``, ``lane`` and ``owner``
    are the selectors a caller may supply; ``project`` is a single-project
    shorthand for ``projects``. An explicit ``model=`` pin bypasses the selector
    ladder entirely.
    """
    table = resolve_routing(routing=routing, path=routing_path, workspace=workspace, env=env)
    role = "worker" if role is None else role
    if project is not None:
        projects = tuple(projects) + (str(project),)
    selector = {"projects": tuple(projects), "lane": lane, "owner": owner}
    canonical_name = select_route_name(table, route=route, role=role, model=model,
                                       now=now, **selector)
    # ``canonical`` is the *route's* own binding (its role, flags and intent); an
    # explicit ``model`` pin is applied on top by ``decide``/``_resolve_target``
    # as the chosen target, so a pinned model never erases the route's policy.
    canonical_route = canonical_name["route"] if canonical_name["route"] is not None else route
    canonical = resolve_route(canonical_route or table["default_route"], role=role,
                              routing=table, path=routing_path, workspace=workspace, env=env)
    logical_name = select_route_name(table, role=role, now=now, **selector)
    logical = str(route or logical_name["route"] or table["default_route"])

    allocation_table = _allocation_table(allocation, path=allocation_path, routing=table,
                                         routing_path=routing_path, workspace=workspace,
                                         env=env)
    moment = utcnow() if now is None else _utc(now)
    state = load_state(state_path=state_path, env=env)
    scope = scope_key(table)
    scoped = state["scopes"].get(scope) or {"overrides": {}, "windows": {}}
    cooldowns = state["cooldowns"]
    caps = capabilities if capabilities is not None else detect_capabilities(
        target, executors_to_probe=_probe_executors(allocation_table),
        supported_executors=supported_executors)
    override_freeze = _freeze_overrides(logical_name, canonical_name)

    def decide(pinned, *, source, chosen, reason="", expires_at=None, skipped=()):
        return _envelope(canonical, pinned, route=logical, source=source, chosen=chosen,
                         routing=table, allocation=allocation_table,
                         capabilities=caps, skipped=list(skipped), reason=reason,
                         expires_at=expires_at, overrides=override_freeze)

    # 1. An explicit one-shot pin: hard, and never silently substituted.
    if model is not None and str(model).strip():
        pinned = _resolve_target(str(model).strip(), routing=table,
                                 allocation=allocation_table, strict=False)
        blocked = _unusable(pinned, capabilities=caps, cooldowns=cooldowns, now=moment)
        if blocked:
            raise AllocationUnavailableError(
                f"explicit model {str(model).strip()!r} is unusable: {blocked}")
        return decide(pinned, source="explicit", chosen=pinned["name"])

    # 2. An active workspace override: hard, and never silently substituted.
    override = _active(scoped["overrides"].get(logical), field="expires_at", now=moment)
    if override is not None:
        pinned = _resolve_target(str(override["target"]), routing=table,
                                 allocation=allocation_table, strict=False)
        blocked = _unusable(pinned, capabilities=caps, cooldowns=cooldowns, now=moment)
        if blocked:
            raise AllocationUnavailableError(
                f"owner override for {logical!r} names {override['target']!r}, "
                f"which is unusable: {blocked}")
        return decide(pinned, source="owner_override", chosen=str(override["target"]),
                      reason=override["reason"], expires_at=override["expires_at"])

    skipped: list[dict] = []

    # 4. An active credit window: soft, but a real conflict is reported.
    windows = [(name, entry) for name, entry in scoped["windows"].items()
               if logical in entry["routes"]
               and not _expired(entry, field="until", now=moment)]
    if len(windows) > 1:
        raise AllocationError(
            f"credit window conflict for route {logical!r}: "
            f"{', '.join(sorted(name for name, _ in windows))} are all active")
    if windows:
        name, entry = windows[0]
        target_name = str(entry["routes"][logical])
        pinned = _resolve_target(target_name, routing=table, allocation=allocation_table,
                                 strict=True)
        blocked = _unusable(pinned, capabilities=caps, cooldowns=cooldowns, now=moment)
        if blocked is None:
            return decide(pinned, source="credit_window", chosen=target_name,
                          reason=entry["reason"], expires_at=entry["until"])
        skipped.append(_skip(pinned, f"credit window {name!r}: {blocked}", rail=target_name))

    # 5. The configured preference rails, in the order the workspace declared.
    rails = (allocation_table or {}).get("rails") or {}
    preferred = (allocation_table or {}).get("preferences", {}).get(logical, ())
    for rail_name in preferred:
        rail = rails[rail_name]
        pinned = _target(rail_name, "rail", rail["model"], transport=rail["transport"],
                         executor=rail["executor"], billing=rail["billing"],
                         effort=rail.get("effort"))
        blocked = _unusable(pinned, capabilities=caps, cooldowns=cooldowns, now=moment)
        if blocked:
            skipped.append(_skip(pinned, blocked, rail=rail_name))
            continue
        return decide(pinned, source="configured_preference", chosen=rail_name,
                      skipped=skipped)

    # 6. The canonical binding: the last resort, and it fails closed.
    pinned = _target("canonical", "canonical", canonical["model"],
                     transport=canonical["transport"], executor=DEFAULT_EXECUTOR,
                     billing=canonical["provider"], effort=canonical["effort"])
    blocked = _unusable(pinned, capabilities=caps, cooldowns=cooldowns, now=moment)
    if blocked:
        raise AllocationUnavailableError(
            f"no allocation is available for route {logical!r}: "
            f"the canonical binding is unusable ({blocked})")
    return decide(pinned, source="canonical", chosen="canonical", skipped=skipped)


# --------------------------------------------------------------------------- #
# Outcomes
# --------------------------------------------------------------------------- #
def _without_date(segment: str) -> str:
    """``segment`` with any trailing date stamp removed; never emptied."""
    trimmed = segment
    while True:
        shorter = _DATE_SUFFIX.sub("", trimmed)
        if not shorter or shorter == trimmed:
            return trimmed
        trimmed = shorter


def _model_segments(model) -> tuple[str, ...]:
    """A model id as its dotted path, provider prefix and date stamp removed."""
    body = model_id_of(str(model)).lower()
    return tuple(_without_date(segment) for segment in body.split("."))


def models_match(requested, observed) -> bool:
    """True when two model ids name the same model.

    A dotted provider/team prefix and a trailing date stamp are ignored, so
    ``provider/team.name-1``, ``name-1`` and ``name-1-20260101`` all agree,
    while a different version or name — ``name-2``, ``name-1-2`` — does not.
    An empty id says nothing, so it matches rather than accuses.
    """
    left, right = _model_segments(requested), _model_segments(observed)
    if not left[-1] or not right[-1]:
        return True
    if left == right:
        return True
    shorter, longer = (left, right) if len(left) <= len(right) else (right, left)
    return longer[-len(shorter):] == shorter


def is_unknown_identity(observed) -> bool:
    """Whether a reported model identity is absent or the ``"unknown"`` sentinel.

    Rule O1 / case N12: an unknown identity — no observation at all, or the
    contract's ``"unknown"`` sentinel — names no concrete model, so it cools
    nothing and is never a substitution. Compared case-insensitively after
    stripping, so a run that reports ``"Unknown"`` is still unknown, not a
    divergent model.
    """
    if observed is None:
        return True
    text = str(observed).strip()
    return not text or text.casefold() == UNKNOWN_MODEL


def _decision_parts(decision) -> tuple[str, str]:
    """``(billing, requested_model)`` from a decision or a bare outcome dict."""
    if not isinstance(decision, Mapping):
        raise AllocationError("an outcome needs a decision mapping")
    if "selection" in decision:
        selection = _mapping(decision.get("selection"), where="decision.selection")
        binding = _mapping(decision.get("binding"), where="decision.binding")
        billing = selection.get("billing")
        requested = binding.get("model")
    else:
        billing = decision.get("billing")
        requested = decision.get("requested_model") or decision.get("model")
    name = _text(billing, where="decision billing")
    return name, ("" if requested is None else str(requested))


def _classification_parts(classification) -> tuple[bool, str | None, str]:
    """``(quota_exhausted, observed_model, source)`` from a trusted classification.

    A classification is the *trusted adapter's* own reading of captured
    executor output (Rule O4); Otto never derives one from free text. ``None``
    is a job no adapter classified, which cools nothing.
    """
    if classification is None:
        return False, None, ""
    if not isinstance(classification, Mapping):
        raise AllocationError("a classification must be a mapping")
    quota = classification.get("quota_exhausted", False)
    if not isinstance(quota, bool):
        raise AllocationError("classification.quota_exhausted must be a boolean")
    observed = classification.get("observed_model")
    if observed is not None and not isinstance(observed, str):
        raise AllocationError("classification.observed_model must be a string or null")
    source = classification.get("source") or ""
    return quota, observed, str(source)


def _pause_into(state: dict, rail: str, *, reason: str, cooldown_hours: float,
                moment: datetime) -> dict:
    """Apply one cooldown to ``state`` in place and return its entry (Rule O1).

    The in-memory twin of :func:`pause_billing`: it writes the same entry, but
    into a state a caller's :func:`_update` already holds, so an outcome that
    both cools a rail and records a job ID is one locked write, not two.
    """
    entry = {
        "until": _required_expiry(now=moment, duration=timedelta(hours=cooldown_hours),
                                 until=None, where=f"outcome({rail!r})"),
        "reason": _text(reason, where="reason", allow_empty=True),
        "set_at": format_time(moment),
    }
    state["cooldowns"][rail] = entry
    return entry


def _classify_outcome(requested: str, *, quota_exhausted: bool,
                      observed_model) -> tuple[str, dict]:
    """The outcome action and its non-state fields, touching no state (Rule O1).

    Only a *confirmed* exhaustion or a *confirmed* substitution pauses a rail; a
    missing observation — or the contract's ``"unknown"`` sentinel — is an
    unknown identity that cools nothing (Rule O1, case N12).
    """
    if quota_exhausted:
        return "cooldown", {}
    if is_unknown_identity(observed_model):
        return "unknown", {}
    observed = str(observed_model).strip()
    if models_match(requested, observed):
        return "ok", {"observed": observed}
    return "cooldown_mismatch", {"requested": requested, "observed": observed}


def _outcome_record(rail: str, action: str, extra: Mapping) -> dict:
    """One outcome record in the frozen key order (MA-C Rule O1)."""
    return {"version": OUTCOME_VERSION, "action": action, "billing": rail, **extra}


def _fold_outcome(state: dict, rail: str, action: str, extra: Mapping, *,
                  cooldown_hours: float, reason, moment: datetime) -> dict:
    """Apply one already-classified outcome to ``state`` in place; return its record."""
    if action == "cooldown":
        entry = _pause_into(state, rail, reason=reason or "quota_exhausted",
                            cooldown_hours=cooldown_hours, moment=moment)
        return _outcome_record(rail, action,
                               {"reason": entry["reason"], "until": entry["until"]})
    if action == "cooldown_mismatch":
        entry = _pause_into(state, rail, reason=reason or "model_mismatch",
                            cooldown_hours=cooldown_hours, moment=moment)
        return _outcome_record(rail, action, {"requested": extra["requested"],
                                             "observed": extra["observed"],
                                             "until": entry["until"]})
    return _outcome_record(rail, action, extra)


def record_outcome(decision, *, quota_exhausted=False, observed_model=None, state_path=None,
                   env=None, cooldown_hours=DEFAULT_COOLDOWN_HOURS, reason=None,
                   now=None) -> dict:
    """Fold one run's outcome back into the state.

    ``decision`` is a :func:`select_route` result or a
    ``{"billing": ..., "requested_model": ...}`` mapping. A quota refusal, or
    a reported model that is clearly not the one requested, pauses that
    billing rail for ``cooldown_hours``; no reported model at all is
    ``"unknown"`` and pauses nothing, because a missing observation is not
    evidence of a substitution.

    An outcome that pauses nothing touches no disk (Rule O5): no state file is
    created and a read-only state directory is not an error, so reporting a
    plain ``"ok"``/``"unknown"`` is exactly as cheap here as it was before MA-5.
    """
    rail, requested = _decision_parts(decision)
    moment = utcnow() if now is None else _utc(now)
    action, extra = _classify_outcome(requested, quota_exhausted=quota_exhausted,
                                      observed_model=observed_model)
    if action not in _COOLING_ACTIONS:
        return _outcome_record(rail, action, extra)

    def mutate(state: dict) -> dict:
        return _fold_outcome(state, rail, action, extra, cooldown_hours=cooldown_hours,
                             reason=reason, moment=moment)

    return _update(state_path=state_path, env=env, mutate=mutate)


def collect_outcome(job_id, decision, *, classification, state_path=None, env=None,
                    cooldown_hours=DEFAULT_COOLDOWN_HOURS, reason=None, now=None) -> dict:
    """Fold one fleet job's terminal outcome exactly once, reconciled by job ID.

    ``classification`` is the *trusted adapter's* reading of the job's captured
    output — ``{"quota_exhausted": bool, "observed_model": str | None}`` (Rule
    O4). Otto never infers it from free text; a job no adapter classified
    contributes ``observed_model=None`` and cools nothing.

    Idempotent by ``job_id`` (Rule O2): the first collection folds the outcome
    and records the job; a repeated collection returns the *retained* record
    (``"collected": false``), keeps its own ``source``, and never extends or
    re-adds a cooldown. A ``job_id`` that is not a non-empty string is refused
    rather than coerced, so distinct jobs cannot collide under ``"None"``.
    """
    ident = _text(job_id, where="job_id")
    rail, requested = _decision_parts(decision)
    quota, observed, source = _classification_parts(classification)
    moment = utcnow() if now is None else _utc(now)
    action, extra = _classify_outcome(requested, quota_exhausted=quota,
                                      observed_model=observed)

    def mutate(state: dict) -> dict:
        collected = state.setdefault("collected", {})
        retained = collected.get(ident)
        if retained is not None:
            return {**retained, "job_id": ident, "collected": False}
        outcome = _fold_outcome(state, rail, action, extra, cooldown_hours=cooldown_hours,
                                reason=reason, moment=moment)
        stored = {**outcome, "recorded_at": format_time(moment), "source": source}
        collected[ident] = stored
        return {**stored, "job_id": ident, "collected": True}

    return _update(state_path=state_path, env=env, mutate=mutate)


# --------------------------------------------------------------------------- #
# Status
# --------------------------------------------------------------------------- #
def status_report(*, routing=None, routing_path=None, allocation=None, allocation_path=None,
                  workspace=None, env=None, state_path=None, capabilities=None,
                  supported_executors=None, target="local", project=None, projects=(),
                  lane=None, owner=None, now=None) -> dict:
    """Every route's current decision, plus the state that shaped it.

    A route whose canonical binding is unusable is reported as
    ``{"error": ...}`` rather than aborting the report. ``projects``, ``lane``
    and ``owner`` select each route through the centralized ``overrides:`` table
    exactly as :func:`select_route` does, and ``supported_executors`` filters
    the local capability probe exactly as :func:`select_route` does.
    """
    from otto.runtime.routing import active_overrides

    table = resolve_routing(routing=routing, path=routing_path, workspace=workspace, env=env)
    if project is not None:
        projects = tuple(projects) + (str(project),)
    allocation_table = _allocation_table(allocation, path=allocation_path, routing=table,
                                         routing_path=routing_path, workspace=workspace,
                                         env=env)
    moment = utcnow() if now is None else _utc(now)
    state = load_state(state_path=state_path, env=env)
    caps = capabilities if capabilities is not None else detect_capabilities(
        target, executors_to_probe=_probe_executors(allocation_table),
        supported_executors=supported_executors)
    scope = scope_key(table)
    scoped = state["scopes"].get(scope) or {"overrides": {}, "windows": {}}
    overrides = active_overrides(table, now=moment)

    routes = {}
    for name in table["routes"]:
        try:
            routes[name] = select_route(name, routing=table, allocation=allocation_table,
                                        state_path=state_path, env=env,
                                        capabilities=caps, target=caps.target, now=moment,
                                        projects=projects, lane=lane, owner=owner)
        except AllocationError as exc:
            routes[name] = {"error": str(exc)}
    return {
        "target": caps.target,
        "scope": scope,
        "projects": list(projects),
        "lane": lane,
        "owner": owner,
        "capabilities": {"executors": sorted(caps.executors),
                         "transports": sorted(caps.supported_transports)},
        "routing_sha256": table.get("sha256"),
        "allocation_sha256": allocation_table.get("sha256") if allocation_table else None,
        "routes": routes,
        "overrides": {route: dict(entry) for route, entry in scoped["overrides"].items()
                      if not _expired(entry, field="expires_at", now=moment)},
        "active_overrides": overrides["active"],
        "expired_overrides": overrides["expired"],
        "windows": {name: dict(entry) for name, entry in scoped["windows"].items()
                    if not _expired(entry, field="until", now=moment)},
        "cooldowns": {name: dict(entry) for name, entry in state["cooldowns"].items()
                      if not _expired(entry, field="until", now=moment)},
    }


def format_status_table(report: dict) -> str:
    """One compact line per route: chosen model, source, executor, and reason."""
    rows = [("Route", "Selected", "Source", "Executor", "Reason")]
    for name, decision in (report.get("routes") or {}).items():
        if "error" in decision:
            rows.append((str(name), "-", "error", "-", str(decision["error"])))
            continue
        selection = decision["selection"]
        model = str((decision.get("binding") or {}).get("model") or selection["chosen"])
        chosen = str(selection["chosen"])
        selected = model if chosen == "canonical" or chosen == model else f"{chosen} ({model})"
        parts = [str(selection["reason"])] if selection.get("reason") else []
        for skipped in selection.get("skipped") or ():
            parts.append(f"skipped {skipped['rail']}: {skipped['reason']}")
        rows.append((str(name), selected, str(selection["source"]),
                     str(selection["executor"]), "; ".join(parts)))
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
    lines = [" | ".join(cell.ljust(widths[column]) for column, cell in enumerate(row)).rstrip()
             for row in rows]
    lines.insert(1, "-+-".join("-" * width for width in widths))
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m otto.runtime.allocation",
        description="Resolve Otto's model allocation, and show what each route is using.")
    parser.add_argument("command", nargs="?", choices=("status", "select"), default="status",
                        help="what to print (default: status)")
    parser.add_argument("route", nargs="?", help="the route to resolve, for 'select'")
    parser.add_argument("--role", help="the role whose default route to use")
    parser.add_argument("--model", help="an explicit one-shot rail or model pin")
    parser.add_argument("--routing", help="path to a model-routing.yaml")
    parser.add_argument("--allocation", help="path to a model-allocation.yaml")
    parser.add_argument("--state", help="path to the local state file")
    parser.add_argument("--target", default="local",
                        help="target whose capabilities to probe (default: local)")
    parser.add_argument("--project", action="append", default=[], metavar="ID",
                        help="a project the centralized overrides table is selected for")
    parser.add_argument("--lane", default=None, help="a lane the overrides table is selected for")
    parser.add_argument("--owner", default=None, help="an owner the overrides table is selected for")
    parser.add_argument("--json", action="store_true", help="print JSON, not a table")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Print the allocation status, or one route's decision."""
    args = build_parser().parse_args(argv)
    common = {"routing_path": args.routing, "allocation_path": args.allocation,
              "state_path": args.state, "target": args.target,
              "projects": tuple(args.project), "lane": args.lane, "owner": args.owner}
    if args.command == "select":
        if not args.route:
            print("error: select needs a route name", file=sys.stderr)
            return 2
        try:
            decision = select_route(args.route, role=args.role, model=args.model, **common)
        except AllocationError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        selection = decision["selection"]
        print(json.dumps(decision, indent=2) if args.json else
              f"{selection['route']} -> {decision['binding']['model']} "
              f"({selection['source']}, {selection['executor']})")
        return 0
    report = status_report(**common)
    print(json.dumps(report, indent=2) if args.json else format_status_table(report))
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
