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

Resolution precedence for the file itself is explicit ``path`` →
``OTTO_MODEL_ROUTING`` → ``<workspace>/model-routing.yaml`` → the operator's
``~/.omp/agent/model-routing.yaml``. Resolution fails closed: an unknown route
or a missing file raises, and no value is silently substituted.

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
from pathlib import Path

__all__ = [
    "DEFAULT_FILENAME",
    "ENV_VAR",
    "ROUTE_FIELDS",
    "RUBRIC_BANDS",
    "missing_rubric_bands",
    "TRANSPORTS",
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
    "route_summary_lines",
    "format_routing_table",
    "routing_instructions",
    "main",
]

#: The file every consumer looks for inside a workspace.
DEFAULT_FILENAME = "model-routing.yaml"

#: The environment variable that names an explicit routing file.
ENV_VAR = "OTTO_MODEL_ROUTING"

#: The optional fields a route entry may carry; ``model`` is required.
ROUTE_FIELDS = ("model", "effort", "transport", "delegate_to", "read_only",
                "independent", "use_for", "strength")

#: The four reasoning-strength bands ``guidance/settings.md`` names, in order.
RUBRIC_BANDS: tuple[str, ...] = ("N", "X", "S", "T")

#: The transports a route may declare.
TRANSPORTS = ("native", "cli")

#: The keys a routing document may carry at the top level.
TOP_LEVEL_KEYS = ("name", "default_route", "defaults_by_role", "aliases", "routes")

#: Keys that are structure rather than routes; a route may not reuse one.
_RESERVED_ROUTE_NAMES = frozenset(TOP_LEVEL_KEYS) | {"routing_sha256", "managed_profile"}

#: A single YAML mapping key: no spaces, no punctuation that would need quoting.
_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@+-]*$")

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

    A quoted value keeps its quotes here; :func:`_scalar` checks the closing
    quote and only then accepts the comment that may follow it.
    """
    if text[:1] in ("'", '"'):
        return text.strip()
    return _strip_comment(text).strip()


def _scalar(text: str, line: int) -> object:
    """One scalar: a quoted string, ``true``/``false``, ``null`` or a bare word."""
    value = _strip_comment(text).strip()
    if value == "":
        raise ValueError(f"expected a value at line {line}")
    if value[0] in ("'", '"'):
        quote = value[0]
        end = _closing_quote(value, quote)
        if end is None:
            raise ValueError(f"unterminated {quote} scalar at line {line}")
        inner = value[1:end]
        trailing = _strip_comment(value[end + 1:]).strip()
        if trailing:
            raise ValueError(f"unexpected text after a quoted scalar at line {line}: {trailing[:24]!r}")
        return inner.replace("''", "'") if quote == "'" else _unescape(inner, line)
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


def _text(value, *, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} must be a non-empty string")
    return value.strip()


def _route_entry(route: str, entry) -> dict:
    """Validate and normalize one ``routes.<name>`` entry."""
    if not isinstance(entry, Mapping):
        raise ValueError(f"routes.{route} must be a mapping of fields")
    unknown = sorted(set(entry) - set(ROUTE_FIELDS) - {"role", "provider", "model_id"})
    if unknown:
        raise ValueError(
            f"routes.{route}: unknown field(s) {', '.join(unknown)}; "
            f"expected {', '.join(ROUTE_FIELDS)}")
    model = _text(entry.get("model"), where=f"routes.{route}.model")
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
    strength = entry.get("strength")
    if strength is None:
        strength = ""
    elif not isinstance(strength, str) or not strength.strip():
        raise ValueError(f"routes.{route}.strength must be a non-empty string")
    else:
        strength = strength.strip()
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
        "strength": strength,
    }


def normalize_routing(data, *, path=None, sha256: str | None = None) -> dict:
    """Validate a parsed routing document and normalize every entry.

    Returns ``{name, path, sha256, default_route, defaults_by_role, aliases,
    routes}``. Every route entry carries ``{role, model, provider, model_id,
    effort, transport, delegate_to, read_only, independent, use_for}``. An
    already-normalized document passes through unchanged.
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
    default_route = data.get("default_route")
    if default_route is not None:
        default_route = _text(default_route, where="default_route")

    defaults_by_role = {}
    for role, value in _mapping(data.get("defaults_by_role"), where="defaults_by_role").items():
        defaults_by_role[str(role)] = _text(value, where=f"defaults_by_role.{role}")

    aliases = {}
    for alias, value in _mapping(data.get("aliases"), where="aliases").items():
        aliases[str(alias)] = _text(value, where=f"aliases.{alias}")

    raw_routes = _mapping(data.get("routes"), where="routes")
    if not raw_routes:
        raise ValueError("routing configuration defines no routes")
    routes = {str(route): _route_entry(str(route), entry)
              for route, entry in raw_routes.items()}
    clash = sorted(set(routes) & _RESERVED_ROUTE_NAMES)
    if clash:
        raise ValueError(
            f"route name(s) {', '.join(clash)} collide with the routing keys "
            f"{', '.join(sorted(_RESERVED_ROUTE_NAMES))}")
    for route, entry in routes.items():
        target = entry["delegate_to"]
        if target is not None and target not in routes:
            raise ValueError(
                f"routes.{route}.delegate_to names unknown route {target!r}; "
                f"available routes: {', '.join(sorted(routes))}")
    return {
        "name": name,
        "path": str(path) if path is not None else None,
        "sha256": sha256,
        "default_route": default_route,
        "defaults_by_role": defaults_by_role,
        "aliases": aliases,
        "routes": routes,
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


def missing_rubric_bands(routing) -> list[str]:
    """The rubric bands no route in ``routing`` names or covers with ``strength``.

    ``routing`` may be a normalized document, a raw mapping or YAML text.
    Returns the bands of :data:`RUBRIC_BANDS` (``N``, ``X``, ``S``, ``T``), in
    order, that are neither a route name nor any route's ``strength`` value.
    """
    table = _normalize_optional(routing) or {}
    routes = table.get("routes") or {}
    covered = set(routes)
    for entry in routes.values():
        if isinstance(entry, Mapping):
            covered.add(str(entry.get("strength") or "").strip())
    return [band for band in RUBRIC_BANDS if band not in covered]


# --------------------------------------------------------------------------- #
# Locating and loading
# --------------------------------------------------------------------------- #
def find_routing_file(*, path=None, workspace=None, env=None) -> Path | None:
    """The first routing file that exists, in precedence order.

    Explicit ``path`` → ``OTTO_MODEL_ROUTING`` → ``<workspace>/model-routing.yaml``
    → ``~/.omp/agent/model-routing.yaml``. A source that is named but absent
    returns ``None``; a lower-precedence source is never substituted for it.
    """
    environ = os.environ if env is None else env
    candidates: list[Path] = []
    if path is not None:
        candidates.append(Path(path))
    else:
        from_env = environ.get(ENV_VAR)
        if from_env:
            candidates.append(Path(from_env))
        elif workspace is not None:
            candidates.append(Path(workspace) / DEFAULT_FILENAME)
        else:
            candidates.append(Path.home() / ".omp" / "agent" / DEFAULT_FILENAME)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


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
        "strength": "",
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
    strengths = {name: str(entry.get("strength") or "")
                 for name, entry in table["routes"].items()}
    bands = any(strengths.values())
    columns = ["Route", "Model"] + (["Strength"] if bands else []) + [
        "Effort", "Transport", "Flags", "Use for"]
    lines = [f"**{title}** — `{source}`" + (f" (sha256 `{sha[:12]}`)" if sha else ""), "",
             "| " + " | ".join(columns) + " |",
             "| " + " | ".join("---" for _ in columns) + " |"]
    for name, entry in sorted(table["routes"].items()):
        flags = ", ".join(_flags(entry)) or "—"
        cells = [f"`{name}`", f"`{entry['model']}`"]
        if bands:
            cells.append(strengths[name] or "—")
        cells += [entry["effort"], entry["transport"], flags, entry["use_for"] or "—"]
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
# CLI
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m otto.runtime.routing",
        description="Read model-routing.yaml: show routes or resolve one binding.")
    parser.add_argument("--file", default=None, help=f"an explicit {DEFAULT_FILENAME}")
    parser.add_argument("--workspace", default=None,
                        help=f"a directory holding {DEFAULT_FILENAME}")
    parser.add_argument("--route", default=None, help="a route name defined in the file")
    parser.add_argument("--role", default=None, help="a role whose default route to resolve")
    parser.add_argument("--json", action="store_true", help="print JSON, not a table")
    return parser


def _selected_route(table: dict, name: str) -> str:
    """A role's default route when ``name`` is a role, else the name itself."""
    return table["defaults_by_role"].get(name, name)


def main(argv: list[str] | None = None) -> int:
    """Print the routing table, or resolve one route; ``2`` on a refusal."""
    parser = build_parser()
    args = parser.parse_args(argv)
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
