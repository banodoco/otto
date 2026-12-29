"""Versioned, located dispatch declaration parser.

Only names and literals are accepted. Runtime registrations are resolved
against the existing DT rule registry by dispatch_ports; no import paths or
expression evaluation are supported.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
import re
from .dispatch_types import frozen, canonical_scope
from .dispatch_events import EventForm, Forms, EVENT_KINDS


@dataclass(frozen=True)
class DecisionKind:
    id: str
    source: str
    resolver: str
    allowed_gate_ids: tuple[str, ...]
    authority: str


@dataclass(frozen=True)
class Status:
    id: str
    source: str
    terminal: bool
    next_mover: str
    charge: str


@dataclass(frozen=True)
class Move:
    id: str
    source: str
    event: str
    from_statuses: tuple[str, ...]
    to: str
    guard: str


@dataclass(frozen=True)
class ViewDeclaration:
    id: str
    source: str
    scope: str
    window_seconds: int
    metrics: tuple[str, ...]
    signals: tuple[str, ...]
    owed_by: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "metrics", tuple(self.metrics))
        object.__setattr__(self, "signals", tuple(self.signals))


@dataclass(frozen=True)
class SignalDeclaration:
    id: str
    source: str
    predicate: str
    subject_key: str
    owner: str
    clear: str
    action: str
    due: Mapping
    threshold_ref: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "due", frozen(self.due))


@dataclass(frozen=True)
class ObligationDeclaration:
    """One signal routed to one owning role with its escalation chain (TD-6b)."""
    id: str
    source: str
    signal: str
    owner: str
    clear: str
    action: str
    due: Mapping
    escalation: tuple[str, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "due", frozen(self.due))
        object.__setattr__(self, "escalation", tuple(self.escalation))

    def __getitem__(self, key):
        return getattr(self, key)


@dataclass(frozen=True)
class KnownRedDeclaration:
    source: str
    record_binding: str
    steward: str
    matcher: str


@dataclass(frozen=True)
class Route:
    """One dispatchable route: host/account/model with its own limit and state (TD-2a)."""
    id: str
    source: str
    host: str
    account: str
    model_binding: str
    allowed_work: tuple[str, ...]
    capabilities: tuple[str, ...]
    limit: object
    state: str
    fallback: str
    until: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "allowed_work", tuple(self.allowed_work))
        object.__setattr__(self, "capabilities", tuple(self.capabilities))

    def __getitem__(self, key):
        return getattr(self, key)


@dataclass(frozen=True)
class Pool:
    """One serialized capacity pool carrying pool-local lane/start limits (TD-2a)."""
    id: str
    source: str
    routes: tuple[str, ...]
    limit: object
    coordinator_binding: str
    store: str
    custody_lock_dir: str
    lane_limits: Mapping
    new_starts_per_slot: Mapping

    def __post_init__(self):
        object.__setattr__(self, "routes", tuple(self.routes))
        object.__setattr__(self, "lane_limits", frozen(self.lane_limits))
        object.__setattr__(self, "new_starts_per_slot", frozen(self.new_starts_per_slot))

    def __getitem__(self, key):
        return getattr(self, key)


@dataclass(frozen=True)
class CadenceReference:
    """A reference to HB-3's one slot table; no copied minutes (TD-2a)."""
    source: str
    slot_table: str

    def __getitem__(self, key):
        return getattr(self, key)


@dataclass(frozen=True)
class DispatchManifest:
    path: str
    bindings: Mapping
    scope: Mapping
    forms: Forms
    statuses: Mapping
    moves: tuple[Move, ...]
    readiness: Mapping
    decision_kinds: Mapping
    pools: Mapping
    routes: Mapping
    other: Mapping
    known_red: KnownRedDeclaration | None = None

    def __post_init__(self):
        for name in ("bindings", "scope", "statuses", "moves", "readiness",
                     "decision_kinds", "pools", "routes", "other"):
            object.__setattr__(self, name, frozen(getattr(self, name)))


_RULE = re.compile(r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)*")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]*")
_KINDS = frozenset({"condition-confirmed", "no-new-failures", "forward-proof",
                    "holder-chain", "claims-carried", "known-red"})


class Parser:
    def __init__(self, source):
        self.source = source

    def fail(self, key, detail):
        raise self.source.error(tuple(key), detail)

    def table(self, data, key, required, optional=()):
        if not isinstance(data, dict):
            self.fail(key, "dispatch declaration must be a table")
        for k in data:
            if k not in required and k not in optional:
                self.fail((*key, k), f"unknown dispatch field {k!r}")
        for k in required:
            if k not in data:
                self.fail((*key, k), f"missing required dispatch field {k!r}")
        return data

    def text(self, value, key, pattern=None):
        if not isinstance(value, str) or not value.strip() or value != value.strip():
            self.fail(key, "expected nonempty string")
        if pattern is not None and not pattern.fullmatch(value):
            self.fail(key, "invalid declared identifier")
        return value

    def strings(self, value, key, *, nonempty=True, pattern=None):
        if not isinstance(value, list) or (nonempty and not value):
            self.fail(key, "expected " + ("nonempty " if nonempty else "") + "array of strings")
        result = tuple(self.text(v, (*key, i), pattern) for i, v in enumerate(value))
        if len(set(result)) != len(result):
            self.fail(key, "duplicate declared identifier")
        return result

    def rule(self, value, key):
        return self.text(value, key, _RULE)

    def boolean(self, value, key):
        if type(value) is not bool:
            self.fail(key, "expected boolean")
        return value

    def limit(self, value, key):
        if value != "unlimited" and (type(value) is not int or value < 0):
            self.fail(key, "expected nonnegative integer or unlimited")
        return value

    def named(self, data, name, required, optional=()):
        if not isinstance(data, list):
            self.fail((name,), "expected an array of named tables")
        found = {}
        for i, entry in enumerate(data):
            key = (name, i)
            item = self.table(entry, key, {"id", "source", *required}, optional)
            ident = self.text(item["id"], (*key, "id"), _ID)
            if ident in found:
                self.fail((*key, "id"), f"duplicate {name} id {ident!r}")
            self.text(item["source"], (*key, "source"))
            found[ident] = (key, item)
        return found

    def rules(self, table, key, names):
        for name in names:
            self.rule(table[name], (*key, name))

    def due(self, raw, key):
        self.table(raw, key, (), {"seconds", "elapsed_opportunities", "role"})
        if set(raw) == {"seconds"}:
            n = raw["seconds"]
        elif set(raw) == {"elapsed_opportunities", "role"}:
            n = raw["elapsed_opportunities"]
            self.text(raw["role"], (*key, "role"), _ID)
        else:
            self.fail(key, "due requires seconds or elapsed_opportunities with role")
        if type(n) is not int or n <= 0:
            self.fail(key, "due amount must be a positive integer")


def parse_decision_kinds(raw, source):
    """Common closed decision-kind declarations, not command-specific readers."""
    p = Parser(source)
    result = {}
    gates = {}
    for ident, (key, item) in p.named(raw, "decision_kinds",
            {"resolver", "allowed_gate_ids", "authority"}).items():
        if ident not in _KINDS:
            p.fail((*key, "id"), "unknown decision kind")
        p.rules(item, key, ("resolver", "authority"))
        allowed = p.strings(item["allowed_gate_ids"], (*key, "allowed_gate_ids"), pattern=_ID)
        if ident == "condition-confirmed" and item["resolver"] != "dispatch.condition-confirmed":
            p.fail((*key, "resolver"), "condition-confirmed must bind dispatch.condition-confirmed")
        # A manual gate belongs exclusively to its condition reader.
        for gate in allowed:
            if gate in gates and "condition-confirmed" in (ident, gates[gate]):
                p.fail((*key, "allowed_gate_ids"), f"manual readiness gate {gate!r} belongs to condition-confirmed only")
            gates[gate] = ident
        result[ident] = DecisionKind(ident, item["source"], item["resolver"], allowed, item["authority"])
    return frozen(result)


def parse_command_decision_kinds(decisions, source):
    """Validate only the command-owned declarations after the common parser."""
    from .dispatch_decisions import GATE_PREFIX
    p = Parser(source)
    for kind, prefix in GATE_PREFIX.items():
        if kind not in decisions:
            continue
        row = decisions[kind]
        if row.resolver != "dispatch." + kind:
            p.fail(("decision_kinds", kind, "resolver"), "resolver: expected dispatch." + kind)
        if any(not gate.startswith(prefix) for gate in row.allowed_gate_ids):
            p.fail(("decision_kinds", kind, "allowed_gate_ids"), "allowed_gate_ids: gate must belong to " + prefix)
    return decisions


def parse_known_red(raw, source):
    """The single known-red register binding and its steward fallback owner."""
    from .dispatch_known_red import valid_owner_ref
    p = Parser(source)
    row = p.table(raw, ("known_red",), {"source", "record_binding", "steward", "matcher"})
    p.text(row["source"], ("known_red", "source"))
    p.rules(row, ("known_red",), ("record_binding", "matcher"))
    if not valid_owner_ref(row["steward"]):
        p.fail(("known_red", "steward"),
               "known-red steward must be a canonical actor or role ref")
    return KnownRedDeclaration(row["source"], row["record_binding"], row["steward"], row["matcher"])


def parse_health_thresholds(raw, source):
    """The HB-4 threshold source reference consumed by health-based signals."""
    p = Parser(source)
    row = p.table(raw, ("health",), {"source", "thresholds"})
    p.text(row["source"], ("health", "source"))
    p.rule(row["thresholds"], ("health", "thresholds"))
    return frozen(row)


def parse_cadence_reference(raw, source):
    """The single HB-3 slot-table reference; cadence values stay in HB-3."""
    p = Parser(source)
    row = p.table(raw, ("cadence",), {"source", "slot_table"})
    p.text(row["source"], ("cadence", "source"))
    p.rule(row["slot_table"], ("cadence", "slot_table"))
    return CadenceReference(row["source"], row["slot_table"])


def _canonical_lane(name):
    return name if name.startswith("lane:") else "lane:" + name


def parse_routes(raw, source):
    """Closed route declarations; a held-until route carries its UTC instant."""
    p = Parser(source)
    result = {}
    for ident, (key, row) in p.named(raw, "routes",
            {"host", "account", "model_binding", "allowed_work", "capabilities",
             "limit", "state", "fallback"}, {"until"}).items():
        for k in ("host", "account", "model_binding", "state", "fallback"):
            p.text(row[k], (*key, k), _ID)
        allowed = p.strings(row["allowed_work"], (*key, "allowed_work"))
        capabilities = p.strings(row["capabilities"], (*key, "capabilities"), nonempty=False)
        p.limit(row["limit"], (*key, "limit"))
        if row["state"] not in {"available", "limited", "held-until"} \
                or ("until" in row) != (row["state"] == "held-until"):
            p.fail((*key, "state"), "invalid route state/until")
        until = None
        if "until" in row:
            from .dispatch_types import utc
            try:
                until = utc(row["until"]).isoformat().replace("+00:00", "Z")
            except (ValueError, TypeError) as exc:
                p.fail((*key, "until"), str(exc))
        result[ident] = Route(ident, row["source"], row["host"], row["account"],
                              row["model_binding"], allowed, capabilities,
                              row["limit"], row["state"], row["fallback"], until)
    for ident, route in result.items():
        if route.fallback not in result:
            p.fail(("routes", ident, "fallback"),
                   f"fallback route {route.fallback!r} is not declared")
    return frozen(result)


def parse_pools(raw, source, routes=None):
    """Closed pool declarations plus the RS1.5 topology validator (TD-2a).

    One pool per canonical route/account; pool-local lane and new-start
    limits are explicit maps keyed by canonical lane; no limit is shared
    across independent pools and no global limit declaration exists in
    the closed schema. Every lane named in one pool-local map must be
    named in the other, so a lane that can allocate in the pool has an
    explicit entry in both. TD-2b revalidates the verified coordinator,
    store and custody identities behind these declarations.
    """
    p = Parser(source)
    result = {}
    route_owner = {}
    account_owner = {}
    stores = {}
    custody_dirs = {}
    coordinators = {}
    for ident, (key, row) in p.named(raw, "pools",
            {"routes", "limit", "coordinator_binding", "store", "custody_lock_dir",
             "lane_limits", "new_starts_per_slot"}).items():
        members = p.strings(row["routes"], (*key, "routes"), pattern=_ID)
        p.limit(row["limit"], (*key, "limit"))
        for k in ("coordinator_binding", "store", "custody_lock_dir"):
            p.text(row[k], (*key, k))
        for k in ("store", "custody_lock_dir"):
            path = Path(row[k])
            if path.is_absolute() or ".." in path.parts or path == Path("."):
                p.fail((*key, k), "expected contained durable path")
        lane_maps = {}
        for k in ("lane_limits", "new_starts_per_slot"):
            if not isinstance(row[k], dict):
                p.fail((*key, k), "expected pool-local map")
            seen = {}
            for lane, limit in row[k].items():
                p.text(lane, (*key, k, lane), _ID)
                p.limit(limit, (*key, k, lane))
                canonical = _canonical_lane(lane)
                if canonical in seen:
                    p.fail((*key, k, lane),
                           f"aliased duplicate lane {lane!r} in pool-local map")
                seen[canonical] = lane
            lane_maps[k] = seen
        if set(lane_maps["lane_limits"]) != set(lane_maps["new_starts_per_slot"]):
            p.fail(key, "each lane in a pool needs an explicit entry in both "
                        "lane_limits and new_starts_per_slot")
        for route_id in members:
            if route_id in route_owner:
                p.fail((*key, "routes"),
                       f"overlapping-capacity-pools: route {route_id!r} is already "
                       f"in pool {route_owner[route_id]!r}")
            route_owner[route_id] = ident
            if routes is not None and route_id in routes:
                account = routes[route_id].account
                if account in account_owner and account_owner[account] != ident:
                    p.fail((*key, "routes"),
                           f"overlapping-capacity-pools: account {account!r} is "
                           f"already in pool {account_owner[account]!r}")
                account_owner[account] = ident
            if routes is not None and route_id not in routes:
                p.fail((*key, "routes"), f"pool names undeclared route {route_id!r}")
        if row["store"] in stores:
            p.fail((*key, "store"),
                   f"capacity store {row['store']!r} is already used by pool "
                   f"{stores[row['store']]!r}")
        stores[row["store"]] = ident
        coordinators.setdefault(row["coordinator_binding"], ident)
        if len(coordinators) > 1:
            p.fail((*key, "coordinator_binding"),
                   "all pools in a workspace share one custody coordinator")
        custody_dirs.setdefault(row["custody_lock_dir"], ident)
        if len(custody_dirs) > 1:
            p.fail((*key, "custody_lock_dir"),
                   "all pools in a workspace share one custody_lock_dir")
        result[ident] = Pool(ident, row["source"], members, row["limit"],
                             row["coordinator_binding"], row["store"],
                             row["custody_lock_dir"], frozen(row["lane_limits"]),
                             frozen(row["new_starts_per_slot"]))
    if routes:
        for route_id in routes:
            if route_id not in route_owner:
                p.fail(("routes", route_id),
                       f"route {route_id!r} belongs to no pool; every dispatchable "
                       f"route belongs to exactly one pool")
    return frozen(result)



def parse_admission(manifest, binding):
    """Validate the *resolved* v1 topology before a coordinator can write.

    The workspace's trusted binding resolver supplies canonical route/account
    identities and one provisioned local writer domain; a spelling in TOML
    is not evidence that a local file is the shared coordinator.
    """
    from .dispatch_capacity import CoordinatorBinding, CapacityRefusal
    import os
    from itertools import combinations

    def refuse(detail, code="capacity-coordinator-unavailable"):
        raise CapacityRefusal(code, detail)

    if not isinstance(binding, CoordinatorBinding) or not binding.authority:
        refuse("no verified coordinator binding")
    if manifest.scope["workspace"] != binding.workspace:
        refuse("coordinator belongs to another workspace")
    if type(binding.generation) is not int or binding.generation < 1:
        refuse("unverified coordinator binding generation")
    root = Path(binding.root)
    guard = Path(binding.custody_dir)
    if (not root.is_absolute() or root.resolve(strict=True) != root
            or not root.is_dir() or not guard.is_absolute()
            or guard.resolve(strict=True) != guard or not guard.is_dir()
            or not guard.is_relative_to(root)):
        refuse("unverified durable root or custody directory")
    st = guard.stat()
    if (st.st_dev, st.st_ino) != binding.custody_identity:
        refuse("custody directory no longer has the verified identity")
    if set(binding.store_ids) != set(manifest.pools):
        refuse("store identities do not cover the declared pools")
    if len(set(binding.store_ids.values())) != len(binding.store_ids):
        refuse("distinct pools resolve to the same capacity store")
    routes, accounts, paths = {}, {}, {}
    for pool_id, pool in manifest.pools.items():
        if pool.coordinator_binding != binding.binding:
            refuse(f"{pool.source}: {pool_id} has a different coordinator")
        if (root / pool.custody_lock_dir).resolve(strict=True) != guard:
            refuse(f"{pool.source}: {pool_id} has a different custody domain")
        path = root / pool.store
        # A stored path may not alias another writer domain by symlink, hard
        # link or path normalization. The parent must already be provisioned.
        if (not path.parent.is_dir() or path.resolve() != path
                or not path.is_relative_to(root) or path.is_relative_to(guard)):
            refuse(f"{pool.source}: invalid contained capacity path for {pool_id}")
        if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
            refuse(f"{pool.source}: aliased or nonregular capacity store")
        paths[pool_id] = path
        for route_id in pool.routes:
            route = manifest.routes[route_id]
            canonical_route = binding.route_ids.get(route_id)
            account = binding.account_ids.get(route.account)
            if not canonical_route or not account:
                refuse(f"{route.source}: unresolved route/account identity {route_id}")
            if canonical_route in routes:
                previous = routes[canonical_route]
                refuse(f"{previous[1]} and {pool.source}: route {canonical_route} "
                       f"in {previous[0]} and {pool_id}", "overlapping-capacity-pools")
            routes[canonical_route] = (pool_id, pool.source)
            previous = accounts.get(account)
            if previous is not None and previous[0] != pool_id:
                refuse(f"{previous[1]} and {pool.source}: account {account} "
                       f"in {previous[0]} and {pool_id}", "overlapping-capacity-pools")
            accounts[account] = (pool_id, pool.source)
    for (a, pa), (b, pb) in combinations(paths.items(), 2):
        if pa == pb or (pa.exists() and pb.exists() and os.path.samefile(pa, pb)):
            refuse(f"capacity stores alias: {a} and {b}")
    if set(binding.route_ids) != set(manifest.routes):
        refuse("verified routes do not cover exactly the declared routes")
    locks = {path.with_name(path.name + ".lock") for path in paths.values()}
    if locks & set(paths.values()):
        refuse("a capacity store aliases a pool lock")
    safe = Path(binding.safe_send_path)
    if (not safe.is_absolute() or safe.resolve() != safe or not safe.parent.is_dir()
            or safe == guard / "task-operations.sqlite3"
            or safe in paths.values() or safe in locks or safe.is_relative_to(guard)
            or (safe.exists() and
                (not safe.is_file() or safe.stat().st_nlink != 1))):
        refuse("unverified or aliased safe-send store")
    return frozen(paths)


def parse_views(raw, source):
    """Closed view declarations: a scope, a window, metrics and flag ids."""
    p = Parser(source)
    result = {}
    for ident, (key, item) in p.named(raw, "views",
            {"scope", "window_seconds", "metrics", "signals"}, {"owed_by"}).items():
        try:
            scope = canonical_scope(item["scope"])
        except ValueError as exc:
            p.fail((*key, "scope"), str(exc))
        if type(item["window_seconds"]) is not int or item["window_seconds"] <= 0:
            p.fail((*key, "window_seconds"), "expected positive integer")
        metrics = p.strings(item["metrics"], (*key, "metrics"), nonempty=False, pattern=_ID)
        signals = p.strings(item["signals"], (*key, "signals"), nonempty=False, pattern=_ID)
        owed_by = None
        if "owed_by" in item:
            owed_by = p.text(item["owed_by"], (*key, "owed_by"), _ID)
        result[ident] = ViewDeclaration(ident, item["source"], scope,
                                        item["window_seconds"], metrics, signals, owed_by)
    return frozen(result)


def parse_signals(raw, source):
    """Closed signal declarations; an optional threshold_ref names HB-4's
    registered health-threshold source for health-based predicates."""
    p = Parser(source)
    result = {}
    for ident, (key, item) in p.named(raw, "signals",
            {"predicate", "subject_key", "owner", "clear", "action", "due"},
            {"threshold_ref"}).items():
        for field in ("predicate", "subject_key", "clear"):
            p.rule(item[field], (*key, field))
        for field in ("owner", "action"):
            p.text(item[field], (*key, field), _ID)
        threshold_ref = None
        if "threshold_ref" in item:
            threshold_ref = p.rule(item["threshold_ref"], (*key, "threshold_ref"))
        p.due(item["due"], (*key, "due"))
        result[ident] = SignalDeclaration(ident, item["source"], item["predicate"],
            item["subject_key"], item["owner"], item["clear"], item["action"],
            frozen(item["due"]), threshold_ref)
    return frozen(result)


def _signal_field(signal, name):
    if isinstance(signal, Mapping):
        return signal[name]
    return getattr(signal, name)


def parse_obligations(raw, source, signals=None):
    """Closed obligation declarations routing typed signals to owners (TD-6b).

    Each obligation names exactly one declared signal and must agree with
    that signal's owner, clear predicate, action and due rule; a second
    obligation for the same signal is competing ownership and refuses.
    An obligation naming an undeclared signal refuses as
    ``signal-obligation-missing``. Completeness for signals emitted at
    runtime is enforced by the queue builder (``dispatch_queues``), which
    refuses an emitted signal with no route the same way.
    """
    p = Parser(source)
    result = {}
    owners = {}
    for ident, (key, row) in p.named(raw, "obligations",
            {"signal", "owner", "clear", "action", "due", "escalation"}).items():
        for field in ("owner", "action", "signal"):
            p.text(row[field], (*key, field), _ID)
        p.rule(row["clear"], (*key, "clear"))
        p.due(row["due"], (*key, "due"))
        escalation = p.strings(row["escalation"], (*key, "escalation"),
                                nonempty=False, pattern=_ID)
        if row["signal"] in owners:
            p.fail((*key, "signal"),
                   f"duplicate obligation for signal {row['signal']!r} "
                   f"(already routed by {owners[row['signal']]!r})")
        owners[row["signal"]] = ident
        if signals is not None:
            signal = signals.get(row["signal"]) if isinstance(signals, Mapping) else None
            if signal is None:
                p.fail((*key, "signal"),
                       f"signal-obligation-missing: obligation {ident!r} names "
                       f"undeclared signal {row['signal']!r}")
            if any(row[k] != _signal_field(signal, k)
                   for k in ("owner", "action", "clear")) \
                    or dict(row["due"]) != dict(_signal_field(signal, "due")):
                p.fail(key, "obligation must agree with its declared signal")
        result[ident] = ObligationDeclaration(ident, row["source"], row["signal"],
                                              row["owner"], row["clear"], row["action"],
                                              frozen(row["due"]), escalation)
    return frozen(result)


def missing_signal_routes(signals, obligations):
    """Declared signal ids with no obligation route, in declaration order."""
    routed = set()
    for decl in (obligations or {}).values():
        routed.add(decl["signal"] if isinstance(decl, Mapping) else decl.signal)
    return tuple(sid for sid in signals if sid not in routed)


def parse_manifest(raw, source):
    p = Parser(source)
    required = {"version", "bindings", "scope", "forms", "statuses", "moves",
                "readiness", "decision_kinds"}
    optional = {"routes", "pools", "cadence", "health", "known_red", "views", "signals", "obligations"}
    p.table(raw, (), required, optional)
    if type(raw["version"]) is not int or raw["version"] != 1:
        p.fail(("version",), "unsupported dispatch version; expected integer 1")

    bindings = p.table(raw["bindings"], ("bindings",), {"source", "cards", "actors", "authority", "boards", "proofs"},
                       {"capacity_observer", "promotion", "decision_authority", "command_store",
                        "command_inputs",
                        # Retired: commands record task events. Still accepted so one
                        # manifest serves a workspace pinned to an earlier release.
                        "projection"})
    p.text(bindings["source"], ("bindings", "source"))
    p.rules(bindings, ("bindings",), set(bindings) - {"source"})
    command_bindings = {"command_store", "command_inputs", "promotion", "decision_authority"}
    if {"command_store", "command_inputs"} & set(bindings):
        missing = command_bindings - set(bindings)
        if missing:
            p.fail(("bindings",), "missing command binding " + sorted(missing)[0])
        if len({bindings[key] for key in command_bindings}) != len(command_bindings):
            p.fail(("bindings",), "command ports require distinct named bindings")
    scope = p.table(raw["scope"], ("scope",), {"source", "workspace", "release_lane_relation",
                    "lane_project_relation", "task_owner_binding"})
    p.text(scope["source"], ("scope", "source"))
    try:
        if not canonical_scope(scope["workspace"]).startswith("workspace:"):
            raise ValueError("expected workspace scope")
    except ValueError as exc:
        p.fail(("scope", "workspace"), str(exc))
    for k in ("release_lane_relation", "lane_project_relation", "task_owner_binding"):
        p.text(scope[k], ("scope", k), _ID)

    forms = []
    kinds = set()
    for ident, (key, row) in p.named(raw["forms"], "forms",
            {"board_type", "event_kind", "schema", "formatter"}).items():
        for k in ("board_type", "event_kind", "schema", "formatter"):
            p.text(row[k], (*key, k))
        if row["event_kind"] in kinds:
            p.fail((*key, "event_kind"), "duplicate kind registration")
        try:
            forms.append(EventForm(row["board_type"], row["event_kind"], row["schema"], row["formatter"]))
        except ValueError as exc:
            p.fail(key, str(exc))
        kinds.add(row["event_kind"])
    if not forms:
        p.fail(("forms",), "at least one form required")

    statuses = {}
    for ident, (key, row) in p.named(raw["statuses"], "statuses",
            {"terminal", "next_mover", "charge"}).items():
        p.rules(row, key, ("next_mover", "charge"))
        statuses[ident] = Status(ident, row["source"], p.boolean(row["terminal"], (*key, "terminal")),
                                 row["next_mover"], row["charge"])
    if not statuses:
        p.fail(("statuses",), "at least one status required")
    moves = []
    signatures = set()
    for ident, (key, row) in p.named(raw["moves"], "moves", {"event", "from", "to", "guard"}).items():
        p.rule(row["guard"], (*key, "guard"))
        event = p.text(row["event"], (*key, "event"), _ID)
        if event not in kinds or event not in EVENT_KINDS:
            p.fail((*key, "event"), "moving event has no registered form")
        start = p.strings(row["from"], (*key, "from"), pattern=_ID)
        to = p.text(row["to"], (*key, "to"), _ID)
        if to not in statuses:
            p.fail((*key, "to"), "unknown destination status")
        for name in start:
            if name not in statuses:
                p.fail((*key, "from"), f"unknown origin status {name!r}")
            if statuses[name].terminal and name != to:
                p.fail((*key, "from"), "terminal status cannot be reopened")
            signature = (event, name, row["guard"])
            if signature in signatures:
                p.fail((*key, "from"), "conflicting duplicate move")
            signatures.add(signature)
        moves.append(Move(ident, row["source"], event, start, to, row["guard"]))

    decisions = parse_command_decision_kinds(parse_decision_kinds(raw["decision_kinds"], source), source)
    readiness = p.table(raw["readiness"], ("readiness",), {"source", "rules", "condition_decision"})
    p.text(readiness["source"], ("readiness", "source"))
    p.strings(readiness["rules"], ("readiness", "rules"), nonempty=False, pattern=_RULE)
    if readiness["condition_decision"] != "condition-confirmed" or "condition-confirmed" not in decisions:
        p.fail(("readiness", "condition_decision"), "manual readiness must bind the declared condition-confirmed kind")

    routes = parse_routes(raw.get("routes", []), source)
    pools = parse_pools(raw.get("pools", []), source, routes)

    known_red = parse_known_red(raw["known_red"], source) if "known_red" in raw else None
    if known_red is not None and "known-red" in decisions:
        if known_red.matcher != decisions["known-red"].resolver:
            p.fail(("known_red", "matcher"),
                   "known-red matcher must bind the declared known-red resolver")
    other = {}
    if "cadence" in raw:
        other["cadence"] = parse_cadence_reference(raw["cadence"], source)
    if "health" in raw:
        other["health"] = parse_health_thresholds(raw["health"], source)
    other["views"] = parse_views(raw.get("views", []), source)
    other["signals"] = parse_signals(raw.get("signals", []), source)
    for ident, view in other["views"].items():
        for signal_id in view.signals:
            if signal_id not in other["signals"]:
                p.fail(("views", ident, "signals"),
                       f"view {ident!r} names undeclared signal {signal_id!r}")
    other["obligations"] = parse_obligations(raw.get("obligations", []), source,
                                              other["signals"])
    return DispatchManifest(source.path, bindings, scope, Forms(forms), statuses,
                            tuple(moves), readiness, decisions, pools, routes, other,
                            known_red=known_red)


def load_manifest(path, *, display_path=None):
    from ...config import read_declaration
    raw, source = read_declaration(path, display_path=display_path)
    return parse_manifest(raw, source)


def _validate_board_forms(manifest, extra_types):
    """The board-form validator half of the ``[dispatch]`` reader seam (§2)."""
    from .dispatch_ports import validate_board_forms
    validate_board_forms(manifest.forms, extra_types)


def _register_dispatch_reader() -> None:
    """Hand the ``[dispatch]`` reader back to :mod:`otto.config` at import.

    §2 forbids ``workspace`` from importing ``packs``, so ``otto.config`` reads a
    ``[dispatch]`` manifest through the seam instead of importing this module.
    The import is deferred so ``otto.config`` is fully defined first.
    """
    from ...config import register_dispatch_manifest_reader
    register_dispatch_manifest_reader(load_manifest, _validate_board_forms)


_register_dispatch_reader()
