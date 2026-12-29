"""The ``delivery`` pack's dispatch declaration surface (home: :mod:`otto.core.dispatch_manifest`).

P3-F1i lifted the ``[dispatch]`` manifest *reader* into ``core``: §2 forbids a
``workspace`` module importing a ``packs`` module, and ``otto.config`` (workspace)
must read a ``[dispatch]`` manifest at load, so the reader — its dataclasses, the
located parser, ``load_manifest`` and the board-form validator — has one home in
:mod:`otto.core.dispatch_manifest`, the leaf beneath both callers.  This module
keeps the pack's own path importable (the tests, the flat ``otto.dispatch_config``
alias and the ``dev/`` workspace, which also runs under the pinned released Otto
where the flat module is native) and keeps the one function that is genuinely the
pack's: :func:`parse_admission`, which validates a *resolved* capacity topology
against the pack's own coordinator types.
"""
from collections.abc import Mapping  # noqa: F401  (published via otto.dispatch_config)
from dataclasses import dataclass  # noqa: F401  (published via otto.dispatch_config)
from pathlib import Path
import re  # noqa: F401  (published via otto.dispatch_config)

from ...core.dispatch_manifest import (  # noqa: F401
    EVENT_KINDS,
    CadenceReference,
    DecisionKind,
    DispatchManifest,
    EventForm,
    Forms,
    KnownRedDeclaration,
    Move,
    ObligationDeclaration,
    Parser,
    Pool,
    Route,
    SignalDeclaration,
    Status,
    ViewDeclaration,
    load_manifest,
    missing_signal_routes,
    parse_cadence_reference,
    parse_command_decision_kinds,
    parse_decision_kinds,
    parse_health_thresholds,
    parse_known_red,
    parse_manifest,
    parse_obligations,
    parse_pools,
    parse_routes,
    parse_signals,
    parse_views,
    validate_board_forms,
)
from ...core.dispatch_vocabulary import canonical_scope, frozen  # noqa: F401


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
