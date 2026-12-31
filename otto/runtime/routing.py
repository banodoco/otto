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

A workspace document may also carry a ``routing_source`` header: the provenance
record :func:`materialize_routing` writes when it materializes the workspace's
``model-routing.yaml`` from the pinned default its organisation template
declares (``otto.templates.pinned_routing``). The header names the publishing
pack, the template, the template's version label, the SHA-256 of the default
document **and** the digest of the table the file declares, states the
workspace's declared intent (``inherit``, ``customize`` or ``replace``) and
carries each field the workspace set for itself as a dotted path
(``routes.S.model``). Readers keep reading the file exactly as before — the
header is validated and then set aside — so brief rendering, ``sync-omp``, the
CLI and ``otto check`` all read the one effective table, and a document with no
header (every legacy full file) is read exactly as it always was. Materializing
refuses before it writes: an ambiguous or unresolvable field path, an invalid
role default, a dangling alias or route reference, a missing rubric band, a
header that names a different pack or template, and a direct edit nobody chose
to keep are each refused by name.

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
from dataclasses import dataclass
from pathlib import Path

from otto import exits
from otto.core.model_identity import model_id_of

__all__ = [
    "DEFAULT_FILENAME",
    "ENV_VAR",
    "ROUTE_FIELDS",
    "REQUIRED_RUBRIC_ROUTES",
    "missing_required_routes",
    "TRANSPORTS",
    "SOURCE_KEY",
    "SOURCE_KEYS",
    "INTENTS",
    "RoutingDefault",
    "RoutingPlan",
    "routing_source",
    "render_routing_yaml",
    "plan_routing",
    "materialize_routing",
    "TOP_LEVEL_KEYS",
    "parse_routing_yaml",
    "normalize_routing",
    "find_routing_file",
    "load_routing",
    "optional_routing",
    "resolve_routing",
    "resolve_route",
    "resolve_model",
    "provider_of",
    "model_id_of",
    "same_provider",
    "last_session_model",
    "compact_session_before_switch",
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

#: The optional provenance header a materialized routing document carries: the
#: pack, template, version label, default digest and table digest a workspace's
#: document was materialized from, the intent it was materialized under, and
#: every field the workspace set for itself.
SOURCE_KEY = "routing_source"

#: The keys a routing document may carry at the top level. ``routing_source`` is
#: the optional provenance header :func:`materialize_routing` writes; it is
#: validated on load and never a route.
TOP_LEVEL_KEYS = ("name", "default_route", "defaults_by_role", "aliases", "omp_roles",
                  "routes", SOURCE_KEY)

#: The workspace intents a template routing default is applied under, as
#: ``plan.md`` ("Template routing") declares them: follow the accepted default,
#: keep the fields the workspace set itself, or stand a complete table alone.
INTENTS = ("inherit", "customize", "replace")

#: The fixed keys of the ``routing_source`` header; every other key is one
#: workspace-set field path (``routes.S.model``).
SOURCE_KEYS = ("pack", "template", "version", "digest", "materialized", "intent")

#: The top-level sections an explicit field path may address, and how many
#: trailing names each takes (``routes`` adds the route's own field name).
_FIELD_SECTIONS = {"default_route": 0, "defaults_by_role": 1, "aliases": 1,
                   "omp_roles": 1, "routes": 2}

#: A SHA-256 digest as this module writes and reads it.
_DIGEST = re.compile(r"^[0-9a-f]{64}$")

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

#: The deepest nesting this subset accepts (``routes.<name>.<field>``).
_MAX_DEPTH = 2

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


def parse_routing_yaml(text: str) -> dict:
    """Parse the routing YAML subset into nested plain dicts.

    Supported: full-line ``#`` comments (including a leading header block),
    blank lines, ``key: value`` mappings of scalars, quoted or bare scalars,
    ``true``/``false`` booleans, and up to two levels of nesting
    (``routes.<name>.<field>``). Rejected with :class:`ValueError`: tabs,
    duplicate keys, inconsistent indentation, nesting beyond two levels,
    inline flow collections and any line that is not a ``key: value`` pair.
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
            if len(frames) > _MAX_DEPTH:
                raise ValueError(f"nesting deeper than {_MAX_DEPTH} levels at line {line}")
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


def same_provider(old_model: str | None, new_model: str | None) -> bool:
    """Whether two model ids share a provider (the prefix before ``/``).

    A missing side is treated as the same provider: an unrecorded model must
    never trigger a cross-provider handover on its own.
    """
    if not old_model or not new_model:
        return True
    return provider_of(str(old_model)) == provider_of(str(new_model))


def last_session_model(session_jsonl) -> str | None:
    """The last model id an OMP session JSONL names, or ``None``.

    A session is append-only, so only its tail is scanned. Both shapes are read:
    ``model_change`` records name ``provider/model`` in ``model``; assistant
    messages name ``provider`` and ``model`` separately.
    """
    path = Path(session_jsonl)
    try:
        size = path.stat().st_size
    except OSError:
        return None
    if size == 0:
        return None
    read_from = max(0, size - (256 * 1024))
    try:
        with path.open("rb") as handle:
            handle.seek(read_from)
            chunk = handle.read()
    except OSError:
        return None
    lines = chunk.decode("utf-8", "ignore").splitlines()
    if read_from > 0 and lines:
        lines = lines[1:]
    for line in reversed(lines):
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(record, dict):
            continue
        if record.get("type") == "model_change":
            model = record.get("model")
            if isinstance(model, str) and model.strip():
                return model.strip()
        message = record.get("message")
        if isinstance(message, dict) and message.get("role") == "assistant":
            model = message.get("model")
            provider = message.get("provider")
            if isinstance(model, str) and model.strip():
                model = model.strip()
                if isinstance(provider, str) and provider.strip() and "/" not in model:
                    return f"{provider.strip()}/{model}"
                return model
    return None


def compact_session_before_switch(session_jsonl, current_model: str, target_model: str,
                                  *, omp_bin: str = "omp", timeout: int = 120,
                                  runner=None) -> dict:
    """Compact ``session_jsonl`` on ``current_model`` before it resumes on ``target_model``.

    Resuming a session onto another model replays provider-bound reasoning
    signatures; across providers that can be rejected outright. Compacting on
    the **previous** model first rewrites the history into one provider-neutral
    summary, so the target never sees another provider's signatures.

    ``omp --mode rpc`` is a newline-delimited JSON protocol over stdio; the
    command ``{"type": "compact", "customInstructions": ...}`` answers with the
    compaction result once the pass ends. ``runner(argv, stdin_text, timeout)``
    (a test double) short-circuits the subprocess.

    Returns ``{compacted, cross_provider, summary, error}``; a failure is an
    ``error`` message, never a silent fork of the session history.
    """
    path = Path(session_jsonl)
    cross_provider = not same_provider(current_model, target_model)
    result = {"compacted": False, "cross_provider": cross_provider,
              "summary": None, "error": None}
    if not path.is_file():
        result["error"] = f"session JSONL not found: {path}"
        return result

    if cross_provider:
        instructions = (
            "The session is switching models mid-flight, across providers "
            f"({provider_of(current_model)} -> {provider_of(target_model)}). "
            "Compaction is a hard handover: produce a durable brief the target "
            "model can run on with no access to your raw turns — task and "
            "intent, decisions and why, files and paths touched, what is "
            "verified versus assumed, open threads and blockers, and the exact "
            "next step. Do not carry provider-specific reasoning signatures "
            "forward.")
    else:
        instructions = (
            f"The session is switching models ({current_model} -> {target_model}). "
            "Summarize the transcript into a compact, durable brief the new "
            "model can resume from: task and intent, decisions and rationale, "
            "files and paths touched, what is verified versus assumed, open "
            "threads and blockers, and the next step.")

    argv = [omp_bin, "--mode", "rpc", "--model", str(current_model),
            "--resume", str(path)]
    stdin_text = json.dumps({"id": "compact-1", "type": "compact",
                             "customInstructions": instructions}) + "\n"
    runner = runner or _default_rpc_runner
    try:
        outcome = runner(argv, stdin_text, timeout)
    except Exception as exc:  # a runner must never take the caller down with it
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result
    if not isinstance(outcome, dict):
        result["error"] = "omp runner returned an unexpected result"
        return result

    response = _rpc_response(outcome.get("stdout") or "", "compact-1")
    if response is None:
        result["error"] = (outcome.get("stderr") or "").strip() \
            or "no compact response on the RPC stream"
        return result
    if not response.get("success"):
        result["error"] = response.get("error") or "compact command failed"
        return result
    result["compacted"] = True
    data = response.get("data")
    if isinstance(data, dict):
        summary = data.get("summary") or data.get("shortSummary")
        result["summary"] = summary if isinstance(summary, str) else None
    return result


def _rpc_response(stdout: str, command_id: str) -> dict | None:
    """The ``RpcResponse`` for ``command_id`` in a JSONL stdout stream, or None."""
    for line in stdout.splitlines():
        line = line.strip()
        if not line or command_id not in line:
            continue
        try:
            frame = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(frame, dict) and frame.get("type") == "response" \
                and frame.get("id") == command_id:
            return frame
    return None


def _default_rpc_runner(argv, stdin_text, timeout) -> dict:
    """Run one OMP RPC compaction as a child and normalise its outcome."""
    import subprocess

    try:
        proc = subprocess.run([str(a) for a in argv], input=stdin_text, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": type(exc).__name__}
    return {"ok": proc.returncode == 0, "returncode": proc.returncode,
            "stdout": proc.stdout, "stderr": proc.stderr}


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
    omp_roles, routes, routing_source}``. Every route entry carries
    ``{role, model, provider, model_id, effort, transport, delegate_to,
    read_only, independent, use_for}``, with any alias already expanded. An
    already-normalized document passes through unchanged.

    Everything the document references is checked here rather than later:
    ``default_route`` is required and must name a route, as must every
    ``defaults_by_role`` value and every ``delegate_to``, and no name may be
    both a route and an alias.
    """
    if not isinstance(data, Mapping):
        raise ValueError("routing configuration must be a mapping")
    unknown = sorted(set(data) - set(TOP_LEVEL_KEYS))
    if unknown:
        raise ValueError(
            f"unknown top-level key(s) {', '.join(unknown)}; "
            f"expected {', '.join(TOP_LEVEL_KEYS)}")
    # The optional provenance header a workspace materialized this document
    # from: validated here, so a malformed one is never read past, and carried
    # read-only beside the table it describes.
    source = dict(data[SOURCE_KEY]) if SOURCE_KEY in data else None
    routing_source(data)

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
    return {
        "name": name,
        "path": str(path) if path is not None else None,
        "sha256": sha256,
        "default_route": default_route,
        "defaults_by_role": defaults_by_role,
        "aliases": aliases,
        "omp_roles": omp_roles,
        "routes": routes,
        SOURCE_KEY: source,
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
            return normalize_routing(parse_routing_yaml(data),
                                     sha256=hashlib.sha256(data.encode("utf-8")).hexdigest())
        raise ValueError("routing data must be a mapping or YAML text")
    found = find_routing_file(path=path, workspace=workspace, env=env)
    if found is None:
        raise FileNotFoundError(
            f"no {DEFAULT_FILENAME} found: pass path=, set {ENV_VAR}, "
            "or keep one in the workspace or the agent directory")
    raw = found.read_bytes()
    return normalize_routing(parse_routing_yaml(raw.decode("utf-8")), path=found,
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
# A workspace document materialized from a pinned template default
# --------------------------------------------------------------------------- #
def _digest_text(value, *, where: str) -> str:
    """One ``sha256`` digest as this module writes it."""
    text = str(value)
    if not _DIGEST.fullmatch(text):
        raise ValueError(f"{where} must be a sha256 digest, got {value!r}")
    return text


def _intent(value, *, where: str) -> str:
    """One declared workspace intent."""
    text = str(value)
    if text not in INTENTS:
        raise ValueError(f"{where} must be one of {', '.join(INTENTS)}, got {value!r}")
    return text


def _field_path(path: str) -> str:
    """Validate one explicit field path (``routes.S.model``), returning it.

    The grammar is the document's own: ``default_route``, one entry of
    ``defaults_by_role``/``aliases``/``omp_roles``, or one field of one route
    (``routes.<name>.<field>``). A route named for a section (``routes.routes``),
    a path that names no field of a route, and an unknown section are refused
    rather than guessed at.
    """
    section, _, rest = path.partition(".")
    if section not in _FIELD_SECTIONS:
        raise ValueError(
            f"{SOURCE_KEY}: {path!r} is not a routing field path; name one of "
            f"{', '.join(sorted(_FIELD_SECTIONS))}")
    taken = _FIELD_SECTIONS[section]
    if taken == 0:
        if rest:
            raise ValueError(
                f"{SOURCE_KEY}: {path!r} names no entry; write {section!r} on its own")
        return path
    if taken == 2:
        name, dot, attribute = rest.rpartition(".")
        if not dot or not name or attribute not in ROUTE_FIELDS:
            raise ValueError(
                f"{SOURCE_KEY}: {path!r} must name one field of one route "
                f"({', '.join(ROUTE_FIELDS)}); for example routes.S.model")
        return path
    if not rest:
        raise ValueError(
            f"{SOURCE_KEY}: {path!r} names no entry; write {section}.<name>")
    return path


def _explicit_fields(header: Mapping, *, where: str) -> dict:
    """The field paths one header sets for the workspace, validated and sorted."""
    explicit = {}
    for key, value in header.items():
        path = str(key)
        if path in SOURCE_KEYS:
            continue
        explicit[_field_path(path)] = value
    if header.get("intent") == "replace" and explicit:
        raise ValueError(
            f"{where}: intent 'replace' stands a complete table alone and inherits "
            f"nothing; remove {', '.join(sorted(explicit))}")
    return dict(sorted(explicit.items()))


def routing_source(document) -> dict | None:
    """The provenance header one routing document declares, validated.

    ``document`` is a parsed routing mapping or routing YAML text. The result is
    ``None`` for a document with no ``routing_source`` key — every legacy full
    file — and otherwise the verified provenance of a materialized one:
    ``pack``, ``template``, ``version``, ``digest`` (the pinned default
    document's SHA-256), ``materialized`` (this file's own table digest),
    ``intent`` (one of :data:`INTENTS`) and ``explicit`` (every field path the
    workspace set for itself, with its value).

    A header missing a provenance key, a digest that is not a ``sha256``, an
    unknown intent, an ambiguous or unresolvable field path and an explicit
    field on a replacement table are each refused by name.
    """
    if isinstance(document, str):
        document = parse_routing_yaml(document)
    if not isinstance(document, Mapping):
        raise ValueError("routing configuration must be a mapping")
    if SOURCE_KEY not in document:
        return None
    header = document[SOURCE_KEY]
    if not isinstance(header, Mapping):
        raise ValueError(f"{SOURCE_KEY} must be a mapping of provenance keys")
    missing = [key for key in SOURCE_KEYS if key not in header]
    if missing:
        raise ValueError(
            f"{SOURCE_KEY}: missing {', '.join(missing)}; a materialized document "
            f"records {', '.join(SOURCE_KEYS)}")
    return {
        "pack": _text(header["pack"], where=f"{SOURCE_KEY}.pack"),
        "template": _text(header["template"], where=f"{SOURCE_KEY}.template"),
        "version": _text(header["version"], where=f"{SOURCE_KEY}.version"),
        "digest": _digest_text(header["digest"], where=f"{SOURCE_KEY}.digest"),
        "materialized": _digest_text(header["materialized"],
                                     where=f"{SOURCE_KEY}.materialized"),
        "intent": _intent(header["intent"], where=f"{SOURCE_KEY}.intent"),
        "explicit": _explicit_fields(header, where=SOURCE_KEY),
    }


def _table_digest(table: Mapping) -> str:
    """The canonical digest of one routing table, its provenance header excluded.

    Formatting, comments and key order do not change it; a changed value does.
    This is the identity a materialized document records about itself, so an
    edit made after materialization is visible without reading a second file.
    """
    body = {key: value for key, value in table.items() if key != SOURCE_KEY}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _scalar_text(value, *, where: str) -> str:
    """One routing scalar as a single YAML line that reads back as itself."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if not isinstance(value, str) or value != value.strip():
        raise ValueError(f"{where} must be a string with no surrounding whitespace")
    if value.isdigit():
        # A version label or any other all-digit value stays a string: this
        # module reads one back either way, and another YAML reader would not.
        return json.dumps(value)
    return _config_scalar(value, where=where)


def _render_table(table: Mapping) -> list[str]:
    """The body lines of one routing table, in the canonical schema order."""
    unknown = sorted(set(table) - set(TOP_LEVEL_KEYS))
    if unknown:
        raise ValueError(
            f"cannot render unknown top-level key(s) {', '.join(unknown)}; "
            f"expected {', '.join(TOP_LEVEL_KEYS)}")
    lines: list[str] = []
    if table.get("name") is not None:
        lines.append(f"name: {_scalar_text(table['name'], where='name')}")
    lines.append(f"default_route: {_scalar_text(table.get('default_route'), where='default_route')}")
    for section in ("defaults_by_role", "aliases", "omp_roles"):
        entries = table.get(section) or {}
        if not isinstance(entries, Mapping):
            raise ValueError(f"{section} must be a mapping of names to values")
        if not entries:
            continue
        lines.append(f"{section}:")
        for name, value in sorted(entries.items()):
            lines.append(f"  {name}: {_scalar_text(value, where=f'{section}.{name}')}")
    routes = table.get("routes") or {}
    if not isinstance(routes, Mapping) or not routes:
        raise ValueError("a routing document defines no routes")
    lines.append("routes:")
    for name, entry in sorted(routes.items()):
        if not isinstance(entry, Mapping):
            raise ValueError(f"routes.{name} must be a mapping of fields")
        unknown_fields = sorted(set(entry) - set(ROUTE_FIELDS))
        if unknown_fields:
            raise ValueError(
                f"routes.{name}: unknown field(s) {', '.join(unknown_fields)}; "
                f"expected {', '.join(ROUTE_FIELDS)}")
        lines.append(f"  {name}:")
        for attribute in ROUTE_FIELDS:
            value = entry.get(attribute)
            if value is None:
                continue
            lines.append(f"    {attribute}: "
                         f"{_scalar_text(value, where=f'routes.{name}.{attribute}')}")
    return lines


def render_routing_yaml(table, *, source=None) -> str:
    """Render one routing table, and its optional provenance header, as YAML text.

    ``table`` is a raw routing document (the form :func:`parse_routing_yaml`
    returns); ``source`` is a provenance header (see :func:`routing_source`), or
    ``None`` for a plain document. Every scalar is written so that it reads back
    as itself, and a value or key this schema does not declare is refused rather
    than dropped. ``parse_routing_yaml`` of the result is the same table.
    """
    if isinstance(table, str):
        table = parse_routing_yaml(table)
    if not isinstance(table, Mapping):
        raise ValueError("routing configuration must be a mapping")
    if _is_normalized(table):
        raise ValueError("render the routing document text, not a normalized table")
    lines: list[str] = []
    if source is not None:
        header = routing_source({SOURCE_KEY: source}) or {}
        lines.append(f"{SOURCE_KEY}:")
        for key in SOURCE_KEYS:
            lines.append(f"  {key}: {_scalar_text(header[key], where=f'{SOURCE_KEY}.{key}')}")
        for path, value in header["explicit"].items():
            lines.append(f"  {path}: {_scalar_text(value, where=f'{SOURCE_KEY}.{path}')}")
    lines.extend(_render_table({key: value for key, value in table.items()
                                if key != SOURCE_KEY}))
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class RoutingDefault:
    """One pinned routing default: its identity and its document text.

    ``otto.templates.pinned_routing`` reads it out of the pack a workspace's
    organisation template is published by; :func:`plan_routing` accepts it, its
    mapping form, ``bytes`` or the document text itself.
    """

    text: str
    pack: str = ""
    template: str = ""
    version: str = ""
    digest: str = ""
    source: str = ""

    def to_dict(self) -> dict:
        return {"pack": self.pack, "template": self.template, "version": self.version,
                "digest": self.digest, "source": self.source, "text": self.text}


def _pinned_default(value, *, where: str = "default") -> RoutingDefault:
    """One pinned default, however the caller holds it."""
    if isinstance(value, RoutingDefault):
        return value
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"{where} is not UTF-8 text: {exc}") from None
    if isinstance(value, str):
        return RoutingDefault(text=value,
                              digest=hashlib.sha256(value.encode("utf-8")).hexdigest())
    if isinstance(value, Mapping):
        if {"pack", "template", "version", "digest", "text"} <= set(value):
            text = value["text"]
            if not isinstance(text, str):
                raise ValueError(f"{where}: text must be the document's YAML text")
            digest = _digest_text(value["digest"], where=f"{where}.digest")
            if hashlib.sha256(text.encode("utf-8")).hexdigest() != digest:
                raise ValueError(
                    f"{where}: digest {digest[:12]} is not the digest of the "
                    "document that was read")
            return RoutingDefault(text=text, pack=str(value["pack"]),
                                  template=str(value["template"]),
                                  version=str(value["version"]), digest=digest,
                                  source=str(value.get("source", "")))
        text = render_routing_yaml(value)
        return RoutingDefault(text=text,
                              digest=hashlib.sha256(text.encode("utf-8")).hexdigest())
    raise ValueError(
        f"{where} must be routing YAML text, a routing mapping, or the mapping "
        "otto.templates.pinned_routing returns")


@dataclass(frozen=True)
class RoutingPlan:
    """What one materialization would write — computed without writing anything.

    ``table`` is the effective, normalized routing table readers use, and
    ``document`` the exact text :func:`materialize_routing` writes: the plan's
    provenance header plus the table. ``previous`` is the workspace's own table
    as it stands, or ``None`` when the workspace has no document yet;
    ``local_edits`` are the field paths where that table differs from the
    incoming default, in path order.
    """

    path: Path
    intent: str
    default: RoutingDefault
    explicit: tuple[tuple[str, object], ...]
    before: str
    previous: dict | None
    local_edits: tuple[str, ...]
    table: dict
    document: str

    @property
    def changed(self) -> bool:
        """Whether writing the plan would change the document's bytes."""
        return self.before != hashlib.sha256(self.document.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        """A JSON-ready summary: identity, intent, explicit fields and change."""
        return {"path": str(self.path), "intent": self.intent,
                "source": {"pack": self.default.pack, "template": self.default.template,
                           "version": self.default.version,
                           "digest": self.default.digest},
                "explicit": [[path, value] for path, value in self.explicit],
                "local_edits": list(self.local_edits), "before": self.before,
                "changed": self.changed}


def _diff_paths(default_table: Mapping, local_table: Mapping) -> tuple[str, ...]:
    """The field paths where ``local_table`` differs from ``default_table``."""
    found: set[str] = set()

    def walk(path: str, default_value, local_value) -> None:
        if isinstance(default_value, Mapping) and isinstance(local_value, Mapping):
            for key in set(default_value) | set(local_value):
                walk(f"{path}.{key}" if path else str(key),
                     default_value.get(key, _MISSING), local_value.get(key, _MISSING))
            return
        if default_value != local_value:
            found.add(path)

    walk("", default_table, local_table)
    return tuple(sorted(found))


def _copy_table(table: Mapping) -> dict:
    """A routing table copied deep enough to edit: its sections and their entries.

    The default a workspace materializes from is shared with its caller, so an
    edit made while merging must never reach back into it.
    """
    return {section: ({name: dict(entry) if isinstance(entry, Mapping) else entry
                       for name, entry in value.items()}
                      if isinstance(value, Mapping) else value)
            for section, value in table.items()}


def _merge_table(default_table: Mapping, explicit: Mapping) -> dict:
    """The default table with each explicit field set over it; the input is untouched."""
    table = _copy_table(default_table)
    for path, value in explicit.items():
        section, _, rest = path.partition(".")
        if _FIELD_SECTIONS.get(section) == 0:
            table[section] = value
            continue
        name, _, attribute = rest.rpartition(".")
        if _FIELD_SECTIONS.get(section) == 2:
            entry = table.setdefault(section, {})
            if not isinstance(entry, dict):
                raise ValueError(f"{section} must be a mapping of routes")
            route = entry.setdefault(name, {})
            if not isinstance(route, dict):
                raise ValueError(f"{section}.{name} must be a mapping of fields")
            route[attribute] = value
            continue
        entries = table.setdefault(section, {})
        if not isinstance(entries, dict):
            raise ValueError(f"{section} must be a mapping of names to values")
        entries[rest] = value
    return table


def _check_alias_references(table: Mapping, *, where: str) -> None:
    """Refuse a route whose ``model`` names nothing this table resolves.

    A route's ``model`` is either an alias declared beside it or a concrete
    ``provider/model`` id. A bare word that is neither is a reference to an
    alias this table does not declare — dangling — and is refused here rather
    than written into a workspace, where every reader would treat it as a
    literal model id.
    """
    aliases = table.get("aliases") or {}
    for name, entry in (table.get("routes") or {}).items():
        if not isinstance(entry, Mapping):
            continue
        model = entry.get("model")
        if not isinstance(model, str) or model in aliases or "/" in model:
            continue
        raise ValueError(
            f"{where}: routes.{name}.model names {model!r}, which resolves to no "
            f"alias and to no provider/model id; declared aliases: "
            f"{', '.join(sorted(aliases)) or '(none)'}")


def plan_routing(workspace, default, *, path=None, intent=None, explicit=None) -> RoutingPlan:
    """Compute the workspace-local document one pinned default would materialize.

    ``workspace`` is the workspace directory and ``default`` the pinned default
    of the organisation template it selected (``otto.templates.pinned_routing``,
    or its document text). Nothing is written: the returned
    :class:`RoutingPlan` carries the effective table readers use, the exact
    document text, and the identity of the default it came from.

    ``intent`` is one of :data:`INTENTS` and ``explicit`` a mapping of field
    paths (``routes.S.model``) to the values the workspace keeps for itself.
    ``None`` adopts what the workspace's own document declares — for a document
    with no provenance, ``inherit`` with nothing explicit.

    A workspace that already keeps a document of its own is never overwritten on
    a guess: a document materialized here and edited since (its table digest no
    longer matches the one recorded), and a document with no provenance at all,
    are refused until the caller states ``intent`` or ``explicit``. The refusal
    comes before any write, as do an ambiguous field path, a header naming a
    different pack or template, a dangling alias or route reference, an invalid
    role default and a table missing a rubric band.
    """
    if intent is not None:
        intent = _intent(intent, where="intent")
    if explicit is not None:
        if not isinstance(explicit, Mapping):
            raise ValueError("explicit must be a mapping of field paths to values")
        explicit = {_field_path(str(name)): value for name, value in explicit.items()}
    pinned = _pinned_default(default)
    default_table = parse_routing_yaml(pinned.text)
    target = Path(path) if path is not None else Path(workspace) / DEFAULT_FILENAME
    try:
        before_bytes = target.read_bytes()
    except FileNotFoundError:
        before_bytes = None
    except OSError as exc:
        raise ValueError(f"{target}: {exc}") from None
    previous = (parse_routing_yaml(before_bytes.decode("utf-8"))
                if before_bytes is not None else None)
    if previous is not None:
        # Refuse a malformed local document here, before any write touches it.
        normalize_routing(previous, path=target,
                          sha256=hashlib.sha256(before_bytes).hexdigest())
    local_table = (None if previous is None
                   else {key: value for key, value in previous.items() if key != SOURCE_KEY})
    header = None if previous is None else routing_source(previous)
    if header is not None:
        if pinned.template and (header["pack"], header["template"]) != (pinned.pack,
                                                                       pinned.template):
            raise ValueError(
                f"{target}: materialized from {header['pack']}/{header['template']}, "
                f"not {pinned.pack}/{pinned.template}; detach the local table or "
                "replace it deliberately")
    edited = False
    if previous is not None:
        edited = header is None or _table_digest(local_table) != header["materialized"]
    if edited and intent is None and explicit is None:
        if header is None:
            raise ValueError(
                f"{target}: this workspace already keeps its own routing document, "
                "which records no provenance; state intent= to adopt, keep or "
                "customize it")
        raise ValueError(
            f"{target}: edited since it was materialized from "
            f"{header['pack']}/{header['template']}@{header['version']} (recorded "
            f"table digest {header['materialized'][:12]}, now "
            f"{_table_digest(local_table)[:12]}); state intent= to keep the table "
            "alone, or explicit= to keep named fields")
    chosen_intent = intent or (header["intent"] if header is not None else "inherit")
    if explicit is not None:
        chosen = dict(explicit)
    elif header is not None:
        chosen = dict(header["explicit"])
    else:
        chosen = {}
    if chosen_intent == "replace":
        if local_table is None:
            raise ValueError(
                f"{target}: intent 'replace' keeps the workspace's own complete "
                "table, and this workspace has none")
        if chosen:
            raise ValueError(
                "intent 'replace' inherits nothing, so it takes no explicit fields; "
                "edit the workspace's own table instead")
        document_table = dict(local_table)
    else:
        document_table = _merge_table(default_table, chosen)
    document = render_routing_yaml(document_table, source={
        "pack": pinned.pack, "template": pinned.template, "version": pinned.version,
        "digest": pinned.digest, "materialized": _table_digest(document_table),
        "intent": chosen_intent, **chosen})
    # The document must read back as itself before anything is written.
    written = parse_routing_yaml(document)
    table = normalize_routing(written)
    missing = missing_required_routes(table)
    if missing:
        raise ValueError(
            f"{target}: no route names rubric band(s) {', '.join(missing)}; name a "
            f"route for each of {', '.join(REQUIRED_RUBRIC_ROUTES)}")
    _check_alias_references({key: value for key, value in written.items()
                             if key != SOURCE_KEY}, where=str(target))
    return RoutingPlan(path=target, intent=chosen_intent, default=pinned,
                       explicit=tuple(sorted(chosen.items())),
                       before=("" if before_bytes is None
                               else hashlib.sha256(before_bytes).hexdigest()),
                       previous=local_table,
                       local_edits=(() if local_table is None
                                    else _diff_paths(default_table, local_table)),
                       table=table, document=document)


def materialize_routing(workspace, default, *, path=None, intent=None, explicit=None) -> RoutingPlan:
    """Write the workspace-local ``model-routing.yaml`` a pinned default materializes.

    :func:`plan_routing` computes and validates everything first, so a broken
    reference, an ambiguous target or an undecided local edit is refused before
    a single byte is written. The document is then written whole and moved into
    place atomically, and the plan is returned; a write that would change
    nothing leaves the file untouched.
    """
    plan = plan_routing(workspace, default, path=path, intent=intent, explicit=explicit)
    if plan.changed:
        _write_atomic(plan.path, plan.document)
    return plan


def _write_atomic(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` in one move, creating the directory if needed."""
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.",
                                         suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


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


def _register_routing_readers() -> None:
    """Hand the routing readers to :mod:`otto.checks` at import.

    §2 forbids ``engine`` from importing ``packs``: the ``model_routing`` and
    ``allocation_valid`` checks read the ``model-routing.yaml`` document this
    pack owns, so the engine carries the seam between them.  The composition
    root reconciles it on first use; see ``otto.bootstrap.composition``.
    """
    from ..checks import register_routing_readers
    register_routing_readers(DEFAULT_FILENAME, REQUIRED_RUBRIC_ROUTES,
                             load_routing, missing_required_routes)


_register_routing_readers()


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    exits.run(main)
