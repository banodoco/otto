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

__all__ = ["RESERVED_KEYS", "ALLOCATION_PERMIT_KEY", "PERMIT_VERSION", "PermitError",
           "load_profile", "assignment", "instructions", "permit_fragment",
           "verify_permit", "main"]

#: Profile keys that are structure rather than routes.
RESERVED_KEYS = ("name", "path", "sha256", "default_route", "defaults_by_role",
                 "aliases", "routes")


#: The permit key that marks an **allocation-aware** permit. Its *absence* is
#: what makes a permit legacy (MA-C Rule P2): legacy is never upgraded by
#: inference, so a sidecar added after admission is not silently adopted.
ALLOCATION_PERMIT_KEY = "allocation_sha256"

#: The integer version an allocation-aware permit carries. A reader refuses a
#: version it does not know rather than guessing (MA-C "Versioned schema").
PERMIT_VERSION = 1

#: The frozen ``selection`` fields every allocation-aware permit must carry
#: (MA-C §2). A permit missing one is malformed, not legacy.
SELECTION_FIELDS = ("route", "source", "chosen", "executor", "billing", "target",
                    "routing_sha256", "allocation_sha256")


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


def permit_fragment(profile, *, allocation=None):
    """The managed selector for a new permit, bound to the routing file's hash.

    Astrid resolves this selector locally against the same ``model-routing.yaml``;
    a changed file (a different ``sha256``) is a different profile, so a permit
    is never retrofitted onto a partially redefined profile.

    ``allocation`` is the frozen ``selection`` block a launch admitted (MA-C
    Rule P1). Supplied, the permit becomes **allocation-aware**: it carries the
    sidecar hash, the permit version and the whole frozen selection, all
    additively. Omitted, the permit is byte-for-byte the legacy selector, so a
    caller that knows nothing about allocation is unchanged (Rule P2).
    """
    fragment = {"routing_sha256": profile["sha256"], "managed_profile": profile["name"]}
    if allocation is None:
        return fragment
    if not isinstance(allocation, Mapping):
        raise PermitError("permit allocation must be the frozen selection mapping")
    selection = dict(allocation)
    fragment["version"] = PERMIT_VERSION
    fragment[ALLOCATION_PERMIT_KEY] = selection.get(ALLOCATION_PERMIT_KEY)
    fragment["selection"] = selection
    return fragment


def verify_permit(permit, *, routing_sha256=None, allocation_sha256=None, target=None):
    """Verify one managed permit against the workspace it is presented to.

    ``routing_sha256`` and ``allocation_sha256`` are the *current* workspace's
    hashes — the routing document's, and the allocation sidecar's or ``None``
    when the workspace declares no sidecar. ``None`` for either means "this
    check is not available here"; a mismatch against a value that *is* supplied
    is drift. ``target`` is the executing target (``launch._allocation_target``).

    A permit **without** :data:`ALLOCATION_PERMIT_KEY` is legacy (Rule P2): it
    is checked against the routing hash alone and never consults a sidecar. An
    allocation-aware permit additionally refuses a sidecar that drifted, a
    selection whose own hashes disagree with the permit's (Rule P3 tamper) and
    a target other than the one frozen at admission.

    Returns the frozen ``selection`` for an allocation-aware permit, else
    ``None``. Raises :class:`PermitError` — never falls back to canonical.
    """
    if not isinstance(permit, Mapping):
        raise PermitError("permit must be a mapping")
    pinned_routing = permit.get("routing_sha256")
    if not isinstance(pinned_routing, str) or not pinned_routing:
        raise PermitError("permit carries no routing_sha256")
    if routing_sha256 is not None and pinned_routing != routing_sha256:
        raise PermitError(
            f"routing drifted: permit is bound to {pinned_routing}, "
            f"the workspace is now {routing_sha256}")
    if ALLOCATION_PERMIT_KEY not in permit:
        return None  # legacy: the routing hash alone, no sidecar consulted
    version = permit.get("version", PERMIT_VERSION)
    if version != PERMIT_VERSION:
        raise PermitError(f"unknown permit version {version!r}")
    selection = permit.get("selection")
    if not isinstance(selection, Mapping):
        raise PermitError("allocation-aware permit carries no selection block")
    missing = [field for field in SELECTION_FIELDS if field not in selection]
    if missing:
        raise PermitError("permit selection is missing " + ", ".join(missing))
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
    if target is not None and selection["target"] != target:
        raise PermitError(
            f"target drifted: permit was frozen for {selection['target']!r}, "
            f"this launch executes on {target!r}")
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
