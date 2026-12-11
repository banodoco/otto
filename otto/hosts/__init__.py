"""Host adapters: common contract in base, implementations beside it."""

from .base import (Binding, BindingStore, Capability, DeliveryResult,
                   DeliveryStatus, HostAdapter, LivenessStatus, Observation,
                   RestartBudget)

_ADAPTERS = {}


def get_adapter(adapter_id: str, *, store=None, backend=None):
    if adapter_id == "omp-relay":
        from .omp_relay import OmpRelayAdapter
        return OmpRelayAdapter(backend=backend, store=store)
    raise ValueError(f"unknown host adapter: {adapter_id} "
                     "(a host without an adapter is unknown, not healthy)")


__all__ = ["Binding", "BindingStore", "Capability", "DeliveryResult",
           "DeliveryStatus", "HostAdapter", "LivenessStatus", "Observation",
           "RestartBudget", "get_adapter"]
