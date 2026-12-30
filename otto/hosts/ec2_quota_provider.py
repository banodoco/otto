"""MQ live adapter: the real EC2 fleet behind :class:`~otto.hosts.fleet_quota_writer.MachineProviderPort`.

:class:`Ec2MachineProvider` maps the port onto the fleet transport
(``deploy.aws.driver.ec2_fleet_transport.Ec2FleetTransport``) and the quota-aware
fleet function (``deploy/aws/controller/fleet_quota_index.py``). It is handed any
object with the transport's methods, so Otto imports nothing from ``deploy/`` and a
wheel without it still loads this module. It owns no policy: the writer decides what
may be bought, and :class:`~otto.hosts.quota_recovery.HostMutationGuard` decides what
may be stopped or terminated before ``stop_host`` or ``release_host`` is reached.

* ``provision`` sends the writer's token as the function's ``client_token``, so one
  token buys at most one machine for as long as the function keeps its history, and a
  replay is answered with the same host, terminated or not.
* The adapter declares ``fixture = False``: the writer then refuses it unless the
  protected configuration enables production.
* A launch is reported as ``LaunchRejected`` only when the function's reply proves
  nothing was bought. Every other failure may have followed a purchase, so it is a
  ``LostReply`` and the writer reads the host back by token before it buys again.
* States are the provider's own. ``stopping`` and ``shutting-down`` are passed through
  unchanged, so neither a stop nor a release is recorded before EC2 says it is done.
* The function cannot size a disk: the host template fixes the root volume. A launch
  that asks for more is rejected, and growing a disk is refused outright.
"""

from __future__ import annotations

import hashlib
from types import MappingProxyType
from typing import Any, Mapping

from ..core.machine_quotas import InventoryReading, LaunchRejected, LostReply, ProviderHost, QuotaError
from .fleet_quota_writer import PROVIDER_CONTRACT, StorageReading

HOST_CLASS_TYPES: Mapping[str, str] = MappingProxyType({
    "small": "t3.small", "medium": "t3.medium", "large": "t3.large", "xlarge": "t3.xlarge", "2xlarge": "t3.2xlarge"})
"""Writer host class to EC2 instance type. Pass another mapping to the provider to change it."""

ROOT_GIB = 50
"""The root disk of the fleet's launch template. A launch may not ask for more."""

_REJECTED_PREFIXES = (
    "Invalid ", "Unknown action or incorrect fields", "Fifty slots in use", "This name is reserved",
    "This client token was used for a different request", "allocation_id and writer_generation need",
    "Fleet busy")
"""Fleet function refusals that are given before any machine is bought."""

_REJECTED_CODES = frozenset({
    "UnauthorizedOperation", "InvalidParameterValue", "VcpuLimitExceeded", "InsufficientInstanceCapacity",
    "InstanceLimitExceeded", "OptInRequired"})
"""EC2's own refusals of ``RunInstances``, which the function passes on by code."""


class Ec2MachineProvider:
    """A live :class:`MachineProviderPort` over the EC2 fleet transport."""

    fixture = False
    contract_version = PROVIDER_CONTRACT

    def __init__(self, transport: Any, *, host_classes: Mapping[str, str] = HOST_CLASS_TYPES,
                 owner: str | None = None, root_gib: int = ROOT_GIB) -> None:
        self._transport = transport
        self._types = MappingProxyType(dict(host_classes))
        self._classes = {kind: name for name, kind in self._types.items()}
        self._owner = owner
        self._root_gib = root_gib

    # ----- the port ---------------------------------------------------------------------

    def provision(self, client_token: str, host_class: str, lease_seconds: int,
                  metadata: Mapping[str, str]) -> ProviderHost:
        kind = self._types.get(host_class)
        if kind is None:
            raise LaunchRejected(f"no instance type is configured for host class {host_class!r}")
        if int(metadata.get("storage_gib", self._root_gib)) > self._root_gib:
            raise LaunchRejected(f"the fleet template has a {self._root_gib} GiB disk and cannot grant more")
        digest = hashlib.sha256(client_token.encode("utf-8")).hexdigest()
        extra: dict[str, Any] = {}
        if metadata.get("allocation_id"):
            extra["allocation_id"] = metadata["allocation_id"]
        if metadata.get("writer_generation"):
            extra["writer_generation"] = int(metadata["writer_generation"])
        if self._owner:
            extra["owner"] = self._owner
        try:
            reply = self._transport.launch_host(
                name=f"q-{digest[:32]}", instance_type=kind, client_token=client_token, **extra)
        except Exception as error:
            raise self._launch_failure(error) from error
        instance = reply.get("instance") if isinstance(reply, Mapping) else None
        if not isinstance(instance, Mapping):
            raise LostReply("the fleet function's launch reply named no instance")
        try:
            return self._host(instance)
        except (KeyError, TypeError, ValueError) as error:
            raise LostReply("the fleet function's launch reply was unreadable") from error

    def describe_by_token(self, client_token: str) -> ProviderHost | None:
        reply = self._transport.describe_by_token(client_token)
        if reply.get("found") is not True:
            return None
        return self._host(reply["instance"])

    def list_inventory(self) -> InventoryReading:
        reply = self._transport.list_hosts()
        listed = reply.get("instances") if isinstance(reply, Mapping) else None
        if not isinstance(listed, list):
            return InventoryReading(False, ())
        hosts, complete = [], True
        for instance in listed:
            if not instance.get("instance_id") or instance.get("state") == "unconfirmed":
                complete = False        # A launch EC2 does not yet show: absence is not evidence.
                continue
            hosts.append(self._host(instance, token=instance.get("client_token") or f"unmanaged:{instance['name']}"))
        return InventoryReading(complete, tuple(hosts))

    def stop_host(self, host_id: str) -> None:
        self._transport.stop_host(host_id)

    def release_host(self, host_id: str) -> None:
        self._transport.terminate_host(host_id, confirm=host_id)

    def reconcile_storage(self, host_id: str) -> StorageReading:
        reply = self._transport.reconcile_storage(host_id)
        return StorageReading(host_id, int(reply["storage_gib"]),
                              reply.get("verified") is True and reply.get("instance_id") == host_id)

    def grow_disk(self, host_id: str, gib: int) -> None:
        raise QuotaError("disk-growth-unsupported-on-ec2-adapter",
                         f"the fleet function cannot resize {host_id}; release it and request a larger machine")

    # ----- mapping ----------------------------------------------------------------------

    def _host(self, instance: Mapping[str, Any], *, token: str | None = None) -> ProviderHost:
        kind = instance["instance_type"]
        return ProviderHost(
            token=instance["client_token"] if token is None else token, host_id=instance["instance_id"],
            host_class=self._classes.get(kind, kind), state=instance["state"],
            storage_gib=int(instance.get("storage_gib", self._root_gib)))

    @staticmethod
    def _launch_failure(error: Exception) -> Exception:
        """``LaunchRejected`` only where the reply proves nothing was bought."""

        text = str(error)
        refused_by_function = getattr(error, "code", None) == "fleet-refused"
        if getattr(error, "code", None) == "validation-error" or (
                refused_by_function and (text in _REJECTED_CODES or text.startswith(_REJECTED_PREFIXES))):
            return LaunchRejected(text)
        return LostReply(f"{type(error).__name__}: the launch may have reached the fleet function")
