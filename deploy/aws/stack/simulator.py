"""A scripted in-memory stack provider for the AW-4 proof.

The provisioner never talks to AWS directly; it takes an injected transport
whose surface is just ``create``, ``delete`` and ``list``. ``SimulatedStack``
reproduces the provider behaviour the checklist calls out so the provisioner's
handling of it is provable offline:

- creation and deletion are recorded by stable resource id, so applying the
  same plan twice reconciles instead of duplicating;
- a create can fail outright (``fail_create``) or be applied and then lose its
  reply (``drop_reply``), so a retry must reconcile by identity rather than
  launch a second resource;
- a delete can fail (``fail_delete``), leaving a resource for the next pass;
- foreign resources — another deployment's — are present and must never be
  removed by this deployment's teardown.

No account, credential, endpoint or socket is involved.
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol, Sequence, runtime_checkable

from .errors import StackError
from .model import Resource


class TransportError(StackError):
    """The transport lost a reply, or the provider refused the call."""

    code = "transport-error"


@runtime_checkable
class ProvisionerTransport(Protocol):
    """The three stack calls the provisioner is allowed to make."""

    def create(self, resource: Resource, deployment_id: str) -> Mapping[str, Any]:
        """Create ``resource`` for ``deployment_id``, or raise."""

    def delete(self, resource_id: str) -> Mapping[str, Any]:
        """Delete the resource named ``resource_id``, or raise."""

    def list(self) -> Sequence[Mapping[str, Any]]:
        """Return every present resource as ``{id, kind, ownership, ...}``."""


class SimulatedStack:
    """An in-memory stack API with scriptable faults."""

    def __init__(self) -> None:
        self.present: dict[str, dict[str, Any]] = {}
        self.fail_create: set[str] = set()
        self.drop_reply: set[str] = set()
        self.fail_delete: set[str] = set()
        self.calls: list[tuple[str, str]] = []

    # -- test helpers ------------------------------------------------------
    def seed(
        self,
        resource_id: str,
        kind: str,
        ownership: str = "shared",
        deployment_id: str = "",
    ) -> None:
        """Add a pre-existing resource; teardown must preserve a shared one."""

        self.present[resource_id] = {
            "id": resource_id,
            "kind": kind,
            "ownership": ownership,
            "deployment_id": deployment_id,
        }


    def delete_calls(self, resource_id: str) -> int:
        return sum(1 for call, rid in self.calls if call == "delete" and rid == resource_id)

    # -- provider surface --------------------------------------------------
    def create(self, resource: Resource, deployment_id: str) -> Mapping[str, Any]:
        self.calls.append(("create", resource.id))
        if resource.id in self.fail_create:
            raise TransportError(f"create refused for {resource.id}", resource=resource.id)
        self.present[resource.id] = {
            "id": resource.id,
            "kind": resource.kind,
            "ownership": resource.ownership,
            "deployment_id": deployment_id,
        }
        if resource.id in self.drop_reply:
            raise TransportError(f"reply lost for {resource.id}", resource=resource.id)
        return dict(self.present[resource.id])

    def delete(self, resource_id: str) -> Mapping[str, Any]:
        self.calls.append(("delete", resource_id))
        if resource_id in self.fail_delete:
            raise TransportError(f"delete refused for {resource_id}", resource=resource_id)
        self.present.pop(resource_id, None)
        return {"id": resource_id, "deleted": True}

    def list(self) -> Sequence[Mapping[str, Any]]:
        self.calls.append(("list", ""))
        return [dict(row) for _, row in sorted(self.present.items())]
