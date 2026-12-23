"""Read a workspace's managed model profile from ``model-routing.yaml``.

The profile is data, not code: routes, models, efforts, transports and the
instruction text for each route all come from the workspace's routing file (see
:mod:`otto.runtime.routing`). Nothing here fixes a model id, a route name or a
provider, so a workspace adds, changes or deletes a route by editing YAML.

A request never proves a model ran: this module reports the *requested*
binding and its instructions, cryptographically bound to the routing file's
SHA-256, and never claims observed execution.

The CLI reads one selection off the command line: ``--route`` names a route
outright, ``--role`` resolves that role's declared default, and
``--permit-fragment`` returns the managed selector. A fleet row's own kind
(``lead``, ``trial``) still declares no binding: ``assignment(kind="lead")``
stays ``None`` however the row is named.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from pathlib import Path

from otto.runtime import routing as routing_mod
from otto.runtime import allocation as allocation_runtime
from otto.runtime.context import DISPATCH_MODES

__all__ = ["RESERVED_KEYS", "ALLOCATION_PERMIT_KEY", "PERMIT_VERSION", "BINDING_FIELDS",
           "SELECTION_FIELDS", "PERMIT_KEYS", "WINDOW_SENSITIVE_SOURCES", "PermitError",
           "load_profile", "resolve_start_mode", "assignment", "instructions",
           "permit_fragment", "frozen_permit", "verify_permit", "main"]

#: Profile keys that are structure rather than routes. ``overrides`` is reserved
#: so no route may be named for the centralized pin table.
RESERVED_KEYS = ("name", "path", "sha256", "default_route", "defaults_by_role",
                 "aliases", "routes", "overrides")


#: The permit key that carries the frozen **allocation-aware** sidecar digest
#: (MA-C §2). Dispatch between legacy and allocation-aware permits keys off the
#: ``version`` key, not this one (Rule P2): legacy is never upgraded by
#: inference, so a sidecar key appearing after admission is not silently adopted
#: — it is refused as an unexpected key on a legacy permit.
ALLOCATION_PERMIT_KEY = "allocation_sha256"

#: The integer version an allocation-aware permit carries. A reader refuses a
#: version it does not know rather than guessing (MA-C "Versioned schema").
PERMIT_VERSION = 1

#: The ten keys the canonical route binding carries (MA-C Rule B1); the oracle
#: is ``tests/test_model_routing.py:REQUIRED_FIELDS``. A permit's ``binding``
#: must carry exactly these, with the chosen candidate's values substituted.
BINDING_FIELDS = ("role", "model", "provider", "model_id", "effort", "transport",
                  "delegate_to", "read_only", "independent", "use_for")

#: The frozen ``selection`` fields every allocation-aware permit must carry
#: (MA-C §2). A permit missing one is malformed, not legacy.
SELECTION_FIELDS = ("version", "route", "source", "chosen", "executor", "billing",
                    "target", "routing_sha256", "allocation_sha256", "overrides")

#: The keys an allocation-aware permit adds beyond the legacy selector's two.
#: A permit carrying a ``version`` key must carry all of them (MA-C Rule P3).
PERMIT_KEYS = ("version", ALLOCATION_PERMIT_KEY, "binding", "selection",
               "decision_sha256")


#: The ``select_route`` sources a later credit window can displace: rung 4 (the
#: window itself), rung 5 (a configured preference) and rung 6 (canonical). The
#: three hard sources — an explicit pin and the project/workspace overrides —
#: outrank every window, so a window that appears after admission never changes
#: what they chose, and Rule A2's window half is not checked for them.
WINDOW_SENSITIVE_SOURCES = ("credit_window", "configured_preference", "canonical")


class PermitError(ValueError):
    """A managed permit is refused: drifted, tampered, or for another target.

    Raised by :func:`verify_permit`. There is deliberately no fall-back to the
    canonical binding: a permit that cannot be verified is refused, never
    re-selected (MA-C Rule A2/P3).
    """


def load_profile(workspace=None, name=None, *, path=None, env=None):
    """Select the routing profile for a new managed run.

    ``workspace`` supplies ``<workspace>/model-routing.yaml``; ``name`` names an
    alternative file inside the workspace; ``path`` names one file outright.
    With none of them the routing module's own precedence applies
    (``OTTO_MODEL_ROUTING``, then the operator's agent directory). Never
    rebinds an existing holder: freeze the returned ``sha256`` at admission.
    """
    if path is not None:
        table = routing_mod.load_routing(path=path, env=env)
    elif name is not None:
        base = Path(workspace) if workspace is not None else Path.cwd()
        candidate = Path(str(name))
        if candidate.is_absolute():
            table = routing_mod.load_routing(path=candidate, env=env)
        else:
            table = routing_mod.load_routing(path=base / candidate, env=env)
    else:
        table = routing_mod.load_routing(
            workspace=Path(workspace) if workspace is not None else None, env=env)

    clash = sorted(set(table["routes"]) & set(RESERVED_KEYS))
    if clash:
        raise ValueError(
            f"route name(s) {', '.join(clash)} collide with profile keys "
            f"{', '.join(RESERVED_KEYS)}")
    profile = {
        "name": table["name"],
        "path": table["path"],
        "sha256": table["sha256"],
        "default_route": table["default_route"],
        "defaults_by_role": table["defaults_by_role"],
        "aliases": table["aliases"],
        "routes": table["routes"],
    }
    # Convenient top-level route access: ``profile["N"]["model"]``.
    profile.update({route: dict(entry) for route, entry in table["routes"].items()})
    return profile

def resolve_start_mode(declared=None, *, managed=True, existing=False):
    """The dispatch mode for a managed project (WS-1a).

    A new managed project that declares no start setting resolves to
    ``programmatic`` -- the release default for managed work.  An explicit
    declaration always wins, an existing project keeps its recorded mode, and an
    unmanaged scope stays ``manual``.  An unknown value is refused rather than
    weakened to a default (a typo must never relax the dispatch gate).
    """
    if declared is not None:
        mode = declared
    elif managed and not existing:
        mode = "programmatic"
    else:
        mode = "manual"
    if mode not in DISPATCH_MODES:
        raise ValueError(
            f"unknown dispatch mode {mode!r}: expected one of "
            f"{', '.join(DISPATCH_MODES)}")
    return mode


def _helper_for(profile, binding):
    """Attach the route named by ``delegate_to`` as a bounded helper."""
    target = binding.get("delegate_to")
    if not target:
        return binding
    helper = profile["routes"].get(target)
    if helper is None:
        raise ValueError(
            f"route {binding.get('role')!r} delegates to unknown route {target!r}")
    binding["helper"] = dict(helper)
    return binding


def _route_binding(profile, key):
    if not key or key not in profile["routes"]:
        raise ValueError(
            f"unknown route {key!r}; available routes: "
            f"{', '.join(sorted(profile['routes']))}")
    return _helper_for(profile, dict(profile["routes"][key]))


def assignment(profile, *, kind, route):
    """The requested binding for one kind of row; ``None`` where none applies.

    Reviews have their own identity even when evidence collection is N.
    """
    if kind in {"trial", "lead"}:
        return None
    if kind == "review":
        # The profile names its own review route: the reviewer role default
        # first, then the conventional names every workspace profile shares.
        for candidate in (route, profile["defaults_by_role"].get("reviewer"),
                          "completion_reviewer", "review"):
            if candidate and candidate in profile["routes"]:
                binding = dict(profile["routes"][candidate])
                binding["independent"] = True
                binding["read_only"] = True
                return binding
        raise ValueError(
            "no review route in this profile; set defaults_by_role.reviewer to "
            "one of completion_reviewer, review, or name it as the row's route")
    if kind == "worker":
        key = route or profile["defaults_by_role"].get("worker") or profile["default_route"]
        return _route_binding(profile, key)
    if kind in profile["routes"]:
        return _route_binding(profile, route or kind)
    raise ValueError(
        f"unknown managed assignment kind {kind!r}; expected trial, lead, review, "
        f"worker or a route name ({', '.join(sorted(profile['routes']))})")


def instructions(binding, *, routing=None):
    """The exact first-prompt request for one binding; never a grant."""
    return routing_mod.routing_instructions(binding, routing=routing)


def permit_fragment(profile, *, allocation=None, binding=None):
    """The managed selector for a new permit, bound to the routing file's hash.

    Astrid resolves this selector locally against the same ``model-routing.yaml``;
    a changed file (a different ``sha256``) is a different profile, so a permit
    is never retrofitted onto a partially redefined profile.

    ``allocation`` is the frozen ``selection`` block a launch admitted, and
    ``binding`` its frozen canonical binding (MA-C Rule P1). Supplied, the
    permit becomes **allocation-aware**: it carries the sidecar hash, the permit
    version, the frozen binding and selection, and the ``decision_sha256`` that
    binds them, all additively. Omitted, the permit is byte-for-byte the legacy
    selector, so a caller that knows nothing about allocation is unchanged
    (Rule P2).
    """
    fragment = {"routing_sha256": profile["sha256"], "managed_profile": profile["name"]}
    if allocation is None:
        return fragment
    return frozen_permit(routing_sha256=profile["sha256"],
                         managed_profile=profile["name"],
                         binding=binding, selection=allocation)


def frozen_permit(*, routing_sha256, managed_profile, binding, selection):
    """Mint the allocation-aware permit from one frozen admitted decision.

    This is the separate output MA-C Rule P1 adds beside the legacy selector:
    the version, both source-document hashes, the frozen 10-key ``binding`` and
    ``selection`` verbatim, and the ``decision_sha256`` over exactly those two
    blocks (Rule P4). A caller with no frozen decision uses
    :func:`permit_fragment` alone, whose output never carries the sidecar key.
    """
    if not isinstance(managed_profile, str) or not managed_profile.strip():
        raise PermitError("a frozen permit needs a non-empty managed_profile")
    if not isinstance(routing_sha256, str) or not routing_sha256:
        raise PermitError("a frozen permit needs the frozen routing_sha256")
    if not isinstance(binding, Mapping):
        raise PermitError("a frozen permit needs the frozen binding mapping")
    if not isinstance(selection, Mapping):
        raise PermitError("a frozen permit needs the frozen selection mapping")
    for label, block, fields in (("binding", binding, BINDING_FIELDS),
                                 ("selection", selection, SELECTION_FIELDS)):
        missing = [field for field in fields if field not in block]
        if missing:
            raise PermitError(f"frozen {label} is missing " + ", ".join(missing))
    if selection.get("routing_sha256") != routing_sha256:
        raise PermitError(
            "frozen permit needs a selection whose routing_sha256 matches the "
            "permit's routing_sha256")
    if type(selection.get("version")) is not int \
            or selection.get("version") != PERMIT_VERSION:
        raise PermitError(
            f"frozen permit needs selection.version == {PERMIT_VERSION}")
    frozen_binding = dict(binding)
    frozen_selection = dict(selection)
    return {
        "version": PERMIT_VERSION,
        "routing_sha256": routing_sha256,
        "managed_profile": managed_profile,
        ALLOCATION_PERMIT_KEY: frozen_selection.get(ALLOCATION_PERMIT_KEY),
        "binding": frozen_binding,
        "selection": frozen_selection,
        "decision_sha256": allocation_runtime.decision_digest(frozen_binding,
                                                              frozen_selection),
    }


def _deadline_passed(entry, *, now) -> bool:
    """True when ``entry`` carries an ``until`` deadline ``now`` has reached."""
    until = entry.get("until") if isinstance(entry, Mapping) else None
    if not until:
        return False
    return now >= allocation_runtime.parse_time(until)


def _skipped_window(skipped, *, name, rail):
    """The ``skipped`` entry for credit window ``name`` targeting ``rail``, or ``None``.

    ``allocation.select_route`` records a passed-over window as ``credit window
    <name>: <why>`` against the rail it named, so a window is identified by its
    name *and* its target: a window that now names a different rail is a
    different jump, not the one the frozen decision passed over.
    """
    prefix = f"credit window {name!r}:"
    for item in skipped:
        if not isinstance(item, Mapping) or item.get("rail") != rail:
            continue
        reason = item.get("reason")
        if isinstance(reason, str) and reason.startswith(prefix):
            return item
    return None


def _skip_still_holds(entry, *, cooldowns, now) -> bool:
    """Whether a window's recorded skip reason still holds at ``now``.

    ``allocation._unusable`` skips a window for exactly one of two reasons: its
    rail cannot run on this target, or its billing is paused. The capability
    reason is a static property of the rail on the target the permit was frozen
    for — the target did not change, so it still holds; a billing pause holds
    only while that billing is paused *now*, so a window whose billing cleared
    since admission has become usable and is drift.
    """
    reason = entry.get("reason")
    if "is paused until" not in (reason or ""):
        return True
    billing = entry.get("billing")
    cooldown = cooldowns.get(billing) if isinstance(cooldowns, Mapping) else None
    return isinstance(cooldown, Mapping) and not _deadline_passed(cooldown, now=now)


def _late_drift_reason(selection, *, cooldowns, windows, now) -> str | None:
    """Why the frozen ``selection`` drifted since admission, or ``None``.

    Rule A2 (tightened by ``MA-5f.5``): a cooldown or credit-window change that
    *arises after* the decision was frozen is **refused**, never silently
    re-selected. The frozen ``binding`` is executed as-is only while the live
    allocation state still points at it, so this compares the state a claim
    reads now against the decision the permit froze:

    * a cooldown on the frozen ``billing`` identity that is active now — the
      chosen rail was admitted clear and is now paused;
    * a credit window now active for the route that the ladder would *now*
      prefer over the frozen decision — a window that moved or lapsed under a
      ``credit_window`` decision, or, under a ``configured_preference`` or
      ``canonical`` decision, a window the decision did not record as skipped
      or whose recorded skip no longer holds.

    ``cooldowns`` is the live state's ``cooldowns`` mapping and ``windows`` the
    workspace scope's ``windows`` mapping; ``None`` for either skips that half of
    the check, so a caller that cannot read the state leaves it unverified
    rather than inventing a drift. A route a hard source (an explicit pin, a
    project override or an owner override) pinned is never window-checked: no
    window outranks a pin or an override, so the frozen decision stands whatever
    the windows are now — two active windows included.
    """
    billing = selection.get("billing")
    if cooldowns is not None:
        entry = cooldowns.get(billing) if isinstance(cooldowns, Mapping) else None
        if isinstance(entry, Mapping) and not _deadline_passed(entry, now=now):
            return (f"late drift: billing {billing!r} was admitted clear but is "
                    f"now paused until {entry.get('until')!r}; the launch refuses "
                    f"rather than re-selecting")
    if not isinstance(windows, Mapping):
        return None
    source = selection.get("source")
    if source not in WINDOW_SENSITIVE_SOURCES:
        # An explicit pin, a project override or an owner override is hard: no
        # live window outranks it, so the frozen decision is admitted whatever
        # the windows are now.
        return None
    route = selection.get("route")
    active = sorted(
        (name, entry["routes"][route]) for name, entry in windows.items()
        if isinstance(entry, Mapping)
        and isinstance(entry.get("routes"), Mapping)
        and route in entry["routes"]
        and not _deadline_passed(entry, now=now))
    if len(active) > 1:
        return (f"late drift: credit windows "
                f"{', '.join(name for name, _ in active)} are all active for route "
                f"{route!r}; the launch refuses rather than re-selecting")
    if source == "credit_window":
        frozen_target = selection.get("chosen")
        now_target = active[0][1] if active else None
        if now_target != frozen_target:
            return (f"late drift: route {route!r} was frozen on {frozen_target!r} "
                    f"but the live credit window now names {now_target!r}; the "
                    f"launch refuses rather than re-selecting")
        return None
    # ``configured_preference``/``canonical``: the ladder passed over every
    # window that applied at admission and recorded why. A window live now that
    # the decision did not record — or whose recorded skip no longer holds —
    # would win the ladder today, so the frozen decision has drifted.
    skipped = selection.get("skipped") or ()
    for name, now_target in active:
        entry = _skipped_window(skipped, name=name, rail=now_target)
        if entry is None or not _skip_still_holds(entry, cooldowns=cooldowns, now=now):
            return (f"late drift: credit window {name!r} now names {now_target!r} "
                    f"for route {route!r}, which the frozen decision did not skip; "
                    f"the launch refuses rather than re-selecting")
    return None


def _override_expiry_reason(selection, *, now) -> str | None:
    """Why a frozen centralized override has expired, or ``None``.

    A permit whose frozen ``selection`` names a matched override with an
    ``expires_at`` at or before ``now`` must not be redeemed: the pin has
    lapsed, so the redemption needs a fresh admission rather than a silent
    reroute to the canonical binding. The earliest expiry across the frozen
    entries is the one that bites, so a claim is refused the moment *any*
    matched override has lapsed.
    """
    entries = selection.get("overrides") if isinstance(selection, Mapping) else None
    if not entries:
        return None
    earliest = None
    name = None
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        expires_at = entry.get("expires_at")
        if not expires_at:
            continue
        moment = allocation_runtime.parse_time(expires_at)
        if earliest is None or moment < earliest:
            earliest, name = moment, entry.get("name")
    if earliest is None or now < earliest:
        return None
    return (f"the centralized override {name!r} this permit was frozen under "
            f"expired at {allocation_runtime.format_time(earliest)}; redeem a fresh "
            "admission rather than rerouting")


def verify_permit(permit, *, routing_sha256, allocation_sha256=None, target=None,
                  cooldowns=None, windows=None, now=None):
    """Verify one managed permit against the workspace it is presented to.

    ``routing_sha256`` is the *current* workspace's routing-document digest and
    is required: every permit pins one, so a workspace that cannot produce one
    leaves the pin unverifiable and the permit is refused rather than passed.
    ``allocation_sha256`` is the sidecar digest, or ``None`` when the workspace
    declares no sidecar — ``None`` means *no sidecar* here, not "not checked",
    so a sidecar that appeared or vanished since admission is drift too.
    ``target`` is the executing target (``launch._allocation_target``).

    ``cooldowns`` and ``windows`` are the live allocation state the claim reads
    (``allocation.load_state`` — the global ``cooldowns`` mapping and the
    workspace scope's ``windows`` mapping) and ``now`` the instant to evaluate
    their deadlines at. Supplied, a cooldown or credit-window change that arose
    **after** admission is refused (Rule A2, tightened); ``None`` skips that
    half, so a caller that cannot reach the state leaves it unverified.

    A permit **without** a ``version`` key is the pre-contract two-key legacy
    selector (Rule P2): it is checked against the routing hash alone, never
    consults a sidecar, and any other key on it is refused. An
    allocation-aware permit additionally refuses a drifted sidecar, a shape
    that disagrees with itself, a ``decision_sha256`` that does not match its
    own carried ``binding``/``selection`` (Rule P4), a target other than the one
    frozen at admission, late cooldown/window drift, and a frozen centralized
    override that has passed its ``expires_at`` (a lapsed pin needs a fresh
    admission, never a silent reroute).

    Returns the frozen ``selection`` for an allocation-aware permit, else
    ``None``. Raises :class:`PermitError` — never falls back to canonical.
    """
    if not isinstance(permit, Mapping):
        raise PermitError("permit must be a mapping")
    pinned_routing = permit.get("routing_sha256")
    if not isinstance(pinned_routing, str) or not pinned_routing:
        raise PermitError("permit carries no routing_sha256")
    profile = permit.get("managed_profile")
    if not isinstance(profile, str) or not profile.strip():
        raise PermitError("permit carries no managed_profile")
    if routing_sha256 is None:
        raise PermitError(
            "cannot verify the permit: the workspace declares no routing document")
    if pinned_routing != routing_sha256:
        raise PermitError(
            f"routing drifted: permit is bound to {pinned_routing}, "
            f"the workspace is now {routing_sha256}")

    if "version" not in permit:
        # Rule P2: the pre-contract two-key selector. Legacy is never upgraded
        # by inference, so any extra key (the sidecar key included) is refused.
        extra = sorted(set(permit) - {"routing_sha256", "managed_profile"})
        if extra:
            raise PermitError(
                "legacy permit carries unexpected key(s): " + ", ".join(extra))
        return None

    version = permit["version"]
    if type(version) is not int or version != PERMIT_VERSION:
        raise PermitError(f"unknown permit version {version!r}")
    for field in PERMIT_KEYS:
        if field not in permit:
            raise PermitError(f"allocation-aware permit carries no {field}")
    unexpected = sorted(set(permit) - set(PERMIT_KEYS)
                        - {"routing_sha256", "managed_profile"})
    if unexpected:
        raise PermitError(
            "allocation-aware permit carries unexpected key(s): "
            + ", ".join(unexpected))
    selection = permit["selection"]
    binding = permit["binding"]
    if not isinstance(selection, Mapping):
        raise PermitError("allocation-aware permit carries no selection block")
    if not isinstance(binding, Mapping):
        raise PermitError("allocation-aware permit carries no binding block")
    for label, block, fields in (("selection", selection, SELECTION_FIELDS),
                                 ("binding", binding, BINDING_FIELDS)):
        missing = [field for field in fields if field not in block]
        if missing:
            raise PermitError(f"permit {label} is missing " + ", ".join(missing))
    for label, value in (("permit.version", version),
                         ("selection.version", selection["version"])):
        if type(value) is not int or value != PERMIT_VERSION:
            raise PermitError(f"unknown {label} {value!r}")
    pinned_sidecar = permit[ALLOCATION_PERMIT_KEY]
    for field, claimed in (("routing_sha256", pinned_routing),
                           (ALLOCATION_PERMIT_KEY, pinned_sidecar)):
        if selection.get(field) != claimed:
            raise PermitError(
                f"permit is tampered: selection.{field} is "
                f"{selection.get(field)!r}, the permit claims {claimed!r}")
    if pinned_sidecar != allocation_sha256:
        # ``None`` means *no sidecar*: it never equals a present one, so a
        # sidecar that appeared or vanished since admission is drift too.
        raise PermitError(
            f"allocation sidecar drifted: permit is bound to {pinned_sidecar}, "
            f"the workspace is now {allocation_sha256}")
    try:
        expected = allocation_runtime.decision_digest(binding, selection)
    except (TypeError, ValueError) as exc:
        # A binding/selection carrying a value json cannot serialise is not a
        # decision the permit can bind: refuse it rather than crash the claim.
        raise PermitError(f"permit carries an uncanonical decision: {exc}") from exc
    carried = permit["decision_sha256"]
    if not isinstance(carried, str) or carried != expected:
        raise PermitError(
            "permit is tampered: decision_sha256 does not match the frozen "
            "binding and selection it carries")
    if target is not None and selection["target"] != target:
        raise PermitError(
            f"target drifted: permit was frozen for {selection['target']!r}, "
            f"this launch executes on {target!r}")
    moment = allocation_runtime.utcnow() if now is None \
        else (allocation_runtime.parse_time(now) if isinstance(now, str) else now)
    drift = _late_drift_reason(
        selection, cooldowns=cooldowns, windows=windows, now=moment)
    if drift is not None:
        raise PermitError(drift)
    expired = _override_expiry_reason(selection, now=moment)
    if expired is not None:
        raise PermitError(expired)
    return dict(selection)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=None, help="workspace directory")
    parser.add_argument("--file", default=None,
                        help="an explicit model-routing.yaml (overrides --root)")
    parser.add_argument("--profile", default=None,
                        help="an alternative routing file name inside the workspace")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--route", default=None,
                           help="a route name defined in the routing file")
    selection.add_argument("--role", default=None,
                           help="a role whose default route to resolve (through "
                                "defaults_by_role first)")
    parser.add_argument("--permit-fragment", action="store_true",
                        help="managed profile selector for Astrid, never a complete permit")
    return parser


def _role_selection(profile, name):
    """``(kind, route)`` for one ``--role`` selection: the profile decides.

    ``--role`` resolves through ``defaults_by_role`` first, so a role takes the
    default its own document declares for it (``--role reviewer`` → ``review``,
    ``--role lead`` → the route ``lead`` maps to, usually ``lead``), falls back
    to a route of the same name when the document declares no default for that
    role, and otherwise takes the document's ``default_route``.
    """
    if name in ("reviewer", "review", "completion_reviewer"):
        return "review", None
    route = profile["defaults_by_role"].get(name)
    if route is None and name in profile["routes"]:
        route = name
    return "worker", route or profile["default_route"]


def main():
    parser = build_parser()
    args = parser.parse_args()
    try:
        profile = load_profile(args.root, args.profile, path=args.file)
        if args.permit_fragment:
            result = permit_fragment(profile)
        elif args.route is not None:
            # An explicit route names a binding outright: it is never a row
            # kind, so ``--route lead`` resolves the ``lead`` route and not the
            # fleet's lead row (which declares no binding of its own).
            binding = _route_binding(profile, args.route)
            result = {"requested": binding, "instructions": instructions(binding)}
        elif args.role is not None:
            kind, route = _role_selection(profile, args.role)
            binding = assignment(profile, kind=kind, route=route)
            result = {"requested": binding, "instructions": instructions(binding)}
        else:
            result = profile
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    main()
