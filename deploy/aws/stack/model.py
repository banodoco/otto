"""Stack values for the AWS worker environment (AW-4).

The manifest is the AW-1 deployment manifest (``deploy/aws/plan/preview.py``).
Its ``resources[]`` inventory already splits ``owned`` from ``shared`` and
marks ``persist_at_zero`` / ``delete_on_teardown``; this module turns that
inventory into the immutable values the provisioner reconciles and reports, and
defines the durable stack state an expiry handler can act on with no
coordinator running.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence, Tuple

from .errors import StackError

# Ownership vocabulary, kept identical to the AW-1 planner so one manifest
# reads the same in both modules.
OWNED = "owned"
SHARED = "shared"
OWNERSHIPS = frozenset({OWNED, SHARED})

# Bump when the retained state shape changes incompatibly.
STATE_VERSION = 1


def _deadline_value(value: Any) -> float:
    """A finite epoch deadline, or a refusal — never a silent ``0.0``."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StackError(f"malformed stack state: expires_at {value!r}")
    try:
        moment = float(value)
    except (OverflowError, ValueError) as exc:
        raise StackError(f"malformed stack state: expires_at {value!r}") from exc
    if not math.isfinite(moment):
        raise StackError(f"malformed stack state: expires_at {value!r}")
    return moment


def _text(value: Any) -> str:
    """Return a stripped string for a scalar, or "" for anything else."""

    return value.strip() if isinstance(value, str) else ""


def _flag(entry: Mapping[str, Any], name: str, resource_id: str) -> bool:
    """A strict boolean flag, or a refusal — never ``bool("false") is True``.

    A stringly-typed ``"false"`` (or any other non-bool) must be a refusal:
    coercing it with ``bool()`` would read as ``True`` and delete a resource
    that was meant to be retained.
    """

    value = entry.get(name, False)
    if not isinstance(value, bool):
        raise StackError(
            f"resource {resource_id} has non-boolean {name} {value!r}",
            resource=resource_id,
        )
    return value


def reject_duplicate_ids(resources: Sequence[Resource], *, source: str) -> None:
    """Refuse a repeated ``id`` in one resource inventory.

    A repeated id collapses :meth:`StackState.resource_map` to last-write-wins,
    so teardown and the expiry handler can act on different entries and a
    ``shared`` row can hide an ``owned`` one from the foreign-resource guard.
    """

    seen: set[str] = set()
    duplicates: list[str] = []
    for resource in resources:
        if resource.id in seen:
            duplicates.append(resource.id)
        seen.add(resource.id)
    if duplicates:
        offenders = sorted(set(duplicates))
        raise StackError(
            f"{source}: duplicate resource ids {', '.join(offenders)}",
            resources=offenders,
        )


@dataclass(frozen=True)
class Resource:
    """One resource in the deployment inventory.

    ``persist_at_zero`` marks a resource that must survive teardown as retained
    evidence (for example a log group read by the retrospective report), so a
    resource is removed only when it is owned, marked ``delete_on_teardown``
    **and** not marked ``persist_at_zero``.
    """

    id: str
    kind: str
    ownership: str
    persist_at_zero: bool = False
    delete_on_teardown: bool = False

    @classmethod
    def from_manifest(cls, entry: Mapping[str, Any]) -> "Resource":
        """Build a resource from one ``resources[]`` manifest entry."""

        entry = entry if isinstance(entry, Mapping) else {}
        resource_id = _text(entry.get("id"))
        if not resource_id:
            raise StackError("resource entry requires an id")
        ownership = _text(entry.get("ownership"))
        if ownership not in OWNERSHIPS:
            raise StackError(
                f"resource {resource_id} has unknown ownership {ownership!r}",
                resource=resource_id,
            )
        return cls(
            id=resource_id,
            kind=_text(entry.get("kind")),
            ownership=ownership,
            persist_at_zero=_flag(entry, "persist_at_zero", resource_id),
            delete_on_teardown=_flag(entry, "delete_on_teardown", resource_id),
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Resource":
        return cls.from_manifest(data)

    @property
    def ephemeral(self) -> bool:
        """True when teardown removes this resource."""

        return (
            self.ownership == OWNED
            and self.delete_on_teardown
            and not self.persist_at_zero
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "ownership": self.ownership,
            "persist_at_zero": self.persist_at_zero,
            "delete_on_teardown": self.delete_on_teardown,
        }


@dataclass(frozen=True)
class StackState:
    """The durable stack record, sufficient to run expiry with no coordinator.

    It retains the deployment identity, the plan fingerprint (so a teardown
    cannot be pointed at a different plan), the expiry deadline and the full
    resource inventory — never a credential, account identifier or ARN.
    """

    deployment_id: str
    fingerprint: str
    expires_at: float
    expiry_handler: str
    resources: Tuple[Resource, ...] = ()
    present: Tuple[str, ...] = ()

    def resource_map(self) -> dict[str, Resource]:
        return {resource.id: resource for resource in self.resources}

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": STATE_VERSION,
            "deployment_id": self.deployment_id,
            "fingerprint": self.fingerprint,
            "expires_at": self.expires_at,
            "expiry_handler": self.expiry_handler,
            "resources": [resource.to_dict() for resource in self.resources],
            "present": list(self.present),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "StackState":
        """Rebuild retained state, refusing anything malformed.

        A corrupt or hostile state file must be a refusal, never a silent
        default: coercing ``null``/``NaN``/absent ``expires_at`` to ``0.0``
        would trigger an immediate teardown, a bare-string ``present`` would
        unpack character by character, and ``version: true`` would pass a
        ``!= 1`` check because ``True == 1``.
        """

        if not isinstance(data, Mapping):
            raise StackError("malformed stack state: not an object")
        version = data.get("version")
        if type(version) is not int or version != STATE_VERSION:
            raise StackError(
                f"unsupported stack state version {version!r}",
                expected=STATE_VERSION,
            )
        deployment_id = _text(data.get("deployment_id"))
        if not deployment_id:
            raise StackError("malformed stack state: missing deployment_id")
        fingerprint = _text(data.get("fingerprint"))
        if not fingerprint:
            raise StackError("malformed stack state: missing fingerprint")
        resources = data.get("resources")
        if isinstance(resources, (str, bytes)) or not isinstance(resources, Sequence):
            raise StackError("malformed stack state: resources")
        present_raw = data.get("present", ())
        if isinstance(present_raw, (str, bytes)) or not isinstance(present_raw, Sequence):
            raise StackError("malformed stack state: present")
        for item in present_raw:
            if not isinstance(item, str):
                raise StackError(f"malformed stack state: present entry {item!r}")
        built_resources = tuple(Resource.from_dict(r) for r in resources)
        reject_duplicate_ids(built_resources, source="malformed stack state")
        return cls(
            deployment_id=deployment_id,
            fingerprint=fingerprint,
            expires_at=_deadline_value(data.get("expires_at")),
            expiry_handler=_text(data.get("expiry_handler")),
            resources=built_resources,
            present=tuple(present_raw),
        )


@dataclass(frozen=True)
class ApplyResult:
    """What one reconcile pass created, reused, failed and still owes."""

    deployment_id: str
    fingerprint: str
    created: Tuple[str, ...]
    reused: Tuple[str, ...]
    failed: Tuple[str, ...]
    remaining: Tuple[str, ...]
    foreign: Tuple[str, ...]
    present: Tuple[str, ...]

    @property
    def complete(self) -> bool:
        """True when every owned resource is present and none failed."""

        return not self.remaining and not self.failed

    def to_dict(self) -> dict[str, Any]:
        return {
            "deployment_id": self.deployment_id,
            "fingerprint": self.fingerprint,
            "created": list(self.created),
            "reused": list(self.reused),
            "failed": list(self.failed),
            "remaining": list(self.remaining),
            "foreign": list(self.foreign),
            "present": list(self.present),
            "complete": self.complete,
        }


@dataclass(frozen=True)
class TeardownReport:
    """What one teardown removed, preserved and still owes.

    ``owned_running`` is the safety line: any owned, ephemeral resource still
    present after a teardown. It must be empty for a clean removal.
    """

    deployment_id: str
    actor: str
    deleted: Tuple[str, ...]
    preserved_shared: Tuple[str, ...]
    preserved_persistent: Tuple[str, ...]
    remaining: Tuple[Resource, ...]
    foreign: Tuple[str, ...]
    owned_running: Tuple[str, ...]
    reason: str = "teardown"

    @property
    def clean(self) -> bool:
        return not self.owned_running

    def to_dict(self) -> dict[str, Any]:
        return {
            "deployment_id": self.deployment_id,
            "actor": self.actor,
            "reason": self.reason,
            "deleted": list(self.deleted),
            "preserved_shared": list(self.preserved_shared),
            "preserved_persistent": list(self.preserved_persistent),
            "remaining": [resource.to_dict() for resource in self.remaining],
            "foreign": list(self.foreign),
            "owned_running": list(self.owned_running),
        }
