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
from pathlib import Path

from otto.runtime import routing as routing_mod

__all__ = ["RESERVED_KEYS", "load_profile", "assignment", "instructions",
           "permit_fragment", "main"]

#: Profile keys that are structure rather than routes.
RESERVED_KEYS = ("name", "path", "sha256", "default_route", "defaults_by_role",
                 "aliases", "routes")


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


def permit_fragment(profile):
    """The managed selector for a new permit, bound to the routing file's hash.

    Astrid resolves this selector locally against the same ``model-routing.yaml``;
    a changed file (a different ``sha256``) is a different profile, so a permit
    is never retrofitted onto a partially redefined profile.
    """
    return {"routing_sha256": profile["sha256"], "managed_profile": profile["name"]}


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
