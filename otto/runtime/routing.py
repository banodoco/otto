"""``otto.runtime.routing`` — model routing as data, never as code.

One small YAML subset parser and one resolver read a ``model-routing.yaml``
that a workspace (or an operator's agent directory) owns. Routes, aliases,
efforts, transports and the instruction text for each route are **data**: a
caller adds, edits or deletes a route by editing the YAML, and no Python module
changes. Core names no vendor model id, no provider and no workspace path.

The declared schema is::

    default_route: N

    defaults_by_role:
      worker: N
      orchestrator: N
      reviewer: review

    aliases:
      short-name: provider/exact-model-id

    routes:
      N:
        model: provider/exact-model-id   # required, non-empty
        effort: high                     # default: "default"
        transport: native                # "native" or "cli"
        delegate_to: N                   # another route name
        read_only: true                  # default: false
        independent: true                # default: false
        use_for: One line of intent      # default: ""

A route's ``model`` may name an alias, expanded on load. Nothing is validated
lazily: ``default_route``, every ``defaults_by_role`` value and every
``delegate_to`` must name a route in the same document, and one name may not be
both a route and an alias. :data:`REQUIRED_RUBRIC_ROUTES` names the four bands
``otto check`` insists on; any other route may be added to the YAML freely.

Resolution precedence for the file itself is an explicit ``path`` →
``OTTO_MODEL_ROUTING`` → ``<workspace>/model-routing.yaml`` → the operator's
``~/.omp/agent/model-routing.yaml``. An explicit path or environment variable
that is absent fails closed; a workspace without its own file falls through to
the agent directory. Resolution fails closed: an unknown route or a missing
file raises, and no value is silently substituted.

The same module mirrors an OMP agents directory into a ``config.yml``:
``python3 -m otto.runtime.routing sync-omp`` maps every ``@route`` an agent
pins, plus ``task`` and OMP's built-in subagent role aliases (``smol``,
``slow``, ``designer`` — see :data:`OMP_ROLE_ALIASES`), from
``defaults_by_role.worker`` into the ``modelRoles`` block, overridable per role
by an ``omp_roles`` table, and leaves every other key untouched. Because those values become YAML
lines, a route name or value carrying a control character is refused on load, a
pinned rubric band the document omits is refused rather than skipped, a value
that would not read back as itself is written as a quoted scalar instead, a
``modelRoles`` key written quoted — the parent key or a child — is updated in
place instead of a second key being appended, and a file naming ``modelRoles``
or one of its keys twice is refused.

Standard library only (Python 3.11+); no YAML package is imported.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

__all__ = [
    "DEFAULT_FILENAME",
    "ENV_VAR",
    "ROUTE_FIELDS",
    "REQUIRED_RUBRIC_ROUTES",
    "missing_required_routes",
    "TRANSPORTS",
    "TOP_LEVEL_KEYS",
    "OVERRIDE_FIELDS",
    "OVERRIDE_SELECTORS",
    "parse_routing_yaml",
    "parse_utc",
    "normalize_routing",
    "find_routing_file",
    "load_routing",
    "optional_routing",
    "resolve_routing",
    "resolve_route",
    "resolve_model",
    "select_route_name",
    "active_overrides",
    "override_status_lines",
    "provider_of",
    "model_id_of",
    "route_summary_lines",
    "format_routing_table",
    "routing_instructions",
    "sync_omp_config",
    "main",
]

#: The file every consumer looks for inside a workspace.
DEFAULT_FILENAME = "model-routing.yaml"

#: The environment variable that names an explicit routing file.
ENV_VAR = "OTTO_MODEL_ROUTING"

#: The OMP subagent role aliases ``sync_omp_config`` manages (see the note on
#: :data:`TOP_LEVEL_KEYS`). Documented here so a consumer can name them.
OMP_ROLE_ALIASES: tuple[str, ...] = ("smol", "slow", "designer")

#: The optional fields a route entry may carry; ``model`` is required.
ROUTE_FIELDS = ("model", "effort", "transport", "delegate_to", "read_only",
                "independent", "use_for")

#: The four rubric bands ``guidance/settings.md`` names, which every routing
#: document must cover with a route of that name.
REQUIRED_RUBRIC_ROUTES: tuple[str, ...] = ("N", "X", "S", "T")

#: The transports a route may declare.
TRANSPORTS = ("native", "cli")

#: The keys a routing document may carry at the top level. ``overrides`` is the
#: centralized, workspace-owned pin table: a named entry that re-points one
#: route for one ``project``, ``lane`` or ``owner`` selector, optionally until
#: an ``expires_at`` instant.
TOP_LEVEL_KEYS = ("name", "default_route", "defaults_by_role", "aliases", "omp_roles",
                  "routes", "overrides")

#: The optional fields one ``overrides.<name>`` entry may carry.
OVERRIDE_FIELDS = ("route", "project", "lane", "owner", "reason", "expires_at")

#: The three selector fields; exactly one is required per override entry.
OVERRIDE_SELECTORS = ("project", "lane", "owner")

#: OMP's built-in subagent role aliases. ``sync_omp_config`` mirrors each of
#: these into the OMP ``config.yml`` ``modelRoles`` from ``defaults_by_role``,
#: because an OMP subagent named for one of them (``scout``, ``librarian``,
#: ``sonic``, ``reviewer``) is served by its role alias and falls back to OMP's
#: own heavy default when that alias is unset. Pinning them at the cheap worker
#: route keeps a subagent off the expensive default. A routing document may
#: re-point any of them with an ``omp_roles`` table, and a route of the same
#: name still wins outright.

#: Keys that are structure rather than routes; a route may not reuse one.
_RESERVED_ROUTE_NAMES = frozenset(TOP_LEVEL_KEYS) | {"routing_sha256", "managed_profile"}

#: A single YAML mapping key: no spaces, no punctuation that would need quoting.
_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@+-]*$")

#: The control characters no routing value may carry. Every value here is
#: mirrored into a YAML document (the OMP ``config.yml``), so an embedded
#: newline would otherwise add a line of its own to that file.
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")

#: The deepest nesting the plain routing shape needs (``routes.<name>.<field>``).
_MAX_DEPTH = 2

#: The deepest nesting a full routing document needs: ``overrides.<name>.<field>``
#: is one level deeper than a route entry.
_ROUTING_DEPTH = 3

_MISSING = object()


# --------------------------------------------------------------------------- #
# A deliberately small YAML subset
# --------------------------------------------------------------------------- #
def _closing_quote(text: str, quote: str) -> int | None:
    """Index of the closing ``quote`` in ``text`` (which starts with it)."""
    index = 1
    while index < len(text):
        char = text[index]
        if quote == '"' and char == "\\":
            index += 2
            continue
        if char == quote:
            if quote == "'" and text[index + 1:index + 2] == "'":
                index += 2
                continue
            return index
        index += 1
    return None


def _unescape(text: str, line: int) -> str:
    """Resolve the escapes a double-quoted scalar may carry."""
    out = []
    index = 0
    while index < len(text):
        char = text[index]
        if char != "\\":
            out.append(char)
            index += 1
            continue
        escape = text[index + 1:index + 2]
        if escape == "":
            raise ValueError(f"trailing backslash in a quoted scalar at line {line}")
        if escape in ('"', "\\", "/"):
            out.append(escape)
        elif escape == "n":
            out.append("\n")
        elif escape == "t":
            out.append("\t")
        else:
            raise ValueError(f"unsupported escape \\{escape} at line {line}")
        index += 2
    return "".join(out)


def _strip_comment(text: str) -> str:
    """Drop a whole-line comment, or a trailing `` #`` comment on a bare value."""
    if text.lstrip().startswith("#"):
        return ""
    index = text.find(" #")
    return text[:index] if index != -1 else text


def _value_text(text: str) -> str:
    """The value text with any trailing comment removed.

    A quoted value keeps its quotes here — and every ``#`` inside them:
    :func:`_scalar` finds the closing quote first and only then accepts the
    comment that may follow it.
    """
    stripped = text.lstrip()
    if stripped[:1] in ("'", '"'):
        return stripped
    return _strip_comment(stripped).strip()


def _scalar(text: str, line: int) -> object:
    """One scalar: a quoted string, ``true``/``false``, ``null`` or a bare word."""
    value = text.strip()
    if value[:1] in ("'", '"'):
        quote = value[0]
        end = _closing_quote(value, quote)
        if end is None:
            raise ValueError(f"unterminated {quote} scalar at line {line}")
        inner = value[1:end]
        trailing = _strip_comment(value[end + 1:]).strip()
        if trailing:
            raise ValueError(f"unexpected text after a quoted scalar at line {line}: {trailing[:24]!r}")
        return inner.replace("''", "'") if quote == "'" else _unescape(inner, line)
    value = _strip_comment(value).strip()
    if value == "":
        raise ValueError(f"expected a value at line {line}")
    if value in ("true", "True"):
        return True
    if value in ("false", "False"):
        return False
    if value in ("null", "Null", "~"):
        return None
    if value[0] in "[{&*!|>%@":
        raise ValueError(f"unsupported YAML syntax at line {line}: {value[:24]!r}")
    return value


def parse_routing_yaml(text: str, *, max_depth: int = _MAX_DEPTH) -> dict:
    """Parse the routing YAML subset into nested plain dicts.

    Supported: full-line ``#`` comments (including a leading header block),
    blank lines, ``key: value`` mappings of scalars, quoted or bare scalars,
    ``true``/``false`` booleans, and up to ``max_depth`` levels of nesting
    (the routing document's own shape is ``routes.<name>.<field>``, two
    levels). Rejected with :class:`ValueError`: tabs, duplicate keys,
    inconsistent indentation, nesting beyond ``max_depth``, inline flow
    collections and any line that is not a ``key: value`` pair.
    """
    if not isinstance(text, str):
        raise ValueError("routing configuration must be YAML text")
    entries: list[tuple[int, int, str, str]] = []
    for line, raw in enumerate(text.splitlines(), 1):
        if "\t" in raw:
            raise ValueError(f"tab character at line {line}: the routing file uses spaces")
        if raw.strip() == "" or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        body = raw.strip()
        key, colon, rest = body.partition(":")
        if not colon:
            raise ValueError(f"expected 'key: value' at line {line}: {body[:32]!r}")
        key = key.strip()
        if not _KEY.match(key):
            raise ValueError(f"invalid key {key!r} at line {line}")
        entries.append((line, indent, key, _value_text(rest)))

    root: dict = {}
    # [indent, container, the child indent this container established]
    frames: list[list] = [[-1, root, None]]
    for line, indent, key, text in entries:
        while indent <= frames[-1][0]:
            frames.pop()
        parent_indent, parent, step = frames[-1]
        if parent_indent >= 0:
            if step is None:
                frames[-1][2] = indent
            elif indent != step:
                raise ValueError(
                    f"inconsistent indentation at line {line}: expected {step} spaces, found {indent}")
        if key in parent:
            raise ValueError(f"duplicate key {key!r} at line {line}")
        if text == "":
            if len(frames) > max_depth:
                raise ValueError(f"nesting deeper than {max_depth} levels at line {line}")
            child: dict = {}
            parent[key] = child
            frames.append([indent, child, None])
        else:
            parent[key] = _scalar(text, line)
    return root


# --------------------------------------------------------------------------- #
# Normalization
# --------------------------------------------------------------------------- #
def provider_of(model: str) -> str:
    """``vendor/team.model-name`` → ``vendor``; a bare id → ``default``."""
    text = str(model)
    return text.split("/", 1)[0] if "/" in text else "default"


def model_id_of(model: str) -> str:
    """``vendor/team.model-name`` → ``team.model-name``; a bare id is unchanged."""
    text = str(model)
    return text.split("/", 1)[1] if "/" in text else text


def _mapping(value, *, where: str) -> Mapping:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError(f"{where} must be a mapping of keys to values")
    return value


def _plain(value: str, *, where: str) -> str:
    """``value`` with no control character in it, or a ``ValueError``."""
    found = _CONTROL.search(value)
    if found is not None:
        raise ValueError(
            f"{where} must not contain the control character {found.group()!r}: "
            f"{value!r}")
    return value


def _text(value, *, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} must be a non-empty string")
    return _plain(value, where=where).strip()


def parse_utc(text, *, where: str = "expires_at") -> datetime:
    """Parse a UTC ISO-8601 instant, as the allocation state already writes them.

    Accepts ``YYYY-MM-DDTHH:MM:SSZ`` (the canonical form) and a ``+00:00``
    offset; a naive timestamp is read as UTC. Every other shape is refused, so a
    malformed ``expires_at`` in an override entry fails the load closed rather
    than being ignored.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{where} must be a UTC ISO-8601 timestamp")
    body = text.strip()
    if body.endswith("Z"):
        body = body[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(body)
    except ValueError as exc:
        raise ValueError(
            f"{where} must be a UTC ISO-8601 timestamp like 2026-12-19T12:00:00Z: "
            f"{text!r}") from exc
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment.astimezone(timezone.utc)


def _override_entry(name: str, entry, *, aliases: Mapping, routes: Mapping) -> dict:
    """Validate and normalize one ``overrides.<name>`` entry.

    ``route`` is required and must name a route in the same document, and
    exactly one selector (``project``, ``lane`` or ``owner``) must be present.
    ``reason`` and ``expires_at`` are optional; ``expires_at`` must be UTC
    ISO-8601. Duplicate selectors across entries are refused here (not silently
    shadowed), so a hand-edited file cannot smuggle an ambiguous pin.
    """
    where = f"overrides.{name}"
    _plain(name, where=f"override name {name!r}")
    if not isinstance(entry, Mapping):
        raise ValueError(f"{where} must be a mapping of fields")
    unknown = sorted(set(entry) - set(OVERRIDE_FIELDS))
    if unknown:
        raise ValueError(
            f"{where}: unknown field(s) {', '.join(unknown)}; "
            f"expected {', '.join(OVERRIDE_FIELDS)}")
    route = _text(entry.get("route"), where=f"{where}.route")
    if route in aliases:
        route = _text(aliases[route], where=f"aliases.{route}")
    if route not in routes:
        raise ValueError(
            f"{where}.route names unknown route {route!r}; "
            f"available routes: {', '.join(sorted(routes))}")
    present = [field for field in OVERRIDE_SELECTORS if entry.get(field) is not None]
    if len(present) != 1:
        raise ValueError(
            f"{where} must carry exactly one selector of "
            f"{', '.join(OVERRIDE_SELECTORS)}; found "
            f"{', '.join(present) if present else 'none'}")
    selector = present[0]
    value = _text(entry.get(selector), where=f"{where}.{selector}")
    reason = entry.get("reason", "")
    if not isinstance(reason, str):
        raise ValueError(f"{where}.reason must be a string")
    expires_at = entry.get("expires_at")
    if expires_at is not None:
        expires_at = format_utc(parse_utc(expires_at, where=f"{where}.expires_at"))
    return {
        "name": name,
        "route": route,
        "selector": selector,
        "value": value,
        "reason": reason.strip(),
        "expires_at": expires_at,
    }


def format_utc(moment: datetime) -> str:
    """One instant in the canonical ``YYYY-MM-DDTHH:MM:SSZ`` UTC form."""
    return moment.astimezone(timezone.utc).replace(microsecond=0).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def _route_entry(route: str, entry, *, aliases: Mapping) -> dict:
    """Validate and normalize one ``routes.<name>`` entry.

    A ``model`` that names an alias is expanded here, so no consumer ever sees
    a nickname where it expects a model id. The route's own name is checked for
    control characters too: it is written into the mirrored OMP config.
    """
    _plain(route, where=f"route name {route!r}")
    if not isinstance(entry, Mapping):
        raise ValueError(f"routes.{route} must be a mapping of fields")
    unknown = sorted(set(entry) - set(ROUTE_FIELDS) - {"role", "provider", "model_id"})
    if unknown:
        raise ValueError(
            f"routes.{route}: unknown field(s) {', '.join(unknown)}; "
            f"expected {', '.join(ROUTE_FIELDS)}")
    model = _text(entry.get("model"), where=f"routes.{route}.model")
    if model in aliases:
        model = _text(aliases[model], where=f"aliases.{model}")
    effort = _text(entry.get("effort", "default"), where=f"routes.{route}.effort")
    transport = entry.get("transport", "native")
    if transport not in TRANSPORTS:
        raise ValueError(
            f"routes.{route}.transport must be one of {', '.join(TRANSPORTS)}")
    delegate_to = entry.get("delegate_to")
    if delegate_to is not None:
        delegate_to = _text(delegate_to, where=f"routes.{route}.delegate_to")
    for flag in ("read_only", "independent"):
        if not isinstance(entry.get(flag, False), bool):
            raise ValueError(f"routes.{route}.{flag} must be true or false")
    use_for = entry.get("use_for", "")
    if not isinstance(use_for, str):
        raise ValueError(f"routes.{route}.use_for must be a string")
    return {
        "role": route,
        "model": model,
        "provider": provider_of(model),
        "model_id": model_id_of(model),
        "effort": effort,
        "transport": transport,
        "delegate_to": delegate_to,
        "read_only": bool(entry.get("read_only", False)),
        "independent": bool(entry.get("independent", False)),
        "use_for": use_for.strip(),
    }


def normalize_routing(data, *, path=None, sha256: str | None = None) -> dict:
    """Validate a parsed routing document and normalize every entry.

    Returns ``{name, path, sha256, default_route, defaults_by_role, aliases,
    omp_roles, routes, overrides}``. Every route entry carries ``{role, model,
    provider, model_id, effort, transport, delegate_to, read_only, independent,
    use_for}``, with any alias already expanded. An already-normalized document
    passes through unchanged.

    Everything the document references is checked here rather than later:
    ``default_route`` is required and must name a route, as must every
    ``defaults_by_role`` value and every ``delegate_to``, and no name may be
    both a route and an alias. Each ``overrides`` entry names an existing route
    through exactly one selector, and no two active entries may share a
    ``(selector, value)`` pair.
    """
    if not isinstance(data, Mapping):
        raise ValueError("routing configuration must be a mapping")
    unknown = sorted(set(data) - set(TOP_LEVEL_KEYS))
    if unknown:
        raise ValueError(
            f"unknown top-level key(s) {', '.join(unknown)}; "
            f"expected {', '.join(TOP_LEVEL_KEYS)}")

    name = data.get("name")
    if name is not None:
        name = _text(name, where="name")
    elif path is not None:
        name = Path(path).stem
    default_route = _text(data.get("default_route"), where="default_route")

    defaults_by_role = {}
    for role, value in _mapping(data.get("defaults_by_role"), where="defaults_by_role").items():
        defaults_by_role[str(role)] = _text(value, where=f"defaults_by_role.{role}")

    aliases = {}
    for alias, value in _mapping(data.get("aliases"), where="aliases").items():
        alias = _plain(str(alias), where="alias name")
        aliases[alias] = _text(value, where=f"aliases.{alias}")

    omp_roles = {}
    for role, value in _mapping(data.get("omp_roles"), where="omp_roles").items():
        omp_roles[str(role)] = _text(value, where=f"omp_roles.{role}")

    raw_routes = _mapping(data.get("routes"), where="routes")
    if not raw_routes:
        raise ValueError("routing configuration defines no routes")
    routes = {str(route): _route_entry(str(route), entry, aliases=aliases)
              for route, entry in raw_routes.items()}
    clash = sorted(set(routes) & _RESERVED_ROUTE_NAMES)
    if clash:
        raise ValueError(
            f"route name(s) {', '.join(clash)} collide with the routing keys "
            f"{', '.join(sorted(_RESERVED_ROUTE_NAMES))}")
    both = sorted(set(routes) & set(aliases))
    if both:
        raise ValueError(
            f"name(s) {', '.join(both)} are defined as both a route and an alias; "
            "keep each name in exactly one of routes or aliases")

    def _known(route: str, *, where: str) -> None:
        if route not in routes:
            raise ValueError(
                f"{where} names unknown route {route!r}; "
                f"available routes: {', '.join(sorted(routes))}")

    _known(default_route, where="default_route")
    for role, route in defaults_by_role.items():
        _known(route, where=f"defaults_by_role.{role}")
    for role, route in omp_roles.items():
        _known(route, where=f"omp_roles.{role}")
    for route, entry in routes.items():
        if entry["delegate_to"] is not None:
            _known(entry["delegate_to"], where=f"routes.{route}.delegate_to")

    overrides = {}
    seen: dict[tuple[str, str], str] = {}
    for raw_name, entry in _mapping(data.get("overrides"), where="overrides").items():
        name_key = str(raw_name)
        normalized = _override_entry(name_key, entry, aliases=aliases, routes=routes)
        key = (normalized["selector"], normalized["value"])
        if key in seen:
            raise ValueError(
                f"overrides.{name_key} and overrides.{seen[key]} both select "
                f"{normalized['selector']} {normalized['value']!r}; keep one entry "
                "per selector value")
        seen[key] = name_key
        overrides[name_key] = normalized
    return {
        "name": name,
        "path": str(path) if path is not None else None,
        "sha256": sha256,
        "default_route": default_route,
        "defaults_by_role": defaults_by_role,
        "aliases": aliases,
        "omp_roles": omp_roles,
        "routes": routes,
        "overrides": overrides,
    }


def _is_normalized(value) -> bool:
    """True when ``value`` is already a normalized routing document."""
    if not isinstance(value, Mapping) or "routes" not in value:
        return False
    if {"path", "sha256", "defaults_by_role", "aliases"} - set(value):
        return False
    routes = value["routes"]
    return isinstance(routes, Mapping) and all(
        isinstance(entry, Mapping) and {"provider", "model_id"} <= set(entry)
        for entry in routes.values())


def _normalize_optional(value) -> dict | None:
    """Normalize an in-memory routing value (dict or YAML text), or ``None``."""
    if value is None:
        return None
    if isinstance(value, str):
        return load_routing(data=value)
    if isinstance(value, Mapping):
        return value if _is_normalized(value) else normalize_routing(value)
    raise ValueError("routing must be a mapping, YAML text or None")


def missing_required_routes(routing) -> list[str]:
    """The rubric bands ``routing`` defines no route for.

    ``routing`` may be a normalized document, a raw mapping or YAML text, or
    ``None`` for "no routing document at all". Returns the bands of
    :data:`REQUIRED_RUBRIC_ROUTES` (``N``, ``X``, ``S``, ``T``), in order, that
    are not a route name in the document. A document may carry any number of
    further routes of its own; only these four are required.
    """
    table = _normalize_optional(routing) or {}
    routes = table.get("routes") or {}
    return [band for band in REQUIRED_RUBRIC_ROUTES if band not in routes]


# --------------------------------------------------------------------------- #
# Locating and loading
# --------------------------------------------------------------------------- #
def find_routing_file(*, path=None, workspace=None, env=None) -> Path | None:
    """The first routing file that exists, in precedence order.

    Explicit ``path`` → ``OTTO_MODEL_ROUTING`` → ``<workspace>/model-routing.yaml``
    → ``~/.omp/agent/model-routing.yaml``.

    A ``path`` or environment variable that names a file which is not there is
    a refusal, not a hint: ``None`` is returned and no lower-precedence source
    is substituted for it. A ``workspace`` is context rather than a named file,
    so a workspace without its own routing file falls through to the operator's
    agent directory instead of failing.
    """
    environ = os.environ if env is None else env
    if path is not None:
        explicit = Path(path)
        return explicit if explicit.is_file() else None
    from_env = environ.get(ENV_VAR)
    if from_env:
        named = Path(from_env)
        return named if named.is_file() else None
    if workspace is not None:
        candidate = Path(workspace) / DEFAULT_FILENAME
        if candidate.is_file():
            return candidate
    agent_directory = Path.home() / ".omp" / "agent" / DEFAULT_FILENAME
    return agent_directory if agent_directory.is_file() else None


def load_routing(*, path=None, workspace=None, env=None, data=None) -> dict:
    """Load and normalize the routing document.

    ``data`` takes precedence: a mapping is normalized in place, and YAML text
    is parsed with its UTF-8 SHA-256 recorded. Otherwise the file is located
    with :func:`find_routing_file`; ``FileNotFoundError`` names the sources
    that were searched, and the file's own byte SHA-256 is recorded.
    """
    if data is not None:
        if isinstance(data, Mapping):
            return normalize_routing(data)
        if isinstance(data, str):
            return normalize_routing(
                parse_routing_yaml(data, max_depth=_ROUTING_DEPTH),
                sha256=hashlib.sha256(data.encode("utf-8")).hexdigest())
        raise ValueError("routing data must be a mapping or YAML text")
    found = find_routing_file(path=path, workspace=workspace, env=env)
    if found is None:
        raise FileNotFoundError(
            f"no {DEFAULT_FILENAME} found: pass path=, set {ENV_VAR}, "
            "or keep one in the workspace or the agent directory")
    raw = found.read_bytes()
    return normalize_routing(
        parse_routing_yaml(raw.decode("utf-8"), max_depth=_ROUTING_DEPTH), path=found,
        sha256=hashlib.sha256(raw).hexdigest())


def optional_routing(*, routing=None, path=None, workspace=None, env=None) -> dict | None:
    """Normalized routing, or ``None`` when no file is configured."""
    table = _normalize_optional(routing)
    if table is not None:
        return table
    found = find_routing_file(path=path, workspace=workspace, env=env)
    return None if found is None else load_routing(path=found, env=env)


def resolve_routing(*, routing=None, path=None, workspace=None, env=None) -> dict:
    """Normalized routing from a value or the located file; fails closed."""
    table = optional_routing(routing=routing, path=path, workspace=workspace, env=env)
    if table is None:
        raise FileNotFoundError(
            f"no {DEFAULT_FILENAME} found: pass routing=, path=, set {ENV_VAR}, "
            "or keep one in the workspace or the agent directory")
    return table


# --------------------------------------------------------------------------- #
# Resolution
# --------------------------------------------------------------------------- #
def _concrete(model: str, role: str) -> dict:
    """A binding for an explicit model id that no routing file defines."""
    return {
        "role": str(role),
        "model": str(model),
        "provider": provider_of(model),
        "model_id": model_id_of(model),
        "effort": "default",
        "transport": "native",
        "delegate_to": None,
        "read_only": False,
        "independent": False,
        "use_for": "",
    }


def _lookup(table: dict, name: str) -> dict | None:
    """The binding named by a route name or an alias, or ``None``."""
    if name in table["routes"]:
        return table["routes"][name]
    if name in table["aliases"]:
        return _concrete(table["aliases"][name], name)
    return None


def resolve_route(route=None, *, role: str = "worker", model=None, routing=None,
                  path=None, workspace=None, env=None) -> dict:
    """Resolve one route (or explicit model) to a normalized binding.

    An explicit ``model`` wins: it is resolved through ``aliases``/``routes``
    when a routing document is available, and otherwise returned as the
    concrete model id the caller named — even with no routing file at all.

    Without ``model`` the route is ``route``, else the role's default, else the
    document's ``default_route``. An unknown route raises :class:`ValueError`;
    no routing document at all raises :class:`FileNotFoundError`.
    """
    table = _normalize_optional(routing)
    explicit = None
    if model is not None and str(model).strip():
        explicit = str(model).strip()
    if table is None and (explicit is not None or path is not None or workspace is not None):
        table = optional_routing(path=path, workspace=workspace, env=env)

    if explicit is not None:
        binding = _lookup(table, explicit) if table else None
        return dict(binding) if binding else _concrete(explicit, role)

    if table is None:
        table = load_routing(path=path, workspace=workspace, env=env)
    key = route or table["defaults_by_role"].get(role) or table["default_route"]
    if not key:
        raise ValueError(
            f"no route given for role {role!r} and no default_route in the routing file")
    binding = _lookup(table, key)
    if binding is None:
        raise ValueError(
            f"unknown route {key!r}; available routes: {', '.join(sorted(table['routes']))}")
    return dict(binding)

def resolve_model(route=None, *, role: str = "worker", model=None, routing=None,
                  path=None, workspace=None, env=None) -> str:
    """The exact model id for one route — :func:`resolve_route`'s ``model``."""
    return resolve_route(route, role=role, model=model, routing=routing, path=path,
                         workspace=workspace, env=env)["model"]


# --------------------------------------------------------------------------- #
# Centralized overrides (the ``overrides:`` table)
# --------------------------------------------------------------------------- #
def _utc_of(now) -> datetime:
    """``now`` as an aware UTC instant; ``None`` means the current moment."""
    if now is None:
        return datetime.now(timezone.utc)
    if isinstance(now, str):
        return parse_utc(now, where="now")
    return now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)


def _expired_override(entry: Mapping, *, now: datetime) -> bool:
    """True when ``entry`` carries an ``expires_at`` that ``now`` has reached."""
    expires_at = entry.get("expires_at")
    if not expires_at:
        return False
    return now >= parse_utc(expires_at,
                            where=f"overrides.{entry.get('name')}.expires_at")


def _agree(entries, *, where: str) -> str:
    """The single route ``entries`` agree on, or a refusal naming the conflict."""
    routes = {entry["route"] for entry in entries}
    if len(routes) > 1:
        names = ", ".join(sorted(entry["name"] for entry in entries))
        raise ValueError(
            f"conflicting overrides for {where}: {names} resolve to different "
            f"routes ({', '.join(sorted(routes))}); an explicit --route or "
            "--model is required to choose one")
    return next(iter(routes))


def _select_overrides(table: Mapping, *, projects, lane, owner, now) -> dict:
    """The active overrides ``projects``/``lane``/``owner`` select, fail-closed.

    Returns ``{"matched": [entry, ...], "route": name | None}``. A ``project``
    set is checked first, then ``lane`` and ``owner``. Several matches must
    resolve to the same route or the selection is refused; a mixed
    pinned/unpinned multi-project set is refused too, so no route is ever
    half-overridden by accident. ``lane`` and ``owner`` must agree when both
    are given.
    """
    overrides = table.get("overrides") or {}
    if not overrides:
        return {"matched": [], "route": None}
    active = [entry for entry in overrides.values()
              if not _expired_override(entry, now=now)]

    def matches(selector: str, value: str) -> list[dict]:
        return [entry for entry in active
                if entry["selector"] == selector and entry["value"] == value]

    project_ids = [str(item) for item in projects if str(item)]
    if project_ids:
        pinned = [entry for value in project_ids for entry in matches("project", value)]
        unpinned = [value for value in project_ids if not matches("project", value)]
        if pinned and unpinned and len(project_ids) > 1:
            raise ValueError(
                "mixed pinned/unpinned projects: overrides name "
                f"{', '.join(sorted({entry['value'] for entry in pinned}))} but not "
                f"{', '.join(sorted(unpinned))}; an explicit --route or --model is "
                "required to choose one")
        if pinned:
            return {"matched": pinned, "route": _agree(pinned, where="projects")}

    combined = matches("lane", str(lane)) if lane else []
    combined += matches("owner", str(owner)) if owner else []
    if combined:
        where = f"lane {str(lane)!r}" if lane else f"owner {str(owner)!r}"
        return {"matched": combined, "route": _agree(combined, where=where)}
    return {"matched": [], "route": None}


def select_route_name(table, *, route=None, role: str = "worker", model=None,
                      projects=(), lane=None, owner=None, now=None) -> dict:
    """Resolve one route name for the centralized ``overrides`` table.

    Precedence: an explicit ``model`` pin, then an explicit ``route``, then a
    ``project`` override, a ``lane``/``owner`` override, ``defaults_by_role``
    and finally ``default_route``. An explicit ``model``/``route`` bypasses the
    selector ladder entirely: it is the caller's word against the table, and it
    never has to agree with a selector.

    ``projects`` is the set of project ids this selection is made for; ``lane``
    and ``owner`` name the dispatch scope. ``now`` is the instant an
    ``expires_at`` is evaluated against (default: the current moment), so an
    expired entry is ignored for selection — never silently re-selected.

    Returns ``{route, source, override, overrides}`` where ``override`` is the
    matched entry (``None`` otherwise) and ``overrides`` every matched entry, so
    a caller can freeze the name(s), selector and ``expires_at`` it acted on.
    ``route`` is ``None`` for an explicit ``model`` pin, which names no route.
    """
    moment = _utc_of(now)
    if model is not None and str(model).strip():
        return {"route": None, "source": "explicit_model", "override": None,
                "overrides": ()}
    if route is not None and str(route).strip():
        return {"route": str(route).strip(), "source": "explicit_route",
                "override": None, "overrides": ()}
    selected = _select_overrides(table, projects=projects, lane=lane, owner=owner,
                                 now=moment)
    if selected["route"] is not None:
        first = selected["matched"][0]
        return {"route": selected["route"], "source": first["selector"],
                "override": first, "overrides": tuple(selected["matched"])}
    role_route = table.get("defaults_by_role", {}).get(role)
    if role_route:
        return {"route": role_route, "source": "defaults_by_role", "override": None,
                "overrides": ()}
    return {"route": table.get("default_route"), "source": "default_route",
            "override": None, "overrides": ()}


def active_overrides(table, *, now=None) -> dict:
    """Every override in ``table`` split into ``active`` and ``expired`` lists."""
    moment = _utc_of(now)
    active, expired = [], []
    for entry in (table.get("overrides") or {}).values():
        (expired if _expired_override(entry, now=moment) else active).append(dict(entry))
    return {"active": active, "expired": expired}


def override_status_lines(table, *, now=None) -> list[str]:
    """One line per override, marking each active or expired."""
    moment = _utc_of(now)
    entries = sorted((table.get("overrides") or {}).values(),
                     key=lambda entry: entry["name"])
    lines = []
    for entry in entries:
        state = "expired" if _expired_override(entry, now=moment) else "active"
        expiry = f", expires {entry['expires_at']}" if entry.get("expires_at") else ""
        reason = f" — {entry['reason']}" if entry.get("reason") else ""
        lines.append(f"  - {entry['name']} [{state}] {entry['selector']} "
                     f"{entry['value']!r} → {entry['route']}{expiry}{reason}")
    return lines


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #
def _flags(entry: Mapping) -> list[str]:
    """The non-default switches a binding carries, in a stable order."""
    flags = []
    if entry.get("delegate_to"):
        flags.append(f"delegates to {entry['delegate_to']}")
    if entry.get("read_only"):
        flags.append("read-only")
    if entry.get("independent"):
        flags.append("independent")
    return flags


def route_summary_lines(routing, *, indent: str = "  ") -> list[str]:
    """One bullet per route: ``- `N` → `model` (effort high, native) — intent``."""
    table = _normalize_optional(routing) or {}
    lines = []
    for name, entry in sorted(table.get("routes", {}).items()):
        meta = [f"effort {entry.get('effort', 'default')}",
                str(entry.get("transport", "native"))]
        meta.extend(_flags(entry))
        note = f" — {entry['use_for']}" if entry.get("use_for") else ""
        lines.append(f"{indent}- `{name}` → `{entry['model']}` ({', '.join(meta)}){note}")
    return lines


def format_routing_table(routing, *, title: str = "Route bindings") -> str:
    """A Markdown table of every route in one routing document."""
    table = resolve_routing(routing=routing)
    source = table.get("path") or "in-memory routing"
    sha = table.get("sha256") or ""
    columns = ["Route", "Model", "Effort", "Transport", "Flags", "Use for"]
    lines = [f"**{title}** — `{source}`" + (f" (sha256 `{sha[:12]}`)" if sha else ""), "",
             "| " + " | ".join(columns) + " |",
             "| " + " | ".join("---" for _ in columns) + " |"]
    for name, entry in sorted(table["routes"].items()):
        flags = ", ".join(_flags(entry)) or "—"
        cells = [f"`{name}`", f"`{entry['model']}`", entry["effort"], entry["transport"],
                 flags, entry["use_for"] or "—"]
        lines.append("| " + " | ".join(cells) + " |")
    defaults = table.get("defaults_by_role") or {}
    if defaults or table.get("default_route"):
        roles = ", ".join(f"`{role}` → `{route}`" for role, route in sorted(defaults.items()))
        lines += ["", f"Defaults — {roles or '(no role defaults)'}"
                  + (f"; fallback `{table['default_route']}`" if table.get("default_route") else "")]
    if table.get("aliases"):
        aliases = ", ".join(f"`{alias}` → `{model}`"
                            for alias, model in sorted(table["aliases"].items()))
        lines += [f"Aliases — {aliases}"]
    if table.get("overrides"):
        lines += ["", "Overrides —"] + override_status_lines(table)
    return "\n".join(lines)


def routing_instructions(binding, *, routing=None) -> str:
    """The exact first-prompt request for one binding; never a grant.

    Everything it says about a route comes from the routing document — the
    model, the effort, the transport and the route's own ``use_for`` intent.
    """
    if not binding:
        raise ValueError("this row has no model assignment")
    model = str(binding.get("model") or binding.get("model_id") or "")
    if not model:
        raise ValueError("this binding names no model")
    provider = binding.get("provider") or provider_of(model)
    effort = binding.get("effort") or "default"
    transport = binding.get("transport") or "native"
    parts = [f"Requested model: {model} (provider {provider}, effort {effort}, "
             f"transport {transport}).",
             "Verify availability before reserving. Hold a mismatch and report "
             "the model actually observed."]
    use_for = str(binding.get("use_for") or "").strip()
    if use_for:
        parts.append(f"Use it for: {use_for.rstrip('.')}.")
    if binding.get("read_only"):
        parts.append("Read-only: never edit a file, never open a branch.")
    if binding.get("independent"):
        parts.append("Independent: a fresh session that did not write the work owns the verdict.")
    helper = binding.get("helper")
    if helper:
        route = binding.get("delegate_to") or helper.get("role") or "the helper route"
        parts.append(
            f"Delegate most implementation, research and checks to "
            f"{helper.get('model')} via {helper.get('provider')} on route {route}. "
            "Bound each subtask and its proof. Keep hard decisions, integration "
            "and verification with the parent. Report an unavailable helper to "
            "the supervisor.")
    sha = (routing or {}).get("sha256")
    if sha:
        parts.append(f"Routing file sha256: {sha}.")
    return " ".join(parts)


# --------------------------------------------------------------------------- #
# Mirroring the routing file into an OMP config
# --------------------------------------------------------------------------- #
def _omp_agent_dir() -> Path:
    """The operator's OMP agent directory — built, never written out."""
    return Path.home() / ".omp" / "agent"

#: A ``model:`` line in an agent file's YAML frontmatter.
_MODEL_LINE = re.compile(r"^model\s*:\s*(?P<rest>.*)$")

#: A ``modelRoles`` value that reads back as itself: no whitespace, no comment
#: ``#``, no leading YAML indicator and no trailing ``:`` (which would open a
#: mapping). Anything else is written as a JSON string instead.
_BARE_CONFIG_VALUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/@:+-]*(?<!:)")

#: Bare words YAML resolves to a boolean or null, never to the string itself.
_CONFIG_LITERALS = frozenset({"true", "false", "null", "~", "yes", "no", "on", "off"})

#: An ``@name`` reference inside a frontmatter ``model:`` value.
_AT_REFERENCE = re.compile(r"@([A-Za-z0-9][A-Za-z0-9._+-]*)")

#: An agent file's leading YAML frontmatter block.
_FRONTMATTER = re.compile(r"\A---[ \t]*\n(?P<body>.*?)\n---[ \t]*(?:\n|\Z)", re.DOTALL)


def _frontmatter_lines(text: str) -> list[str]:
    """One agent file's YAML frontmatter as lines; ``[]`` when it has none."""
    match = _FRONTMATTER.match(text)
    return match.group("body").splitlines() if match else []


def _model_references(lines: list[str]) -> list[str]:
    """Every ``@name`` the frontmatter's ``model:`` value names.

    Handles the three spellings an agent file may use: a scalar
    (``model: "@S"``), a flow list (``model: ["@S"]``) and a block list
    (``model:`` then ``- "@S"``).
    """
    references: list[str] = []
    for index, raw in enumerate(lines):
        match = _MODEL_LINE.match(raw.strip())
        if match is None:
            continue
        rest = match.group("rest").strip()
        if rest:
            references.extend(_AT_REFERENCE.findall(rest))
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        for item in lines[index + 1:]:
            entry = item.strip()
            if not entry or entry.startswith("#"):
                continue
            if len(item) - len(item.lstrip(" ")) <= indent or not entry.startswith("-"):
                break
            references.extend(_AT_REFERENCE.findall(entry))
    return references


def _agent_references(agents_dir) -> dict[str, list[str]]:
    """Every ``@name`` the agent files under ``agents_dir`` pin, by name.

    Each value lists the file names that pin it, so a refusal can name the
    agent that asked for the route.
    """
    found: dict[str, list[str]] = {}
    for path in sorted(Path(agents_dir).glob("*.md")):
        for name in _model_references(_frontmatter_lines(path.read_text(encoding="utf-8"))):
            found.setdefault(name, []).append(path.name)
    return found


def referenced_routes(agents_dir, routing) -> list[str]:
    """The route names the agent files under ``agents_dir`` pin, sorted.

    Only references that name a route in ``routing`` count, so ``@task``,
    ``@smol`` and any other OMP role keeps its own meaning. A pinned rubric
    band the document omits is never quietly dropped: :func:`sync_omp_config`
    refuses it.
    """
    routes = routing["routes"]
    return sorted(name for name in _agent_references(agents_dir) if name in routes)


def _role_value(entry: Mapping) -> str:
    """``modelRoles`` value for one route: ``model`` or ``model:effort``."""
    effort = str(entry.get("effort") or "default")
    model = str(entry["model"])
    return model if effort == "default" else f"{model}:{effort}"


def _config_scalar(value: str, *, where: str) -> str:
    """One ``modelRoles`` value, safe to write as a single YAML line.

    A value carrying a control character is refused. A value that would not
    read back as itself — whitespace, a comment ``#``, a leading YAML
    indicator, a trailing ``:`` that would open a mapping, or a bare boolean
    or null word — is written as a JSON string instead, so the line keeps
    exactly one reading.
    """
    _plain(value, where=where)
    if _BARE_CONFIG_VALUE.fullmatch(value) and value.lower() not in _CONFIG_LITERALS:
        return value
    return json.dumps(value)


def _without_quotes(text: str) -> str:
    """A scalar's text with any surrounding quotes removed."""
    value = text.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _is_model_roles_key(line: str) -> bool:
    """True for a top-level ``modelRoles:`` line, bare or quoted."""
    if line[:1] in (" ", "\t"):
        return False
    key, colon, _ = line.partition(":")
    return bool(colon) and _without_quotes(key) == "modelRoles"


def _config_value(text: str, line: int) -> str:
    """The value of one ``modelRoles`` line, as the string it reads as.

    The comment after a value is dropped only when it sits outside the quotes,
    and a quoted value is decoded (``\\"``, ``\\n``, ``''``), so a value
    written back by :func:`_config_scalar` compares equal to its original.
    """
    stripped = text.strip()
    if stripped == "" or stripped.startswith("#"):
        return ""
    value = _scalar(text, line)
    return "" if value is None else str(value)


def _config_comment(text: str) -> str:
    """The ``#`` comment that follows one ``modelRoles`` value, or ``""``.

    A ``#`` inside a quoted value is part of that value, never a comment.
    """
    stripped = text.strip()
    if stripped[:1] in ("'", '"'):
        end = _closing_quote(stripped, stripped[0])
        if end is None:
            return ""
        index = stripped.find("#", end + 1)
        return "  " + stripped[index:].rstrip() if index != -1 else ""
    index = text.find(" #")
    return "  " + text[index + 1:].rstrip() if index != -1 else ""


def _model_roles_block(lines: list[str]) -> tuple[int, int, int] | None:
    """``(start, insert_at, indent)`` for the top-level ``modelRoles`` block.

    The parent key may be bare, double-quoted or single-quoted; all three are
    the same key. A config that names that key more than once has no single
    block to update, so it is refused outright.
    """
    starts = [index for index, line in enumerate(lines) if _is_model_roles_key(line)]
    if not starts:
        return None
    if len(starts) > 1:
        raise ValueError(
            f"the OMP config names modelRoles twice (lines {starts[0] + 1} and "
            f"{starts[1] + 1}); a YAML mapping may name each key once")
    index = starts[0]
    rest = _strip_comment(lines[index].partition(":")[2]).strip()
    if rest:
        raise ValueError(
            f"modelRoles in the OMP config must be a block mapping, not {rest!r}")
    parent = 0
    child = None
    last = index
    for cursor in range(index + 1, len(lines)):
        candidate = lines[cursor]
        if not candidate.strip() or candidate.lstrip().startswith("#"):
            continue
        depth = len(candidate) - len(candidate.lstrip(" "))
        if depth <= parent:
            break
        if child is None:
            child = depth
        last = cursor
    return index, last + 1, parent + 2 if child is None else child


def _apply_model_roles(text: str, managed: Mapping[str, str]) -> tuple[str, dict[str, str | None]]:
    """Rewrite only ``managed`` keys inside ``modelRoles``; return text and old values.

    Every other key, comment, blank line and section of the config is left
    exactly as it was; managed keys that are missing are added at the end of
    the block with the block's own indentation.

    The parent key may be written bare (``modelRoles:``), double-quoted
    (``"modelRoles":``) or single-quoted (``'modelRoles':``) — all three are
    the same key, so the block is updated where it already is. A child key the
    operator wrote quoted (``"S": ...``) is likewise the same key as ``S``, so
    it is rewritten on its own line instead of a second ``S`` being appended.
    A file that names ``modelRoles`` twice, or names one of its keys twice, is
    refused outright: that file no longer parses as the mapping it looks like.
    """
    lines = text.splitlines()
    current: dict[str, str | None] = dict.fromkeys(managed)
    block = _model_roles_block(lines)
    if block is None:
        lines.append("modelRoles:")
        lines += [f"  {key}: {_config_scalar(value, where=f'modelRoles.{key}')}"
                  for key, value in managed.items()]
        return "\n".join(lines) + "\n", current
    start, insert_at, indent = block
    pad = " " * indent
    present: dict[str, int] = {}
    seen: set[str] = set()
    for index in range(start + 1, insert_at):
        line = lines[index]
        if len(line) - len(line.lstrip(" ")) != indent:
            continue
        raw_key, colon, rest = line.strip().partition(":")
        if not colon:
            continue
        key = _without_quotes(raw_key)
        if key in seen:
            raise ValueError(
                f"modelRoles in the OMP config names the key {key!r} twice; "
                "a YAML mapping may name each key once")
        seen.add(key)
        if key in managed:
            present[key] = index
            current[key] = _config_value(rest, index + 1)
    added = []
    for key, value in managed.items():
        scalar = _config_scalar(value, where=f"modelRoles.{key}")
        if key not in present:
            added.append(f"{pad}{key}: {scalar}")
            continue
        at = present[key]
        lines[at] = (f"{pad}{key}: {scalar}"
                     f"{_config_comment(lines[at].partition(':')[2])}")
    if added:
        lines[insert_at:insert_at] = added
    return "\n".join(lines) + "\n", current


def sync_omp_config(*, routing=None, path=None, workspace=None, env=None, config=None,
                    agents_dir=None, check: bool = False) -> dict:
    """Mirror the ``@route`` references in an OMP agents directory into its config.

    Three kinds of ``modelRoles`` key are managed, all pointing at the routing
    document:

    * every ``modelRoles`` key an agent pins as ``@route`` (``S``, ``T``, ...);
    * ``task`` from ``defaults_by_role.worker``; and
    * OMP's built-in subagent role aliases (:data:`OMP_ROLE_ALIASES`: ``smol``,
      ``slow``, ``designer``, plus any ``@<role>`` an agent pins that names one
      of them), also from ``defaults_by_role.worker``.

    The last group matters because an OMP subagent named for one of those roles
    (``scout``, ``librarian``, ``sonic``, ``reviewer``) is served by its role
    alias: with the alias unset it silently falls back to OMP's own heavy
    default. A routing document re-points any alias with an ``omp_roles`` table
    (``omp_roles: {smol: N}``), and a route of the same name (a route literally
    called ``smol``) still wins outright. Every other ``modelRoles`` key —
    ``default``, ``vision`` — is left untouched, as is every other section of
    the file.

    A pinned name that is not a route is left alone only when it is one of
    OMP's own roles. A pinned rubric band (:data:`REQUIRED_RUBRIC_ROUTES`) the
    document does not define is a ``ValueError``, never a silent skip: an agent
    pinning ``@T`` against a document with no ``T`` must not read as no drift.

    ``check=True`` reports drift and writes nothing. The returned mapping
    carries ``routing``, ``config``, ``agents_dir``, ``routes``, ``managed``,
    ``drift`` and ``written``.
    """
    table = resolve_routing(routing=routing, path=path, workspace=workspace, env=env)
    agent_root = Path(agents_dir) if agents_dir is not None else _omp_agent_dir() / "agents"
    config_path = Path(config) if config is not None else _omp_agent_dir() / "config.yml"
    references = _agent_references(agent_root)
    missing = sorted(name for name in references
                     if name in REQUIRED_RUBRIC_ROUTES and name not in table["routes"])
    if missing:
        detail = ", ".join(f"@{name} (pinned by {', '.join(references[name])})"
                           for name in missing)
        raise ValueError(
            f"agents pin the required rubric route(s) {detail}, which "
            f"{table['name'] or 'the routing document'} does not define; name "
            f"every rubric band ({', '.join(REQUIRED_RUBRIC_ROUTES)}) in routes, "
            "or stop pinning it")
    routes = sorted(name for name in references if name in table["routes"])
    managed = {name: _role_value(table["routes"][name]) for name in routes}
    worker = table["defaults_by_role"].get("worker")
    if worker:
        managed["task"] = _role_value(table["routes"][worker])
        # OMP's built-in subagent role aliases fall back to OMP's own heavy
        # default unless the config pins them, so mirror them from the worker
        # route too, overridable per role by an ``omp_roles`` table and beaten
        # outright by a route of the same name.
        overrides = table.get("omp_roles") or {}
        aliases = set(OMP_ROLE_ALIASES) | {name for name in references
                                           if name in OMP_ROLE_ALIASES}
        for alias in sorted(aliases - set(managed)):
            if alias in table["routes"]:
                # A route literally called ``smol`` (or ``slow``/``designer``)
                # is the document's own binding for that name and wins outright.
                managed[alias] = _role_value(table["routes"][alias])
                continue
            # The ``omp_roles`` table overrides one alias; otherwise the alias
            # mirrors the worker route.
            managed[alias] = _role_value(table["routes"][overrides.get(alias, worker)])
    text = config_path.read_text(encoding="utf-8") if config_path.is_file() else ""
    updated, current = _apply_model_roles(text, managed)
    drift = []
    for key, value in managed.items():
        before = current[key]
        if (before or "") != value:
            drift.append(f"modelRoles.{key}: "
                         f"{'(missing)' if before is None else repr(before)} -> {value!r}")
    written = bool(drift) and not check
    if written:
        config_path.write_text(updated, encoding="utf-8")
    return {
        "routing": table["name"],
        "config": str(config_path),
        "agents_dir": str(agent_root),
        "routes": routes,
        "managed": managed,
        "drift": drift,
        "written": written,
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m otto.runtime.routing",
        description="Read model-routing.yaml: show routes, resolve one binding, "
                    "or sync an OMP agents directory.")
    parser.add_argument("command", nargs="?", choices=("sync-omp",), default=None,
                        help="sync-omp: mirror the agents' @routes into the OMP config")
    parser.add_argument("--file", default=None, help=f"an explicit {DEFAULT_FILENAME}")
    parser.add_argument("--workspace", default=None,
                        help=f"a directory holding {DEFAULT_FILENAME}")
    parser.add_argument("--route", default=None, help="a route name defined in the file")
    parser.add_argument("--role", default=None, help="a role whose default route to resolve")
    parser.add_argument("--config", default=None,
                        help="sync-omp: the OMP config.yml to update")
    parser.add_argument("--agents-dir", default=None,
                        help="sync-omp: the OMP agents directory to scan")
    parser.add_argument("--check", action="store_true",
                        help="sync-omp: report drift and exit 1; write nothing")
    parser.add_argument("--json", action="store_true", help="print JSON, not a table")
    return parser


def _sync_omp_command(args) -> int:
    """``sync-omp``: update the config, or report drift under ``--check``."""
    try:
        result = sync_omp_config(path=args.file, workspace=args.workspace,
                                 config=args.config, agents_dir=args.agents_dir,
                                 check=args.check)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(f"{result['routing']} → {result['config']} (agents {result['agents_dir']})")
        print(f"managed modelRoles: "
              f"{', '.join(sorted(result['managed'])) or '(none)'}")
        for line in result["drift"]:
            print(line)
        if args.check:
            print(f"{len(result['drift'])} drifted" if result["drift"] else "no drift")
        else:
            print("wrote the config" if result["written"] else "already current")
    return 1 if args.check and result["drift"] else 0


def _selected_route(table: dict, name: str) -> str:
    """A role's default route when ``name`` is a role, else the name itself."""
    return table["defaults_by_role"].get(name, name)


def main(argv: list[str] | None = None) -> int:
    """Print the routing table, resolve one route, or sync the OMP config."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "sync-omp":
        return _sync_omp_command(args)
    if args.config or args.agents_dir or args.check:
        print("error: --config, --agents-dir and --check belong to the sync-omp command",
              file=sys.stderr)
        return 2
    name = args.route or args.role
    try:
        table = load_routing(path=args.file, workspace=args.workspace)
        if name is None:
            payload = table
            output = format_routing_table(table)
        else:
            binding = resolve_route(_selected_route(table, name), routing=table)
            payload = {"routing": table["name"], "sha256": table["sha256"],
                       "requested": binding,
                       "instructions": routing_instructions(binding, routing=table)}
            output = format_routing_table(table) + "\n\n" + payload["instructions"]
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(payload, indent=2, sort_keys=True) if args.json else output)
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
