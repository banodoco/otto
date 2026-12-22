"""C8-2: the operator host profile and its four-criteria readiness gate.

A workspace declares *what* runtime it needs (``[runtime]``, C8-1) and an
operator declares *where* work runs by default (``~/.otto/host-profile.toml``).
This module is the second half: it resolves the profile's ``default_host`` and
refuses to select AWS unless the operator has *proven* the four readiness
criteria that make disposable cattle safe.

The reader is not rewritten here. :func:`otto.runtime.launch.load_host_profile`
stays the one parser of the profile file (schema, ``default_host`` /
``default_backend``, ``fallback``, ``backends`` and the raw ``readiness``
table); this module only judges what it read.

Rules, in order:

* **Local is the default and needs no proof.** With no profile — or a profile
  that selects anything but ``aws`` — the default host is the owner's own
  logical machine and nothing is refused. A missing profile never blocks work.
* **AWS is selected only when all four criteria are proven.** A non-interactive
  AWS service identity, versioned fleet infra in git, detached cgroup jobs that
  survive the 30-minute SSM timeout, and verified checkpoint recovery after a
  forced host loss (:data:`READINESS_CRITERIA`).
* **A missing criterion refuses, it does not degrade silently.** With
  ``fallback = "deny"`` (the pairing this contract documents) the resolution is
  ``deny`` and the caller must stop; ``fallback = "allow"`` is the operator's
  explicit choice to run on the owner's machine instead, and it is recorded,
  not assumed.

No AWS call is made and no credential is read: the gate judges a declaration,
never a live account. Inventory and the focused proof live in
``tests/test_host_profile.py``.
"""

from __future__ import annotations


import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from .runtime.launch import (
    HostProfile,
    default_profile_path,
    load_host_profile,
    resolve_backend_name,
)

__all__ = [
    "READINESS_CRITERIA",
    "AWS_HOST",
    "LOCAL_HOST",
    "HOSTS",
    "HostRefused",
    "Readiness",
    "HostResolution",
    "judge_readiness",
    "resolve_default_host",
    "add_arguments",
    "run_host_profile_command",
]

#: The owner's own logical machine: the default, and the only host that needs no proof.
LOCAL_HOST = "local"
#: Disposable AWS cattle, selected only through the readiness gate below.
AWS_HOST = "aws"
HOSTS = (LOCAL_HOST, AWS_HOST)

#: The four readiness criteria, in the order this contract names them. Each key
#: is a boolean the operator proves in the profile's ``[readiness]`` table.
READINESS_CRITERIA: tuple[tuple[str, str], ...] = (
    ("service_identity",
     "a non-interactive AWS service identity"),
    ("versioned_infra",
     "versioned fleet infrastructure in git"),
    ("detached_jobs",
     "detached cgroup jobs surviving the 30-minute SSM timeout"),
    ("checkpoint_recovery",
     "verified checkpoint recovery after a forced host loss"),
)
_CRITERION_NAMES = tuple(name for name, _ in READINESS_CRITERIA)
_CRITERION_HELP = dict(READINESS_CRITERIA)


class HostRefused(ValueError):
    """The profile asks for something the gate cannot resolve safely."""


@dataclass(frozen=True)
class Readiness:
    """The operator's proof of the four criteria; an absent key is *unproven*."""

    proven: Mapping[str, bool] = field(default_factory=dict)

    def holds(self, name: str) -> bool:
        return self.proven.get(name) is True

    def missing(self) -> tuple[str, ...]:
        """The criteria that are not proven, in contract order."""
        return tuple(name for name in _CRITERION_NAMES if not self.holds(name))

    def summary(self) -> str:
        detail = ", ".join(f"{name}={'yes' if self.holds(name) else 'no'}"
                           for name in _CRITERION_NAMES)
        return detail


@dataclass(frozen=True)
class HostResolution:
    """Where work runs by default, and exactly why.

    ``decision`` is ``local`` (the owner's own logical machine), ``aws`` (the
    four criteria hold) or ``deny`` (AWS was requested and a criterion is
    missing under ``fallback = "deny"``). ``host`` is the resolved host for a
    non-denied decision and ``""`` for a refusal.
    """

    decision: str
    host: str
    requested: str
    fallback: str
    profile: str
    readiness: Readiness
    reasons: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.decision != "deny"

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "host": self.host,
            "requested": self.requested,
            "fallback": self.fallback,
            "profile": self.profile,
            "readiness": dict(self.readiness.proven),
            "missing": list(self.readiness.missing()),
            "reasons": list(self.reasons),
        }


def judge_readiness(raw: Mapping[str, Any] | None) -> Readiness:
    """Judge the profile's ``[readiness]`` table; an unknown criterion is refused.

    A value must be a boolean. ``true`` proves the criterion; ``false`` and an
    absent key both leave it unproven, because evidence is what proves.
    """
    table = raw or {}
    if not isinstance(table, Mapping):
        raise HostRefused("readiness must be a table")
    unknown = sorted(str(name) for name in table if str(name) not in _CRITERION_HELP)
    if unknown:
        raise HostRefused("unknown readiness criteria: " + ", ".join(unknown)
                          + "; expected " + ", ".join(_CRITERION_NAMES))
    proven: dict[str, bool] = {}
    for name in _CRITERION_NAMES:
        value = table.get(name)
        if value is None or isinstance(value, bool):
            proven[name] = value is True
        else:
            raise HostRefused(f"readiness.{name} must be true or false, got {value!r}")
    return Readiness(proven=proven)


def resolve_default_host(profile_path: Path | str | None = None) -> HostResolution:
    """Resolve the operator's default host, fail-closed when AWS is requested.

    Local resolution never refuses. An ``aws`` request is refused (``deny``)
    when a readiness criterion is unproven and ``fallback = "deny"``; with
    ``fallback = "allow"`` it degrades to local and says so.
    """
    profile: HostProfile = load_host_profile(profile_path)
    requested = resolve_backend_name(profile.default_backend)
    is_aws = requested == "aws-ec2"
    readiness = judge_readiness(profile.readiness)
    path = profile.path or str(default_profile_path())

    if not is_aws:
        return HostResolution(decision=LOCAL_HOST, host=LOCAL_HOST, requested=requested,
                              fallback=profile.fallback, profile=path, readiness=readiness,
                              reasons=("no profile declares an aws default; "
                                       "running on the owner's own logical machine",))

    missing = readiness.missing()
    if not missing:
        return HostResolution(decision=AWS_HOST, host=AWS_HOST, requested=requested,
                              fallback=profile.fallback, profile=path, readiness=readiness,
                              reasons=("all four readiness criteria are proven",))

    unmet = "; ".join(f"{name} ({_CRITERION_HELP[name]})" for name in missing)
    if profile.fallback == "deny":
        return HostResolution(decision="deny", host="", requested=requested,
                              fallback=profile.fallback, profile=path, readiness=readiness,
                              reasons=(f"aws requested but unproven: {unmet}",))
    return HostResolution(decision=LOCAL_HOST, host=LOCAL_HOST, requested=requested,
                          fallback=profile.fallback, profile=path, readiness=readiness,
                          reasons=(f"aws requested but unproven with fallback=allow: {unmet}",))


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def add_arguments(commands) -> None:
    """Register ``otto host-profile`` on the top-level subparser group."""
    parser = commands.add_parser(
        "host-profile",
        help="resolve the operator's default host through the readiness gate")
    subcommands = parser.add_subparsers(dest="host_profile_command", required=True)
    resolve = subcommands.add_parser(
        "resolve", help="print the resolved default host (local | aws | deny)")
    resolve.add_argument("--profile", type=Path, default=None,
                         help="host profile (default: ~/.otto/host-profile.toml)")
    resolve.add_argument("--json", action="store_true")


def run_host_profile_command(args) -> int:
    """``otto host-profile resolve``: 0 resolved, 1 refused (``deny``)."""
    try:
        resolution = resolve_default_host(getattr(args, "profile", None))
    except HostRefused as exc:
        payload = {"ok": False, "decision": "deny", "reasons": [str(exc)]}
        print(json.dumps(payload, indent=2, sort_keys=True) if getattr(args, "json", False)
              else f"host-profile refused: {exc}")
        return 1
    if getattr(args, "json", False):
        print(json.dumps({"ok": resolution.ok, **resolution.to_dict()}, indent=2, sort_keys=True))
    else:
        print(f"default host: {resolution.decision} "
              f"(requested {resolution.requested}, fallback {resolution.fallback})")
        for reason in resolution.reasons:
            print(f"  - {reason}")
    return 0 if resolution.ok else 1
