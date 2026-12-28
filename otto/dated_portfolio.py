"""Audience-specific, read-only projection of explicitly granted local sources.

The private registry is supplied by a trusted caller. A registry entry alone
never permits a read. No private snapshot crosses the source projection boundary.
"""
from __future__ import annotations

from datetime import datetime, timezone
from graphlib import TopologicalSorter
from hashlib import sha256
from pathlib import Path, PurePosixPath
import re
import tomllib
from zoneinfo import ZoneInfo

from . import dated_source as source
from .dated_source import NAME

SCHEMA = "otto.dated-portfolio.v1"
_REGISTRY = {"schema", "audience", "max_age_seconds", "source"}
_SOURCE = {"workspace", "root", "grant_sha256"}
_GRANT = {"schema", "workspace", "audience", "alias", "revision", "observed_at",
          "expires_at", "paths", "item"}
_DATES = ("plan_day", "not_before", "target", "deadline", "check_at")
_GROUPS = ("initiative", "project", "block")
_PLAN_FIELDS = ("kind", "priority")
_STATES = {"done", "held", "unknown", "waiting", "proposed", "later", "ready", "offered",
           "acknowledged", "refused", "declined", "block", "record"}
_UNAVAILABLE = (ValueError, KeyError, TypeError, OSError, OverflowError, RecursionError)


def _require(ok):
    if not ok:
        raise ValueError("invalid portfolio input")


def _fields(row, required, optional=()):
    _require(isinstance(row, dict) and required <= row.keys() <= required.union(optional))


def _name(value):
    _require(isinstance(value, str) and NAME.fullmatch(value))
    return value


def _digest(value):
    _require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value))
    return value


def _unique(values):
    _require(isinstance(values, list) and all(isinstance(s, str) for s in values))
    _require(len(values) == len(set(values)))
    return values


def _control(path):
    """Read exact UTF-8 bytes with the same no-links walk as source inputs."""
    _require(path.is_absolute() and ".." not in path.parts and path.name)
    with source._directory(Path(path.anchor)) as fd:
        return source._read(fd, PurePosixPath(*path.parts[1:]))


def _relative(value):
    _require(isinstance(value, str) and value.isprintable() and not value.startswith("~"))
    path = PurePosixPath(value)
    _require(path.parts and not path.is_absolute() and str(path) == value
             and "\\" not in value and ":" not in value
             and all(part.strip() == part and not part.startswith(".") for part in path.parts))
    return path


def _registry(text, audience):
    data = tomllib.loads(text)
    _fields(data, _REGISTRY, {"actor"})
    _require(data["schema"] == "otto.dated-registry.v1" and data["audience"] == _name(audience))
    _require(type(data["max_age_seconds"]) is int and data["max_age_seconds"] > 0)
    if "actor" in data:
        source.actor(data["actor"])
    _require(isinstance(data["source"], list) and data["source"])
    graph, roots = {}, set()
    for entry in data["source"]:
        _fields(entry, _SOURCE, {"parents"})
        name = _name(entry["workspace"])
        root = entry["root"]
        if root != ".":
            _relative(root)
        _require(name not in graph and root not in roots)
        _digest(entry["grant_sha256"])
        graph[name] = _unique(entry.get("parents", []))
        roots.add(root)
    _require(all(parent in graph for parents in graph.values() for parent in parents))
    TopologicalSorter(graph).prepare()  # Membership validates shape, never permission.
    return data


def _grant_text(root, audience, entry):
    text = _control(root / ".dated-grants" / (audience + ".toml"))
    _require(sha256(text.encode("utf-8")).hexdigest() == entry["grant_sha256"])
    return text


def _grant(root, entry, registry, now):
    audience = registry["audience"]
    grant = tomllib.loads(_grant_text(root, audience, entry))
    _fields(grant, _GRANT, {"actor"})
    # An invalid v1 rule must never start sharing data after a reader upgrade.
    planning = grant["schema"] == "otto.dated-grant.v2"
    _require((planning or grant["schema"] == "otto.dated-grant.v1") and grant["audience"] == audience
             and grant["workspace"] == entry["workspace"]
             and grant.get("actor") == registry.get("actor"))
    _name(grant["alias"])
    _digest(grant["revision"])
    observed = source.instant(grant["observed_at"])
    _require(observed <= now < source.instant(grant["expires_at"])
             and (now - observed).total_seconds() < registry["max_age_seconds"])
    paths = _unique(grant["paths"])
    _require(paths)
    home = PurePosixPath(entry["root"])
    nested = [PurePosixPath(other["root"]) for other in registry["source"]
              if other is not entry and PurePosixPath(other["root"]).is_relative_to(home)]
    for path in paths:
        relative = _relative(path)
        _require(relative.name == "commitments.toml"
                 and not any((home / relative).is_relative_to(child) for child in nested))
    _require(isinstance(grant["item"], list))
    allowed = {"state", "source_zone", *_DATES}
    if planning:
        allowed.update(_PLAN_FIELDS)
    refs, aliases = set(), set()
    for rule in grant["item"]:
        _fields(rule, {"ref", "id", "summary", "fields"}, _GROUPS if planning else ())
        for key in _GROUPS:
            if key in rule:
                _name(rule[key])
        ref, alias = rule["ref"], _name(rule["id"])
        _require(isinstance(ref, str) and ref.startswith(entry["workspace"] + "::")
                 and "*" not in ref and ref not in refs and alias not in aliases)
        refs.add(ref)
        aliases.add(alias)
        label = rule["summary"]
        _require(isinstance(label, str) and 0 < len(label) <= 160 and label == label.strip()
                 and label.isprintable() and not any(c in label for c in "/\\<>[]`@:#*"))
        fields = set(_unique(rule["fields"]))
        _require({"state"} <= fields <= allowed)
        if "source_zone" in fields:
            _require(fields.intersection(("deadline", "target", "check_at", "not_before")))
    return grant


def _project(root, entry, registry, *, at, zone, now):
    """Only this local step can see the graph, actual keys and actor identities."""
    from .dated_work import date_flags, snapshot

    grant = _grant(root, entry, registry, now)
    # Viewer time and zone must not act as probes on a private predecessor,
    # withheld start, or historical receipt. Only the approved dates below
    # are projected at the viewer's time. Status is a current observation.
    trusted = now.astimezone(timezone.utc).isoformat()
    view = snapshot(root, grant["paths"], at=trusted, zone="UTC", observed_at=trusted)
    _require(view["schema"] == "otto.dated-work.v1"
             and view["private"] is True and view["dispatch"] is False
             and view["workspace"] == grant["workspace"] and view["revision"] == grant["revision"]
             and set(view["coverage"]) == set(grant["paths"])
             and view["zone"] == "UTC" and view["at"] == view["observed_at"] == trusted)
    by_ref = {row["ref"]: row for row in view["items"]}
    _require(len(by_ref) == len(view["items"]))
    permitted = []
    for rule in grant["item"]:
        row = by_ref[rule["ref"]]
        if "actor" in grant and row["actor"] != grant["actor"]:
            continue
        _require(row["state"] in _STATES)
        dates = {key: row[key] for key in _DATES if key in rule["fields"] and key in row}
        # A visible outcome may have private timing. Recompute flags rather
        # than copying the flags, inherited starts or ranking of the full row.
        # A civil day can expose the private UTC offset through its flag
        # transitions. Resolve those boundaries only with a separate grant.
        if ("source_zone" in rule["fields"] and row.get("source_zone")
                and any(k != "plan_day" and len(v) == 10 for k, v in dates.items())):
            dates["source_zone"] = row["source_zone"]
        flags = date_flags(dates, at=at, zone=zone) if dates else []
        state = row["state"]
        if state == "later":
            if "starts_later" not in date_flags(dates, at=trusted, zone="UTC"):
                state = "waiting"
        # Groups are public labels supplied by the grant, never inferred
        # from a source key or membership. Rank does not expose its origin.
        groups = {key: rule[key] for key in _GROUPS if key in rule}
        plan = {key: row[key] for key in _PLAN_FIELDS if key in rule["fields"] and key in row}
        permitted.append(dict(workspace=grant["alias"], id=rule["id"], summary=rule["summary"],
                              state=state, date_flags=flags, **dates, **groups, **plan))
    return permitted


def _still_current(root, entry, registry):
    # A previous sibling may have changed while another was being evaluated.
    # Recheck source bytes without evaluating the graph a second time.
    audience = registry["audience"]
    grant = tomllib.loads(_grant_text(root, audience, entry))
    current = source.read_sources(root, grant["paths"])
    _require(current["revision"] == grant["revision"] and current["workspace"] == entry["workspace"])
    _grant_text(root, audience, entry)


def _collect(manifest, text, registry, *, now, at, zone):
    # Read each declared source once, even in a diamond. No parent expands
    # another source's permission and no aggregate is a source.
    pending = []
    partial = False
    for entry in registry["source"]:
        root = manifest.parent / entry["root"]
        try:
            rows = _project(root, entry, registry, at=at, zone=zone, now=now)
            pending.append((root, entry, rows))
        except _UNAVAILABLE:
            partial = True

    groups = {}
    for root, entry, rows in pending:
        try:
            _still_current(root, entry, registry)
        except _UNAVAILABLE:
            partial = True
            continue
        if rows:
            alias = rows[0]["workspace"]
            if alias in groups:
                # Neither colliding projection wins by registry order.
                partial = True
                groups[alias] = []
            else:
                groups[alias] = rows
    _require(_control(manifest) == text)
    items = [row for rows in groups.values() for row in rows]
    items.sort(key=lambda row: (row["workspace"], row["id"]))
    return items, partial


def portfolio(manifest, *, at, zone, audience, observed_at=None, actor=None):
    """Project granted rows for a trusted clock and audience, without caching.

    The trusted host may supply observed_at for a fixed observation. Never
    accept that clock from a viewer. The requested at selects the display day.
    A requested actor must already be bound by the registry and its grants.
    Invalid registries and calls fail. Individual source refusals have only
    one observable signal, the generic partial flag.
    """
    try:
        # Browsing the past or future must never turn back the grant clock.
        now = datetime.now(timezone.utc) if observed_at is None else source.instant(observed_at)
        day = source.instant(at).astimezone(ZoneInfo(zone)).date().isoformat()
        path = Path(manifest).absolute()
        text = _control(path)
        registry = _registry(text, audience)
        if actor is not None:
            _require(source.actor(actor) == registry.get("actor"))
        items, partial = _collect(path, text, registry, at=at, zone=zone, now=now)
        return dict(schema=SCHEMA, audience=audience, at=at, zone=zone, day=day,
                    observed_at=now.astimezone(timezone.utc).isoformat(),
                    partial=partial, items=items, dispatch=False)
    except _UNAVAILABLE:
        pass  # Strip even the exception context, which may contain private paths.
    raise ValueError("invalid portfolio registry or request")
